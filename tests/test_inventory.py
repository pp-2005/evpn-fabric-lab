from __future__ import annotations

import copy

from evpnlab.inventory import validate_inventory


def test_valid_inventory_has_no_errors(inventory):
    assert validate_inventory(inventory) == []


def test_underlay_links_are_reciprocal(inventory):
    leaves = inventory["leaves"]
    for leaf in leaves.values():
        for iface in leaf["interfaces"].values():
            peer = inventory["spines"][iface["peer"]]["interfaces"][iface["peer_interface"]]
            assert peer["peer"] == next(k for k, v in leaves.items() if leaf is v)
            assert peer["peer_interface"] == next(k for k, v in leaf["interfaces"].items() if v is iface)


def test_every_host_has_a_matching_gateway_service(inventory):
    for leaf in inventory["leaves"].values():
        for svc in leaf["services"]:
            host = inventory["hosts"][svc["host"]]
            assert host["leaf_interface"] not in leaf["interfaces"]
            assert host["gateway"] == svc["ipv4"].split("/")[0]
            assert host["tenant"] == svc["tenant"]
            assert host["vlan"] == svc["vlan"]


def test_duplicate_l2_vni_is_rejected(inventory):
    broken = copy.deepcopy(inventory)
    broken["leaves"]["leaf2"]["services"][0]["vni"] = 10
    errors = validate_inventory(broken)
    assert any("vni 10 conflicts" in e for e in errors)


def test_wrong_host_gateway_is_rejected(inventory):
    broken = copy.deepcopy(inventory)
    broken["hosts"]["hosta1"]["gateway"] = "10.10.1.254"
    errors = validate_inventory(broken)
    assert any("gateway must be 10.10.1.1" in e for e in errors)


def test_unknown_tenant_is_rejected(inventory):
    broken = copy.deepcopy(inventory)
    broken["leaves"]["leaf1"]["services"][0]["tenant"] = "TenantZ"
    assert any("unknown tenant" in e for e in validate_inventory(broken))


def test_non_reciprocal_underlay_peer_is_rejected(inventory):
    broken = copy.deepcopy(inventory)
    broken["spines"]["spine1"]["interfaces"]["eth1"]["peer"] = "leaf2"
    errors = validate_inventory(broken)
    assert any("not reciprocal" in e or "not found" in e for e in errors)


def test_lacp_system_mac_must_differ_from_esi_sys_mac(inventory):
    broken = copy.deepcopy(inventory)
    esi = broken["dual_homed_hosts"]["dual1"]["esi"]
    esi["lacp_system_mac"] = esi["sys_mac"]
    assert any("lacp_system_mac must differ from sys_mac" in e for e in validate_inventory(broken))
