from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from collections import deque

from . import config
from .broker import combined_equity, get_broker
from .clock import iso, now_et, session_phase
from .db import db, get_setting, log_event, set_setting
from .jobs import boot, quotes_now, start_seed
from .marketdata import last_close, portfolio_daily
from .position import contribute, rebalance, regime_and_targets

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Trades", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
_live_pts: deque[dict] = deque(maxlen=360)


class ControlIn(BaseModel):
    master: bool | None = None
    paused: bool | None = None


class CashIn(BaseModel):
    action: str
    amount: float
    sleeve: str = "position"


class OrderIn(BaseModel):
    symbol: str
    side: str
    qty: float | None = None
    amount: float | None = None


class TransferIn(BaseModel):
    src: str = "day"
    dst: str = "position"
    amount: float


@app.on_event("startup")
def _startup() -> None:
    boot()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "ts": iso(), "phase": session_phase()}


def _basis() -> float:
    try:
        return float(get_setting("contributed") or config.STARTING_CASH)
    except ValueError:
        return config.STARTING_CASH


def _overview() -> dict:
    quotes = quotes_now()
    eq = combined_equity(quotes)
    spy = last_close("SPY") or quotes.get("SPY")
    spy0 = get_setting("spy_start")
    spy_eq = None
    basis = _basis()
    if spy and spy0:
        try:
            spy_eq = basis * (spy / float(spy0))
        except ValueError:
            spy_eq = None
    combined = eq["combined"]
    return {
        "clock": {
            "now_et": now_et().isoformat(timespec="seconds"),
            "phase": session_phase(),
        },
        "paused": get_setting("position_paused") == "1" or get_setting("master_kill") == "1",
        "master_kill": get_setting("master_kill") == "1",
        "equity": {
            "combined": combined,
            "position": eq["position"],
            "cash_basis": basis,
            "spy": spy_eq,
            "pnl": combined - basis,
            "pnl_pct": (combined / basis - 1) if basis else 0,
        },
        "quotes": quotes,
        "book": [{"symbol": s, "weight": w} for s, w in config.BOOK],
        "seed_status": get_setting("seed_status"),
    }


@app.get("/api/overview")
def overview():
    return _overview()


@app.get("/api/live")
def live():
    ov = _overview()
    _live_pts.append(
        {
            "ts": ov["clock"]["now_et"],
            "value": ov["equity"]["combined"],
            "spy": ov["equity"]["spy"],
        }
    )
    return {
        "ts": ov["clock"]["now_et"],
        "phase": ov["clock"]["phase"],
        "equity": ov["equity"]["combined"],
        "pnl": ov["equity"]["pnl"],
        "pnl_pct": ov["equity"]["pnl_pct"],
        "quotes": ov["quotes"],
        "paused": ov["paused"],
    }


@app.get("/api/chart")
def chart():
    broker = get_broker()
    data = portfolio_daily(broker.positions("position"), broker.cash("position"))
    equity = list(data.get("equity") or [])
    spy = list(data.get("spy") or [])
    live_pt = _live_pts[-1] if _live_pts else None
    if live_pt:
        equity.append({"ts": "Live", "value": live_pt["value"]})
        if spy:
            spy.append({"ts": "Live", "value": live_pt.get("spy") if live_pt.get("spy") is not None else spy[-1]["value"]})
    elif equity:
        equity.append({"ts": "Live", "value": equity[-1]["value"]})
        if spy:
            spy.append({"ts": "Live", "value": spy[-1]["value"]})
    return {"equity": equity, "spy": spy}


@app.get("/api/holdings")
def holdings():
    broker = get_broker()
    quotes = quotes_now()
    out = []
    for p in broker.positions("position"):
        px = quotes.get(p["symbol"], p["avg_price"])
        qty = float(p["qty"])
        avg = float(p["avg_price"])
        mkt = qty * float(px)
        out.append(
            {
                "symbol": p["symbol"],
                "qty": qty,
                "avg_price": avg,
                "price": float(px),
                "market_value": mkt,
                "pnl": mkt - qty * avg,
                "pnl_pct": (float(px) / avg - 1) if avg else 0,
            }
        )
    return {"holdings": out, "cash": broker.cash("position")}


@app.get("/api/blotter")
def blotter(limit: int = 80):
    with db() as conn:
        rows = conn.execute(
            "SELECT ts, symbol, side, qty, price, note FROM fills ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return {"fills": [dict(r) for r in rows]}


@app.get("/api/equity")
def equity():
    with db() as conn:
        rows = conn.execute(
            "SELECT ts, sleeve, value FROM equity ORDER BY ts"
        ).fetchall()
    series = {"combined": [], "position": [], "spy": []}
    for r in rows:
        if r["sleeve"] in series:
            series[r["sleeve"]].append({"ts": r["ts"], "value": r["value"]})
    return series


@app.get("/api/trends")
def trends():
    try:
        return {"ok": True, **regime_and_targets()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.post("/api/control")
def control(body: ControlIn):
    if body.paused is not None:
        flag = "1" if body.paused else "0"
        set_setting("position_paused", flag)
        set_setting("master_kill", flag)
    elif body.master is not None:
        set_setting("master_kill", "1" if body.master else "0")
    return _overview()


@app.post("/api/cash")
def cash(body: CashIn):
    broker = get_broker()
    sleeve = body.sleeve if body.sleeve in ("position", "day") else "position"
    try:
        if body.action == "add":
            return contribute(body.amount, invest=False) | {"overview": _overview()}
        if body.action == "set":
            current = broker.cash(sleeve)
            delta = body.amount - current
            broker.set_cash(sleeve, body.amount)
            if delta:
                try:
                    basis = float(get_setting("contributed") or config.STARTING_CASH)
                except ValueError:
                    basis = config.STARTING_CASH
                set_setting("contributed", str(max(0.0, basis + delta)))
            log_event("cash", f"set {sleeve}={body.amount:.2f}")
            return {"ok": True, "cash": body.amount, "overview": _overview()}
        if body.action == "deposit":
            return contribute(body.amount, invest=True) | {"overview": _overview()}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    raise HTTPException(400, "action must be add, set, or deposit")


@app.post("/api/transfer")
def transfer(body: TransferIn):
    try:
        get_broker().transfer(body.src, body.dst, body.amount)
        log_event("cash", f"transfer {body.amount:.2f} {body.src}->{body.dst}")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _overview()


@app.post("/api/order")
def order(body: OrderIn):
    broker = get_broker()
    symbol = body.symbol.strip().upper()
    side = body.side.strip().lower()
    if side not in ("buy", "sell"):
        raise HTTPException(400, "side must be buy or sell")
    quotes = quotes_now()
    px = quotes.get(symbol) or last_close(symbol)
    if not px:
        raise HTTPException(400, f"no price for {symbol}")
    qty = body.qty
    if qty is None:
        if not body.amount:
            raise HTTPException(400, "qty or amount required")
        qty = body.amount / px
    try:
        res = broker.submit("position", symbol, side, float(qty), px, "manual")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    log_event("order", f"{side} {res.qty:.4f} {symbol} @ {res.price}")
    return {"ok": True, "fill": res.__dict__, "overview": _overview()}


@app.post("/api/run/position")
def run_position():
    return rebalance(force=True)


@app.post("/api/run/seed")
def run_seed():
    start_seed()
    return {"ok": True, "seed_status": "running"}
