# EVPN Fabric Lab

**An intent-driven, multi-tenant EVPN/VXLAN spine–leaf fabric on Containerlab + FRRouting.**

Milestone 1 is live-verified: **2 spines, 2 leaves, 4 hosts, 2 isolated tenants**, with OSPF underlay, iBGP EVPN overlay (spines as route reflectors), VXLAN data plane, and symmetric IRB across leaves.

## Topology

```text
                 +---------+          +---------+
                 | spine1  |          | spine2  |
                 | lo .1   |          | lo .2   |
                 +--+---+--+          +--+---+--+
             eth1  |   |  eth2      eth1|   |eth2
          +--------+   +----------------+   +--------+
          |                                   |
     +----+----+                         +----+----+
     |  leaf1  |                         |  leaf2  |
     | lo .3   |                         | lo .4   |
     | vtep .3 |                         | vtep .4 |
     +-+-----+-+                         +-+-----+-+
       |     |                             |     |
   hosta1  hostb1                       hosta2  hostb2
 10.10.1.2 10.20.1.2                  10.10.2.2 10.20.2.2
   TenantA   TenantB                    TenantA   TenantB
```

- **Underlay:** eBGP-free OSPF area 0 across four /31 spine–leaf links, with all loopbacks passive-advertised. Two equal-cost paths through both spines.
- **Overlay:** iBGP AS 65000 between every leaf and both spines; the spines are EVPN route reflectors. EVPN Type-2 (MAC/IP), Type-3 (IMET) and Type-5 (IP prefix) routes are exchanged.
- **Tenants:** `TenantA` (L3 VNI 1000) and `TenantB` (L3 VNI 2000), each with a separate Linux VRF.
- **Symmetric IRB:** leaf1 and leaf2 own different L2 VNIs/subnets for each tenant. Inter-subnet, cross-leaf traffic uses the tenant L3 VNI.
- **Isolation:** each tenant has its own VRF, route targets, routing table and VNI space.

> Scope note: this first milestone has one leaf per tenant subnet. A shared **distributed anycast gateway across four leaves** is the next milestone, not a claim of this version.

## Live-verified results (2026-12-22)

| Evidence | Result |
|---|---|
| Unit tests | **14 passed** |
| Live tests | **6 passed**, 33.54 s run |
| OSPF adjacencies Full | 8 / 8 directed adjacencies (2 per router) |
| EVPN BGP sessions Established | 8 / 8 sessions (2 per router) |
| EVPN VNI mapping | 4 VNIs per leaf: two L2 + two L3 |
| TenantA reachability | hosta1 ↔ hosta2 across leaves — pass |
| TenantB reachability | hostb1 ↔ hostb2 across leaves — pass |
| Tenant isolation | TenantA cannot reach TenantB — pass |
| Leaf uplink failure | **0.67 s** observed failover to the remaining spine |
| Restore | both tenants reconnect after `no shutdown` — pass |

Environment: WSL2 Ubuntu, Docker Engine 27.5.1, Containerlab 0.83.0, FRRouting 10.7.1.

The failure time is measured by the live test from after `shutdown` returned until both tenant pings succeeded; the test polls every 0.25 s. Full details: [docs/verification.md](docs/verification.md). Design and packet walks: [docs/design.md](docs/design.md).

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

To stop and remove the lab:

```bash
make down
```

**After a WSL restart:** Containerlab containers may still be listed as running, but the Linux bridges, VRF/VXLAN devices created by the bootstrap script are gone. Redeploy before testing:

```bash
make down
make up
```

```bash
# Optional: recreate only if needed
containerlab inspect -t build/evpn-fabric.clab.yml
```

## Commands

| Command | Purpose |
|---|---|
| `python -m evpnlab render` / `make render` | Generate FRR configs, Linux bootstrap scripts and Containerlab topology from `inventory/lab.yml` |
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
tests/                            14 unit tests + 6 live tests
docs/design.md                    architecture, address plan, VLAN/VNI table, packet walk
docs/verification.md              actual measured run
```

## Design highlights

- **Intent to config:** edit `inventory/lab.yml` and re-render; no per-router hand edits.
- **Validation before rendering:** reciprocal underlay links, /31 addressing, unique router IDs/VTEPs/VNIs, per-tenant gateway and subnet matching, host-to-leaf wiring.
- **Repeatable Linux data plane:** bootstrap creates Linux VRFs, bridges, SVIs, VXLAN devices, and suppresses ARP flooding on VXLAN ports so FRR EVPN's neighbour entries can be used.
- **Testable failure behavior:** shut leaf1's uplink to spine1; both tenants keep working through spine2, then the test restores the link.
- **No vendor image/licence needed:** plain FRRouting containers and Alpine hosts.

## Next milestones

1. Grow to **2 spines + 4 leaves** with a shared anycast gateway on every leaf for the tenant subnets.
2. Add a dual-homed host with EVPN multihoming (ESI/LACP) or an additional same-subnet cross-leaf test.
3. Add underlay/overlay transition tests (spine failure, BGP session failure), diagram export, screenshots and a short demo video.
4. GitHub Actions: unit tests and render drift check on every push.

## Related work

Configuration patterns were informed by the MIT-licensed [dbono711/clab-frr-evpn-vxlan](https://github.com/dbono711/clab-frr-evpn-vxlan) lab and the FRR EVPN documentation. This project is a smaller, independently generated two-tenant variant; see [LICENSE](LICENSE).
