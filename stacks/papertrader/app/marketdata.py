from __future__ import annotations

import time

import pandas as pd

from . import config
from .clock import iso
from .db import db, log_event


def save_daily_bars(frames: dict[str, pd.DataFrame]) -> int:
    n = 0
    with db() as conn:
        for symbol, df in frames.items():
            if df is None or df.empty:
                continue
            work = df.copy()
            work.columns = [str(c).lower() for c in work.columns]
            if "close" not in work.columns:
                continue
            for dt, row in work.iterrows():
                day = pd.Timestamp(dt).tz_localize(None).date().isoformat()
                conn.execute(
                    """INSERT INTO bars_daily(symbol, dt, open, high, low, close, volume)
                       VALUES (?,?,?,?,?,?,?)
                       ON CONFLICT(symbol, dt) DO UPDATE SET
                         open=excluded.open, high=excluded.high, low=excluded.low,
                         close=excluded.close, volume=excluded.volume""",
                    (
                        symbol,
                        day,
                        _num(row.get("open")),
                        _num(row.get("high")),
                        _num(row.get("low")),
                        _num(row.get("close")),
                        _num(row.get("volume")),
                    ),
                )
                n += 1
    return n


def load_close_series(symbol: str) -> pd.Series:
    with db() as conn:
        rows = conn.execute(
            "SELECT dt, close FROM bars_daily WHERE symbol=? AND close IS NOT NULL ORDER BY dt",
            (symbol,),
        ).fetchall()
    if not rows:
        return pd.Series(dtype=float)
    idx = pd.to_datetime([r["dt"] for r in rows])
    return pd.Series([r["close"] for r in rows], index=idx, dtype=float)


def load_panel(symbols: list[str]) -> pd.DataFrame:
    data = {}
    for s in symbols:
        ser = load_close_series(s)
        if not ser.empty:
            data[s] = ser
    if not data:
        return pd.DataFrame()
    return pd.DataFrame(data).sort_index().ffill()


_live_cache: dict[str, tuple[float, float]] = {}
_LIVE_TTL = 8.0


def last_close(symbol: str) -> float | None:
    with db() as conn:
        row = conn.execute(
            "SELECT close FROM bars_daily WHERE symbol=? ORDER BY dt DESC LIMIT 1",
            (symbol,),
        ).fetchone()
    return float(row["close"]) if row and row["close"] is not None else None


def live_price(symbol: str) -> float | None:
    now = time.time()
    hit = _live_cache.get(symbol)
    if hit and now - hit[0] < _LIVE_TTL:
        return hit[1]
    px = None
    df = _yahoo_chart(symbol, interval="1m", range_="1d")
    if df is not None and not df.empty:
        ser = df["close"].dropna()
        if len(ser):
            px = float(ser.iloc[-1])
    if px is None:
        px = last_close(symbol)
    if px is not None:
        _live_cache[symbol] = (now, px)
    return px


def fetch_daily(symbols: list[str], years: int = 2, progress=None) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    unique = list(dict.fromkeys(symbols))
    span = "2y" if years <= 2 else "5y"
    for i, s in enumerate(unique):
        df = _yahoo_chart(s, interval="1d", range_=span)
        if df is not None and not df.empty:
            out[s] = df
        if progress and i % 10 == 0:
            progress(f"yahoo {i}/{len(unique)} got={len(out)}")
        if i % 20 == 19:
            time.sleep(0.2)
    log_event("data", f"yahoo daily got {len(out)}/{len(unique)}")
    return out


_daily_cache: tuple[float, dict] | None = None


def portfolio_daily(positions: list[dict], cash: float) -> dict:
    global _daily_cache
    now = time.time()
    if _daily_cache and now - _daily_cache[0] < 60:
        return _daily_cache[1]
    symbols = [p["symbol"] for p in positions] + ["SPY"]
    panel = load_panel(list(dict.fromkeys(symbols)))
    empty = {"equity": [], "spy": []}
    if panel is None or panel.empty:
        _daily_cache = (now, empty)
        return empty
    lots = [(p["symbol"], float(p["qty"])) for p in positions]
    equity = []
    spy = []
    spy0 = None
    first_eq = None
    for ts, row in panel.iterrows():
        total = float(cash)
        ok = False
        for sym, qty in lots:
            px = row.get(sym)
            if px is not None and pd.notna(px):
                total += qty * float(px)
                ok = True
        if not ok:
            continue
        if first_eq is None:
            first_eq = total
        day = pd.Timestamp(ts).strftime("%Y-%m-%d")
        equity.append({"ts": day, "value": round(total, 4)})
        spy_px = row.get("SPY")
        if spy_px is not None and pd.notna(spy_px) and first_eq:
            if spy0 is None:
                spy0 = float(spy_px)
            if spy0:
                spy.append({"ts": day, "value": round(first_eq * (float(spy_px) / spy0), 4)})
    payload = {"equity": equity, "spy": spy}
    _daily_cache = (now, payload)
    return payload


def fetch_intraday(symbols: list[str], interval: str = "1m") -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for s in symbols:
        df = _yahoo_chart(s, interval=interval, range_="1d")
        if df is None or df.empty:
            df = _yahoo_chart(s, interval=interval, range_="5d")
        if df is not None and not df.empty:
            out[s] = df
    return out


_mtm_cache: tuple[float, dict] | None = None


def portfolio_intraday(positions: list[dict], cash: float) -> dict:
    global _mtm_cache
    now = time.time()
    if _mtm_cache and now - _mtm_cache[0] < 20:
        return _mtm_cache[1]
    symbols = [p["symbol"] for p in positions] + ["SPY"]
    frames = fetch_intraday(list(dict.fromkeys(symbols)), "1m")
    closes = {s: df["close"].dropna() for s, df in frames.items() if df is not None and not df.empty and "close" in df.columns}
    empty = {"equity": [], "spy": []}
    if not closes:
        _mtm_cache = (now, empty)
        return empty
    panel = pd.DataFrame(closes).sort_index().ffill()
    if panel.empty:
        _mtm_cache = (now, empty)
        return empty
    idx = panel.index
    if getattr(idx, "tz", None) is not None:
        panel = panel.copy()
        panel.index = idx.tz_convert("America/New_York")
    last_day = panel.index[-1].date()
    panel = panel[[d.date() == last_day for d in panel.index]]
    lots = [(p["symbol"], float(p["qty"])) for p in positions]
    equity = []
    spy = []
    spy0 = None
    first_eq = None
    for ts, row in panel.iterrows():
        total = float(cash)
        for sym, qty in lots:
            px = row.get(sym)
            if px is not None and pd.notna(px):
                total += qty * float(px)
        if first_eq is None:
            first_eq = total
        equity.append({"ts": ts.isoformat(), "value": round(total, 4)})
        spy_px = row.get("SPY")
        if spy_px is not None and pd.notna(spy_px):
            if spy0 is None:
                spy0 = float(spy_px)
            if spy0:
                spy.append({"ts": ts.isoformat(), "value": round(first_eq * (float(spy_px) / spy0), 4)})
    payload = {"equity": equity, "spy": spy}
    _mtm_cache = (now, payload)
    return payload


def _yahoo_chart(symbol: str, interval: str, range_: str) -> pd.DataFrame | None:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": interval, "range": range_, "includeAdjustedClose": "true"}
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        import httpx

        r = httpx.get(url, params=params, headers=headers, timeout=20, follow_redirects=True)
        if r.status_code == 429:
            time.sleep(1.5)
            r = httpx.get(url, params=params, headers=headers, timeout=20, follow_redirects=True)
        r.raise_for_status()
        payload = r.json()
    except Exception:
        return None
    try:
        result = (payload.get("chart") or {}).get("result") or []
        if not result:
            return None
        node = result[0]
        ts = node.get("timestamp") or []
        quote = ((node.get("indicators") or {}).get("quote") or [{}])[0]
        adj = ((node.get("indicators") or {}).get("adjclose") or [{}])
        closes = quote.get("close") or []
        if adj and adj[0].get("adjclose"):
            closes = adj[0]["adjclose"]
        idx = pd.to_datetime(ts, unit="s", utc=True).tz_convert("America/New_York")
        df = pd.DataFrame(
            {
                "open": quote.get("open") or closes,
                "high": quote.get("high") or closes,
                "low": quote.get("low") or closes,
                "close": closes,
                "volume": quote.get("volume") or [None] * len(closes),
            },
            index=idx,
        ).dropna(subset=["close"])
        return df
    except Exception:
        return None


def _num(v) -> float | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def snapshot_equity(values: dict[str, float]) -> None:
    ts = iso()
    with db() as conn:
        for sleeve, value in values.items():
            conn.execute(
                "INSERT OR REPLACE INTO equity(ts, sleeve, value) VALUES (?,?,?)",
                (ts, sleeve, float(value)),
            )
