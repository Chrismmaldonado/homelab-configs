#!/usr/bin/env bash
set -euo pipefail

# Default new tickets to Low urgency/impact/priority (2 / 2 / matrix=2)
# instead of Medium (3).

f=/var/www/glpi/src/Ticket.php
docker exec glpi cp -a "$f" "${f}.bak-defaults" 2>/dev/null || true

docker exec glpi sed -i \
  "s/'urgency'                   => Urgency::MEDIUM->value,/'urgency'                   => Urgency::LOW->value,/g" \
  "$f"
docker exec glpi sed -i \
  "s/'impact'                    => 3,/'impact'                    => 2,/g" \
  "$f"
docker exec glpi sed -i \
  "s/'priority'                  => self::computePriority(3, 3),/'priority'                  => self::computePriority(2, 2),/g" \
  "$f"

echo "=== verify patched lines ==="
docker exec glpi sed -n '3470,3480p' "$f"

# Clear PHP opcache if present
docker exec glpi sh -c 'kill -USR2 1 2>/dev/null || true'
docker restart glpi >/dev/null
for i in $(seq 1 20); do
  code=$(curl -sS -o /dev/null -m 3 -w "%{http_code}" http://127.0.0.1:3040/ || true)
  if [ "$code" = "200" ]; then echo "glpi up"; break; fi
  sleep 2
done
echo DONE
