# 1. Host storage

**Goal:** install Incus and make it keep every VM disk on `/home` instead of `/`.

## The problem

Incus stores its disk files in `/var/lib/incus/disks`. That folder is on the `/` partition, which has only about 9 GB free. Three VMs need more than that. `/home` has the space.

Incus has no simple setting to move that folder, so we use a **bind mount**: Linux makes a folder on `/home` appear at the path Incus uses.

## The layers

![Storage layers](images/storage-layers.svg)

| Word | Meaning |
|---|---|
| **Mount** | Make a filesystem or a folder visible at some path. Nothing is copied. |
| **Mount point** | That path. Here: `/var/lib/incus/disks`. |
| **Bind mount** | A mount whose source is an ordinary folder, not a disk. Both paths show the same files. |
| **Loop device** | A fake disk (`/dev/loopN`) whose contents are stored in one file. |
| **LVM** | Linux software that cuts a disk into flexible volumes. |
| **Thin pool** | An LVM pool where a volume takes real space only when data is written to it. |

You create layers 2 and 3. Incus creates layers 4 to 7.

## Step 1: Install the packages

**Run on: laptop**
```bash
sudo apt-get update
sudo apt-get install -y incus lvm2 thin-provisioning-tools curl openssh-client
```

- `incus` also installs QEMU, which runs the VMs.
- `lvm2` and `thin-provisioning-tools` are needed for the thin pool.

## Step 2: Allow your user to control Incus

**Run on: laptop**
```bash
sudo usermod -aG incus-admin "$USER"
```

`-aG` means *append to group*. Without `-a`, you would be removed from all your other groups.

Log out and log in again: Linux reads your groups only at login. Then check:

**Run on: laptop**
```bash
id -nG | grep -w incus-admin
incus list
```

`incus list` must print an empty table, not a permission error.

> Members of `incus-admin` can become root on the laptop through Incus. Add only yourself.

## Step 3: Check that the folder is empty

**Run on: laptop**
```bash
sudo ls -A /var/lib/incus/disks
```

It must print nothing. A mount **hides** whatever was in the folder before. The hidden files are not deleted, but Incus could no longer find them.

## Step 4: Create the real folder on /home

**Run on: laptop**
```bash
sudo install -d -m 700 /home/incus-disks
```

- `install -d` creates a folder and sets its permissions in one step.
- `700` means only the owner (root) can enter. The files inside are whole VM disks, including the cluster's private keys, so normal users must not read them.

## Step 5: Make the mount permanent

A mount made by hand disappears at reboot. Linux recreates the mounts listed in `/etc/fstab` at every boot, so add one line there.

**Run on: laptop**
```bash
sudo cp -a /etc/fstab "/etc/fstab.bak.$(date +%Y%m%d%H%M%S)"
echo '/home/incus-disks /var/lib/incus/disks none bind,nofail,x-systemd.requires-mounts-for=/home,x-systemd.before=incus.service 0 0' | sudo tee -a /etc/fstab
```

`tee -a` appends. Never use `tee` without `-a` here: it would erase the file.

The line has six fields:

| Field | Value | Meaning |
|---|---|---|
| Source | `/home/incus-disks` | Where the data really is |
| Mount point | `/var/lib/incus/disks` | Where it must appear |
| Type | `none` | A bind mount has no filesystem of its own |
| Options | `bind,...` | See below |
| Dump | `0` | Old backup tool, unused |
| Check order | `0` | Do not run a disk check on it |

| Option | Meaning |
|---|---|
| `bind` | Show a folder at a second path |
| `nofail` | If this mount fails, the laptop still boots |
| `x-systemd.requires-mounts-for=/home` | Mount `/home` first, because the source is on it |
| `x-systemd.before=incus.service` | Finish this mount before Incus starts |

Check the file, then mount it now without a reboot:

**Run on: laptop**
```bash
sudo findmnt --verify
sudo systemctl daemon-reload
sudo mount /var/lib/incus/disks
```

- `findmnt --verify` must report `0 parse errors, 0 errors`. Warnings are fine. If it reports an error, fix `/etc/fstab` before you reboot.
- `daemon-reload` is needed because systemd turns `/etc/fstab` into its own units.
- `mount` needs only the mount point. It reads the rest from `/etc/fstab`.

## Step 6: Prove that the mount works

**Run on: laptop**
```bash
findmnt /var/lib/incus/disks
```

```text
TARGET               SOURCE                       FSTYPE OPTIONS
/var/lib/incus/disks /dev/nvme0n1p8[/incus-disks] ext4   rw,relatime,stripe=32
```

Read `SOURCE` as: partition `nvme0n1p8`, folder `/incus-disks` inside it. That partition is `/home`. Your partition name may differ.

If the command prints nothing, the mount is missing. **Stop here**, or the VM disks will fill `/`.

## Step 7: Create the storage pool

**Run on: laptop**
```bash
incus storage create k8s lvm size=50GiB
```

- `k8s` is the name of the pool.
- `lvm` is the driver. Each VM gets a real block device, and snapshots take about a second.
- `size=50GiB` is the maximum. The file starts almost empty and grows.

This one command created layers 4, 5 and 6. Look at them:

**Run on: laptop**
```bash
sudo ls -lhs /home/incus-disks
sudo losetup -l | grep k8s.img
sudo vgs k8s
sudo lvs k8s
```

| Command | What it shows |
|---|---|
| `ls -lhs` | First column: space really used. Size column: the 50 GiB maximum. |
| `losetup -l` | Which `/dev/loopN` is connected to the file |
| `vgs` | The volume group `k8s` |
| `lvs` | The thin pool, and later one volume per VM. `Data%` is how full it is. |

Incus reconnects the loop device by itself after a reboot. You do not need a line for it in `/etc/fstab`.

## Things to remember

- The three VM disks may grow to 45 GiB in total, and snapshots need space too. If the pool or `/home` becomes full, VMs get write errors. Check with `incus storage info k8s`.
- Deleting files inside a VM does not always make `k8s.img` smaller.
- Never delete or move `k8s.img` by hand. Use `incus storage delete k8s` when no VM uses it.

## Checkpoint

**Run on: laptop**
```bash
findmnt -n -o SOURCE /var/lib/incus/disks | grep incus-disks
incus storage show k8s | grep -E 'driver|status'
```

You must see the `[/incus-disks]` source, `driver: lvm` and `status: Created`.

Next: [2. VM network](02-vm-network.md)
