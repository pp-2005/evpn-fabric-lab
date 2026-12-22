"""Small command line entry point for rendering and running the fabric lab."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .inventory import InventoryError, load_inventory
from .render import DEFAULT_OUTPUT, PACKAGE_ROOT, render_all

DEFAULT_INVENTORY = PACKAGE_ROOT / "inventory" / "lab.yml"
TOPOLOGY_FILENAME = "evpn-fabric.clab.yml"


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, capture_output=True)


def _common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)


def _load(args: argparse.Namespace):
    try:
        return load_inventory(args.inventory)
    except InventoryError as exc:
        print(f"Inventory error:\n{exc}", file=sys.stderr)
        return None


def cmd_render(args: argparse.Namespace) -> int:
    data = _load(args)
    if data is None:
        return 2
    summary = render_all(data, args.output)
    print(f"Rendered {summary['nodes']} nodes and {summary['topology']} topology -> {args.output}")
    print(f"Topology: {args.output / TOPOLOGY_FILENAME}")
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    data = _load(args)
    if data is None:
        return 2
    ok = True
    if not shutil.which("containerlab"):
        print("FAIL: containerlab not found in PATH")
        ok = False
    else:
        result = _run(["containerlab", "version"])
        version_match = re.search(r"version.*?(\d+\.\d+\.\d+)", result.stdout + result.stderr)
        version = version_match.group(1) if version_match else "unknown"
        print(f"containerlab: {version}")
        if version != "unknown" and tuple(map(int, version.split("."))) < (0, 71, 0):
            print("FAIL: Containerlab >= 0.71.0 is required")
            ok = False
    if not shutil.which("docker"):
        print("FAIL: docker not found in PATH")
        ok = False
    else:
        info = _run(["docker", "info", "--format", "{{.ServerVersion}}"])
        if info.returncode != 0:
            print("FAIL: Docker daemon is not reachable")
            ok = False
        else:
            print(f"Docker Engine: {info.stdout.strip()}")
    for label, image in (("FRR", data["lab"]["frr_image"]), ("host", data["lab"]["host_image"])):
        r = _run(["docker", "image", "inspect", image])
        if r.returncode == 0:
            print(f"image present: {image}")
        else:
            print(f"WARN: {label} image not pulled: {image}  (docker pull {image})")
    print("Preflight OK" if ok else "Preflight FAILED")
    return 0 if ok else 1


def cmd_deploy(args: argparse.Namespace) -> int:
    if cmd_render(args) != 0:
        return 2
    topology = args.output / TOPOLOGY_FILENAME
    result = subprocess.run(["containerlab", "deploy", "-t", str(topology)])
    return result.returncode


def cmd_destroy(args: argparse.Namespace) -> int:
    topology = args.output / TOPOLOGY_FILENAME
    if not topology.exists():
        print(f"No rendered topology at {topology}; nothing to destroy.")
        return 0
    result = subprocess.run(["containerlab", "destroy", "-t", str(topology), "--cleanup"])
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evpnlab", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, fn, help_text in (
        ("render", cmd_render, "Render all configs and topology"),
        ("preflight", cmd_preflight, "Check Containerlab, Docker and images"),
        ("deploy", cmd_deploy, "Render and deploy with Containerlab"),
        ("destroy", cmd_destroy, "Destroy the lab"),
    ):
        p = sub.add_parser(name, help=help_text)
        _common_options(p)
        p.set_defaults(func=fn)
    args = parser.parse_args(argv)
    return args.func(args)
