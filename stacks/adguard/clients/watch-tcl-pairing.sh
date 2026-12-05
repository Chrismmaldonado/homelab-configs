#!/usr/bin/env bash
# Pre-armed AdGuard watch for short CF windows (3-4s).
# sudo COUNTDOWN=3 WINDOW_SEC=45 bash watch-tcl-pairing.sh [phone_ips...]
set -euo pipefail
LOG=/opt/stacks/adguard/work/data/querylog.json
WINDOW_SEC="${WINDOW_SEC:-45}"
COUNTDOWN="${COUNTDOWN:-3}"
OUT=/tmp/tcl-pairing-capture.jsonl
SUMMARY=/tmp/tcl-pairing-summary.txt

mapfile -t DISCOVERED < <(python3 - <<'PY'
import json
ips=set()
path="/opt/stacks/adguard/work/data/querylog.json"
with open(path,"rb") as f:
    f.seek(0,2); n=f.tell(); f.seek(max(0,n-20_000_000)); f.readline()
    for line in f:
        try: o=json.loads(line)
        except: continue
        qh=(o.get("QH") or "").lower()
        if any(x in qh for x in ("tcl","tuya","smartlife","tuyacn","emqx","iot-api","iot-emqx","tcljd")):
            ip=o.get("IP") or ""
            if ip.startswith("192.168."): ips.add(ip)
print("\n".join(sorted(ips)))
PY
)
WATCH_IPS=()
for ip in "${DISCOVERED[@]}" "$@"; do [[ -n "${ip:-}" ]] && WATCH_IPS+=("$ip"); done
mapfile -t WATCH_IPS < <(printf '%s\n' "${WATCH_IPS[@]}" | sort -u)
FILTER_MAP=$(python3 - <<'PY'
import yaml
d=yaml.safe_load(open("/opt/stacks/adguard/conf/AdGuardHome.yaml"))
for f in d.get("filters") or []:
    print(f"{f.get('id')}={f.get('name') or f.get('url')}")
PY
)
echo "=== PRE-ARMED for short CF window ==="
echo "Phone/TCL IPs: ${WATCH_IPS[*]:-none}"
echo "When capture starts: IMMEDIATELY press ECO 6x, then pair in app within 3-4s"
echo "Filter map loaded (${#FILTER_MAP} chars)"
for i in $(seq "$COUNTDOWN" -1 1); do echo "Armed in ${i}..."; sleep 1; done
echo
echo "######## CF NOW — ECO x6 IMMEDIATELY ########"
START_ISO=$(date -u +%Y-%m-%dT%H:%M:%SZ)
: > "$OUT"
export LOG OUT START_ISO WINDOW_SEC
export WATCH_IPS_CSV=$(IFS=,; echo "${WATCH_IPS[*]}")
export FILTER_MAP
python3 <<'PY'
import json, os, time
from datetime import datetime
from collections import defaultdict
log_path, out_path = os.environ["LOG"], os.environ["OUT"]
start_ts = datetime.fromisoformat(os.environ["START_ISO"].replace("Z","+00:00")).timestamp()
window = int(os.environ["WINDOW_SEC"])
watch_ips = set(x for x in os.environ.get("WATCH_IPS_CSV","").split(",") if x)
filter_map = {}
for line in os.environ.get("FILTER_MAP","").splitlines():
    if "=" in line:
        k,v = line.split("=",1); filter_map[k.strip()] = v.strip()
iot_keys = ("tcl","tuya","tuyacn","smartlife","emqx","iot-","tcljd","aircon","mqtt")
with open(log_path,"rb") as f:
    f.seek(0,2); pos=f.tell()
deadline = time.time() + window + 2
buf=b""; captured=[]
# also track brand-new IPs that appear during window (possible AC)
baseline_ips = set(watch_ips)
new_ips=set()
def interesting(o):
    ip = o.get("IP") or ""
    qh = (o.get("QH") or "").lower()
    r = o.get("Result") or {}
    if ip in watch_ips:
        return True
    if any(k in qh for k in iot_keys):
        return True
    # any blocked query from a previously unseen LAN IP during window = possible AC
    if ip.startswith("192.168.") and ip not in baseline_ips:
        if r.get("IsFiltered") or any(k in qh for k in iot_keys) or qh.endswith(".local") or "ntp" in qh or "pool.ntp" in qh or "cloud" in qh:
            new_ips.add(ip)
            return True
        # capture first few queries from brand new IPs
        new_ips.add(ip)
        return True
    return False
while time.time() < deadline:
    with open(log_path,"rb") as f:
        f.seek(pos); chunk=f.read(); pos=f.tell()
    if chunk:
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line=line.strip()
            if not line.startswith(b"{"): continue
            try: o=json.loads(line)
            except: continue
            t=o.get("T")
            try:
                if t and datetime.fromisoformat(t.replace("Z","+00:00")).timestamp() < start_ts - 1:
                    continue
            except: pass
            if not interesting(o): continue
            captured.append(o)
            open(out_path,"a").write(json.dumps(o)+"\n")
            r=o.get("Result") or {}
            blocked=bool(r.get("IsFiltered"))
            rules=r.get("Rules") or []
            lists=[filter_map.get(str(x.get("FilterListID")), str(x.get("FilterListID"))) for x in rules]
            texts=[x.get("Text") or "" for x in rules]
            print(f"{o.get('T')} | {o.get('IP')} | {o.get('QH')} | {'BLOCKED' if blocked else 'allowed'} | lists={';'.join(lists)} | {';'.join(texts)}", flush=True)
    else:
        time.sleep(0.05)  # tighter poll for 3-4s CF window
by_ip=defaultdict(list); iot_ips=set()
for o in captured:
    ip=o.get("IP") or "?"; by_ip[ip].append(o)
    qh=(o.get("QH") or "").lower()
    if any(k in qh for k in iot_keys): iot_ips.add(ip)
blocked=[o for o in captured if (o.get("Result") or {}).get("IsFiltered")]
print("\n===== SUMMARY =====", flush=True)
print(f"Captured: {len(captured)} | IPs: {', '.join(sorted(by_ip)) or 'NONE'} | new_ips: {', '.join(sorted(new_ips)) or 'NONE'} | iot_ips: {', '.join(sorted(iot_ips)) or 'NONE'} | blocked: {len(blocked)}", flush=True)
if not captured:
    verdict="FAIL_NO_TRAFFIC: nothing in window — CF may have died before DHCP/DNS, or phone/AC not on AdGuard path"
elif new_ips and not iot_ips and not blocked:
    verdict=f"AC_MAYBE_ASSOCIATED: new LAN IPs {sorted(new_ips)} saw DNS but no TCL cloud yet — CF dropped before cloud step"
elif blocked:
    detail=[]
    for o in blocked:
        r=o.get("Result") or {}
        lists=[filter_map.get(str(x.get("FilterListID")), str(x.get("FilterListID"))) for x in (r.get("Rules") or [])]
        detail.append(f"{o.get('IP')} {o.get('QH')} via {','.join(lists) or '?'}")
    verdict="FAIL_DNS_BLOCK: " + " || ".join(detail[:30])
elif iot_ips:
    verdict="PASS_NOT_DNS: TCL/IoT DNS seen, nothing blocked — not an AdGuard filter issue"
else:
    verdict="INCONCLUSIVE: phone DNS only, no new AC IP / no TCL domains — CF likely never got WiFi association"
print("VERDICT:", verdict, flush=True)
open("/tmp/tcl-pairing-summary.txt","w").write(verdict+"\n"+f"events={len(captured)} new={list(new_ips)} iot={list(iot_ips)} blocked={len(blocked)}\n")
print("Wrote", out_path, "and /tmp/tcl-pairing-summary.txt", flush=True)
PY