# 6. Add-ons

**Goal:** add the parts that a cloud provider normally gives you.

| Add-on | Without it |
|---|---|
| local-path-provisioner | PersistentVolumeClaims stay `Pending` |
| metrics-server | `kubectl top` and autoscaling do not work |
| MetalLB | Services of type LoadBalancer stay `<pending>` |
| Gateway API | The API server does not know the `Gateway` and `HTTPRoute` types |
| Traefik | Ingress and Gateway objects exist, but nothing handles the traffic |

Everything here runs from the laptop, with the context `incus-k8s`.

**If a `rollout status` command times out,** the nodes are usually still downloading images. Look at the events, for example `kubectl -n metallb-system get events --sort-by=.lastTimestamp`. If the last step of a Pod is `Pulling image`, wait and run only the `rollout status` line again. While MetalLB starts, the warning `secret "memberlist" not found` is normal: its controller creates that secret.

## 1. Storage: local-path-provisioner

**Run on: laptop**
```bash
kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/v0.0.39/deploy/local-path-storage.yaml
kubectl annotate storageclass local-path storageclass.kubernetes.io/is-default-class=true --overwrite
kubectl -n local-path-storage rollout status deploy/local-path-provisioner --timeout=600s
kubectl get storageclass
```

- When a Pod uses a claim, this program creates a folder for it on the node, under `/opt/local-path-provisioner`.
- The annotation makes it the **default** class: claims that name no class use it. The list must show `local-path (default)`.
- `WaitForFirstConsumer` means a claim stays `Pending` until a Pod uses it. That is correct, not an error.
- The data is on one node only. A Pod with such a volume cannot move to another node.

## 2. Metrics: metrics-server

**Run on: laptop**
```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.2/components.yaml
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n kube-system rollout status deploy/metrics-server --timeout=600s
```

metrics-server asks every kubelet for its numbers over HTTPS. On a kubeadm cluster the kubelets use self-signed certificates, so it refuses them. `--kubelet-insecure-tls` turns that check off. Use it only in a lab.

Run the patch only once. Each run adds the option again.

## 3. LoadBalancer addresses: MetalLB

**Run on: laptop**
```bash
kubectl apply -f https://raw.githubusercontent.com/metallb/metallb/v0.16.2/config/manifests/metallb-native.yaml
kubectl -n metallb-system rollout status deploy/controller --timeout=600s
kubectl -n metallb-system rollout status ds/speaker --timeout=600s
```

Now tell it which addresses it may use:

**Run on: laptop**
```bash
kubectl apply -f - <<'EOF'
apiVersion: metallb.io/v1beta1
kind: IPAddressPool
metadata:
  name: lab
  namespace: metallb-system
spec:
  addresses: ["10.20.0.200-10.20.0.220"]
---
apiVersion: metallb.io/v1beta1
kind: L2Advertisement
metadata:
  name: lab
  namespace: metallb-system
spec:
  ipAddressPools: [lab]
EOF
```

If this fails with a `webhook` error, wait 30 seconds and run it again. MetalLB was not ready yet.

How it works:
1. You create a Service of type LoadBalancer. MetalLB gives it a free address, for example 10.20.0.200.
2. The laptop asks on the bridge: *who has 10.20.0.200?* This question is called **ARP**.
3. One node answers with its own hardware address, so the traffic goes to that node.
4. kube-proxy on that node forwards it to a Pod.

This is why the pool must be inside 10.20.0.0/24 and outside the DHCP range from [guide 2](02-vm-network.md). Otherwise a VM could get the same address.

## 4. Gateway API types

**Run on: laptop**
```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.1/standard-install.yaml
```

This installs only definitions (CRDs), no running program. `--server-side` is needed because some of them are too large for a normal `apply`.

## 5. Ingress and Gateway controller: Traefik

Install Helm if `helm version` does not work:

**Run on: laptop**
```bash
cd "$(mktemp -d)"
curl -fsSLO https://get.helm.sh/helm-v4.1.0-linux-amd64.tar.gz
curl -fsSL https://get.helm.sh/helm-v4.1.0-linux-amd64.tar.gz.sha256sum | sha256sum --check
tar xzf helm-v4.1.0-linux-amd64.tar.gz
sudo install -m 755 linux-amd64/helm /usr/local/bin/helm
```

**Run on: laptop**
```bash
helm upgrade --install traefik traefik \
  --repo https://traefik.github.io/charts --version 43.3.1 \
  --namespace traefik --create-namespace \
  --set providers.kubernetesGateway.enabled=true \
  --wait --timeout 10m
```

| Option | Meaning |
|---|---|
| `upgrade --install` | Install it, or update it if it is already there |
| `--version` | Version of the chart, not of Traefik itself |
| `providers.kubernetesGateway.enabled` | Traefik handles Ingress by default. This adds Gateway API. |
| `--wait` | Return only when it is running |

## Checkpoint

**Run on: laptop**
```bash
kubectl get storageclass
kubectl -n traefik get service traefik
kubectl get ingressclass,gatewayclass
until kubectl top nodes 2>/dev/null; do command sleep 5; done
```

You must see:
- `local-path (default)`
- An `EXTERNAL-IP` for Traefik between 10.20.0.200 and .220
- An IngressClass `traefik`, and a GatewayClass `traefik` with `ACCEPTED` = `True`
- CPU and memory numbers for three nodes, after a minute at most

**Port to remember:** a `Gateway` for this Traefik must use listener port **8000** for HTTP. That is Traefik's internal port. Clients still connect to port 80 of the external address. [Guide 7](07-verify-and-operate.md) has a complete example.

Next: [7. Verify and operate](07-verify-and-operate.md)
