#!/bin/bash
# Disable FallingTree forceToolUsage so bare hands can break logs again.
set -euo pipefail
MC=d161204a-a9a0-46cd-b67e-45b1269a431a
CFG=/var/lib/pterodactyl/volumes/d161204a-a9a0-46cd-b67e-45b1269a431a/config/fallingtree.json

python3 - <<'PY'
import json
path="/var/lib/pterodactyl/volumes/d161204a-a9a0-46cd-b67e-45b1269a431a/config/fallingtree.json"
with open(path) as f:
    cfg=json.load(f)
print("before forceToolUsage=", cfg.get("tools",{}).get("forceToolUsage"))
cfg.setdefault("tools",{})["forceToolUsage"]=False
with open(path,"w") as f:
    json.dump(cfg,f,indent=2)
    f.write("\n")
print("after forceToolUsage=", cfg["tools"]["forceToolUsage"])
PY

PASS=$(docker exec "$MC" sh -c "grep '^rcon.password=' /home/container/server.properties | cut -d= -f2-")
PORT=$(docker exec "$MC" sh -c "grep '^rcon.port=' /home/container/server.properties | cut -d= -f2-")
PID=$(docker inspect -f '{{.State.Pid}}' "$MC")
tr -d '\r' < /tmp/mc-rcon-once.py > /tmp/mc-rcon-once.lf.py

docker run --rm --privileged --pid=host \
  -v /tmp/mc-rcon-once.lf.py:/w.py:ro \
  -e MC_RCON_PASSWORD="$PASS" \
  -e MC_RCON_HOST=127.0.0.1 \
  -e MC_RCON_PORT="${PORT:-25575}" \
  python:3.12-alpine \
  nsenter -t "$PID" -n python /w.py \
  "fallingtree reload" \
  "say FallingTree fixed: punch trees OK. Axes still fell whole trees."

echo DONE
