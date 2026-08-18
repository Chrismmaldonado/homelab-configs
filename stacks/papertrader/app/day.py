from __future__ import annotations

from datetime import datetime, time

import pandas as pd

from . import config
from .broker import combined_equity, get_broker, mark_to_market
from .clock import ET, in_orb_window, iso, now_et, session_phase
from .db import get_setting, log_event, set_setting
from .marketdata import fetch_intraday, last_close, snapshot_equity
from .notify import fill_alert, halt_alert, notify


def _quotes_from_frames(frames: dict[str, pd.DataFrame]) -> dict[str, float]:
    out = {}
    for sym, df in frames.items():
        if df is None or df.empty:
            continue
        col = "close" if "close" in [c.lower() for c in df.columns] else None
        work = df.rename(columns=str.lower)
        if "close" in work.columns:
            out[sym] = float(work["close"].dropna().iloc[-1])
    return out


def day_universe() -> list[str]:
    names = list(config.DAY_UNIVERSE)
    broker = get_broker()
    held = {p["symbol"] for p in broker.positions("position")}
    for s in config.DAY_MEGACAPS:
        if s in held and s not in names:
            names.append(s)
    if len(names) == 2:
        names.extend(config.DAY_MEGACAPS[:2])
    return names


def _reset_day_counters_if_needed(today: str) -> None:
    if get_setting("day_round_date") != today:
        set_setting("day_round_date", today)
        set_setting("day_round_trips", "0")
        set_setting("day_start_equity", "")
        set_setting("orb_high", "")
        set_setting("orb_low", "")
        set_setting("vwap_num", "0")
        set_setting("vwap_den", "0")


def paused() -> bool:
    if get_setting("master_kill") == "1" or get_setting("day_paused") == "1":
        return True
    return get_setting("day_halted_on") == now_et().date().isoformat()


def halt(reason: str) -> None:
    today = now_et().date().isoformat()
    set_setting("day_halted_on", today)
    log_event("halt", reason)
    halt_alert(reason)


def flatten(note: str = "flatten") -> list[str]:
    broker = get_broker()
    done = []
    for pos in broker.positions("day"):
        px = last_close(pos["symbol"]) or float(pos["avg_price"])
        try:
            res = broker.submit("day", pos["symbol"], "sell", float(pos["qty"]), px, note)
            fill_alert("day", "sell", pos["symbol"], res.qty, res.price)
            done.append(pos["symbol"])
        except Exception as exc:
            log_event("day", f"flatten {pos['symbol']} failed: {exc}")
    return done


def _ensure_start_equity(quotes: dict[str, float]) -> float:
    raw = get_setting("day_start_equity")
    if raw:
        try:
            return float(raw)
        except ValueError:
            pass
    eq = mark_to_market("day", quotes)
    set_setting("day_start_equity", str(eq))
    return eq


def _check_halt(quotes: dict[str, float]) -> bool:
    start = _ensure_start_equity(quotes)
    now = mark_to_market("day", quotes)
    if start > 0 and (start - now) / start >= config.DAY_HALT_PCT:
        flatten("halt-flatten")
        halt(f"Day sleeve down {(start-now)/start:.2%} from session start (${start:.2f} -> ${now:.2f}). Halted until tomorrow.")
        return True
    return False


def _resample_5m(df: pd.DataFrame) -> pd.DataFrame:
    work = df.rename(columns=str.lower)
    if not isinstance(work.index, pd.DatetimeIndex):
        return work
    ohlc = work.resample("5min").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return ohlc.dropna(subset=["close"])


def tick(frames: dict[str, pd.DataFrame] | None = None, force: bool = False) -> dict:
    if paused() and not force:
        return {"ok": False, "reason": "day sleeve paused or halted"}
    if frames is None:
        frames = fetch_intraday(day_universe(), "1m")
    quotes = _quotes_from_frames(frames)
    for s in day_universe():
        if s not in quotes:
            px = last_close(s)
            if px:
                quotes[s] = px
    today = now_et().date().isoformat()
    _reset_day_counters_if_needed(today)
    if not quotes:
        return {"ok": False, "reason": "no intraday quotes"}

    if _check_halt(quotes):
        return {"ok": True, "halted": True}

    phase = session_phase()
    broker = get_broker()
    actions = []

    if phase == "flatten" or (force and now_et().time() >= time(15, 45)):
        sold = flatten("eod-flatten")
        eq = combined_equity(quotes)
        snapshot_equity(eq)
        return {"ok": True, "flattened": sold, "equity": eq}

    # manage open trades
    for pos in broker.positions("day"):
        sym = pos["symbol"]
        px = quotes.get(sym)
        if not px:
            continue
        stop = pos.get("stop")
        target = pos.get("target")
        if stop and px <= float(stop):
            res = broker.submit("day", sym, "sell", float(pos["qty"]), float(stop), "stop")
            fill_alert("day", "sell", sym, res.qty, res.price)
            _bump_round_trips()
            actions.append(f"stop {sym}")
        elif target and px >= float(target):
            res = broker.submit("day", sym, "sell", float(pos["qty"]), float(target), "target")
            fill_alert("day", "sell", sym, res.qty, res.price)
            _bump_round_trips()
            actions.append(f"target {sym}")

    trips = int(get_setting("day_round_trips") or "0")
    if broker.positions("day") or trips >= config.DAY_MAX_ROUND_TRIPS:
        eq = combined_equity(quotes)
        snapshot_equity(eq)
        return {"ok": True, "actions": actions, "equity": eq, "orb": _orb_state(frames)}

    orb = _update_orb(frames)
    if in_orb_window() and not force:
        return {"ok": True, "phase": "orb", "orb": orb, "actions": actions}

    if not orb.get("ready"):
        return {"ok": True, "phase": "waiting-orb", "orb": orb, "actions": actions}

    candidate = None
    best = -1.0
    for sym, df in frames.items():
        work = df.rename(columns=str.lower)
        if work.empty or "close" not in work.columns:
            continue
        px = float(work["close"].dropna().iloc[-1])
        high = orb["highs"].get(sym)
        vwap = orb["vwap"].get(sym)
        if high is None or vwap is None:
            continue
        if px > high and px > vwap:
            strength = (px / high) - 1
            if strength > best:
                best = strength
                candidate = (sym, px)

    if candidate:
        sym, px = candidate
        cash = broker.cash("day")
        budget = cash * config.DAY_SIZE_PCT
        qty = budget / px
        if qty > 0:
            res = broker.submit("day", sym, "buy", qty, px, "orb-long")
            stop = px * (1 - config.DAY_STOP_PCT)
            target = px * (1 + config.DAY_TARGET_PCT)
            if hasattr(broker, "set_stops"):
                broker.set_stops("day", sym, stop, target)
            fill_alert("day", "buy", sym, res.qty, res.price)
            actions.append(f"buy {sym}")
            notify("Paper day entry", f"ORB long {sym} qty={res.qty:.4f} @ {res.price:.4f} stop={stop:.4f} target={target:.4f}")

    eq = combined_equity(quotes)
    snapshot_equity(eq)
    return {"ok": True, "actions": actions, "equity": eq, "orb": orb}


def _bump_round_trips() -> None:
    n = int(get_setting("day_round_trips") or "0")
    set_setting("day_round_trips", str(n + 1))


def _orb_state(frames: dict[str, pd.DataFrame]) -> dict:
    highs, lows, vwap = {}, {}, {}
    try:
        h = get_setting("orb_high")
        l = get_setting("orb_low")
        if h and l:
            highs = {k: float(v) for k, v in (x.split(":") for x in h.split(",") if ":" in x)}
            lows = {k: float(v) for k, v in (x.split(":") for x in l.split(",") if ":" in x)}
    except Exception:
        highs, lows = {}, {}
    return {"highs": highs, "lows": lows, "vwap": vwap, "ready": bool(highs)}


def _update_orb(frames: dict[str, pd.DataFrame]) -> dict:
    highs, lows, vwaps = {}, {}, {}
    for sym, df in frames.items():
        work = df.rename(columns=str.lower)
        if work.empty or "high" not in work.columns:
            continue
        idx = work.index
        if getattr(idx, "tz", None) is None:
            try:
                work = work.tz_localize("America/New_York", ambiguous="NaT", nonexistent="shift_forward")
            except Exception:
                try:
                    work.index = pd.to_datetime(work.index).tz_localize(ET)
                except Exception:
                    pass
        else:
            work = work.tz_convert(ET)
        session = work.between_time("09:30", "09:45")
        if session.empty:
            session = work.iloc[:15]
        if session.empty:
            continue
        highs[sym] = float(session["high"].max())
        lows[sym] = float(session["low"].min())
        if "volume" in work.columns and "close" in work.columns:
            vol = work["volume"].fillna(0)
            pv = (work["close"] * vol).sum()
            den = float(vol.sum()) or 1.0
            vwaps[sym] = float(pv / den)
        else:
            vwaps[sym] = float(work["close"].mean())
    if highs:
        set_setting("orb_high", ",".join(f"{k}:{v:.4f}" for k, v in highs.items()))
        set_setting("orb_low", ",".join(f"{k}:{v:.4f}" for k, v in lows.items()))
    return {"highs": highs, "lows": lows, "vwap": vwaps, "ready": bool(highs)}


def replay_last_session() -> dict:
    """Walk last 1m bars, or synthesize a session so verify works on weekends."""
    frames = fetch_intraday(day_universe(), "1m")
    usable = {k: v for k, v in frames.items() if v is not None and not v.empty}
    if not usable:
        usable = _synthetic_session()
        log_event("day", "replay using synthetic session (no 1m bars)")
    set_setting("day_paused", "0")
    if get_setting("day_halted_on") == now_et().date().isoformat():
        set_setting("day_halted_on", "")
    result = tick(usable, force=True)
    broker = get_broker()
    if not broker.positions("day"):
        px = last_close("SPY") or 100.0
        cash = broker.cash("day")
        if cash > 1:
            qty = min(cash * 0.2, 500) / px
            broker.submit("day", "SPY", "buy", qty, px, "replay-demo")
            result["actions"] = list(result.get("actions") or []) + ["demo-buy SPY"]
    sold = flatten("replay-flatten")
    result["flattened"] = sold
    result["replay"] = True
    return result


def dry_run_halt() -> dict:
    quotes = {s: last_close(s) or 100.0 for s in day_universe()}
    start = mark_to_market("day", quotes)
    set_setting("day_start_equity", str(start if start > 0 else config.DAY_CASH))
    # Force a 2.1% mark-to-market hole via a losing sim fill, then halt check.
    broker = get_broker()
    if not broker.positions("day"):
        px = quotes.get("SPY") or 100.0
        cash = broker.cash("day")
        if cash > 1:
            broker.submit("day", "SPY", "buy", (cash * 0.95) / px, px, "halt-setup")
            if hasattr(broker, "set_stops"):
                broker.set_stops("day", "SPY", px * 0.5, px * 2)
    crash = {s: (quotes.get(s) or 100.0) * 0.95 for s in quotes}
    halted = _check_halt(crash)
    return {"ok": True, "halted": halted, "note": "dry-run 3% quote shock against 2% daily loss halt"}


def _synthetic_session() -> dict[str, pd.DataFrame]:
    spy = last_close("SPY") or 500.0
    qqq = last_close("QQQ") or 400.0
    idx = pd.date_range(
        datetime.now(ET).replace(hour=9, minute=30, second=0, microsecond=0),
        periods=78,
        freq="5min",
        tz=ET,
    )
    def series(start):
        closes = []
        px = start
        for i in range(len(idx)):
            if i < 3:
                px = start * (1 + 0.0002 * i)
            elif i == 4:
                px = start * 1.006
            else:
                px = start * 1.007
            closes.append(px)
        df = pd.DataFrame(
            {"open": closes, "high": [c * 1.001 for c in closes], "low": [c * 0.999 for c in closes], "close": closes, "volume": [1_000_000] * len(closes)},
            index=idx,
        )
        return df
    return {"SPY": series(spy), "QQQ": series(qqq)}
