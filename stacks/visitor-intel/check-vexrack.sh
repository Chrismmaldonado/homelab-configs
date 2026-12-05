#!/usr/bin/env bash
set -euo pipefail
docker exec visitor-intel python - <<'PY'
import sqlite3
db = sqlite3.connect("/data/visits.db")
print("cols", [r[1] for r in db.execute("PRAGMA table_info(visits)")])
print("by site:")
for r in db.execute("SELECT COALESCE(NULLIF(site,''),'unknown'), COUNT(*) FROM visits GROUP BY 1"):
    print(r)
print("latest 8:")
for r in db.execute("SELECT id, site, page_path, ip, ts FROM visits ORDER BY id DESC LIMIT 8"):
    print(r)
PY
