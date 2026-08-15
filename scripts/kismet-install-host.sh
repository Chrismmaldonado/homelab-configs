#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=l
export NEEDRESTART_SUSPEND=1
PATH=/usr/sbin:/usr/bin:/sbin:/bin

IFACE=$(cat /tmp/kismet-wifi-iface 2>/dev/null || true)
if [ -z "$IFACE" ]; then
  IFACE=$(ip -o link show | awk -F': ' '/wl/{print $2; exit}')
fi
if [ -z "$IFACE" ]; then
  echo "ERROR: no wifi iface"
  exit 1
fi
echo "IFACE=$IFACE"

install -d -m 0755 /usr/share/keyrings
wget -O - https://www.kismetwireless.net/repos/kismet-release.gpg.key --quiet \
  | gpg --dearmor | tee /usr/share/keyrings/kismet-archive-keyring.gpg >/dev/null

. /etc/os-release
CODENAME="${VERSION_CODENAME:-resolute}"
LIST=/etc/apt/sources.list.d/kismet.list

try_repo() {
  local channel=$1
  echo "deb [signed-by=/usr/share/keyrings/kismet-archive-keyring.gpg] https://www.kismetwireless.net/repos/apt/${channel}/${CODENAME} ${CODENAME} main" >"$LIST"
  apt-get update -qq
}

if ! try_repo release; then
  echo "release repo failed, trying git"
  try_repo git
fi

echo "kismet-capture-common kismet-capture-common/install-setuid boolean true" | debconf-set-selections
echo "kismet kismet/install-setuid boolean true" | debconf-set-selections

apt-get install -y kismet

usermod -aG kismet homelab2 || true
getent group kismet >/dev/null

install -d -m 0750 -o homelab2 -g kismet /var/log/kismet

mkdir -p /etc/NetworkManager/conf.d
cat >/etc/NetworkManager/conf.d/99-kismet-unmanaged.conf <<'NM'
[keyfile]
unmanaged-devices=interface-name:wl*;interface-name:kismon*
NM

cat >/etc/kismet/kismet_site.conf <<EOF
# OptiPlex T9UH WIDS — USB radio only. Ethernet stays the uplink.
# Do not set httpd_username/password here; the web UI creates the login
# in ~homelab2/.kismet/kismet_httpd.conf on first visit.
source=${IFACE}:name=T9UH,type=linuxwifi
httpd_port=2501
log_prefix=/var/log/kismet/
log_title=homelab
log_types=kismet
EOF
chmod 640 /etc/kismet/kismet_site.conf
chown root:kismet /etc/kismet/kismet_site.conf

cat >/etc/systemd/system/kismet.service <<'UNIT'
[Unit]
Description=Kismet wireless IDS (T9UH)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=homelab2
Group=kismet
SupplementaryGroups=kismet
WorkingDirectory=/var/log/kismet
ExecStart=/usr/bin/kismet --no-ncurses
Restart=on-failure
RestartSec=8
Nice=10

[Install]
WantedBy=multi-user.target
UNIT

if [ -f /usr/local/sbin/homelab-harden-fw.sh ]; then
  cp -a /usr/local/sbin/homelab-harden-fw.sh "/usr/local/sbin/homelab-harden-fw.sh.bak-$(date +%Y%m%d%H%M%S)"
fi

systemctl daemon-reload
systemctl enable --now kismet.service
sleep 3
systemctl --no-pager --full status kismet.service || true
echo "=== LISTEN ==="
ss -lntp | grep 2501 || true
echo "=== IW ==="
iw dev
echo "=== ROUTE ==="
ip route show default
echo "=== ETH ==="
ip -br addr show enp0s31f6
echo "=== CURL ==="
curl -sS -o /dev/null -w "http_code=%{http_code}\n" http://127.0.0.1:2501/ || true
rm -f /tmp/kismet-http-pass /tmp/kismet-wifi-iface
