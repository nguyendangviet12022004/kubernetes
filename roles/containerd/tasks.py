"""Container runtime, from the Docker repository (Ubuntu's own package is too old)."""

from pathlib import Path

from pyinfra.api import deploy
from pyinfra.operations import apt, files, systemd

from library.apt_source import apt_source

FILES = Path(__file__).parent / "files"


@deploy("containerd")
def containerd():
    apt_source(
        label="docker",
        key_url="https://download.docker.com/linux/ubuntu/gpg",
        repo="https://download.docker.com/linux/ubuntu noble stable",
    )
    apt.packages(name="Install containerd", packages=["containerd.io"])
    config = files.put(
        name="Configure containerd",
        src=str(FILES / "config.toml"),
        dest="/etc/containerd/config.toml",
    )
    systemd.service(name="Start containerd", service="containerd", running=True, enabled=True)
    systemd.service(
        name="Restart containerd",
        service="containerd",
        restarted=True,
        _if=config.did_change,
    )
