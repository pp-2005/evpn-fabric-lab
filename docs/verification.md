# Live verification record — Milestone 1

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
| `python -m pytest -q -m "not live"` | **14 passed** |
| `RUN_LIVE=1 python -m pytest -q -m live -s` | **6 passed**, 33.54 s |
| OSPF adjacencies Full | 8 / 8 directed adjacencies (2 per router) |
| EVPN BGP sessions Established | 8 / 8 sessions (2 per router) |
| EVPN VNI types | leaf1: L2 10/30 + L3 1000/2000; leaf2: L2 20/40 + L3 1000/2000 |
| TenantA cross-leaf | hosta1 ↔ hosta2 (10.10.2.2) passes |
| TenantB cross-leaf | hostb1 ↔ hostb2 (10.20.2.2) passes |
| Tenant isolation | hosta1 cannot reach 10.20.1.2 or 10.20.2.2 |
| Leaf1 uplink failure | **0.67 s** observed failover to spine2, both tenants |
| After `no shutdown` | both tenants pass again; leaf1 has two Full OSPF adjacencies |
| EVPN route types observed | Type-2 (MAC/IP), Type-3 (IMET), Type-5 (IP prefix) in `show bgp l2vpn evpn` |

The failover time is the live test's measurement from immediately after `shutdown` returned until both tenant pings succeeded. The polling interval is 0.25 s, so this number includes test-check overhead and is not a pure protocol convergence timer.

## Commands

```bash
source .venv/bin/activate
python -m evpnlab render
make preflight
make up
make test
RUN_LIVE=1 python -m pytest -q -m live -s
```

## Observed sample (leaf1 after failure)

```text
leaf1# show ip ospf neighbor
172.29.1.2  ... Full/-  ... eth2:172.16.1.9
```

After restoring eth1, both 172.29.1.1 and 172.29.1.2 are Full again.

```text
leaf1# show evpn vni
10    L2  vni10    br10     TenantA
30    L2  vni30    br30     TenantB
1000  L3  vni1000  -        TenantA
2000  L3  vni2000  -        TenantB
```

## Still to capture

- [ ] Topology screenshot or diagram export
- [ ] Before/after failover screenshot
- [ ] 2–3 minute demo video
