#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fx_official.py
#  z251 - OFFICIAL FX: THE FALLBACK WHEN TRAPP2-1 IS OUT (build order #23, data resilience).
#
#  Why: every exchange rate in Valuatio came from TRAPP2-1 (data/fx/rates.json every 15 min, data/history/<PAIR>=X.json),
#  which runs on the owner's computer since GitHub disabled the repository (11-24). When that computer is off:
#    * the app converted foreign listings with a hard-coded June-2026 table (app.js FX_USD_PER_FALLBACK - six months old,
#      undated on screen);
#    * the bot priced only USD rows - a held foreign position or FX:<CCY> trade had no price;
#    * charts of FX pairs TRAPP2-1 never publishes missed on every visit (the 12-22 1020 ET report: 25 TRAPP2-1 files on
#      neither the mirror nor GitHub - EURGBP=X, AUDJPY=X, USDBRL=X, EURAUD=X, GBPCHF=X, USDKRW=X, USDZAR=X ...).
#
#  What: the European Central Bank's euro foreign exchange reference rates - official, free, one file with every working
#  day since 1999 for ~30 currencies, fixed at 14:15 CET (https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip).
#  Every currency's US-dollar rate is the ECB's USD per euro over its own units per euro (one fixing, so the crosses are
#  consistent); TWD and LKR, which the ECB doesn't fix, come from the Federal Reserve's H.10 noon rates in New York
#  (FRED DEXTAUS, DEXSLUS). FRED's H.10 series are also the CHECK: each currency the Fed fixes is compared with the ECB's on
#  the latest day both have - more than 1 % apart is flagged (the two fixings are hours apart, so a few tenths is normal).
#
#  Writes (only when something changed):
#    data/fx/official.json        rates {CCY: {usdPer, perUsd, pair, date, fixedAt, src}} in the shape of TRAPP2-1's
#                                 rates.json entries (usdPer = US dollars per unit), + the check + the history index
#    data/fx/history/<PAIR>.json  {"ticker", "src", "history": [[date, rate], ...]} from 2016 for the 28 pairs the app lists
#                                 (majors, crosses, emerging) - the app's normalizeHistoryArray and the bot both read it
#  Readers: the app (rates when TRAPP2-1's are older or missing - newer wins; FX pair charts after TRAPP2-1's file), the
#  bot (load_fx newer-wins; FX:<CCY> priced but not opened on a once-a-day fixing; its FX history after TRAPP2-1's).
#  Run: python pipeline/fx_official.py   (FRED_API_KEY optional - without it FRED's public CSV is read; no FRED, no check)
# ============================================================
import io
import json
import math
import os
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

BUILD = "z251"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "fx" / "official.json"
HIST_DIR = ROOT / "data" / "fx" / "history"
ECB_ZIP = os.environ.get("FX_ECB_URL") or "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
HIST_FROM = "2016-01-01"
CHECK_TOL = 0.01                 # the ECB (14:15 CET) and the Fed (noon New York) more than 1 % apart: a data problem
UA = "TRAPP2-ANALYTICS fx-official (github.com/TheMostLocal)"

# The pairs the app lists (app.js PRIMED_REFERENCE_TICKERS, "World currencies"), Yahoo's convention: ABCXYZ=X is XYZ per ABC.
PAIRS = [
    "EURUSD=X", "GBPUSD=X", "USDJPY=X", "USDCHF=X", "AUDUSD=X", "NZDUSD=X", "USDCAD=X",
    "EURGBP=X", "EURJPY=X", "GBPJPY=X", "EURCHF=X", "AUDJPY=X", "EURAUD=X", "GBPCHF=X",
    "USDMXN=X", "USDBRL=X", "USDINR=X", "USDCNY=X", "USDKRW=X", "USDZAR=X", "USDTRY=X",
    "USDSGD=X", "USDHKD=X", "USDSEK=X", "USDNOK=X", "USDPLN=X", "USDTHB=X", "USDIDR=X",
]
QUOTED_PER_UNIT = ("EUR", "GBP", "AUD", "NZD")          # quoted as USD per unit (EURUSD=X); the rest as units per USD

# FRED H.10 (Federal Reserve, noon buying rates in New York): series id, and whether it is units per USD (invert).
FRED_H10 = {
    "EUR": ("DEXUSEU", False), "GBP": ("DEXUSUK", False), "AUD": ("DEXUSAL", False), "NZD": ("DEXUSNZ", False),
    "JPY": ("DEXJPUS", True), "CHF": ("DEXSZUS", True), "CAD": ("DEXCAUS", True), "CNY": ("DEXCHUS", True),
    "HKD": ("DEXHKUS", True), "INR": ("DEXINUS", True), "KRW": ("DEXKOUS", True), "MXN": ("DEXMXUS", True),
    "BRL": ("DEXBZUS", True), "ZAR": ("DEXSFUS", True), "SGD": ("DEXSIUS", True), "SEK": ("DEXSDUS", True),
    "NOK": ("DEXNOUS", True), "DKK": ("DEXDNUS", True), "THB": ("DEXTHUS", True), "MYR": ("DEXMAUS", True),
    "TWD": ("DEXTAUS", True), "LKR": ("DEXSLUS", True),
}
FRED_ONLY = ("TWD", "LKR")                              # not ECB reference currencies


def log(msg):
    print(msg, flush=True)


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x > 0 else None


# ------------------------------------------------------------------------------------------------ sources
def parse_ecb_csv(text):
    """eurofxref-hist.csv -> {date: {CCY: units per euro}}. Header 'Date,USD,JPY,...'; 'N/A' or blank where a currency
    wasn't fixed (a currency that joined the euro, a suspended one - RUB since 03-2022)."""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return {}
    head = [h.strip() for h in lines[0].lstrip("\ufeff").split(",")]
    if not head or head[0].lower() != "date":
        raise ValueError("not the ECB's reference-rate CSV (no Date column)")
    out = {}
    for ln in lines[1:]:
        cells = [c.strip() for c in ln.split(",")]
        d = cells[0][:10] if cells else ""
        if len(d) != 10:
            continue
        row = {}
        for ccy, v in zip(head[1:], cells[1:]):
            x = _f(v) if ccy and v not in ("", "N/A") else None
            if x is not None:
                row[ccy.upper()] = x
        if row.get("USD"):
            out[d] = row
    return out


def fetch_ecb(get=None, tries=3):
    """The ECB's full history (zip) -> {date: {CCY: units per euro}}."""
    get = get or _get_bytes
    last = None
    for k in range(tries):
        try:
            raw = get(ECB_ZIP)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
                return parse_ecb_csv(z.read(name).decode("utf-8", "replace"))
        except Exception as e:                           # noqa: BLE001 - network, a changed file
            last = e
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"ECB reference rates not read: {type(last).__name__}: {last}")


def _get_bytes(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_fred(ccys, fetch=None):
    """{CCY: [[date, usdPer], ...]} from FRED's H.10 series (warning_series' FRED client: the API with FRED_API_KEY, else
    the public CSV). A series that fails is left out - the check skips it."""
    if fetch is None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import warning_series as ws                      # noqa: E402
        os.environ.setdefault("WARNING_START", "2025-01-01")
        key = (os.environ.get("FRED_API_KEY") or "").strip()
        ws.START = "2025-01-01"

        def fetch(sid):
            rows, _src = ws.fetch(sid, key)
            return rows
    out = {}
    for ccy in ccys:
        sid, inv = FRED_H10[ccy]
        try:
            rows = fetch(sid) or []
        except Exception as e:                           # noqa: BLE001
            log(f"  FRED {sid} not read ({type(e).__name__}: {e})")
            continue
        conv = []
        for d, v in rows:
            x = _f(v)
            if x is not None:
                conv.append([str(d)[:10], (1.0 / x) if inv else x])
        if conv:
            out[ccy] = conv
    return out


# ------------------------------------------------------------------------------------------------ arithmetic
def usd_per_unit(ecb):
    """{date: {CCY: USD per unit}} from the ECB's units per euro: USD per unit = (USD per euro) / (units per euro)."""
    out = {}
    for d, row in ecb.items():
        usd_eur = row.get("USD")
        if not usd_eur:
            continue
        m = {"USD": 1.0, "EUR": usd_eur}
        for ccy, per_eur in row.items():
            if ccy not in ("USD", "EUR") and per_eur:
                m[ccy] = usd_eur / per_eur
        out[d] = m
    return out


def pair_legs(pair):
    p = str(pair).upper().replace("=X", "")
    return (p[:3], p[3:6]) if len(p) == 6 else (None, None)


def pair_rate(m, pair):
    """ABCXYZ=X = XYZ per one ABC = (USD per ABC) / (USD per XYZ), from one day's USD-per-unit map; None if a leg is missing."""
    a, b = pair_legs(pair)
    ua, ub = m.get(a), m.get(b)
    return (ua / ub) if (ua and ub) else None


def rate_pair(ccy):
    """The Yahoo pair a currency is usually quoted as (TRAPP2-1's convention)."""
    return f"{ccy}USD=X" if ccy in QUOTED_PER_UNIT else f"USD{ccy}=X"


def fixed_at(day, src):
    """When the rate was fixed, as UTC ISO: the ECB at 14:15 Frankfurt time, the Fed at noon New York time."""
    from zoneinfo import ZoneInfo
    tz, hh, mm = (("Europe/Berlin", 14, 15) if src == "ecb" else ("America/New_York", 12, 0))
    dt = datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00").replace(tzinfo=ZoneInfo(tz))
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _round(x):
    if x is None:
        return None
    mag = abs(x)
    nd = 6 if mag >= 1 else (8 if mag >= 0.001 else 10)
    return round(x, nd)


# ------------------------------------------------------------------------------------------------ the document
def build(ecb, fred, now=None):
    """-> (official.json doc, {pair: [[date, rate], ...]}). ecb: {date: {CCY: per euro}}; fred: {CCY: [[date, usdPer]]}."""
    now = now or datetime.now(timezone.utc)
    usd = usd_per_unit(ecb)
    days = sorted(usd)
    if not days:
        raise ValueError("no ECB rates")
    last = days[-1]
    rates = {}
    for ccy, up in sorted(usd[last].items()):
        if ccy == "USD":
            continue
        rates[ccy] = {"usdPer": _round(up), "perUsd": _round(1.0 / up), "pair": rate_pair(ccy), "date": last,
                      "fixedAt": fixed_at(last, "ecb"), "src": "ECB euro reference rate (via USD per euro)"}
    for ccy in FRED_ONLY:                                # the Fed's noon rate where the ECB has none
        rows = fred.get(ccy) or []
        if rows:
            d, up = rows[-1]
            rates[ccy] = {"usdPer": _round(up), "perUsd": _round(1.0 / up), "pair": rate_pair(ccy), "date": d,
                          "fixedAt": fixed_at(d, "fed"), "src": f"Federal Reserve H.10 noon rate (FRED {FRED_H10[ccy][0]})"}
    check, fails = {}, []
    for ccy, rows in sorted(fred.items()):
        if ccy in FRED_ONLY or not rows:
            continue
        fd = {d: v for d, v in rows}
        both = [d for d in days[-15:] if d in fd and usd[d].get(ccy)]
        if not both:
            check[ccy] = {"ok": None, "note": "no common day in the last 15 ECB days"}
            continue
        d = both[-1]
        e, f = usd[d][ccy], fd[d]
        diff = e / f - 1
        ok = abs(diff) <= CHECK_TOL
        check[ccy] = {"date": d, "ecb": _round(e), "fed": _round(f), "diffPct": round(diff * 100, 3), "ok": ok,
                      "series": FRED_H10[ccy][0]}
        if not ok:
            fails.append(ccy)
    hist, index = {}, {}
    for pair in PAIRS:
        rows = []
        for d in days:
            if d < HIST_FROM:
                continue
            r = pair_rate(usd[d], pair)
            if r:
                rows.append([d, _round(r)])
        if rows:
            hist[pair] = rows
            index[pair] = {"n": len(rows), "from": rows[0][0], "last": rows[-1], "file": f"data/fx/history/{pair}.json"}
    doc = {
        "build": BUILD, "asOf": now.isoformat(timespec="seconds").replace("+00:00", "Z"), "latestDate": last,
        "source": ("European Central Bank euro foreign exchange reference rates (14:15 CET, every TARGET working day), "
                   "https://www.ecb.europa.eu/stats/eurofxref/ - USD per unit = USD per euro / units per euro; TWD and LKR "
                   "from the Federal Reserve H.10 noon rates (FRED). Check: FRED H.10, flagged beyond 1 %."),
        "rates": rates, "check": check, "checkFails": fails,
        "history": {"from": HIST_FROM, "pairs": index},
        "note": ("The fallback for TRAPP2-1's data/fx/rates.json and FX pair histories (z251): the app and the bot take "
                 "whichever rate is newer; a daily fixing is not a live quote, so the bot prices FX:<CCY> from it but "
                 "doesn't open a trade on it."),
    }
    return doc, hist


def write_if_changed(path, obj, ignore=("asOf",)):
    path = Path(path)
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                                    # noqa: BLE001
        old = None
    strip = (lambda d: {k: v for k, v in d.items() if k not in ignore}) if isinstance(obj, dict) else (lambda d: d)
    if isinstance(old, type(obj)) and strip(old) == json.loads(json.dumps(strip(obj))):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    return True


def main(argv=None, ecb_fetch=None, fred_fetch=None, now=None):
    try:
        ecb = ecb_fetch() if ecb_fetch else fetch_ecb()
    except Exception as e:                               # noqa: BLE001 - keep yesterday's files: dated, still the best we have
        log(f"::warning::{e} - data/fx left as it was")
        return 0
    try:
        fred = fred_fetch() if fred_fetch else fetch_fred(sorted(FRED_H10))
    except Exception as e:                               # noqa: BLE001
        log(f"::warning::FRED H.10 not read ({type(e).__name__}: {e}) - no check, no TWD / LKR")
        fred = {}
    doc, hist = build(ecb, fred, now)
    n = sum(write_if_changed(HIST_DIR / f"{p}.json", {"ticker": p, "src": "ECB euro reference rates (z251)", "history": rows},
                             ignore=()) for p, rows in hist.items())
    w = write_if_changed(OUT, doc)
    log(f"official FX {doc['latestDate']}: {len(doc['rates'])} currencies, {len(hist)} pair histories ({n} changed); "
        f"check vs FRED H.10: {sum(1 for c in doc['check'].values() if c.get('ok'))} ok, {len(doc['checkFails'])} beyond 1 %"
        + (f" ({', '.join(doc['checkFails'])})" if doc["checkFails"] else "") + f" · {'wrote' if w else 'unchanged'} {OUT}")
    for c in doc["checkFails"]:
        x = doc["check"][c]
        log(f"::warning::FX check {c} {x['date']}: ECB {x['ecb']} vs Fed {x['fed']} USD per unit ({x['diffPct']:+.2f} %)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
