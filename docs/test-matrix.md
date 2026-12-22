# Expanded live-test matrix (Milestone 6)

Run after `make up`:

```bash
RUN_LIVE=1 python -m pytest -q -m live -s
```

Latest measured run: **102 passed, 20 deselected in 191.05 s**. There are 15 live test functions; parameterization expands them to 102 cases.

| Group | Cases | Test function / parameter IDs | What it proves |
|---|---:|---|---|
| OSPF adjacencies | 1 | `test_ospf_adjacencies_are_full_on_every_router` | spine1/2 have 4 Full neighbours each; leaves have 2 each = 16 directed adjacencies |
| EVPN BGP sessions | 1 | `test_all_evpn_bgp_sessions_are_established` | all 16 directed iBGP EVPN sessions are Established |
| EVPN VNIs | 1 | `test_evpn_vni_types_are_present_on_all_leaves` | two L2 VNIs + two L3 VNIs per leaf, exact expected map |
| Anycast gateway identity | 1 | `test_anycast_gateway_ip_and_mac_are_shared_by_paired_leaves` | same SVI IP/MAC on leaf pairs; both leaves answer gateway ping |
| EVPN ESI state | 1 | `test_evpn_multihoming_esi_is_active_on_leaf_pair` | ESI up with local + remote flags on both leaves |
| LACP aggregation | 1 | `test_dual_homed_host_bond_is_an_aggregated_lacp_lag` | 802.3ad active, both host slaves Aggregator ID 1, shared LACP system MAC distinct from ESI sysmac, both TX > 0 |
| Same-tenant reachability | 32 | `test_same_tenant_reachability[<source>-><destination>]` | every ordered same-tenant host pair across the four leaves |
| Host → gateway | 9 | `test_each_host_reaches_its_anycast_gateway[<host>]` | every host can ping its local anycast gateway |
| Underlay loopback reachability | 30 | `test_router_loopback_underlay_reachability[<source>-><destination>]` | every ordered pair of the six router loopbacks is reachable from the source router |
| Leaf → VTEP | 16 | `test_leaf_reaches_every_vtep_loopback[<leaf>-><vtep>]` | every leaf can reach all four VTEP loopbacks |
| EVPN route types | 4 | `test_evpn_type2_type3_type5_routes_are_visible_on_leaf[<leaf>]` | each leaf's `show bgp l2vpn evpn` contains Type-2, Type-3 and Type-5 entries |
| Tenant isolation | 1 (6 probes) | `test_tenants_are_isolated_from_each_other` | cross-tenant probes fail in both directions, including dual1 |
| Dual-homed access-link failure | 2 | `test_dual_homed_host_survives_one_access_link_failure[dual1-leaf1:eth5]`, `[dual1-leaf3:eth5]` | dual1 keeps reaching gateway + three hosts; LACP restores both members after link up |
| Leaf uplink failure | 1 | `test_leaf_uplink_failure_fails_over_to_remaining_spine` | leaf1 OSPF adjacency to spine1 disappears, all 32 tenant pings pass via spine2, full OSPF recovery |
| Spine1 isolation | 1 | `test_spine_failure_keeps_fabric_forwarding` | all four spine1 uplinks shut, leaves keep only spine2 adjacency, all 32 pings pass, all 16 OSPF + 16 EVPN sessions restored |
| **Total** | **102** | **15 functions** | **102 passed in 191.05 s** |

## Latest measured times

| Event | Result |
|---|---|
| Dual-homed access failure, leaf1:eth5 | 1.41 s |
| Dual-homed access failure, leaf3:eth5 | 1.63 s |
| Leaf1 uplink failure | 0.71 s |
| Spine1 isolation | 14.53 s |

Each timing is measured by the test after the failure command returns; the test polls every 0.25 s for the relevant ping targets, so the values include test-check overhead.

## Scope

The test matrix covers one dual-homed host (`dual1`, two access links, one ESI) and the current four-leaf/two-tenant topology. A trial adding a second dual-homed host/ESI caused inconsistent cross-subnet forwarding in FRR 10.7 and was reverted; it is not part of this matrix.
