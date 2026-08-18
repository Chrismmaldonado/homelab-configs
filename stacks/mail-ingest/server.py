#!/usr/bin/env python3
"""Accept inbound webhooks and inject into local Stalwart via SMTP."""

from __future__ import annotations

import base64
import email.utils
import hashlib
import hmac
import json
import os
import smtplib
import time
import urllib.request
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


BIND = os.environ.get("INGEST_BIND", "127.0.0.1")
PORT = int(os.environ.get("INGEST_PORT", "3025"))
SMTP_HOST = os.environ.get("SMTP_HOST", "127.0.0.1")
# Authenticated submission (587) skips SPF/spam on reinject; port 25 caused SPF_FAIL→Junk.
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()
DEFAULT_RCPT = os.environ.get("DEFAULT_RCPT", "chris@dobasmp.net")
TOKEN = os.environ.get("MAIL_INGEST_TOKEN", "").strip()
ALLOWED_DOMAIN = os.environ.get("ALLOWED_RCPT_DOMAIN", "dobasmp.net").lower()
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
RESEND_WEBHOOK_SECRET = os.environ.get("RESEND_WEBHOOK_SECRET", "").strip()


def authorized(handler: BaseHTTPRequestHandler) -> bool:
    if not TOKEN:
        return False
    auth = handler.headers.get("Authorization", "")
    if auth == f"Bearer {TOKEN}":
        return True
    return handler.headers.get("X-Mail-Ingest-Token", "") == TOKEN


def pick_rcpt(envelope_to: str | None, raw: bytes) -> str:
    if envelope_to:
        addr = envelope_to.strip().lower()
        if addr.endswith(f"@{ALLOWED_DOMAIN}"):
            local = addr.split("@", 1)[0]
            if local == "chris" or local.startswith("chris+"):
                return DEFAULT_RCPT
            if local in ("admin", "postmaster", "abuse"):
                return f"{local}@{ALLOWED_DOMAIN}"
            return DEFAULT_RCPT
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        tos = msg.get_all("To", [])
        addrs = email.utils.getaddresses(tos)
        for _, addr in addrs:
            if addr and addr.lower().endswith(f"@{ALLOWED_DOMAIN}"):
                return DEFAULT_RCPT
    except Exception:
        pass
    return DEFAULT_RCPT


def deliver(raw: bytes, mail_from: str, rcpt_to: str) -> None:
    if not mail_from:
        mail_from = "mailer-daemon@dobasmp.net"
    import ssl

    # Authenticated submission forbids forging envelope-from. Keep the original
    # From: header in the message; use our mailbox only for the SMTP envelope.
    envelope_from = SMTP_USER if SMTP_USER else mail_from

    # Local Stalwart cert is for mail.dobasmp.net, not 127.0.0.1
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.ehlo_or_helo_if_needed()
        if SMTP_PORT == 587 or (SMTP_USER and SMTP_PORT not in (25, 465)):
            smtp.starttls(context=ctx)
            smtp.ehlo_or_helo_if_needed()
        if SMTP_USER and SMTP_PASS:
            smtp.login(SMTP_USER, SMTP_PASS)
        smtp.sendmail(envelope_from, [rcpt_to], raw)


def verify_resend_signature(payload: bytes, headers: dict) -> bool:
    """Svix-style verification used by Resend webhooks."""
    if not RESEND_WEBHOOK_SECRET:
        return False
    msg_id = headers.get("Svix-Id") or headers.get("svix-id") or ""
    ts = headers.get("Svix-Timestamp") or headers.get("svix-timestamp") or ""
    sig = headers.get("Svix-Signature") or headers.get("svix-signature") or ""
    if not (msg_id and ts and sig):
        return False
    try:
        if abs(time.time() - int(ts)) > 300:
            return False
    except ValueError:
        return False
    secret = RESEND_WEBHOOK_SECRET
    if secret.startswith("whsec_"):
        key = base64.b64decode(secret[len("whsec_") :])
    else:
        key = secret.encode()
    to_sign = f"{msg_id}.{ts}.{payload.decode('utf-8')}".encode()
    expected = base64.b64encode(hmac.new(key, to_sign, hashlib.sha256).digest()).decode()
    parts = []
    for item in sig.split(" "):
        if "," in item:
            parts.append(item.split(",", 1)[-1])
        elif item.startswith("v1,"):
            parts.append(item[3:])
        elif item.startswith("v1="):
            parts.append(item[3:])
        else:
            parts.append(item)
    return any(hmac.compare_digest(expected, p) for p in parts if p)


def resend_get_email(email_id: str) -> dict:
    """Fetch via curl — urllib from this container gets 403 from Resend."""
    import subprocess

    proc = subprocess.run(
        [
            "curl",
            "-sS",
            "-f",
            "-H",
            f"Authorization: Bearer {RESEND_API_KEY}",
            f"https://api.resend.com/emails/receiving/{email_id}",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"resend curl failed: {proc.stderr or proc.stdout}")
    return json.loads(proc.stdout)


def http_get_bytes(url: str) -> bytes:
    import subprocess

    proc = subprocess.run(
        ["curl", "-sS", "-f", "-L", url],
        capture_output=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"download failed: {proc.stderr!r}")
    return proc.stdout


def build_raw_from_resend(data: dict) -> tuple[bytes, str, str]:
    """Prefer Resend raw download; fall back to rebuilding MIME."""
    email_obj = data.get("data") if isinstance(data.get("data"), dict) and "from" in (
        data.get("data") or {}
    ) else data
    mail_from = email_obj.get("from") or "unknown@invalid"
    tos = email_obj.get("to") or [DEFAULT_RCPT]
    if isinstance(tos, str):
        tos = [tos]
    rcpt = pick_rcpt(tos[0] if tos else None, b"")
    for candidate in email_obj.get("received_for") or []:
        if isinstance(candidate, str) and candidate.lower().endswith(f"@{ALLOWED_DOMAIN}"):
            rcpt = pick_rcpt(candidate, b"")
            break

    raw_info = email_obj.get("raw") or {}
    download_url = raw_info.get("download_url") if isinstance(raw_info, dict) else None
    if download_url:
        return http_get_bytes(download_url), mail_from, rcpt

    subject = email_obj.get("subject") or "(no subject)"
    message_id = email_obj.get("message_id") or email_obj.get("messageId")
    html = email_obj.get("html")
    text = email_obj.get("text")
    headers = email_obj.get("headers") or {}

    msg = EmailMessage()
    msg["From"] = mail_from
    msg["To"] = ", ".join(tos)
    msg["Subject"] = subject
    if message_id:
        msg["Message-ID"] = message_id
    if isinstance(headers, dict):
        for k, v in headers.items():
            lk = k.lower()
            if lk in ("from", "to", "subject", "message-id", "content-type", "dkim-signature"):
                continue
            if not isinstance(v, str):
                continue
            try:
                msg[k] = v.strip('"')
            except Exception:
                pass
    if html and text:
        msg.set_content(text)
        msg.add_alternative(html, subtype="html")
    elif html:
        msg.set_content(html, subtype="html")
    else:
        msg.set_content(text or "")
    return msg.as_bytes(), mail_from, rcpt


class Handler(BaseHTTPRequestHandler):
    server_version = "mail-ingest/1.1"

    def log_message(self, fmt: str, *args) -> None:
        print(f"{self.address_string()} - {fmt % args}")

    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/health":
            self._send(200, {"ok": True})
            return
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 25 * 1024 * 1024:
            self._send(400, {"ok": False, "error": "bad size"})
            return
        body = self.rfile.read(length)

        if path == "/resend":
            self._handle_resend(body)
            return
        if path != "/ingest":
            self._send(404, {"ok": False, "error": "not found"})
            return
        if not authorized(self):
            self._send(401, {"ok": False, "error": "unauthorized"})
            return
        self._handle_ingest(body)

    def _handle_ingest(self, body: bytes) -> None:
        ctype = (self.headers.get("Content-Type") or "").lower()
        mail_from = self.headers.get("X-Envelope-From", "")
        envelope_to = self.headers.get("X-Envelope-To", "")
        raw = body
        if "application/json" in ctype:
            try:
                payload = json.loads(body.decode("utf-8"))
            except Exception:
                self._send(400, {"ok": False, "error": "invalid json"})
                return
            raw_b64 = payload.get("rawBase64")
            raw_text = payload.get("raw")
            if raw_b64:
                raw = base64.b64decode(raw_b64)
            elif isinstance(raw_text, str):
                raw = raw_text.encode("utf-8", errors="surrogateescape")
            else:
                self._send(400, {"ok": False, "error": "missing raw"})
                return
            mail_from = payload.get("from") or mail_from
            envelope_to = payload.get("to") or envelope_to
        rcpt = pick_rcpt(envelope_to, raw)
        try:
            deliver(raw, mail_from, rcpt)
        except Exception as exc:
            print(f"deliver failed: {exc}")
            self._send(502, {"ok": False, "error": "smtp deliver failed"})
            return
        self._send(200, {"ok": True, "rcpt": rcpt})

    def _handle_resend(self, body: bytes) -> None:
        hdrs = {k: v for k, v in self.headers.items()}
        sig_ok = verify_resend_signature(body, hdrs)
        bearer_ok = authorized(self)
        try:
            event = json.loads(body.decode("utf-8"))
        except Exception:
            self._send(400, {"ok": False, "error": "invalid json"})
            return
        if event.get("type") != "email.received":
            self._send(200, {"ok": True, "ignored": True})
            return
        email_id = (event.get("data") or {}).get("email_id") or (
            event.get("data") or {}
        ).get("id")
        if not email_id:
            self._send(400, {"ok": False, "error": "missing email_id"})
            return
        if not RESEND_API_KEY:
            self._send(500, {"ok": False, "error": "RESEND_API_KEY missing"})
            return
        # Auth: bearer, valid Svix signature, or ability to fetch the email with API key
        if not (sig_ok or bearer_ok):
            try:
                resend_get_email(email_id)
            except Exception:
                print(f"resend auth failed sig={sig_ok} bearer={bearer_ok}")
                self._send(401, {"ok": False, "error": "unauthorized"})
                return
        try:
            full = resend_get_email(email_id)
            raw, mail_from, rcpt = build_raw_from_resend(full)
            meta = event.get("data") or {}
            for candidate in (meta.get("received_for") or []) + (meta.get("to") or []):
                if isinstance(candidate, str) and candidate.lower().endswith(
                    f"@{ALLOWED_DOMAIN}"
                ):
                    rcpt = pick_rcpt(candidate, raw)
                    break
            deliver(raw, mail_from, rcpt)
        except Exception as exc:
            print(f"resend ingest failed: {exc}")
            self._send(502, {"ok": False, "error": "resend ingest failed"})
            return
        self._send(200, {"ok": True, "rcpt": rcpt, "email_id": email_id})


def main() -> None:
    if not TOKEN:
        raise SystemExit("MAIL_INGEST_TOKEN is required")
    httpd = ThreadingHTTPServer((BIND, PORT), Handler)
    print(f"mail-ingest listening on {BIND}:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
