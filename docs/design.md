# Design notes — EVPN Fabric Lab

## Goal

Take the OSPF/eBGP knowledge from NetOps Lab into data-center networking: a multi-tenant spine–leaf fabric where endpoint subnets live in VXLAN, and EVPN carries MAC/IP and prefix reachability.

## This milestone (live-verified)

- **2 spines:** spine1 (router-id 172.29.1.1), spine2 (172.29.1.2)
- **2 leaves:** leaf1 (172.29.1.3, VTEP 172.30.1.3), leaf2 (172.29.1.4, VTEP 172.30.1.4)
- **4 hosts:** hosta1/hostb1 on leaf1; hosta2/hostb2 on leaf2
- **2 tenants:** TenantA (VRF table 100, L3 VNI 1000); TenantB (VRF table 200, L3 VNI 2000)

## Address plan

### Underlay (/31 links)

| Link | Endpoint A | Endpoint B |
|---|---|---|
| leaf1–spine1 | leaf1 eth1 172.16.1.1/31 | spine1 eth1 172.16.1.0/31 |
| leaf2–spine1 | leaf2 eth1 172.16.1.3/31 | spine1 eth2 172.16.1.2/31 |
| leaf1–spine2 | leaf1 eth2 172.16.1.9/31 | spine2 eth1 172.16.1.8/31 |
| leaf2–spine2 | leaf2 eth2 172.16.1.11/31 | spine2 eth2 172.16.1.10/31 |

OSPF area 0 covers 172.16.1.0/24 plus each router's /32 loopbacks (and each leaf's VTEP loopback). All underlay links are point-to-point; OSPF installs two equal-cost paths between leaves.

### Overlay and tenants

| Tenant | VRF table | L3 VNI | Route target | Local subnet (leaf) | Host | Gateway / SVI |
|---|---|---|---|---|---|---|
| TenantA | 100 | 1000 | 65000:1000 | 10.10.1.0/24 (leaf1, VNI 10) | hosta1 10.10.1.2/24 | 10.10.1.1 on br10 |
| TenantA | 100 | 1000 | 65000:1000 | 10.10.2.0/24 (leaf2, VNI 20) | hosta2 10.10.2.2/24 | 10.10.2.1 on br20 |
| TenantB | 200 | 2000 | 65000:2000 | 10.20.1.0/24 (leaf1, VNI 30) | hostb1 10.20.1.2/24 | 10.20.1.1 on br30 |
| TenantB | 200 | 2000 | 65000:2000 | 10.20.2.0/24 (leaf2, VNI 40) | hostb2 10.20.2.2/24 | 10.20.2.1 on br40 |

L2 VNI route targets are `65000:<vni>`; L3 VNI route targets are `65000:<l3vni>`. Router IDs give unique RDs for each leaf.

## Control plane

- **Underlay:** OSPF point-to-point on all leaf–spine links; leaf and VTEP loopbacks are advertised with `ip ospf passive`.
- **BGP overlay:** all routers use AS 65000. Each leaf peers with both spines over loopback (`update-source lo`, internal peer group OVERLAY). Spines are EVPN route reflectors (`neighbor OVERLAY route-reflector-client` under `address-family l2vpn evpn`).
- **EVPN:** leaves run `advertise-all-vni`. Type-2 MAC/IP and Type-3 IMET routes are learned for local L2VNIs. Each tenant VRF runs `router bgp 65000 vrf <name>` with `address-family ipv4 unicast` + `redistribute connected` inside the VRF, then `address-family l2vpn evpn` + `advertise ipv4 unicast` + `advertise-pip` to export a Type-5 prefix route with the tenant L3VNI.
- **Symmetric IRB:** ingress leaf routes in the tenant VRF to the remote subnet via EVPN; the packet is VXLAN-encapsulated with the L3VNI. The egress leaf decapsulates into the same tenant VRF and forwards out the local SVI's host port. Both leaves know both tenant L3VNIs. This milestone uses one leaf per subnet; the gateway is local to the leaf owning the subnet.

## Linux data plane (per leaf)

Created by the generated bootstrap script before/with FRR startup:

- `lo1` dummy: VTEP source (172.30.1.3 / 172.30.1.4).
- `TenantA` and `TenantB` Linux VRFs (tables 100 / 200).
- For each local service: a bridge `brX` (also the SVI with gateway IP), a VXLAN device `vniX` with `nolearning` and local VTEP, host port attached to the bridge, VXLAN neighbour suppression enabled.
- A per-tenant L3VNI VXLAN device `vni1000`/`vni2000` attached to a shim bridge `br1000`/`br2000` enslaved to the VRF.
- Hosts get their tenant IP and default route via their local SVI.

### Example packet walk: hosta1 (leaf1) → hosta2 (leaf2)

1. hosta1 sends to its default gateway 10.10.1.1 (br10 on leaf1). Leaf1 looks up in VRF TenantA/table 100.
2. The route to 10.10.2.0/24 is an EVPN Type-5 route whose next hop is leaf2's VTEP 172.30.1.4 and whose VNI is 1000.
3. Leaf1 encapsulates with VXLAN VNI 1000 toward 172.30.1.4 over the equal-cost OSPF underlay (spine1 or spine2).
4. Leaf2 decapsulates VNI 1000 into TenantA and forwards to hosta2 through br20/eth3.
5. Return traffic uses 10.10.1.0/24's Type-5 route on leaf2 and VNI 1000 back to leaf1.

## Failure model

The live test shuts `leaf1:eth1` (uplink to spine1) with vtysh. OSPF removes the affected adjacency; the remaining leaf1–spine2–leaf2 path carries both tenants' traffic. The test waits for both pings to succeed (0.25 s polling), records the elapsed time, then issues `no shutdown` and waits for both OSPF adjacencies on leaf1 to return. Primary/backup symmetry: leaf1 has a second equal-cost path because of its second uplink.

Scope limits: no EVPN multihoming, no distributed anycast gateway across multiple leaves, no BFD, no external fabric border, no traffic generator. Those stay in the roadmap until implemented and measured.

## References

- [FRR EVPN documentation](https://docs.frrouting.org/en/latest/evpn.html)
- [dbono711/clab-frr-evpn-vxlan](https://github.com/dbono711/clab-frr-evpn-vxlan) — MIT-licensed EVPN/Containerlab reference lab
