"""Create the VMs. Limit: hypervisor."""

from roles.incus_host.tasks import incus_host

incus_host()
