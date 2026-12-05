#!/usr/bin/env bash
set -euo pipefail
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
docker restart adguard
grep -n "glpi.chrismaldonado.net" /opt/stacks/adguard/conf/AdGuardHome.yaml | head -5
echo DONE
