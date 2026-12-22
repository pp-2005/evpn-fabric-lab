# Live verification record — Milestone 4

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
| `python -m pytest -q -m "not live"` | **19 passed** |
| `RUN_LIVE=1 python -m pytest -q -m live -s` | **11 passed**, 154.43 s |
| OSPF adjacencies Full | **16 / 16** directed (spine1/2: 4 each; leaf1–4: 2 each) |
| EVPN BGP sessions Established | **16 / 16** (spine1/2: 4 each; leaf1–4: 2 each) |
| EVPN VNI types | leaf1/leaf3: L2 10,30 + L3 1000,2000; leaf2/leaf4: L2 20,40 + L3 1000,2000 |
| Shared anycast gateway IP + MAC | 4 gateways: same IP/MAC on leaf1+leaf3 (VLAN 10/30), leaf2+leaf4 (VLAN 20/40); every host reaches its gateway |
| EVPN multihoming | one ESI `03:aa:aa:39:00:00:01:00:00:01`, state `up` with local+remote flags on leaf1 + leaf3 |
| Dual-homed host bond | bond0 balance-rr/miimon 100; both eth1 + eth2 up and transmitting |
| Same-tenant directed pings | **32 / 32** (TenantA 20, TenantB 12; includes dual1 to all TenantA peers) |
| Tenant isolation | 5 cross-tenant probes blocked (includes dual1) |
| Dual-homed access-link failure | **1.39 s** observed when leaf1:eth5 is shut; dual1 still reaches gateway, hosta1, hosta3, hosta2 |
| Leaf1 uplink failure | **0.66 s** observed failover to spine2, with all tenant pings still passing |
| Spine1 isolation | all 4 spine1 uplinks shut; 4 leaves retain only spine2 as Full neighbour; all 32 pings pass; **12.40 s** measured to adjacency + ping recovery |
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

An 802.3ad LACP trial was not adopted: the host bond reported IEEE 802.3ad Dynamic link aggregation with eth1/eth2 in the same aggregator, but cross-subnet and routed traffic failed while the same test passed under balance-rr. The verified configuration is therefore still balance-rr.

## Still to capture

- [ ] Topology screenshot or diagram export
- [ ] Before/after failover screenshot
- [ ] 2–3 minute demo video
