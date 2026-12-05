#!/usr/bin/env bash
set -euo pipefail

DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"

mysql_q() {
  docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -N -u glpi glpi -e "$1"
}

echo "=== DB connectivity ==="
mysql_q "SELECT COUNT(*) FROM glpi_users;"

echo "=== Enable API ==="
mysql_q "UPDATE glpi_configs SET value='1' WHERE name='enable_api';" || true
mysql_q "UPDATE glpi_configs SET value='1' WHERE name='enable_api_login_credentials';" || true
mysql_q "UPDATE glpi_configs SET value='1' WHERE name='enable_api_login_external_token';" || true
mysql_q "UPDATE glpi_apiclients SET is_active=1 WHERE id=1;" || true
echo "API config rows:"
mysql_q "SELECT name,value FROM glpi_configs WHERE name LIKE '%api%' LIMIT 30;" || true
echo "API clients:"
mysql_q "SELECT id,name,is_active FROM glpi_apiclients;" || true

echo "=== Init session ==="
AUTH="$(printf 'glpi:glpi' | base64 -w0 2>/dev/null || printf 'glpi:glpi' | base64)"
INIT="$(curl -sS -H 'Content-Type: application/json' -H "Authorization: Basic ${AUTH}" \
  'http://127.0.0.1:3040/apirest.php/initSession')"
echo "$INIT"
SESSION="$(python3 -c 'import sys,json; print(json.load(sys.stdin).get("session_token",""))' <<<"$INIT")"
if [ -z "$SESSION" ]; then
  echo "FAIL: no session token"
  exit 1
fi
echo "SESSION_OK"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
export STAMP
PAYLOAD="$(python3 <<'PY'
import json, os
stamp = os.environ["STAMP"]
title = f"PRESSURE TEST Vexrack ticket from Test User {stamp}"
body = (
    "Name: Test User\n"
    "Phone: 515-555-0100\n"
    "Email: test.user@example.com\n\n"
    "Pressure test from homelab. Fake laptop will not boot. Please ignore/close."
)
print(json.dumps({
    "input": {
        "name": title,
        "content": body,
        "type": 1,
        "status": 1,
        "urgency": 3,
        "impact": 3,
        "priority": 3,
    }
}))
PY
)"

echo "=== Create Ticket ==="
CREATE="$(curl -sS -X POST -H 'Content-Type: application/json' -H "Session-Token: ${SESSION}" \
  -d "$PAYLOAD" 'http://127.0.0.1:3040/apirest.php/Ticket/')"
echo "$CREATE"
TICKET_ID="$(python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("id") or "")' <<<"$CREATE")"
echo "TICKET_ID=$TICKET_ID"

echo "=== Read Ticket back ==="
curl -sS -H "Session-Token: ${SESSION}" "http://127.0.0.1:3040/apirest.php/Ticket/${TICKET_ID}" \
  | python3 -m json.tool | head -50

echo "=== Latest tickets in DB ==="
mysql_q "SELECT id, name, status, date FROM glpi_tickets ORDER BY id DESC LIMIT 5;"

curl -sS -H "Session-Token: ${SESSION}" 'http://127.0.0.1:3040/apirest.php/killSession' >/dev/null || true

if [ -n "$TICKET_ID" ]; then
  echo "PASS: ticket $TICKET_ID created."
  echo "In UI: Assistance -> Tickets (or search PRESSURE TEST)."
else
  echo "FAIL: ticket not created"
  exit 1
fi
