# Live verification record — Milestone 2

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
| `python -m pytest -q -m "not live"` | **15 passed** |
| `RUN_LIVE=1 python -m pytest -q -m live -s` | **7 passed**, 68.35 s |
| OSPF adjacencies Full | **16 / 16** directed (spine1/2: 4 each; leaf1–4: 2 each) |
| EVPN BGP sessions Established | **16 / 16** (spine1/2: 4 each; leaf1–4: 2 each) |
| EVPN VNI types | leaf1/leaf3: L2 10,30 + L3 1000,2000; leaf2/leaf4: L2 20,40 + L3 1000,2000 |
| Shared anycast gateway IP + MAC | 4 gateways: same IP/MAC on leaf1+leaf3 (VLAN 10/30), leaf2+leaf4 (VLAN 20/40); every host reaches its gateway |
| Same-tenant directed pings | **24 / 24** (all host pairs in TenantA and TenantB; includes same-VLAN and different-VLAN across leaves) |
| Tenant isolation | 4 cross-tenant probes blocked |
| Leaf1 uplink failure | **0.78 s** observed failover to spine2, with all tenant pings still passing |
| After `no shutdown` | all tenant pings pass and all 16 OSPF adjacencies are Full again |

The failover time is the live test's measurement from immediately after `shutdown` returned until the two representative tenant pings succeeded. The polling interval is 0.25 s, so this number includes test-check overhead and is not a pure protocol convergence timer.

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

After restoring eth1, both 172.29.1.1 and 172.29.1.2 are Full again. Leaf1 still has OSPF adjacency via spine2 and all tenant pings succeed during the failure. Gateway IP/MAC pairs were asserted with `ip -o -4 addr` and `ip -o link` on both leaves sharing each subnet.

## Still to capture

- [ ] Topology screenshot or diagram export
- [ ] Before/after failover screenshot
- [ ] 2–3 minute demo video
