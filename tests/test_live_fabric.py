"""Live checks for the two-spine/four-leaf EVPN/VXLAN fabric.

Run only after: make up
    RUN_LIVE=1 python -m pytest -q -m live -s
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from typing import Any, Callable

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.getenv("RUN_LIVE") != "1", reason="set RUN_LIVE=1 and deploy the lab"),
]

LAB = "evpn-fabric-lab"
ROUTERS = ("spine1", "spine2", "leaf1", "leaf2", "leaf3", "leaf4")
SPINES = ("spine1", "spine2")
LEAVES = ("leaf1", "leaf2", "leaf3", "leaf4")
EXPECTED_OSPF_NEIGHBORS = {
    "spine1": 4, "spine2": 4,
    "leaf1": 2, "leaf2": 2, "leaf3": 2, "leaf4": 2,
}
EXPECTED_EVPN_PEERS = {
    "spine1": 4, "spine2": 4,
    "leaf1": 2, "leaf2": 2, "leaf3": 2, "leaf4": 2,
}
EXPECTED_VNIS = {
    "leaf1": {"10": "L2", "30": "L2", "1000": "L3", "2000": "L3"},
    "leaf2": {"20": "L2", "40": "L2", "1000": "L3", "2000": "L3"},
    "leaf3": {"10": "L2", "30": "L2", "1000": "L3", "2000": "L3"},
    "leaf4": {"20": "L2", "40": "L2", "1000": "L3", "2000": "L3"},
}
HOST_IPS = {
    "hosta1": "10.10.1.2",
    "hosta3": "10.10.1.3",
    "hosta2": "10.10.2.2",
    "hosta4": "10.10.2.3",
    "hostb1": "10.20.1.2",
    "hostb3": "10.20.1.3",
    "hostb2": "10.20.2.2",
    "hostb4": "10.20.2.3",
    "dual1": "10.10.1.4",
}
TENANT_HOSTS = {
    "TenantA": ["hosta1", "hosta2", "hosta3", "hosta4", "dual1"],
    "TenantB": ["hostb1", "hostb2", "hostb3", "hostb4"],
}
TENANT_PINGS = [
    (source, destination, HOST_IPS[destination])
    for hosts in TENANT_HOSTS.values()
    for source in hosts
    for destination in hosts
    if source != destination
]
MEASURED_FAILOVER_PINGS = (
    ("hosta1", "hosta2", "10.10.2.2"),
    ("hostb1", "hostb2", "10.20.2.2"),
)
ISOLATION_PINGS = (
    ("hosta1", "10.20.1.2"),
    ("hosta1", "10.20.2.2"),
    ("hostb1", "10.10.1.2"),
    ("hostb1", "10.10.2.2"),
    ("dual1", "10.20.1.2"),
)
ANYCAST_GATEWAYS = (
    ("leaf1", "leaf3", "br10", "10.10.1.1/24", "aa:bb:cc:dd:10:01", "hosta1", "hosta3"),
    ("leaf2", "leaf4", "br20", "10.10.2.1/24", "aa:bb:cc:dd:20:01", "hosta2", "hosta4"),
    ("leaf1", "leaf3", "br30", "10.20.1.1/24", "aa:bb:cc:dd:30:01", "hostb1", "hostb3"),
    ("leaf2", "leaf4", "br40", "10.20.2.1/24", "aa:bb:cc:dd:40:01", "hostb2", "hostb4"),
)


ROUTER_LOOPBACKS = {
    "spine1": "172.29.1.1",
    "spine2": "172.29.1.2",
    "leaf1": "172.29.1.3",
    "leaf2": "172.29.1.4",
    "leaf3": "172.29.1.5",
    "leaf4": "172.29.1.6",
}
UNDERLAY_PINGS = [
    (source, destination, ROUTER_LOOPBACKS[destination])
    for source in ROUTERS
    for destination in ROUTERS
    if source != destination
]
VTEP_IPS = ("172.30.1.3", "172.30.1.4", "172.30.1.5", "172.30.1.6")
VTEP_PINGS = [(leaf, ip) for leaf in LEAVES for ip in VTEP_IPS]
HOST_GATEWAYS = tuple(
    (host, ".".join(ip.split(".")[:3]) + ".1") for host, ip in HOST_IPS.items()
)
# (host, leaf whose port to the host is shut, the leaf port name)
DUAL_FAILURE_CASES = (
    ("dual1", "leaf1", "eth5"),
    ("dual1", "leaf3", "eth5"),
)



def _container(node: str) -> str:
    return f"clab-{LAB}-{node}"


def _run(command: list[str], timeout: float = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def _exec(node: str, *args: str) -> subprocess.CompletedProcess[str]:
    return _run(["docker", "exec", _container(node), *args])


def _vtysh(node: str, *commands: str) -> subprocess.CompletedProcess[str]:
    args = ["docker", "exec", _container(node), "vtysh"]
    for command in commands:
        args += ["-c", command]
    return _run(args)


def _wait_until(predicate: Callable[[], Any], what: str, timeout: float = 90, interval: float = 1.0) -> Any:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except Exception as exc:  # keep polling until timeout
            last_error = exc
        time.sleep(interval)
    suffix = f" Last error: {last_error!r}" if last_error else ""
    raise AssertionError(f"Timed out after {timeout:.0f}s waiting for {what}.{suffix}")


def _ping(source: str, destination: str, count: int = 1) -> bool:
    result = _run(
        ["docker", "exec", _container(source), "ping", "-c", str(count), "-W", "2", destination],
        timeout=10,
    )
    return result.returncode == 0


def _all_tenant_pings_ok() -> bool:
    return all(_ping(source, destination) for source, destination, _ in TENANT_PINGS)


def test_ospf_adjacencies_are_full_on_every_router():
    def all_full() -> bool:
        for router in ROUTERS:
            out = _vtysh(router, "show ip ospf neighbor").stdout
            if out.count("Full/") != EXPECTED_OSPF_NEIGHBORS[router]:
                return False
        return True

    _wait_until(all_full, "expected Full OSPF adjacencies on all six routers", timeout=120)


def test_all_evpn_bgp_sessions_are_established():
    def all_established() -> bool:
        for router in ROUTERS:
            out = _vtysh(router, "show bgp summary json")
            if out.returncode != 0:
                return False
            data = json.loads(out.stdout)
            peers = data["l2VpnEvpn"]["peers"]
            if len(peers) != EXPECTED_EVPN_PEERS[router]:
                return False
            if any(peer["state"] != "Established" for peer in peers.values()):
                return False
        return True

    _wait_until(all_established, "all sixteen EVPN BGP sessions Established", timeout=120)


def test_evpn_vni_types_are_present_on_all_leaves():
    def vni_ready() -> bool:
        for leaf, wanted in EXPECTED_VNIS.items():
            out = _vtysh(leaf, "show evpn vni json")
            if out.returncode != 0:
                return False
            got = json.loads(out.stdout)
            if {vni: got.get(vni, {}).get("type") for vni in wanted} != wanted:
                return False
        return True

    _wait_until(vni_ready, "L2/L3 VNI mapping on all four leaves", timeout=90)


def test_anycast_gateway_ip_and_mac_are_shared_by_paired_leaves():
    for leaf_a, leaf_b, bridge, cidr, mac, host_a, host_b in ANYCAST_GATEWAYS:
        for leaf in (leaf_a, leaf_b):
            addr = _exec(leaf, "ip", "-o", "-4", "addr", "show", "dev", bridge)
            assert addr.returncode == 0, addr.stderr
            assert f"inet {cidr}" in addr.stdout, (leaf, bridge, addr.stdout)
            link = _exec(leaf, "ip", "-o", "link", "show", "dev", bridge)
            assert link.returncode == 0, link.stderr
            found = re.search(r"link/ether ([0-9a-f:]+)", link.stdout)
            assert found and found.group(1) == mac, link.stdout
        gateway = cidr.split("/")[0]
        assert _ping(host_a, gateway), f"{host_a} cannot reach anycast gateway {gateway}"
        assert _ping(host_b, gateway), f"{host_b} cannot reach anycast gateway {gateway}"


def test_evpn_multihoming_esi_is_active_on_leaf_pair():
    def esi_ready() -> bool:
        for leaf in ("leaf1", "leaf3"):
            out = _vtysh(leaf, "show evpn es json")
            if out.returncode != 0:
                return False
            entries = json.loads(out.stdout)
            if not any(
                item.get("accessPort") == "mhbond1"
                and item.get("state") == "up"
                and {"local", "remote"} <= set(item.get("flags", []))
                for item in entries
            ):
                return False
        return True

    _wait_until(esi_ready, "EVPN Ethernet Segment up on leaf1 and leaf3", timeout=120)
    for leaf in ("leaf1", "leaf3"):
        entries = json.loads(_vtysh(leaf, "show evpn es json").stdout)
        entry = next(item for item in entries if item.get("accessPort") == "mhbond1")
        assert entry["esi"] == "03:aa:aa:39:00:00:01:00:00:01"


def test_dual_homed_host_bond_is_an_aggregated_lacp_lag():
    proc = _exec("dual1", "cat", "/proc/net/bonding/bond0").stdout
    assert "Bonding Mode: IEEE 802.3ad Dynamic link aggregation" in proc
    assert "LACP active: on" in proc
    assert "LACP rate: fast" in proc
    assert "MII Polling Interval (ms): 100" in proc
    blocks = proc.split("Slave Interface: ")[1:]
    assert len(blocks) == 2, proc
    assert [block.splitlines()[0] for block in blocks] == ["eth1", "eth2"]
    assert all("MII Status: up" in block for block in blocks)
    aggregator_ids = []
    for block in blocks:
        match = re.search(r"Aggregator ID: (\d+)", block)
        assert match, block
        aggregator_ids.append(match.group(1))
    assert len(set(aggregator_ids)) == 1, "host slaves are not sharing one LACP aggregator"

    # Both leaves share the same LACP system identity (but not the ESI system MAC).
    for leaf in ("leaf1", "leaf3"):
        sys_id = _exec(leaf, "cat", "/sys/class/net/mhbond1/bonding/ad_actor_system").stdout.strip()
        assert sys_id == "aa:aa:aa:aa:aa:01"
        leaf_proc = _exec(leaf, "cat", "/proc/net/bonding/mhbond1").stdout
        assert "Bonding Mode: IEEE 802.3ad Dynamic link aggregation" in leaf_proc
        assert "LACP active: on" in leaf_proc
        assert "Aggregator ID:" in leaf_proc

    for iface in ("eth1", "eth2"):
        tx = int(_exec("dual1", "cat", f"/sys/class/net/{iface}/statistics/tx_packets").stdout.strip())
        assert tx > 0, f"{iface} has not transmitted any packets (not active-active)"


@pytest.mark.parametrize(
    ("host", "leaf", "leaf_port"),
    DUAL_FAILURE_CASES,
    ids=[f"{host}-{leaf}:{port}" for host, leaf, port in DUAL_FAILURE_CASES],
)
def test_dual_homed_host_survives_one_access_link_failure(host, leaf, leaf_port, record_property):
    targets = ("10.10.1.1", "10.10.1.2", "10.10.1.3", "10.10.2.2")

    def reachable() -> bool:
        return all(_ping(host, destination) for destination in targets)

    _wait_until(reachable, f"{host} baseline", timeout=90)
    result = _exec(leaf, "ip", "link", "set", "dev", leaf_port, "down")
    assert result.returncode == 0, result.stderr
    started = time.monotonic()
    try:
        _wait_until(reachable, f"{host} to keep working after {leaf}:{leaf_port} down", timeout=30, interval=0.25)
        elapsed = time.monotonic() - started
        print(f"\nObserved dual-homed failover ({host}; {leaf}:{leaf_port} down): {elapsed:.2f}s")
        record_property(f"observed_dual_homed_failover_seconds_{host}_{leaf}", f"{elapsed:.2f}")
    finally:
        _exec(leaf, "ip", "link", "set", "dev", leaf_port, "up")

    _wait_until(reachable, f"{host} after restoring {leaf}:{leaf_port}", timeout=60)

    def bond_restored() -> bool:
        proc = _exec(host, "cat", "/proc/net/bonding/bond0").stdout
        blocks = proc.split("Slave Interface: ")[1:]
        if len(blocks) != 2 or "MII Polling Interval (ms): 100" not in proc:
            return False
        if not all("MII Status: up" in block for block in blocks):
            return False
        ids = [re.search(r"Aggregator ID: (\d+)", block).group(1) for block in blocks if re.search(r"Aggregator ID: (\d+)", block)]
        return len(ids) == 2 and len(set(ids)) == 1

    _wait_until(bond_restored, "both LACP bond members restored and aggregated", timeout=60)


@pytest.mark.parametrize(
    ("source", "destination", "ip"),
    TENANT_PINGS,
    ids=[f"{source}->{destination}" for source, destination, _ in TENANT_PINGS],
)
def test_same_tenant_reachability(source, destination, ip):
    _wait_until(lambda: _ping(source, ip), f"{source} -> {destination} ({ip})", timeout=90)


@pytest.mark.parametrize(
    ("host", "gateway"),
    HOST_GATEWAYS,
    ids=[host for host, _ in HOST_GATEWAYS],
)
def test_each_host_reaches_its_anycast_gateway(host, gateway):
    _wait_until(lambda: _ping(host, gateway), f"{host} -> gateway {gateway}", timeout=90)


@pytest.mark.parametrize(
    ("source", "destination", "ip"),
    UNDERLAY_PINGS,
    ids=[f"{source}->{destination}" for source, destination, _ in UNDERLAY_PINGS],
)
def test_router_loopback_underlay_reachability(source, destination, ip):
    _wait_until(lambda: _ping(source, ip), f"underlay {source} -> {destination} ({ip})", timeout=90)


@pytest.mark.parametrize(("leaf", "vtep"), VTEP_PINGS, ids=[f"{leaf}->{vtep}" for leaf, vtep in VTEP_PINGS])
def test_leaf_reaches_every_vtep_loopback(leaf, vtep):
    _wait_until(lambda: _ping(leaf, vtep), f"leaf {leaf} -> VTEP {vtep}", timeout=90)


@pytest.mark.parametrize("leaf", LEAVES)
def test_evpn_type2_type3_type5_routes_are_visible_on_leaf(leaf):
    def route_types_ok() -> bool:
        out = _vtysh(leaf, "show bgp l2vpn evpn").stdout
        return all(token in out for token in ("[2]:", "[3]:", "[5]:"))

    _wait_until(route_types_ok, f"EVPN Type-2/3/5 routes visible on {leaf}", timeout=120)


def test_tenants_are_isolated_from_each_other():
    _wait_until(lambda: _ping("hosta1", "10.10.2.2"), "tenant A baseline", timeout=90)
    for source, destination in ISOLATION_PINGS:
        assert not _ping(source, destination), f"tenant isolation broken: {source} reached {destination}"


def test_leaf_uplink_failure_fails_over_to_remaining_spine(record_property):
    def measured_baseline() -> bool:
        return all(_ping(source, destination) for source, _, destination in MEASURED_FAILOVER_PINGS)

    _wait_until(measured_baseline, "both tenants before leaf1:eth1 shutdown", timeout=90)
    shutdown = _vtysh("leaf1", "configure terminal", "interface eth1", "shutdown")
    assert shutdown.returncode == 0, shutdown.stderr
    started = time.monotonic()
    try:
        _wait_until(measured_baseline, "both tenants to use leaf1 -> spine2 after shutdown", timeout=45, interval=0.25)
        elapsed = time.monotonic() - started
        print(f"\nObserved leaf-uplink failover time: {elapsed:.2f}s")
        record_property("observed_leaf_uplink_failover_seconds", f"{elapsed:.2f}")
        out = _vtysh("leaf1", "show ip ospf neighbor").stdout
        assert "172.29.1.1" not in out, "OSPF neighbour spine1 should be gone after shutdown"
        _wait_until(_all_tenant_pings_ok, "all tenants during leaf1 uplink failure", timeout=45)
    finally:
        _vtysh("leaf1", "configure terminal", "interface eth1", "no shutdown")

    _wait_until(_all_tenant_pings_ok, "all tenants after restoring leaf1:eth1", timeout=120)

    def recovered() -> bool:
        for router, wanted in EXPECTED_OSPF_NEIGHBORS.items():
            out = _vtysh(router, "show ip ospf neighbor").stdout
            if out.count("Full/") != wanted:
                return False
        return True

    _wait_until(recovered, "full OSPF recovery on all six routers", timeout=120)

def test_spine_failure_keeps_fabric_forwarding(record_property):
    def all_ospf_ok() -> bool:
        for router, wanted in EXPECTED_OSPF_NEIGHBORS.items():
            if _vtysh(router, "show ip ospf neighbor").stdout.count("Full/") != wanted:
                return False
        return True

    def leaves_have_only_spine2() -> bool:
        for leaf in LEAVES:
            out = _vtysh(leaf, "show ip ospf neighbor").stdout
            if out.count("Full/") != 1 or "172.29.1.2" not in out:
                return False
        return True

    def all_bgp_ok() -> bool:
        for router, wanted in EXPECTED_EVPN_PEERS.items():
            out = _vtysh(router, "show bgp summary json")
            if out.returncode != 0:
                return False
            peers = json.loads(out.stdout)["l2VpnEvpn"]["peers"]
            if len(peers) != wanted or any(peer["state"] != "Established" for peer in peers.values()):
                return False
        return True

    _wait_until(all_ospf_ok, "baseline OSPF before spine1 failure", timeout=90)
    _wait_until(_all_tenant_pings_ok, "baseline tenant pings before spine1 failure", timeout=90)

    for iface in ("eth1", "eth2", "eth3", "eth4"):
        result = _vtysh("spine1", "configure terminal", f"interface {iface}", "shutdown")
        assert result.returncode == 0, result.stderr
    started = time.monotonic()
    try:
        _wait_until(leaves_have_only_spine2, "leaves to drop their adjacencies to spine1", timeout=60, interval=0.25)
        _wait_until(_all_tenant_pings_ok, "all tenant pings through spine2 while spine1 is down", timeout=60)
        elapsed = time.monotonic() - started
        print(f"\nObserved spine1 failure recovery time: {elapsed:.2f}s")
        record_property("observed_spine_failure_recovery_seconds", f"{elapsed:.2f}")
        assert _vtysh("spine1", "show ip ospf neighbor").stdout.count("Full/") == 0
    finally:
        for iface in ("eth1", "eth2", "eth3", "eth4"):
            _vtysh("spine1", "configure terminal", f"interface {iface}", "no shutdown")

    _wait_until(all_ospf_ok, "all 16 OSPF adjacencies after restoring spine1", timeout=120)
    _wait_until(all_bgp_ok, "all 16 EVPN BGP sessions after restoring spine1", timeout=120)
    _wait_until(_all_tenant_pings_ok, "all tenant pings after restoring spine1", timeout=120)
