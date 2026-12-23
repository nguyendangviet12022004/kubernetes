# 4. Kubernetes with kubeadm

**Goal:** turn the three VMs into one cluster.

| Part | Where | What happens |
|---|---|---|
| A | `cp1`, `w1`, `w2` | Prepare the operating system, install containerd and the Kubernetes packages |
| B | `cp1` | Create the control plane, then the Pod network |
| C | `w1`, `w2` | Join the cluster |

What each program does:

| Program | Job |
|---|---|
| **containerd** | Runs containers |
| **kubelet** | Agent on every node. Asks containerd to run the Pods assigned to its node. |
| **kubeadm** | Creates, joins and upgrades a cluster. It is a setup tool, not a service. |
| **kubectl** | Client that sends requests to the API server |

---

# Part A: prepare every node

Do part A completely on `cp1`, then on `w1`, then on `w2`. For each one:

```text
ssh cp1
sudo -i
```

`sudo -i` opens a root shell. All commands in part A need root.

## A1. Name of the API server

**Run on: cp1, w1, w2 (root)**
```bash
echo '10.20.0.10 k8s-api' >> /etc/hosts
getent hosts k8s-api
```

Nodes will talk to `k8s-api` instead of a fixed address. If you add more control plane nodes later, you only change where this name points. This choice cannot easily be changed after the cluster exists.

## A2. Swap must be off

**Run on: cp1, w1, w2 (root)**
```bash
swapoff -a
sed -i '/\sswap\s/s/^#*/#/' /etc/fstab
cat /proc/swaps
```

By default the kubelet does not start when swap is on. `swapoff` turns it off now. The `sed` line comments swap out in `/etc/fstab`, so it stays off after a reboot. This image has no swap, so the last command prints only a header.

## A3. Kernel modules

**Run on: cp1, w1, w2 (root)**
```bash
printf 'overlay\nbr_netfilter\n' > /etc/modules-load.d/k8s.conf
modprobe overlay
modprobe br_netfilter
lsmod | grep -E '^(overlay|br_netfilter)'
```

| Module | Needed for |
|---|---|
| `overlay` | Container images: stacks read-only layers into one filesystem |
| `br_netfilter` | Lets firewall rules see packets that cross a bridge. Service addresses depend on those rules. |

`modprobe` loads a module now. The file loads it at every boot.

## A4. Network settings of the kernel

**Run on: cp1, w1, w2 (root)**
```bash
cat > /etc/sysctl.d/k8s.conf <<'EOF'
net.bridge.bridge-nf-call-iptables = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward = 1
EOF
sysctl --system > /dev/null
sysctl net.ipv4.ip_forward net.bridge.bridge-nf-call-iptables
```

`ip_forward` lets the node pass on packets that are not for itself. Every packet to or from a Pod is like that. Both values must be `1`. The `bridge` settings exist only after A3.

## A5. Package repositories

**Run on: cp1, w1, w2 (root)**
```bash
apt-get update
apt-get install -y ca-certificates curl
install -d -m 755 /etc/apt/keyrings

curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
curl -fsSL https://pkgs.k8s.io/core:/stable:/v1.36/deb/Release.key -o /etc/apt/keyrings/kubernetes.asc
chmod 644 /etc/apt/keyrings/*.asc

echo 'deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable' \
  > /etc/apt/sources.list.d/docker.list
echo 'deb [arch=amd64 signed-by=/etc/apt/keyrings/kubernetes.asc] https://pkgs.k8s.io/core:/stable:/v1.36/deb/ /' \
  > /etc/apt/sources.list.d/kubernetes.list
apt-get update
```

- The `.asc` files are public keys. `signed-by` tells apt which key must have signed the packages of each repository.
- We take containerd from Docker's repository because Ubuntu 24.04 ships version 1.6, which is too old.
- Each Kubernetes minor version has its own repository. To upgrade to 1.37 you must change `v1.36` in this file.

## A6. containerd

**Run on: cp1, w1, w2 (root)**
```bash
apt-get install -y containerd.io=2.4.3-1~ubuntu.24.04~noble

cat > /etc/containerd/config.toml <<'EOF'
version = 3

[plugins.'io.containerd.cri.v1.runtime'.containerd.runtimes.runc]
  runtime_type = 'io.containerd.runc.v2'

  [plugins.'io.containerd.cri.v1.runtime'.containerd.runtimes.runc.options]
    # kubelet and containerd must use the same cgroup driver
    SystemdCgroup = true
EOF

systemctl enable containerd
systemctl restart containerd
containerd config dump | grep SystemdCgroup
```

- **Cgroups** are how Linux limits the CPU and RAM of a group of processes. systemd already manages them, and kubeadm sets the kubelet to work through systemd. `SystemdCgroup = true` makes containerd do the same. If they differ, Pods restart for no clear reason.
- We replace the file from the package because that one disables CRI, the interface the kubelet uses to talk to containerd.

The last command must print `SystemdCgroup = true`.

## A7. kubelet, kubeadm and kubectl

**Run on: cp1, w1, w2 (root)**
```bash
apt-get install -y kubelet=1.36.8-1.1 kubeadm=1.36.8-1.1 kubectl=1.36.8-1.1
apt-mark hold kubelet kubeadm kubectl
systemctl enable kubelet
kubeadm version -o short
```

`hold` stops `apt upgrade` from changing these packages. A cluster must be upgraded in a fixed order, not by accident.

The kubelet now restarts every few seconds. That is normal: it has no configuration until the node belongs to a cluster.

**Leave the VM with `exit` twice, and repeat part A on the next node.**

---

# Part B: create the control plane

## B1. kubeadm init

**Run on: cp1 (root)**
```bash
kubeadm init \
  --kubernetes-version v1.36.8 \
  --control-plane-endpoint k8s-api:6443 \
  --apiserver-advertise-address 10.20.0.10 \
  --pod-network-cidr 10.244.0.0/16
```

| Option | Meaning |
|---|---|
| `--kubernetes-version` | Exact version of the control plane |
| `--control-plane-endpoint` | The name every node and client uses for the API |
| `--apiserver-advertise-address` | The address on which this API server is reached |
| `--pod-network-cidr` | Range for Pod addresses. It must not overlap with 10.20.0.0/24. |

It takes one or two minutes and ends with `Your Kubernetes control-plane has initialized successfully!`.

What it created on `cp1`:

| Path | Content |
|---|---|
| `/etc/kubernetes/pki/` | Certificates and private keys of the cluster |
| `/etc/kubernetes/manifests/` | Four **static Pods**: etcd, API server, controller manager, scheduler. The kubelet runs every file it finds here, without the API server. |
| `/etc/kubernetes/*.conf` | kubeconfig files, explained in [guide 5](05-kubeconfig.md) |
| `/var/lib/etcd/` | The cluster's database |

If it fails, fix the cause, run `kubeadm reset -f`, and run `kubeadm init` again.

## B2. Allow the user `ubuntu` to use kubectl

**Run on: cp1 (root)**
```bash
install -d -o ubuntu -g ubuntu /home/ubuntu/.kube
install -m 600 -o ubuntu -g ubuntu /etc/kubernetes/admin.conf /home/ubuntu/.kube/config
```

`admin.conf` belongs to root and only root can read it. These commands give `ubuntu` a private copy at the place where kubectl looks. [Guide 5](05-kubeconfig.md) explains the details.

## B3. The Pod network (Calico)

Look at the node first. Leave the root shell with `exit`, so that you are the user `ubuntu`:

**Run on: cp1 (ubuntu)**
```bash
kubectl get nodes
```

`cp1` is `NotReady`: kubeadm does not install a Pod network. Install Calico:

**Run on: cp1 (ubuntu)**
```bash
kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/calico.yaml
kubectl -n kube-system rollout status ds/calico-node --timeout=300s
kubectl wait --for=condition=Ready node/cp1 --timeout=120s
```

You do not edit the Pod range in this file. Calico reads it from the kubeadm configuration stored in the cluster.

How a packet travels from a Pod on `w1` to a Pod on `w2`:

1. The Pod sends it through its own virtual cable (`caliXXXX`) to `w1`.
2. `w1` has a route: *the block 10.244.x.x/26 is behind 10.20.0.12, use `tunl0`*.
3. `tunl0` wraps the packet inside another IP packet addressed to `w2`. This is **IP-in-IP**.
4. The outer packet crosses the bridge `k8sbr0` like any other VM traffic.
5. `w2` unwraps it and delivers it to the Pod.

So the VM network never needs to know Pod addresses. After part C you can see these routes with `ip route | grep tunl0`.

---

# Part C: join the workers

## C1. Get the join command

**Run on: cp1 (root)**
```bash
kubeadm token create --print-join-command
```

```text
kubeadm join k8s-api:6443 --token <TOKEN> --discovery-token-ca-cert-hash sha256:<HASH>
```

| Part | Protects |
|---|---|
| `--token` | The cluster: only a node with a valid token may join. It expires after 24 hours. |
| `--discovery-token-ca-cert-hash` | The node: it checks that it is talking to the real cluster |

## C2. Run it on each worker

Paste **your own output** from C1 on `w1`, then on `w2`, as root (`ssh w1`, `sudo -i`). It must end with `This node has joined the cluster`.

## Checkpoint

**Run on: cp1 (ubuntu)**
```bash
kubectl wait --for=condition=Ready node --all --timeout=180s
kubectl -n kube-system rollout status ds/calico-node --timeout=300s
kubectl get nodes -o wide
kubectl get pods -A
```

You must see three nodes in state `Ready` with version `v1.36.8`, and every Pod `Running`. `ROLES` is `<none>` for workers. That is normal: it is only a label.

| Problem | Look at |
|---|---|
| `kubeadm init` stops while waiting for the control plane | `journalctl -u kubelet -n 50`, and A6 |
| Join fails with a timeout or an unknown host | `getent hosts k8s-api` on the worker, and A1 |
| Join fails with an expired token | Repeat C1 |
| Node stays `NotReady` | `kubectl -n kube-system get pods -o wide`: is `calico-node` running there? |

**Optional, for CKA practice:** the exam expects you to know `crictl`, which shows containers even when the API server is down. It is not installed by these packages.

```text
apt-get install -y cri-tools
crictl --runtime-endpoint unix:///run/containerd/containerd.sock ps
```

Next: [5. kubeconfig and permissions](05-kubeconfig.md)
