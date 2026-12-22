# Live verification record — Milestone 6

Measured on 2026-12-22 (Asia/Bangkok).

## Environment

| Item | Value |
|---|---|
| Windows / WSL | WSL2 Ubuntu; Docker Engine inside the WSL distro |
| Docker | 27.5.1 |
| Containerlab | 0.83.0 |
| FRR image | `quay.io/frrouting/frr:10.7.1` |
| Host image | `alpine:3.20` |
| Python | 3.12 (Ubuntu virtualenv) |

## Results

| Evidence | Result |
|---|---|
| `python -m pytest -q -m "not live"` | **20 passed** |
| `RUN_LIVE=1 python -m pytest -q -m live -s` | **102 passed**, 191.05 s (expanded matrix; see test-matrix.md) |
| OSPF adjacencies Full | **16 / 16** directed (spine1/2: 4 each; leaf1–4: 2 each) |
| EVPN BGP sessions Established | **16 / 16** (spine1/2: 4 each; leaf1–4: 2 each) |
| EVPN VNI types | leaf1/leaf3: L2 10,30 + L3 1000,2000; leaf2/leaf4: L2 20,40 + L3 1000,2000 |
| Shared anycast gateway IP + MAC | 4 gateways: same IP/MAC on leaf1+leaf3 (VLAN 10/30), leaf2+leaf4 (VLAN 20/40); every host reaches its gateway |
| EVPN multihoming | one ESI `03:aa:aa:39:00:00:01:00:00:01`, state `up` with local+remote flags on leaf1 + leaf3 |
| LACP | host + leaf bonds IEEE 802.3ad active; host eth1 + eth2 share Aggregator ID 1; leaves share LACP system MAC aa:aa:aa:aa:aa:01; LACP fast PDUs |
| Dual-homed host bond | both eth1 + eth2 MII up and transmitting; miimon 100 |
| Same-tenant directed pings | **32 / 32** (TenantA 20, TenantB 12; includes dual1 to all TenantA peers) |
| Tenant isolation | 5 cross-tenant probes blocked (includes dual1) |
| Dual-homed access-link failure | **1.41 s** from leaf1:eth5 down, **1.63 s** from leaf3:eth5 down; dual1 still reaches gateway, hosta1, hosta3, hosta2 |
| Leaf1 uplink failure | **0.71 s** observed failover to spine2, with all tenant pings still passing |
| Spine1 isolation | all 4 spine1 uplinks shut; 4 leaves retain only spine2 as Full neighbour; all 32 pings pass; **14.53 s** measured to adjacency + ping recovery |
| After restore | 32 pings pass, 16 OSPF adjacencies Full, all 16 EVPN BGP sessions Established, both dual1 bond slaves up again |

The failure times are live-test measurements: dual-homed failover from after leaf1:eth5 is set down until dual1 reaches four representative targets; leaf-uplink failover from after `shutdown` returns until two representative tenant pings succeed; spine1 isolation from after all four shutdown commands return until every leaf has only spine2 as a Full OSPF neighbour and all 32 same-tenant pings succeed. Polling is every 0.25 s, so the numbers include test-check overhead and are not pure protocol convergence timers.

## Commands

```bash
source .venv/bin/activate
python -m evpnlab render
make preflight
make up
make test
RUN_LIVE=1 python -m pytest -q -m live -s
```

## Observed sample after leaf1:eth1 shutdown

```text
leaf1# show ip ospf neighbor
172.29.1.2  ... Full/-  ... eth2:172.16.1.9
```

After restoring eth1, both 172.29.1.1 and 172.29.1.2 are Full again. Leaf1 still has OSPF adjacency via spine2 and all tenant pings succeed during the failure. Gateway IP/MAC pairs were asserted with `ip -o -4 addr` and `ip -o link` on both leaves sharing each subnet. For the multihomed test, `/proc/net/bonding/bond0` showed both eth1 and eth2 MII up after restore, and both TX counters were non-zero before failure. In the spine1 isolation run, the test waited for each leaf to show only 172.29.1.2 as a Full neighbour, then for all 32 pings to pass; after restoring spine1 it waited for all 16 OSPF adjacencies, all 16 EVPN sessions and all 32 pings.

LACP note: a first 802.3ad trial that reused the ESI system MAC (`aa:aa:39:00:00:01`) as the leaf LACP system MAC produced an up aggregator but failed routed/subnet traffic. Using a separate shared LACP system MAC (`aa:aa:aa:aa:aa:01`) made the data plane pass. With it, host eth1 + eth2 share Aggregator ID 1, leaf1 + leaf3 report 802.3ad active, and all post-change tests pass.

## Extended coverage

The Milestone 6 run expands the suite to 102 parameterized live cases plus 20 unit tests. See [test-matrix.md](test-matrix.md) for all groups and case counts. A multi-ESI / second dual-homed host trial was reverted after FRR 10.7 showed inconsistent cross-subnet forwarding; current verified scope is one ESI and one dual-homed host.

## Still to capture

- [ ] Topology screenshot or diagram export
- [ ] Before/after failover screenshot
- [ ] 2–3 minute demo video
