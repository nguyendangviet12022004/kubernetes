"""Storage, metrics, load balancer, Ingress and Gateway API."""

from pathlib import Path
from shlex import quote

from pyinfra import host
from pyinfra.api import deploy

from library.kube import ensure

POOL = Path(__file__).parent / "files" / "metallb-pool.yaml"
RAW = "https://raw.githubusercontent.com"
GITHUB = "https://github.com"


@deploy("Add-ons")
def addons():
    data = host.data
    kubectl = f"kubectl --context {data.kube_context}"
    helm = f"helm --kube-context {data.kube_context} -n traefik"

    ensure(
        name="local-path-provisioner",
        probe=f"{kubectl} -n local-path-storage get deploy local-path-provisioner -o yaml",
        want=[f"local-path-provisioner:{data.local_path_version}"],
        commands=[
            f"{kubectl} apply -f {RAW}/rancher/local-path-provisioner/"
            f"{data.local_path_version}/deploy/local-path-storage.yaml"
        ],
    )
    ensure(
        name="Default StorageClass",
        probe=f"{kubectl} get storageclass local-path",
        want=["(default)"],
        commands=[
            f"{kubectl} annotate storageclass local-path --overwrite"
            " storageclass.kubernetes.io/is-default-class=true"
        ],
    )

    # The kubelet certificates kubeadm makes are self-signed, hence the extra flag
    patch = (
        '[{"op":"add","path":"/spec/template/spec/containers/0/args/-",'
        '"value":"--kubelet-insecure-tls"}]'
    )
    ensure(
        name="metrics-server",
        probe=f"{kubectl} -n kube-system get deploy metrics-server"
        " -o jsonpath='{.spec.template.spec.containers[0]}'",
        want=[f"metrics-server:{data.metrics_server_version}", "--kubelet-insecure-tls"],
        commands=[
            f"{kubectl} apply -f {GITHUB}/kubernetes-sigs/metrics-server/releases/download/"
            f"{data.metrics_server_version}/components.yaml",
            f"{kubectl} -n kube-system patch deploy metrics-server --type=json -p {quote(patch)}",
        ],
    )

    ensure(
        name="MetalLB",
        probe=f"{kubectl} -n metallb-system get deploy controller -o yaml",
        want=[f"controller:{data.metallb_version}"],
        commands=[
            f"{kubectl} apply -f {RAW}/metallb/metallb/{data.metallb_version}"
            "/config/manifests/metallb-native.yaml"
        ],
    )
    # The MetalLB webhook answers a little after the rollout, so retry
    pool = POOL.read_text().replace("METALLB_RANGE", data.metallb_range)
    ensure(
        name="MetalLB address pool",
        probe=f"{kubectl} -n metallb-system get ipaddresspool,l2advertisement -o yaml",
        want=[data.metallb_range, "kind: L2Advertisement"],
        commands=[
            f"{kubectl} -n metallb-system rollout status deploy/controller --timeout=180s",
            f"for i in $(seq 12); do printf %s {quote(pool)} | {kubectl} apply -f - && exit 0; "
            "sleep 5; done; exit 1",
        ],
    )

    ensure(
        name="Gateway API CRDs",
        probe=f"{kubectl} get crd gateways.gateway.networking.k8s.io -o yaml",
        want=[f"bundle-version: {data.gateway_api_version}"],
        commands=[
            f"{kubectl} apply --server-side -f {GITHUB}/kubernetes-sigs/gateway-api/releases/"
            f"download/{data.gateway_api_version}/standard-install.yaml"
        ],
    )
    ensure(
        name="Traefik",
        probe=f"{helm} list --deployed -o json",
        want=[f"traefik-{data.traefik_chart_version}"],
        commands=[
            f"{helm} upgrade --install traefik traefik --create-namespace"
            " --repo https://traefik.github.io/charts"
            f" --version {data.traefik_chart_version}"
            " --set providers.kubernetesGateway.enabled=true --wait --timeout 5m"
        ],
    )
