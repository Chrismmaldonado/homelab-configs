#!/usr/bin/env bash
set -euo pipefail
DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"

docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e \
  "UPDATE glpi_configs SET value='https://support.vexrack.com' WHERE name='url_base';"

echo "=== url_base now ==="
docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e \
  "SELECT name,value FROM glpi_configs WHERE name='url_base';"

# Prefer accessing via public portal hostname; clear PHP caches by bouncing app
docker restart glpi >/dev/null
for i in $(seq 1 20); do
  code=$(curl -sS -o /dev/null -m 3 -w "%{http_code}" http://127.0.0.1:3040/ || true)
  if [ "$code" = "200" ]; then echo "glpi up"; break; fi
  sleep 2
done
echo DONE
echo "Use https://support.vexrack.com (not :3040 or localhost) after a hard refresh."
