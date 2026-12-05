#!/usr/bin/env python3
"""Pickup texter: polls GLPI for tickets in 'Ready for Pickup' category,
texts the requester via Google Voice (BrowserSender), records state."""
import json, logging, os, sys, time, base64, urllib.request, urllib.error

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("texter")

GLPI = os.environ.get("GLPI_URL", "http://glpi").rstrip("/") + "/apirest.php"
APP = os.environ.get("GLPI_APP_TOKEN", "")
GU = os.environ.get("GLPI_USER", "")
GP = os.environ.get("GLPI_PASSWORD", "")
CAT_NAME = "Ready for Pickup"
STATE = "/data/state.json"
SESSION_JSON = "/data/session.json"
POLL = 90

MSG = ("Hi {first}, this is Chris at Vexrack - your device is ready for pickup! "
       "Reply here or call to arrange a time. Thanks!")

def api(method, path, body=None, sess=None):
    h = {"App-Token": APP, "Content-Type": "application/json"}
    if sess: h["Session-Token"] = sess
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(GLPI + path, data=data, headers=h, method=method)
    return json.load(urllib.request.urlopen(r, timeout=20))

def login():
    h = {"App-Token": APP, "Authorization": "Basic " + base64.b64encode((GU + ":" + GP).encode()).decode()}
    r = urllib.request.Request(GLPI + "/initSession", headers=h)
    return json.load(urllib.request.urlopen(r, timeout=20))["session_token"]

def load_state():
    try: return json.load(open(STATE))
    except Exception: return {"texted": {}, "catid": None}

def save_state(st):
    json.dump(st, open(STATE, "w"))

def norm_phone(p):
    d = "".join(c for c in (p or "") if c.isdigit())
    if len(d) == 10: return "+1" + d
    if len(d) == 11 and d.startswith("1"): return "+" + d
    return None

def main():
    log.info("texter starting")
    while not os.path.exists(SESSION_JSON):
        log.info("waiting for session.json")
        time.sleep(15)
    sys.path.insert(0, "/app/gvlib")
    from googlevoice.browser import BrowserSender  # noqa
    while True:
        try:
            cycle()
        except Exception as e:
            log.warning("cycle error: %s", str(e)[:160])
        time.sleep(POLL)

def cycle():
    st = load_state()
    sess = login()
    # find category id once
    if not st.get("catid"):
        cats = api("GET", "/ITILCategory?range=0-200", sess=sess)
        for c in cats:
            if isinstance(c, dict) and c.get("name") == CAT_NAME:
                st["catid"] = c["id"]; save_state(st); break
        if not st.get("catid"):
            log.warning("category '%s' not found", CAT_NAME); return
    # tickets in category
    try:
        tickets = api("GET", "/Ticket?range=0-100&is_deleted=0", sess=sess)
    except Exception as e:
        log.warning("ticket list fail: %s", str(e)[:100]); return
    for t in tickets:
        if not isinstance(t, dict): continue
        if t.get("itilcategories_id") != st["catid"]: continue
        if t.get("status", 0) >= 5: continue  # solved/closed
        tid = str(t.get("id"))
        if tid in st["texted"]: continue
        # requester
        try:
            links = api("GET", "/Ticket/%s/Ticket_User" % tid, sess=sess)
            uid = None
            for l in links:
                if isinstance(l, dict) and l.get("type") == 1:
                    uid = l.get("users_id"); break
            if not uid: log.info("ticket %s no requester", tid); continue
            user = api("GET", "/User/%s" % uid, sess=sess)
            phone = norm_phone(user.get("phone") or user.get("mobile"))
            first = (user.get("firstname") or "there").strip() or "there"
            if not phone:
                log.info("ticket %s user %s no phone", tid, uid); continue
        except Exception as e:
            log.warning("ticket %s lookup fail: %s", tid, str(e)[:100]); continue
        log.info("ticket %s -> texting %s", tid, phone)
        ok = send_text(phone, MSG.format(first=first))
        if ok:
            st["texted"][tid] = time.time(); save_state(st)
            try:
                api("POST", "/ITILFollowup", {"input": {"itemtype": "Ticket", "items_id": int(tid),
                    "content": "Pickup notification texted to customer.", "is_private": 1}}, sess=sess)
            except Exception: pass
            log.info("ticket %s texted ok", tid)
        else:
            log.warning("ticket %s send failed, retry next cycle", tid)


def try_soft_relogin():
    """Best-effort click-through: if Google shows the account chooser (soft logout),
    click the account tile. Hard sign-outs (password+2FA) cannot be automated."""
    try:
        import asyncio, nodriver as uc
        async def go():
            b = await uc.start(headless=False, user_data_dir="/data/gvprofile",
                               browser_args=["--no-sandbox", "--no-first-run", "--window-size=1280,860"])
            tab = await b.get("https://voice.google.com/u/0/messages")
            await asyncio.sleep(8)
            clicked = await tab.evaluate("""
              (function(){
                function deep(sel, root, acc){root=root||document;acc=acc||[];
                  root.querySelectorAll(sel).forEach(e=>acc.push(e));
                  root.querySelectorAll('*').forEach(e=>{if(e.shadowRoot)deep(sel,e.shadowRoot,acc)});return acc}
                const tiles = deep('[data-email], li[role=link], div[role=link]');
                for (const t of tiles) { if (t.offsetParent) { t.click(); return 'clicked'; } }
                return 'no-tiles';
              })()
            """, await_promise=False)
            await asyncio.sleep(8)
            signedin = await tab.evaluate(
              "!!document.querySelector('[aria-label='Send new message']') || document.body.innerText.length > 2000",
              await_promise=False)
            try: b.stop()
            except Exception: pass
            return bool(signedin)
        return asyncio.run(go())
    except Exception as e:
        log.warning("soft-relogin err: %s", str(e)[:120])
        return False

def alert_auth_broken(sess):
    st = load_state()
    if time.time() - st.get("last_alert", 0) < 86400:
        return
    try:
        api("POST", "/Ticket", {"input": {
            "name": "PICKUP TEXTER: Google re-login needed",
            "content": "The pickup texter cannot sign into Google Voice. Open http://192.168.1.213:7900 in a browser, connect, and sign into voice.google.com. Texts resume automatically after. (This ticket auto-generated.)",
            "itilcategories_id": 0, "urgency": 4}}, sess=sess)
        st["last_alert"] = time.time(); save_state(st)
        log.info("alert ticket created")
        rk = os.environ.get("RESEND_API_KEY", "")
        if rk:
            try:
                em = json.dumps({
                    "from": "Vexrack Systems <noreply@vexrack.com>",
                    "to": ["contact@vexrack.com"],
                    "subject": "ACTION NEEDED: pickup texter Google re-login",
                    "text": "The pickup texting system lost its Google Voice sign-in and could not recover it automatically. Fix (2 minutes): open http://192.168.1.213:7900, connect, sign into voice.google.com, tell Devin or just close the browser tab - texts resume automatically. Until then, pickup texts are queuing, not lost."}).encode()
                req = urllib.request.Request("https://api.resend.com/emails", data=em,
                    headers={"Authorization": "Bearer " + rk, "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"})
                urllib.request.urlopen(req, timeout=15)
                log.info("alert email sent")
            except Exception as e:
                log.warning("alert email fail: %s", str(e)[:100])
    except Exception as e:
        log.warning("alert fail: %s", str(e)[:100])

_sender = None
def send_text(phone, text, _retried=False):
    global _sender
    try:
        from googlevoice.browser import BrowserSender
        if _sender is None:
            _sender = BrowserSender("/data/gvprofile", session_path=SESSION_JSON)
            _sender.__enter__()
        _sender.send_sms(phone, text)
        return True
    except Exception as e:
        log.warning("sms fail: %s", str(e)[:160])
        try:
            if _sender: _sender.__exit__(None, None, None)
        except Exception: pass
        _sender = None
        if _retried:
            try:
                alert_auth_broken(login())
            except Exception: pass
            return False
        log.info("attempting soft relogin")
        try:
            if try_soft_relogin():
                log.info("soft relogin ok - retrying send once")
                return send_text(phone, text, _retried=True)
        except Exception: pass
        try:
            alert_auth_broken(login())
        except Exception: pass
        return False

if __name__ == "__main__":
    main()
