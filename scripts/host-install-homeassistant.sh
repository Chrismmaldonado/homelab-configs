#!/usr/bin/env bash
# Install/refresh Home Assistant + Toyota NA custom component. Requires root.
set -euo pipefail

STACK=/opt/stacks/homeassistant
mkdir -p "$STACK/config/custom_components"

if [ ! -f "$STACK/config/configuration.yaml" ]; then
  cat > "$STACK/config/configuration.yaml" <<'YAML'
default_config:

http:
  use_x_forwarded_for: true
  trusted_proxies:
    - 127.0.0.1
    - ::1

homeassistant:
  name: Homelab
  unit_system: imperial
  currency: USD
  time_zone: America/Chicago
  country: US
YAML
fi

if [ ! -f "$STACK/docker-compose.yml" ]; then
  echo "ERROR: missing $STACK/docker-compose.yml" >&2
  exit 1
fi

echo "=== Toyota NA custom component ==="
TMP=/tmp/ha-toyota-na
rm -rf "$TMP"
git clone --depth 1 https://github.com/widewing/ha-toyota-na.git "$TMP"
rm -rf "$STACK/config/custom_components/toyota_na"
cp -a "$TMP/custom_components/toyota_na" "$STACK/config/custom_components/toyota_na"
rm -rf "$TMP"

echo "=== AdGuard rewrite ha.chrismaldonado.net ==="
python3 - <<'PY'
from pathlib import Path
p = Path("/opt/stacks/adguard/conf/AdGuardHome.yaml")
text = p.read_text()
if "domain: ha.chrismaldonado.net" in text:
    print("rewrite already present")
else:
    bak = p.with_suffix(p.suffix + f".bak-ha")
    bak.write_text(text)
    block = (
        "    - domain: ha.chrismaldonado.net\n"
        "      answer: 192.168.1.213\n"
        "      enabled: true\n"
    )
    marker = (
        "    - domain: intel.chrismaldonado.net\n"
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
docker restart adguard >/dev/null

echo "=== Ensure Caddy site ==="
if ! grep -q "ha.chrismaldonado.net" /opt/stacks/proxy/Caddyfile; then
  printf '\nha.chrismaldonado.net {\n\timport cf\n\tencode gzip\n\treverse_proxy 127.0.0.1:8123\n}\n' >> /opt/stacks/proxy/Caddyfile
fi
docker restart caddy >/dev/null || true

echo "=== Start Home Assistant ==="
chown -R homelab2:homelab2 "$STACK"
cd "$STACK"
docker compose pull
docker compose up -d

if [ -f /opt/stacks/autostart-all.sh ] && ! grep -q homeassistant /opt/stacks/autostart-all.sh; then
  sed -i '/up \/opt\/stacks\/maintenant/a up /opt/stacks/homeassistant' /opt/stacks/autostart-all.sh
  echo "autostart patched"
fi

echo "=== Wait for UI ==="
for i in $(seq 1 90); do
  code=$(curl -sS -o /dev/null -m 2 -w "%{http_code}" http://127.0.0.1:8123/ || true)
  case "$code" in
    200|201|302)
      echo "HA_HTTP=$code after ${i} tries"
      break
      ;;
  esac
  sleep 2
done

docker ps --filter name=homeassistant --format "{{.Names}} {{.Status}}"
test -f "$STACK/config/custom_components/toyota_na/manifest.json"
grep -n "ha.chrismaldonado.net" /opt/stacks/adguard/conf/AdGuardHome.yaml | head -3 || true
echo "DONE"
echo "Open http://192.168.1.213:8123 or https://ha.chrismaldonado.net"
echo "Create your HA admin user, then Settings -> Devices & services -> Add integration -> Toyota (North America)"
echo "Enter Toyota app email/password + OTP there. Do not paste those into chat."
