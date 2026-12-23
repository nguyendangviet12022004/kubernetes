from ipaddress import ip_address, ip_interface

import inventory
from group_data import all as settings
from library.incus import config_changes


def in_range(ip, text):
    low, high = map(ip_address, text.split("-"))
    return low <= ip <= high


def test_vm_addresses_are_unique_and_do_not_overlap_other_ranges():
    addresses = [ip_address(data["ssh_hostname"]) for _, data in inventory.k8s]
    gateway = ip_interface(settings.network_gateway)
    assert len(set(addresses)) == len(addresses)
    for ip in addresses:
        assert ip in gateway.network and ip != gateway.ip
        assert not in_range(ip, settings.network_dhcp)
        assert not in_range(ip, settings.metallb_range)


def test_kube_version_matches_its_repository():
    assert settings.kube_version.startswith(settings.kube_minor + ".")


def test_config_changes_returns_only_differences():
    assert config_changes({"a": "1", "b": "2"}, {"a": "1", "b": "3", "c": "4"}) == {
        "b": "3",
        "c": "4",
    }
