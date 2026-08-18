#!/bin/bash
set -e
echo "=== agents ==="
docker exec single-node-wazuh.manager-1 /var/ossec/bin/agent_control -l 2>/dev/null | head -50
echo "=== alert files ==="
docker exec single-node-wazuh.manager-1 ls -la /var/ossec/logs/alerts/alerts.json /var/ossec/logs/alerts/alerts.log 2>&1 | head -20
echo "=== analyze recent alerts.json (last ~2MB) ==="
docker exec single-node-wazuh.manager-1 sh -c 'tail -c 2000000 /var/ossec/logs/alerts/alerts.json' > /tmp/wazuh-alerts-sample.ndjson
python3 <<'PY'
import json
from collections import Counter
c_level=Counter(); c_rule=Counter(); highs=Counter(); groups=Counter()
path="/tmp/wazuh-alerts-sample.ndjson"
n=0
with open(path,"r",errors="replace") as f:
  for line in f:
    line=line.strip()
    if not line: continue
    try: o=json.loads(line)
    except: continue
    n+=1
    r=o.get("rule",{})
    lvl=r.get("level")
    rid=str(r.get("id"))
    desc=(r.get("description") or "")[:100]
    c_level[lvl]+=1
    key=f"{rid}|L{lvl}|{desc}"
    c_rule[key]+=1
    for g in (r.get("groups") or []):
      groups[g]+=1
    if isinstance(lvl,int) and lvl>=12:
      agent=(o.get("agent") or {}).get("name","?")
      highs[f"{key} | agent={agent}"]+=1
print("parsed", n)
print("LEVELS", dict(sorted((k or -1,v) for k,v in c_level.items())))
print("TOP25 RULES")
for k,v in c_rule.most_common(25):
  print(f"{v:6d}  {k}")
print("TOP GROUPS")
for k,v in groups.most_common(20):
  print(f"{v:6d}  {k}")
print("L12+ BREAKDOWN")
for k,v in highs.most_common(25):
  print(f"{v:6d}  {k}")
PY
