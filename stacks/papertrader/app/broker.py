from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from . import config
from .clock import iso
from .db import add_fill, db, set_setting


@dataclass
class OrderResult:
    client_order_id: str
    symbol: str
    side: str
    qty: float
    price: float
    status: str
    note: str = ""


class Broker(Protocol):
    name: str

    def submit(self, sleeve: str, symbol: str, side: str, qty: float, price: float, note: str = "") -> OrderResult: ...
    def positions(self, sleeve: str) -> list[dict]: ...
    def cash(self, sleeve: str) -> float: ...


def buy_px(price: float) -> float:
    return round(price * (1 + config.SPREAD), 4)


def sell_px(price: float) -> float:
    return round(price * (1 - config.SPREAD), 4)


class SimBroker:
    name = "sim"

    def submit(self, sleeve: str, symbol: str, side: str, qty: float, price: float, note: str = "") -> OrderResult:
        qty = abs(float(qty))
        if qty <= 0 or price <= 0:
            raise ValueError("qty and price must be positive")
        side = side.lower()
        fill_price = buy_px(price) if side == "buy" else sell_px(price)
        notional = qty * fill_price
        client_id = f"{sleeve[:3].upper()}-{symbol}-{iso().replace(':', '')}"
        with db() as conn:
            sleeve_row = conn.execute("SELECT cash FROM sleeves WHERE name=?", (sleeve,)).fetchone()
            if not sleeve_row:
                raise ValueError(f"unknown sleeve {sleeve}")
            cash = float(sleeve_row["cash"])
            pos = conn.execute(
                "SELECT qty, avg_price FROM positions WHERE sleeve=? AND symbol=?",
                (sleeve, symbol),
            ).fetchone()
            held = float(pos["qty"]) if pos else 0.0
            avg = float(pos["avg_price"]) if pos else 0.0
            if side == "buy":
                if cash < notional:
                    qty = cash / fill_price
                    notional = qty * fill_price
                    if qty <= 0:
                        raise ValueError("insufficient cash")
                new_qty = held + qty
                new_avg = ((held * avg) + notional) / new_qty if new_qty else 0.0
                cash -= notional
                conn.execute(
                    """INSERT INTO positions(sleeve, symbol, qty, avg_price, opened_at)
                       VALUES (?,?,?,?,?)
                       ON CONFLICT(sleeve, symbol) DO UPDATE SET qty=?, avg_price=?""",
                    (sleeve, symbol, new_qty, new_avg, iso(), new_qty, new_avg),
                )
            else:
                if held <= 0:
                    raise ValueError(f"no position in {symbol}")
                qty = min(qty, held)
                notional = qty * fill_price
                cash += notional
                remain = held - qty
                if remain < 1e-8:
                    conn.execute("DELETE FROM positions WHERE sleeve=? AND symbol=?", (sleeve, symbol))
                else:
                    conn.execute(
                        "UPDATE positions SET qty=? WHERE sleeve=? AND symbol=?",
                        (remain, sleeve, symbol),
                    )
            conn.execute("UPDATE sleeves SET cash=? WHERE name=?", (cash, sleeve))
        add_fill(sleeve, symbol, side, qty, fill_price, client_id, note)
        return OrderResult(client_id, symbol, side, qty, fill_price, "filled", note)

    def add_cash(self, sleeve: str, amount: float) -> float:
        amount = float(amount)
        with db() as conn:
            row = conn.execute("SELECT cash FROM sleeves WHERE name=?", (sleeve,)).fetchone()
            if not row:
                raise ValueError(f"unknown sleeve {sleeve}")
            cash = float(row["cash"]) + amount
            if cash < 0:
                raise ValueError("cash would go negative")
            conn.execute("UPDATE sleeves SET cash=? WHERE name=?", (cash, sleeve))
        return cash

    def set_cash(self, sleeve: str, amount: float) -> float:
        amount = float(amount)
        if amount < 0:
            raise ValueError("cash cannot be negative")
        with db() as conn:
            row = conn.execute("SELECT cash FROM sleeves WHERE name=?", (sleeve,)).fetchone()
            if not row:
                raise ValueError(f"unknown sleeve {sleeve}")
            conn.execute("UPDATE sleeves SET cash=? WHERE name=?", (amount, sleeve))
        return amount

    def transfer(self, src: str, dst: str, amount: float) -> None:
        amount = float(amount)
        if amount <= 0:
            raise ValueError("amount must be positive")
        with db() as conn:
            srow = conn.execute("SELECT cash FROM sleeves WHERE name=?", (src,)).fetchone()
            drow = conn.execute("SELECT cash FROM sleeves WHERE name=?", (dst,)).fetchone()
            if not srow or not drow:
                raise ValueError("unknown sleeve")
            sc = float(srow["cash"])
            if sc < amount:
                raise ValueError("insufficient cash")
            conn.execute("UPDATE sleeves SET cash=? WHERE name=?", (sc - amount, src))
            conn.execute("UPDATE sleeves SET cash=? WHERE name=?", (float(drow["cash"]) + amount, dst))

    def positions(self, sleeve: str) -> list[dict]:
        with db() as conn:
            rows = conn.execute(
                "SELECT symbol, qty, avg_price, stop, target, opened_at FROM positions WHERE sleeve=? ORDER BY symbol",
                (sleeve,),
            ).fetchall()
        return [dict(r) for r in rows]

    def cash(self, sleeve: str) -> float:
        with db() as conn:
            row = conn.execute("SELECT cash FROM sleeves WHERE name=?", (sleeve,)).fetchone()
        return float(row["cash"]) if row else 0.0

    def set_stops(self, sleeve: str, symbol: str, stop: float | None, target: float | None) -> None:
        with db() as conn:
            conn.execute(
                "UPDATE positions SET stop=?, target=? WHERE sleeve=? AND symbol=?",
                (stop, target, sleeve, symbol),
            )


class AlpacaBroker(SimBroker):
    """Local sleeve ledger stays source of truth. Alpaca paper is a best-effort mirror."""

    name = "alpaca-paper"

    def __init__(self) -> None:
        from alpaca.trading.client import TradingClient

        self._client = TradingClient(config.ALPACA_KEY, config.ALPACA_SECRET, paper=config.ALPACA_PAPER)
        self.name = "alpaca-paper" if config.ALPACA_PAPER else "alpaca-live"

    def submit(self, sleeve: str, symbol: str, side: str, qty: float, price: float, note: str = "") -> OrderResult:
        result = super().submit(sleeve, symbol, side, qty, price, note)
        try:
            from alpaca.trading.enums import OrderSide, TimeInForce
            from alpaca.trading.requests import MarketOrderRequest

            req = MarketOrderRequest(
                symbol=symbol,
                qty=round(result.qty, 4),
                side=OrderSide.BUY if result.side == "buy" else OrderSide.SELL,
                time_in_force=TimeInForce.DAY,
                client_order_id=result.client_order_id[:48],
            )
            self._client.submit_order(req)
            result.note = (result.note + " alpaca-mirrored").strip()
        except Exception as exc:
            result.note = (result.note + f" alpaca-mirror-failed:{exc}").strip()
        return result


_broker: Broker | None = None


def get_broker() -> Broker:
    global _broker
    if _broker is not None:
        return _broker
    if config.alpaca_configured() and config.ALPACA_PAPER:
        try:
            _broker = AlpacaBroker()
            set_setting("broker", _broker.name)
            return _broker
        except Exception:
            pass
    _broker = SimBroker()
    set_setting("broker", _broker.name)
    return _broker


def mark_to_market(sleeve: str, quotes: dict[str, float]) -> float:
    broker = get_broker()
    total = broker.cash(sleeve)
    for pos in broker.positions(sleeve):
        px = quotes.get(pos["symbol"])
        if px is None:
            px = pos["avg_price"]
        total += float(pos["qty"]) * float(px)
    return total


def combined_equity(quotes: dict[str, float]) -> dict[str, float]:
    pos = mark_to_market("position", quotes)
    day = mark_to_market("day", quotes)
    return {"position": pos, "day": day, "combined": pos + day}
