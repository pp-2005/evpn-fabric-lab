"""Inventory loading and validation for the EVPN/VXLAN fabric."""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from typing import Any

import yaml

IFNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")
MAC_RE = re.compile(r"^(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$")


class InventoryError(ValueError):
    """Raised when the inventory fails validation."""


def load_inventory(path: Path | str) -> dict[str, Any]:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InventoryError(f"Inventory not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise InventoryError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise InventoryError("Inventory root must be a mapping")
    errors = validate_inventory(data)
    if errors:
        raise InventoryError("\n".join(errors))
    return data


def _ipv4(value: Any, label: str, errors: list[str], *, prefix: int | None = None):
    try:
        iface = ipaddress.ip_interface(str(value))
    except ValueError:
        errors.append(f"{label}: invalid IPv4 interface '{value}'")
        return None
    if iface.version != 4:
        errors.append(f"{label}: an IPv4 address is required, got '{value}'")
        return None
    if prefix is not None and iface.network.prefixlen != prefix:
        errors.append(f"{label}: expected /{prefix}, got {iface.with_prefixlen}")
        return None
    return iface


def _address(value: Any, label: str, errors: list[str]):
    try:
        addr = ipaddress.ip_address(str(value))
    except ValueError:
        errors.append(f"{label}: invalid IPv4 address '{value}'")
        return None
    if addr.version != 4:
        errors.append(f"{label}: an IPv4 address is required, got '{value}'")
        return None
    return addr


def validate_inventory(data: dict[str, Any]) -> list[str]:
    """Return a list of human-readable validation errors (empty means valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["inventory root must be a mapping"]

    for key in ("lab", "routing", "spines", "leaves", "tenants", "hosts"):
        if key not in data or not isinstance(data[key], dict) or not data[key]:
            errors.append(f"'{key}' must be a non-empty mapping")
    if errors:
        return errors

    lab = data["lab"]
    if not isinstance(lab.get("name"), str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", lab.get("name", "")):
        errors.append("lab.name must be lowercase letters, digits and hyphens")
    for key in ("frr_image", "host_image"):
        if not isinstance(lab.get(key), str) or not lab.get(key):
            errors.append(f"lab.{key} must be a string")
    mgmt = lab.get("mgmt") or {}
    if not isinstance(mgmt.get("network"), str) or not mgmt.get("network"):
        errors.append("lab.mgmt.network is required")
    mgmt_net = _ipv4(mgmt.get("ipv4_subnet", ""), "lab.mgmt.ipv4_subnet", errors)
    if mgmt_net and mgmt_net.network.prefixlen == 32:
        errors.append("lab.mgmt.ipv4_subnet must have a usable prefix")

    routing = data["routing"]
    if not isinstance(routing.get("asn"), int) or routing["asn"] <= 0:
        errors.append("routing.asn must be a positive integer")
    if not isinstance(routing.get("ospf_area"), str):
        errors.append("routing.ospf_area must be a string")
    underlay = _ipv4(routing.get("underlay_summary", ""), "routing.underlay_summary", errors)
    if underlay and underlay.network.prefixlen > 30:
        errors.append("routing.underlay_summary must contain point-to-point links")

    spines, leaves, tenants, hosts = data["spines"], data["leaves"], data["tenants"], data["hosts"]

    # Tenants: unique L3 VNIs and VRF tables.
    tenant_l3: dict[str, int] = {}
    tenant_tables: set[int] = set()
    for tname, t in tenants.items():
        if not IFNAME_RE.fullmatch(tname):
            errors.append(f"tenant '{tname}': invalid Linux VRF interface name")
        vni, table = t.get("l3_vni"), t.get("vrf_table")
        if not isinstance(vni, int) or not (1 <= vni <= 16777215):
            errors.append(f"tenant {tname}: l3_vni must be 1..16777215")
        elif vni in tenant_l3.values():
            errors.append(f"tenant {tname}: duplicate l3_vni {vni}")
        else:
            tenant_l3[tname] = vni
        if not isinstance(table, int) or not (1 <= table <= 4294967295):
            errors.append(f"tenant {tname}: vrf_table must be a positive integer")
        elif table in tenant_tables:
            errors.append(f"tenant {tname}: duplicate vrf_table {table}")
        else:
            tenant_tables.add(table)

    # Routers: loopbacks, IDs, interface names and address validity.
    router_ids: dict[str, str] = {}
    vteps: set[str] = set()
    for role, routers in (("spine", spines), ("leaf", leaves)):
        for name, spec in routers.items():
            if not IFNAME_RE.fullmatch(name):
                errors.append(f"{role} '{name}': invalid hostname")
            loop = _ipv4(spec.get("loopback", ""), f"{name}.loopback", errors, prefix=32)
            rid = _address(spec.get("router_id", ""), f"{name}.router_id", errors)
            if loop and rid and loop.ip != rid:
                errors.append(f"{name}: router_id must equal its loopback IP")
            if rid:
                if str(rid) in router_ids:
                    errors.append(f"{name}: duplicate router_id {rid}")
                router_ids[name] = str(rid)
            if role == "leaf":
                vtep = _ipv4(spec.get("vtep_loopback", ""), f"{name}.vtep_loopback", errors, prefix=32)
                if vtep:
                    if str(vtep.ip) in vteps:
                        errors.append(f"{name}: duplicate vtep loopback {vtep.ip}")
                    vteps.add(str(vtep.ip))
            interfaces = spec.get("interfaces")
            if not isinstance(interfaces, dict) or not interfaces:
                errors.append(f"{name}: interfaces must be a non-empty mapping")
                continue
            for ifname, iface in interfaces.items():
                if not IFNAME_RE.fullmatch(ifname):
                    errors.append(f"{name}: invalid interface name '{ifname}'")
                if not isinstance(iface, dict):
                    errors.append(f"{name}.{ifname}: interface must be a mapping")
                    continue
                addr = _ipv4(iface.get("address", ""), f"{name}.{ifname}.address", errors, prefix=31)
                if addr and underlay and addr.ip not in underlay.network:
                    errors.append(f"{name}.{ifname}: address {addr} is outside underlay_summary")
                for k in ("peer", "peer_interface"):
                    if not isinstance(iface.get(k), str) or not iface.get(k):
                        errors.append(f"{name}.{ifname}.{k} is required")

    # Every underlay link must be reciprocal.
    for name, spec in {**spines, **leaves}.items():
        for ifname, iface in (spec.get("interfaces") or {}).items():
            peer, peer_if = iface.get("peer"), iface.get("peer_interface")
            peers = spines if peer in spines else leaves if peer in leaves else {}
            other = (peers.get(peer) or {}).get("interfaces", {}).get(peer_if)
            if not isinstance(other, dict):
                errors.append(f"{name}:{ifname}: peer {peer}:{peer_if} not found")
                continue
            if other.get("peer") != name or other.get("peer_interface") != ifname:
                errors.append(f"{name}:{ifname}: peer definition is not reciprocal")
            a = _ipv4(iface.get("address", ""), f"{name}.{ifname}.address", [])
            b = _ipv4(other.get("address", ""), f"{peer}.{peer_if}.address", [])
            if a and b and a.network != b.network:
                errors.append(f"{name}:{ifname}: peer {peer}:{peer_if} is not in the same /31")
            if a and b and a.ip == b.ip:
                errors.append(f"{name}:{ifname}: peer uses the same address as {peer}:{peer_if}")
            if name not in leaves and peer not in spines:
                pass
    # Host links use leaf ports that must not be underlay interfaces.
    used_host_ports: set[tuple[str, str]] = set()
    vni_signatures: dict[int, tuple[object, object, object, object, object]] = {}
    used_hosts: set[str] = set()
    for lname, leaf in leaves.items():
        services = leaf.get("services")
        if not isinstance(services, list) or not services:
            errors.append(f"{lname}: services must be a non-empty list")
            continue
        for idx, svc in enumerate(services):
            label = f"{lname}.services[{idx}]"
            if not isinstance(svc, dict):
                errors.append(f"{label}: service must be a mapping")
                continue
            bridge = svc.get("name")
            if not isinstance(bridge, str) or not IFNAME_RE.fullmatch(bridge):
                errors.append(f"{label}: invalid bridge name")
            tenant = svc.get("tenant")
            if tenant not in tenants:
                errors.append(f"{label}: unknown tenant {tenant!r}")
            vni = svc.get("vni")
            if not isinstance(vni, int) or not (1 <= vni <= 16777215):
                errors.append(f"{label}: vni must be 1..16777215")
            elif vni in tenant_l3.values():
                errors.append(f"{label}: L2 vni {vni} conflicts with a tenant l3_vni")
            vlan = svc.get("vlan")
            if not isinstance(vlan, int) or not (1 <= vlan <= 4094):
                errors.append(f"{label}: vlan must be 1..4094")
            svi = _ipv4(svc.get("ipv4", ""), f"{label}.ipv4", errors)
            if not isinstance(svc.get("mac"), str) or not MAC_RE.fullmatch(svc.get("mac", "")):
                errors.append(f"{label}: mac must be aa:bb:cc:dd:ee:ff")
            if isinstance(vni, int) and 1 <= vni <= 16777215 and vni not in tenant_l3.values():
                # A VNI may appear on several leaves only for the same anycast service:
                # same tenant, VLAN, bridge name, gateway IP and MAC.
                signature = (tenant, vlan, bridge, str(svi) if svi else None, svc.get("mac"))
                previous = vni_signatures.get(vni)
                if previous is None:
                    vni_signatures[vni] = signature
                elif previous != signature:
                    errors.append(
                        f"{label}: vni {vni} conflicts with another service; "
                        "an anycast VNI needs the same tenant, VLAN, bridge, SVI and MAC on every leaf"
                    )
            host = svc.get("host")
            if host not in hosts:
                errors.append(f"{label}: unknown host {host!r}")
                continue
            hs = hosts[host]
            if hs.get("leaf") != lname:
                errors.append(f"{label}: host {host} belongs to {hs.get('leaf')}, not {lname}")
            if hs.get("tenant") != tenant:
                errors.append(f"{label}: host {host} is in tenant {hs.get('tenant')}, not {tenant}")
            if hs.get("vlan") != vlan:
                errors.append(f"{label}: host {host} uses VLAN {hs.get('vlan')}, not {vlan}")
            host_if = hs.get("leaf_interface")
            if host_if in (leaf.get("interfaces") or {}):
                errors.append(f"{label}: leaf port {host_if} is already an underlay interface")
            if (lname, host_if) in used_host_ports:
                errors.append(f"{label}: leaf port {host_if} is already attached to another host")
            used_host_ports.add((lname, host_if))
            host_ip = _ipv4(hs.get("ipv4", ""), f"{host}.ipv4", errors)
            if svi and host_ip:
                if host_ip.network != svi.network:
                    errors.append(f"{label}: host {host} IP {host_ip} is outside SVI subnet {svi.network}")
                if host_ip.ip == svi.ip:
                    errors.append(f"{label}: host {host} reuses the gateway address")
                if not isinstance(hs.get("gateway"), str) or hs["gateway"] != str(svi.ip):
                    errors.append(f"{label}: host {host} gateway must be {svi.ip}")
            used_hosts.add(host)
    for host in hosts:
        if host not in used_hosts:
            errors.append(f"host {host}: not referenced by any leaf service")
        hs = hosts[host]
        if hs.get("leaf") not in leaves:
            errors.append(f"host {host}: unknown leaf {hs.get('leaf')!r}")
        if not IFNAME_RE.fullmatch(str(hs.get("interface", ""))):
            errors.append(f"host {host}: invalid interface name")
        _ipv4(hs.get("ipv4", ""), f"host {host}.ipv4", errors)

    # Milestone 3: dual-homed hosts. A host is attached to multiple leaf ports,
    # which share one EVPN Ethernet Segment (ESI) for all-active multihoming.
    dual_hosts = data.get("dual_homed_hosts", {})
    if not isinstance(dual_hosts, dict):
        errors.append("dual_homed_hosts must be a mapping")
        return errors
    existing_ip = set()
    for hs in hosts.values():
        try:
            existing_ip.add(str(ipaddress.ip_interface(str(hs.get("ipv4", ""))).ip))
        except ValueError:
            pass
    for name, dh in dual_hosts.items():
        label = f"dual_homed_hosts.{name}"
        if not IFNAME_RE.fullmatch(name) or name in hosts:
            errors.append(f"{label}: invalid or duplicate host name")
        if not isinstance(dh, dict):
            errors.append(f"{label}: must be a mapping")
            continue
        tenant = dh.get("tenant")
        vlan = dh.get("vlan")
        vni = dh.get("vni")
        if tenant not in tenants:
            errors.append(f"{label}: unknown tenant {tenant!r}")
        if not isinstance(vlan, int) or not (1 <= vlan <= 4094):
            errors.append(f"{label}: vlan must be 1..4094")
        if not isinstance(vni, int) or not (1 <= vni <= 16777215):
            errors.append(f"{label}: vni must be 1..16777215")
        ip = _ipv4(dh.get("ipv4", ""), f"{label}.ipv4", errors)
        if ip and str(ip.ip) in existing_ip:
            errors.append(f"{label}: host IP {ip.ip} is already used")
        if isinstance(dh.get("host_bond"), str) is False or not IFNAME_RE.fullmatch(str(dh.get("host_bond", ""))):
            errors.append(f"{label}: host_bond must be a valid interface name")
        esi = dh.get("esi")
        if not isinstance(esi, dict):
            errors.append(f"{label}: esi mapping is required")
            esi = {}
        if not isinstance(esi.get("id"), int) or not (1 <= esi.get("id", 0) <= 16777215):
            errors.append(f"{label}.esi.id must be 1..16777215")
        if not isinstance(esi.get("sys_mac"), str) or not MAC_RE.fullmatch(esi.get("sys_mac", "")):
            errors.append(f"{label}.esi.sys_mac must be aa:bb:cc:dd:ee:ff")
        if not isinstance(esi.get("leaf_bond"), str) or not IFNAME_RE.fullmatch(str(esi.get("leaf_bond", ""))):
            errors.append(f"{label}.esi.leaf_bond must be a valid interface name")
        if not isinstance(esi.get("df_pref"), int) or not (1 <= esi.get("df_pref", 0) <= 65535):
            errors.append(f"{label}.esi.df_pref must be 1..65535")
        if not isinstance(esi.get("lacp_system_mac"), str) or not MAC_RE.fullmatch(esi.get("lacp_system_mac", "")):
            errors.append(f"{label}.esi.lacp_system_mac must be aa:bb:cc:dd:ee:ff")
        elif str(esi.get("lacp_system_mac", "")).lower() == str(esi.get("sys_mac", "")).lower():
            errors.append(f"{label}.esi: lacp_system_mac must differ from sys_mac")
        attachments = dh.get("attachments")
        if not isinstance(attachments, list) or len(attachments) < 2:
            errors.append(f"{label}: at least two leaf attachments are required")
            continue
        seen_leaves: set[str] = set()
        seen_host_ifs: set[str] = set()
        for idx, attachment in enumerate(attachments):
            alabel = f"{label}.attachments[{idx}]"
            if not isinstance(attachment, dict):
                errors.append(f"{alabel}: must be a mapping")
                continue
            leaf_name = attachment.get("leaf")
            leaf = leaves.get(leaf_name)
            if leaf is None:
                errors.append(f"{alabel}: unknown leaf {leaf_name!r}")
                continue
            if leaf_name in seen_leaves:
                errors.append(f"{alabel}: duplicate leaf {leaf_name}")
            seen_leaves.add(leaf_name)
            port = attachment.get("leaf_interface")
            if not IFNAME_RE.fullmatch(str(port or "")):
                errors.append(f"{alabel}: invalid leaf interface name")
            if port in (leaf.get("interfaces") or {}):
                errors.append(f"{alabel}: leaf port {port} is already an underlay interface")
            if (leaf_name, port) in used_host_ports:
                errors.append(f"{alabel}: leaf port {port} is already attached to another host")
            used_host_ports.add((leaf_name, port))
            host_if = attachment.get("host_interface")
            if not IFNAME_RE.fullmatch(str(host_if or "")):
                errors.append(f"{alabel}: invalid host interface name")
            elif host_if in seen_host_ifs:
                errors.append(f"{alabel}: duplicate host interface {host_if}")
            seen_host_ifs.add(host_if)
            matching = [s for s in (leaf.get("services") or []) if isinstance(s, dict) and s.get("tenant") == tenant and s.get("vlan") == vlan and s.get("vni") == vni]
            if not matching:
                errors.append(f"{alabel}: leaf {leaf_name} has no service for {tenant} VLAN {vlan} / VNI {vni}")
                continue
            svc = matching[0]
            svi = _ipv4(svc.get("ipv4", ""), f"{alabel}: service svi", [])
            if ip and svi:
                if ip.network != svi.network:
                    errors.append(f"{label}: IP {ip} is outside the service subnet {svi.network}")
                if isinstance(dh.get("gateway"), str) is False or dh.get("gateway") != str(svi.ip):
                    errors.append(f"{label}: gateway must be {svi.ip}")

    return errors
