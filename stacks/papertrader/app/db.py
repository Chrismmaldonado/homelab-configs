from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=8000;

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sleeves (
  name TEXT PRIMARY KEY,
  cash REAL NOT NULL,
  starting_cash REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS positions (
  sleeve TEXT NOT NULL,
  symbol TEXT NOT NULL,
  qty REAL NOT NULL,
  avg_price REAL NOT NULL,
  stop REAL,
  target REAL,
  opened_at TEXT,
  PRIMARY KEY (sleeve, symbol)
);

CREATE TABLE IF NOT EXISTS fills (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  sleeve TEXT NOT NULL,
  symbol TEXT NOT NULL,
  side TEXT NOT NULL,
  qty REAL NOT NULL,
  price REAL NOT NULL,
  client_order_id TEXT,
  note TEXT
);

CREATE TABLE IF NOT EXISTS bars_daily (
  symbol TEXT NOT NULL,
  dt TEXT NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL,
  PRIMARY KEY (symbol, dt)
);

CREATE TABLE IF NOT EXISTS equity (
  ts TEXT NOT NULL,
  sleeve TEXT NOT NULL,
  value REAL NOT NULL,
  PRIMARY KEY (ts, sleeve)
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,
  message TEXT NOT NULL
);
"""


def _connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=8000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
        for name, cash in (("position", config.POSITION_CASH), ("day", config.DAY_CASH)):
            conn.execute(
                "INSERT OR IGNORE INTO sleeves(name, cash, starting_cash) VALUES (?,?,?)",
                (name, cash, cash),
            )
        defaults = {
            "master_kill": "0",
            "day_paused": "0",
            "position_paused": "0",
            "day_halted_on": "",
            "day_round_trips": "0",
            "day_round_date": "",
            "day_start_equity": "",
            "seed_status": "idle",
            "seed_detail": "",
            "broker": "sim",
            "spy_start": "",
            "contributed": str(config.STARTING_CASH),
        }
        for k, v in defaults.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?,?)", (k, v))


def get_setting(key: str, default: str = "") -> str:
    with db() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )


def log_event(kind: str, message: str) -> None:
    from .clock import iso

    with db() as conn:
        conn.execute(
            "INSERT INTO events(ts, kind, message) VALUES (?,?,?)",
            (iso(), kind, message),
        )


def add_fill(
    sleeve: str,
    symbol: str,
    side: str,
    qty: float,
    price: float,
    client_order_id: str,
    note: str = "",
) -> None:
    from .clock import iso

    with db() as conn:
        conn.execute(
            """INSERT INTO fills(ts, sleeve, symbol, side, qty, price, client_order_id, note)
               VALUES (?,?,?,?,?,?,?,?)""",
            (iso(), sleeve, symbol, side, qty, price, client_order_id, note),
        )
