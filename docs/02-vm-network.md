# 2. VM network

**Goal:** a private network where the VMs reach each other, the laptop and the Internet.

## Three networks

A Kubernetes cluster uses three address ranges. Mixing them up is the most common source of confusion.

![Three networks](images/networks.svg)

This guide creates only the first one. They must not overlap with each other or with your Wi-Fi network. Check:

**Run on: laptop**
```bash
ip route
```

No line may contain `10.20.0.`, `10.244.` or `10.96.`.

## How the VM network works

| Part | What it is |
|---|---|
| **Bridge** `k8sbr0` | A network switch made of software. The laptop owns the address 10.20.0.1 on it. |
| **Tap device** `tapXXXX` | A virtual cable. Incus plugs one end into the bridge and the other into a VM. |
| **DHCP** | Gives each VM its address. Incus runs a small server (`dnsmasq`) for it. |
| **DNS** | The same `dnsmasq` answers name lookups at 10.20.0.1. |
| **NAT** | Rewrites outgoing packets so they appear to come from the laptop. Your router does not know the 10.20.0.0/24 range, so replies would be lost without it. |

## Step 1: Create the bridge

**Run on: laptop**
```bash
incus network create k8sbr0 \
  ipv4.address=10.20.0.1/24 \
  ipv4.nat=true \
  ipv4.dhcp.ranges=10.20.0.50-10.20.0.150 \
  ipv6.address=none
```

| Setting | Meaning |
|---|---|
| `ipv4.address=10.20.0.1/24` | The laptop's address on the bridge, and the size of the network (`/24` = 10.20.0.0 to 10.20.0.255) |
| `ipv4.nat=true` | Turn NAT on |
| `ipv4.dhcp.ranges` | Automatic addresses come only from .50 to .150. This keeps .10 to .14 for our nodes and .200 to .220 for load balancers. |
| `ipv6.address=none` | No IPv6, to keep the lab simple |

How the whole range is used:

| Addresses | Used for |
|---|---|
| 10.20.0.1 | Laptop: gateway, DHCP and DNS |
| 10.20.0.10 to .12 | `cp1`, `w1`, `w2`, fixed |
| 10.20.0.50 to .150 | Any other VM, automatic |
| 10.20.0.200 to .220 | LoadBalancer Services ([guide 6](06-addons.md)) |

## Step 2: Open the firewall

Check whether the laptop's firewall is on:

**Run on: laptop**
```bash
sudo ufw status
```

If it says `inactive`, skip this step. If it says `active`, it blocks the VMs until you add three rules:

**Run on: laptop**
```bash
sudo ufw allow in on k8sbr0 to any port 67 proto udp
sudo ufw allow in on k8sbr0 to any port 53
sudo ufw route allow in on k8sbr0
```

| Rule | Without it |
|---|---|
| Port 67/udp (DHCP) | VMs get no IP address |
| Port 53 (DNS) | VMs have an address but cannot resolve names |
| `route allow` | VMs reach the laptop but not the Internet |

The first two rules are for packets **to** the laptop. The third is for packets that pass **through** the laptop to somewhere else. Linux filters these separately (chains `INPUT` and `FORWARD`).

`in on k8sbr0` limits every rule to the VM network. Nothing is opened to your Wi-Fi.

> **Docker on the same laptop:** Docker drops all forwarded packets by default. The third rule also solves that, because it accepts packets from `k8sbr0` before Docker's default applies.

## Who can reach whom

| From | To | Works? | Why |
|---|---|---|---|
| Laptop | VM | Yes | The laptop has an interface on the bridge |
| VM | VM | Yes | Same bridge |
| VM | Internet | Yes | NAT |
| Another device on your Wi-Fi | VM | No | It has no route to 10.20.0.0/24 |

Changing Wi-Fi does not change any VM address. The bridge does not depend on Wi-Fi.

## Checkpoint

**Run on: laptop**
```bash
ip -br addr show k8sbr0
ip route | grep k8sbr0
incus network show k8sbr0 | grep ipv4
```

You must see `10.20.0.1/24` and a route for `10.20.0.0/24`. The bridge state is `DOWN` until the first VM is connected. That is normal.

Next: [3. Virtual machines](03-virtual-machines.md)
