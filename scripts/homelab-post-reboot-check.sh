#!/usr/bin/env bash
# Sunday post-reboot health report (runs ~15 min after weekly 5 AM reboot).
# Failures → ntfy high/urgent. Clean OK → single low priority summary.
# Does not use Cursor Cloud Agents.
set -u
set +e

LOG=/var/log/homelab-post-reboot-check.log
exec >>"$LOG" 2>&1
echo "=== $(date -Is) post-reboot check ==="

NOTIFY=/opt/stacks/ntfy/notify.sh
notify() {
  if [ -x "$NOTIFY" ]; then
    "$NOTIFY" "$1" "$2" "$3" "$4" || true
  fi
}

FAILS=()
WARN=()
ok() { :; }

# Kick recover once so late starters get a nudge
if [ -x /opt/stacks/homelab-recover.sh ]; then
  /opt/stacks/homelab-recover.sh || WARN+=("recover-nonzero")
elif [ -x /usr/local/sbin/homelab-recover.sh ]; then
  /usr/local/sbin/homelab-recover.sh || WARN+=("recover-nonzero")
fi

# Host units
for svc in docker tailscaled; do
  if ! systemctl is-active --quiet "$svc"; then
    FAILS+=("$svc-down")
  fi
done
if systemctl list-unit-files pterodactyl-wings.service &>/dev/null; then
  systemctl is-active --quiet pterodactyl-wings || FAILS+=("wings-unit-down")
fi
systemctl is-active --quiet homelab-harden-fw.service || WARN+=("harden-fw-inactive")

# Docker
if ! docker info >/dev/null 2>&1; then
  FAILS+=("docker-socket")
  RUN=0
  UNHEALTHY=0
else
  RUN=$(docker ps -q | wc -l)
  UNHEALTHY=$(docker ps --filter health=unhealthy -q | wc -l)
  [ "$RUN" -lt 20 ] && FAILS+=("few-containers:$RUN")
  [ "$UNHEALTHY" -gt 0 ] && FAILS+=("unhealthy:$UNHEALTHY")

  for c in caddy crowdsec adguard homepage stalwart mail-ingest cloudflared-mail cloudflared-mail-ingest pterodactyl-wings; do
    if ! docker ps --format '{{.Names}}' | grep -qx "$c"; then
      if ! docker ps --format '{{.Names}}' | grep -q "$c"; then
        FAILS+=("missing:$c")
      fi
    fi
  done
fi

# Disk
USE=$(df -P / | awk 'NR==2 {print $5}' | tr -d '%')
[ "$USE" -ge 90 ] && FAILS+=("disk:${USE}%")
[ "$USE" -ge 80 ] && [ "$USE" -lt 90 ] && WARN+=("disk:${USE}%")

# Prefer Maintenant (local) for public uptime; avoid CF TLS false fails from host curl.
check_maintenant() {
  local json
  json=$(curl -sS -m 8 http://127.0.0.1:3020/api/v1/endpoints 2>/dev/null) || {
    WARN+=("maintenant-api")
    return 0
  }
  local down
  down=$(printf '%s' "$json" | python3 -c '
import sys,json
d=json.load(sys.stdin)
eps=d.get("endpoints") if isinstance(d,dict) else d
bad=[e.get("target","?") for e in (eps or []) if e.get("status")!="up"]
print(",".join(bad))
' 2>/dev/null)
  if [ -n "$down" ]; then
    FAILS+=("maintenant-down:$down")
  fi
}
check_maintenant

# Local LAN / loopback probes (no Cloudflare edge)
http_code() {
  # curl -w can still emit 000 before a non-zero exit; never append a second 000.
  local out
  out=$(curl -sS -o /dev/null -w '%{http_code}' -m "$1" -L "$2" 2>/dev/null) && {
    printf '%s' "$out"
    return 0
  }
  printf '%s' "${out:-000}"
}

check_local() {
  local name="$1" url="$2" expect="$3"
  local code
  code=$(http_code 8 "$url")
  case "$code" in
    $expect|200|301|302|401|403) ok ;;
    *) WARN+=("local:$name->$code") ;;
  esac
}
check_local "roundcube" "http://127.0.0.1:3016/" "200"
check_local "homepage" "http://127.0.0.1:3000/" "200"
check_local "maintenant" "http://127.0.0.1:3020/" "200"

# Public HTTPS best-effort: TLS/edge failures are WARN when containers are healthy
check_url() {
  local url="$1"
  local code
  code=$(http_code 12 "$url")
  case "$code" in
    200|301|302|401|403) ok ;;
    000)
      if [ "${UNHEALTHY:-0}" -eq 0 ] && [ "${RUN:-0}" -ge 20 ]; then
        WARN+=("url-tls:$url")
      else
        FAILS+=("url:$url->$code")
      fi
      ;;
    *) FAILS+=("url:$url->$code") ;;
  esac
}
check_url "https://mail.dobasmp.net"
check_url "https://panel.dobasmp.net"
check_url "https://wings.dobasmp.net"
check_url "https://christopher-lab.pages.dev"

SUMMARY="containers=$RUN unhealthy=$UNHEALTHY disk=${USE}% fails=${#FAILS[@]} warn=${#WARN[@]}"
echo "$SUMMARY fails=${FAILS[*]-} warn=${WARN[*]-}"

if [ "${#FAILS[@]}" -gt 0 ]; then
  notify "Post-reboot FAIL" "$SUMMARY · ${FAILS[*]}" urgent rotating_light
  exit 1
fi

if [ "${#WARN[@]}" -gt 0 ]; then
  notify "Post-reboot WARN" "$SUMMARY · ${WARN[*]}" high warning
  exit 0
fi

notify "Post-reboot OK" "Sunday check passed · $SUMMARY" low white_check_mark
exit 0
