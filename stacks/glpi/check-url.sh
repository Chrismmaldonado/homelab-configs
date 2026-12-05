#!/usr/bin/env bash
set -euo pipefail
DB_PASS="$(grep '^GLPI_DB_PASSWORD=' /opt/stacks/glpi/.env | cut -d= -f2-)"
echo "=== url_base / root_doc ==="
docker exec -e MYSQL_PWD="$DB_PASS" glpi-db mysql -u glpi glpi -e \
  "SELECT name,value FROM glpi_configs WHERE name IN ('url_base','url_base_api','root_doc') OR name LIKE '%proxy%' OR name LIKE '%url_base%' LIMIT 40;"
echo "=== Caddy glpi block ==="
grep -A8 "glpi.chrismaldonado.net" /opt/stacks/proxy/Caddyfile || true
echo "=== AdGuard rewrite ==="
grep -A2 "glpi.chrismaldonado.net" /opt/stacks/adguard/conf/AdGuardHome.yaml || true
echo "=== Local probes ==="
curl -sS -o /dev/null -m 5 -w "direct3040=%{http_code}\n" http://127.0.0.1:3040/
curl -sS -k -o /dev/null -m 5 -w "caddy_glpi=%{http_code} url_effective=%{url_effective}\n" \
  --resolve glpi.chrismaldonado.net:443:127.0.0.1 https://glpi.chrismaldonado.net/ || true
curl -sS -k -o /dev/null -m 5 -w "caddy_adguard=%{http_code}\n" \
  --resolve adguard.chrismaldonado.net:443:127.0.0.1 https://adguard.chrismaldonado.net/ || true
