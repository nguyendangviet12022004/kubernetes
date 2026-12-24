#!/bin/bash
set -euo pipefail

# Run once: sudo bash scripts/host-prep.sh
[ "$EUID" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }

# VMs need DHCP, DNS and a way out to the Internet
ufw allow in on k8sbr0 to any port 67 proto udp
ufw allow in on k8sbr0 to any port 53
ufw route allow in on k8sbr0
