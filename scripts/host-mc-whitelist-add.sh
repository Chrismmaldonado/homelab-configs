#!/bin/bash
# Add Java names to Pterodactyl MC whitelist via RCON in the server netns.
set -euo pipefail
MC=d161204a-a9a0-46cd-b67e-45b1269a431a
PID=$(docker inspect -f '{{.State.Pid}}' "$MC")
PASS=$(docker exec "$MC" sh -c "grep '^rcon.password=' /home/container/server.properties | cut -d= -f2-")
PORT=$(docker exec "$MC" sh -c "grep '^rcon.port=' /home/container/server.properties | cut -d= -f2-")
PORT=${PORT:-25575}

tr -d '\r' < /tmp/mc-whitelist-add.py > /tmp/mc-whitelist-add.lf.py

docker run --rm --privileged --pid=host \
  -v /tmp/mc-whitelist-add.lf.py:/w.py:ro \
  -e MC_RCON_PASSWORD="$PASS" \
  -e MC_RCON_HOST=127.0.0.1 \
  -e MC_RCON_PORT="$PORT" \
  python:3.12-alpine \
  nsenter -t "$PID" -n python /w.py "$@"

echo "=== whitelist.json ==="
docker exec "$MC" cat /home/container/whitelist.json
echo
