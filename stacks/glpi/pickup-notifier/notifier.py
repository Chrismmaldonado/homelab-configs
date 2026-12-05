#!/usr/bin/env python3
"""Pickup-notifier: when a GLPI ticket is in Ready for Pickup, email the
customer once from contact@. Replaces the old Google Voice pickup-texter.

Email resolution (no portal account required):
1. Requester user email if present
2. Else first customer email found in ticket title/content/followups
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pickup-notifier")

GLPI = os.environ.get("GLPI_URL", "http://glpi").rstrip("/") + "/apirest.php"
APP = os.environ.get("GLPI_APP_TOKEN", "")
GU = os.environ.get("GLPI_USER", "")
GP = os.environ.get("GLPI_PASSWORD", "")
RESEND_KEY = os.environ.get("RESEND_API_KEY", "").strip()
STATE = "/data/state.json"
POLL = int(os.environ.get("POLL_SECONDS", "90"))
CAT_NAME = "Ready for Pickup"
FROM = "Vexrack IT <contact@vexrack.com>"
LOGO = "https://vexrack.com/assets/vexrack-logo-square.jpg"
EMAIL_RE = re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I)
LABELED_EMAIL_RE = re.compile(
    r"(?:e-?mail|email address)\s*[:=]\s*(" + EMAIL_RE.pattern + r")",
    re.I,
)
FIRST_NAME_RE = re.compile(
    r"(?:^|\n)\s*(?:name|customer|contact)\s*[:=]\s*([A-Za-z][A-Za-z\-']+)",
    re.I,
)


def api(method, path, body=None, sess=None):
    h = {"App-Token": APP, "Content-Type": "application/json"}
    if sess:
        h["Session-Token"] = sess
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(GLPI + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        raise RuntimeError("%s %s -> %s %s" % (method, path, e.code, raw[:200]))


def login():
    h = {
        "App-Token": APP,
        "Authorization": "Basic "
        + base64.b64encode((GU + ":" + GP).encode()).decode(),
    }
    r = urllib.request.Request(GLPI + "/initSession", headers=h)
    return json.load(urllib.request.urlopen(r, timeout=20))["session_token"]


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"emailed": {}, "seeded": False, "catid": None}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.replace(tmp, STATE)


def is_internal_email(email):
    e = (email or "").strip().lower()
    if not e or "@" not in e:
        return True
    domain = e.split("@", 1)[1]
    return domain == "vexrack.com"


def strip_html(s):
    return re.sub(r"<[^>]+>", "", s or "").replace("&nbsp;", " ").strip()


def _esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def signature_html():
    return (
        '<table cellpadding="0" cellspacing="0" border="0" style="margin-top:28px"><tr>'
        '<td style="vertical-align:middle;padding-right:14px">'
        '<img src="%s" width="72" height="72" alt="Vexrack IT" '
        'style="display:block;border-radius:10px">'
        "</td>"
        '<td style="vertical-align:middle;font-family:Arial,Helvetica,sans-serif;'
        "font-size:13px;line-height:1.55;color:#3a3a3a;"
        'border-left:3px solid #14b8a6;padding-left:14px">'
        '<span style="font-size:15px;font-weight:bold;color:#111">Chris Maldonado</span><br>'
        "Owner and Lead Technician, Vexrack IT<br>"
        '<a href="tel:+15153296694" style="color:#0d9488;text-decoration:none">515-329-6694</a>'
        ' &nbsp;|&nbsp; <a href="https://vexrack.com" style="color:#0d9488;text-decoration:none">vexrack.com</a><br>'
        '<span style="color:#777">Service hours: Saturday - Monday, 9 AM - 6 PM</span><br>'
        '<span style="color:#777">Radcliffe, Iowa - serving Hardin County and nearby towns</span>'
        "</td></tr></table>"
    ) % LOGO


def signature_text():
    return (
        "Chris Maldonado\n"
        "Owner and Lead Technician, Vexrack IT\n"
        "515-329-6694 | vexrack.com\n"
        "Service hours: Saturday - Monday, 9 AM - 6 PM\n"
        "Radcliffe, Iowa - serving Hardin County and nearby towns"
    )


def build_email(first, ticket_id, title):
    first = (first or "there").strip() or "there"
    subject = "Your device is ready for pickup"
    text = (
        "Hi %s,\n\n"
        "Your device is ready for pickup.\n\n"
        "Ticket #%s\n"
        "%s\n\n"
        "Reply to this email or call 515-329-6694 to set a time.\n\n"
        "Thanks,\n\n"
        "%s\n"
    ) % (first, ticket_id, title or "", signature_text())
    html = (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.6;color:#222;max-width:560px">'
        '<p style="margin:0 0 14px">Hi %s,</p>'
        '<p style="margin:0 0 14px">Your device is ready for pickup.</p>'
        '<p style="margin:0 0 6px">Ticket <strong>#%s</strong></p>'
        '<p style="margin:0 0 14px;color:#555">%s</p>'
        '<p style="margin:0 0 18px">Reply to this email or call '
        '<a href="tel:+15153296694" style="color:#0d9488;text-decoration:none">515-329-6694</a> '
        "to set a time.</p>"
        '<p style="margin:0 0 6px">Thanks,</p>'
        "%s"
        "</div>"
    ) % (
        _esc(first),
        _esc(str(ticket_id)),
        _esc(title or ""),
        signature_html(),
    )
    return subject, text, html


def send_resend(to_email, subject, text, html):
    if not RESEND_KEY:
        raise RuntimeError("RESEND_API_KEY not configured")
    payload = json.dumps(
        {
            "from": FROM,
            "to": [to_email],
            "reply_to": "contact@vexrack.com",
            "subject": subject,
            "text": text,
            "html": html,
        }
    ).encode()
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        headers={
            "Authorization": "Bearer " + RESEND_KEY,
            "Content-Type": "application/json",
            "User-Agent": "Vexrack-PickupNotifier/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


def resolve_catid(sess, st):
    if st.get("catid"):
        return st
    cats = api("GET", "/ITILCategory?range=0-200", sess=sess) or []
    if isinstance(cats, list):
        for c in cats:
            if isinstance(c, dict) and c.get("name") == CAT_NAME:
                st["catid"] = int(c["id"])
                save_state(st)
                log.info("Ready for Pickup category id=%s", st["catid"])
                break
    if not st.get("catid"):
        log.warning("category '%s' not found", CAT_NAME)
    return st


def list_pickup_tickets(sess, catid):
    out = []
    raw = api("GET", "/Ticket?range=0-200&is_deleted=0", sess=sess) or []
    if isinstance(raw, list):
        for t in raw:
            if not isinstance(t, dict):
                continue
            if int(t.get("itilcategories_id") or 0) != int(catid):
                continue
            if int(t.get("status") or 0) >= 5:
                continue
            out.append(
                {
                    "id": int(t["id"]),
                    "name": t.get("name") or "",
                    "status": int(t.get("status") or 0),
                }
            )
    return out


def customer_emails_from_text(text):
    plain = strip_html(text or "")
    found = []
    for m in LABELED_EMAIL_RE.finditer(plain):
        e = m.group(1).strip().lower()
        if e and not is_internal_email(e) and e not in found:
            found.append(e)
    for m in EMAIL_RE.finditer(plain):
        e = m.group(0).strip().lower()
        if e and not is_internal_email(e) and e not in found:
            found.append(e)
    return found


def first_name_from_text(title, content):
    plain = strip_html((content or "") + "\n" + (title or ""))
    m = FIRST_NAME_RE.search(plain)
    if m:
        return m.group(1).strip()
    title = (title or "").strip()
    if title.lower().startswith("lead:"):
        title = title.split(":", 1)[1].strip()
    for part in re.split(r"[\s,\-/]+", title):
        if re.fullmatch(r"[A-Za-z][A-Za-z\-']{1,30}", part or ""):
            low = part.lower()
            if low in ("lead", "the", "a", "an", "for", "from", "new", "pc", "pcs"):
                continue
            return part
    return None


def requester_email_and_name(sess, tid):
    links = api("GET", "/Ticket/%s/Ticket_User" % tid, sess=sess)
    uid = None
    if isinstance(links, list):
        for l in links:
            if isinstance(l, dict) and int(l.get("type") or 0) == 1:
                uid = l.get("users_id")
                break
    if not uid:
        return None, None
    user = api("GET", "/User/%s" % uid, sess=sess) or {}
    first = (user.get("firstname") or "").strip()
    email = (user.get("email") or "").strip().lower()
    if not email:
        try:
            emails = api("GET", "/User/%s/UserEmail" % uid, sess=sess)
            if isinstance(emails, list):
                for e in emails:
                    if isinstance(e, dict) and e.get("email"):
                        if e.get("is_default"):
                            email = e["email"].strip().lower()
                            break
                        if not email:
                            email = e["email"].strip().lower()
        except Exception:
            pass
    if email and is_internal_email(email):
        email = None
    return email or None, first or None


def ticket_blob(sess, tid, title=""):
    parts = [title or ""]
    try:
        t = api("GET", "/Ticket/%s" % tid, sess=sess) or {}
        parts.append(t.get("name") or "")
        parts.append(strip_html(t.get("content") or ""))
    except Exception as e:
        log.warning("ticket %s fetch fail: %s", tid, str(e)[:100])
    try:
        fups = api("GET", "/Ticket/%s/ITILFollowup/?range=0-30" % tid, sess=sess)
        if isinstance(fups, list):
            for f in fups:
                if isinstance(f, dict):
                    parts.append(strip_html(f.get("content") or ""))
    except Exception:
        pass
    return "\n".join(p for p in parts if p)


def resolve_target(sess, tid, title=""):
    source = None
    email, first = None, None
    try:
        email, first = requester_email_and_name(sess, tid)
        if email:
            source = "requester"
    except Exception as e:
        log.warning("ticket %s requester lookup fail: %s", tid, str(e)[:120])

    blob = ticket_blob(sess, tid, title)
    if not email:
        scraped = customer_emails_from_text(blob)
        if scraped:
            email = scraped[0]
            source = "ticket_text"
    if not first:
        first = first_name_from_text(title, blob)
    return email, first, source


def seed_if_needed(sess, st, tickets):
    if st.get("seeded"):
        return st
    for t in tickets:
        tid = str(t["id"])
        if tid not in st["emailed"]:
            st["emailed"][tid] = {"ts": time.time(), "seed": True}
    st["seeded"] = True
    save_state(st)
    log.info("seeded %d already-ready tickets (no email sent)", len(tickets))
    return st


def add_private_note(sess, tid, content):
    api(
        "POST",
        "/ITILFollowup",
        {
            "input": {
                "itemtype": "Ticket",
                "items_id": int(tid),
                "content": content,
                "is_private": 1,
            }
        },
        sess=sess,
    )


def cycle():
    st = load_state()
    sess = login()
    st = resolve_catid(sess, st)
    if not st.get("catid"):
        return
    tickets = list_pickup_tickets(sess, st["catid"])
    st = seed_if_needed(sess, st, tickets)
    for t in tickets:
        tid = str(t["id"])
        if tid in st["emailed"]:
            continue
        title = t.get("name") or ""
        try:
            email, first, source = resolve_target(sess, tid, title)
        except Exception as e:
            log.warning("ticket %s resolve fail: %s", tid, str(e)[:120])
            continue
        if not email:
            log.info(
                "ticket %s no customer email in requester or ticket text - skip", tid
            )
            st["emailed"][tid] = {"ts": time.time(), "skip": "no_email"}
            save_state(st)
            try:
                add_private_note(
                    sess,
                    tid,
                    "Pickup ready email skipped: no customer email on requester or in ticket text. Add Email: name@example.com and clear state, or email them manually.",
                )
            except Exception:
                pass
            continue

        try:
            add_private_note(
                sess,
                tid,
                "Pickup ready email target assigned: %s (source: %s)."
                % (email, source or "unknown"),
            )
        except Exception as e:
            log.warning("ticket %s assign-note fail: %s", tid, str(e)[:100])

        subject, text, html = build_email(first, tid, title)
        try:
            send_resend(email, subject, text, html)
        except Exception as e:
            log.warning("ticket %s email fail: %s", tid, str(e)[:160])
            continue
        st["emailed"][tid] = {
            "ts": time.time(),
            "email": email,
            "source": source,
        }
        save_state(st)
        try:
            add_private_note(sess, tid, "Pickup ready email sent to %s." % email)
        except Exception as e:
            log.warning("ticket %s followup fail: %s", tid, str(e)[:100])
        log.info("ticket %s pickup email sent to %s (%s)", tid, email, source)


def main():
    log.info("pickup-notifier starting (poll=%ss)", POLL)
    if not RESEND_KEY:
        log.error("RESEND_API_KEY missing")
    while True:
        try:
            cycle()
        except Exception as e:
            log.warning("cycle error: %s", str(e)[:160])
        time.sleep(POLL)


if __name__ == "__main__":
    main()
