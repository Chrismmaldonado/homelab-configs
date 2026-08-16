#!/usr/bin/env python3
"""Visitor intelligence — public ingest at POST /p; dashboard behind basic auth."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import ClientSession, web

HOST = os.environ.get("BIND", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8787"))
DB_PATH = Path(os.environ.get("DB_PATH", "/data/visits.db"))
GEO_CACHE_TTL = 3600

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("visitor-intel")

PRIVATE_NETS = (
    re.compile(r"^127\."),
    re.compile(r"^10\."),
    re.compile(r"^192\.168\."),
    re.compile(r"^172\.(1[6-9]|2\d|3[01])\."),
    re.compile(r"^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\."),  # Tailscale CGNAT
    re.compile(r"^::1$"),
    re.compile(r"^fc"),
    re.compile(r"^fd"),
)

UA_BROWSER = re.compile(
    r"(Edg|Chrome|Firefox|Safari|OPR|Opera|MSIE|Trident)[/\s]([\d.]+)", re.I
)
UA_OS = re.compile(r"(Windows NT [\d.]+|Mac OS X [\d_]+|Android [\d.]+|Linux|iPhone OS [\d_]+|iPad)", re.I)
UA_MOBILE = re.compile(r"(Mobile|Android|iPhone|iPad)", re.I)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                ip TEXT NOT NULL,
                country TEXT,
                region TEXT,
                city TEXT,
                lat REAL,
                lon REAL,
                isp TEXT,
                org TEXT,
                asn TEXT,
                browser TEXT,
                os TEXT,
                device TEXT,
                user_agent TEXT,
                accept_language TEXT,
                referer TEXT,
                page_path TEXT,
                screen_w INTEGER,
                screen_h INTEGER,
                timezone TEXT,
                platform TEXT,
                dpr REAL,
                lang TEXT,
                connection TEXT,
                headers_json TEXT,
                client_json TEXT
            )
            """
        )
        db.execute("CREATE INDEX IF NOT EXISTS idx_visits_ts ON visits(ts DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_visits_ip ON visits(ip)")
        db.commit()


def client_ip(request: web.Request) -> str:
    for header in ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP"):
        val = request.headers.get(header)
        if val:
            return val.split(",")[0].strip()
    peer = request.remote
    return peer or "unknown"


def is_private_ip(ip: str) -> bool:
    return any(p.search(ip) for p in PRIVATE_NETS)


def is_local_request(request: web.Request) -> bool:
    return is_private_ip(client_ip(request))


def parse_ua(ua: str) -> tuple[str, str, str]:
    browser = "unknown"
    m = UA_BROWSER.search(ua)
    if m:
        browser = f"{m.group(1)} {m.group(2)}".strip()
    os_name = "unknown"
    m = UA_OS.search(ua)
    if m:
        os_name = m.group(1).replace("_", ".")
    device = "desktop"
    if UA_MOBILE.search(ua):
        device = "mobile" if "iPad" not in ua else "tablet"
    return browser, os_name, device


_geo_cache: dict[str, tuple[float, dict[str, Any]]] = {}


async def geo_lookup(session: web.ClientSession, ip: str) -> dict[str, Any]:
    if is_private_ip(ip):
        return {
            "country": "LAN",
            "regionName": "",
            "city": "Private",
            "lat": None,
            "lon": None,
            "isp": "",
            "org": "",
            "as": "",
        }
    cached = _geo_cache.get(ip)
    if cached and time.time() - cached[0] < GEO_CACHE_TTL:
        return cached[1]
    url = (
        f"http://ip-api.com/json/{ip}"
        "?fields=status,country,regionName,city,lat,lon,isp,org,as,query"
    )
    try:
        async with session.get(url, timeout=4) as resp:
            data = await resp.json(content_type=None)
            if data.get("status") == "success":
                _geo_cache[ip] = (time.time(), data)
                return data
    except Exception as exc:
        log.warning("geo lookup failed for %s: %s", ip, exc)
    return {}


async def ingest(request: web.Request) -> web.Response:
    if request.method == "OPTIONS":
        return web.Response(status=204, headers=_cors_headers(request))
    try:
        body = await request.json() if request.can_read_body else {}
    except json.JSONDecodeError:
        body = {}

    ip = body.get("cf_ip") or client_ip(request)
    ua = request.headers.get("User-Agent", "")
    browser, os_name, device = parse_ua(ua)

    session: ClientSession = request.app["http"]
    geo = await geo_lookup(session, ip)

    row = {
        "ts": utc_now(),
        "ip": ip,
        "country": geo.get("country"),
        "region": geo.get("regionName"),
        "city": geo.get("city"),
        "lat": geo.get("lat"),
        "lon": geo.get("lon"),
        "isp": geo.get("isp"),
        "org": geo.get("org"),
        "asn": geo.get("as"),
        "browser": browser,
        "os": os_name,
        "device": device,
        "user_agent": ua[:512],
        "accept_language": request.headers.get("Accept-Language", "")[:128],
        "referer": (request.headers.get("Referer") or request.headers.get("X-Original-Referer") or body.get("ref") or "")[:512],
        "page_path": str(body.get("path") or "/")[:256],
        "screen_w": body.get("sw"),
        "screen_h": body.get("sh"),
        "timezone": str(body.get("tz") or "")[:64],
        "platform": str(body.get("plat") or "")[:64],
        "dpr": body.get("dpr"),
        "lang": str(body.get("lang") or "")[:32],
        "connection": str(body.get("conn") or "")[:64],
        "headers_json": json.dumps(
            {k: v for k, v in request.headers.items() if k.lower().startswith(("cf-", "x-", "accept", "sec-ch"))},
            ensure_ascii=False,
        )[:2048],
        "client_json": json.dumps(body, ensure_ascii=False)[:2048],
    }

    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """
            INSERT INTO visits (
                ts, ip, country, region, city, lat, lon, isp, org, asn,
                browser, os, device, user_agent, accept_language, referer, page_path,
                screen_w, screen_h, timezone, platform, dpr, lang, connection,
                headers_json, client_json
            ) VALUES (
                :ts, :ip, :country, :region, :city, :lat, :lon, :isp, :org, :asn,
                :browser, :os, :device, :user_agent, :accept_language, :referer, :page_path,
                :screen_w, :screen_h, :timezone, :platform, :dpr, :lang, :connection,
                :headers_json, :client_json
            )
            """,
            row,
        )
        db.commit()

    log.info("visit %s %s %s %s", ip, geo.get("city"), device, browser)
    return web.Response(status=204, headers=_cors_headers(request))


def _cors_headers(request: web.Request) -> dict[str, str]:
    origin = request.headers.get("Origin", "")
    allowed = {"https://christopher.isageek.net", "http://christopher.isageek.net",
               "https://christopher-lab.pages.dev", "http://christopher-lab.pages.dev"}
    if origin in allowed or origin.endswith(".christopher-lab.pages.dev"):
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        }
    return {}


def fetch_recent(limit: int = 100) -> list[dict[str, Any]]:
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT * FROM visits ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def fetch_summary() -> dict[str, Any]:
    with sqlite3.connect(DB_PATH) as db:
        total = db.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        unique_today = db.execute(
            "SELECT COUNT(DISTINCT ip) FROM visits WHERE ts LIKE ?",
            (f"{today}%",),
        ).fetchone()[0]
        last = db.execute(
            "SELECT ts, ip, city, country, browser, device FROM visits ORDER BY id DESC LIMIT 1"
        ).fetchone()
    summary = {
        "total": total,
        "unique_today": unique_today,
        "last_visit": None,
        "last_ip": None,
        "last_location": None,
        "last_device": None,
    }
    if last:
        summary["last_visit"] = last[0]
        summary["last_ip"] = last[1]
        loc = ", ".join(x for x in (last[2], last[3]) if x)
        summary["last_location"] = loc or "unknown"
        summary["last_device"] = f"{last[5]} · {last[4]}"
    return summary


DASH_USER = os.environ.get("DASH_USER", "chris").strip() or "chris"
DASH_PASSWORD = os.environ.get("DASH_PASSWORD", "").strip()


def _check_basic_auth(request: web.Request) -> bool:
    if not DASH_PASSWORD:
        # No password configured: keep LAN/Tailscale-only as a safe default.
        return is_local_request(request)
    header = request.headers.get("Authorization", "")
    if not header.startswith("Basic "):
        return False
    try:
        raw = base64.b64decode(header[6:].encode("ascii")).decode("utf-8")
        user, _, password = raw.partition(":")
    except Exception:
        return False
    return secrets.compare_digest(user, DASH_USER) and secrets.compare_digest(password, DASH_PASSWORD)


def require_dash_auth(handler):
    async def wrapper(request: web.Request) -> web.Response:
        if _check_basic_auth(request):
            return await handler(request)
        return web.Response(
            status=401,
            text="Authentication required",
            headers={"WWW-Authenticate": 'Basic realm="visitors"'},
        )

    return wrapper


@require_dash_auth
async def api_summary(_request: web.Request) -> web.Response:
    return web.json_response(fetch_summary())


@require_dash_auth
async def api_recent(request: web.Request) -> web.Response:
    limit = min(int(request.rel_url.query.get("limit", "50")), 200)
    return web.json_response({"visits": fetch_recent(limit)})


@require_dash_auth
async def dashboard(_request: web.Request) -> web.Response:
    visits = fetch_recent(80)
    summary = fetch_summary()
    rows_html = ""
    for v in visits:
        loc = ", ".join(x for x in (v.get("city"), v.get("region"), v.get("country")) if x) or "—"
        ts = v.get("ts", "")[:19].replace("T", " ")
        rows_html += f"""<tr>
          <td>{ts}</td>
          <td><code>{v.get('ip','')}</code></td>
          <td>{loc}</td>
          <td>{v.get('device','')} · {v.get('browser','')}</td>
          <td>{v.get('os','')}</td>
          <td>{v.get('isp') or v.get('org') or '—'}</td>
          <td>{v.get('referer') or '—'}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Site visitors</title>
<style>
  :root {{ font-family: ui-monospace, Menlo, monospace; background:#0a0c0d; color:#cdd6d4; }}
  body {{ margin: 24px; }}
  h1 {{ color:#2bff9c; font-size:1.2rem; }}
  .stats {{ display:flex; gap:24px; flex-wrap:wrap; margin:16px 0 24px; }}
  .stat {{ background:#111; border:1px solid #222; padding:12px 16px; border-radius:8px; }}
  .stat b {{ color:#2bff9c; display:block; font-size:1.4rem; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.82rem; }}
  th, td {{ border-bottom:1px solid #222; padding:8px 6px; text-align:left; vertical-align:top; }}
  th {{ color:#888; }}
  code {{ color:#7fdcff; }}
</style>
<meta http-equiv="refresh" content="30">
</head><body>
<h1>christopher.isageek.net — visitor log</h1>
<p style="color:#666">Logs every portfolio visitor (IP, geo, device) · auto-refreshes every 30s</p>
<div class="stats">
  <div class="stat"><span>Total visits</span><b>{summary['total']}</b></div>
  <div class="stat"><span>Unique IPs today</span><b>{summary['unique_today']}</b></div>
  <div class="stat"><span>Last visit</span><b style="font-size:0.95rem">{summary.get('last_visit') or '—'}</b></div>
</div>
<table>
  <thead><tr>
    <th>When (UTC)</th><th>IP</th><th>Location</th><th>Device</th><th>OS</th><th>ISP / Org</th><th>Referer</th>
  </tr></thead>
  <tbody>{rows_html or '<tr><td colspan="7">No visits yet.</td></tr>'}</tbody>
</table>
</body></html>"""
    return web.Response(text=html, content_type="text/html")


async def on_startup(app: web.Application) -> None:
    init_db()
    app["http"] = ClientSession()


async def on_cleanup(app: web.Application) -> None:
    await app["http"].close()


def main() -> None:
    app = web.Application(client_max_size=16 * 1024)
    app.router.add_route("*", "/p", ingest)
    app.router.add_get("/api/summary", api_summary)
    app.router.add_get("/api/recent", api_recent)
    app.router.add_get("/dash", dashboard)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    log.info("listening on %s:%s", HOST, PORT)
    web.run_app(app, host=HOST, port=PORT, print=None)


if __name__ == "__main__":
    main()
