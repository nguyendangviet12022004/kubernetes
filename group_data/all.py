"""Ansible: group_vars/all. Settings shared by every group."""

# Kubernetes. After upgrading the cluster by hand, change these two to match it.
kube_minor = "1.37"
kube_version = "1.37.4"
kube_context = "incus-k8s"

# Network
api_name = "k8s-api"
pod_cidr = "10.244.0.0/16"
network_name = "k8sbr0"
network_gateway = "10.20.0.1/24"
network_dhcp = "10.20.0.50-10.20.0.150"
metallb_range = "10.20.0.200-10.20.0.220"

# Files on this computer
ssh_key_path = ".secrets/id_ed25519"
known_hosts_path = ".secrets/known_hosts"

# Add-ons
calico_version = "v3.33.1"
local_path_version = "v0.0.39"
metrics_server_version = "v0.9.2"
metallb_version = "v0.16.2"
gateway_api_version = "v1.7.1"
traefik_chart_version = "43.3.1"
