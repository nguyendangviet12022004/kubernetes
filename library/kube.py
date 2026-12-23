"""Ansible: library/. Run cluster changes only when a probe shows they are missing."""

from pyinfra import host
from pyinfra.facts.server import Command
from pyinfra.operations import server


def ensure(name: str, probe: str, want: list[str], commands: list[str]):
    """Run `commands` unless the output of `probe` already contains every string in `want`."""
    current = host.get_fact(Command, command=f"{probe} 2>/dev/null || true") or ""
    if all(text in current for text in want):
        return
    server.shell(name=name, commands=commands)
