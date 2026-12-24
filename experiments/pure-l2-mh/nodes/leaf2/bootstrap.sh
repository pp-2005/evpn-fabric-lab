#!/bin/bash
set -euo pipefail
sysctl -qw net.ipv6.conf.all.disable_ipv6=1 || true
sysctl -qw net.ipv6.conf.default.disable_ipv6=1 || true
ip link add name lo1 type dummy
ip link set dev lo1 up
ip link add name br10 type bridge
ip link add name vni100 type vxlan id 100 local 172.30.1.2 dstport 4789 nolearning
ip link set dev vni100 master br10
ip link set dev br10 up
ip link set dev vni100 up
ip link add dev mhbond1 type bond mode 802.3ad miimon 100 lacp_rate fast xmit_hash_policy layer3+4
echo aa:aa:aa:aa:aa:01 > /sys/class/net/mhbond1/bonding/ad_actor_system
ip link set dev eth2 down
ip link set dev mhbond1 down
ip link set dev eth2 master mhbond1
ip link set dev eth2 up
ip link set dev mhbond1 up
ip link set dev mhbond1 master br10
ip link add dev mhbond2 type bond mode 802.3ad miimon 100 lacp_rate fast xmit_hash_policy layer3+4
echo aa:aa:aa:aa:aa:02 > /sys/class/net/mhbond2/bonding/ad_actor_system
ip link set dev eth3 down
ip link set dev mhbond2 down
ip link set dev eth3 master mhbond2
ip link set dev eth3 up
ip link set dev mhbond2 up
ip link set dev mhbond2 master br10
ip link set dev eth4 master br10
ip link set dev eth4 up
