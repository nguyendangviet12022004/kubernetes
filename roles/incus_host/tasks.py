"""Storage pool, network, profile and VMs."""

from pathlib import Path

from pyinfra import host, inventory
from pyinfra.api import deploy
from pyinfra.api.exceptions import DeployError
from pyinfra.facts.server import Mounts
from pyinfra.operations import server

from library import incus


def cloud_init(public_key: str) -> str:
    return (
        "#cloud-config\n"
        "ssh_authorized_keys:\n"
        f"  - {public_key}\n"
        "package_update: true\n"
        "packages: [openssh-server]\n"
    )


@deploy("Incus VMs")
def incus_host():
    data = host.data

    # Without this mount the VM disks would fill the small root partition
    if data.pool_mount not in host.get_fact(Mounts):
        raise DeployError(f"{data.pool_mount} is not mounted: run scripts/host-prep.sh first")

    incus.storage(name="Storage pool", pool=data.pool_name, driver="lvm", size=data.pool_size)
    incus.network(
        name="Network",
        bridge=data.network_name,
        config={
            "ipv4.address": data.network_gateway,
            "ipv4.nat": "true",
            "ipv4.dhcp.ranges": data.network_dhcp,
            "ipv6.address": "none",
        },
    )
    incus.profile(
        name="VM profile",
        profile=data.vm_profile,
        config={
            "limits.cpu": data.vm_cpu,
            "boot.autostart": "false",
            "cloud-init.user-data": cloud_init(
                Path(f"{data.ssh_key_path}.pub").read_text().strip()
            ),
        },
        devices={
            "root": {"type": "disk", "path": "/", "pool": data.pool_name, "size": data.vm_disk},
            "eth0": {"type": "nic", "network": data.network_name, "name": "eth0"},
        },
    )

    existing = host.get_fact(incus.IncusObjects, kind="instance")
    for vm in inventory.get_group("k8s"):
        ip = vm.data.ssh_hostname
        created = vm.name not in existing
        started = incus.instance(
            name=f"VM {vm.name}",
            instance=vm.name,
            image=data.vm_image,
            profile=data.vm_profile,
            ip=ip,
            memory=vm.data.memory,
        )
        if created:
            server.shell(
                name=f"Forget old SSH host key of {vm.name}",
                commands=[
                    f"touch {data.known_hosts_path}",
                    f"ssh-keygen -R {ip} -f {data.known_hosts_path}",
                ],
            )
        server.shell(
            name=f"Wait for {vm.name}",
            commands=[
                f"timeout 300 sh -c 'until incus exec {vm.name} -- true 2>/dev/null; "
                "do sleep 3; done'",
                f"timeout 600 incus exec {vm.name} -- cloud-init status --wait",
                f"timeout 60 sh -c 'until nc -z {ip} 22; do sleep 2; done'",
            ],
            _if=started.did_change,
        )
