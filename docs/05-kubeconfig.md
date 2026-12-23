# 5. kubeconfig and permissions

**Goal:** use `kubectl` from the laptop, and understand which file gives which power.

## What a kubeconfig is

A text file that tells kubectl where the cluster is and who you are. It has three lists:

| List | Answers | Contains |
|---|---|---|
| `clusters` | Where? | API address, and the CA certificate used to check the server |
| `users` | Who? | A client certificate and its **private key** |
| `contexts` | Which pair? | One cluster + one user, under a short name |

`current-context` says which pair is used when you do not choose one.

There is no password. **Whoever can read the file can act as that user.** So its permissions matter.

## Which file kubectl uses

It takes the first one that applies:
1. `--kubeconfig FILE` on the command line
2. The variable `KUBECONFIG`
3. `~/.kube/config` of the user who **runs** the command

Rule 3 explains a common surprise: `sudo kubectl` looks in `/root/.kube/config`, not in yours.

With no file at all, kubectl tries `localhost:8080` and says `connection refused`. That message nearly always means "no kubeconfig", not "the cluster is down".

## The files kubeadm created

All are in `/etc/kubernetes/`, owned by root with mode `600`.

| File | Used by | Power |
|---|---|---|
| `admin.conf` | You | Full administrator, through RBAC |
| `super-admin.conf` | Emergencies | Full administrator, **ignores RBAC**. Never copy it. |
| `kubelet.conf` | The kubelet of that node | Only what the node needs |
| `controller-manager.conf`, `scheduler.conf` | Those two components | Only what they need |

Workers have only `kubelet.conf`. That is why `kubectl` does not work on `w1` and `w2`. Keep it that way.

## How a file becomes a permission

Two separate systems are involved:

| System | Question | Controlled by |
|---|---|---|
| Linux file permissions | Who may read the file? | `chown`, `chmod` |
| Kubernetes RBAC | What may this identity do? | Roles and bindings |

For `admin.conf`:
1. The certificate says: user `kubernetes-admin`, group `kubeadm:cluster-admins`.
2. The ClusterRoleBinding `kubeadm:cluster-admins` connects that group to the ClusterRole `cluster-admin`.
3. `cluster-admin` allows everything.

See it yourself:

**Run on: cp1 (ubuntu)**
```bash
kubectl auth whoami
kubectl get clusterrolebinding kubeadm:cluster-admins -o wide
kubectl auth can-i '*' '*'
```

## The copy on cp1

In guide 4 you ran:

```text
install -d -o ubuntu -g ubuntu /home/ubuntu/.kube
install -m 600 -o ubuntu -g ubuntu /etc/kubernetes/admin.conf /home/ubuntu/.kube/config
```

`install` copies a file and sets its owner and mode in one step.

| Part | Why |
|---|---|
| A copy, not `chmod 644` on the original | `644` would let every user on the node become administrator |
| `-o ubuntu -g ubuntu` | Root made the copy, so without this `ubuntu` could not read it |
| `-m 600` | Only the owner can read and write it |

Check it:

**Run on: cp1 (ubuntu)**
```bash
ls -l ~/.kube/config
```

```text
-rw------- 1 ubuntu ubuntu 5635 ... /home/ubuntu/.kube/config
```

## Access from the laptop

### Step 1: Install kubectl

Skip this if `kubectl version --client` already works. The client may be one minor version older or newer than the cluster.

**Run on: laptop**
```bash
cd "$(mktemp -d)"
curl -fsSLO https://dl.k8s.io/release/v1.36.8/bin/linux/amd64/kubectl
echo "$(curl -fsSL https://dl.k8s.io/release/v1.36.8/bin/linux/amd64/kubectl.sha256)  kubectl" | sha256sum --check
sudo install -m 755 kubectl /usr/local/bin/kubectl
```

### Step 2: Download the file

**Run on: laptop**
```bash
cd ~/kubernetes
umask 077
ssh cp1 'sudo cat /etc/kubernetes/admin.conf' > .secrets/admin.conf
```

`umask 077` makes new files in this terminal readable only by you, from the first moment.

### Step 3: Change the address and the names

Two things in the file do not fit the laptop:

- The address is `https://k8s-api:6443`. The laptop does not know that name.
- The names `kubernetes` and `kubernetes-admin` are the same for every kubeadm cluster. They would collide as soon as you have two.

**Run on: laptop**
```bash
cd ~/kubernetes
sed -e 's/kubernetes-admin@kubernetes/incus-k8s/g' \
    -e 's/kubernetes-admin/incus-k8s-admin/g' \
    -e 's/name: kubernetes$/name: incus-k8s/' \
    -e 's/cluster: kubernetes$/cluster: incus-k8s/' \
    -e 's#server: https://.*#server: https://10.20.0.10:6443#' \
    .secrets/admin.conf > .secrets/laptop.conf
kubectl --kubeconfig .secrets/laptop.conf get nodes
```

| Name | Before | After |
|---|---|---|
| Context | `kubernetes-admin@kubernetes` | `incus-k8s` |
| User | `kubernetes-admin` | `incus-k8s-admin` |
| Cluster | `kubernetes` | `incus-k8s` |

These are only labels inside the file. The identity is in the certificate, which did not change.

Using the IP address works because kubeadm wrote it into the API server's certificate, together with `k8s-api`. An address that is not in the certificate gives an `x509` error.

### Step 4: Merge it into ~/.kube/config

Do not simply copy over `~/.kube/config`: that would erase your access to other clusters.

**Run on: laptop**
```bash
cd ~/kubernetes
mkdir -p ~/.kube
[ ! -f ~/.kube/config ] || cp -a ~/.kube/config ~/.kube/config.bak.$(date +%Y%m%d%H%M%S)
KUBECONFIG=.secrets/laptop.conf:$HOME/.kube/config kubectl config view --flatten > .secrets/merged.conf
install -m 600 .secrets/merged.conf ~/.kube/config
rm .secrets/admin.conf .secrets/laptop.conf .secrets/merged.conf
kubectl config use-context incus-k8s
```

- `KUBECONFIG=a:b` makes kubectl read both files as one. If both contain the same name, the first file wins.
- `--flatten` writes the certificates into the output, so the result does not depend on other files.
- The `rm` line removes the extra copies of the administrator key.

## Checkpoint

**Run on: laptop**
```bash
ls -l ~/.kube/config
kubectl config get-contexts
kubectl get nodes
```

The file mode is `-rw-------`, the `*` is next to `incus-k8s`, your older contexts are still listed, and three nodes are `Ready`.

| Error | Meaning |
|---|---|
| `localhost:8080 ... connection refused` | No kubeconfig for this user. Did you use `sudo`? |
| `open /etc/kubernetes/admin.conf: permission denied` | `KUBECONFIG` points to root's file. Use your own copy. |
| `x509: certificate signed by unknown authority` | The file belongs to an older cluster. Repeat steps 2 to 4. |
| `Forbidden` | The file works, but RBAC does not allow this action |
| `i/o timeout` or `no route to host` | The VMs are off, or the address is wrong |

The certificate in this file expires after one year. `kubeadm certs renew all` on `cp1`, or a cluster upgrade, creates a new `admin.conf`. Then repeat the copies on `cp1` and on the laptop.

Next: [6. Add-ons](06-addons.md)
