#!/bin/bash
# Acceptance test of the running cluster. Creates and removes namespace "smoke".
set -euo pipefail
k() { kubectl --context incus-k8s "$@"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

k wait --for=condition=Ready node --all --timeout=60s
bad=$(k get pods -A --no-headers | grep -vE 'Running|Completed' || true)
[ -z "$bad" ] || fail "pods not running:"$'\n'"$bad"

trap 'k delete namespace smoke --ignore-not-found --wait=false >/dev/null' EXIT
k create namespace smoke
k -n smoke create deployment web --image=nginx --replicas=4
k -n smoke expose deployment web --port=80
k -n smoke rollout status deployment/web --timeout=180s
nodes=$(k -n smoke get pods -o jsonpath='{range .items[*]}{.spec.nodeName}{"\n"}{end}' | sort -u | wc -l)
[ "$nodes" -ge 2 ] || fail "all pods landed on one node"

k -n smoke run client --image=busybox --restart=Never --command -- sleep 600
k -n smoke wait --for=condition=Ready pod/client --timeout=120s
fetch() { k -n smoke exec client -- wget -qO- -T 3 "$1" >/dev/null 2>&1; }

for ip in $(k -n smoke get pods -l app=web -o jsonpath='{.items[*].status.podIP}'); do
  fetch "http://$ip" || fail "pod $ip is not reachable"
done
fetch http://web || fail "service name does not resolve or answer"

k -n smoke apply -f - <<'YAML'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: deny-all}
spec: {podSelector: {matchLabels: {app: web}}, policyTypes: [Ingress]}
YAML
blocked=
for _ in $(seq 10); do fetch http://web || { blocked=1; break; }; command sleep 1; done
[ -n "$blocked" ] || fail "NetworkPolicy does not block traffic"
echo "OK: nodes, DNS, pod network and NetworkPolicy"
