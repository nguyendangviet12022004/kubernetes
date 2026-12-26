"""kubelet, kubeadm and kubectl, pinned to one version."""

from pyinfra import host
from pyinfra.api import deploy
from pyinfra.operations import apt, systemd

from library.apt_source import apt_source


@deploy("Kubernetes packages")
def kube_packages():
    repo = f"https://pkgs.k8s.io/core:/stable:/v{host.data.kube_minor}/deb/"
    apt_source(label="kubernetes", key_url=f"{repo}Release.key", repo=f"{repo} /")

    packages = [
        f"{name}={host.data.kube_version}-1.1" for name in ("kubelet", "kubeadm", "kubectl")
    ]
    apt.packages(name="Install Kubernetes packages", packages=packages)
    apt.hold(name="Hold Kubernetes packages", packages=packages)
    # None leaves the run state to kubeadm; pyinfra supports it but its type hint omits it
    systemd.service(
        name="Enable kubelet",
        service="kubelet",
        running=None,  # pyright: ignore[reportArgumentType]
        enabled=True,
    )
