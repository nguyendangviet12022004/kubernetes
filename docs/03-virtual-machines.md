# 3. Virtual machines

**Goal:** three Ubuntu 24.04 VMs with fixed addresses, reachable with `ssh cp1`, `ssh w1` and `ssh w2`.

| VM | Address | vCPU | RAM | Disk (max) |
|---|---|---|---|---|
| `cp1` | 10.20.0.10 | 2 | 2560 MiB | 15 GiB |
| `w1` | 10.20.0.11 | 2 | 1536 MiB | 15 GiB |
| `w2` | 10.20.0.12 | 2 | 1536 MiB | 15 GiB |

kubeadm refuses a control plane with less than 2 CPUs or 1700 MB of RAM.

## Step 1: Create an SSH key for the lab

**Run on: laptop**
```bash
mkdir -p ~/kubernetes
cd ~/kubernetes
mkdir -p -m 700 .secrets
ssh-keygen -t ed25519 -N '' -C k8s-lab -f .secrets/id_ed25519
```

| File | What it is |
|---|---|
| `.secrets/id_ed25519` | Private key. It stays on the laptop. Never share or commit it. |
| `.secrets/id_ed25519.pub` | Public key. It is copied into the VMs. |

- `-N ''` means no passphrase, so logins need no typing. That is acceptable for a lab key only.
- SSH refuses a private key that other users can read. `ssh-keygen` sets the correct mode (600).

If this folder is a git repository, keep the key out of it:

**Run on: laptop**
```bash
grep -qx '.secrets/' .gitignore 2>/dev/null || echo '.secrets/' >> .gitignore
```

## Step 2: Create a profile

A profile is a set of options shared by several VMs. First add the two devices:

**Run on: laptop**
```bash
incus profile create k8s
incus profile device add k8s root disk path=/ pool=default size=15GiB
incus profile device add k8s eth0 nic network=k8sbr0 name=eth0
incus profile set k8s limits.cpu=2 boot.autostart=false
```

| Line | Meaning |
|---|---|
| `root disk` | The VM's disk: 15 GiB from the pool of [guide 1](01-host-storage.md) |
| `eth0 nic` | A network card connected to the bridge of [guide 2](02-vm-network.md) |
| `boot.autostart=false` | The VMs stay off when the laptop starts, so they use no RAM until you want them |

Then add a **cloud-init** file. Cloud-init runs inside the VM at its first boot. This one installs an SSH server and allows your public key for the user `ubuntu`:

**Run on: laptop**
```bash
cd ~/kubernetes
incus profile set k8s cloud-init.user-data - <<EOF
#cloud-config
ssh_authorized_keys:
  - $(cat .secrets/id_ed25519.pub)
package_update: true
packages: [openssh-server]
EOF
incus profile show k8s
```

The first line must be exactly `#cloud-config`. Otherwise cloud-init ignores the file.

## Step 3: Create and start the VMs

**Run on: laptop**
```bash
incus init images:ubuntu/noble/cloud cp1 --vm --profile k8s \
  --config limits.memory=2560MiB --device eth0,ipv4.address=10.20.0.10
incus init images:ubuntu/noble/cloud w1 --vm --profile k8s \
  --config limits.memory=1536MiB --device eth0,ipv4.address=10.20.0.11
incus init images:ubuntu/noble/cloud w2 --vm --profile k8s \
  --config limits.memory=1536MiB --device eth0,ipv4.address=10.20.0.12
incus start cp1 w1 w2
```

| Part | Meaning |
|---|---|
| `images:ubuntu/noble/cloud` | Ubuntu 24.04 from the public image server. The `cloud` variant includes cloud-init. |
| `--vm` | A real virtual machine with its own kernel. Without it, Incus creates a container. |
| `--device eth0,ipv4.address=...` | DHCP always gives this VM the same address. It survives restarts. |

The first `init` downloads about 330 MB.

## Step 4: Wait until the VMs are ready

`incus exec` works only after the agent inside the VM has started, so try until it answers:

**Run on: laptop**
```bash
for vm in cp1 w1 w2; do
  until incus exec "$vm" -- true 2>/dev/null; do command sleep 3; done
  incus exec "$vm" -- cloud-init status --wait
done
incus list
```

Each VM must report `status: done`. `incus list` must show three VMs in state `RUNNING` with the addresses from the table above.

## Step 5: Set up `ssh cp1`

**Run on: laptop**
```bash
mkdir -p -m 700 ~/.ssh
cat >> ~/.ssh/config <<'EOF'

# CKA lab VMs (~/kubernetes)
Host cp1
  HostName 10.20.0.10
Host w1
  HostName 10.20.0.11
Host w2
  HostName 10.20.0.12
Host cp1 w1 w2
  User ubuntu
  IdentityFile ~/kubernetes/.secrets/id_ed25519
  IdentitiesOnly yes
  UserKnownHostsFile ~/kubernetes/.secrets/known_hosts
EOF
chmod 600 ~/.ssh/config
```

Run this only once: it appends to the file.

| Option | Meaning |
|---|---|
| `IdentitiesOnly yes` | Offer only this key. With many keys, the server stops you with `Too many authentication failures`. |
| `UserKnownHostsFile` | Remember the VMs' identities in a separate file, not in your main one |

Connect once to each VM and accept its identity:

**Run on: laptop**
```bash
for vm in cp1 w1 w2; do
  ssh -o StrictHostKeyChecking=accept-new "$vm" 'echo "$(hostname): root=$(sudo whoami)"'
done
```

> **If you delete and recreate the VMs,** SSH warns `REMOTE HOST IDENTIFICATION HAS CHANGED`, because the new VM has a new identity at an old address. Delete `~/kubernetes/.secrets/known_hosts` and connect again.

## Checkpoint

**Run on: laptop**
```bash
for vm in cp1 w1 w2; do
  ssh "$vm" 'echo "$(hostname) $(curl -sI -m 10 https://pkgs.k8s.io | head -1)"'
done
```

Every VM must print its name and an `HTTP/2` line. That one test proves SSH, DNS, NAT and the firewall rules.

| Problem | Cause |
|---|---|
| No address in `incus list` | The DHCP firewall rule is missing |
| Name printed, but no `HTTP/2` line | The DNS or `route` firewall rule is missing, or a VPN on the laptop interferes |
| `Permission denied (publickey)` | Cloud-init did not get the key. Check `incus profile show k8s`. |

Next: [4. Kubernetes with kubeadm](04-kubernetes-kubeadm.md)
