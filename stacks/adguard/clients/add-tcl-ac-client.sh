#!/usr/bin/env bash
# Add/update AdGuard Home persistent client for TCL AC DNS bypass.
# Usage:
#   export AG_USER=admin AG_PASS='...'
#   ./add-tcl-ac-client.sh aa:bb:cc:dd:ee:ff
#   ./add-tcl-ac-client.sh 192.168.1.50
#
# Runs against AdGuard on the homelab (host network, UI on 127.0.0.1:3000).
# From Windows: ssh to homelab and run, or curl via Caddy with auth.

set -euo pipefail

ID="${1:-}"
if [[ -z "$ID" || "$ID" == *PLACEHOLDER* ]]; then
  echo "Usage: $0 <mac-or-ip>" >&2
  exit 1
fi

AG_URL="${AG_URL:-http://127.0.0.1:3000}"
AG_USER="${AG_USER:-admin}"
: "${AG_PASS:?Set AG_PASS}"

BODY=$(jq -n \
  --arg id "$ID" \
  '{
    name: "TCL-AC",
    ids: [$id],
    tags: ["device_iot","device_other"],
    use_global_settings: false,
    filtering_enabled: false,
    parental_enabled: false,
    safebrowsing_enabled: false,
    safesearch_enabled: false,
    use_global_blocked_services: false,
    blocked_services: [],
    upstreams: ["1.1.1.1","8.8.8.8"],
    ignore_querylog: false,
    ignore_statistics: false
  }')

# Try add; if exists, update
code=$(curl -sS -o /tmp/ag-client-out.json -w "%{http_code}" \
  -u "$AG_USER:$AG_PASS" \
  -H 'Content-Type: application/json' \
  -d "$BODY" \
  "$AG_URL/control/clients/add" || true)

if [[ "$code" == "200" ]]; then
  echo "Added TCL-AC client for $ID"
  exit 0
fi

echo "Add returned HTTP $code; trying update..."
UPD=$(jq -n --argjson data "$BODY" --arg name "TCL-AC" '{name:$name, data:$data}')
curl -sS -f -u "$AG_USER:$AG_PASS" \
  -H 'Content-Type: application/json' \
  -d "$UPD" \
  "$AG_URL/control/clients/update"
echo "Updated TCL-AC client for $ID"
