"""Ansible: group_vars/hypervisor. How Incus builds the VMs."""

pool_name = "default"
pool_driver = "dir"

vm_image = "images:ubuntu/noble/cloud"
vm_profile = "k8s"
vm_cpu = "2"
vm_disk = "15GiB"
