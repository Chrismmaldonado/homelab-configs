#!/usr/bin/env bash
set -euo pipefail
cd /opt/visitor-intel
docker compose build
docker compose up -d
sleep 2
curl -sS -o /dev/null -m 5 -w "dash=%{http_code}\n" http://127.0.0.1:8787/dash
curl -sS -o /dev/null -m 5 -w "ingest=%{http_code}\n" -X POST http://127.0.0.1:8787/p \
  -H "Content-Type: application/json" \
  -d '{"site":"vexrack.com","path":"/pressure-test","ref":"agent"}'
echo DONE
