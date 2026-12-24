#!/bin/sh
set -eu
ip link add dev bond0 type bond
ip link set dev eth1 down
ip link set dev eth2 down
ip link set dev bond0 down
echo 4 > /sys/class/net/bond0/bonding/mode
echo fast > /sys/class/net/bond0/bonding/lacp_rate
echo 100 > /sys/class/net/bond0/bonding/miimon
ip link set dev eth1 master bond0
ip link set dev eth2 master bond0
ip link set dev eth1 up
ip link set dev eth2 up
ip link set dev bond0 up
ip addr add 10.10.1.2/24 dev bond0
