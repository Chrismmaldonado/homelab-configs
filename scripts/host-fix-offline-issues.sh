#!/bin/bash
# Fix host issues that caused random OptiPlex unresponsiveness / unit storms.
# Safe to re-run. Requires root.
set -euo pipefail

echo "=== 1) STOP STALWART-ENSURE STORM ==="
systemctl stop stalwart-ensure.service 2>/dev/null || true
systemctl reset-failed stalwart-ensure.service 2>/dev/null || true

echo "=== 2) WRITE FIXED stalwart-ensure.sh ==="
cat > /usr/local/sbin/stalwart-ensure.sh <<'SCRIPT'
#!/bin/bash
# Ensure Stalwart is running after Docker + Tailscale are up (boot race guard).
# Idempotent: if container already running under any compose project, succeed.
set -euo pipefail

for i in $(seq 1 60); do
  docker info >/dev/null 2>&1 && break
  sleep 2
done

# Already up (possibly started outside /opt/stacks/stalwart compose project)
if docker inspect -f '{{.State.Status}}' stalwart 2>/dev/null | grep -qx running; then
  systemctl start tailscale-mail-dnat.service 2>/dev/null || true
  exit 0
fi

# Exists but not running: start it without recreating
if docker inspect stalwart >/dev/null 2>&1; then
  docker start stalwart
  systemctl start tailscale-mail-dnat.service 2>/dev/null || true
  docker inspect -f '{{.State.Status}}' stalwart | grep -qx running
  exit 0
fi

cd /opt/stacks/stalwart
docker compose up -d --remove-orphans
systemctl start tailscale-mail-dnat.service 2>/dev/null || true
docker inspect -f '{{.State.Status}}' stalwart | grep -qx running
SCRIPT
chmod 755 /usr/local/sbin/stalwart-ensure.sh

echo "=== 3) HARDEN UNIT (restart limits) ==="
cat > /etc/systemd/system/stalwart-ensure.service <<'UNIT'
[Unit]
Description=Ensure Stalwart mail container is up after boot
After=docker.service tailscaled.service network-online.target
Wants=docker.service tailscaled.service network-online.target
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=oneshot
ExecStartPre=/bin/sleep 15
ExecStart=/usr/local/sbin/stalwart-ensure.sh
RemainAfterExit=yes
Restart=on-failure
RestartSec=30

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
/usr/local/sbin/stalwart-ensure.sh
systemctl start stalwart-ensure.service
systemctl --no-pager --full status stalwart-ensure.service | head -25

echo "=== 4) DISABLE DYNATRACE ONEAGENT ==="
systemctl disable --now oneagent.service oneagent-shutdown-detection.service 2>/dev/null || true
if [ -f /etc/ld.so.preload ]; then
  cp -a /etc/ld.so.preload "/etc/ld.so.preload.bak-homelab-$(date +%Y%m%d%H%M%S)" || true
  : > /etc/ld.so.preload
fi
for u in oneagent.service oneagent-shutdown-detection.service; do
  path="/etc/systemd/system/$u"
  if [ -f "$path" ] && [ ! -L "$path" ]; then
    mv "$path" "${path}.disabled-homelab"
  fi
  ln -sfn /dev/null "$path"
done
systemctl daemon-reload
echo "oneagent enabled=$(systemctl is-enabled oneagent.service 2>&1 || true)"
echo "oneagent active=$(systemctl is-active oneagent.service 2>&1 || true)"
echo -n "preload="; cat /etc/ld.so.preload; echo
pkill -f '/opt/dynatrace/oneagent' 2>/dev/null || true

echo "=== 5) REMOVE KISMET (if still present) ==="
if [ -x /usr/local/sbin/host-remove-kismet.sh ]; then
  /usr/local/sbin/host-remove-kismet.sh || true
elif [ -x "$(dirname "$0")/host-remove-kismet.sh" ]; then
  "$(dirname "$0")/host-remove-kismet.sh" || true
else
  systemctl disable --now kismet.service 2>/dev/null || true
  pkill -f '/usr/bin/kismet' 2>/dev/null || true
  export DEBIAN_FRONTEND=noninteractive
  apt-get purge -y 'kismet*' 2>/dev/null || true
  rm -rf /etc/kismet /var/log/kismet
  rm -f /etc/systemd/system/kismet.service /etc/systemd/system/kismet.service.disabled-homelab
  systemctl daemon-reload || true
fi

echo "=== 6) LOG CLEANUP + JOURNAL ==="
rm -f /var/log/kern.log.4.gz /var/log/syslog.4.gz
if [ -f /var/log/syslog.1 ] && [ "$(stat -c%s /var/log/syslog.1)" -gt 50000000 ]; then
  : > /var/log/syslog.1
fi
if [ -f /var/log/kern.log.1 ] && [ "$(stat -c%s /var/log/kern.log.1)" -gt 50000000 ]; then
  : > /var/log/kern.log.1
fi

mkdir -p /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/homelab.conf <<'J'
[Journal]
Storage=persistent
SystemMaxUse=400M
RuntimeMaxUse=100M
MaxRetentionSec=2week
Compress=yes
J
systemctl restart systemd-journald || true

cat > /etc/sysctl.d/99-homelab-printk-ratelimit.conf <<'S'
kernel.printk_ratelimit = 5
kernel.printk_ratelimit_burst = 10
S
sysctl -p /etc/sysctl.d/99-homelab-printk-ratelimit.conf || true

# Size-based rotate for the flood-prone files. Strip those paths from stock
# rsyslog so logrotate does not fail with "duplicate log entry".
cat > /etc/logrotate.d/homelab-rsyslog-size <<'L'
/var/log/syslog
/var/log/kern.log
{
        rotate 7
        size 200M
        missingok
        notifempty
        compress
        delaycompress
        sharedscripts
        postrotate
                /usr/lib/rsyslog/rsyslog-rotate
        endscript
}
L

# Backup stock file outside logrotate.d (that dir is read wholesale).
mkdir -p /root/homelab-bak
if [ -f /etc/logrotate.d/rsyslog ]; then
  cp -a /etc/logrotate.d/rsyslog "/root/homelab-bak/rsyslog.bak-homelab-$(date +%Y%m%d%H%M%S)" || true
fi
# Remove any prior in-dir backups that break rotation with duplicates.
rm -f /etc/logrotate.d/rsyslog.bak-homelab-* 2>/dev/null || true
cat > /etc/logrotate.d/rsyslog <<'L'
/var/log/mail.log
/var/log/auth.log
/var/log/user.log
/var/log/cron.log
{
	rotate 4
	weekly
	missingok
	notifempty
	compress
	delaycompress
	sharedscripts
	postrotate
		/usr/lib/rsyslog/rsyslog-rotate
	endscript
}
L

echo "=== 6b) PURGE MASKED SERVICE LEFTOVERS ==="
# Kismet DB/logs remain after mask; reclaim disk.
if [ -d /var/log/kismet ]; then
  find /var/log/kismet -type f -delete || true
fi
# Dynatrace leftovers after OneAgent mask
if [ -d /var/log/dynatrace ]; then
  rm -rf /var/log/dynatrace || true
fi

echo "=== 7) VERIFY ==="
df -h / | tail -1
ls -lh /var/log/kern.log* /var/log/syslog* 2>/dev/null | head -20 || true
docker inspect -f 'stalwart={{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{end}}' stalwart
systemctl --failed --no-pager || true
echo "DONE"
