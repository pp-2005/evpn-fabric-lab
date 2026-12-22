# Demo script (2–3 minute recording)

Run inside WSL2 Ubuntu from `~/evpn-fabric-lab` after `source .venv/bin/activate`.

## Before recording

```bash
make down
make up
```

Wait until OSPF is Full (roughly 15–25 s after deploy). Resize the terminal cleanly and have one pane for commands and outputs.

## 0:00–0:25 — Show what was built

```bash
make test
docker ps --format 'table {{.Names}}\t{{.Status}}' | grep clab-evpn-fabric-lab
```

Say: **2 spines, 4 leaves, 8 single-homed hosts plus 1 dual-homed host, 2 tenants, EVPN/VXLAN with symmetric IRB and anycast gateways.**
Show the diagram in README or docs/topology.svg.

## 0:25–0:50 — Underlay + EVPN control plane

```bash
docker exec clab-evpn-fabric-lab-leaf1 vtysh -c 'show ip ospf neighbor'
docker exec clab-evpn-fabric-lab-leaf1 vtysh -c 'show bgp l2vpn evpn summary'
docker exec clab-evpn-fabric-lab-leaf1 vtysh -c 'show evpn vni'
docker exec clab-evpn-fabric-lab-leaf1 vtysh -c 'show evpn es'
```

Point at: **two Full OSPF neighbours per leaf, two Established EVPN spines, four VNIs per leaf, ESI up with local + remote flags.**

## 0:50–1:20 — Tenants and anycast

```bash
docker exec clab-evpn-fabric-lab-hosta1 ping -c2 10.10.2.2   # TenantA across leaves
docker exec clab-evpn-fabric-lab-hosta3 ping -c2 10.10.2.2   # same, from the other anycast leaf
docker exec clab-evpn-fabric-lab-hosta1 ping -c2 10.20.1.2   # TenantB: must fail
```

Say: **anycast gateway 10.10.1.1 with the same MAC exists on leaf1 and leaf3; TenantA reaches TenantB's subnet? No — isolation.**
Optionally show the gateway is local on both leaves:

```bash
docker exec clab-evpn-fabric-lab-hosta1 ping -c1 10.10.1.1
docker exec clab-evpn-fabric-lab-hosta3 ping -c1 10.10.1.1
```

## 1:20–1:45 — Show LACP and the dual-homed host

```bash
docker exec clab-evpn-fabric-lab-dual1 cat /proc/net/bonding/bond0 | grep -E 'Bonding Mode|LACP active|LACP rate|Slave Interface|MII Status|Aggregator ID'
docker exec clab-evpn-fabric-lab-leaf1 cat /sys/class/net/mhbond1/bonding/ad_actor_system
docker exec clab-evpn-fabric-lab-dual1 ping -c2 10.10.2.2
```

Point at: **IEEE 802.3ad, LACP active, both slaves Aggregator ID 1, shared leaf LACP system MAC aa:aa:aa:aa:aa:01, dual1 can reach a routed subnet.**

## 1:45–2:20 — Failure injection

```bash
docker exec clab-evpn-fabric-lab-leaf1 ip link set dev eth5 down
sleep 2
docker exec clab-evpn-fabric-lab-dual1 ping -c4 10.10.2.2
docker exec clab-evpn-fabric-lab-dual1 ping -c1 10.10.1.1
docker exec clab-evpn-fabric-lab-leaf1 ip link set dev eth5 up
```

Say: **the host bond detects carrier loss with miimon 100; traffic uses leaf3. Restoring the link brings both LACP slaves back. The full pytest measured 1.40 s for this dual-homed link failure.**

## 2:20–2:45 — Full regression + close

```bash
RUN_LIVE=1 python -m pytest -q -m live -s
```

Expected ending: **11 passed**, with printed failover lines such as:

```text
Observed dual-homed failover time: 1.40s
Observed leaf-uplink failover time: 0.60s
Observed spine1 failure recovery time: 12.53s
```

Say: **The suite covers OSPF, EVPN BGP, VNI/ESI state, anycast, 32 directed tenant pings, tenant isolation, dual-homed link failure, leaf uplink failure and full spine1 isolation.**
