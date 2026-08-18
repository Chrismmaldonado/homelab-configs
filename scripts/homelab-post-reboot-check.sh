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
      # some names may differ; try partial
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

# Public HTTPS (best-effort)
check_url() {
  local url="$1" expect="$2"
  local code
  code=$(curl -sS -o /dev/null -w '%{http_code}' -m 12 -L "$url" || echo 000)
  case "$code" in
    $expect|200|301|302|401|403) ok ;;
    *) FAILS+=("url:$url->$code") ;;
  esac
}
check_url "https://mail.dobasmp.net" "200"
check_url "https://panel.dobasmp.net" "200"
check_url "https://wings.dobasmp.net" "401"
check_url "https://christopher-lab.pages.dev" "200"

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
