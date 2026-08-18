#!/bin/bash
set -euo pipefail
ENVF=/opt/stacks/mail-ingest/.env
STATE=/var/lib/mail-ingest/seen.ids
mkdir -p /var/lib/mail-ingest
touch "$STATE"
set -a; source "$ENVF"; set +a
curl -sS -H "Authorization: Bearer $RESEND_API_KEY" \
  https://api.resend.com/emails/receiving > /tmp/resend-recv.json
python3 <<'PY'
import json, pathlib, urllib.request
seen_path=pathlib.Path('/var/lib/mail-ingest/seen.ids')
seen=set(x for x in seen_path.read_text().splitlines() if x)
data=json.load(open('/tmp/resend-recv.json'))
tok=open('/opt/stacks/mail-ingest/.env').read().split('MAIL_INGEST_TOKEN=',1)[1].splitlines()[0]
new=[]
for item in data.get('data') or []:
  eid=item.get('id')
  if not eid or eid in seen: continue
  payload=json.dumps({"type":"email.received","data":{"email_id":eid,"to":item.get("to") or [],"received_for":item.get("to") or []}}).encode()
  req=urllib.request.Request('http://127.0.0.1:3025/resend', data=payload, headers={'Authorization':'Bearer '+tok,'Content-Type':'application/json'}, method='POST')
  try:
    with urllib.request.urlopen(req, timeout=60) as r:
      print(eid, r.status, r.read().decode())
      new.append(eid)
  except Exception as e:
    print(eid, 'FAIL', e)
if new:
  with seen_path.open('a') as f:
    for eid in new: f.write(eid+'\n')
PY