#!/usr/bin/env python3
from pathlib import Path

p = Path("/opt/stacks/homeassistant/config/custom_components/toyota_na/patch_auth.py")
t = p.read_text()
if "Accept-Language" in t:
    print("already patched")
    raise SystemExit(0)
old = 'headers = {"Accept-API-Version": "resource=2.1, protocol=1.0"}'
new = (
    "headers = {\n"
    '            "Accept-API-Version": "resource=2.1, protocol=1.0",\n'
    '            "Accept-Language": "en-us",\n'
    "        }"
)
if old not in t:
    print("WARN: pattern not found")
    raise SystemExit(1)
p.write_text(t.replace(old, new, 1))
print("patched Accept-Language")
