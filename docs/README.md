# Build this cluster by hand, from zero

These guides rebuild the exact cluster in this repo using plain Linux commands. No Ansible, no pyinfra.

![The cluster](images/cluster.svg)

## Order

| # | Guide | Result |
|---|---|---|
| 1 | [Host storage](01-host-storage.md) | Incus installed, a pool for the VM disks |
| 2 | [VM network](02-vm-network.md) | A private network with Internet access |
| 3 | [Virtual machines](03-virtual-machines.md) | `cp1`, `w1`, `w2` running, `ssh cp1` works |
| 4 | [Kubernetes with kubeadm](04-kubernetes-kubeadm.md) | Three nodes in state `Ready` |
| 5 | [kubeconfig and permissions](05-kubeconfig.md) | `kubectl` works from the laptop |
| 6 | [Add-ons](06-addons.md) | Storage, metrics, LoadBalancer, Ingress, Gateway API |
| 7 | [Verify and operate](07-verify-and-operate.md) | Tests, start, stop, snapshots |

Do them in order. Each guide ends with a **Checkpoint**. Do not continue until it passes.

## Before you start

You need:
- Ubuntu 26.04 on the laptop, and a user that can run `sudo`.
- CPU virtualization turned on: `ls /dev/kvm` must print `/dev/kvm`.
- About 6 GiB of free RAM (`free -h`, column `available`).
- About 50 GB free on `/` (`df -h /`), more if you keep several snapshots.

Every command block says where to run it:

| Label | Meaning |
|---|---|
| **Run on: laptop** | Your normal user, in `bash` |
| **Run on: cp1 (root)** | Inside that VM, after `ssh cp1` and `sudo -i` |
| **Run on: cp1, w1, w2 (root)** | The same commands on each of the three VMs |

On the laptop, type `bash` first if your shell is `zsh`. The commands are written for bash.

> **The cluster in this repo already exists.** Following these guides while it exists fails with "already exists" errors. To practise from zero, first remove it with section 9 of [RUNBOOK.md](../RUNBOOK.md). That deletes the cluster and its snapshots for good.

## Fixed values

| Thing | Value |
|---|---|
| VMs | `cp1` 10.20.0.10, `w1` 10.20.0.11, `w2` 10.20.0.12 |
| VM network | 10.20.0.0/24, bridge `k8sbr0`, laptop is 10.20.0.1 |
| Pod network | 10.244.0.0/16 |
| Service network | 10.96.0.0/12 (kubeadm default) |
| LoadBalancer addresses | 10.20.0.200 to 10.20.0.220 |
| Kubernetes | 1.36.8 |
| containerd | 2.4.3 |
| Calico | v3.33.1 |
