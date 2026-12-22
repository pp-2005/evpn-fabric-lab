"""Deterministic renderer: inventory -> FRR configs, Linux bootstrap, topology."""

from __future__ import annotations

import ipaddress
import shutil
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = PACKAGE_ROOT / "templates"
DEFAULT_OUTPUT = PACKAGE_ROOT / "build"


def _net(value: str) -> str:
    return str(ipaddress.ip_interface(value).network)


def _ip(value: str) -> str:
    return str(ipaddress.ip_interface(value).ip)


def _spine_context(data: dict[str, Any], name: str) -> dict[str, Any]:
    spec = data["spines"][name]
    peers = [
        {"name": leaf_name, "router_id": leaf["router_id"]}
        for leaf_name, leaf in data["leaves"].items()
    ]
    return {
        "hostname": name,
        "asn": data["routing"]["asn"],
        "router_id": spec["router_id"],
        "loopback": spec["loopback"],
        "loopback_network": _net(spec["loopback"]),
        "ospf_summary": data["routing"]["underlay_summary"],
        "ospf_area": data["routing"]["ospf_area"],
        "interfaces": [
            {"name": iname, **ival, "description": f"to {ival['peer']}:{ival['peer_interface']}"}
            for iname, ival in spec["interfaces"].items()
        ],
        "overlay_peers": peers,
    }


def _leaf_context(data: dict[str, Any], name: str) -> dict[str, Any]:
    spec = data["leaves"][name]
    asn = data["routing"]["asn"]
    router_id = spec["router_id"]
    vtep_ip = _ip(spec["vtep_loopback"])
    hosts = data["hosts"]
    services = []
    for svc in spec["services"]:
        host = hosts[svc["host"]]
        services.append(
            {
                **svc,
                "bridge": svc["name"],
                "rd": f"{router_id}:{svc['vni']}",
                "rt": f"{asn}:{svc['vni']}",
                "host_port": host["leaf_interface"],
            }
        )
    tenants = []
    for tname, tspec in data["tenants"].items():
        tenants.append(
            {
                "name": tname,
                "l3_vni": tspec["l3_vni"],
                "table": tspec["vrf_table"],
                "rd": f"{router_id}:{tspec['l3_vni']}",
                "rt": f"{asn}:{tspec['l3_vni']}",
            }
        )
    host_ports = [
        {
            "name": h["leaf_interface"],
            "host": hname,
            "tenant": h["tenant"],
            "vlan": h["vlan"],
        }
        for hname, h in hosts.items()
        if h["leaf"] == name
    ]
    mh_segments = []
    for hname, dh in (data.get("dual_homed_hosts") or {}).items():
        for att in dh["attachments"]:
            if att["leaf"] != name:
                continue
            service = next(s for s in services if s["vni"] == dh["vni"])
            mh_segments.append(
                {
                    "host": hname,
                    "port": att["leaf_interface"],
                    "bond": dh["esi"]["leaf_bond"],
                    "bridge": service["bridge"],
                    "tenant": dh["tenant"],
                    "vlan": dh["vlan"],
                    "esi_id": dh["esi"]["id"],
                    "sys_mac": dh["esi"]["sys_mac"],
                    "lacp_system_mac": dh["esi"]["lacp_system_mac"],
                    "df_pref": dh["esi"]["df_pref"],
                }
            )
            host_ports.append(
                {
                    "name": att["leaf_interface"],
                    "host": hname,
                    "tenant": dh["tenant"],
                    "vlan": dh["vlan"],
                }
            )
    return {
        "hostname": name,
        "asn": asn,
        "router_id": router_id,
        "loopback": spec["loopback"],
        "loopback_network": _net(spec["loopback"]),
        "vtep_loopback": spec["vtep_loopback"],
        "vtep_network": _net(spec["vtep_loopback"]),
        "vtep_ip": vtep_ip,
        "ospf_summary": data["routing"]["underlay_summary"],
        "ospf_area": data["routing"]["ospf_area"],
        "interfaces": [
            {"name": iname, **ival, "description": f"to {ival['peer']}:{ival['peer_interface']}"}
            for iname, ival in spec["interfaces"].items()
        ],
        "overlay_peers": [
            {"name": sname, "router_id": spine["router_id"]}
            for sname, spine in data["spines"].items()
        ],
        "services": services,
        "tenants": tenants,
        "host_ports": host_ports,
        "mh_segments": mh_segments,
    }


def _topology_nodes(data: dict[str, Any]) -> list[dict[str, Any]]:
    lab = data["lab"]
    nodes = []
    for role in ("spines", "leaves"):
        for name in data[role]:
            prefix = f"nodes/{name}"
            nodes.append(
                {
                    "name": name,
                    "image": lab["frr_image"],
                    "binds": [
                        f"{prefix}/frr.conf:/etc/frr/frr.conf",
                        f"{prefix}/daemons:/etc/frr/daemons",
                        f"{prefix}/vtysh.conf:/etc/frr/vtysh.conf",
                        f"{prefix}/bootstrap.sh:/config/bootstrap.sh",
                    ],
                    "exec": ["bash /config/bootstrap.sh"],
                }
            )
    for name in data["hosts"]:
        prefix = f"nodes/{name}"
        nodes.append(
            {
                "name": name,
                "image": lab["host_image"],
                "binds": [f"{prefix}/bootstrap.sh:/config/bootstrap.sh"],
                "exec": ["sh /config/bootstrap.sh"],
            }
        )
    for name in data.get("dual_homed_hosts") or {}:
        prefix = f"nodes/{name}"
        nodes.append(
            {
                "name": name,
                "image": lab["host_image"],
                "binds": [f"{prefix}/bootstrap.sh:/config/bootstrap.sh"],
                "exec": ["sh /config/bootstrap.sh"],
            }
        )
    return nodes


def _topology_links(data: dict[str, Any]) -> list[list[str]]:
    links: list[list[str]] = []
    for lname, leaf in data["leaves"].items():
        for iname, iface in leaf["interfaces"].items():
            links.append([f"{lname}:{iname}", f"{iface['peer']}:{iface['peer_interface']}"])
    for hname, host in data["hosts"].items():
        links.append([f"{hname}:{host['interface']}", f"{host['leaf']}:{host['leaf_interface']}"])
    for hname, dh in (data.get("dual_homed_hosts") or {}).items():
        for att in dh["attachments"]:
            links.append([f"{hname}:{att['host_interface']}", f"{att['leaf']}:{att['leaf_interface']}"])
    return links


def render_all(data: dict[str, Any], output_dir: Path | str = DEFAULT_OUTPUT) -> dict[str, int]:
    """Render all artifacts and return a small summary."""
    output = Path(output_dir)
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    nodes_dir = output / "nodes"
    if nodes_dir.exists():
        shutil.rmtree(nodes_dir)
    nodes_dir.mkdir(parents=True, exist_ok=True)

    count = 0
    for name in data["spines"]:
        ctx = _spine_context(data, name)
        _write_node(env, output, name, ctx, "spine.frr.j2", bootstrap=None)
        count += 1
    for name in data["leaves"]:
        ctx = _leaf_context(data, name)
        _write_node(env, output, name, ctx, "leaf.frr.j2", bootstrap="leaf-bootstrap.sh.j2")
        count += 1
    for name, host in data["hosts"].items():
        node_dir = nodes_dir / name
        node_dir.mkdir(parents=True, exist_ok=True)
        script = env.get_template("host-bootstrap.sh.j2").render(**host)
        (node_dir / "bootstrap.sh").write_text(script, encoding="utf-8", newline="\n")
        count += 1
    for name, dh in (data.get("dual_homed_hosts") or {}).items():
        node_dir = nodes_dir / name
        node_dir.mkdir(parents=True, exist_ok=True)
        script = env.get_template("host-mh-bootstrap.sh.j2").render(name=name, **dh)
        (node_dir / "bootstrap.sh").write_text(script, encoding="utf-8", newline="\n")
        count += 1

    topology = env.get_template("evpn-fabric.clab.yml.j2").render(
        lab=data["lab"],
        nodes=_topology_nodes(data),
        links=_topology_links(data),
    )
    (output / "evpn-fabric.clab.yml").write_text(topology, encoding="utf-8", newline="\n")
    # Sanity: topology and nodes are counted separately in the CLI message.
    return {"nodes": count, "topology": 1}


def _write_node(env: Environment, output: Path, name: str, ctx: dict[str, Any], template: str, bootstrap: str | None) -> None:
    node_dir = output / "nodes" / name
    node_dir.mkdir(parents=True, exist_ok=True)
    (node_dir / "frr.conf").write_text(env.get_template(template).render(**ctx), encoding="utf-8", newline="\n")
    (node_dir / "daemons").write_text((TEMPLATES / "daemons").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (node_dir / "vtysh.conf").write_text((TEMPLATES / "vtysh.conf").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    p = node_dir / "bootstrap.sh"
    if bootstrap:
        script = env.get_template(bootstrap).render(**ctx)
    else:
        script = "#!/bin/bash\n# Spine needs no Linux VXLAN/bridge setup.\nexit 0\n"
    p.write_text(script, encoding="utf-8", newline="\n")
