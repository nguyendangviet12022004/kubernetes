#!/bin/bash
# Wait until the cluster has really recovered from a boot. Usage: wait-ready.sh <boot time, epoch seconds>
# Right after a boot the API still shows the old "Ready" status, so look for fresh node heartbeats.
set -euo pipefail
booted=$1
deadline=$((SECONDS + 420))
k() { kubectl --context incus-k8s --request-timeout=5s "$@"; }

stale_nodes() {
  k -n kube-node-lease get lease -o jsonpath='{range .items[*]}{.metadata.name} {.spec.renewTime}{"\n"}{end}' |
    while read -r node renewed; do
      [ "$(date -d "$renewed" +%s)" -gt "$booted" ] || echo "node/$node"
    done
}
# Only the cluster's own pods: a broken exercise must not block the start
unready_pods() {
  for ns in kube-system metallb-system local-path-storage traefik; do
    k -n "$ns" get pods --no-headers 2>/dev/null |
      awk -v ns="$ns" '$3 != "Completed" { split($2, r, "/"); if (r[1] != r[2] || $3 != "Running") print ns "/" $1 }'
  done
}

good=0
waiting="API server"
while [ "$SECONDS" -lt "$deadline" ]; do
  if k get --raw /readyz >/dev/null 2>&1 && waiting=$(stale_nodes && unready_pods) && [ -z "$waiting" ]; then
    good=$((good + 1))
    # Three clean looks in a row, so a pod about to restart is not missed
    [ "$good" -lt 3 ] || { echo "cluster is ready"; exit 0; }
  else
    good=0
  fi
  command sleep 5
done
echo "not ready after 7 minutes:" >&2
echo "$waiting" >&2
exit 1
