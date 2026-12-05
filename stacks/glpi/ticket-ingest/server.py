#!/usr/bin/env python3
"""Accept Vexrack site ticket POSTs and create GLPI tickets on the LAN."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIND = os.environ.get("BIND", "0.0.0.0")
PORT = int(os.environ.get("PORT", "3041"))
TOKEN = os.environ.get("INGEST_TOKEN", "").strip()
GLPI_URL = os.environ.get("GLPI_URL", "http://glpi").rstrip("/")
GLPI_APP_TOKEN = os.environ.get("GLPI_APP_TOKEN", "").strip()
GLPI_USER_TOKEN = os.environ.get("GLPI_USER_TOKEN", "").strip()
GLPI_USER = os.environ.get("GLPI_USER", "glpi").strip()
GLPI_PASSWORD = os.environ.get("GLPI_PASSWORD", "").strip()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ticket-ingest")


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if GLPI_APP_TOKEN:
        h["App-Token"] = GLPI_APP_TOKEN
    if extra:
        h.update(extra)
    return h


def _request(method: str, path: str, body: dict | None = None, headers: dict[str, str] | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{GLPI_URL}{path}",
        data=data,
        headers=_headers(headers),
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {"error": raw}
        except Exception:
            parsed = {"error": raw[:500]}
        return e.code, parsed


def init_session() -> str:
    if GLPI_USER_TOKEN:
        status, data = _request(
            "GET",
            "/apirest.php/initSession",
            headers={"Authorization": f"user_token {GLPI_USER_TOKEN}"},
        )
        if status == 200 and isinstance(data, dict) and data.get("session_token"):
            return str(data["session_token"])

    if not GLPI_PASSWORD:
        raise RuntimeError("No GLPI_USER_TOKEN or GLPI_PASSWORD configured")

    import base64

    basic = base64.b64encode(f"{GLPI_USER}:{GLPI_PASSWORD}".encode()).decode()
    status, data = _request(
        "GET",
        "/apirest.php/initSession",
        headers={"Authorization": f"Basic {basic}"},
    )
    if status != 200 or not isinstance(data, dict) or not data.get("session_token"):
        raise RuntimeError(f"initSession failed: {status} {data}")
    return str(data["session_token"])


def kill_session(session: str) -> None:
    try:
        _request("GET", "/apirest.php/killSession", headers={"Session-Token": session})
    except Exception:
        pass


def _valid_username(name: str) -> bool:
    if len(name) < 3 or len(name) > 40:
        return False
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
    return all(c in allowed for c in name)


def _valid_password(password: str) -> bool:
    if len(password) < 8 or len(password) > 128:
        return False
    has_letter = any(c.isalpha() for c in password)
    has_number = any(c.isdigit() for c in password)
    return has_letter and has_number


def _temp_password() -> str:
    """Random 9-char password guaranteed to have letters and digits."""
    import secrets as _s
    import string as _st
    letters = "".join(_s.choice(_st.ascii_letters) for _ in range(6))
    digits = "".join(_s.choice(_st.digits) for _ in range(3))
    raw = list(letters + digits)
    _s.SystemRandom().shuffle(raw)
    return "".join(raw)


def _username_for_email(email: str) -> str:
    """Username is the customer email itself: obvious to them, unique by design."""
    return email.strip().lower()


def find_or_create_customer(session: str, email: str, first: str, last: str, phone: str) -> dict:
    """Return {'user_id', 'username', 'password' or None}; reuse account if the email already has one."""
    username = _username_for_email(email)
    status, rows = _request(
        "GET",
        f"/apirest.php/User/?searchText[name]={urllib.parse.quote(username)}",
        headers={"Session-Token": session},
    )
    if status == 200 and isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and str(row.get("name", "")).lower() == username.lower():
                return {"user_id": int(row["id"]), "username": username, "password": None}

    password = _temp_password()
    status, data = _request(
        "POST",
        "/apirest.php/User/",
        body={
            "input": {
                "name": username,
                "password": password,
                "password2": password,
                "firstname": first[:100],
                "realname": last[:100],
                "phone": (phone or "")[:40],
                "is_active": 1,
                "authtype": 1,
                "_profiles_id": 1,
                "_entities_id": 0,
                "_is_recursive": 1,
            }
        },
        headers={"Session-Token": session},
    )
    if status not in (200, 201) or not isinstance(data, dict) or not data.get("id"):
        raise RuntimeError(f"customer create failed: {status} {str(data)[:200]}")

    user_id = int(data["id"])
    _request(
        "POST",
        "/apirest.php/Profile_User/",
        body={"input": {"users_id": user_id, "profiles_id": 1, "entities_id": 0, "is_recursive": 1}},
        headers={"Session-Token": session},
    )
    _request(
        "POST",
        "/apirest.php/UserEmail/",
        body={"input": {"users_id": user_id, "email": email, "is_default": 1}},
        headers={"Session-Token": session},
    )
    return {"user_id": user_id, "username": username, "password": password}


def create_portal_user(payload: dict) -> dict:
    """Customer self-signup: they choose username + password. Nothing emailed."""
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    first = str(payload.get("firstName") or "").strip()
    last = str(payload.get("lastName") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    phone = str(payload.get("phone") or "").strip()

    if not _valid_username(username):
        raise ValueError("username must be 3-40 chars: letters, numbers, . _ -")
    if not _valid_password(password):
        raise ValueError("password must be at least 8 characters with a letter and a number")
    if not first or not last:
        raise ValueError("firstName and lastName required")
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        raise ValueError("valid email required")
    if username.lower() in ("glpi", "admin", "root", "administrator", "vexrack", "support"):
        raise ValueError("username not available")

    session = init_session()
    try:
        # Reject duplicate username
        status, found = _request(
            "GET",
            f"/apirest.php/User/?searchText[name]={urllib.parse.quote(username)}",
            headers={"Session-Token": session},
        )
        # Fallback search if list filter unsupported
        if status == 200 and isinstance(found, list):
            for row in found:
                if isinstance(row, dict) and str(row.get("name", "")).lower() == username.lower():
                    raise ValueError("username already taken")

        status, data = _request(
            "POST",
            "/apirest.php/User/",
            body={
                "input": {
                    "name": username,
                    "password": password,
                    "password2": password,
                    "firstname": first[:100],
                    "realname": last[:100],
                    "phone": phone[:40],
                    "is_active": 1,
                    "authtype": 1,
                    "_profiles_id": 1,  # Self-Service
                    "_entities_id": 0,
                    "_is_recursive": 1,
                }
            },
            headers={"Session-Token": session},
        )
        if status not in (200, 201) or not isinstance(data, dict) or not data.get("id"):
            # Common: duplicate / policy
            detail = str(data)[:300]
            if "Duplicate" in detail or "already" in detail.lower():
                raise ValueError("username already taken")
            raise RuntimeError(f"User create failed: {status} {detail}")

        user_id = int(data["id"])

        # Ensure Self-Service profile (API _profiles_id is not always honored)
        _request(
            "POST",
            "/apirest.php/Profile_User/",
            body={
                "input": {
                    "users_id": user_id,
                    "profiles_id": 1,
                    "entities_id": 0,
                    "is_recursive": 1,
                }
            },
            headers={"Session-Token": session},
        )

        _request(
            "POST",
            "/apirest.php/UserEmail/",
            body={
                "input": {
                    "users_id": user_id,
                    "email": email,
                    "is_default": 1,
                }
            },
            headers={"Session-Token": session},
        )

        return {
            "user_id": user_id,
            "username": username,
            "portal": "https://support.vexrack.com",
        }
    finally:
        kill_session(session)


def create_ticket(payload: dict) -> dict:
    first = str(payload.get("firstName") or "").strip()
    last = str(payload.get("lastName") or "").strip()
    phone = str(payload.get("phone") or "").strip()
    email = str(payload.get("email") or "").strip()
    issue = str(payload.get("issue") or "").strip()
    site_id = str(payload.get("id") or "").strip()

    if not first or not last:
        raise ValueError("firstName and lastName required")
    if not issue:
        raise ValueError("issue required")
    if not phone and not email:
        raise ValueError("phone or email required")

    title = f"Vexrack ticket from {first} {last}"
    if site_id:
        title = f"{title} [{site_id}]"

    content_lines = [
        f"Site ticket id: {site_id or '(none)'}",
        f"Name: {first} {last}",
        f"Phone: {phone or '(none)'}",
        f"Email: {email or '(none)'}",
        "",
        issue,
    ]
    content = "\n".join(content_lines)

    session = init_session()
    account = {"created": False}
    requester_id = 0
    try:
        clean_email = email.strip().lower()
        if clean_email and "@" in clean_email and "." in clean_email.split("@")[-1]:
            try:
                cust = find_or_create_customer(session, clean_email, first, last, phone)
                requester_id = cust["user_id"]
                if cust.get("password"):
                    account = {
                        "created": True,
                        "username": cust["username"],
                        "password": cust["password"],
                        "portal": "https://support.vexrack.com",
                    }
                else:
                    account = {"created": False, "existing": True, "username": cust["username"]}
            except Exception:
                pass  # never block ticket creation on account problems
        status, data = _request(
            "POST",
            "/apirest.php/Ticket/",
            body={
                "input": {
                    "name": title[:255],
                    "content": content,
                    "type": 1,
                    "status": 1,
                    "urgency": 2,
                    "impact": 2,
                    "priority": 2,
                    "_users_id_requester": requester_id,
                }
            },
            headers={"Session-Token": session},
        )
        if status not in (200, 201) or not isinstance(data, dict) or not data.get("id"):
            raise RuntimeError(f"Ticket create failed: {status} {data}")
        return {"glpi_id": int(data["id"]), "title": title, "account": account, "requester_id": requester_id}
    finally:
        kill_session(session)


class Handler(BaseHTTPRequestHandler):
    server_version = "ticket-ingest/1.0"

    def log_message(self, fmt: str, *args) -> None:
        log.info("%s - %s", self.address_string(), fmt % args)

    def _json(self, code: int, obj: dict) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        if not TOKEN:
            return False
        auth = self.headers.get("Authorization", "")
        if auth == f"Bearer {TOKEN}":
            return True
        return self.headers.get("X-Ticket-Ingest-Token", "") == TOKEN

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/health", "/ticket/health"):
            self._json(200, {"ok": True, "service": "ticket-ingest"})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path not in ("/ticket", "/ticket/register"):
            self._json(404, {"error": "not found"})
            return
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 64_000:
            self._json(400, {"error": "bad body size"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._json(400, {"error": "invalid json"})
            return
        if not isinstance(payload, dict):
            self._json(400, {"error": "invalid json"})
            return
        # honeypot
        if str(payload.get("company") or "").strip():
            self._json(200, {"ok": True})
            return

        if path == "/ticket/register":
            try:
                result = create_portal_user(payload)
            except ValueError as e:
                self._json(400, {"error": str(e)})
                return
            except Exception as e:
                log.exception("register failed")
                self._json(502, {"error": "glpi register failed", "detail": str(e)[:300]})
                return
            self._json(200, {"ok": True, **result})
            return

        try:
            result = create_ticket(payload)
        except ValueError as e:
            self._json(400, {"error": str(e)})
            return
        except Exception as e:
            log.exception("create failed")
            self._json(502, {"error": "glpi create failed", "detail": str(e)[:300]})
            return
        self._json(200, {"ok": True, **result})


def main() -> None:
    if not TOKEN:
        raise SystemExit("INGEST_TOKEN is required")
    httpd = ThreadingHTTPServer((BIND, PORT), Handler)
    log.info("listening on %s:%s → %s", BIND, PORT, GLPI_URL)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
