# Multi-ESI investigation (not adopted)

Date: 2026-12-22–23. The verified project on main remains Milestone 6 with **one ESI** (dual1). This note records the experiments adding a second dual-homed host + second ESI; none produced stable routed traffic.

## Target

A second host dual2 (LACP across two leaves, new ESI id 2, sys-mac aa:aa:39:00:00:02, LACP system MAC aa:aa:aa:aa:aa:02). Same per-leaf bond pattern as dual1; only the ESI/Ethernet Segment differs.

## Attempts and observations

| Attempt | LACP / ESI control plane | Data plane |
|---|---|---|
| dual2 on VLAN10, leaf1 + leaf3, es-df-pref 101 | both ESIs up; host LACP aggregator up | dual1 -> 10.10.2.2 fails; dual2 -> 10.10.2.2 passes; MAC flags for dual1 change from peer-active to NX |
| dual2 on TenantB VLAN30, leaf1 + leaf3 | both ESIs up | both dual hosts failed cross-subnet (with df-pref 101); after df-pref 102 TenantB passed but TenantA (including hosta1) failed |
| dual2 on VLAN20, leaf2 + leaf4 (different leaf pair) | both ESIs up | dual2 worked, but hosta1/hosta3/dual1 -> hosta2 (10.10.2.2) failed |
| Same pair, dual2 df-preference mirrored per leaf (leaf1 100, leaf3 101) | DF roles split (leaf1 DF for ESI1, leaf3 DF for ESI2) | all TenantA cross-subnet pings failed, including single-homed hosta1 |
| The above with Linux neigh_suppress off | ESIs and LACP still up | results flapped between runs: after 45 s TenantA passed / TenantB failed; after another 30 s dual1 and TenantB failed again (flags NPI/NX reappeared) |
| Same pair VLAN10, remove leaf3's br10 SVI IP (centralized gateway on leaf1 only) | both ESIs and LACP up | hosta3 cannot reach gateway 10.10.1.1; hosta1 → hosta2 fails; dual1 and dual2 → hosta2 pass. Mixed result, not adopted |
| FRR **master nightly** (10.9.0-dev_git20261217, image digest 2026-12-17) with dual2 on VLAN10 leaf1 + leaf3, DF pref 101 | both ESIs and LACP up; OSPF 16/16, BGP sessions Established | same failure: single-homed hosta1 → hosta2 passes, but dual1 AND dual2 → hosta2 fail; after 75 s still fail; MAC flags `NP` on one MH host and `NX` on the other |

In every attempt OSPF adjacencies stayed Full, EVPN BGP sessions stayed Established, and both ESIs were reported `state up` with local + remote flags. Only the Linux forwarding path for routed subtraffic became inconsistent. Simple MD5 conflicts were ruled out: ESI ids, sys-macs, LACP system MACs, leaf bonds and host IPs were distinct.

## Pure-L2 isolation result (2026-12-24) — works

A minimal pure-L2 experiment ([experiments/pure-l2-mh](../experiments/pure-l2-mh/README.md)) uses two leaves, two LACP multihomed hosts (two distinct ESIs) and one single-homed host on one L2VNI (VNI 100). It deliberately has **no bridge IP/SVI, no VRF, no L3VNI and no anycast gateway**.

Result: both ESIs up (type LR), both dual hosts have local MAC entries with flag P, and all same-subnet pings pass (dual1↔dual2, dual1↔s1, dual2↔s1). Shutting leaf1:eth2 (dual1 link) or leaf2:eth3 (dual2 link) and restoring it also passed. This isolates the failure to the L3/SVI/anycast-gateway part of the full fabric; the L2 EVPN MH control plane with two ESIs is working.

## Similar upstream report

FRR issue **#13934** ("FRR EVPN Multihoming MAC-IP sync issue : Neighbor entries never become REACHABLE") describes two Ethernet Segments on the same leaf pair with a shared anycast SVI: neighbor entries get peer-active/local-inactive and never become REACHABLE. The issue was closed stale without a recorded fix. Our flags N (sync-neighs), I (local-inactive), P (peer-active), X (peer-proxy) resemble that state.

## Decision

Keep the Milestone 6 single-ESI topology as the verified baseline. Do not claim multi-ESI. Tried FRR master/nightly (10.9.0-dev_git20261217) too: same multi-ESI routed failure persists, so it is not a fixed-release-only issue. Possible future work: reduce to a pure L2 multihoming lab (no shared anycast SVI) for bug isolation or open an upstream issue with this minimal repro.
