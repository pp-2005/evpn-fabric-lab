# Design notes — EVPN Fabric Lab

## Goal

Take the OSPF/eBGP knowledge from NetOps Lab into data-center networking: a multi-tenant spine–leaf fabric where endpoint subnets live in VXLAN and EVPN carries MAC/IP and prefix reachability.

## Milestone 6 (live-verified)

- **2 spines:** spine1 (router-id 172.29.1.1), spine2 (172.29.1.2)
- **4 leaves:** leaf1 (172.29.1.3, VTEP 172.30.1.3), leaf2 (172.29.1.4, VTEP 172.30.1.4), leaf3 (172.29.1.5, VTEP 172.30.1.5), leaf4 (172.29.1.6, VTEP 172.30.1.6)
- **8 single-homed hosts:** two per leaf (one per tenant) plus **1 dual-homed host** `dual1` (TenantA VLAN 10, 10.10.1.4)
- **2 tenants:** TenantA (VRF table 100, L3 VNI 1000); TenantB (VRF table 200, L3 VNI 2000)
- **Shared anycast gateways:** each VLAN/subnet exists on two leaves with the same SVI IP and MAC
- **EVPN all-active multihoming:** dual1 is bonded across leaf1 and leaf3 with **802.3ad LACP**; those leaves share one LACP LAG and one Ethernet Segment (ESI)
- **Spine isolation tested:** all four uplinks on spine1 are shut; leaves retain spine2 and all 32 tenant pings remain reachable, with 12.53 s measured to adjacency + ping recovery

## Underlay address plan (all links /31)

| Link | Leaf endpoint | Spine endpoint |
|---|---|---|
| leaf1–spine1 | leaf1 eth1 172.16.1.1/31 | spine1 eth1 172.16.1.0/31 |
| leaf2–spine1 | leaf2 eth1 172.16.1.3/31 | spine1 eth2 172.16.1.2/31 |
| leaf3–spine1 | leaf3 eth1 172.16.1.5/31 | spine1 eth3 172.16.1.4/31 |
| leaf4–spine1 | leaf4 eth1 172.16.1.7/31 | spine1 eth4 172.16.1.6/31 |
| leaf1–spine2 | leaf1 eth2 172.16.1.9/31 | spine2 eth1 172.16.1.8/31 |
| leaf2–spine2 | leaf2 eth2 172.16.1.11/31 | spine2 eth2 172.16.1.10/31 |
| leaf3–spine2 | leaf3 eth2 172.16.1.13/31 | spine2 eth3 172.16.1.12/31 |
| leaf4–spine2 | leaf4 eth2 172.16.1.15/31 | spine2 eth4 172.16.1.14/31 |

OSPF area 0 covers 172.16.1.0/24 plus each router's /32 loopback and each leaf's VTEP loopback. All links are point-to-point. Each leaf has two equal-cost paths via spine1 and spine2.

Router loopbacks: spine1 .1, spine2 .2, leaf1 .3, leaf2 .4, leaf3 .5, leaf4 .6 in 172.29.1.0/32. VTEP loopbacks: leaf1 172.30.1.3, leaf2 172.30.1.4, leaf3 172.30.1.5, leaf4 172.30.1.6.

## Tenants, VLANs and anycast gateways

| Tenant | VRF table | L3 VNI | Rt | VLAN / L2 VNI | Subnet | Anycast gateway (IP / MAC) | Leaf pair | Hosts |
|---|---|---|---|---|---|---|---|---|
| TenantA | 100 | 1000 | 65000:1000 | 10 / 10 | 10.10.1.0/24 | 10.10.1.1 / aa:bb:cc:dd:10:01 | leaf1, leaf3 | hosta1 .2, hosta3 .3, dual1 .4 (dual-homed) |
| TenantA | 100 | 1000 | 65000:1000 | 20 / 20 | 10.10.2.0/24 | 10.10.2.1 / aa:bb:cc:dd:20:01 | leaf2, leaf4 | hosta2 .2, hosta4 .3 |
| TenantB | 200 | 2000 | 65000:2000 | 30 / 30 | 10.20.1.0/24 | 10.20.1.1 / aa:bb:cc:dd:30:01 | leaf1, leaf3 | hostb1 .2, hostb3 .3 |
| TenantB | 200 | 2000 | 65000:2000 | 40 / 40 | 10.20.2.0/24 | 10.20.2.1 / aa:bb:cc:dd:40:01 | leaf2, leaf4 | hostb2 .2, hostb4 .3 |

L2 VNI route targets are `65000:<vni>`. Each leaf has both tenant VRFs and both L3VNIs; it only creates the two local L2 VNIs listed for it above.

## Control plane

- **Underlay:** OSPF point-to-point on all eight leaf–spine links; router and VTEP loopbacks are advertised with `ip ospf passive` and the summary `172.16.1.0/24`.
- **BGP overlay:** all routers use AS 65000. Each leaf peers with both spines over loopback (`update-source lo`, internal peer group OVERLAY), giving 16 directed EVPN sessions in total. Spines are EVPN route reflectors (`neighbor OVERLAY route-reflector-client` under `address-family l2vpn evpn`).
- **EVPN:** `advertise-all-vni` exports local L2 VNIs. Each tenant VRF has `router bgp 65000 vrf <name>`, `redistribute connected` in IPv4 unicast, then `advertise ipv4 unicast` + `advertise-pip` in EVPN to export Type-5 prefix routes with the tenant L3VNI. Type-2 MAC/IP and Type-3 IMET routes are also present.
- **Symmetric IRB:** the ingress leaf routes in the tenant VRF; traffic to a remote tenant subnet is encapsulated with that tenant's L3VNI. The egress leaf decapsulates into the same VRF and forwards out its local SVI/host port.
- **Anycast gateway:** for each VLAN pair, both leaves configure the same SVI IP and MAC on the bridge. Each host uses that gateway. The same VNI and same subnet are advertised by two leaves; the live test checks IP/MAC equality and that both leaves answer gateway pings.
- **EVPN multihoming:** see the next section.

## EVPN multihoming with 802.3ad LACP (Milestone 5)

`dual1` has one Linux bond `bond0` (**IEEE 802.3ad LACP**, miimon 100, `lacp_rate fast`, `xmit_hash_policy layer3+4`) with two member links:

- `dual1:eth1` ↔ `leaf1:eth5`
- `dual1:eth2` ↔ `leaf3:eth5`

On both leaf1 and leaf3, the access port is a Linux bond named `mhbond1` (member eth5) attached to the same anycast bridge `br10`. FRR configures the shared Ethernet Segment on the leaf-side bond:

```text
interface mhbond1
 evpn mh es-df-pref 101
 evpn mh es-id 1
 evpn mh es-sys-mac aa:aa:39:00:00:01
exit
```

This produces the ESI `03:aa:aa:39:00:00:01:00:00:01`. Both spine-facing leaf interfaces carry `evpn mh uplink`. The live test reads `show evpn es json` on both leaves and asserts the ESI is present with state `up` and both `local` and `remote` flags; leaf3 is the non-DF for BUM traffic. `dual1` reports two up bond slaves and both transmit packets (active-active path usage).

Both leaf bonds also share the LACP system ID `aa:aa:aa:aa:aa:01` (`/sys/class/net/mhbond1/bonding/ad_actor_system`), and both host slaves are in **Aggregator ID 1**. That identity is deliberately distinct from the ESI system MAC (`aa:aa:39:00:00:01`): when the same MAC was used for both roles, LACP came up but EVPN routed traffic failed (cross-subnet pings 100% loss). With the distinct shared LACP system MAC, all data-plane pings pass. The test asserts both the LACP aggregation and the ESI state.

## Linux data plane (per leaf)

Created by the generated bootstrap script around FRR startup:

- `lo1` dummy: VTEP source (172.30.1.x).
- `TenantA` and `TenantB` Linux VRFs (tables 100 / 200) on every leaf.
- For each local service: a bridge `brX` (also the SVI with gateway IP), a VXLAN device `vniX` with `nolearning` and local VTEP, host port attached to the bridge, VXLAN neighbour suppression enabled.
- A per-tenant L3VNI VXLAN device `vni1000`/`vni2000` attached to a shim bridge `br1000`/`br2000` enslaved to the VRF.
- Hosts get their tenant IP and default route via their local anycast SVI.
- leaf1/leaf3 additionally create `mhbond1` (802.3ad, miimon 100, LACP active/fast), write the shared LACP system MAC to `ad_actor_system`, enslave `eth5`, and attach it as an access port to `br10`; the `dual1` bootstrap creates `bond0` through sysfs (mode 4 = 802.3ad, miimon 100, fast LACP) with its two member links and the 10.10.1.4/24 address.

See [docs/test-matrix.md](test-matrix.md) for the 102-case live coverage map. A further extension with two dual-homed hosts / two ESIs was trialed but caused inconsistent cross-subnet forwarding in FRR 10.7 and was reverted; the verified scope remains one ESI/one dual-homed host.

## Example packet walks

**Same subnet, different leaves** — hosta1 (leaf1) → hosta3 (leaf3, both 10.10.1.0/24): leaf1 bridges toward the local br10 SVI, learns hosta3's MAC/IP via EVPN Type-2 and sends the frame in VXLAN VNI 10 to leaf3. No L3VNI is used.

**Different subnet, different leaves** — hosta1 (leaf1) → hosta2 (leaf2, 10.10.2.0/24): leaf1 looks up its TenantA VRF and uses an EVPN Type-5 route for 10.10.2.0/24, encapsulated with L3VNI 1000 toward a leaf advertising that subnet. The egress leaf decapsulates into TenantA and forwards to hosta2. Return traffic mirrors this.

**Anycast gateway** — because leaf1 and leaf3 both own 10.10.1.1 with the same MAC, a host's gateway is always local regardless of which of the two leaves it attaches to.

## Failure model

Three failures are tested:

1. **Leaf uplink failure** — shut `leaf1:eth1` (uplink to spine1) with vtysh. OSPF removes the affected adjacencies; the remaining leaf1–spine2 paths carry traffic. The test waits for two representative tenant pings, records the time (0.71 s in this run, 0.25 s polling), verifies all 32 same-tenant pings during failure, then issues `no shutdown` and waits for ping, OSPF and ESI recovery.
2. **Dual-homed access-link failure** — `ip link set dev eth5 down` on leaf1. The host bond's miimon removes eth1; traffic uses eth2 → leaf3. The test waits for four targets to respond (including hosta1 on leaf1 via the overlay), records the time (1.41 s from leaf1:eth5 down, 1.63 s from leaf3:eth5 down, 0.25 s polling), then brings eth5 back up; both host bond slaves return and all 32 pings pass again.

3. **Spine1 isolation** — all four uplinks on spine1 are shut with vtysh. All four leaves lose their spine1 OSPF adjacency and keep only the Full adjacency to spine2; all 32 tenant pings still pass. The test measures from after the last shutdown command returns until the leaves show only spine2 and all pings pass: **14.53 s** in this run. It then restores all four interfaces and waits until all 16 OSPF adjacencies, all 16 EVPN BGP sessions and all 32 pings are back.

Scope limits (not yet implemented): no BFD, no external border/Internet edge, no traffic generator; only one dual-homed host / one Ethernet Segment is covered.

## References

- [FRR EVPN documentation](https://docs.frrouting.org/en/latest/evpn.html)
- [dbono711/clab-frr-evpn-vxlan](https://github.com/dbono711/clab-frr-evpn-vxlan) — MIT-licensed EVPN/Containerlab reference lab
