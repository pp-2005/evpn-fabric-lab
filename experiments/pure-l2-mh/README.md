# Pure L2 EVPN multihoming reproducer (no SVI, no L3VNI, no anycast gateway)

Minimal two-leaf experiment to isolate whether the FRR EVPN-MH multi-ESI issue needs L3/anycast gateway.

- leaf1 + leaf2: FRR 10.7.1, OSPF underlay on 172.16.1.0/31, iBGP EVPN peer over loopbacks, one L2VNI (VNI 100, RT 65000:100).
- No bridge IP, no VRF, no L3VNI, no anycast gateway. br10 is a pure L2 bridge.
- dual1: LACP bond0 to leaf1:eth2 + leaf2:eth2, IP 10.10.1.2/24, ESI 1.
- dual2: LACP bond0 to leaf1:eth3 + leaf2:eth3, IP 10.10.1.3/24, ESI 2.
- s1: single-homed host on leaf2:eth4, IP 10.10.1.4/24 (no gateway needed; same L2 subnet).
- Test: ping among 10.10.1.2 / .3 / .4, all on the same VNI. Check both ESIs up.

This is an experiment/reproducer; the production milestone remains Milestone 6.

## Verified result (2026-12-24)

Run after deploying with Containerlab 0.83.0 and FRR 10.7.1.

- Both leaves reach OSPF Full and the iBGP EVPN session is Established.
- Both Ethernet Segments are up: ESI 03:aa:aa:39:00:00:01:00:00:01 (mhbond1) and 03:aa:aa:39:00:00:02:00:00:02 (mhbond2), type LR.
- Leaf1 MAC table shows both multihomed host MACs as local with flag P (peer-active).
- All same-subnet pings pass: dual1 (10.10.1.2) ↔ dual2 (10.10.1.3), dual1 ↔ s1 (10.10.1.4), dual2 ↔ s1.
- After shutting leaf1:eth2 (one of dual1's two links), dual1 still pings dual2 and s1; after restore both pings pass.
- After shutting leaf2:eth3 (one of dual2's two links), dual2 still pings dual1 and s1; after restore both pings pass.

Conclusion: two ESIs work when there is no SVI, VRF, L3VNI or anycast gateway. The multi-ESI failure in the full fabric is associated with the L3/anycast gateway path (neighbour sync / distributed gateway), not the L2 EVPN multihoming control plane itself. See ../docs/multi-esi-investigation.md.

## Run

From the repo root in WSL2 Ubuntu (Containerlab + Docker already running):

```bash
cd experiments/pure-l2-mh
containerlab deploy -t lab.yml
# wait ~30 s then:
docker exec clab-evpn-mh-l2-dual1 ping -c2 10.10.1.3
docker exec clab-evpn-mh-l2-dual1 ping -c2 10.10.1.4
docker exec clab-evpn-mh-l2-leaf1 vtysh -c 'show evpn es'
containerlab destroy -t lab.yml --cleanup
```
