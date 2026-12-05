#!/usr/bin/env bash
set -euo pipefail
DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"
docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e \
  "UPDATE glpi_entities SET name='Vexrack', completename='Vexrack', comment='Vexrack IT soft launch' WHERE id=0;"
AUTH="$(printf 'glpi:glpi' | base64 -w0 2>/dev/null || printf 'glpi:glpi' | base64)"
SESSION="$(curl -sS -H 'Content-Type: application/json' -H "Authorization: Basic ${AUTH}" \
  http://127.0.0.1:3040/apirest.php/initSession | python3 -c 'import sys,json; print(json.load(sys.stdin)["session_token"])')"
curl -sS -X POST -H 'Content-Type: application/json' -H "Session-Token: ${SESSION}" \
  -d '{"input":{"name":"Website / soft launch","comment":"Tickets from vexrack.com"}}' \
  http://127.0.0.1:3040/apirest.php/ITILCategory/ || true
curl -sS -H "Session-Token: ${SESSION}" http://127.0.0.1:3040/apirest.php/Ticket/1 \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["id"], d["name"][:70], "status", d["status"])'
curl -sS -H "Session-Token: ${SESSION}" http://127.0.0.1:3040/apirest.php/killSession >/dev/null || true
echo DONE
