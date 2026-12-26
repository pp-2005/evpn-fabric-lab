# EVPN Fabric Lab

[![unit-tests](https://github.com/pp-2005/evpn-fabric-lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/pp-2005/evpn-fabric-lab/actions/workflows/ci.yml)

**An intent-driven, multi-tenant EVPN/VXLAN spine–leaf fabric on Containerlab + FRRouting.**

![EVPN Fabric Lab topology: spines, leaves, anycast gateways and the LACP dual-homed host](docs/topology.svg)

Milestone 6 is live-verified: **2 spines, 4 leaves, 9 hosts (8 single-homed + 1 dual-homed), 2 isolated tenants**, shared anycast gateways, EVPN all-active multihoming (ESI) with **802.3ad LACP**, OSPF underlay, iBGP EVPN overlay (spines as route reflectors), VXLAN data plane, symmetric IRB, and spine-failure recovery.

## Topology

```text
spine1 ──┬── leaf1 ── hosta1, hostb1
         ├── leaf2 ── hosta2, hostb2
         ├── leaf3 ── hosta3, hostb3
         └── leaf4 ── hosta4, hostb4

spine2 connects to leaf1, leaf2, leaf3 and leaf4 with a second uplink per leaf.
Every leaf therefore has one uplink to each spine (8 underlay links total).

dual1 (bond0, 10.10.1.4, TenantA VLAN 10) ── eth1 ── leaf1:eth5
                                           └─ eth2 ── leaf3:eth5
Both links are members of the same EVPN Ethernet Segment (mhbond1 on the leaves).
```

Every leaf has **two uplinks**, one to each spine: leaf1 eth1→spine1 eth1, eth2→spine2 eth1; leaf2 eth1→spine1 eth2, eth2→spine2 eth2; leaf3 eth1→spine1 eth3, eth2→spine2 eth3; leaf4 eth1→spine1 eth4, eth2→spine2 eth4.

| Leaf | Hosts (TenantA / TenantB) | Local L2 VNIs | L3 VNIs |
|---|---|---|---|
| leaf1 | hosta1 10.10.1.2 · hostb1 10.20.1.2 | 10, 30 | 1000, 2000 |
| leaf2 | hosta2 10.10.2.2 · hostb2 10.20.2.2 | 20, 40 | 1000, 2000 |
| leaf3 | hosta3 10.10.1.3 · hostb3 10.20.1.3 | 10, 30 | 1000, 2000 |
| leaf4 | hosta4 10.10.2.3 · hostb4 10.20.2.3 | 20, 40 | 1000, 2000 |

Leaf1 and leaf3 also share an access bond `mhbond1` to the dual-homed host **dual1**. Leaf2 and leaf4 have no multihomed host.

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
- Leaf uplink failure and full spine1 isolation: both tested; spine2 carries traffic while spine1 is isolated.
- EVPN multihoming: dual1 is bond0 over leaf1:eth5 + leaf3:eth5; both leaves use the same ESI values and `evpn mh uplink` on their spine links.

### EVPN multihoming with 802.3ad LACP (Milestone 5)

- `dual1` has Linux `bond0` (**IEEE 802.3ad LACP**, miimon 100, fast LACPDUs) with `eth1 → leaf1:eth5` and `eth2 → leaf3:eth5`. Both host slaves are up in **Aggregator ID 1** (one LAG).
- `leaf1` and `leaf3` each create `mhbond1` (802.3ad) and attach it to `br10`, sharing **LACP system MAC `aa:aa:aa:aa:aa:01`** and the same ESI values (`es-id 1`, `es-sys-mac aa:aa:39:00:00:01`, `es-df-pref 101` → ESI `03:aa:aa:39:00:00:01:00:00:01`).
- ESI state is `up` on both leaves (local + remote); the live test confirms this with `show evpn es json`, `/proc/net/bonding` and `/sys/class/net/.../ad_actor_system`.
- Both host bond slaves transmit traffic (active-active). Failure of `leaf1:eth5` leaves dual1 reachable through leaf3; after `ip link set eth5 up` both slaves are up and aggregated again.
- The LACP system MAC is deliberately **distinct from the ESI system MAC**. Using `aa:aa:39:00:00:01` for both roles produced an up LACP aggregator but broke routed traffic; a distinct shared LACP system MAC fixed it.

## Live-verified results (2026-12-22)

| Evidence | Result |
|---|---|
| Unit tests | **20 passed** |
| Live tests | **102 passed**, 191.05 s run (15 live test functions expanded over parameterized cases) |
| OSPF adjacencies Full | **16 / 16** directed (spines 4 each, leaves 2 each) |
| EVPN BGP sessions Established | **16 / 16** (spines 4 each, leaves 2 each) |
| EVPN VNI mapping | expected 4 VNIs per leaf: two L2 + two L3 |
| Anycast gateway IP + MAC shared | 4 gateways across paired leaves; both leaves answer their local host's gateway ping |
| EVPN multihoming ESI | one ESI, state `up` (local + remote) on leaf1 + leaf3; `mhbond1` access port |
| LACP aggregation | 802.3ad active on host and leaf bonds; host eth1 + eth2 are in the same Aggregator ID 1; shared LACP system MAC aa:aa:aa:aa:aa:01 |
| Dual1 bond | both eth1 and eth2 MII up and transmitting |
| Same-tenant directed pings | **32 / 32** (TenantA 20, TenantB 12) |
| Tenant isolation | 5 cross-tenant probes blocked |
| Dual-homed link failure | **1.41 s** (leaf1:eth5 down) and **1.63 s** (leaf3:eth5 down); dual1 stays reachable via the surviving leaf |
| Leaf1 uplink failure | **0.71 s** observed failover to the remaining spine |
| Spine1 isolation | **14.53 s** recovery; all 4 spine1 uplinks shut, leaves keep only spine2 adjacency, all 32 pings pass through spine2 |
| Restore | 32 pings pass, all 16 OSPF adjacencies and all 16 EVPN sessions restored, both dual1 bond slaves up |

Environment: WSL2 Ubuntu, Docker Engine 27.5.1, Containerlab 0.83.0, FRRouting 10.7.1.


### Expanded live-test matrix (102 cases)

| Test group | Cases | What it proves |
|---|---:|---|
| OSPF adjacency count | 1 | every router has its expected Full neighbours (16 directed adjacencies) |
| EVPN BGP session state | 1 | all 16 iBGP EVPN sessions Established |
| EVPN VNI map | 1 | every leaf has its expected L2 + L3 VNIs |
| Anycast gateway IP/MAC + local ping | 1 | shared SVI identity on paired leaves, local gateway reachable |
| ESI state | 1 | EVPN Ethernet Segment up on both leaves with local + remote flags |
| LACP aggregation | 1 | host + leaf bonds are 802.3ad, host slaves share one aggregator |
| Same-tenant directed pings | **32** | every host reaches every same-tenant peer (TenantA 20, TenantB 12) |
| Host → local anycast gateway | **9** | every host has a working first-hop gateway |
| Router loopback ↔ loopback (underlay) | **30** | every router reaches every other router's loopback |
| Leaf → every VTEP loopback | **16** | every leaf can reach all four VTEP addresses |
| EVPN Type-2/3/5 visibility | **4** | each leaf sees MAC/IP, IMET and IP-prefix routes in its EVPN table |
| Tenant isolation | 1 (6 probes) | cross-tenant traffic fails in both directions |
| Dual-homed access-link failure | **2** | dual1 survives leaf1:eth5 down and leaf3:eth5 down |
| Leaf uplink failure | 1 | leaf1 continues via spine2 when its spine1 uplink is shut |
| Spine1 isolation | 1 | all tenants survive all four spine1 uplinks being shut |
| **Total** | **102** | 102 passed, 20 unit tests passed |

Details of parameter IDs and grouping are in [docs/test-matrix.md](docs/test-matrix.md).
The failure times are measured by the live test after the shutdown command returns: the dual-homed test waits for four representative ping targets, the leaf-uplink test for two, and the spine1-isolation test waits until all four leaves have only spine2 as a Full OSPF adjacency and all 32 same-tenant pings pass. The live test polls every 0.25 s. Full details: [docs/verification.md](docs/verification.md). Design and packet walks: [docs/design.md](docs/design.md).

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
make test        # 20 unit tests, no Docker needed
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
templates/host-mh-bootstrap.sh.j2 dual-homed host Linux bond
templates/evpn-fabric.clab.yml.j2 Containerlab topology
evpnlab/inventory.py              validation and error messages
evpnlab/render.py                 deterministic renderer
evpnlab/cli.py                    render / preflight / deploy / destroy
tests/                            20 unit tests + 11 live tests
docs/design.md                    architecture, address plan, VLAN/VNI table, packet walk
docs/topology.svg                 exported topology diagram (spines, leaves, hosts, LACP, anycast)
docs/verification.md              actual measured run
docs/test-matrix.md               expanded 102-case test matrix
docs/multi-esi-investigation.md   failed multi-ESI attempts and evidence
docs/demo.md                      2–3 minute recording script
```

## Design highlights

- **Intent to config:** edit `inventory/lab.yml` and re-render; no per-router hand edits.
- **Validation before rendering:** reciprocal underlay links, /31 addressing, unique router IDs/VTEPs, and an anycast-VNI consistency rule (same tenant, VLAN, bridge, SVI and MAC on every leaf sharing that VNI).
- **Repeatable Linux data plane:** bootstrap creates Linux VRFs, bridges, SVIs, VXLAN devices, and suppresses ARP flooding on VXLAN ports.
- **Testable failure behavior:** shut leaf1's uplink to spine1 or the dual-homed host's link to leaf1; traffic keeps working through the surviving path, then the test restores the link and waits for full recovery.
- **EVPN multihoming:** leaf1 + leaf3 advertise a shared Ethernet Segment and access bond for dual1; 802.3ad LACP aggregation, active-active forwarding and single-link failure are tested live.
- **No vendor image/licence needed:** plain FRRouting containers and Alpine hosts.

## What remains

1. Capture before/after failure screenshots and record the 2–3 minute demo video using [docs/demo.md](docs/demo.md).
2. GitHub push — not done yet; the local repo has no remote, and there is no `evpn-fabric-lab` repo or GitHub login available yet.
3. Optional next engineering step: debug routed multi-ESI. A [pure-L2 two-ESI reproducer](experiments/pure-l2-mh/README.md) works; the routed/anycast variant does not. See [docs/multi-esi-investigation.md](docs/multi-esi-investigation.md). BFD/external border remain other options.

## Related work

Configuration patterns were informed by the MIT-licensed [dbono711/clab-frr-evpn-vxlan](https://github.com/dbono711/clab-frr-evpn-vxlan) lab and the FRR EVPN documentation. This project is a smaller, independently generated four-leaf anycast variant; see [LICENSE](LICENSE).
