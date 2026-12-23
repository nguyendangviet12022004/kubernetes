#!/bin/bash
set -euo pipefail

# Run once: sudo bash scripts/host-prep.sh
[ "$EUID" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
if findmnt /var/lib/incus/disks; then echo "already prepared"; exit 0; fi

# The mount would hide anything Incus already keeps here
[ -z "$(ls -A /var/lib/incus/disks)" ] || { echo "/var/lib/incus/disks is not empty, stopping" >&2; exit 1; }

install -d -m 700 /home/incus-disks
cp -a /etc/fstab "/etc/fstab.bak.$(date +%Y%m%d%H%M%S)"
grep -q ' /var/lib/incus/disks ' /etc/fstab || echo \
  '/home/incus-disks /var/lib/incus/disks none bind,nofail,x-systemd.requires-mounts-for=/home,x-systemd.before=incus.service 0 0' >> /etc/fstab
findmnt --verify
systemctl daemon-reload
mount /var/lib/incus/disks

# VMs need DHCP, DNS and a way out to the Internet
ufw allow in on k8sbr0 to any port 67 proto udp
ufw allow in on k8sbr0 to any port 53
ufw route allow in on k8sbr0

findmnt /var/lib/incus/disks
