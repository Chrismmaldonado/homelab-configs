#!/usr/bin/env bash
# Arm systemd RuntimeWatchdog so a hard hang auto-reboots.
# Prefers Intel iTCO hardware watchdog (OptiPlex). softdog is a fallback
# (Ubuntu blacklists it; zstd module + --force often fails with Exec format error).
# Requires root.
set -euo pipefail

echo "=== watchdog module ==="
mkdir -p /etc/modules-load.d /etc/modprobe.d /etc/systemd/system

load_watchdog() {
  if [ -e /dev/watchdog ] || [ -e /dev/watchdog0 ]; then
    echo "OK: /dev/watchdog already present"
    ls -l /dev/watchdog* || true
    return 0
  fi
  # Hardware first (OptiPlex / Intel PCH)
  if modprobe iTCO_wdt 2>/dev/null; then
    echo "loaded iTCO_wdt"
  elif modprobe mei_wdt 2>/dev/null; then
    echo "loaded mei_wdt"
  else
    # softdog: prefer decompressed insmod (modprobe --force often Exec format error)
    local ko="/lib/modules/$(uname -r)/kernel/drivers/watchdog/softdog.ko.zst"
    if [ -f "$ko" ] && command -v zstd >/dev/null; then
      zstd -d -c "$ko" >/tmp/softdog.ko
      insmod /tmp/softdog.ko soft_margin=60 2>/dev/null && echo "insmod softdog" || true
      rm -f /tmp/softdog.ko
    fi
    modprobe --force softdog soft_margin=60 2>/dev/null || modprobe softdog 2>/dev/null || true
  fi
  if [ -e /dev/watchdog ] || [ -e /dev/watchdog0 ]; then
    echo "OK: /dev/watchdog present"
    ls -l /dev/watchdog*
  else
    echo "WARN: /dev/watchdog still missing after load attempts"
    return 1
  fi
}

# Persist preferred drivers across reboot
cat >/etc/modules-load.d/homelab-watchdog.conf <<'EOF'
iTCO_wdt
mei_wdt
EOF
# Keep softdog options around if someone falls back manually
echo 'options softdog soft_margin=60' >/etc/modprobe.d/softdog.conf

# Oneshoot early so /dev/watchdog exists before RuntimeWatchdog pets it
cat >/etc/systemd/system/homelab-softdog.service <<'EOF'
[Unit]
Description=Load hardware/software watchdog for systemd RuntimeWatchdog (homelab)
DefaultDependencies=no
Before=basic.target multi-user.target sysinit.target
After=local-fs.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/bash -c 'if [ -e /dev/watchdog ] || [ -e /dev/watchdog0 ]; then exit 0; fi; modprobe iTCO_wdt 2>/dev/null || modprobe mei_wdt 2>/dev/null || { KO=/lib/modules/$(uname -r)/kernel/drivers/watchdog/softdog.ko.zst; if [ -f "$KO" ] && command -v zstd >/dev/null; then zstd -d -c "$KO" >/run/softdog.ko && insmod /run/softdog.ko soft_margin=60; rm -f /run/softdog.ko; fi; }; modprobe --force softdog soft_margin=60 2>/dev/null || true; test -e /dev/watchdog -o -e /dev/watchdog0'

[Install]
WantedBy=sysinit.target multi-user.target
EOF

load_watchdog || true
systemctl daemon-reload
systemctl reset-failed homelab-softdog.service 2>/dev/null || true
systemctl enable --now homelab-softdog.service

echo "=== systemd RuntimeWatchdog ==="
mkdir -p /etc/systemd/system.conf.d
cat >/etc/systemd/system.conf.d/99-homelab-watchdog.conf <<'EOF'
[Manager]
# Pet watchdog every 30s; reboot if PID1 stops responding (hard hang).
RuntimeWatchdogSec=30s
RebootWatchdogSec=10min
EOF

systemctl daemon-reexec
sleep 1
echo "RuntimeWatchdogSec active check:"
systemctl show -p RuntimeWatchdogUSec -p RebootWatchdogUSec --value 2>/dev/null || true
busctl get-property org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager RuntimeWatchdogUSec 2>/dev/null || true

echo "=== forever-off masks (OneAgent) + ensure Kismet gone ==="
for u in oneagent.service oneagent-shutdown-detection.service; do
  path="/etc/systemd/system/$u"
  if [ -e "$path" ] && [ ! -L "$path" ]; then
    mv -f "$path" "${path}.disabled-homelab"
  fi
  ln -sfn /dev/null "$path"
done
systemctl daemon-reload
: >/etc/ld.so.preload
if [ -x /usr/local/sbin/host-remove-kismet.sh ]; then
  /usr/local/sbin/host-remove-kismet.sh || true
fi

echo "=== recover path ==="
if [ -f /tmp/homelab-recover.lf.sh ]; then
  install -m 0755 /tmp/homelab-recover.lf.sh /opt/stacks/homelab-recover.sh
elif [ -f /opt/stacks/homelab-recover.sh ]; then
  chmod 0755 /opt/stacks/homelab-recover.sh
fi

systemctl enable --now homelab-recover.timer
systemctl start homelab-recover.service || true

echo "DONE"
command -v kismet >/dev/null 2>&1 && echo "WARN: kismet still installed" || echo "kismet: removed"
systemctl is-enabled oneagent.service 2>&1 || true
systemctl is-active homelab-recover.timer
systemctl is-active homelab-softdog.service
ls -l /dev/watchdog 2>&1 || true
