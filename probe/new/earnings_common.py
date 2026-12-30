# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/earnings_common.py
#  z136 - shared helpers for the earnings pipeline (universe, per-ticker earnings, season).
# ============================================================
import json
import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "earnings"
TICK = OUT / "tickers"

# GICS sector → the eleven names and three groups used on the page (Fundstrat's grouping)
SECTOR_NAME = {
    "information technology": "Technology", "technology": "Technology",
    "consumer discretionary": "Consumer Discretionary", "consumer cyclical": "Consumer Discretionary",
    "industrials": "Industrials", "materials": "Basic Materials", "basic materials": "Basic Materials",
    "communication services": "Communication Services", "telecommunication services": "Communication Services",
    "financials": "Financials", "financial services": "Financials", "real estate": "Real Estate",
    "energy": "Energy", "health care": "Healthcare", "healthcare": "Healthcare",
    "consumer staples": "Consumer Staples", "consumer defensive": "Consumer Staples", "utilities": "Utilities",
}
GROUPS = [("Cyclicals", ["Technology", "Consumer Discretionary", "Industrials", "Basic Materials", "Communication Services"]),
          ("Near-Cyclicals", ["Financials", "Real Estate", "Energy"]),
          ("Defensives", ["Healthcare", "Consumer Staples", "Utilities"])]
SECTOR_ETF = {"Technology": "XLK", "Consumer Discretionary": "XLY", "Industrials": "XLI", "Basic Materials": "XLB",
              "Communication Services": "XLC", "Financials": "XLF", "Real Estate": "XLRE", "Energy": "XLE",
              "Healthcare": "XLV", "Consumer Staples": "XLP", "Utilities": "XLU"}


def sector_of(raw):
    return SECTOR_NAME.get(str(raw or "").strip().lower())


def yahoo_symbol(t):
    """BRK.B -> BRK-B (Yahoo's form); strips spaces / stray characters."""
    t = str(t or "").strip().upper().replace(" ", "")
    return t.replace(".", "-") if t and not t.endswith((".L", ".PA", ".T")) else t


def num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def clean(o):
    """No NaN / inf ever reaches JSON."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(clean(doc), separators=(",", ":")))
    os.replace(tmp, path)


def read(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


BOOKS = ("TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")   # z178: + TRAPP2-4
NEW_BOOKS = ("TRAPP2-5", "TRAPP2-6")   # z377: TRAPP2-4 split over three repos - a 404 from one of these is a book not filled yet, not a lost one


def read_book(book, waits=(5, 15, 40)):
    """z321 - one book's master.json rows. GitHub's file server answers 503 for a while now and then (12-26: two of the
    five books lost in one run, and the season's surprise came out at twice its size): asked again after 5, 15 and 40 s.
    A book that isn't there (404 and the like) is not asked twice. Raises when it stays unread."""
    import time
    import urllib.error
    import urllib.request
    for wait in (*waits, None):
        try:
            with urllib.request.urlopen(f"https://raw.githubusercontent.com/TheMostLocal/{book}/main/data/master.json", timeout=60) as r:
                rows = json.loads(r.read().decode())
            return rows if isinstance(rows, list) else (rows.get("rows") or [])
        except Exception as e:
            if wait is None or (isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 410, 451)):
                raise
            time.sleep(wait)


def fx_usd(path=None):
    """z354: {currency: USD per unit} from the official rates (data/fx/official.json, z310); {} without the file."""
    r = (read(path or OUT.parent / "fx" / "official.json", {}) or {}).get("rates") or {}
    return {k: num(v.get("usdPer")) for k, v in r.items() if isinstance(v, dict) and num(v.get("usdPer"))}


def eps_ccy(history, fin, ttm, price, rate=None):
    """z354: the currency of a company's EPS on file where it isn't the dollar of its listing - 'CNY' for PDD, whose four
    quarters add up to 67.57 while the ADR earned $9.07 and costs $88 (the page said "$21.04" a quarter; Banco Macro's
    pesos said "$1,281.12"). ADRs come either way - Toyota's, TSMC's and Itau's are in dollars - so the figures decide:
    the four quarters against the trailing EPS in dollars (`ttm`, the books) and against the price. `fin` = the currency
    the company reports in, `rate` = USD per unit. None = dollars, or it can't be told (EUR and GBP are too near)."""
    from math import log
    fin = str(fin or "USD").upper()
    eps = [e for e in (num(h.get("epsActual")) for h in history or []) if e is not None][-4:]
    if fin == "USD" or len(eps) < 3 or not sum(eps):
        return None
    s, price, ttm = sum(eps) * 4 / len(eps), num(price), num(ttm)
    big = abs(s) / price if price else 0                              # an earnings (or loss) yield of the share price
    if not rate:
        return fin if big > 2 else None                               # no rate on file (ARS, CLP): only what can't be dollars
    r, l = (log(s / ttm) if ttm and s / ttm > 0 else None), log(1 / rate)
    if l < log(2.5):                                                  # CAD, AUD: only a close match
        return fin if l > 0.25 and r is not None and abs(r - l) < 0.13 else None
    if big > 1 > big * rate:
        return fin
    if r is None:
        return fin if fin == "CNY" else None                          # Chinese ADRs: all but two of 40 are in yuan (measured 12-30)
    if abs(r - l) >= abs(r) * (1 if fin == "CNY" else 0.6):
        return None
    return fin if fin == "CNY" or abs(r - l) < 0.3 or (s > 0 and price and price / s < 6.5) else None


def today_ny():
    """z348: today in New York. The 2100 ET run is already tomorrow in UTC, the runner's clock."""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/New_York")).date()


def season_quarter(today=None):
    """The reporting season = the most recently completed calendar quarter (on 2026-10-20: 3Q26,
    ending 2026-09-30). Reports dated from the day after the quarter end through +100 days count."""
    d = today or today_ny()
    q = (d.month - 1) // 3                        # current quarter index 0..3
    y = d.year
    if q == 0:
        y, q = y - 1, 4
    end_month = q * 3
    end = (date(y, end_month % 12 + 1, 1) if end_month < 12 else date(y + 1, 1, 1)) - timedelta(days=1)
    return {"label": f"{q}Q{str(y)[2:]}", "end": end.isoformat(), "from": (end + timedelta(days=1)).isoformat(),
            "to": (end + timedelta(days=100)).isoformat()}
