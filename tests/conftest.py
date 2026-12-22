from __future__ import annotations

from pathlib import Path

import pytest

from evpnlab.inventory import load_inventory
from evpnlab.render import render_all

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def inventory():
    return load_inventory(ROOT / "inventory" / "lab.yml")


@pytest.fixture(scope="session")
def rendered(tmp_path_factory, inventory):
    destination = tmp_path_factory.mktemp("rendered")
    render_all(inventory, destination)
    return destination
