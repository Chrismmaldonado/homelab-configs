#!/usr/bin/env bash
set -euo pipefail
DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"
mysql_e() { docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e "$1"; }

mysql_e "SELECT id,name,password,api_token,personal_token,is_active FROM glpi_users\G"
echo "---"
docker exec glpi php bin/console list 2>/dev/null | grep -i user || true
echo "---"
mysql_e "SELECT id,name,users_id,context FROM glpi_dashboards_dashboards;"
mysql_e "SELECT * FROM glpi_dashboards_items LIMIT 30\G"
mysql_e "SHOW COLUMNS FROM glpi_dashboards_items;"
mysql_e "SHOW COLUMNS FROM glpi_tickets;" | head -40
mysql_e "SELECT id,name,default_dashboard_central,default_dashboard_helpdesk FROM glpi_users;"
