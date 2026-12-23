#!/bin/bash
# Add the cluster to ~/.kube/config. Usage: merge.sh <vm> <ip> <context>
set -euo pipefail
umask 077
vm=$1 ip=$2 context=$3
config=$HOME/.kube/config
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

incus exec "$vm" -- cat /etc/kubernetes/admin.conf |
  sed -e "s/kubernetes-admin@kubernetes/$context/g" \
      -e "s/kubernetes-admin/$context-admin/g" \
      -e "s/name: kubernetes\$/name: $context/" \
      -e "s/cluster: kubernetes\$/cluster: $context/" \
      -e "s#server: https://.*#server: https://$ip:6443#" > "$work/new"

mkdir -p "$HOME/.kube"
[ ! -f "$config" ] || cp -a "$config" "$config.bak.$(date +%Y%m%d%H%M%S)"
# The new file comes first so it replaces an entry left by an older cluster
KUBECONFIG=$work/new:$config kubectl config view --flatten > "$work/merged"
install -m 600 "$work/merged" "$config"
kubectl config use-context "$context"
