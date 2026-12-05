#!/usr/bin/env bash
# Recover Docker stacks / playit after boot/outage.
# Idle path is intentionally cheap so Minecraft + Valheim feel zero impact.
#
# Forever-off: Dynatrace OneAgent; also kill/remask kismet if it ever reappears
# Hang reboot: systemd + softdog (not this script)
set -u
set +e

# Stay out of the games' way
renice 19 $$ >/dev/null 2>&1 || true
ionice -c3 -p $$ >/dev/null 2>&1 || true

LOG=/var/log/homelab-recover.log
STATE_DIR=/var/lib/homelab-recover
INTERNET_STATE="$STATE_DIR/internet_up"
DOCKER_FAIL="$STATE_DIR/docker_fail_count"
REBOOT_COOLDOWN="$STATE_DIR/last_recover_reboot"
HEARTBEAT="$STATE_DIR/heartbeat"
LAST_FULL="$STATE_DIR/last_full_autostart"
mkdir -p "$STATE_DIR"

# Game containers: heal only if Exited/Dead — never restart for "unhealthy"
MC_ID='d161204a-a9a0-46cd-b67e-45b1269a431a'
VH_ID='e4334194-fb96-4345-931f-95bd314e77bb'
GAME_RE="^(${MC_ID}|${VH_ID}|pterodactyl-wings|pterodactyl-panel|pterodactyl-db|pterodactyl-redis)$"

if [ -f "$LOG" ] && [ "$(stat -c%s "$LOG" 2>/dev/null || echo 0)" -gt 20971520 ]; then
  mv -f "$LOG" "$LOG.1" 2>/dev/null || true
fi

# Quiet by default on the idle path (append only)
log() { echo "$(date -Is) $*" >>"$LOG"; }
log_echo() { echo "$(date -Is) $*"; echo "$(date -Is) $*" >>"$LOG"; }

date -Is > "$HEARTBEAT"

# ---------------------------------------------------------------------------
# Forever-off guards (cheap: mask check + pgrep)
# ---------------------------------------------------------------------------
enforce_forever_off() {
  local u path dirty=0
  for u in kismet.service oneagent.service oneagent-shutdown-detection.service; do
    path="/etc/systemd/system/$u"
    if [ -e "$path" ] && [ ! -L "$path" ]; then
      log_echo "GUARD: masking $u"
      mv -f "$path" "${path}.disabled-homelab" 2>/dev/null || true
      ln -sfn /dev/null "$path"
      dirty=1
    elif [ ! -e "$path" ]; then
      ln -sfn /dev/null "$path"
      dirty=1
    fi
    if systemctl is-active --quiet "$u" 2>/dev/null; then
      log_echo "GUARD: stopping $u"
      systemctl stop "$u" 2>/dev/null || true
    fi
  done
  [ "$dirty" -eq 1 ] && systemctl daemon-reload 2>/dev/null || true

  if pgrep -f '/usr/bin/kismet' >/dev/null 2>&1 || pgrep -f 'kismet_cap_linux' >/dev/null 2>&1; then
    log_echo "GUARD: killing kismet"
    pkill -u homelab2 -f '/usr/bin/kismet' 2>/dev/null || true
    pkill -f 'kismet_cap_linux' 2>/dev/null || true
  fi
  if pgrep -f '/opt/dynatrace/oneagent' >/dev/null 2>&1; then
    log_echo "GUARD: killing oneagent"
    pkill -f '/opt/dynatrace/oneagent' 2>/dev/null || true
  fi
  if [ -s /etc/ld.so.preload ] 2>/dev/null; then
    log_echo "GUARD: clear ld.so.preload"
    : > /etc/ld.so.preload
  fi
}

enforce_forever_off

# ---------------------------------------------------------------------------
# Core host services — NEVER touch legacy minecraft.service
# (MC runs under Pterodactyl; that unit is a 12G RAM landmine)
# ---------------------------------------------------------------------------
for svc in docker tailscaled 'wg-quick@wg0' playit; do
  if systemctl cat "${svc}.service" &>/dev/null; then
    if ! systemctl is-active --quiet "$svc"; then
      log_echo "starting $svc"
      systemctl start "$svc" || log_echo "WARN: failed to start $svc"
    fi
  fi
done

if ! docker info >/dev/null 2>&1; then
  for i in $(seq 1 15); do
    docker info >/dev/null 2>&1 && break
    sleep 1
  done
fi

if ! docker info >/dev/null 2>&1; then
  log_echo "ERROR: docker not ready"
  fails=0
  [ -f "$DOCKER_FAIL" ] && fails=$(cat "$DOCKER_FAIL" 2>/dev/null || echo 0)
  fails=$((fails + 1))
  echo "$fails" > "$DOCKER_FAIL"
  uptime_s=$(cut -d. -f1 /proc/uptime)
  last_reboot=0
  [ -f "$REBOOT_COOLDOWN" ] && last_reboot=$(cat "$REBOOT_COOLDOWN" 2>/dev/null || echo 0)
  now=$(date +%s)
  if [ "$fails" -ge 5 ] && [ "$uptime_s" -gt 1200 ] && [ $((now - last_reboot)) -gt 7200 ]; then
    log_echo "CRITICAL: docker dead — rebooting"
    echo "$now" > "$REBOOT_COOLDOWN"
    sync
    /sbin/reboot || systemctl reboot || true
  fi
  exit 1
fi
echo 0 > "$DOCKER_FAIL"

# ---------------------------------------------------------------------------
# Cheap inventory: anything down?
# ---------------------------------------------------------------------------
DOWN_LIST=$(docker ps -a --format '{{.Names}}\t{{.Status}}' 2>/dev/null \
  | awk -F'\t' 'BEGIN{IGNORECASE=1} $2 ~ /Exited|Dead|Created/ {print $1}')
UNHEALTHY_LIST=$(docker ps --format '{{.Names}}\t{{.Status}}' 2>/dev/null \
  | awk -F'\t' 'BEGIN{IGNORECASE=1} $2 ~ /unhealthy/ {print $1}')

NEED_HEAL=0
[ -n "$DOWN_LIST" ] && NEED_HEAL=1

# Games down → heal those first (start only, never recreate)
for g in "$MC_ID" "$VH_ID"; do
  st=$(docker inspect -f '{{.State.Status}}' "$g" 2>/dev/null || echo missing)
  if [ "$st" != "running" ] && [ "$st" != "missing" ]; then
    log_echo "HEAL game: docker start $g (was $st)"
    docker start "$g" >/dev/null 2>&1 || log_echo "WARN: start $g failed"
    NEED_HEAL=1
  fi
done

# ---------------------------------------------------------------------------
# IDLE FAST PATH — no compose stampede when everything is up
# ---------------------------------------------------------------------------
now=$(date +%s)
last_full=0
[ -f "$LAST_FULL" ] && last_full=$(cat "$LAST_FULL" 2>/dev/null || echo 0)
# Full autostart at most once per 6 hours, or when something is down
FORCE_FULL=0
if [ "$NEED_HEAL" -eq 1 ]; then
  FORCE_FULL=1
elif [ $((now - last_full)) -gt 21600 ]; then
  FORCE_FULL=1
fi

if [ "$FORCE_FULL" -eq 0 ] && [ -z "$DOWN_LIST" ]; then
  # Optional: mail DNAT refresh is cheap oneshot
  if systemctl cat tailscale-mail-dnat.service &>/dev/null; then
    systemctl start tailscale-mail-dnat.service 2>/dev/null || true
  fi

  # Internet edge bounce only on restore
  WAS_UP=0
  [ -f "$INTERNET_STATE" ] && WAS_UP=$(cat "$INTERNET_STATE" || echo 0)
  NOW_UP=0
  if ping -c1 -W2 1.1.1.1 >/dev/null 2>&1 || ping -c1 -W2 8.8.8.8 >/dev/null 2>&1; then
    NOW_UP=1
  fi
  if [ "$NOW_UP" -eq 1 ] && [ "$WAS_UP" -eq 0 ]; then
    log_echo "INTERNET RESTORED — bounce tunnels (not games)"
    systemctl restart playit 2>/dev/null || true
    for c in cloudflared-terminal cloudflared-ingest cloudflared-mail cloudflared-mail-ingest; do
      docker restart "$c" 2>/dev/null || true
    done
    docker restart caddy 2>/dev/null || true
  fi
  echo "$NOW_UP" > "$INTERNET_STATE"

  # Heal non-game unhealthy only (cooldown), skip games entirely
  for name in $UNHEALTHY_LIST; do
    echo "$name" | grep -qE "$GAME_RE" && continue
    cool="$STATE_DIR/heal_$name"
    last=0
    [ -f "$cool" ] && last=$(cat "$cool" 2>/dev/null || echo 0)
    if [ $((now - last)) -gt 600 ]; then
      log_echo "HEAL unhealthy: restart $name"
      echo "$now" > "$cool"
      docker restart "$name" >/dev/null 2>&1 || true
    fi
  done

  RUNNING=$(docker ps -q | wc -l)
  log "idle ok running=$RUNNING"
  exit 0
fi

# ---------------------------------------------------------------------------
# SLOW PATH — something down or periodic full reconcile
# ---------------------------------------------------------------------------
log_echo "=== recover slow path (heal/full) ==="

if systemctl cat tailscale-mail-dnat.service &>/dev/null; then
  systemctl start tailscale-mail-dnat.service 2>/dev/null || true
fi

if [ -x /opt/stacks/autostart-all.sh ]; then
  log_echo "running autostart-all.sh"
  /opt/stacks/autostart-all.sh || log_echo "WARN: autostart-all non-zero"
  echo "$now" > "$LAST_FULL"
fi

# Start any still-down non-ephemeral containers (not recreate)
IGNORE_RE='^(k8s_|buildx_|wonderful_|silly_|focused_|wizardly_)'
while IFS=$'\t' read -r name status; do
  [ -n "$name" ] || continue
  echo "$name" | grep -qE "$IGNORE_RE" && continue
  if echo "$status" | grep -qiE 'Exited|Dead|Created'; then
    log_echo "HEAL: start $name"
    docker start "$name" >/dev/null 2>&1 || log_echo "WARN: start failed $name"
  fi
done < <(docker ps -a --format '{{.Names}}\t{{.Status}}' 2>/dev/null)

# Unhealthy: never restart game stack this way
for name in $UNHEALTHY_LIST; do
  echo "$name" | grep -qE "$GAME_RE" && continue
  cool="$STATE_DIR/heal_$name"
  last=0
  [ -f "$cool" ] && last=$(cat "$cool" 2>/dev/null || echo 0)
  if [ $((now - last)) -gt 600 ]; then
    log_echo "HEAL unhealthy: restart $name"
    echo "$now" > "$cool"
    docker restart "$name" >/dev/null 2>&1 || true
  fi
done

if docker ps -a --format '{{.Names}} {{.Status}}' | grep -q '^adguard Restarting'; then
  log_echo "adguard restarting — DNSStubListener=no"
  mkdir -p /etc/systemd/resolved.conf.d
  if [ ! -f /etc/systemd/resolved.conf.d/adguard.conf ]; then
    printf '[Resolve]\nDNSStubListener=no\n' > /etc/systemd/resolved.conf.d/adguard.conf
    systemctl restart systemd-resolved || true
  fi
  docker restart adguard || true
fi

WAS_UP=0
[ -f "$INTERNET_STATE" ] && WAS_UP=$(cat "$INTERNET_STATE" || echo 0)
NOW_UP=0
if ping -c1 -W2 1.1.1.1 >/dev/null 2>&1 || ping -c1 -W2 8.8.8.8 >/dev/null 2>&1; then
  NOW_UP=1
fi
if [ "$NOW_UP" -eq 1 ] && [ "$WAS_UP" -eq 0 ]; then
  log_echo "INTERNET RESTORED — bounce tunnels"
  systemctl restart playit 2>/dev/null || true
  for c in cloudflared-terminal cloudflared-ingest cloudflared-mail cloudflared-mail-ingest; do
    docker restart "$c" 2>/dev/null || true
  done
  docker restart caddy 2>/dev/null || true
fi
echo "$NOW_UP" > "$INTERNET_STATE"

enforce_forever_off

RUNNING=$(docker ps -q | wc -l)
EXPECTED=$(docker ps -aq | wc -l)
log_echo "containers running: $RUNNING / $EXPECTED"
log_echo "=== recover done ==="
exit 0
