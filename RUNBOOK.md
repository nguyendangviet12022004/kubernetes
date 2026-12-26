# Runbook: a Kubernetes cluster on Incus for CKA practice

This document is enough for another person or agent to build the cluster from scratch, start and stop it, break it and restore it, and remove it completely.

> **Status (23/12/2026):** the cluster is built and runs well on 3 VMs. Actually tested: building from scratch, re-running with no changes, stop/start, taking/restoring snapshots, DNS, NetworkPolicy, PVC, Ingress, Gateway API. **Not tested yet:** rebooting the host, the exercises in section 7, the full removal in section 9.

> **Want to type everything by hand from zero?** See [docs/README.md](docs/README.md): 7 guides that use only Linux commands and explain mounts, networking and kubeconfig permissions.

## Contents
1. [Mandatory rules](#1-mandatory-rules)
2. [Architecture](#2-architecture)
3. [Fixed parameters](#3-fixed-parameters)
4. [Build order and project structure](#4-build-order-and-project-structure)
5. [Building the cluster](#5-building-the-cluster)
6. [Daily use](#6-daily-use)
7. [CKA exercises](#7-cka-exercises)
8. [Troubleshooting](#8-troubleshooting)
9. [Complete removal](#9-complete-removal)
10. [Progress](#10-progress)

## 1. Mandatory rules

For every agent that follows this document:

1. **Ask permission before deleting VMs, restoring a snapshot or rebuilding from scratch.** The current cluster may contain the machine owner's work.
2. **Follow the order.** Each stage has a "Done when" item; if it is not met, stop and report it instead of continuing.
3. **Never run `sudo` on the host yourself.** Collect the commands into one block and give it to the machine owner to run. `sudo` *inside a VM* is fine.
4. **VM disks live on `/`**, in the Incus `default` pool. Do not move them back to `/home`.
5. **VMs do not start when the machine boots:** always keep `boot.autostart=false`.
6. **There is only one cluster.** Do not bring kind back.
7. **Do not touch:** the NTFS (Windows) partitions, the `admin@cka` context in `~/.kube/config`, or the source code in `~/kobecloud` and `~/devsecops`.
8. **Do not change the versions in section 3** without checking compatibility and writing down the reason.
9. **Do not commit secrets:** `.secrets/` (SSH key, kubeconfig) must be in `.gitignore`.
10. Run the command blocks with `bash`; do not paste them straight into `zsh`. This machine has confusing aliases (`sleep` suspends the machine, `k` is already taken).

## 2. Architecture

![Cluster architecture](docs/images/architecture.svg)

### What each component does

| Component | Role | Why it was chosen |
|---|---|---|
| Incus | Creates and manages VMs | Already installed, has snapshots |
| VMs (not containers) | Each node is a real Linux machine | Lets you practise kubelet, systemd, kernel and SSH as in the exam |
| pyinfra + uv | Automation in Python | Readable code, safe to re-run many times |
| kubeadm | Installs and upgrades the cluster | Part of the CKA curriculum |
| containerd | Runs containers | Taken from the Docker repository to get 2.x; the Ubuntu 24.04 repository has 1.6, which is too old |
| Calico | Pod network | Supports NetworkPolicy |

### Network

- `k8sbr0` is the cluster's own virtual switch. Your machine is `10.20.0.1`; the VMs reach the Internet through NAT.
- Your machine can reach the VM IPs directly. Other machines on the Wi-Fi cannot see the cluster.
- The name `k8s-api` points to `cp1`. `kubeadm init` uses this name instead of an IP, which is what makes it possible to add `cp2` and `cp3` later.

### Storage

- Pool `default`, driver `dir`: each VM disk is a regular file in `/var/lib/incus/storage-pools/default`, on the `/` partition.
- No `.img` file, loop device, LVM or mount line in `/etc/fstab` is needed.
- **Trade-off:** each snapshot is a full copy, so it is slower and takes more space than LVM. Delete snapshots you no longer use.

> **History:** until 24/12/2026 the cluster used LVM inside `k8s.img` on `/home`, because `/` had only 9 GB left at the time. After `/` was extended to 178 GB, the machine owner chose the default approach for simplicity.

## 3. Fixed parameters

### Virtual machines

| VM | IP | vCPU | RAM | Max disk | When it runs |
|---|---|---|---|---|---|
| `cp1` | 10.20.0.10 | 2 | 2560 MiB | 15 GiB | always present |
| `w1` | 10.20.0.11 | 2 | 1536 MiB | 15 GiB | always present |
| `w2` | 10.20.0.12 | 2 | 1536 MiB | 15 GiB | always present |
| `cp2`, `cp3` | 10.20.0.13, .14 | 2 | 2560 MiB | 15 GiB | only for HA practice |

Total with 3 VMs running: at most 5.5 GiB RAM (`kubectl top` measured about 2.8 GiB when idle). When stopped: 0 RAM, 0 CPU.

### Network ranges

| Range | Used for |
|---|---|
| 10.20.0.0/24 | VM |
| 10.20.0.50 - 10.20.0.150 | Incus DHCP |
| 10.20.0.200 - 10.20.0.220 | MetalLB (LoadBalancer Services) |
| 10.244.0.0/16 | Pod |
| 10.96.0.0/12 | Services (kubeadm default) |

### Versions

The real source is `group_data/all.py`; if you change a version there, update this table too.

| Software | Version | Notes |
|---|---|---|
| Ubuntu (VM) | 24.04, `images:ubuntu/noble/cloud` | |
| Kubernetes (`make up`) | 1.37.4 (package `1.37.4-1.1`) | The CKA exam currently uses 1.37 |
| Kubernetes for upgrade practice | 1.36.8 (package `1.36.8-1.1`) | Snapshot `clean-1.36`, or type it by hand from section 5 |
| containerd.io | 2.4.x, Docker repository | |
| Calico | v3.33.1 | Tested with k8s 1.35 to 1.37 |
| local-path-provisioner | v0.0.39 | Default StorageClass |
| metrics-server | v0.9.2 | For `kubectl top` and HPA |
| MetalLB | v0.16.2 | |
| Gateway API CRD | v1.7.1 | Traefik v3.8.2 is built against 1.7 |
| Traefik (chart) | 43.3.1 | One piece of software handles both Ingress and Gateway API |
| pyinfra | 3.11.3 | |

## 4. Build order and project structure

![Cluster build order](docs/images/build-order.svg)

### Directory tree

```
~/kubernetes/
├── inventory.py                 which machines, their IPs and groups
├── group_data/                  variables per group
│   ├── all.py                     versions, network, add-ons
│   ├── hypervisor.py              pool, image, VM settings
│   └── k8s.py                     how to SSH into the VMs
├── playbooks/                   entry points, they only call roles
│   ├── vms.py                     Stage 2
│   ├── cluster.py                 Stages 3, 4 and joining the workers
│   └── addons.py                  kubeconfig and Stage 6
├── roles/                       each folder does one job
│   ├── incus_host/tasks.py        pool, network, profile, VMs
│   ├── base/tasks.py              hosts, swap, modules, sysctl
│   ├── containerd/                tasks.py, files/config.toml
│   ├── kube_packages/tasks.py     kubelet, kubeadm, kubectl
│   ├── control_plane/tasks.py     kubeadm init, Calico
│   ├── worker/tasks.py            kubeadm join
│   ├── kubeconfig/                tasks.py, files/merge.sh
│   └── addons/                    tasks.py, files/metallb-pool.yaml
├── library/                     functions shared between roles
│   ├── incus.py                   reads state and creates/updates Incus objects
│   ├── apt_source.py              adds a signed APT repository
│   └── kube.py                    ensure(): runs only when the cluster lacks something
├── scripts/
│   ├── host-prep.sh               Stage 1, needs sudo
│   ├── wait-ready.sh              waits for the cluster to recover, called by `make start`
│   └── check.sh                   Stage 7
├── tests/test_project.py        checks IPs, versions and the comparison function
├── docs/                        guides for building by hand, and diagrams
├── .githooks/pre-commit         ruff and betterleaks before every commit
├── Makefile                     short commands for everything
├── pyproject.toml, uv.lock      libraries and locked versions
└── .secrets/                    SSH key, known_hosts (not committed)
```

### Comparison with Ansible

| Ansible | This project |
|---|---|
| `inventory/hosts` | `inventory.py` |
| `[k8s:children]` | `k8s = control_plane + workers` |
| `group_vars/` | `group_data/` |
| `playbooks/*.yml` | `playbooks/*.py` |
| `roles/x/tasks/main.yml` | `roles/x/tasks.py` |
| `roles/x/files/` | `roles/x/files/` |
| `library/` (custom modules) | `library/` |
| `site.yml` | `make up` |
| handler / `notify` | `_if=<operation>.did_change` |
| `when:` | Python `if`, based on `host.get_fact(...)` |
| `--check` | `--dry` |
| `--limit` | `--limit` |

### Host groups

| Group | Members | Used for |
|---|---|---|
| `hypervisor` | `@local` (your machine) | Incus, kubectl, helm |
| `control_plane` | `cp1` | `kubeadm init` |
| `workers` | `w1`, `w2` | `kubeadm join` |
| `k8s` | `control_plane` + `workers` | Everything common to all nodes |

Playbooks must be run with `--limit`, because when the VMs are being created there is nothing to SSH into yet. The `Makefile` already does this.

### Libraries

| Package | Purpose |
|---|---|
| `pyinfra` | Automation |
| `ruff` (dev) | Checks and formats code |
| `pytest` (dev) | Runs the tests |
| `betterleaks-cli` (dev) | Finds keys, tokens and passwords that slipped into git |

On a new machine you only need `uv sync`, then `make hooks`.

### Makefile

| Command | What it does |
|---|---|
| `make help` | Lists the commands |
| `make vms` | Stage 2: only creates empty VMs, so you can type kubeadm yourself |
| `make cluster` | Stages 3 to 5: installs Kubernetes |
| `make addons` | Connects kubectl and runs Stage 6 |
| `make up` | All three commands above |
| `make start` / `make stop` | Starts / stops the cluster |
| `make check` | Stage 7 |
| `make snapshot NAME=x` / `make restore NAME=x` | Snapshots / restores the whole cluster, after `make stop` |
| `make destroy` | Deletes the VMs and snapshots, after asking for confirmation |
| `make lint` / `make test` | Checks the code |
| `make leaks` | Scans the git history for leaked secrets |
| `make hooks` | Turns on the automatic checks before every commit (once per clone) |

### Conventions for changing the code

- **Add a worker VM:** add one line to `workers` in `inventory.py`, then run `make vms cluster`.
- **Add a role:** create `roles/<name>/tasks.py` with one function decorated with `@deploy("...")`, then call that function in a playbook.
- **Variables** go in `group_data/`; do not hard-code them in roles.
- **Only put in `library/`** things used by two or more roles, or modules for a tool such as Incus.
- **Re-running must be safe:** read the state first, and change only what is missing.
- Before committing: `make lint test`. The hook runs ruff and betterleaks automatically; if either finds an error, the commit is blocked.
- Do not use `git commit --no-verify` to skip betterleaks. If it reports a false positive, add a `betterleaks:allow` comment on that exact line.

## 5. Building the cluster

**Fast path:** Stage 0, Stage 1, then `make up`, then `make check`.

The commands below are the hand-typed version of what the roles do. Use them to understand the build, practise for the exam and find errors. Do not mix the two approaches on the same node while a build is in progress.

### Stage 0: Check the machine

```bash
free -h                      # available should be at least 7 GiB
df -h /                      # / has at least 50 GB free
ls -l /dev/kvm               # must exist
id -nG | grep -w incus-admin # the user is allowed to use Incus
incus storage list           # must be empty
incus list                   # must be empty
ip route | grep 10.20.0 || echo "network range is free"
```

**Done when:** every line matches its comment. If Incus already has a pool or VMs, stop and ask the machine owner.

### Stage 1: Prepare the host (sudo, once only)

The machine owner runs this in a terminal:

```bash
sudo bash ~/kubernetes/scripts/host-prep.sh
```

`ufw` is on, so it blocks the VMs by default. The script only opens DHCP, DNS and outbound traffic for the `k8sbr0` network. It is safe to run more than once.

**Done when:** `sudo ufw status` shows three `k8sbr0` lines.

### Stage 2: Pool, network and VMs

**2.1 Pool and network**
```bash
incus storage create default dir
incus network create k8sbr0 \
  ipv4.address=10.20.0.1/24 ipv4.nat=true ipv6.address=none \
  ipv4.dhcp.ranges=10.20.0.50-10.20.0.150
```

**2.2 Dedicated SSH key**
```bash
cd ~/kubernetes
mkdir -p -m 700 .secrets
grep -qx '.secrets/' .gitignore 2>/dev/null || echo '.secrets/' >> .gitignore
[ -f .secrets/id_ed25519 ] || ssh-keygen -t ed25519 -N '' -C k8s-lab -f .secrets/id_ed25519
```

**2.3 Shared profile**
```bash
incus profile create k8s
incus profile device add k8s root disk path=/ pool=default size=15GiB
incus profile device add k8s eth0 nic network=k8sbr0 name=eth0
incus profile set k8s limits.cpu=2 boot.autostart=false
incus profile set k8s cloud-init.user-data - <<EOF
#cloud-config
ssh_authorized_keys:
  - $(cat .secrets/id_ed25519.pub)
package_update: true
packages: [openssh-server]
EOF
```
Cloud-init installs SSH and adds the key for user `ubuntu` on first boot.

**2.4 Create the VMs**
```bash
while read -r name ip mem; do
  incus init images:ubuntu/noble/cloud "$name" --vm -p k8s \
    -c limits.memory="$mem" -d eth0,ipv4.address="$ip" </dev/null
  incus start "$name"
done <<'EOF'
cp1 10.20.0.10 2560MiB
w1 10.20.0.11 1536MiB
w2 10.20.0.12 1536MiB
EOF
```

**2.5 Wait and check** (a VM needs about a minute before `incus exec` works)
```bash
for n in cp1 w1 w2; do incus exec "$n" -- cloud-init status --wait; done
incus list
for i in 10 11 12; do
  ssh -i .secrets/id_ed25519 -o IdentitiesOnly=yes -o UserKnownHostsFile=.secrets/known_hosts \
      -o StrictHostKeyChecking=accept-new ubuntu@10.20.0.$i 'hostname; curl -sI https://pkgs.k8s.io | head -1'
done
```

**Done when:** the 3 VMs are `RUNNING` with the right IPs, SSH works, and each VM gets an HTTP response from the Internet.

> `make vms` does exactly Stage 2 and then stops. Role: `incus_host`.

### Stage 3: Prepare every node

Roles: `base`, `containerd`, `kube_packages`.

Run this **inside each VM** (`cp1`, `w1`, `w2`), after `sudo -i`:

```bash
set -euo pipefail

# Shared API name
grep -q k8s-api /etc/hosts || echo '10.20.0.10 k8s-api' >> /etc/hosts

# Swap must be off
swapoff -a
sed -i '/\sswap\s/s/^#*/#/' /etc/fstab

# Modules and sysctl for the Pod network
printf 'overlay\nbr_netfilter\n' > /etc/modules-load.d/k8s.conf
modprobe overlay; modprobe br_netfilter
cat > /etc/sysctl.d/k8s.conf <<'EOF'
net.bridge.bridge-nf-call-iptables = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward = 1
EOF
sysctl --system >/dev/null

# Package repositories
apt-get update
apt-get install -y ca-certificates curl gpg
install -d -m 755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.36/deb/Release.key | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes.gpg
chmod a+r /etc/apt/keyrings/*
echo 'deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable' > /etc/apt/sources.list.d/docker.list
echo 'deb [signed-by=/etc/apt/keyrings/kubernetes.gpg] https://pkgs.k8s.io/core:/stable:/v1.36/deb/ /' > /etc/apt/sources.list.d/kubernetes.list
apt-get update

# containerd
apt-get install -y containerd.io
containerd config default > /etc/containerd/config.toml
sed -i 's/SystemdCgroup = false/SystemdCgroup = true/' /etc/containerd/config.toml
grep -q 'SystemdCgroup = true' /etc/containerd/config.toml
systemctl enable containerd
systemctl restart containerd

# kubeadm, kubelet, kubectl; hold the versions
apt-get install -y kubelet=1.36.8-1.1 kubeadm=1.36.8-1.1 kubectl=1.36.8-1.1
apt-mark hold kubelet kubeadm kubectl
systemctl enable kubelet
```

| Action | Why |
|---|---|
| Turn swap off | By default kubelet refuses to run when swap is on |
| `br_netfilter`, `ip_forward` | So that packets between Pods go through iptables and are forwarded |
| `SystemdCgroup = true` | kubelet and containerd must manage resources the same way |
| Rewrite `config.toml` | The one shipped with the Docker package disables CRI, so kubelet could not connect |
| `apt-mark hold` | Prevents `apt upgrade` from upgrading the cluster by accident |

**Done when:** `containerd --version` is 2.x and `kubeadm version -o short` prints `v1.36.8` on all 3 VMs. It is normal for kubelet to keep restarting at this point, because there is no cluster yet.

### Stage 4: Create the control plane

Role: `control_plane`.

**4.1 On `cp1`** (root)
```bash
kubeadm init \
  --kubernetes-version v1.36.8 \
  --control-plane-endpoint k8s-api:6443 \
  --apiserver-advertise-address 10.20.0.10 \
  --pod-network-cidr 10.244.0.0/16
```

**4.2 Let user `ubuntu` on `cp1` use `kubectl`**
```bash
mkdir -p /home/ubuntu/.kube
cp /etc/kubernetes/admin.conf /home/ubuntu/.kube/config
chown -R ubuntu:ubuntu /home/ubuntu/.kube
```

**4.3 Calico**
```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/calico.yaml
kubectl -n kube-system rollout status ds/calico-node --timeout=300s
kubectl get nodes
```
There is no need to edit the IP range in the Calico file: it reads it from the kubeadm configuration.

**Done when:** `cp1` is `Ready` and both `coredns` pods are `Running`.

### Stage 5: Add the workers and connect `kubectl` on the host

Roles: `worker`, `kubeconfig`.

**5.1 Get the join command on `cp1`**
```bash
kubeadm token create --print-join-command
```

**5.2 Run the printed command on `w1` and `w2`** (root). The token expires after 24 hours; if it has expired, run 5.1 again.

**5.3 Add the context to the host**
```bash
cd ~/kubernetes
umask 077
incus exec cp1 -- cat /etc/kubernetes/admin.conf |
  sed -e 's/kubernetes-admin@kubernetes/incus-k8s/g' \
      -e 's/kubernetes-admin/incus-k8s-admin/g' \
      -e 's/name: kubernetes$/name: incus-k8s/' \
      -e 's/cluster: kubernetes$/cluster: incus-k8s/' \
      -e 's#https://k8s-api:6443#https://10.20.0.10:6443#' > .secrets/kubeconfig

cp -a ~/.kube/config ~/.kube/config.bak.$(date +%Y%m%d%H%M%S)
# The new file comes first so it overrides the old incus-k8s entry if the cluster was rebuilt
KUBECONFIG=.secrets/kubeconfig:$HOME/.kube/config kubectl config view --flatten > .secrets/merged
install -m 600 .secrets/merged ~/.kube/config && rm .secrets/merged
kubectl config use-context incus-k8s
kubectl config get-contexts
```

**Done when:** from the host, `kubectl get nodes` shows 3 `Ready` nodes, and `admin@cka` is still in the list of contexts.

### Stage 6: Add-ons

Role: `addons`.

Run from the host, with context `incus-k8s`.

**6.1 Default StorageClass**
```bash
kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.39/deploy/local-path-storage.yaml
kubectl annotate sc local-path storageclass.kubernetes.io/is-default-class=true --overwrite
```

**6.2 metrics-server**
```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.2/components.yaml
kubectl -n kube-system get deploy metrics-server -o yaml | grep -q kubelet-insecure-tls ||
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
```
The `--kubelet-insecure-tls` flag is for labs only; it is needed because the kubelet certificates created by kubeadm are self-signed.

**6.3 MetalLB**
```bash
kubectl apply -f https://raw.githubusercontent.com/metallb/metallb/v0.16.2/config/manifests/metallb-native.yaml
kubectl -n metallb-system rollout status deploy/controller --timeout=180s
kubectl apply -f - <<'EOF'
apiVersion: metallb.io/v1beta1
kind: IPAddressPool
metadata: {name: lab, namespace: metallb-system}
spec:
  addresses: [10.20.0.200-10.20.0.220]
---
apiVersion: metallb.io/v1beta1
kind: L2Advertisement
metadata: {name: lab, namespace: metallb-system}
spec:
  ipAddressPools: [lab]
EOF
```
If the last command reports a webhook error, wait a minute and run it again.

**6.4 Gateway API and Traefik**
```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.1/standard-install.yaml
helm upgrade --install traefik traefik --repo https://traefik.github.io/charts --version 43.3.1 \
  -n traefik --create-namespace --set providers.kubernetesGateway.enabled=true --wait
```

**Done when:**
```bash
kubectl get sc                    # local-path (default)
kubectl top nodes                 # shows numbers, may take 1-2 minutes
kubectl -n traefik get svc        # EXTERNAL-IP in the range 10.20.0.200-220
kubectl get gatewayclass          # ACCEPTED = True
```

### Stage 7: Acceptance checks

`make check` runs the checks below and reports `OK` or `FAIL`.

```bash
kubectl get nodes -o wide
kubectl get pods -A | grep -vE 'Running|Completed'    # only the header line is left

kubectl create ns smoke
kubectl -n smoke create deploy web --image=nginx --replicas=4
kubectl -n smoke expose deploy web --port=80
kubectl -n smoke rollout status deploy/web --timeout=180s
kubectl -n smoke get pods -o wide                     # pods are on both w1 and w2

# DNS and the network between nodes: must print "ok"
kubectl -n smoke run t1 --rm -i --restart=Never --image=busybox -- \
  sh -c 'for i in 1 2 3 4 5 6 7 8; do wget -qO- -T 3 http://web >/dev/null || exit 1; done; echo ok'

# NetworkPolicy: block everything and try again, this time it must print "blocked"
kubectl -n smoke apply -f - <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: deny-all}
spec: {podSelector: {matchLabels: {app: web}}, policyTypes: [Ingress]}
EOF
kubectl -n smoke run t2 --rm -i --restart=Never --image=busybox -- \
  sh -c 'wget -qO- -T 3 http://web >/dev/null && echo "ERROR: not blocked" || echo "blocked"'

kubectl delete ns smoke
```

Then test stop/start and take a snapshot of the clean state:
```bash
incus stop w1 w2 cp1
for n in cp1 w1 w2; do incus snapshot create "$n" clean-1.36; done
incus start cp1 w1 w2
kubectl wait --for=condition=Ready node --all --timeout=300s
```

**Done when:**
- All the checks above pass, and the cluster recovers on its own after being started again.
- A second `make up` changes nothing.
- After rebooting the host once: `incus list` shows the VMs still `STOPPED`, and `make start` works.

## 6. Daily use

| To | Command |
|---|---|
| Start the cluster and wait until it is ready | `make start` |
| Enter a node | `incus exec cp1 -- bash`, or SSH as user `ubuntu` |
| Stop the cluster | `make stop` |
| See RAM and IPs | `incus list` |
| See the free space | `df -h /` |

- **A stopped cluster does not slow the machine down:** it uses no RAM or CPU, only disk space.
- `make start` takes about 1.5 minutes, `make stop` about 10 seconds.
- Right after starting, it is normal for pods to show `Unknown`, `Error` or `CrashLoopBackOff` for about a minute. `make start` waits for this to pass; if you start with `incus start`, you have to wait yourself.
- Stop the cluster properly before shutting the machine down. Avoid `incus stop --force`, because it can corrupt etcd.
- kubeadm certificates expire after 1 year. Upgrading the cluster renews them automatically; or run `kubeadm certs renew all` on `cp1`, then restart `cp1`.

### Snapshots and restore

Always snapshot and restore **all 3 VMs together, while they are stopped**. If you restore only one node, the cluster state will be inconsistent.

```bash
# Take a snapshot
make stop && make snapshot NAME=clean-1.36 && make start

# Restore (loses every change made after the snapshot)
make stop && make restore NAME=clean-1.36 && make start

# Delete an old snapshot to get the space back
for n in cp1 w1 w2; do incus snapshot delete "$n" clean-1.36; done
```

## 7. CKA exercises

Take a snapshot before each exercise and restore it when you finish.

### Exercise 1: Build the cluster yourself
Create empty VMs with Stage 2, then type Stages 3 to 5 yourself, with only the kubernetes.io documentation open.

### Exercise 2: Upgrade 1.36 to 1.37

Start from snapshot `clean-1.36`. While the cluster is on 1.36, do not run `make cluster`: the code already declares 1.37.4.

On `cp1` (root):
```bash
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.37/deb/Release.key | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes.gpg
sed -i 's#/v1.36/#/v1.37/#' /etc/apt/sources.list.d/kubernetes.list
apt-get update
apt-mark unhold kubeadm && apt-get install -y kubeadm=1.37.4-1.1 && apt-mark hold kubeadm
kubeadm upgrade plan
kubeadm upgrade apply v1.37.4
kubectl --kubeconfig /etc/kubernetes/admin.conf drain cp1 --ignore-daemonsets
apt-mark unhold kubelet kubectl && apt-get install -y kubelet=1.37.4-1.1 kubectl=1.37.4-1.1 && apt-mark hold kubelet kubectl
systemctl daemon-reload && systemctl restart kubelet
kubectl --kubeconfig /etc/kubernetes/admin.conf uncordon cp1
```

Then `w1`, followed by `w2`:
1. On the worker: switch the package repository and upgrade `kubeadm` as above, then run `kubeadm upgrade node`.
2. From the host: `kubectl drain w1 --ignore-daemonsets --delete-emptydir-data`.
3. On the worker: upgrade `kubelet` and `kubectl`, then restart kubelet.
4. From the host: `kubectl uncordon w1`.

`kubectl get nodes` must show v1.37.4 on all 3 nodes. Afterwards, restore `clean-1.37` to continue practising.

### Exercise 3: Multi-node control plane (HA)

Do this by hand: the `control_plane` role supports only one node, so do not add `cp2` or `cp3` to `inventory.py`.

1. Stop the workers to free enough RAM: `incus stop w1 w2`. Three control planes need about 7.5 GiB.
2. Create `cp2` (10.20.0.13) and `cp3` (10.20.0.14) as in step 2.4, with 2560 MiB each; do Stage 3 on both, using the same version as the running cluster.
3. On `cp1`: run `kubeadm init phase upload-certs --upload-certs` to get the certificate key (valid for 2 hours), and `kubeadm token create --print-join-command`.
4. On `cp2`, then `cp3`: run the join command with `--control-plane --certificate-key <KEY>` added.
5. When finished, remove the nodes one at a time, `cp3` first: run `kubeadm reset` **on that node** (so it leaves etcd), then `kubectl delete node cp3`, then delete the VM. Repeat with `cp2`.

> **Limitation:** `k8s-api` still points only to `cp1`, so stopping `cp1` cuts off access to the API. Real failover needs kube-vip or HAProxy as well.
> In this exercise, do **not** restore `cp1` alone from a snapshot while `cp2` and `cp3` are still in etcd.

### Exercise 4: Back up and restore etcd
Save the data with `etcdctl snapshot save`, delete a namespace as a test, then restore with `etcdutl snapshot restore`.

### Exercise 5: Break it, then fix it
- Stop kubelet on `w1`.
- Put a mistake in one line of `/etc/kubernetes/manifests/kube-apiserver.yaml`.
- Change the server address in `/etc/kubernetes/kubelet.conf` to a wrong one.
- Scale CoreDNS to 0 replicas.

### Mapping to the CKA curriculum (v1.37)

| Domain | Weight | How this cluster supports it |
|---|---|---|
| Troubleshooting | 30% | Exercise 5, metrics-server |
| Architecture, installation, configuration | 25% | Exercises 1 to 4, Helm |
| Services and networking | 20% | Calico, MetalLB, Traefik, Gateway API, CoreDNS |
| Workloads and scheduling | 15% | 2 workers, metrics-server for HPA |
| Storage | 10% | local-path-provisioner |

## 8. Troubleshooting

| Symptom | Check | Fix |
|---|---|---|
| A VM has no IP | `incus list`, `sudo ufw status` | Run the three `ufw` lines from Stage 1 again |
| A VM has an IP but no Internet access | `incus exec w1 -- curl -I https://pkgs.k8s.io` | Check `ufw route`; Docker can also block FORWARD; try turning off the Cloudflare WARP VPN |
| The pool fails after the machine boots | `incus storage list` | `sudo systemctl restart incus`, then look at `journalctl -u incus` |
| A VM does not start | `incus info cp1 --show-log`, `free -h` | Usually not enough RAM: close some browser tabs |
| SSH reports `Too many authentication failures` | `ssh-add -l` lists many keys | Add `-o IdentitiesOnly=yes` as in step 2.5 |
| A node is `NotReady` | `journalctl -u kubelet -n 50` on that node | Look at containerd, swap and Calico |
| `kubeadm init` hangs while waiting for the API | `crictl ps -a`, `crictl logs <id>` (install `cri-tools` first, the nodes do not have it) | Usually a wrong cgroup or CRI setting in `config.toml` |
| All workers are `NotReady` after moving the VMs to another pool (`incus move`, `incus copy`) | `getent hosts k8s-api` on each node | Incus rewrites `/etc/hosts` on the first start. Add the line `10.20.0.10 k8s-api` back on all three nodes |
| A newly joined node cannot find the API | `getent hosts k8s-api` | Add the line back to `/etc/hosts` |
| `EXTERNAL-IP` is `<pending>` | `kubectl -n metallb-system get pods,ipaddresspool` | Apply the configuration in 6.3 again |
| `/` is almost full | `df -h /`, `incus snapshot list cp1` | Delete old snapshots **before** it fills up; a full disk can corrupt the VMs and the host itself |

To redo kubeadm on a node: run `kubeadm reset -f`, delete `/etc/cni/net.d`, then restart the VM. If you have a snapshot, restoring it is faster and cleaner.

## 9. Complete removal

**This permanently deletes the cluster and every snapshot. The machine owner must confirm first.**

```bash
incus list      # check again, delete only this cluster's VMs
incus delete --force cp1 w1 w2
incus profile delete k8s
incus image list
incus image delete <FINGERPRINT>      # repeat for each of the cluster's images
incus network delete k8sbr0
incus storage delete default
kubectl config delete-context incus-k8s
kubectl config delete-cluster incus-k8s
kubectl config delete-user incus-k8s-admin
```

The sudo part, to run only when `incus storage list` is empty:
```bash
sudo ufw delete allow in on k8sbr0 to any port 67 proto udp
sudo ufw delete allow in on k8sbr0 to any port 53
sudo ufw route delete allow in on k8sbr0
```

## 10. Progress

| Stage | Status | Date | Notes |
|---|---|---|---|
| Remove kind, clean up Docker | Done | 23/12/2026 | `/home` has 60 GB free |
| Clean up `/` (needs sudo) | Not run | | Not required to build the cluster |
| Create the project, write the code | Done | 23/12/2026 | |
| Stage 0: Check the machine | Done | 23/12/2026 | |
| Stage 1: Prepare the host | Done | 23/12/2026 | Run by the machine owner |
| Stage 2: Pool, network, VMs | Done | 23/12/2026 | About 2 minutes |
| Stages 3 to 5: Install the cluster | Done | 23/12/2026 | About 3.5 minutes, 3 nodes on v1.36.8 |
| Stage 6: Add-ons | Done | 23/12/2026 | About 1.5 minutes, Traefik at 10.20.0.200 |
| Stage 7: Acceptance checks | Almost done | 23/12/2026 | Snapshot `clean-1.36`; the host reboot test is left |

## Sources

- [Incus: dir driver](https://linuxcontainers.org/incus/docs/main/reference/storage_dir/), [Incus: firewall and Docker](https://linuxcontainers.org/incus/docs/main/howto/network_bridge_firewalld/)
- [Container runtimes](https://kubernetes.io/docs/setup/production-environment/container-runtimes/), [Upgrading kubeadm](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-upgrade/), [HA with kubeadm](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/high-availability/)
- [Calico requirements](https://docs.tigera.io/calico/latest/getting-started/kubernetes/requirements)
- [CKA curriculum](https://github.com/cncf/curriculum), [Versions used in the exam](https://docs.linuxfoundation.org/tc-docs/certification/tips-cka-and-ckad)
