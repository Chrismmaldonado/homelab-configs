#!/usr/bin/env bash
set -euo pipefail

DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"
AUTH="$(printf 'glpi:glpi' | base64 -w0 2>/dev/null || printf 'glpi:glpi' | base64)"

mysql_e() {
  docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e "$1"
}
mysql_n() {
  docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -N -u glpi glpi -e "$1"
}

# Keep API reachable from docker bridge / LAN
mysql_e "UPDATE glpi_apiclients SET is_active=1, ipv4_range_start=0, ipv4_range_end=4294967295 WHERE id=1;"
mysql_e "UPDATE glpi_configs SET value='1' WHERE name='enable_api';"
mysql_e "UPDATE glpi_configs SET value='1' WHERE name='enable_api_login_credentials';"
mysql_e "UPDATE glpi_configs SET value='https://glpi.chrismaldonado.net' WHERE name='url_base';"

INIT="$(curl -sS -H 'Content-Type: application/json' -H "Authorization: Basic ${AUTH}" \
  'http://127.0.0.1:3040/apirest.php/initSession')"
echo "INIT=$INIT"
SESSION="$(python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("session_token","") if isinstance(d,dict) else "")' <<<"$INIT")"
if [ -z "$SESSION" ]; then
  echo "FAIL session"
  exit 1
fi

echo "=== Explore dashboards ==="
mysql_e "SELECT id,name,users_id,context FROM glpi_dashboards_dashboards;"
mysql_e "SELECT id,dashboards_dashboards_id,gridstack_id,card_id,x,y,width,height FROM glpi_dashboards_items ORDER BY dashboards_dashboards_id,y,x LIMIT 50;"
mysql_e "SHOW COLUMNS FROM glpi_users;" | grep -i dashboard || true
mysql_e "SELECT id,name,default_dashboard_central FROM glpi_users;"
