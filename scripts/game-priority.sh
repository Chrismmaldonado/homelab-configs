#!/usr/bin/env bash
# Valheim + Minecraft CPU priority by live player count.
# Idle when mode unchanged so it does not poke docker every minute.

set -euo pipefail
renice 19 $$ >/dev/null 2>&1 || true
ionice -c3 -p $$ >/dev/null 2>&1 || true

MC_NAME="${MC_CONTAINER:-d161204a-a9a0-46cd-b67e-45b1269a431a}"
# Pterodactyl Valheim UUID (not compose name "valheim")
VH_NAME="${VH_CONTAINER:-e4334194-fb96-4345-931f-95bd314e77bb}"
VH_STATUS_URL="${VH_STATUS_URL:-http://127.0.0.1:9080/status.json}"
MC_RCON_HOST="${MC_RCON_HOST:-127.0.0.1}"
MC_RCON_PORT="${MC_RCON_PORT:-25575}"
STATE_DIR=/var/tmp/homelab-game-priority
mkdir -p "$STATE_DIR"
MODE_FILE="$STATE_DIR/mode"

mc_players() {
  if ! docker inspect -f '{{.State.Running}}' "$MC_NAME" 2>/dev/null | grep -qx true; then
    echo 0
    return
  fi
  if command -v mcrcon >/dev/null 2>&1 && [ -n "${MC_RCON_PASSWORD:-}" ]; then
    out=$(mcrcon -H "$MC_RCON_HOST" -P "$MC_RCON_PORT" -p "$MC_RCON_PASSWORD" "list" 2>/dev/null || true)
    echo "$out" | sed -n 's/.*There are \([0-9][0-9]*\) .*/\1/p' | head -n1
    return
  fi
  python3 - <<'PY' 2>/dev/null || echo 0
import os, socket, struct, re
host=os.environ.get("MC_RCON_HOST","127.0.0.1")
port=int(os.environ.get("MC_RCON_PORT","25575"))
password=os.environ.get("MC_RCON_PASSWORD","")
if not password:
    print(0); raise SystemExit

def send(sock, req_id, req_type, payload):
    data=struct.pack("<ii", req_id, req_type) + payload.encode("utf-8")+b"\x00\x00"
    sock.sendall(struct.pack("<i", len(data)) + data)

def recv(sock):
    raw=sock.recv(4)
    if not raw: return None
    (length,)=struct.unpack("<i", raw)
    data=b""
    while len(data)<length:
        data+=sock.recv(length-len(data))
    return data

try:
    s=socket.create_connection((host,port), timeout=1.5)
    send(s,1,3,password)
    recv(s)
    send(s,2,2,"list")
    resp=recv(s) or b""
    text=resp[8:].decode("utf-8","ignore")
    m=re.search(r"There are (\d+)", text)
    print(m.group(1) if m else 0)
    s.close()
except Exception:
    print(0)
PY
}

vh_players() {
  if ! docker inspect -f '{{.State.Running}}' "$VH_NAME" 2>/dev/null | grep -qx true; then
    echo 0
    return
  fi
  n=$(python3 - <<PY 2>/dev/null || true
import json, urllib.request
try:
    with urllib.request.urlopen("$VH_STATUS_URL", timeout=1.5) as r:
        d=json.load(r)
    if isinstance(d.get("player_count"), int):
        print(d["player_count"])
    elif isinstance(d.get("players"), list):
        print(len(d["players"]))
except Exception:
    pass
PY
)
  if [ -n "${n:-}" ]; then
    echo "$n"
    return
  fi
  echo 0
}

apply() {
  local name=$1 shares=$2 reserve=$3
  if docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null | grep -qx true; then
    docker update --cpu-shares "$shares" --memory-reservation "$reserve" "$name" >/dev/null
  fi
}

MC=$(mc_players | tr -cd '0-9'; echo)
VH=$(vh_players | tr -cd '0-9'; echo)
MC=${MC:-0}
VH=${VH:-0}

if [ "$VH" -gt "$MC" ]; then
  MODE=valheim_priority
  MC_SHARES=512; MC_RES=2g; VH_SHARES=2048; VH_RES=3g
elif [ "$MC" -gt "$VH" ]; then
  MODE=minecraft_priority
  MC_SHARES=2048; MC_RES=4g; VH_SHARES=512; VH_RES=1g
else
  MODE=balanced
  MC_SHARES=1024; MC_RES=3g; VH_SHARES=1024; VH_RES=2g
fi

PREV=$(cat "$MODE_FILE" 2>/dev/null || echo "")
if [ "$PREV" = "$MODE" ]; then
  # No docker update churn when priority unchanged
  exit 0
fi

apply "$MC_NAME" "$MC_SHARES" "$MC_RES"
apply "$VH_NAME" "$VH_SHARES" "$VH_RES"
echo "$MODE" > "$MODE_FILE"
echo "$(date -Is) mc=$MC vh=$VH mode=$MODE" >>"$STATE_DIR/log"
tail -n 200 "$STATE_DIR/log" >"$STATE_DIR/log.tmp" && mv "$STATE_DIR/log.tmp" "$STATE_DIR/log"
