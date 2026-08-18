from __future__ import annotations

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("PAPERTRADER_DATA", "/data"))
DB_PATH = DATA_DIR / "papertrader.db"

STARTING_CASH = 10_000.0
POSITION_CASH = 10_000.0
DAY_CASH = 0.0

# $500/mo DCA — S&P 500 index only (VOO).
BOOK = (("VOO", 1.0),)
BOOK_SYMBOLS = [s for s, _ in BOOK]
MONTHLY_CONTRIBUTION = 500.0

MAX_POSITIONS = 1
POSITION_CASH_RESERVE = 0.02
SPREAD = 0.0005
MOMENTUM_DAYS = 126
SMA_FAST = 50
SMA_SLOW = 200

DAY_UNIVERSE = ["SPY", "QQQ"]
DAY_MEGACAPS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META"]
DAY_MAX_ROUND_TRIPS = 5
DAY_HALT_PCT = 0.02
DAY_STOP_PCT = 0.004
DAY_TARGET_PCT = 0.008
DAY_SIZE_PCT = 0.90
ORB_MINUTES = 15
FLATTEN_ET = (15, 45)

ETFS = ["SPY", "VOO", "QQQM"]

ALPACA_KEY = os.environ.get("ALPACA_API_KEY", "").strip()
ALPACA_SECRET = os.environ.get("ALPACA_SECRET_KEY", "").strip()
ALPACA_PAPER = os.environ.get("ALPACA_PAPER", "true").strip().lower() in ("1", "true", "yes")

NTFY_URL = os.environ.get("NTFY_URL", "").strip()
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "").strip()

TRAIL_TO_SPY = 0.08
RESUME_TRAIL = 0.02
MAX_DRAWDOWN = 0.12
RESUME_DRAWDOWN = 0.06
INCOME_STRETCH = 150.0  # $/month stretch on the swing book — not a promise

TZ_NAME = os.environ.get("TZ", "America/Chicago")

# Hard lock. Live orders stay off until a real broker adapter exists AND you say so.
LIVE_TRADING = os.environ.get("LIVE_TRADING", "false").strip().lower() in ("1", "true", "yes")


def alpaca_configured() -> bool:
    return bool(ALPACA_KEY and ALPACA_SECRET)
