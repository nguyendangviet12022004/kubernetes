"""Join a worker, with a token created at run time and never written to disk."""

from pyinfra import host, inventory
from pyinfra.api import deploy
from pyinfra.api.exceptions import DeployError
from pyinfra.facts.files import File
from pyinfra.operations import python, server


def join_cluster():
    first = inventory.get_group("control_plane")[0]
    ok, output = first.run_shell_command(
        "kubeadm token create --print-join-command", _sudo=True, print_output=False
    )
    if not ok:
        raise DeployError(f"no join command from {first.name}: {output.stderr}")
    server.shell(name="kubeadm join", commands=[output.stdout.strip()])


@deploy("Worker")
def worker():
    if not host.get_fact(File, path="/etc/kubernetes/kubelet.conf"):
        python.call(name="Join the cluster", function=join_cluster)
