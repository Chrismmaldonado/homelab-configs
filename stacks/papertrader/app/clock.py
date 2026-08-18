from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
CT = ZoneInfo("America/Chicago")

# NYSE observed closures 2025-2027 (good enough for a homelab scheduler).
HOLIDAYS = {
    date(2025, 1, 1), date(2025, 1, 20), date(2025, 2, 17), date(2025, 4, 18),
    date(2025, 5, 26), date(2025, 6, 19), date(2025, 7, 4), date(2025, 9, 1),
    date(2025, 11, 27), date(2025, 12, 25),
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
    date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6),
    date(2027, 11, 25), date(2027, 12, 24),
}

OPEN_ET = time(9, 30)
CLOSE_ET = time(16, 0)
FLATTEN_ET = time(15, 45)


def now_et(ts: datetime | None = None) -> datetime:
    if ts is None:
        return datetime.now(ET)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=ET)
    return ts.astimezone(ET)


def is_session_day(d: date | None = None) -> bool:
    d = d or now_et().date()
    return d.weekday() < 5 and d not in HOLIDAYS


def session_phase(ts: datetime | None = None) -> str:
    t = now_et(ts)
    if not is_session_day(t.date()):
        return "closed"
    clock = t.timetz().replace(tzinfo=None) if False else t.time()
    if clock < OPEN_ET:
        return "pre"
    if clock >= CLOSE_ET:
        return "closed"
    if clock >= FLATTEN_ET:
        return "flatten"
    return "open"


def in_regular_hours(ts: datetime | None = None) -> bool:
    return session_phase(ts) in ("open", "flatten")


def in_orb_window(ts: datetime | None = None) -> bool:
    t = now_et(ts)
    if session_phase(t) != "open":
        return False
    return t.time() < time(9, 30 + 15)


def iso(ts: datetime | None = None) -> str:
    return now_et(ts).isoformat(timespec="seconds")
