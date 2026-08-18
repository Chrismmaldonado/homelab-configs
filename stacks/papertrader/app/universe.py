from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import httpx

from . import config

FALLBACK_SP500 = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "GOOG", "META", "BRK-B", "AVGO", "TSLA",
    "JPM", "WMT", "LLY", "V", "MA", "XOM", "UNH", "ORCL", "COST", "HD",
    "PG", "NFLX", "JNJ", "ABBV", "BAC", "CRM", "KO", "CVX", "TMUS", "WFC",
    "AMD", "PEP", "CSCO", "LIN", "ADBE", "TMO", "MCD", "DIS", "ABT", "GE",
    "INTU", "IBM", "QCOM", "AMAT", "NOW", "VZ", "TXN", "CAT", "AXP", "ISRG",
    "PM", "MS", "GS", "BKNG", "NEE", "PFE", "RTX", "SPGI", "LOW", "T",
    "UNP", "PGR", "HON", "BLK", "SYK", "AMGN", "PLTR", "CMCSA", "C", "BA",
    "TJX", "ADP", "DE", "ETN", "VRTX", "PANW", "COP", "BMY", "GILD", "ADI",
    "MMC", "SBUX", "LRCX", "CB", "MDT", "SCHW", "SO", "PLD", "MO", "AMT",
    "FI", "ICE", "DUK", "ELV", "CI", "EQIX", "SHW", "CME", "KLAC", "PH",
    "WELL", "WM", "CDNS", "SNPS", "CTAS", "ITW", "MCK", "TT", "MCO", "APH",
    "USB", "PNC", "AJG", "CL", "ZTS", "EOG", "TDG", "MSI", "ORLY", "CSX",
    "NOC", "BDX", "ECL", "APD", "HCA", "PYPL", "AON", "NSC", "CARR", "EMR",
    "FDX", "SLB", "PSX", "TGT", "GM", "F", "NKE", "CVS", "MRNA", "ABNB",
]

_SP500_URL = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/master/data/constituents.csv"
_CACHE = Path(__file__).parent / "data" / "sp500.json"


def _normalize(sym: str) -> str:
    return sym.strip().upper().replace(".", "-")


def load_sp500() -> list[str]:
    cached = _read_cache()
    if cached:
        return cached
    fetched = _fetch_github()
    if fetched:
        _write_cache(fetched)
        return fetched
    return list(FALLBACK_SP500)


def etfs() -> list[str]:
    return list(config.ETFS)


def position_universe() -> list[str]:
    names = list(config.BOOK_SYMBOLS) + ["SPY"]
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _read_cache() -> list[str]:
    if not _CACHE.exists():
        return []
    try:
        data = json.loads(_CACHE.read_text(encoding="utf-8"))
        return [_normalize(x) for x in data if x]
    except Exception:
        return []


def _write_cache(tickers: list[str]) -> None:
    _CACHE.parent.mkdir(parents=True, exist_ok=True)
    _CACHE.write_text(json.dumps(tickers), encoding="utf-8")


def _fetch_github() -> list[str]:
    try:
        r = httpx.get(_SP500_URL, timeout=20, follow_redirects=True)
        r.raise_for_status()
        reader = csv.DictReader(io.StringIO(r.text))
        out = []
        for row in reader:
            raw = row.get("Symbol") or row.get("symbol") or ""
            if raw:
                out.append(_normalize(raw))
        return out
    except Exception:
        return []
