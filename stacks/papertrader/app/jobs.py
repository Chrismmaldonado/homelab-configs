from __future__ import annotations

import threading
import traceback

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from . import config
from .broker import combined_equity, get_broker
from .clock import CT, ET, in_regular_hours, iso, is_session_day, session_phase
from .db import db, get_setting, init_db, log_event, set_setting
from .day import flatten, tick
from .governors import enable_sub25k, evaluate as run_governors
from .marketdata import fetch_daily, last_close, live_price, save_daily_bars, snapshot_equity
from .notify import notify
from .position import backtest_position, contribute, rebalance
from .universe import position_universe

_scheduler: BackgroundScheduler | None = None
_seed_lock = threading.Lock()


def quotes_now() -> dict[str, float]:
    broker = get_broker()
    symbols = set(config.BOOK_SYMBOLS)
    symbols.add("SPY")
    for sleeve in ("day", "position"):
        for p in broker.positions(sleeve):
            symbols.add(p["symbol"])
    out = {}
    for s in symbols:
        px = live_price(s)
        if px:
            out[s] = px
    return out


def snapshot() -> dict[str, float]:
    eq = combined_equity(quotes_now())
    spy = last_close("SPY")
    spy0 = get_setting("spy_start")
    if spy and spy0:
        try:
            eq["spy"] = config.STARTING_CASH * (spy / float(spy0))
        except ValueError:
            pass
    snapshot_equity(eq)
    run_governors()
    return eq


def seed_worker() -> None:
    if not _seed_lock.acquire(blocking=False):
        return
    try:
        set_setting("seed_status", "running")
        set_setting("seed_detail", "downloading book")
        frames = fetch_daily(position_universe(), years=2)
        n = save_daily_bars(frames)
        set_setting("seed_detail", f"saved {n} bars, running backtest")
        from .marketdata import load_panel

        panel = load_panel(list(frames.keys()) or position_universe())
        backtest_position(panel)
        snapshot()
        set_setting("seed_status", "done")
        set_setting("seed_detail", f"ready bars={n} symbols={len(frames)}")
        set_setting("book_dca_seeded", "1")
        log_event("seed", f"complete symbols={len(frames)} bars={n}")
        notify("Trades ready", f"{len(frames)} symbols")
    except Exception as exc:
        set_setting("seed_status", "error")
        set_setting("seed_detail", str(exc))
        log_event("seed", f"failed: {exc}\n{traceback.format_exc()}")
    finally:
        _seed_lock.release()


def start_seed() -> None:
    threading.Thread(target=seed_worker, daemon=True, name="paper-seed").start()


def job_day_tick() -> None:
    if not is_session_day() or not in_regular_hours():
        return
    if get_setting("master_kill") == "1" or get_setting("day_paused") == "1":
        return
    try:
        result = tick()
        log_event("day", f"tick {result}")
    except Exception as exc:
        log_event("day", f"tick failed: {exc}")


def job_flatten() -> None:
    if not is_session_day():
        return
    try:
        sold = flatten("scheduled-flatten")
        snapshot()
        if sold:
            notify("Day flattened", f"Closed {', '.join(sold)}")
    except Exception as exc:
        log_event("day", f"flatten failed: {exc}")


def job_position() -> None:
    if not is_session_day():
        return
    if get_setting("master_kill") == "1" or get_setting("position_paused") == "1":
        return
    try:
        set_setting("seed_detail", "refreshing daily bars")
        frames = fetch_daily(position_universe(), years=2)
        save_daily_bars(frames)
        result = rebalance()
        snapshot()
        log_event("position", f"eod {result.get('ok')} targets={result.get('info', {}).get('targets')}")
    except Exception as exc:
        log_event("position", f"eod failed: {exc}")


def job_snapshot() -> None:
    try:
        snapshot()
    except Exception as exc:
        log_event("sys", f"snapshot failed: {exc}")


def job_contribute() -> None:
    if not is_session_day():
        return
    if get_setting("master_kill") == "1":
        return
    try:
        result = contribute(config.MONTHLY_CONTRIBUTION, invest=True)
        log_event("cash", f"monthly {result}")
        notify("Deposit", f"${config.MONTHLY_CONTRIBUTION:.0f}")
    except Exception as exc:
        log_event("cash", f"monthly failed: {exc}")


def migrate_single_book() -> None:
    if get_setting("book_dca_v1") == "1":
        return
    broker = get_broker()
    day_cash = broker.cash("day")
    if day_cash > 0:
        broker.transfer("day", "position", day_cash)
    for p in list(broker.positions("day")):
        px = live_price(p["symbol"]) or last_close(p["symbol"]) or float(p["avg_price"])
        try:
            broker.submit("day", p["symbol"], "sell", float(p["qty"]), px, "sweep")
        except Exception:
            pass
        leftover = broker.cash("day")
        if leftover > 0:
            broker.transfer("day", "position", leftover)
    set_setting("day_paused", "1")
    set_setting("book_dca_v1", "1")
    log_event("sys", "switched to single DCA book")


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler:
        return _scheduler
    sched = BackgroundScheduler(timezone=CT)
    sched.add_job(job_day_tick, IntervalTrigger(minutes=1, timezone=ET), id="day-tick", replace_existing=True)
    sched.add_job(job_snapshot, IntervalTrigger(seconds=15, timezone=ET), id="live-snap", replace_existing=True)
    sched.add_job(
        job_flatten,
        CronTrigger(hour=14, minute=45, day_of_week="mon-fri", timezone=CT),
        id="day-flatten",
        replace_existing=True,
    )
    sched.add_job(
        job_position,
        CronTrigger(hour=15, minute=30, day_of_week="mon-fri", timezone=CT),
        id="position-eod",
        replace_existing=True,
    )
    sched.add_job(
        job_contribute,
        CronTrigger(day=1, hour=9, minute=40, timezone=CT),
        id="monthly-deposit",
        replace_existing=True,
    )
    sched.start()
    _scheduler = sched
    log_event("sys", f"scheduler started {iso()}")
    return sched


def boot() -> None:
    init_db()
    if config.LIVE_TRADING:
        log_event(
            "sys",
            "LIVE_TRADING=true was set, but no live broker adapter is enabled. Staying paper. Do not fund this.",
        )
        set_setting("live_requested", "1")
        set_setting("live_enabled", "0")
    else:
        set_setting("live_requested", "0")
        set_setting("live_enabled", "0")
    get_broker()
    enable_sub25k()
    migrate_single_book()
    start_scheduler()
    if get_setting("book_dca_seeded") != "1" or get_setting("seed_status") != "done":
        start_seed()
    else:
        snapshot()
