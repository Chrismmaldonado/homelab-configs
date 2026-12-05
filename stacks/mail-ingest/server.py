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
# Local port 25 inject (no auth). 587 auth broke when Stalwart creds drifted.
SMTP_PORT = int(os.environ.get("SMTP_PORT", "25"))
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("SMTP_PASS", "").strip()
DEFAULT_RCPT = os.environ.get("DEFAULT_RCPT", "chris@dobasmp.net").lower()
TOKEN = os.environ.get("MAIL_INGEST_TOKEN", "").strip()
# Comma-separated, e.g. dobasmp.net,chrismaldonado.net
_ALLOWED = os.environ.get(
    "ALLOWED_RCPT_DOMAINS",
    os.environ.get("ALLOWED_RCPT_DOMAIN", "dobasmp.net,chrismaldonado.net"),
)
ALLOWED_DOMAINS = {d.strip().lower() for d in _ALLOWED.split(",") if d.strip()}
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
RESEND_WEBHOOK_SECRET = os.environ.get("RESEND_WEBHOOK_SECRET", "").strip()


def authorized(handler: BaseHTTPRequestHandler) -> bool:
    if not TOKEN:
        return False
    auth = handler.headers.get("Authorization", "")
    if auth == f"Bearer {TOKEN}":
        return True
    return handler.headers.get("X-Mail-Ingest-Token", "") == TOKEN


def _domain(addr: str) -> str:
    return addr.rsplit("@", 1)[-1].lower() if "@" in addr else ""


def pick_rcpt(envelope_to: str | None, raw: bytes) -> str:
    """Map inbound recipients onto local Stalwart mailboxes."""

    def map_addr(addr: str) -> str | None:
        addr = addr.strip().lower()
        if "@" not in addr:
            return None
        dom = _domain(addr)
        if dom not in ALLOWED_DOMAINS:
            return None
        local = addr.split("@", 1)[0]
        # Keep real mailboxes on either domain (contact@, chris@, etc.)
        if local in ("admin", "postmaster", "abuse"):
            return f"{local}@{dom}"
        if local == "chris" or local.startswith("chris+"):
            return DEFAULT_RCPT
        # contact@ and other explicit locals stay as-is
        return addr

    candidates: list[str] = []
    if envelope_to:
        candidates.append(envelope_to)
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        for hdr in msg.get_all("To", []) + msg.get_all("Delivered-To", []) + msg.get_all("X-Original-To", []):
            candidates.append(hdr)
        for _, addr in email.utils.getaddresses(candidates):
            mapped = map_addr(addr)
            if mapped:
                return mapped
    except Exception:
        for c in candidates:
            mapped = map_addr(c)
            if mapped:
                return mapped
    if envelope_to:
        mapped = map_addr(envelope_to)
        if mapped:
            return mapped
    return DEFAULT_RCPT


def deliver(raw: bytes, mail_from: str, rcpt_to: str) -> None:
    if not mail_from:
        mail_from = "mailer-daemon@dobasmp.net"
    import ssl

    # Port 25 local inject: keep original envelope-from (Stalwart accepts LAN/local).
    # Port 587 auth: must use SMTP_USER as envelope-from.
    use_auth = SMTP_PORT not in (25,) and bool(SMTP_USER and SMTP_PASS)
    envelope_from = SMTP_USER if use_auth else mail_from

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.ehlo_or_helo_if_needed()
        if SMTP_PORT == 587 or (use_auth and SMTP_PORT not in (25, 465)):
            smtp.starttls(context=ctx)
            smtp.ehlo_or_helo_if_needed()
        if use_auth:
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
    # Prefer explicit routing headers / received_for when present upstream
    rcpt = pick_rcpt(tos[0] if tos else None, b"")

    raw_url = email_obj.get("raw") or email_obj.get("raw_download_url") or email_obj.get("download_url")
    if isinstance(raw_url, str) and raw_url.startswith("http"):
        raw = http_get_bytes(raw_url)
        return raw, mail_from, pick_rcpt(tos[0] if tos else None, raw)

    msg = EmailMessage()
    msg["From"] = mail_from
    msg["To"] = ", ".join(tos)
    if email_obj.get("subject"):
        msg["Subject"] = email_obj["subject"]
    body = email_obj.get("text") or email_obj.get("html") or ""
    if email_obj.get("html") and not email_obj.get("text"):
        msg.add_alternative(body, subtype="html")
    else:
        msg.set_content(str(body))
    raw = msg.as_bytes()
    return raw, mail_from, rcpt


def handle_resend_event(payload: dict) -> str:
    typ = payload.get("type") or ""
    data = payload.get("data") or {}
    if typ and "received" not in typ and "inbound" not in typ:
        return f"ignored:{typ}"
    email_id = data.get("email_id") or data.get("id")
    if not email_id and RESEND_API_KEY:
        # payload may already be the email object
        if data.get("from") or payload.get("from"):
            raw, mail_from, rcpt = build_raw_from_resend(payload if payload.get("from") else data)
            deliver(raw, mail_from, rcpt)
            return f"delivered:{rcpt}"
        return "ignored:no-id"
    if not email_id:
        return "ignored:no-id"
    detail = resend_get_email(email_id)
    raw, mail_from, rcpt = build_raw_from_resend(detail)
    # Prefer Resend's received_for / to for routing
    received_for = data.get("received_for") or data.get("to") or []
    if isinstance(received_for, str):
        received_for = [received_for]
    if received_for:
        rcpt = pick_rcpt(received_for[0], raw)
    deliver(raw, mail_from, rcpt)
    return f"delivered:{rcpt}:id={email_id}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print("%s - %s" % (self.address_string(), fmt % args))

    def _send(self, code: int, body: bytes, content_type: str = "text/plain") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/health"):
            self._send(200, b"ok\n")
            return
        self._send(404, b"not found\n")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else b""
        path = self.path.split("?", 1)[0]

        if path in ("/resend", "/ingest/resend"):
            # Webhooks: verify signature when secret configured. Poller uses Bearer token.
            sig_ok = verify_resend_signature(payload, {k: v for k, v in self.headers.items()})
            if not sig_ok and not authorized(self):
                self._send(401, b"unauthorized\n")
                return
            try:
                obj = json.loads(payload.decode("utf-8") or "{}")
                result = handle_resend_event(obj)
                self._send(200, (result + "\n").encode())
            except Exception as e:
                print(f"resend ingest failed: {e}")
                self._send(502, f"ingest failed: {e}\n".encode())
            return

        if path in ("/raw", "/ingest"):
            if not authorized(self):
                self._send(401, b"unauthorized\n")
                return
            mail_from = self.headers.get("X-Envelope-From") or "mailer-daemon@dobasmp.net"
            rcpt = pick_rcpt(self.headers.get("X-Envelope-To"), payload)
            try:
                deliver(payload, mail_from, rcpt)
                self._send(200, f"delivered:{rcpt}\n".encode())
            except Exception as e:
                print(f"raw ingest failed: {e}")
                self._send(502, f"ingest failed: {e}\n".encode())
            return

        self._send(404, b"not found\n")


def main() -> None:
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    print(
        f"mail-ingest listening on {BIND}:{PORT} -> smtp {SMTP_HOST}:{SMTP_PORT} "
        f"domains={sorted(ALLOWED_DOMAINS)} default={DEFAULT_RCPT}",
        flush=True,
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
