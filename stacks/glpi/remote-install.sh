#!/usr/bin/env bash
set -euo pipefail
rm -rf /opt/stacks/glpi
mkdir -p /opt/stacks/glpi
cp -a /tmp/glpi-stack/. /opt/stacks/glpi/
cp /tmp/host-install-glpi.sh /opt/stacks/glpi/host-install-glpi.sh
chmod +x /opt/stacks/glpi/host-install-glpi.sh

STACK=/opt/stacks/glpi
if [ ! -f "$STACK/.env" ]; then
  PASS="$(openssl rand -base64 24 | tr -d '=+/' | cut -c1-28)"
  cat > "$STACK/.env" <<EOF
GLPI_DB_HOST=db
GLPI_DB_PORT=3306
GLPI_DB_NAME=glpi
GLPI_DB_USER=glpi
GLPI_DB_PASSWORD=${PASS}
EOF
  chmod 600 "$STACK/.env"
  echo "Wrote .env"
fi

python3 - <<'PY'
from pathlib import Path
p = Path("/opt/stacks/adguard/conf/AdGuardHome.yaml")
text = p.read_text()
if "domain: glpi.chrismaldonado.net" in text:
    print("rewrite already present")
else:
    bak = p.with_suffix(p.suffix + ".bak-glpi")
    bak.write_text(text)
    block = (
        "    - domain: glpi.chrismaldonado.net\n"
        "      answer: 192.168.1.213\n"
        "      enabled: true\n"
    )
    marker = (
        "    - domain: ha.chrismaldonado.net\n"
        "      answer: 192.168.1.213\n"
        "      enabled: true\n"
    )
    if marker in text:
        text = text.replace(marker, marker + block, 1)
    else:
        text = text.replace("  rewrites:\n", "  rewrites:\n" + block, 1)
    p.write_text(text)
    print("rewrite added")
PY
docker restart adguard >/dev/null || true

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

for i in $(seq 1 40); do
  code=$(curl -sS -o /dev/null -m 3 -w "%{http_code}" http://127.0.0.1:3040/ || true)
  echo "try $i code=$code"
  case "$code" in
    200|201|301|302|303|401|403) break ;;
  esac
  sleep 3
done

docker ps --filter name=glpi --format "{{.Names}} {{.Status}}"
echo DONE
