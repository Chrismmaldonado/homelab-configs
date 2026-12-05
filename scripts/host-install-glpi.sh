#!/usr/bin/env bash
# Install/refresh GLPI for Vexrack ticketing. Requires root.
set -euo pipefail

STACK=/opt/stacks/glpi
mkdir -p "$STACK"

if [ ! -f "$STACK/docker-compose.yml" ]; then
  echo "ERROR: missing $STACK/docker-compose.yml (copy from repo stacks/glpi first)" >&2
  exit 1
fi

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
  echo "Wrote $STACK/.env with random DB password"
fi

echo "=== AdGuard rewrite glpi.chrismaldonado.net ==="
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

echo "=== Ensure Caddy site ==="
if ! grep -q "glpi.chrismaldonado.net" /opt/stacks/proxy/Caddyfile; then
  printf '\nglpi.chrismaldonado.net {\n\timport cf\n\tencode gzip\n\treverse_proxy 127.0.0.1:3040\n}\n' >> /opt/stacks/proxy/Caddyfile
fi
docker restart caddy >/dev/null || true

echo "=== Start GLPI ==="
chown -R homelab2:homelab2 "$STACK"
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

echo "=== Wait for UI ==="
for i in $(seq 1 60); do
  code=$(curl -sS -o /dev/null -m 3 -w "%{http_code}" http://127.0.0.1:3040/ || true)
  case "$code" in
    200|201|301|302|303|401|403)
      echo "GLPI_HTTP=$code after ${i} tries"
      break
      ;;
  esac
  sleep 3
done

docker ps --filter name=glpi --format "{{.Names}} {{.Status}}"
grep -n "glpi.chrismaldonado.net" /opt/stacks/adguard/conf/AdGuardHome.yaml | head -3 || true
echo "DONE"
echo "Open https://glpi.chrismaldonado.net or http://127.0.0.1:3040"
echo "Change default glpi/glpi password immediately."
echo "Then Setup mail collector for Gmail FormSubmit subjects containing: Vexrack ticket"
