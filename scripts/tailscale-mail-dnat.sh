#!/bin/bash
# DNAT Tailscale (exit-node + direct TS IP) mail ports to LAN Stalwart listeners.
set -euo pipefail

if [ -f /var/lib/homelab/network.env ]; then
  # shellcheck disable=SC1091
  . /var/lib/homelab/network.env
fi

PUB="${HOMELAB_WAN_IP:-${MAIL_PUBLIC_IP:-}}"
LAN="${HOMELAB_LAN_IP:-192.168.1.213}"
TS_IP="$(tailscale ip -4 2>/dev/null || true)"
PORTS=(25 465 587 993)

if [[ -z "${TS_IP}" ]]; then
  echo "tailscale-mail-dnat: tailscale IPv4 not ready" >&2
  exit 1
fi

if [[ -z "${PUB}" ]]; then
  PUB="$(curl -4 -fsS --max-time 8 https://ifconfig.me/ip 2>/dev/null || true)"
fi

# Wait briefly for Stalwart so SNAT target exists (non-fatal if still down)
CIP=""
for _ in $(seq 1 30); do
  CIP="$(docker inspect -f '{{range.NetworkSettings.Networks}}{{.IPAddress}}{{end}}' stalwart 2>/dev/null || true)"
  [[ -n "${CIP}" ]] && break
  sleep 1
done

ensure_dnat() {
  local dest="$1" port="$2"
  [[ -z "${dest}" ]] && return 0
  if ! iptables -t nat -C PREROUTING -i tailscale0 -d "${dest}" -p tcp --dport "${port}" -j DNAT --to-destination "${LAN}:${port}" 2>/dev/null; then
    iptables -t nat -I PREROUTING -i tailscale0 -d "${dest}" -p tcp --dport "${port}" -j DNAT --to-destination "${LAN}:${port}"
  fi
}

for dest in "${PUB}" "${TS_IP}"; do
  for port in "${PORTS[@]}"; do
    ensure_dnat "${dest}" "${port}"
  done
done

# Remove legacy alt-port DNATs if present
for port in 9933 4653 5873 9443 9465; do
  for dest in "${PUB}" "${TS_IP}"; do
    [[ -z "${dest}" ]] && continue
    while iptables -t nat -C PREROUTING -i tailscale0 -d "${dest}" -p tcp --dport "${port}" -j DNAT --to-destination "${LAN}:${port}" 2>/dev/null; do
      iptables -t nat -D PREROUTING -i tailscale0 -d "${dest}" -p tcp --dport "${port}" -j DNAT --to-destination "${LAN}:${port}" || break
    done
  done
done

iptables -t mangle -C FORWARD -i tailscale0 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1200 2>/dev/null || \
  iptables -t mangle -I FORWARD -i tailscale0 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1200
iptables -t mangle -C FORWARD -o tailscale0 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1200 2>/dev/null || \
  iptables -t mangle -I FORWARD -o tailscale0 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --set-mss 1200

# SNAT for exit-node hairpin — only when container IP is known
if [[ -n "${CIP}" ]]; then
  iptables -t nat -C POSTROUTING -s 100.64.0.0/10 -d "${CIP}" -p tcp -j SNAT --to-source "${LAN}" 2>/dev/null || \
    iptables -t nat -I POSTROUTING -s 100.64.0.0/10 -d "${CIP}" -p tcp -j SNAT --to-source "${LAN}"
else
  echo "tailscale-mail-dnat: stalwart IP not ready; DNAT installed, SNAT skipped" >&2
fi

echo "tailscale-mail-dnat: OK pub=${PUB:-none} ts=${TS_IP} lan=${LAN} cip=${CIP:-none}"
