#!/usr/bin/env bash
# Rebind the OptiPlex when it is plugged into a *different router*.
#
# Trigger: ethernet default-gateway MAC changed (new LAN / new house / new ISP
# modem). Not a reboot, not a DHCP renew, not a WAN-IP churn on the same box.
#
# Does: firewall LAN CIDR, Docker LAN binds, AdGuard rewrites, Tailscale subnet
# route, mail DNAT. Does NOT touch the router — Minecraft 25565 still needs a
# manual port forward.
set -euo pipefail

ENVF=/var/lib/homelab/network.env
IDFILE=/var/lib/homelab/network-id
LOG=/var/log/homelab-adopt-lan.log
LOCK=/run/homelab-adopt-lan.lock
NOTIFY=/opt/stacks/ntfy/notify.sh
UPLINK_GLOB='^(enp|enx|eth|eno)[0-9a-z]+$'
SKIP_IFACE='^(lo|tailscale|wg|docker|br-|veth|wings|pterodactyl|kismon|wlx)'

MODE=run
FORCE=0
for arg in "$@"; do
  case "$arg" in
    --check) MODE=check ;;
    --bootstrap) MODE=bootstrap ;;
    --force) FORCE=1 ;;
    --rehearse) MODE=rehearse ;;
    --help|-h)
      echo "Usage: homelab-adopt-lan.sh [--check|--bootstrap|--force|--rehearse]"
      exit 0
      ;;
  esac
done

mkdir -p /var/lib/homelab /var/log
exec 3>&1
exec >>"$LOG" 2>&1
# fd 3 stays on systemd journal / caller stdout
log() { echo "$(date -Is) $*"; echo "$(date -Is) $*" >&3; }

notify() {
  local title=$1 msg=$2 prio=${3:-high} tags=${4:-house}
  if [ -x "$NOTIFY" ]; then
    "$NOTIFY" "$title" "$msg" "$prio" "$tags" || true
  fi
}

is_virtual_iface() {
  [[ "$1" =~ $SKIP_IFACE ]]
}

uplink_route() {
  # Prefer a default route on a physical ethernet NIC. Ignore Tailscale/WG/Docker.
  local iface gw
  while read -r iface gw; do
    [ -n "$iface" ] && [ -n "$gw" ] || continue
    if is_virtual_iface "$iface"; then
      continue
    fi
    if [[ "$iface" =~ $UPLINK_GLOB ]] || [ -d "/sys/class/net/$iface/device" ]; then
      echo "$iface $gw"
      return 0
    fi
  done < <(ip -4 route show default | awk '$1=="default"{
    gw=""; iface="";
    for (i=1;i<=NF;i++) {
      if ($i=="via") gw=$(i+1)
      if ($i=="dev") iface=$(i+1)
    }
    if (iface != "" && gw != "") print iface, gw
  }')
}

lan_cidr_for() {
  local iface=$1
  ip -4 route show proto kernel dev "$iface" | awk '/\/[0-9]+/ {print $1; exit}'
}

lan_ip_for() {
  local iface=$1
  ip -4 -o addr show dev "$iface" | awk '{print $4}' | awk -F/ '{print $1; exit}'
}

gw_mac_for() {
  local gw=$1 iface=$2
  local mac i line
  for i in $(seq 1 15); do
    ping -c 1 -W 1 "$gw" >/dev/null 2>&1 || true
    line=$(ip -4 neigh show to "$gw" dev "$iface" 2>/dev/null || true)
    mac=$(awk '{for (i=1;i<=NF;i++) if ($i=="lladdr") {print tolower($(i+1)); exit}}' <<<"$line")
    if [ -z "$mac" ]; then
      mac=$(awk -v ip="$gw" -v ifc="$iface" 'NR>1 && $1==ip && $6==ifc && $4 ~ /:/ {print tolower($4); exit}' /proc/net/arp)
    fi
    if [ -n "$mac" ] && [ "$mac" != "00:00:00:00:00:00" ]; then
      echo "$mac"
      return 0
    fi
    sleep 1
  done
  return 1
}

wait_uplink() {
  local i iface_gw
  for i in $(seq 1 30); do
    iface_gw=$(uplink_route || true)
    if [ -n "$iface_gw" ]; then
      echo "$iface_gw"
      return 0
    fi
    sleep 2
  done
  return 1
}

public_ip() {
  curl -4 -fsS --max-time 8 https://ifconfig.me/ip 2>/dev/null \
    || curl -4 -fsS --max-time 8 https://api.ipify.org 2>/dev/null \
    || true
}

write_env() {
  local mac=$1 iface=$2 ip=$3 cidr=$4 wan=$5
  umask 077
  cat >"$ENVF" <<EOF
# Managed by homelab-adopt-lan.sh — identity is GATEWAY_MAC, not WAN_IP.
HOMELAB_GATEWAY_MAC=$mac
HOMELAB_LAN_IFACE=$iface
HOMELAB_LAN_IP=$ip
HOMELAB_LAN_CIDR=$cidr
HOMELAB_WAN_IP=$wan
EOF
  printf '%s\n' "$mac" >"$IDFILE"
}

upsert_kv() {
  local file=$1 key=$2 val=$3
  mkdir -p "$(dirname "$file")"
  touch "$file"
  if grep -q "^${key}=" "$file" 2>/dev/null; then
    sed -i "s|^${key}=.*|${key}=${val}|" "$file"
  else
    printf '\n%s=%s\n' "$key" "$val" >>"$file"
  fi
}

replace_ip_in() {
  local old=$1 new=$2 file=$3
  [ -f "$file" ] || return 0
  python3 - "$old" "$new" "$file" <<'PY'
import pathlib, sys
old, new, path = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
text = path.read_text(encoding="utf-8")
if old not in text:
    sys.exit(0)
path.write_text(text.replace(old, new), encoding="utf-8")
print(f"replaced {old} -> {new} in {path}")
PY
}

compose_up() {
  local dir=$1
  [ -f "$dir/docker-compose.yml" ] || return 0
  log "compose up $dir"
  docker compose --project-directory "$dir" -f "$dir/docker-compose.yml" up -d --remove-orphans || log "WARN: compose failed $dir"
}

# Copy live files, rewrite a fake new LAN, validate. Never touches running stacks.
rehearse() {
  local old_ip=$1 old_cidr=$2
  local new_ip=10.23.45.67 new_cidr=10.23.45.0/24
  local work hits leftover fail=0 f dest
  work=$(mktemp -d /tmp/homelab-adopt-rehearse.XXXXXX)
  chmod 700 "$work"
  log "REHEARSE $old_ip ($old_cidr) -> $new_ip ($new_cidr) in $work"

  local REQUIRED=(
    /opt/stacks/stalwart/docker-compose.yml
    /opt/stacks/opencanary/docker-compose.yml
    /opt/stacks/roundcube/docker-compose.yml
    /opt/stacks/pterodactyl/wings/docker-compose.yml
    /opt/stacks/docker-compose.yml
    /opt/stacks/homepage/config/services.yaml
    /opt/stacks/adguard/conf/AdGuardHome.yaml
  )
  local OPTIONAL=(
    /opt/stacks/core/docker-compose.yml
    /opt/stacks/wazuh/single-node/docker-compose.override.yml
    /opt/stacks/pterodactyl/continue-setup.sh
    /opt/stacks/pterodactyl/bootstrap.sh
  )

  for f in "${REQUIRED[@]}" "${OPTIONAL[@]}"; do
    if [ ! -f "$f" ]; then
      if printf '%s\n' "${REQUIRED[@]}" | grep -qx "$f"; then
        log "MISSING required $f"
        fail=1
      else
        log "skip optional $f"
      fi
      continue
    fi
    dest="$work${f}"
    mkdir -p "$(dirname "$dest")"
    cp -a "$f" "$dest"
    hits=$(grep -c -F "$old_ip" "$dest" || true)
    replace_ip_in "$old_ip" "$new_ip" "$dest" >/dev/null || true
    leftover=$(grep -c -F "$old_ip" "$dest" || true)
    log "file $f hits=$hits leftover=$leftover"
    if [ "$hits" -eq 0 ]; then
      if printf '%s\n' "${REQUIRED[@]}" | grep -qx "$f"; then
        log "FAIL: required $f has no $old_ip to rewrite"
        fail=1
      else
        log "WARN: $f has no $old_ip to rewrite"
      fi
    fi
    if [ "$leftover" -gt 0 ]; then
      log "FAIL leftover old IP in $f"
      fail=1
    fi
  done

  leftover=$(grep -R -F "$old_ip" "$work" || true)
  if [ -n "$leftover" ]; then
    log "FAIL copies still contain $old_ip"
    fail=1
  fi
  hits=$(grep -R -F "$new_ip" "$work" | wc -l | tr -d ' ' || true)
  hits=${hits:-0}
  log "new IP occurrences in copies: $hits"

  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    local stack binds
    for stack in stalwart opencanary roundcube pterodactyl/wings; do
      dest="$work/opt/stacks/$stack/docker-compose.yml"
      [ -f "$dest" ] || continue
      mkdir -p "$work/proj/$stack"
      cp "$dest" "$work/proj/$stack/docker-compose.yml"
      printf 'HOMELAB_LAN_IP=%s\n' "$new_ip" >"$work/proj/$stack/.env"
      if docker compose --project-directory "$work/proj/$stack" -f "$work/proj/$stack/docker-compose.yml" config >/dev/null 2>"$work/proj/$stack.config.err"; then
        binds=$(docker compose --project-directory "$work/proj/$stack" -f "$work/proj/$stack/docker-compose.yml" config | grep -c -F "$new_ip" || true)
        log "compose-config OK $stack new_ip_binds=$binds"
      else
        log "FAIL compose-config $stack: $(tr '\n' ' ' <"$work/proj/$stack.config.err")"
        fail=1
      fi
    done
    dest="$work/opt/stacks/docker-compose.yml"
    if [ -f "$dest" ]; then
      mkdir -p "$work/proj/root"
      cp "$dest" "$work/proj/root/docker-compose.yml"
      printf 'HOMELAB_LAN_IP=%s\n' "$new_ip" >"$work/proj/root/.env"
      if docker compose --project-directory "$work/proj/root" -f "$work/proj/root/docker-compose.yml" config >/dev/null 2>"$work/proj/root.config.err"; then
        binds=$(docker compose --project-directory "$work/proj/root" -f "$work/proj/root/docker-compose.yml" config | grep -c -F "$new_ip" || true)
        log "compose-config OK homepage/adguard new_ip_binds=$binds"
      else
        log "FAIL compose-config homepage/adguard: $(tr '\n' ' ' <"$work/proj/root.config.err")"
        fail=1
      fi
    fi
  else
    log "WARN: docker not ready; skipped compose-config"
  fi

  if command -v tailscale >/dev/null 2>&1; then
    local routes r keep=() csv
    routes=$(tailscale debug prefs 2>/dev/null | python3 -c 'import json,sys; print("\n".join(json.load(sys.stdin).get("AdvertiseRoutes") or []))' || true)
    while IFS= read -r r; do
      [ -z "$r" ] && continue
      case "$r" in
        "$old_cidr"|"$new_cidr") continue ;;
        *) keep+=("$r") ;;
      esac
    done <<<"$routes"
    keep+=("$new_cidr")
    csv=$(IFS=,; echo "${keep[*]}")
    log "would tailscale set --advertise-routes=$csv (not applied)"
  fi

  log "would firewall-allow $new_cidr; would ntfy port-forward 25565 to $new_ip (not applied)"
  rm -rf "$work"
  if [ "$fail" -ne 0 ]; then
    log "REHEARSE FAIL"
    return 1
  fi
  log "REHEARSE OK — rewrite logic matches live files. A real second router is still required for DHCP + compose recreate + Tailscale approval."
}

adopt() {
  local old_ip=$1 new_ip=$2 old_cidr=$3 new_cidr=$4 new_mac=$5 iface=$6 wan=$7

  log "ADOPT old_ip=$old_ip new_ip=$new_ip old_cidr=$old_cidr new_cidr=$new_cidr gw=$new_mac wan=$wan"

  write_env "$new_mac" "$iface" "$new_ip" "$new_cidr" "$wan"

  for envf in \
    /opt/stacks/stalwart/.env \
    /opt/stacks/opencanary/.env \
    /opt/stacks/roundcube/.env \
    /opt/stacks/pterodactyl/wings/.env \
    /opt/stacks/homepage/.env
  do
    [ -d "$(dirname "$envf")" ] || continue
    upsert_kv "$envf" HOMELAB_LAN_IP "$new_ip"
  done

  if [ -n "$old_ip" ] && [ "$old_ip" != "$new_ip" ]; then
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/stalwart/docker-compose.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/opencanary/docker-compose.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/roundcube/docker-compose.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/pterodactyl/wings/docker-compose.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/docker-compose.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/core/docker-compose.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/homepage/config/services.yaml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/adguard/conf/AdGuardHome.yaml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/wazuh/single-node/docker-compose.override.yml
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/pterodactyl/continue-setup.sh
    replace_ip_in "$old_ip" "$new_ip" /opt/stacks/pterodactyl/bootstrap.sh
  fi

  if [ -x /usr/local/sbin/homelab-harden-fw.sh ]; then
    /usr/local/sbin/homelab-harden-fw.sh || log "WARN: harden-fw failed"
  fi

  if systemctl cat tailscale-mail-dnat.service >/dev/null 2>&1; then
    systemctl start tailscale-mail-dnat.service || log "WARN: mail-dnat failed"
  fi

  if command -v tailscale >/dev/null 2>&1; then
    local routes csv r keep=()
    routes=$(tailscale debug prefs 2>/dev/null | python3 -c 'import json,sys; print("\n".join(json.load(sys.stdin).get("AdvertiseRoutes") or []))' || true)
    while IFS= read -r r; do
      [ -z "$r" ] && continue
      case "$r" in
        "$old_cidr") continue ;;
        "$new_cidr") continue ;;
        0.0.0.0/0|::/0) keep+=("$r") ;;
        *) keep+=("$r") ;;
      esac
    done <<<"$routes"
    keep+=("$new_cidr")
    csv=$(IFS=,; echo "${keep[*]}")
    log "tailscale advertise-routes $csv"
    tailscale set --advertise-routes="$csv" || log "WARN: tailscale set routes failed"
  fi

  if docker info >/dev/null 2>&1; then
    compose_up /opt/stacks/stalwart
    compose_up /opt/stacks/roundcube
    compose_up /opt/stacks/opencanary
    compose_up /opt/stacks/pterodactyl/wings
    compose_up /opt/stacks
    compose_up /opt/stacks/wazuh/single-node
    docker restart adguard >/dev/null 2>&1 || true
    docker restart homepage >/dev/null 2>&1 || true
  fi

  notify "New home network" \
    "OptiPlex adopted LAN $new_ip ($new_cidr). Tunnels/Tailscale should come back. You still need to port-forward TCP 25565 to $new_ip for Minecraft. Approve the new Tailscale subnet route if the admin page asks. Do not forward mail or admin ports." \
    high house
}

exec 9>"$LOCK"
if ! flock -n 9; then
  log "another adopt run holds the lock; exiting"
  exit 0
fi

log "=== adopt start mode=$MODE force=$FORCE ==="

if [ -n "${IFACE:-}" ] && is_virtual_iface "$IFACE"; then
  log "skip virtual iface $IFACE"
  exit 0
fi

pair=$(wait_uplink || true)
if [ -z "$pair" ]; then
  log "no physical default route yet; skip (not a new-network event)"
  exit 0
fi
IFACE_UP=${pair%% *}
GW=${pair##* }
LAN_IP=$(lan_ip_for "$IFACE_UP")
LAN_CIDR=$(lan_cidr_for "$IFACE_UP")
MAC=$(gw_mac_for "$GW" "$IFACE_UP" || true)
if [ -z "$LAN_IP" ] || [ -z "$LAN_CIDR" ]; then
  log "could not read LAN address on $IFACE_UP; skip"
  exit 0
fi
if [ -z "$MAC" ]; then
  log "gateway $GW on $IFACE_UP has no ARP MAC yet; skip (do not treat as new network)"
  exit 0
fi

WAN_IP=$(public_ip || true)
log "uplink=$IFACE_UP gw=$GW mac=$MAC lan=$LAN_IP cidr=$LAN_CIDR wan=${WAN_IP:-unknown}"

if [ "$MODE" = "rehearse" ]; then
  rehearse "$LAN_IP" "$LAN_CIDR" || exit 1
  exit 0
fi

OLD_MAC=""
OLD_IP=""
OLD_CIDR=""
if [ -f "$IDFILE" ]; then
  OLD_MAC=$(tr -d ' \n' <"$IDFILE" | tr 'A-F' 'a-f')
fi
if [ -f "$ENVF" ]; then
  # shellcheck disable=SC1090
  . "$ENVF"
  OLD_IP=${HOMELAB_LAN_IP:-}
  OLD_CIDR=${HOMELAB_LAN_CIDR:-}
  OLD_MAC=${OLD_MAC:-${HOMELAB_GATEWAY_MAC:-}}
fi

if [ "$MODE" = "check" ]; then
  if [ -z "$OLD_MAC" ]; then
    log "check: no saved router identity yet"
  elif [ "$OLD_MAC" = "$MAC" ]; then
    log "check: same router $MAC — no adopt"
  else
    log "check: NEW router $OLD_MAC -> $MAC (would adopt)"
  fi
  exit 0
fi

if [ "$MODE" = "bootstrap" ] || [ -z "$OLD_MAC" ]; then
  write_env "$MAC" "$IFACE_UP" "$LAN_IP" "$LAN_CIDR" "${WAN_IP:-}"
  log "recorded router identity mac=$MAC (no stack rewrite)"
  if [ -x /usr/local/sbin/homelab-harden-fw.sh ]; then
    /usr/local/sbin/homelab-harden-fw.sh || true
  fi
  exit 0
fi

# Same router: maybe refresh WAN for mail DNAT, never treat as a move.
if [ "$FORCE" != 1 ] && [ "$OLD_MAC" = "$MAC" ]; then
  if [ -n "$WAN_IP" ] && [ "${HOMELAB_WAN_IP:-}" != "$WAN_IP" ]; then
    log "same router, WAN IP changed; refresh DNAT only"
    write_env "$MAC" "$IFACE_UP" "$LAN_IP" "$LAN_CIDR" "$WAN_IP"
    if systemctl cat tailscale-mail-dnat.service >/dev/null 2>&1; then
      systemctl start tailscale-mail-dnat.service || true
    fi
  else
    log "same router $MAC — no-op"
  fi
  if [ -x /usr/local/sbin/homelab-harden-fw.sh ]; then
    /usr/local/sbin/homelab-harden-fw.sh || true
  fi
  exit 0
fi

# New router (or --force).
OLD_IP=${OLD_IP:-$LAN_IP}
OLD_CIDR=${OLD_CIDR:-$LAN_CIDR}
adopt "$OLD_IP" "$LAN_IP" "$OLD_CIDR" "$LAN_CIDR" "$MAC" "$IFACE_UP" "${WAN_IP:-}"
log "=== adopt done ==="
