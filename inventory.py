"""Ansible: inventory/hosts. Every machine and the groups it belongs to."""


def vm(name: str, ip: str, memory: str):
    return (name, {"ssh_hostname": ip, "memory": memory})


# This computer: runs Incus, kubectl and helm
hypervisor = ["@local"]

control_plane = [
    vm("cp1", "10.20.0.10", "2560MiB"),
]

workers = [
    vm("w1", "10.20.0.11", "1536MiB"),
    vm("w2", "10.20.0.12", "1536MiB"),
]

# Ansible: [k8s:children]
k8s = control_plane + workers
