"""Live checks for the two-spine/two-leaf EVPN/VXLAN fabric.

Run only after: make up
    RUN_LIVE=1 python -m pytest -q -m live -s
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Any, Callable

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.getenv("RUN_LIVE") != "1", reason="set RUN_LIVE=1 and deploy the lab"),
]

LAB = "evpn-fabric-lab"
ROUTERS = ("spine1", "spine2", "leaf1", "leaf2")
TENANT_PINGS = (("hosta1", "hosta2", "10.10.2.2"), ("hostb1", "hostb2", "10.20.2.2"))
# destination when the source is leaf1's local host
ISOLATION_PINGS = (("hosta1", "10.20.1.2"), ("hosta1", "10.20.2.2"))


def _container(node: str) -> str:
    return f"clab-{LAB}-{node}"


def _run(command: list[str], timeout: float = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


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


def _bgp_summary() -> dict[str, Any]:
    result = _vtysh("leaf1", "show bgp summary json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["l2VpnEvpn"]


def test_ospf_adjacencies_are_full_on_every_router():
    # Wait first for the underlay; this is also what makes the iBGP loopbacks reachable.
    def all_full() -> bool:
        for router in ROUTERS:
            out = _vtysh(router, "show ip ospf neighbor").stdout
            full = [line for line in out.splitlines() if "Full/" in line]
            if len(full) != 2:
                return False
        return True

    _wait_until(all_full, "two Full OSPF adjacencies per router", timeout=90)


def test_all_evpn_bgp_sessions_are_established():
    def all_established() -> bool:
        for router in ROUTERS:
            out = _vtysh(router, "show bgp summary json")
            data = json.loads(out.stdout)
            peers = data["l2VpnEvpn"]["peers"]
            if len(peers) != 2 or any(peer["state"] != "Established" for peer in peers.values()):
                return False
        return True

    _wait_until(all_established, "all eight EVPN BGP sessions Established", timeout=90)


def test_evpn_vni_types_are_present_on_both_leaves():
    expected = {
        "leaf1": {"10": "L2", "30": "L2", "1000": "L3", "2000": "L3"},
        "leaf2": {"20": "L2", "40": "L2", "1000": "L3", "2000": "L3"},
    }

    def vni_ready() -> bool:
        for leaf, wanted in expected.items():
            out = _vtysh(leaf, "show evpn vni json")
            if out.returncode != 0:
                return False
            got = json.loads(out.stdout)
            if {vni: got.get(vni, {}).get("type") for vni in wanted} != wanted:
                return False
        return True

    _wait_until(vni_ready, "L2/L3 VNI mapping on both leaves", timeout=60)


def test_both_tenants_reach_each_other_across_leaves():
    for source, dest_host, destination in TENANT_PINGS:
        _wait_until(lambda s=source, d=destination: _ping(s, d), f"{source} -> {destination}", timeout=90)
        assert _ping(dest_host, destination), f"reverse path {dest_host} -> {destination} failed"
        gateway = ".".join(destination.split(".")[:3]) + ".1"
        assert _ping(dest_host, gateway), f"{dest_host} cannot reach its local gateway {gateway}"


def test_tenants_are_isolated_from_each_other():
    _wait_until(lambda: _ping("hosta1", "10.10.2.2"), "tenant A baseline", timeout=60)
    for source, destination in ISOLATION_PINGS:
        assert not _ping(source, destination), f"tenant isolation broken: {source} reached {destination}"


def test_leaf_uplink_failure_fails_over_to_remaining_spine(record_property):
    def baseline() -> bool:
        return all(_ping(source, destination) for source, _, destination in TENANT_PINGS)

    _wait_until(baseline, "both tenants before leaf1:eth1 shutdown", timeout=60)
    shutdown = _vtysh("leaf1", "configure terminal", "interface eth1", "shutdown")
    assert shutdown.returncode == 0, shutdown.stderr
    started = time.monotonic()
    try:
        _wait_until(baseline, "both tenants to use leaf1 -> spine2 after leaf1:eth1 shutdown", timeout=45, interval=0.25)
        elapsed = time.monotonic() - started
        print(f"\nObserved leaf-uplink failover time: {elapsed:.2f}s")
        record_property("observed_leaf_uplink_failover_seconds", f"{elapsed:.2f}")
        out = _vtysh("leaf1", "show ip ospf neighbor").stdout
        assert "172.29.1.1" not in out, "OSPF neighbour spine1 should be gone after shutdown"
    finally:
        _vtysh("leaf1", "configure terminal", "interface eth1", "no shutdown")

    _wait_until(baseline, "both tenants after restoring leaf1:eth1", timeout=90)

    def ospf_recovered() -> bool:
        out = _vtysh("leaf1", "show ip ospf neighbor").stdout
        return "172.29.1.1" in out and "172.29.1.2" in out and out.count("Full/") == 2

    _wait_until(ospf_recovered, "OSPF recovery on leaf1", timeout=90)
