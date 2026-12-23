"""Ansible: library/. Incus facts and operations that only change what differs."""

import json
from shlex import quote

from pyinfra import host
from pyinfra.api import FactBase, operation

LIST_COMMANDS = {
    "storage": "incus storage list",
    "network": "incus network list",
    "profile": "incus profile list",
    "instance": "incus list",
}


class IncusObjects(FactBase):
    """All objects of one kind, keyed by name."""

    default = dict

    def command(self, kind):
        return f"{LIST_COMMANDS[kind]} --format json"

    def process(self, output):
        return {item["name"]: item for item in json.loads("\n".join(output))}


def config_changes(current: dict, wanted: dict) -> dict:
    return {key: value for key, value in wanted.items() if current.get(key) != value}


def _pairs(config: dict) -> str:
    return " ".join(quote(f"{key}={value}") for key, value in config.items())


@operation()
def storage(pool: str, driver: str, size: str):
    """Create a storage pool. An existing pool is left alone."""
    if pool in host.get_fact(IncusObjects, kind="storage"):
        host.noop(f"storage pool {pool} exists")
        return
    yield f"incus storage create {quote(pool)} {quote(driver)} size={quote(size)}"


@operation()
def network(bridge: str, config: dict):
    """Create a bridge, or update the settings that differ."""
    current = host.get_fact(IncusObjects, kind="network").get(bridge)
    if current is None:
        yield f"incus network create {quote(bridge)} {_pairs(config)}"
        return
    changes = config_changes(current["config"], config)
    if not changes:
        host.noop(f"network {bridge} is up to date")
        return
    yield f"incus network set {quote(bridge)} {_pairs(changes)}"


@operation()
def profile(profile: str, config: dict, devices: dict):
    """Create a profile with its devices, or update the config that differs."""
    current = host.get_fact(IncusObjects, kind="profile").get(profile)
    if current is None:
        yield f"incus profile create {quote(profile)}"
        current = {"config": {}, "devices": {}}
    changes = config_changes(current["config"], config)
    missing = {name: spec for name, spec in devices.items() if name not in current["devices"]}
    if not changes and not missing:
        host.noop(f"profile {profile} is up to date")
        return
    for name, spec in missing.items():
        options = {key: value for key, value in spec.items() if key != "type"}
        yield (
            f"incus profile device add {quote(profile)} {quote(name)} {spec['type']} "
            f"{_pairs(options)}"
        )
    if changes:
        yield f"incus profile set {quote(profile)} {_pairs(changes)}"


@operation()
def instance(instance: str, image: str, profile: str, ip: str, memory: str):
    """Create and start a VM. A VM that exists is started if it is stopped."""
    current = host.get_fact(IncusObjects, kind="instance").get(instance)
    if current is None:
        yield (
            f"incus init {quote(image)} {quote(instance)} --vm --profile {quote(profile)} "
            f"--config limits.memory={quote(memory)} --device eth0,ipv4.address={quote(ip)} "
            "</dev/null"
        )
    elif current["status"] == "Running":
        host.noop(f"{instance} is running")
        return
    yield f"incus start {quote(instance)}"
