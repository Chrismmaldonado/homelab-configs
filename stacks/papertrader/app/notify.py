from __future__ import annotations

import httpx

from . import config
from .clock import iso
from .db import log_event


def notify(title: str, message: str, tags: str = "chart_with_upwards_trend", priority: str = "default") -> None:
    if not (config.NTFY_URL and config.NTFY_TOPIC and config.NTFY_TOKEN):
        return
    url = config.NTFY_URL.rstrip("/") + "/" + config.NTFY_TOPIC
    try:
        httpx.post(
            url,
            content=message.encode(),
            headers={
                "Authorization": f"Bearer {config.NTFY_TOKEN}",
                "Title": title,
                "Priority": priority,
                "Tags": tags,
            },
            timeout=10,
        )
    except Exception as exc:
        log_event("ntfy", f"notify failed: {exc}")


def fill_alert(sleeve: str, side: str, symbol: str, qty: float, price: float) -> None:
    notify(
        f"Paper {sleeve}: {side.upper()} {symbol}",
        f"{iso()}  {side} {qty:.4f} {symbol} @ {price:.4f}  (paper only)",
        tags="moneybag" if side == "buy" else "outbox_tray",
    )


def halt_alert(message: str) -> None:
    notify("Paper day sleeve HALTED", message, tags="rotating_light", priority="high")
