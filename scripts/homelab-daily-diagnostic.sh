#!/usr/bin/env bash
# Daily homelab health diagnostic — run on the homelab host (homelab2@192.168.1.213).
set -u

DATE="$(date -Is)"
HOST="$(hostname -s 2>/dev/null || hostname)"
REPORT_DATE="$(date +%Y-%m-%d)"

issues=0
warn=0

section() { printf '\n## %s\n\n' "$*"; }
ok()   { printf '- OK: %s\n' "$*"; }
warn_line() { printf '- WARN: %s\n' "$*"; warn=$((warn + 1)); }
fail() { printf '- FAIL: %s\n' "$*"; issues=$((issues + 1)); }
kv()   { printf '| %s | %s |\n' "$1" "$2"; }

printf '# Homelab Daily Diagnostic — %s\n\n' "$REPORT_DATE"
printf 'Generated: `%s` on `%s`\n' "$DATE" "$HOST"

section "Host"
kv "Metric" "Value"
printf '| %s | %s |\n' "---" "---"
kv "Uptime" "$(uptime -p 2>/dev/null || uptime)"
kv "Load" "$(cut -d' ' -f1-3 /proc/loadavg 2>/dev/null || echo n/a)"
if command -v free >/dev/null 2>&1; then
  kv "Memory" "$(free -h | awk '/^Mem:/ {print $3 " / " $2 " (" int($3/$2*100) "%)"}')"
fi
kv "Root disk" "$(df -h / | awk 'NR==2 {print $3 " / " $2 " (" $5 ")"}')"
if [ -d /mnt/backup-usb ]; then
  kv "Backup USB" "$(df -h /mnt/backup-usb 2>/dev/null | awk 'NR==2 {print $3 " / " $2 " (" $5 ")"}' || echo not mounted)"
else
  warn_line "Backup mount /mnt/backup-usb missing"
fi

section "Systemd services"
for svc in docker minecraft playit; do
  if systemctl is-active --quiet "$svc" 2>/dev/null; then
    ok "$svc is active"
  elif systemctl list-unit-files "$svc.service" >/dev/null 2>&1; then
    fail "$svc is not active"
  else
    warn_line "$svc unit not installed"
  fi
done

section "Docker overview"
if docker info >/dev/null 2>&1; then
  total=$(docker ps -aq | wc -l)
  running=$(docker ps -q | wc -l)
  kv "Containers" "Value"
  printf '| %s | %s |\n' "---" "---"
  kv "Running" "$running"
  kv "Total" "$total"
  printf '\n'
  unhealthy=$(docker ps --filter health=unhealthy --format '{{.Names}}' 2>/dev/null | tr '\n' ', ' | sed 's/,$//')
  restarting=$(docker ps --filter status=restarting --format '{{.Names}}' 2>/dev/null | tr '\n' ', ' | sed 's/,$//')
  if [ -n "$unhealthy" ]; then fail "Unhealthy containers: $unhealthy"; fi
  if [ -n "$restarting" ]; then fail "Restarting containers: $restarting"; fi
  if [ -z "$unhealthy" ] && [ -z "$restarting" ]; then ok "No unhealthy or restarting containers"; fi
else
  fail "Docker daemon not reachable"
fi

section "Expected containers"
expected=(
  adguard homepage caddy maintenant crowdsec opencanary searxng nextcloud
  paperless cloudflared-terminal cloudflared-ingest
)
for name in "${expected[@]}"; do
  if docker ps --format '{{.Names}}' | grep -qx "$name"; then
    status=$(docker ps --filter "name=^${name}$" --format '{{.Status}}')
    ok "$name ($status)"
  else
    warn_line "$name not running"
  fi
done

section "Compose stacks"
stacks=(
  /opt/stacks
  /opt/stacks/proxy
  /opt/stacks/searxng
  /opt/stacks/maintenant
  /opt/stacks/lite
  /opt/stacks/paperless
  /opt/stacks/crowdsec
  /opt/stacks/opencanary
  /opt/stacks/nextcloud
  /opt/stacks/wazuh/single-node
  /opt/stacks/terminal-gateway
  /opt/visitor-intel
)
for dir in "${stacks[@]}"; do
  if [ -f "$dir/docker-compose.yml" ]; then
    down=$(cd "$dir" && docker compose ps --status exited --status dead 2>/dev/null | tail -n +2 | wc -l)
    if [ "${down:-0}" -gt 0 ]; then
      warn_line "Stack $dir has stopped services"
    else
      ok "Stack $dir looks up"
    fi
  fi
done

section "Maintenant probes"
if curl -sf --max-time 10 http://127.0.0.1:3020/api/v1/health >/dev/null 2>&1; then
  ok "Maintenant health endpoint reachable"
  endpoints=$(curl -sf --max-time 15 http://127.0.0.1:3020/api/v1/endpoints 2>/dev/null || true)
  if [ -n "$endpoints" ]; then
    printf '| Monitor | Status | Target |\n'
    printf '| --- | --- | --- |\n'
    printf '%s' "$endpoints" | python3 - <<'PY' 2>/dev/null || true
import json, sys
try:
    data = json.load(sys.stdin)
    for ep in data if isinstance(data, list) else data.get("endpoints", []):
        name = ep.get("name") or ep.get("id", "?")
        status = ep.get("status") or ep.get("state", "?")
        target = ep.get("target") or ep.get("url", "?")
        print(f"| {name} | {status} | {target} |")
except Exception:
    pass
PY
  fi
else
  fail "Maintenant not reachable on 127.0.0.1:3020"
fi

section "Local service checks"
check_http() {
  local label="$1" url="$2"
  code=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 10 "$url" 2>/dev/null || echo 000)
  if [[ "$code" =~ ^(200|301|302|401|403)$ ]]; then
    ok "$label ($code)"
  else
    fail "$label ($code) — $url"
  fi
}
check_http "Homepage" "https://home.dobasmp.net"
check_http "AdGuard" "https://adguard.dobasmp.net"
check_http "Monitor" "https://monitor.dobasmp.net"
check_http "Nextcloud" "https://cloud.dobasmp.net"

if nc -z -w3 127.0.0.1 25565 2>/dev/null; then
  ok "Minecraft TCP 25565 open"
else
  warn_line "Minecraft TCP 25565 not accepting connections"
fi

section "Status sync"
status_file=/opt/stacks/site/status.json
if [ -f "$status_file" ]; then
  mtime=$(stat -c %y "$status_file" 2>/dev/null || stat -f '%Sm' "$status_file" 2>/dev/null)
  kv "status.json mtime" "$mtime"
  gen=$(python3 -c "import json; print(json.load(open('$status_file')).get('reliability',{}).get('generatedAt','unknown'))" 2>/dev/null || echo unknown)
  kv "status.json generatedAt" "$gen"
  age_hours=$(python3 - <<PY 2>/dev/null || echo unknown
import json, datetime
from datetime import timezone
p = "$status_file"
d = json.load(open(p))
g = d.get("reliability", {}).get("generatedAt")
if not g:
    print("unknown"); raise SystemExit
t = datetime.datetime.fromisoformat(g.replace("Z", "+00:00"))
h = (datetime.datetime.now(timezone.utc) - t).total_seconds() / 3600
print(f"{h:.1f}")
PY
)
  kv "status.json age (hours)" "$age_hours"
  if [ "$age_hours" != unknown ] && python3 -c "exit(0 if float('$age_hours') <= 24 else 1)" 2>/dev/null; then
    ok "status.json refreshed within 24h"
  else
    warn_line "status.json may be stale (>24h or unknown age)"
  fi
else
  fail "Missing $status_file"
fi

section "Backups (restic)"
if command -v restic >/dev/null 2>&1 && [ -f /opt/stacks/.restic.pass ]; then
  export RESTIC_REPOSITORY=/mnt/backup-usb/restic
  export RESTIC_PASSWORD_FILE=/opt/stacks/.restic.pass
  if findmnt /mnt/backup-usb >/dev/null 2>&1; then
    snap=$(restic snapshots --latest 1 --json 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin); print(d[0]['time'] if d else 'none')" 2>/dev/null || echo unknown)
    kv "Latest snapshot" "$snap"
    if [ "$snap" = none ] || [ "$snap" = unknown ]; then
      warn_line "No recent restic snapshot found"
    else
      ok "Restic repository readable"
    fi
  else
    warn_line "Backup USB not mounted — skipped restic check"
  fi
else
  warn_line "restic or password file not available"
fi

section "CrowdSec"
if docker ps --format '{{.Names}}' | grep -qx crowdsec; then
  bans=$(docker exec crowdsec cscli decisions list -o raw 2>/dev/null | wc -l || echo 0)
  kv "Active bans" "$bans"
  ok "CrowdSec container running"
else
  warn_line "CrowdSec container not running"
fi

section "Network"
if ping -c1 -W3 1.1.1.1 >/dev/null 2>&1; then ok "Internet reachable (1.1.1.1)"; else fail "No internet (1.1.1.1)"; fi
if command -v tailscale >/dev/null 2>&1; then
  ts=$(tailscale status --json 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin); print('up' if d.get('BackendState')=='Running' else d.get('BackendState','unknown'))" 2>/dev/null || echo unknown)
  kv "Tailscale" "$ts"
fi

section "Recent errors (last 24h)"
journal=$(journalctl --since '24 hours ago' -p err --no-pager -n 20 2>/dev/null | tail -n +2)
if [ -n "$journal" ]; then
  printf '```\n%s\n```\n' "$journal"
else
  ok "No systemd error-level entries in last 24h (sample)"
fi

section "Summary"
if [ "$issues" -eq 0 ] && [ "$warn" -eq 0 ]; then
  printf '**Overall: HEALTHY** — 0 failures, 0 warnings\n'
elif [ "$issues" -eq 0 ]; then
  printf '**Overall: OK WITH WARNINGS** — 0 failures, %d warnings\n' "$warn"
else
  printf '**Overall: ATTENTION NEEDED** — %d failures, %d warnings\n' "$issues" "$warn"
fi
