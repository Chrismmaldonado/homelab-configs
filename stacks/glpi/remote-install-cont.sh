#!/usr/bin/env bash
set -euo pipefail
STACK=/opt/stacks/glpi

# Refresh compose files from /tmp if present
if [ -d /tmp/glpi-stack ]; then
  cp -a /tmp/glpi-stack/docker-compose.yml /tmp/glpi-stack/README.md "$STACK/" 2>/dev/null || true
  cp -a /tmp/glpi-stack/.env.example "$STACK/" 2>/dev/null || true
fi

if ! grep -q "glpi.chrismaldonado.net" /opt/stacks/proxy/Caddyfile; then
  printf '\nglpi.chrismaldonado.net {\n\timport cf\n\tencode gzip\n\treverse_proxy 127.0.0.1:3040\n}\n' >> /opt/stacks/proxy/Caddyfile
  echo "caddy site added"
fi
docker restart caddy >/dev/null || true

cd "$STACK"
docker compose pull
docker compose up -d

if [ -f /opt/stacks/autostart-all.sh ] && ! grep -q '/opt/stacks/glpi' /opt/stacks/autostart-all.sh; then
  if grep -q 'up /opt/stacks/homeassistant' /opt/stacks/autostart-all.sh; then
    sed -i '/up \/opt\/stacks\/homeassistant/a up /opt/stacks/glpi' /opt/stacks/autostart-all.sh
  else
    echo 'up /opt/stacks/glpi' >> /opt/stacks/autostart-all.sh
  fi
  echo "autostart patched"
fi

for i in $(seq 1 50); do
  code=$(curl -sS -o /dev/null -m 3 -w "%{http_code}" http://127.0.0.1:3040/ || true)
  echo "try $i code=$code"
  case "$code" in
    200|201|301|302|303|401|403) break ;;
  esac
  sleep 3
done

docker ps --filter name=glpi --format "{{.Names}} {{.Status}}"
docker logs glpi --tail 30 2>&1 || true
echo "NOTE: AdGuard rewrite needs root. Add glpi.chrismaldonado.net -> 192.168.1.213 manually or sudo."
echo DONE
