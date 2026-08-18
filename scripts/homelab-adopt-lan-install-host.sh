#!/bin/bash
set -euo pipefail
install -d -m 0755 /var/lib/homelab /usr/local/sbin
install -m 0755 /tmp/homelab-adopt-lan.sh /usr/local/sbin/homelab-adopt-lan.sh
install -m 0755 /tmp/homelab-harden-fw.sh /usr/local/sbin/homelab-harden-fw.sh
install -m 0755 /tmp/tailscale-mail-dnat.sh /usr/local/sbin/tailscale-mail-dnat.sh
install -m 0644 /tmp/homelab-adopt-lan.service /etc/systemd/system/homelab-adopt-lan.service
install -d -m 0755 /etc/networkd-dispatcher/routable.d
install -m 0755 /tmp/homelab-adopt-lan.dispatcher /etc/networkd-dispatcher/routable.d/50-homelab-adopt-lan
systemctl daemon-reload
systemctl enable homelab-adopt-lan.service
echo '=== bootstrap (record current router, no rewrite) ==='
/usr/local/sbin/homelab-adopt-lan.sh --bootstrap
echo '=== systemd start (must no-op on this router) ==='
systemctl start homelab-adopt-lan.service
echo '=== check ==='
/usr/local/sbin/homelab-adopt-lan.sh --check
echo '=== env ==='
cat /var/lib/homelab/network.env
echo '=== id ==='
cat /var/lib/homelab/network-id
echo '=== fw ==='
/usr/local/sbin/homelab-harden-fw.sh
echo '=== dnat ==='
systemctl start tailscale-mail-dnat.service
systemctl --no-pager --full status homelab-adopt-lan.service || true
echo OK
