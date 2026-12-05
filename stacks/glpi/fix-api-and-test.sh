#!/usr/bin/env bash
set -euo pipefail

DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"

mysql_q() {
  docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -N -u glpi glpi -e "$1"
}

echo "=== API client before ==="
docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e "SELECT id,name,is_active,ipv4_range_start,ipv4_range_end FROM glpi_apiclients\G"

# Allow entire IPv4 space for soft-launch LAN/docker bridge access (keep UI LAN-only via Caddy/AdGuard)
# GLPI stores IPs as unsigned ints sometimes
# 0.0.0.0 = 0, 255.255.255.255 = 4294967295
mysql_q "UPDATE glpi_apiclients SET is_active=1, ipv4_range_start=0, ipv4_range_end=4294967295 WHERE id=1;"

echo "=== API client after ==="
docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e "SELECT id,name,is_active,ipv4_range_start,ipv4_range_end FROM glpi_apiclients\G"

mysql_q "UPDATE glpi_configs SET value='1' WHERE name='enable_api';"
mysql_q "UPDATE glpi_configs SET value='1' WHERE name='enable_api_login_credentials';"

# Clear opcode/config cache by touching
docker restart glpi >/dev/null
echo "Waiting for GLPI..."
for i in $(seq 1 30); do
  code=$(curl -sS -o /dev/null -m 3 -w "%{http_code}" http://127.0.0.1:3040/ || true)
  if [ "$code" = "200" ]; then echo "up $i"; break; fi
  sleep 2
done

AUTH="$(printf 'glpi:glpi' | base64 -w0 2>/dev/null || printf 'glpi:glpi' | base64)"
INIT="$(curl -sS -H 'Content-Type: application/json' -H "Authorization: Basic ${AUTH}" \
  'http://127.0.0.1:3040/apirest.php/initSession')"
echo "INIT=$INIT"
SESSION="$(python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("session_token","") if isinstance(d,dict) else "")' <<<"$INIT")"
if [ -z "$SESSION" ]; then
  echo "FAIL init"
  exit 1
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
export STAMP SESSION
PAYLOAD="$(python3 <<'PY'
import json, os
stamp = os.environ["STAMP"]
print(json.dumps({
  "input": {
    "name": f"PRESSURE TEST Vexrack ticket from Test User {stamp}",
    "content": "Name: Test User\nPhone: 515-555-0100\nEmail: test.user@example.com\n\nPressure test. Fake no-boot laptop. Close after review.",
    "type": 1,
    "status": 1,
    "urgency": 3,
    "impact": 3,
    "priority": 3
  }
}))
PY
)"

CREATE="$(curl -sS -X POST -H 'Content-Type: application/json' -H "Session-Token: ${SESSION}" \
  -d "$PAYLOAD" 'http://127.0.0.1:3040/apirest.php/Ticket/')"
echo "CREATE=$CREATE"
TICKET_ID="$(python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("id","") if isinstance(d,dict) else "")' <<<"$CREATE")"
echo "TICKET_ID=$TICKET_ID"

curl -sS -H "Session-Token: ${SESSION}" "http://127.0.0.1:3040/apirest.php/Ticket/${TICKET_ID}" | python3 -m json.tool | head -40
docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e "SELECT id,name,status,date FROM glpi_tickets ORDER BY id DESC LIMIT 5;"
curl -sS -H "Session-Token: ${SESSION}" 'http://127.0.0.1:3040/apirest.php/killSession' >/dev/null || true

# Also fire a FormSubmit-shaped email path notice (does not prove Gmail->GLPI collector yet)
echo "NOTE: Website->Gmail->GLPI collector is separate; API ticket proves GLPI intake works."
test -n "$TICKET_ID"
echo "PASS ticket=$TICKET_ID"
