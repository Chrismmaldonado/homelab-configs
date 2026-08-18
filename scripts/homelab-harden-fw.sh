#!/usr/bin/env bash
# Homelab firewall harden — apply on boot via homelab-harden-fw.service
set -euo pipefail

ensure() {
  local action=$1; shift
  iptables -C "$@" 2>/dev/null || iptables "$action" "$@"
}

# RCON: localhost only
ensure -I INPUT -p tcp --dport 25575 ! -s 127.0.0.1 -j DROP

# Retired alt mail ports
for p in 4653 5873 9933 9443 9465; do
  ensure -A INPUT -p tcp --dport "$p" -j DROP
done

# Current ethernet LAN (from adopt state or live default route). Never use WAN IP.
LAN_CIDR=""
if [ -f /var/lib/homelab/network.env ]; then
  # shellcheck disable=SC1091
  . /var/lib/homelab/network.env
  LAN_CIDR=${HOMELAB_LAN_CIDR:-}
fi
if [ -z "$LAN_CIDR" ]; then
  LAN_IFACE_LIVE=$(ip -4 route show default | awk '$1=="default"{
    for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)
  }' | while read -r ifc; do
    case "$ifc" in tailscale*|wg*|docker*|br-*|veth*|lo) continue ;; esac
    echo "$ifc"
    break
  done)
  if [ -n "${LAN_IFACE_LIVE:-}" ]; then
    LAN_CIDR=$(ip -4 route show proto kernel dev "$LAN_IFACE_LIVE" | awk '/\/[0-9]+/ {print $1; exit}')
  fi
fi
LAN_CIDR=${LAN_CIDR:-192.168.1.0/24}

# Mail: allow local/LAN/Tailscale/Docker, then drop WAN
for src in 127.0.0.0/8 "$LAN_CIDR" 100.64.0.0/10 172.16.0.0/12 10.0.0.0/8; do
  ensure -I INPUT -p tcp -m multiport --dports 25,465,587,993 -s "$src" -j ACCEPT
done
ensure -A INPUT -p tcp -m multiport --dports 25,465,587,993 -j DROP

# SSH from Tailscale (any PC / iPhone on the tailnet)
ensure -I INPUT -s 100.64.0.0/10 -p tcp --dport 22 -j ACCEPT

# SSH: rate-limit NEW (key-only still benefits from this)
ensure -A INPUT -p tcp --dport 22 -m conntrack --ctstate NEW \
  -m hashlimit --hashlimit-name hlssh --hashlimit-mode srcip \
  --hashlimit-above 10/minute --hashlimit-burst 15 -j DROP

# Minecraft Java: light rate-limit on NEW
ensure -A INPUT -p tcp --dport 25565 -m conntrack --ctstate NEW \
  -m hashlimit --hashlimit-name hlmc25565 --hashlimit-mode srcip \
  --hashlimit-above 30/minute --hashlimit-burst 40 -j DROP

# Pterodactyl SFTP: LAN/Tailscale/localhost only
for src in 127.0.0.0/8 "$LAN_CIDR" 100.64.0.0/10; do
  ensure -I INPUT -p tcp --dport 2022 -s "$src" -j ACCEPT
done
ensure -A INPUT -p tcp --dport 2022 -j DROP

# Kismet WIDS UI: LAN/Tailscale/localhost only
for src in 127.0.0.0/8 "$LAN_CIDR" 100.64.0.0/10; do
  ensure -I INPUT -p tcp --dport 2501 -s "$src" -j ACCEPT
done
ensure -A INPUT -p tcp --dport 2501 -j DROP

echo "homelab-harden-fw applied $(date -Is)"
