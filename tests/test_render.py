from __future__ import annotations

from pathlib import Path

import yaml

from evpnlab.render import render_all


def test_topology_has_expected_nodes_and_links(rendered):
    topology = yaml.safe_load((rendered / "evpn-fabric.clab.yml").read_text())
    nodes = topology["topology"]["nodes"]
    assert set(nodes) == {
        "spine1", "spine2", "leaf1", "leaf2", "leaf3", "leaf4",
        "hosta1", "hosta2", "hosta3", "hosta4", "hostb1", "hostb2", "hostb3", "hostb4",
        "dual1",
    }
    assert len(topology["topology"]["links"]) == 18
    assert all(node["kind"] == "linux" for node in nodes.values())


def test_topology_bind_sources_exist(rendered):
    topology = yaml.safe_load((rendered / "evpn-fabric.clab.yml").read_text())
    for node in topology["topology"]["nodes"].values():
        for bind in node["binds"]:
            source = bind.split(":", 1)[0]
            assert (rendered / source).is_file(), source


def test_spine_is_route_reflector_and_learns_leaf_peers(rendered):
    conf = (rendered / "nodes" / "spine1" / "frr.conf").read_text()
    assert "neighbor OVERLAY route-reflector-client" in conf
    assert "neighbor 172.29.1.3 peer-group OVERLAY" in conf
    assert "neighbor 172.29.1.4 peer-group OVERLAY" in conf
    assert "interface lo1" not in conf


def test_leaf_has_evpn_vnis_and_symmetric_irb(rendered):
    conf = (rendered / "nodes" / "leaf1" / "frr.conf").read_text()
    assert "vni 10" in conf
    assert "vni 30" in conf
    assert "advertise-all-vni" in conf
    assert "vrf TenantA\n vni 1000" in conf
    assert "router bgp 65000 vrf TenantA" in conf
    assert "advertise ipv4 unicast" in conf
    assert "route-target export 65000:1000" in conf
    assert "network 172.30.1.3/32 area 0.0.0.0" in conf
    assert "neighbor OVERLAY route-reflector-client" not in conf


def test_leaf_bootstrap_builds_vxlan_and_vrf_data_plane(rendered):
    script = (rendered / "nodes" / "leaf1" / "bootstrap.sh").read_text()
    assert "ip link add TenantA type vrf table 100" in script
    assert "ip link add TenantB type vrf table 200" in script
    assert "type vxlan id 10 local 172.30.1.3 dstport 4789 nolearning" in script
    assert "ip link add name vni10 type vxlan" in script
    assert "ip link set dev eth3 master br10" in script
    assert "ip link set dev eth4 master br30" in script
    assert "type vxlan id 1000 local 172.30.1.3" in script
    assert "ip link set dev br1000 master TenantA" in script


def test_host_bootstrap_configures_data_address_and_default_route(rendered):
    script = (rendered / "nodes" / "hosta1" / "bootstrap.sh").read_text()
    assert "ip addr add 10.10.1.2/24 dev eth1" in script
    assert "ip route add default via 10.10.1.1" in script


def test_render_is_deterministic(inventory, tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    render_all(inventory, first)
    render_all(inventory, second)
    files = sorted(p.relative_to(first) for p in first.rglob("*") if p.is_file())
    assert files
    for rel in files:
        assert (first / rel).read_bytes() == (second / rel).read_bytes()


def test_anycast_gateway_service_is_shared_by_paired_leaves(inventory):
    by_vni = {}
    for leaf_name, leaf in inventory["leaves"].items():
        for service in leaf["services"]:
            by_vni.setdefault(service["vni"], []).append((leaf_name, service))
    for vni in (10, 20, 30, 40):
        occurrences = by_vni[vni]
        assert len(occurrences) == 2
        first = occurrences[0][1]
        for _, other in occurrences[1:]:
            assert other["name"] == first["name"]
            assert other["tenant"] == first["tenant"]
            assert other["ipv4"] == first["ipv4"]
            assert other["mac"] == first["mac"]



def test_evpn_multihoming_esi_is_configured_on_both_leaves(rendered):
    for leaf in ("leaf1", "leaf3"):
        conf = (rendered / "nodes" / leaf / "frr.conf").read_text()
        assert "interface mhbond1" in conf
        assert "evpn mh es-df-pref 101" in conf
        assert "evpn mh es-id 1" in conf
        assert "evpn mh es-sys-mac aa:aa:39:00:00:01" in conf
        assert "evpn mh uplink" in conf
    assert "evpn mh es-id" not in (rendered / "nodes" / "leaf2" / "frr.conf").read_text()


def test_leaf_and_dual_host_bootstraps_build_the_bond_data_plane(rendered):
    leaf = (rendered / "nodes" / "leaf1" / "bootstrap.sh").read_text()
    assert "ip link add dev mhbond1 type bond mode 802.3ad miimon 100 lacp_rate fast xmit_hash_policy layer3+4" in leaf
    assert "echo aa:aa:aa:aa:aa:01 > /sys/class/net/mhbond1/bonding/ad_actor_system" in leaf
    assert "ip link set dev eth5 master mhbond1" in leaf
    assert "ip link set dev mhbond1 master br10" in leaf
    host = (rendered / "nodes" / "dual1" / "bootstrap.sh").read_text()
    assert "ip link add dev bond0 type bond\n" in host
    assert "echo 4 > /sys/class/net/bond0/bonding/mode" in host
    assert "echo fast > /sys/class/net/bond0/bonding/lacp_rate" in host
    assert "echo 100 > /sys/class/net/bond0/bonding/miimon" in host
    assert "ip link set dev eth1 master bond0" in host
    assert "ip link set dev eth2 master bond0" in host
    assert "ip addr add 10.10.1.4/24 dev bond0" in host
    assert "ip route add default via 10.10.1.1" in host


def test_dual_homed_host_attachments_are_rendered_in_topology(rendered):
    topology = yaml.safe_load((rendered / "evpn-fabric.clab.yml").read_text())
    endpoints = {endpoint for link in topology["topology"]["links"] for endpoint in link["endpoints"]}
    assert {"dual1:eth1", "dual1:eth2", "leaf1:eth5", "leaf3:eth5"} <= endpoints


def test_dual_homed_host_needs_two_attachments(inventory):
    import copy
    from evpnlab.inventory import validate_inventory

    broken = copy.deepcopy(inventory)
    broken["dual_homed_hosts"]["dual1"]["attachments"] = broken["dual_homed_hosts"]["dual1"]["attachments"][:1]
    assert any("at least two leaf attachments" in e for e in validate_inventory(broken))
