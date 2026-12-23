"""Operating system settings every Kubernetes node needs."""

from io import StringIO

from pyinfra import host, inventory
from pyinfra.api import deploy
from pyinfra.facts.server import Command
from pyinfra.operations import apt, files, server

MODULES = ["overlay", "br_netfilter"]
SYSCTLS = [
    "net.bridge.bridge-nf-call-iptables",
    "net.bridge.bridge-nf-call-ip6tables",
    "net.ipv4.ip_forward",
]


@deploy("Base system")
def base():
    api_ip = inventory.get_group("control_plane")[0].data.ssh_hostname
    files.line(
        name="API name in /etc/hosts",
        path="/etc/hosts",
        line=f"{api_ip} {host.data.api_name}",
    )
    apt.packages(
        name="Tools for APT repositories",
        packages=["ca-certificates", "curl"],
        update=True,
        cache_time=86400,
    )

    if host.get_fact(Command, command="tail -n +2 /proc/swaps"):
        server.shell(
            name="Turn swap off",
            commands=["swapoff -a", r"sed -i '/\sswap\s/s/^#*/#/' /etc/fstab"],
        )

    files.put(
        name="Load kernel modules at boot",
        src=StringIO("\n".join(MODULES) + "\n"),
        dest="/etc/modules-load.d/k8s.conf",
    )
    for module in MODULES:
        server.modprobe(name=f"Module {module}", module=module)
    for key in SYSCTLS:
        server.sysctl(
            name=f"Sysctl {key}",
            key=key,
            value=1,
            persist=True,
            persist_file="/etc/sysctl.d/k8s.conf",
        )
