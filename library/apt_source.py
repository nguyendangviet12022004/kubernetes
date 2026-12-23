"""Ansible: library/. Add a signed APT repository and refresh the index when it is new."""

from pyinfra.operations import apt, files


def apt_source(label: str, key_url: str, repo: str):
    keyring = f"/etc/apt/keyrings/{label}.asc"
    files.directory(name=f"{label}: keyring folder", path="/etc/apt/keyrings", mode="755")
    files.download(name=f"{label}: signing key", src=key_url, dest=keyring, mode="644")
    source = apt.repo(
        name=f"{label}: repository",
        src=f"deb [arch=amd64 signed-by={keyring}] {repo}",
        filename=label,
    )
    apt.update(name=f"{label}: refresh package index", _if=source.did_change)
