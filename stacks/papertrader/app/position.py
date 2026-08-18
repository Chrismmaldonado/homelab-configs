from __future__ import annotations

import pandas as pd

from . import config
from .broker import combined_equity, get_broker
from .clock import iso, now_et
from .db import db, get_setting, log_event, set_setting
from .governors import evaluate as run_governors
from .marketdata import last_close, live_price, load_panel, snapshot_equity
from .notify import fill_alert, notify
from .universe import position_universe


def killed() -> bool:
    return get_setting("master_kill") == "1" or get_setting("position_paused") == "1"


def book_weights() -> list[tuple[str, float]]:
    run_governors()
    mode = get_setting("strategy_mode") or "momentum"
    if mode == "cash":
        return []
    if mode == "spy_hold":
        return [("VOO", 1.0)]
    return list(config.BOOK)


def regime_and_targets(panel: pd.DataFrame | None = None) -> dict:
    weights = book_weights()
    quotes = {}
    if panel is not None and not panel.empty:
        for col in panel.columns:
            ser = panel[col].dropna()
            if len(ser):
                quotes[col] = float(ser.iloc[-1])
    ranked = []
    for sym, w in config.BOOK:
        px = quotes.get(sym) or last_close(sym) or live_price(sym)
        ranked.append({"symbol": sym, "weight": w, "price": px, "momentum": 0.0, "above_sma50": True})
    return {
        "risk_on": True,
        "spy_price": quotes.get("SPY") or last_close("SPY"),
        "spy_sma200": None,
        "defensive": "VOO",
        "targets": [s for s, _ in weights],
        "weights": [{"symbol": s, "weight": w} for s, w in weights],
        "ranked": ranked,
        "asof": iso()[:10],
    }


def rebalance(force: bool = False) -> dict:
    if killed() and not force:
        return {"ok": False, "reason": "paused"}
    weights = book_weights()
    broker = get_broker()
    symbols = list({s for s, _ in config.BOOK} | {p["symbol"] for p in broker.positions("position")} | {"SPY", "VOO"})
    quotes = {}
    for s in symbols:
        px = live_price(s) or last_close(s)
        if px:
            quotes[s] = px
    if not quotes:
        panel = load_panel(position_universe())
        for col in panel.columns:
            ser = panel[col].dropna()
            if len(ser):
                quotes[col] = float(ser.iloc[-1])
    target_set = {s for s, _ in weights}
    held = {p["symbol"]: p for p in broker.positions("position")}
    today = now_et().date().isoformat()
    bought_today, sold_today = (set(), set()) if force else _same_day_symbols(today)

    sold = []
    bought = []
    for symbol, pos in list(held.items()):
        if symbol not in target_set:
            if symbol in bought_today:
                continue
            px = quotes.get(symbol, pos["avg_price"])
            try:
                res = broker.submit("position", symbol, "sell", float(pos["qty"]), px, "exit")
                fill_alert("position", "sell", symbol, res.qty, res.price)
                sold.append(symbol)
            except Exception as exc:
                log_event("position", f"sell {symbol} failed: {exc}")

    equity = broker.cash("position") + sum(
        float(p["qty"]) * quotes.get(p["symbol"], p["avg_price"]) for p in broker.positions("position")
    )
    budget = equity * (1 - config.POSITION_CASH_RESERVE)
    weight_map = {s: w for s, w in weights}

    current = {p["symbol"]: p for p in broker.positions("position")}
    for symbol, w in weights:
        px = quotes.get(symbol)
        if not px:
            continue
        target_val = budget * w
        have = float(current.get(symbol, {}).get("qty", 0) or 0) * px
        if have > target_val * 1.04:
            if symbol in bought_today:
                continue
            qty = (have - target_val) / px
            try:
                res = broker.submit("position", symbol, "sell", qty, px, "trim")
                fill_alert("position", "sell", symbol, res.qty, res.price)
                sold.append(symbol)
            except Exception as exc:
                log_event("position", f"trim {symbol} failed: {exc}")

    current = {p["symbol"]: p for p in broker.positions("position")}
    for symbol, w in weights:
        px = quotes.get(symbol)
        if not px:
            continue
        target_val = budget * w
        have = float(current.get(symbol, {}).get("qty", 0) or 0) * px
        need = target_val - have
        if need > px * 0.01:
            if symbol in sold_today:
                continue
            try:
                res = broker.submit("position", symbol, "buy", need / px, px, "buy")
                fill_alert("position", "buy", symbol, res.qty, res.price)
                bought.append(symbol)
            except Exception as exc:
                log_event("position", f"buy {symbol} failed: {exc}")

    eq = combined_equity(quotes)
    snapshot_equity(eq)
    spy = quotes.get("SPY")
    if spy and not get_setting("spy_start"):
        set_setting("spy_start", str(spy))
    log_event("position", f"rebalance targets={list(target_set)} bought={bought} sold={sold}")
    if bought or sold:
        notify("Rebalance", f"{', '.join(bought + sold) or 'flat'}")
    return {"ok": True, "weights": weight_map, "bought": bought, "sold": sold, "equity": eq, "ts": iso()}


def contribute(amount: float | None = None, invest: bool = True) -> dict:
    amount = float(amount if amount is not None else config.MONTHLY_CONTRIBUTION)
    broker = get_broker()
    cash = broker.add_cash("position", amount)
    try:
        basis = float(get_setting("contributed") or config.STARTING_CASH)
    except ValueError:
        basis = config.STARTING_CASH
    set_setting("contributed", str(basis + amount))
    log_event("cash", f"deposit {amount:.2f}")
    result = {"ok": True, "deposited": amount, "cash": cash}
    if invest and not killed():
        result["rebalance"] = rebalance(force=True)
    return result


def _same_day_symbols(today: str) -> tuple[set[str], set[str]]:
    bought, sold = set(), set()
    with db() as conn:
        rows = conn.execute(
            "SELECT symbol, side FROM fills WHERE sleeve='position' AND ts>=?",
            (today,),
        ).fetchall()
    for r in rows:
        if r["side"] == "buy":
            bought.add(r["symbol"])
        elif r["side"] == "sell":
            sold.add(r["symbol"])
    return bought, sold


def backtest_position(panel: pd.DataFrame) -> None:
    with db() as conn:
        conn.execute("DELETE FROM equity")
        conn.execute("UPDATE sleeves SET cash=? WHERE name='position'", (config.POSITION_CASH,))
        conn.execute("UPDATE sleeves SET cash=0 WHERE name='day'")
        conn.execute("DELETE FROM positions")
    spy = last_close("SPY")
    if spy:
        set_setting("spy_start", str(spy))
    set_setting("contributed", str(config.STARTING_CASH))
    rebalance(force=True)
    log_event("seed", "book loaded")
