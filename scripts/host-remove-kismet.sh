#!/usr/bin/env bash
# Fully remove Kismet (packages, unit, configs, logs, apt source). Requires root.
# Safe to re-run. Does not touch the USB Wi-Fi adapter hardware.
set -euo pipefail

echo "=== STOP / MASK ==="
systemctl disable --now kismet.service 2>/dev/null || true
pkill -f '/usr/bin/kismet' 2>/dev/null || true
pkill -f 'kismet_cap_' 2>/dev/null || true
sleep 1

echo "=== PURGE PACKAGES ==="
export DEBIAN_FRONTEND=noninteractive
# Purge every installed kismet* package if present
pkgs=$(dpkg-query -W -f='${Package}\n' 'kismet*' 2>/dev/null || true)
if [ -n "${pkgs:-}" ]; then
  # shellcheck disable=SC2086
  apt-get purge -y $pkgs || apt-get remove -y --purge $pkgs || true
fi
apt-get autoremove -y || true

echo "=== REMOVE UNIT / CONFIG / LOGS / APT ==="
rm -f /etc/systemd/system/kismet.service
rm -f /etc/systemd/system/kismet.service.disabled-homelab
rm -f /etc/systemd/system/kismet.service.d/* 2>/dev/null || true
rmdir /etc/systemd/system/kismet.service.d 2>/dev/null || true
systemctl daemon-reload || true
systemctl reset-failed kismet.service 2>/dev/null || true

rm -rf /etc/kismet /var/log/kismet
rm -f /etc/apt/sources.list.d/kismet.list
rm -f /usr/share/keyrings/kismet-archive-keyring.gpg
rm -f /etc/NetworkManager/conf.d/99-kismet-unmanaged.conf
# Per-user leftover
rm -rf /home/homelab2/.kismet 2>/dev/null || true

# Drop firewall allowances for the old UI port (re-apply harden script if present)
if [ -x /usr/local/sbin/homelab-harden-fw.sh ]; then
  /usr/local/sbin/homelab-harden-fw.sh || true
elif [ -x /opt/stacks/homelab-harden-fw.sh ]; then
  /opt/stacks/homelab-harden-fw.sh || true
fi

echo "=== VERIFY ==="
if command -v kismet >/dev/null 2>&1; then
  echo "WARN: kismet binary still on PATH: $(command -v kismet)"
else
  echo "OK: no kismet binary"
fi
dpkg -l 'kismet*' 2>/dev/null | grep -E '^ii' && echo "WARN: packages remain" || echo "OK: no kismet packages"
systemctl status kismet.service --no-pager 2>&1 | head -5 || true
echo "DONE"
