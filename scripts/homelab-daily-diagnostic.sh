#!/usr/bin/env bash
# Daily homelab health report — run on the homelab host (cron or manual).
set -u

REPORT_DIR="${REPORT_DIR:-/opt/stacks/reports/daily}"
DATE="$(date +%Y-%m-%d)"
REPORT="$REPORT_DIR/${DATE}.md"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

log_section() { printf '\n## %s\n\n' "$1" >>"$TMP"; }
log_line() { printf '%s\n' "$1" >>"$TMP"; }
log_code() { printf '```\n%s\n```\n' "$1" >>"$TMP"; }

mkdir -p "$REPORT_DIR"

{
  printf '# Homelab Daily Diagnostic — %s\n\n' "$DATE"
  printf 'Generated: `%s`\n' "$(date -Is)"
  printf 'Host: `%s`\n' "$(hostname -f 2>/dev/null || hostname)"
} >>"$TMP"

# --- System ---
log_section "System"
log_code "$(uptime)
$(free -h | head -2)
$(df -h / /mnt/backup-usb 2>/dev/null | sed 's/^/  /')
Load: $(cat /proc/loadavg 2>/dev/null || echo n/a)"

# --- Core systemd ---
log_section "Systemd services"
for svc in docker ssh minecraft playit; do
  if systemctl is-active --quiet "$svc" 2>/dev/null; then
    log_line "- **$svc**: active"
  else
    log_line "- **$svc**: **DOWN** ($(systemctl is-active "$svc" 2>/dev/null || echo unknown))"
  fi
done

# --- Docker ---
log_section "Docker"
RUNNING=$(docker ps -q 2>/dev/null | wc -l)
TOTAL=$(docker ps -aq 2>/dev/null | wc -l)
UNHEALTHY=$(docker ps --filter health=unhealthy --format '{{.Names}}' 2>/dev/null | tr '\n' ', ' | sed 's/,$//')
RESTARTING=$(docker ps --filter status=restarting --format '{{.Names}}' 2>/dev/null | tr '\n' ', ' | sed 's/,$//')
log_line "- Running: **${RUNNING}** / ${TOTAL} total"
[ -n "$UNHEALTHY" ] && log_line "- Unhealthy: **${UNHEALTHY}**"
[ -n "$RESTARTING" ] && log_line "- Restarting: **${RESTARTING}**"
log_code "$(docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' 2>/dev/null | head -40)"

# --- Maintenant endpoints ---
log_section "Maintenant endpoints"
if curl -sf --max-time 10 http://127.0.0.1:3020/api/v1/endpoints >/dev/null 2>&1; then
  ENDPOINTS=$(curl -sf --max-time 10 http://127.0.0.1:3020/api/v1/endpoints)
  python3 - <<'PY' "$ENDPOINTS" >>"$TMP"
import json, sys
data = json.loads(sys.argv[1])
eps = [e for e in data.get("endpoints", []) if e.get("active", True)]
up = sum(1 for e in eps if (e.get("status") or "").lower() == "up")
print(f"- **{up}/{len(eps)}** endpoints up\n")
for e in eps:
    status = (e.get("status") or "unknown").upper()
    target = e.get("target") or "?"
    ms = e.get("last_response_time_ms")
    ms_s = f" ({ms}ms)" if ms is not None else ""
    mark = "✅" if status == "UP" else "❌"
    print(f"- {mark} `{target}` — {status}{ms_s}")
PY
else
  log_line "- **Maintenant unreachable** on 127.0.0.1:3020"
fi

# --- Site status sync ---
log_section "Public status.json"
SITE_STATUS="/opt/stacks/site/status.json"
if [ -f "$SITE_STATUS" ]; then
  AGE=$(( $(date +%s) - $(stat -c %Y "$SITE_STATUS" 2>/dev/null || echo 0) ))
  log_line "- File age: **$(( AGE / 3600 ))h** ($(( AGE / 60 ))m)"
  log_code "$(python3 -m json.tool "$SITE_STATUS" 2>/dev/null | head -30 || head -20 "$SITE_STATUS")"
else
  log_line "- **Missing** $SITE_STATUS"
fi

# --- Backups ---
log_section "Restic backup"
if [ -d /mnt/backup-usb/restic ] && [ -f /opt/stacks/.restic.pass ]; then
  export RESTIC_REPOSITORY=/mnt/backup-usb/restic
  export RESTIC_PASSWORD_FILE=/opt/stacks/.restic.pass
  if findmnt /mnt/backup-usb >/dev/null 2>&1; then
    LAST=$(restic snapshots --latest 1 --json 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin); print(d[0]['time'] if d else 'none')" 2>/dev/null || echo unknown)
    log_line "- USB mounted: yes"
    log_line "- Latest snapshot: **${LAST}**"
    log_code "$(restic snapshots 2>/dev/null | tail -5 || echo 'restic query failed')"
  else
    log_line "- **USB not mounted** at /mnt/backup-usb"
  fi
else
  log_line "- Restic repo not configured on this host"
fi

# --- Security ---
log_section "Security (CrowdSec / OpenCanary)"
if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx crowdsec; then
  DECISIONS=$(docker exec crowdsec cscli decisions list -o raw 2>/dev/null | wc -l || echo 0)
  log_line "- CrowdSec active bans: **${DECISIONS}**"
  ALERTS=$(docker exec crowdsec cscli alerts list 2>/dev/null | tail -5)
  [ -n "$ALERTS" ] && log_code "$ALERTS"
else
  log_line "- CrowdSec container not running"
fi
if [ -f /opt/stacks/opencanary/data/log.json ]; then
  RECENT=$(tail -3 /opt/stacks/opencanary/data/log.json 2>/dev/null || true)
  log_line "- OpenCanary recent events:"
  [ -n "$RECENT" ] && log_code "$RECENT"
fi

# --- Tunnels ---
log_section "Outbound tunnels"
for c in cloudflared-terminal cloudflared-ingest; do
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$c"; then
    log_line "- **$c**: running"
  else
    log_line "- **$c**: not running"
  fi
done
if systemctl is-active --quiet playit 2>/dev/null; then
  log_line "- **playit**: active"
else
  log_line "- **playit**: down"
fi

# --- Recent errors ---
log_section "Recent host errors (last 24h)"
log_code "$(journalctl --since '24 hours ago' -p err --no-pager -n 15 2>/dev/null || echo 'journalctl unavailable')"

log_section "Recover / autostart logs (tail)"
for f in /var/log/homelab-recover.log /var/log/homelab-autostart.log; do
  if [ -f "$f" ]; then
    log_line "**$(basename "$f")**:"
    log_code "$(tail -8 "$f")"
  fi
done

# --- Summary ---
log_section "Summary"
ISSUES=0
[ "$RUNNING" -lt 10 ] 2>/dev/null && ISSUES=$((ISSUES + 1))
[ -n "$UNHEALTHY" ] && ISSUES=$((ISSUES + 1))
[ -n "$RESTARTING" ] && ISSUES=$((ISSUES + 1))
if [ "$ISSUES" -eq 0 ]; then
  log_line "**Overall: healthy** — no critical issues detected in this run."
else
  log_line "**Overall: attention needed** — ${ISSUES} area(s) flagged above."
fi

cp "$TMP" "$REPORT"
echo "$REPORT"
cat "$REPORT"
