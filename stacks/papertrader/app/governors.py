from __future__ import annotations

from . import config
from .broker import get_broker, mark_to_market
from .clock import iso, now_et
from .db import db, get_setting, log_event, set_setting
from .marketdata import last_close
from .notify import notify


def enable_sub25k() -> None:
    if get_setting("sub25k_mode") == "1":
        return
    broker = get_broker()
    quotes = {}
    for p in broker.positions("position"):
        quotes[p["symbol"]] = last_close(p["symbol"]) or float(p["avg_price"])
    spy = last_close("SPY")
    if spy:
        quotes["SPY"] = spy
    pos_eq = mark_to_market("position", quotes) if quotes else float(config.POSITION_CASH)
    set_setting("sub25k_mode", "1")
    set_setting("day_paused", "1")
    set_setting("strategy_mode", "momentum")
    set_setting("gov_anchor_ts", iso())
    set_setting("gov_spy_px", str(spy or ""))
    set_setting("gov_pos_start", str(pos_eq or config.POSITION_CASH))
    set_setting("gov_pos_peak", str(pos_eq or config.POSITION_CASH))
    set_setting("gov_reason", "watching swing book vs SPY; day sleeve paper-only")
    log_event(
        "gov",
        "Sub-$25k mode on: swing/position is the live-eligible book (overnight holds, not day trades). Day sleeve paused.",
    )
    notify(
        "Paper trader: sub-$25k mode",
        "Day sleeve paused (PDT). Swing book will auto-hold SPY if it lags the index by 8%, and pause on a 12% drawdown. Paper only.",
        tags="shield",
    )


def _pos_equity() -> float:
    broker = get_broker()
    quotes = {}
    for p in broker.positions("position"):
        quotes[p["symbol"]] = last_close(p["symbol"]) or float(p["avg_price"])
    spy = last_close("SPY")
    if spy:
        quotes.setdefault("SPY", spy)
    return mark_to_market("position", quotes)


def _spy_equiv(pos_start: float, spy0: float, spy_now: float) -> float | None:
    if pos_start <= 0 or spy0 <= 0 or spy_now <= 0:
        return None
    return pos_start * (spy_now / spy0)


def evaluate() -> dict:
    enable_sub25k()
    pos_eq = _pos_equity()
    spy_now = last_close("SPY")
    try:
        spy0 = float(get_setting("gov_spy_px") or "0")
        pos_start = float(get_setting("gov_pos_start") or config.POSITION_CASH)
        peak = float(get_setting("gov_pos_peak") or pos_eq)
    except ValueError:
        spy0, pos_start, peak = 0.0, config.POSITION_CASH, pos_eq

    if pos_eq > peak:
        peak = pos_eq
        set_setting("gov_pos_peak", str(peak))

    spy_eq = _spy_equiv(pos_start, spy0, spy_now or 0.0) if spy_now and spy0 else None
    trail = None
    if spy_eq and spy_eq > 0:
        trail = (spy_eq - pos_eq) / spy_eq
    dd = ((peak - pos_eq) / peak) if peak > 0 else 0.0
    mode = get_setting("strategy_mode") or "momentum"
    reason = get_setting("gov_reason")
    changed = None

    if dd >= config.MAX_DRAWDOWN and mode != "cash":
        mode = "cash"
        reason = f"Auto-paused holdings: {dd:.1%} drawdown from peak (cap {config.MAX_DRAWDOWN:.0%}). Not selling the bottom."
        changed = "cash"
        set_setting("position_paused", "1")
    elif mode == "cash" and dd <= config.RESUME_DRAWDOWN and (trail is None or trail <= config.RESUME_TRAIL):
        mode = "momentum"
        reason = "Drawdown recovered; resumed dual momentum."
        changed = "momentum"
        set_setting("position_paused", "0")
    elif trail is not None and trail >= config.TRAIL_TO_SPY and mode == "momentum":
        mode = "spy_hold"
        reason = f"Lags SPY by {trail:.1%} (cap {config.TRAIL_TO_SPY:.0%}); holding SPY until it catches up."
        changed = "spy_hold"
    elif trail is not None and trail <= config.RESUME_TRAIL and mode == "spy_hold" and dd < config.MAX_DRAWDOWN:
        mode = "momentum"
        reason = "Caught back up to SPY; resumed dual momentum."
        changed = "momentum"

    if changed:
        set_setting("strategy_mode", mode)
        set_setting("gov_reason", reason)
        log_event("gov", reason)
        notify("Paper swing governor", reason, tags="rotating_light" if changed == "cash" else "chart_with_upwards_trend", priority="high" if changed == "cash" else "default")

    month_pnl = _month_pnl(pos_eq)
    return {
        "sub25k": True,
        "live_eligible": "position",
        "day_live": False,
        "mode": mode,
        "reason": reason,
        "position_equity": pos_eq,
        "spy_equiv": spy_eq,
        "trail_vs_spy": trail,
        "drawdown": dd,
        "peak": peak,
        "thresholds": {"trail": config.TRAIL_TO_SPY, "drawdown": config.MAX_DRAWDOWN},
        "month_pnl": month_pnl,
        "stretch_month": config.INCOME_STRETCH,
        "changed": changed,
    }


def _month_pnl(pos_eq: float) -> float | None:
    today = now_et().date()
    month_start = today.replace(day=1).isoformat()
    anchor = (get_setting("gov_anchor_ts") or "")[:10]
    floor = month_start if not anchor or anchor < month_start else anchor
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM equity WHERE sleeve='position' AND ts>=? ORDER BY ts ASC LIMIT 1",
            (floor,),
        ).fetchone()
    if not row:
        try:
            return pos_eq - float(get_setting("gov_pos_start") or pos_eq)
        except ValueError:
            return None
    try:
        return pos_eq - float(row["value"])
    except (TypeError, ValueError):
        return None


def apply_targets(base_targets: list[str]) -> list[str]:
    enable_sub25k()
    mode = get_setting("strategy_mode") or "momentum"
    if mode == "cash":
        return []
    if mode == "spy_hold":
        return ["SPY"]
    return base_targets


def status() -> dict:
    try:
        return evaluate()
    except Exception as exc:
        log_event("gov", f"evaluate failed: {exc}")
        return {"sub25k": True, "mode": get_setting("strategy_mode") or "momentum", "reason": str(exc)}
