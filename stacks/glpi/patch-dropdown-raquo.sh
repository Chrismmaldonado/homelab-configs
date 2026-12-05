#!/usr/bin/env bash
# Re-run after GLPI image upgrades. Hides » prefix on root-level dropdown items
# (ITIL categories, etc.). Nested children (level > 1) still show the tree marker.
set -euo pipefail

patch_file() {
  local f="$1"
  if docker exec glpi test -f "$f"; then
    docker exec glpi sed -i \
      's/if (result\.level) {/if (result.level \&\& result.level > 1) {/g' \
      "$f" || true
    docker exec glpi sed -i \
      's/if(result\.level)/if(result.level\&\&result.level>1)/g' \
      "$f" || true
    docker exec glpi sed -i \
      's/if(e\.level)/if(e.level\&\&e.level>1)/g' \
      "$f" || true
    echo "patched $f"
  fi
}

patch_file /var/www/glpi/public/js/common.js
patch_file /var/www/glpi/public/js/common.min.js
echo "Hard-refresh the browser (Ctrl+F5)."
