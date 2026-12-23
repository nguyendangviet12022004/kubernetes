"""kubeadm init and the pod network, on the first control plane node."""

from pyinfra import host
from pyinfra.api import deploy
from pyinfra.facts.files import File
from pyinfra.operations import server

from library.kube import ensure

ADMIN_CONF = "/etc/kubernetes/admin.conf"
KUBECTL = f"kubectl --kubeconfig {ADMIN_CONF}"


@deploy("Control plane")
def control_plane():
    data = host.data

    if not host.get_fact(File, path=ADMIN_CONF):
        server.shell(
            name="kubeadm init",
            commands=[
                "kubeadm init"
                f" --kubernetes-version v{data.kube_version}"
                f" --control-plane-endpoint {data.api_name}:6443"
                f" --apiserver-advertise-address {data.ssh_hostname}"
                f" --pod-network-cidr {data.pod_cidr}",
                f"install -d -o {data.ssh_user} -g {data.ssh_user} /home/{data.ssh_user}/.kube",
                f"install -m 600 -o {data.ssh_user} -g {data.ssh_user} {ADMIN_CONF} "
                f"/home/{data.ssh_user}/.kube/config",
            ],
        )

    calico = "https://raw.githubusercontent.com/projectcalico/calico"
    ensure(
        name="Calico",
        probe=f"{KUBECTL} -n kube-system get ds calico-node -o yaml",
        want=[f"node:{data.calico_version}"],
        commands=[
            f"{KUBECTL} apply -f {calico}/{data.calico_version}/manifests/calico.yaml",
            f"{KUBECTL} -n kube-system rollout status ds/calico-node --timeout=300s",
        ],
    )
