# 1. Host storage

**Goal:** install Incus and create the pool that holds the VM disks.

## How it works

A **storage pool** is the place where Incus keeps VM disks. This lab uses the simplest kind, the `dir` driver: every VM disk is an ordinary file in a folder on `/`.

```text
partition /  ->  /var/lib/incus/storage-pools/default  ->  one disk file per VM
```

There is nothing to mount and nothing to add to `/etc/fstab`.

| | `dir` (used here) | `lvm`, `zfs` |
|---|---|---|
| Setup | None | A separate disk, partition or image file |
| Creating or restoring a snapshot | Copies the whole disk: slower | Almost instant |
| Space for a snapshot | A full copy of the data in the VM | Only what changed |

## Step 1: Install the packages

**Run on: laptop**
```bash
sudo apt-get update
sudo apt-get install -y incus curl openssh-client
```

`incus` also installs QEMU, which runs the VMs.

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

## Step 3: Create the storage pool

**Run on: laptop**
```bash
incus storage create default dir
```

- `default` is the name of the pool.
- `dir` is the driver.

Only root can read the folder. The files inside are whole VM disks, including the cluster's private keys.

## Things to remember

- Each VM disk can grow to 15 GiB. Each snapshot adds up to the same again. If `/` becomes full, the VMs get write errors **and the laptop itself has problems**. Check with `df -h /`, and delete old snapshots.
- Deleting files inside a VM does not always make its disk file smaller.
- Never delete or move files in `/var/lib/incus` by hand. Use the `incus` commands.

## Checkpoint

**Run on: laptop**
```bash
incus storage show default | grep -E 'driver|status'
```

You must see `driver: dir` and `status: Created`.

Next: [2. VM network](02-vm-network.md)
