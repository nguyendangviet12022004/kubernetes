"""Let kubectl on this computer reach the cluster."""

from pathlib import Path
from shlex import quote

from pyinfra import host, inventory
from pyinfra.api import deploy

from library.kube import ensure

SCRIPT = Path(__file__).parent / "files" / "merge.sh"


@deploy("kubeconfig")
def kubeconfig():
    first = inventory.get_group("control_plane")[0]
    context = host.data.kube_context
    ensure(
        name="Add the cluster to ~/.kube/config",
        probe=f"kubectl --context {context} --request-timeout=5s get --raw /readyz",
        want=["ok"],
        commands=[f"bash {quote(str(SCRIPT))} {first.name} {first.data.ssh_hostname} {context}"],
    )
    ensure(
        name="Wait until every node is Ready",
        probe=f"kubectl --context {context} --request-timeout=5s wait"
        " --for=condition=Ready node --all --timeout=1s && echo all-ready",
        want=["all-ready"],
        commands=[
            f"kubectl --context {context} wait --for=condition=Ready node --all --timeout=300s"
        ],
    )
