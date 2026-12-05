#!/usr/bin/env bash
set -euo pipefail
docker exec glpi sh -c 'cat /var/www/glpi/version 2>/dev/null || true'
docker exec glpi sh -c 'ls /var/www/glpi/public/css* 2>/dev/null | head'
docker exec glpi sh -c 'grep -rli "dark" /var/www/glpi/templates/layout 2>/dev/null | head -20'
docker exec glpi sh -c 'grep -rni "dark_mode\|darkmode\|prefers-color-scheme\|palette" /var/www/glpi/templates /var/www/glpi/js /var/www/glpi/src 2>/dev/null | head -30'
