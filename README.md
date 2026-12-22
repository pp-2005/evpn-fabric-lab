# EVPN Fabric Lab

**An intent-driven, multi-tenant EVPN/VXLAN spine–leaf fabric on Containerlab + FRRouting.**

Milestone 2 is live-verified: **2 spines, 4 leaves, 8 hosts, 2 isolated tenants**, shared anycast gateways, OSPF underlay, iBGP EVPN overlay (spines as route reflectors), VXLAN data plane, and symmetric IRB across leaves.

## Topology

```text
spine1 ──┬── leaf1 ── hosta1, hostb1
         ├── leaf2 ── hosta2, hostb2
         ├── leaf3 ── hosta3, hostb3
         └── leaf4 ── hosta4, hostb4

spine2 connects to leaf1, leaf2, leaf3 and leaf4 with a second uplink per leaf.
Every leaf therefore has one uplink to each spine (8 underlay links total).
```

Every leaf has **two uplinks**, one to each spine: leaf1 eth1→spine1 eth1, eth2→spine2 eth1; leaf2 eth1→spine1 eth2, eth2→spine2 eth2; leaf3 eth1→spine1 eth3, eth2→spine2 eth3; leaf4 eth1→spine1 eth4, eth2→spine2 eth4.

| Leaf | Hosts (TenantA / TenantB) | Local L2 VNIs | L3 VNIs |
|---|---|---|---|
| leaf1 | hosta1 10.10.1.2 · hostb1 10.20.1.2 | 10, 30 | 1000, 2000 |
| leaf2 | hosta2 10.10.2.2 · hostb2 10.20.2.2 | 20, 40 | 1000, 2000 |
| leaf3 | hosta3 10.10.1.3 · hostb3 10.20.1.3 | 10, 30 | 1000, 2000 |
| leaf4 | hosta4 10.10.2.3 · hostb4 10.20.2.3 | 20, 40 | 1000, 2000 |

### Shared anycast gateways

Each tenant subnet is present on **two leaves** with the same gateway IP and MAC:

| VLAN / VNI | Tenant | Subnet | Gateway | Gateway MAC | Leaf pair |
|---|---|---|---|---|---|
| 10 / 10 | TenantA | 10.10.1.0/24 | 10.10.1.1 | aa:bb:cc:dd:10:01 | leaf1 + leaf3 |
| 20 / 20 | TenantA | 10.10.2.0/24 | 10.10.2.1 | aa:bb:cc:dd:20:01 | leaf2 + leaf4 |
| 30 / 30 | TenantB | 10.20.1.0/24 | 10.20.1.1 | aa:bb:cc:dd:30:01 | leaf1 + leaf3 |
| 40 / 40 | TenantB | 10.20.2.0/24 | 10.20.2.1 | aa:bb:cc:dd:40:01 | leaf2 + leaf4 |

- OSPF area 0 underlay across eight /31 spine–leaf links with loopbacks advertised.
- iBGP AS 65000 EVPN overlay: every leaf peers with both spines; spines are route reflectors (4 EVPN peers each).
- VXLAN L2VNIs + a per-tenant L3VNI; two Linux VRFs per leaf provide isolation.
- Leaf uplink failure: tested by shutting leaf1:eth1; both tenants keep working through spine2.

## Live-verified results (2026-12-22)

| Evidence | Result |
|---|---|
| Unit tests | **15 passed** |
| Live tests | **7 passed**, 68.35 s run |
| OSPF adjacencies Full | **16 / 16** directed (spines 4 each, leaves 2 each) |
| EVPN BGP sessions Established | **16 / 16** (spines 4 each, leaves 2 each) |
| EVPN VNI mapping | expected 4 VNIs per leaf: two L2 + two L3 |
| Anycast gateway IP + MAC shared | 4 gateways across paired leaves; both leaves answer their local host's gateway ping |
| Same-tenant directed pings | **24 / 24** (all hosts to all other same-tenant hosts, across 4 leaves) |
| Tenant isolation | 4 cross-tenant probes blocked |
| Leaf1 uplink failure | **0.78 s** observed failover to the remaining spine |
| Restore | all tenant pings and all 16 OSPF adjacencies return after `no shutdown` |

Environment: WSL2 Ubuntu, Docker Engine 27.5.1, Containerlab 0.83.0, FRRouting 10.7.1.
The failure time is measured by the live test from after `shutdown` returned until the two representative tenant pings succeed; the live test polls every 0.25 s. Full details: [docs/verification.md](docs/verification.md). Design and packet walks: [docs/design.md](docs/design.md).

## Quick start (WSL2 Ubuntu)

```bash
cd ~/evpn-fabric-lab
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
make preflight
make up
make test-live
```

On a fresh deploy, wait for OSPF to come up (a few seconds). The live tests wait automatically.

```bash
make test        # 15 unit tests, no Docker needed
make down        # stop and remove the lab
```

**After a WSL restart:** Containerlab containers may still be listed as running, but the Linux bridges, VRF/VXLAN devices created by the bootstrap script are gone. Redeploy before testing:

```bash
make down
make up
```

## Commands

| Command | Purpose |
|---|---|
| `make render` | Generate FRR configs, Linux bootstrap scripts and Containerlab topology from `inventory/lab.yml` |
| `make preflight` | Check Containerlab, Docker daemon and images |
| `make up` | Render + deploy the fabric |
| `make down` | Destroy the lab and clean up |
| `make test` | Unit tests — no Docker needed |
| `make test-live` | Live tests — requires a deployed lab |

## Repository layout

```text
inventory/lab.yml                 single source of truth: routers, links, tenants, VNIs, hosts
templates/leaf.frr.j2             FRR EVPN + VRF + OSPF configuration
templates/spine.frr.j2            OSPF underlay + iBGP route reflector
templates/leaf-bootstrap.sh.j2    Linux VRF / bridge / VXLAN device creation
templates/host-bootstrap.sh.j2    host IP + default gateway
templates/evpn-fabric.clab.yml.j2 Containerlab topology
evpnlab/inventory.py              validation and error messages
evpnlab/render.py                 deterministic renderer
evpnlab/cli.py                    render / preflight / deploy / destroy
tests/                            15 unit tests + 7 live tests
docs/design.md                    architecture, address plan, VLAN/VNI table, packet walk
docs/verification.md              actual measured run
```

## Design highlights

- **Intent to config:** edit `inventory/lab.yml` and re-render; no per-router hand edits.
- **Validation before rendering:** reciprocal underlay links, /31 addressing, unique router IDs/VTEPs, and an anycast-VNI consistency rule (same tenant, VLAN, bridge, SVI and MAC on every leaf sharing that VNI).
- **Repeatable Linux data plane:** bootstrap creates Linux VRFs, bridges, SVIs, VXLAN devices, and suppresses ARP flooding on VXLAN ports.
- **Testable failure behavior:** shut leaf1's uplink to spine1; both tenants keep working through spine2, then the test restores the link and waits for full OSPF recovery.
- **No vendor image/licence needed:** plain FRRouting containers and Alpine hosts.

## Next milestones

1. EVPN multihoming / ESI (dual-homed host, LACP active-active).
2. Spine failure tests and BGP session failure/restore coverage.
3. Diagram export, before/after failover screenshots, short demo video.
4. GitHub push (not done yet) and repository topics.

## Related work

Configuration patterns were informed by the MIT-licensed [dbono711/clab-frr-evpn-vxlan](https://github.com/dbono711/clab-frr-evpn-vxlan) lab and the FRR EVPN documentation. This project is a smaller, independently generated four-leaf anycast variant; see [LICENSE](LICENSE).
