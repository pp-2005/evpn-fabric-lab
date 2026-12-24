#!/bin/sh
set -eu
ip addr add 10.10.1.4/24 dev eth1
ip link set dev eth1 up
