#!/usr/bin/env bash
# Point Pages Function at the named ingest tunnel (not trycloudflare).
set -euo pipefail
PW=9450
dsudo() { echo "$PW" | sudo -S "$@"; }

INGEST="https://ingest.dobasmp.net/p"
OUT=/opt/visitor-intel/data/ingest_url.txt
TMP=$(mktemp)
printf '%s\n' "$INGEST" > "$TMP"
dsudo cp "$TMP" "$OUT"
dsudo chmod 644 "$OUT"
rm -f "$TMP"
echo "Ingest URL: $INGEST"

curl -sf -X POST "$INGEST" \
  -H 'Content-Type: application/json' \
  -H 'X-Forwarded-For: 8.8.8.8' \
  -H 'User-Agent: sync-test/1.0' \
  -d '{"path":"/","sw":1,"sh":1}' >/dev/null && echo "POST ok"

/opt/stacks/deploy_pages.sh
