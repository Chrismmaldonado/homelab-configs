#!/usr/bin/env bash
# Ensure Valheim Docker stack is up after reboot or if the container stops.
# Idempotent — safe from systemd oneshot + periodic timer.
set -u
set +e

LOG=/var/log/homelab-valheim-ensure.log
STACK=/opt/stacks/valheim
NAME=valheim

log() { echo "$(date -Is) $*" | tee -a "$LOG"; }

log "=== valheim-ensure start ==="

if [ ! -f "$STACK/docker-compose.yml" ]; then
  log "ERROR: missing $STACK/docker-compose.yml"
  exit 1
fi

for i in $(seq 1 45); do
  if docker info >/dev/null 2>&1; then
    log "docker ready (after $((i - 1)) checks)"
    break
  fi
  sleep 2
done

if ! docker info >/dev/null 2>&1; then
  log "ERROR: docker not ready"
  exit 1
fi

log "compose up -d in $STACK"
(
  cd "$STACK" || exit 1
  docker compose up -d
) >>"$LOG" 2>&1
rc=$?
if [ "$rc" -ne 0 ]; then
  log "ERROR: docker compose up failed (rc=$rc)"
  exit "$rc"
fi

# Brief settle — image may still be booting the game process
for i in $(seq 1 30); do
  status=$(docker inspect -f '{{.State.Status}}' "$NAME" 2>/dev/null || echo missing)
  if [ "$status" = "running" ]; then
    log "container $NAME is running"
    if curl -fsS --max-time 2 "http://127.0.0.1:9080/status.json" >/dev/null 2>&1; then
      log "status HTTP OK"
    else
      log "status HTTP not ready yet (game still starting — OK)"
    fi
    log "=== valheim-ensure done ==="
    exit 0
  fi
  sleep 2
done

log "ERROR: container $NAME not running after wait (status=$status)"
docker ps -a --filter "name=^/${NAME}$" --format '{{.Names}} {{.Status}}' >>"$LOG" 2>&1
log "=== valheim-ensure failed ==="
exit 1
