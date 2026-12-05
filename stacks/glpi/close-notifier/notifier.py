#!/usr/bin/env python3
"""Close-notifier: when a GLPI ticket first hits Solved (5) or Closed (6),
email the customer once from contact@ with a Google review link.

Email resolution (no portal account required):
1. Requester user email if present
2. Else first customer email found in ticket title/content/followups
"""
import json
import logging
import os
import re
import time
import base64
import urllib.request
import urllib.error

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("close-notifier")

GLPI = os.environ.get("GLPI_URL", "http://glpi").rstrip("/") + "/apirest.php"
APP = os.environ.get("GLPI_APP_TOKEN", "")
GU = os.environ.get("GLPI_USER", "")
GP = os.environ.get("GLPI_PASSWORD", "")
RESEND_KEY = os.environ.get("RESEND_API_KEY", "").strip()
STATE = "/data/state.json"
POLL = int(os.environ.get("POLL_SECONDS", "90"))
REVIEW_URL = "https://g.page/r/CcgcIh03OrieEBM/review"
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
        return {"emailed": {}, "seeded": False}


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
    if domain == "vexrack.com":
        return True
    return False


def strip_html(s):
    return re.sub(r"<[^>]+>", "", s or "").replace("&nbsp;", " ").strip()


def signature_html():
    # Match vexrack-site/worker.js signatureHtml (logo + teal rule + text).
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
    subject = "Your Vexrack ticket is closed"
    text = (
        "Hi %s,\n\n"
        "Your ticket #%s is closed.\n"
        "%s\n\n"
        "If you have a minute, a Google review helps other folks find local help:\n"
        "%s\n\n"
        "Thanks for trusting Vexrack.\n\n"
        "%s\n"
    ) % (first, ticket_id, title or "", REVIEW_URL, signature_text())
    html = (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.6;color:#222;max-width:560px">'
        '<p style="margin:0 0 14px">Hi %s,</p>'
        '<p style="margin:0 0 14px">Your ticket <strong>#%s</strong> is closed.</p>'
        '<p style="margin:0 0 14px;color:#555">%s</p>'
        '<p style="margin:0 0 14px">If you have a minute, a Google review helps other folks find local help:</p>'
        '<p style="margin:0 0 18px"><a href="%s" style="color:#0d9488">Leave a Google review</a></p>'
        '<p style="margin:0 0 6px">Thanks for trusting Vexrack.</p>'
        "%s"
        "</div>"
    ) % (
        _esc(first),
        _esc(str(ticket_id)),
        _esc(title or ""),
        REVIEW_URL,
        signature_html(),
    )
    return subject, text, html


def _esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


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
            "User-Agent": "Vexrack-CloseNotifier/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


def list_tickets(sess):
    # Prefer search for status solved/closed; fall back to range list
    out = []
    for status in (5, 6):
        path = (
            "/search/Ticket/?criteria[0][field]=12&criteria[0][searchtype]=equals"
            "&criteria[0][value]=%d&forcedisplay[0]=2&forcedisplay[1]=1"
            "&forcedisplay[2]=12&range=0-200" % status
        )
        try:
            data = api("GET", path, sess=sess)
        except Exception as e:
            log.warning("search status %s fail: %s", status, str(e)[:120])
            continue
        if isinstance(data, dict) and data.get("data"):
            for row in data["data"]:
                out.append(
                    {
                        "id": int(row.get("2")),
                        "name": row.get("1") or "",
                        "status": int(row.get("12") or status),
                    }
                )
    if out:
        return out
    # fallback
    raw = api("GET", "/Ticket?range=0-200&is_deleted=0", sess=sess)
    if isinstance(raw, list):
        for t in raw:
            if isinstance(t, dict) and int(t.get("status") or 0) >= 5:
                out.append(
                    {
                        "id": int(t["id"]),
                        "name": t.get("name") or "",
                        "status": int(t.get("status") or 0),
                    }
                )
    return out


def customer_emails_from_text(text):
    """Return customer emails found in free text, labeled Email: first."""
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
    # "Customer A - two PCs..." or "Lead: ... Customer B, ..."
    title = (title or "").strip()
    if title.lower().startswith("lead:"):
        title = title.split(":", 1)[1].strip()
    # take first capitalized token that looks like a name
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
    if not email:
        try:
            emails = api(
                "GET",
                "/UserEmail?searchText[users_id]=%s&range=0-20" % uid,
                sess=sess,
            )
            if isinstance(emails, list):
                for e in emails:
                    if isinstance(e, dict) and e.get("email"):
                        email = e["email"].strip().lower()
                        break
        except Exception:
            pass
    if email and is_internal_email(email):
        email = None
    return email or None, first or None


def ticket_blob(sess, tid, title=""):
    """Title + description + recent followups (for email scrape)."""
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
    """
    Pick send-to email + first name. Portal account optional.
    Prefer requester email; else scrape ticket text.
    """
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


def seed_if_needed(sess, st):
    if st.get("seeded"):
        return st
    tickets = list_tickets(sess)
    for t in tickets:
        tid = str(t["id"])
        if tid not in st["emailed"]:
            st["emailed"][tid] = {"ts": time.time(), "seed": True}
    st["seeded"] = True
    save_state(st)
    log.info("seeded %d already-closed tickets (no email sent)", len(tickets))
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
    st = seed_if_needed(sess, st)
    tickets = list_tickets(sess)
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
            log.info("ticket %s no customer email in requester or ticket text - skip", tid)
            st["emailed"][tid] = {"ts": time.time(), "skip": "no_email"}
            save_state(st)
            continue
        # Assign target onto the ticket as a private note (account not required).
        try:
            add_private_note(
                sess,
                tid,
                "Closeout review email target assigned: %s (source: %s)."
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
            add_private_note(sess, tid, "Closeout review email sent to %s." % email)
        except Exception as e:
            log.warning("ticket %s followup fail: %s", tid, str(e)[:100])
        log.info("ticket %s review email sent to %s (%s)", tid, email, source)


def main():
    log.info("close-notifier starting (poll=%ss)", POLL)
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
