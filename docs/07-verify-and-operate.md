# 7. Verify and operate

**Goal:** prove that every part works, then learn to stop, start and restore the cluster.

All commands run on the laptop.

## Part A: test everything

### 1. Create a test application

**Run on: laptop**
```bash
kubectl create namespace smoke
kubectl -n smoke apply -f - <<'EOF'
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: data}
spec:
  accessModes: [ReadWriteOnce]
  resources: {requests: {storage: 100Mi}}
---
apiVersion: v1
kind: Pod
metadata: {name: disk, labels: {app: disk}}
spec:
  initContainers:
  - name: write
    image: busybox
    command: [sh, -c, "echo hello from the volume > /data/index.html"]
    volumeMounts: [{name: data, mountPath: /data}]
  containers:
  - name: nginx
    image: nginx
    volumeMounts: [{name: data, mountPath: /usr/share/nginx/html}]
  volumes:
  - name: data
    persistentVolumeClaim: {claimName: data}
---
apiVersion: v1
kind: Service
metadata: {name: disk}
spec:
  selector: {app: disk}
  ports: [{port: 80}]
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: disk}
spec:
  rules:
  - host: ingress.lab
    http:
      paths:
      - path: /
        pathType: Prefix
        backend: {service: {name: disk, port: {number: 80}}}
---
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata: {name: gw}
spec:
  gatewayClassName: traefik
  listeners: [{name: web, protocol: HTTP, port: 8000}]
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: disk}
spec:
  parentRefs: [{name: gw}]
  hostnames: [gateway.lab]
  rules:
  - backendRefs: [{name: disk, port: 80}]
EOF
kubectl -n smoke wait --for=condition=Ready pod/disk --timeout=300s
kubectl -n smoke get pvc
```

The claim must be `Bound`. This proves the storage works.

### 2. Reach it from the laptop

**Run on: laptop**
```bash
LB=$(kubectl -n traefik get service traefik -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
command sleep 5
curl -s -H 'Host: ingress.lab' "http://$LB/"
curl -s -H 'Host: gateway.lab' "http://$LB/"
```

Both must print `hello from the volume`. This proves MetalLB, Traefik, Ingress and Gateway API. The `Host` header replaces a real DNS name.

### 3. Test DNS and traffic between nodes

**Run on: laptop**
```bash
kubectl -n smoke create deployment web --image=nginx --replicas=4
kubectl -n smoke expose deployment web --port=80
kubectl -n smoke rollout status deployment/web --timeout=300s
kubectl -n smoke get pods -l app=web -o wide
kubectl -n smoke run client --image=busybox --restart=Never --command -- sleep 600
kubectl -n smoke wait --for=condition=Ready pod/client --timeout=300s

for ip in $(kubectl -n smoke get pods -l app=web -o jsonpath='{.items[*].status.podIP}'); do
  kubectl -n smoke exec client -- wget -qO- -T 3 "http://$ip" > /dev/null && echo "$ip ok"
done
kubectl -n smoke exec client -- wget -qO- -T 3 http://web > /dev/null && echo "service name ok"
```

The Pods run on both `w1` and `w2`, so four `ok` lines prove the network between nodes. The last line proves DNS and Services.

### 4. Test NetworkPolicy

**Run on: laptop**
```bash
kubectl -n smoke apply -f - <<'EOF'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: deny-all}
spec:
  podSelector: {matchLabels: {app: web}}
  policyTypes: [Ingress]
EOF
command sleep 5
kubectl -n smoke exec client -- wget -qO- -T 3 http://web > /dev/null || echo "blocked, as expected"
```

### 5. Clean up

**Run on: laptop**
```bash
kubectl delete namespace smoke
```

## Part B: stop and start

**Stop.** The VMs shut down normally, and all their RAM is returned:

**Run on: laptop**
```bash
incus stop w1 w2 cp1
incus list
```

Do not use `--force`. It is like pulling the power cable, and can damage the etcd database.

**Start:**

**Run on: laptop**
```bash
incus start cp1 w1 w2
```

Then wait about 1.5 minutes. During the first minute:
- `kubectl` says `connection refused`: the API server is still starting.
- `kubectl get nodes` may show `Ready` too early. That is the old status, saved before the shutdown.
- Pods show `Unknown`, `Error` or `CrashLoopBackOff`. They recover without help.

Watch until every Pod is `Running` and complete (`1/1`). Stop watching with Ctrl+C:

```text
kubectl get pods -A --watch
```

Addresses do not change: the VMs, Services and Traefik keep theirs. Pod addresses can change.

## Part C: snapshots

A snapshot lets you break the cluster and go back in seconds. Two rules:
- Stop the VMs first, so that etcd is not in the middle of a write.
- Always snapshot and restore **all three VMs together**. Otherwise the nodes disagree about the state of the cluster.

**Create:**

**Run on: laptop**
```bash
incus stop w1 w2 cp1
for vm in cp1 w1 w2; do incus snapshot create "$vm" clean-1.36; done
incus start cp1 w1 w2
```

**Restore.** Everything done after the snapshot is lost:

**Run on: laptop**
```bash
incus stop w1 w2 cp1
for vm in cp1 w1 w2; do incus snapshot restore "$vm" clean-1.36; done
incus start cp1 w1 w2
```

List them with `incus snapshot list cp1`. Delete one with `incus snapshot delete cp1 clean-1.36`, for each VM.

## Part D: after a reboot of the laptop

The VMs stay off, because of `boot.autostart=false`. Check the mount before you start them:

**Run on: laptop**
```bash
findmnt /var/lib/incus/disks
incus storage list
```

The source must contain `[/incus-disks]` and the pool state must be `CREATED`. If the mount is missing:

```text
sudo mount /var/lib/incus/disks
sudo systemctl restart incus
```

## Shortcuts in this repo

| By hand | Shortcut |
|---|---|
| Part A | `make check` (without storage, Ingress and Gateway) |
| Part B | `make stop`, `make start` (waits until the cluster is ready) |
| Part C | `make snapshot NAME=x`, `make restore NAME=x` |
