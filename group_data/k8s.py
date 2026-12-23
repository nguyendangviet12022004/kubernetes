"""Ansible: group_vars/k8s. How to connect to the VMs."""

ssh_user = "ubuntu"
ssh_key = ".secrets/id_ed25519"
ssh_known_hosts_file = ".secrets/known_hosts"
ssh_strict_host_key_checking = "accept-new"
_sudo = True
# Only offer the lab key: a busy ssh-agent hits the server's limit on failed attempts
ssh_allow_agent = False
ssh_look_for_keys = False
