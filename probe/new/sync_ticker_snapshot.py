#!/usr/bin/env python3
"""
sync_ticker_snapshot.py — build the flat `ticker_snapshot` table from GitHub.

Reads the data that already lives in the repos:
  - TRAPP2/data/master.json        (US equities + ETFs, ~336 rows)
  - TRAPP2-2/data/master.json      (more US equities, ~260 rows)
  - TRAPP2-1/data/master.json      (FX / crypto / futures / foreign — optional)
  - TRAPP2-ANALYTICS/data/research_grades.json  (overall + per-category grades)
  - TRAPP2/data/signals.json       (engine signal consensus — optional)

…merges them per ticker into ONE denormalized row, and upserts to Supabase so
the app/brain/bot can screen with plain SQL instead of downloading fat JSON.

GitHub stays the source of truth + history; this is a read-optimized projection.

Stdlib only (urllib + json). No pip installs. Designed to run in a GitHub Action
with two secrets already present in your repos:
    SUPABASE_URL          e.g. https://xxxx.supabase.co
    SUPABASE_SERVICE_ROLE the service-role key (bypasses RLS for writes)

Run locally:
    SUPABASE_URL=... SUPABASE_SERVICE_ROLE=... python3 sync_ticker_snapshot.py
"""

try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import json
import os
import sys
import time
import urllib.request
import urllib.error

# Repo owner — resolved at runtime so the pipeline follows the repos to any
# GitHub account. Actions sets GITHUB_REPOSITORY_OWNER automatically;
# VALUATIO_OWNER (repo variable/env) overrides; TheMostLocal is the fallback.
_GH_OWNER = (__import__("os").environ.get("VALUATIO_OWNER")
             or __import__("os").environ.get("GITHUB_REPOSITORY_OWNER")
             or "TheMostLocal").strip()

# ---- config ---------------------------------------------------------------
RAW = f"https://raw.githubusercontent.com/{_GH_OWNER}"
MASTER_SOURCES = [
    (f"{RAW}/TRAPP2/main/data/master.json", "TRAPP2"),
    (f"{RAW}/TRAPP2-2/main/data/master.json", "TRAPP2-2"),
    (f"{RAW}/TRAPP2-1/main/data/master.json", "TRAPP2-1"),  # non-equities; 404 is fine
    (f"{RAW}/TRAPP2-3/main/data/master.json", "TRAPP2-3"),  # ~200 equities not in TRAPP2/-2
    (f"{RAW}/TRAPP2-4/main/data/master.json", "TRAPP2-4"),  # z178: ~1,600 NYSE equities that weren't in the app
    (f"{RAW}/TRAPP2-5/main/data/master.json", "TRAPP2-5"),  # z377: TRAPP2-4 split over three repos
    (f"{RAW}/TRAPP2-6/main/data/master.json", "TRAPP2-6"),  # z377
]
GRADES_URL = f"{RAW}/TRAPP2-ANALYTICS/main/data/research_grades.json"
SIGNALS_URL = f"{RAW}/TRAPP2/main/data/signals.json"

# ---- Supabase credentials (same block in every Valuatio sync script) --------
# Picks whichever configured key is actually a SERVICE key (legacy JWT with
# role=service_role, or a new sb_secret_ key), so a wrong value in ONE of the
# two secret names can't silently downgrade writes to anon. Never prints keys.
import base64 as _sb_b64, json as _sb_json, os as _sb_os, re as _sb_re
def _sb_auth(key):
    """z345 (STATUS ⏰ 168 (a)): Supabase's new keys (sb_secret_... / sb_publishable_...) are not JWTs and go on the `apikey`
    header only. A legacy JWT key also goes on `Authorization: Bearer`, exactly as before - today's requests don't change,
    and a new key works the day it is swapped into the secret."""
    h = {"apikey": key}
    if isinstance(key, str) and key.startswith("eyJ") and key.count(".") == 2:
        h["Authorization"] = f"Bearer {key}"
    return h


def _sb_claims(k):
    try:
        seg = k.split(".")[1]; seg += "=" * (-len(seg) % 4)
        return _sb_json.loads(_sb_b64.urlsafe_b64decode(seg))
    except Exception:
        return {}
def _sb_kind(k):
    k = (k or "").strip()
    if not k: return "missing"
    if k.startswith("sb_secret_"): return "secret"
    if k.startswith("sb_publishable_"): return "publishable"
    if k.count(".") == 2: return _sb_claims(k).get("role") or "jwt(no role)"
    return "unrecognized"
def _sb_url():
    u = (_sb_os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    return _sb_re.sub(r"/rest/v1$", "", u)
def _sb_pick_key():
    names = ("SUPABASE_SERVICE_ROLE", "SUPABASE_SERVICE_KEY", "SUPABASE_KEY", "SUPABASE_ANON_KEY")
    vals = [(n, (_sb_os.environ.get(n) or "").strip()) for n in names]
    have = [(n, v) for n, v in vals if v]
    good = [(n, v) for n, v in have if _sb_kind(v) in ("service_role", "secret")]
    name, key = (good or have or [(None, "")])[0]
    print("[supabase] " + (", ".join(f"{n}={_sb_kind(v)}" for n, v in have) or "no keys set")
          + f" -> using {name or 'none'}")
    if key and _sb_kind(key) not in ("service_role", "secret"):
        print(f"::warning::{name} is a '{_sb_kind(key)}' key, not service_role/secret - "
              "service-only tables (ticker_snapshot, regime_timeline, bot_equity) will reject writes")
    distinct = {v for n, v in have if n in names[:2]}
    if len(distinct) > 1:
        print("::warning::SUPABASE_SERVICE_ROLE and SUPABASE_SERVICE_KEY differ - set both to the same service key")
    ref = _sb_claims(key).get("ref") if key.count(".") == 2 else None
    m = _sb_re.match(r"https://([a-z0-9]+)\.supabase\.co$", _sb_url())
    if ref and m and ref != m.group(1):
        print(f"::error::key belongs to Supabase project '{ref}' but SUPABASE_URL points at '{m.group(1)}' (keys from the other project?)")
    return key
def _sb_finite(obj):
    if isinstance(obj, float):
        return obj if obj == obj and obj not in (float("inf"), float("-inf")) else None
    if isinstance(obj, dict):
        return {k: _sb_finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sb_finite(v) for v in obj]
    return obj
# -----------------------------------------------------------------------------
SUPABASE_URL = _sb_url()
SERVICE_KEY = _sb_pick_key()
TABLE = "ticker_snapshot"
BATCH = 200  # rows per upsert request


from datetime import datetime, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
    _ET = ZoneInfo("America/New_York")
except Exception:
    _ET = None


def _eastern_now():
    if _ET is not None:
        return datetime.now(_ET)
    u = datetime.now(timezone.utc); y = u.year
    def nth_sunday(month, n):
        d = datetime(y, month, 1, tzinfo=timezone.utc)
        return 1 + ((6 - d.weekday()) % 7) + (n - 1) * 7
    start = datetime(y, 3, nth_sunday(3, 2), 7, tzinfo=timezone.utc)
    end = datetime(y, 11, nth_sunday(11, 1), 6, tzinfo=timezone.utc)
    return u + timedelta(hours=(-4 if start <= u < end else -5))


def now_iso():
    """Eastern wall-clock tagged +00:00 so Supabase's UTC display shows local time."""
    return _eastern_now().replace(tzinfo=timezone.utc).isoformat()


def _num(v):
    """Coerce to float or None — master.json mixes strings and numbers."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
        # guard against inf/nan which Postgres rejects in JSON
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return f
    except (TypeError, ValueError):
        return None


UNREAD = {}        # z327: url -> why, for the reads that stayed unread (filled by fetch_json)
GONE = (401, 403, 404, 410, 451)                      # not there: asked once
NEW_BOOKS = ("TRAPP2-5", "TRAPP2-6")                 # z377: a 404 from one of these is a book not filled yet, not a lost one
REQUIRED_BOOKS = ("TRAPP2", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")   # z327: the equity books; TRAPP2-1 (non-equities) is optional
GRADE_KEYS = ("grade", "grade_score", "coverage", "coverage_total", "ranks")
SIGNAL_KEYS = ("signal_tier", "signal_confidence", "signal_note")


def fetch_json(url, waits=(5, 15, 40)):
    """GET a JSON file -> the data, or None.
    z327 (SR-164, Opus): a read that failed used to be printed and passed over, so a run that lost a book or the grades
    still upserted - blanks over good rows until the next hourly run. GitHub's file server answers 503 for a while now
    and then (12-26: two of the five books in one run), so a failed read is asked again after 5, 15 and 40 s, as
    earnings_common.read_book does (z321). A file that isn't there (404 and the like) is not asked twice. Whatever stays
    unread is kept in UNREAD with the reason; main() decides what that means for the run."""
    why = ""
    for wait in (*waits, None):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "valuatio-snapshot"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            UNREAD.pop(url, None)
            return data
        except urllib.error.HTTPError as e:
            why = f"HTTP {e.code}"
            if e.code in GONE:
                print(f"  (skip, {e.code}) {url}")
                UNREAD[url] = why
                return None
        except Exception as e:                        # timeouts, resets, a cut-off body
            why = f"{type(e).__name__}: {str(e)[:120]}"
        if wait is None:
            break
        print(f"  ! {why} for {url} - asked again in {wait}s")
        time.sleep(wait)
    print(f"  ! {why} for {url} - unread after {len(waits) + 1} tries")
    UNREAD[url] = why
    return None


def load_master_rows():
    """All equity/ETF rows across the master sources, keyed by ticker."""
    rows = {}
    for url, repo in MASTER_SOURCES:
        data = fetch_json(url)
        if not isinstance(data, list):
            continue
        n = 0
        for row in data:
            t = (row.get("ticker") or row.get("symbol") or "").strip().upper()
            if not t:
                continue
            # first source wins; later ones only fill gaps (avoids overwriting
            # a richer TRAPP2 row with a thinner duplicate)
            if t not in rows:
                row["_repo"] = repo
                rows[t] = row
                n += 1
        print(f"  {repo}: +{n} rows ({len(data)} in file)")
    return rows


def load_grades():
    data = fetch_json(GRADES_URL)
    out = {}
    if isinstance(data, dict):
        bt = data.get("byTicker") or {}
        ne = data.get("nonEquity") or {}
        for src in (bt, ne):
            for t, g in src.items():
                out[t.strip().upper()] = g
    print(f"  grades: {len(out)} tickers")
    return out


def load_signals():
    data = fetch_json(SIGNALS_URL)
    out = {}
    if isinstance(data, dict):
        sig = data.get("signals") or {}
        # signals.json holds macro/liquidity/etc AND per-ticker entries; keep
        # only dict entries that look like a per-ticker signal record.
        for k, v in sig.items():
            if isinstance(v, dict) and ("tier" in v or "confidence" in v):
                out[k.strip().upper()] = v
    print(f"  signals: {len(out)} entries")
    return out


def build_rows(master, grades, signals):
    snapshot = []
    for t, m in master.items():
        g = grades.get(t, {})
        s = signals.get(t, {})
        ranks = g.get("ranks") if isinstance(g.get("ranks"), dict) else None
        row = {
            "ticker": t,
            "updated_at": now_iso(),
            "name": m.get("name") or g.get("name"),
            "sector": m.get("sector") or g.get("sector") or None,
            "industry": m.get("industry") or None,
            "asset_class": m.get("asset_class") or g.get("assetClass") or None,
            "exchange": m.get("exchange") or None,
            "currency": m.get("currency") or None,
            # price block
            "price": _num(m.get("price") if m.get("price") is not None else m.get("close")),
            "close_yest": _num(m.get("closeyest")),
            "change_pct": _num(m.get("changepct")),
            "volume": _num(m.get("volume")),
            "volume_avg": _num(m.get("volumeavg")),
            "high52": _num(m.get("high52")),
            "low52": _num(m.get("low52")),
            "beta": _num(m.get("beta")),
            "market_cap": _num(m.get("marketcap")),
            # financials
            "pe": _num(m.get("pe")),
            "peg": _num(m.get("pegRatio")),
            "pb": _num(m.get("priceToBook")),        # z187: market cap / latest-quarter equity, USD, at the row's price (P/S: ranks.ps)
            "ev_ebitda": _num(m.get("evToEbitda")),
            "ev_rev": _num(m.get("evToRevenue")),
            "dividend_yield": _num(m.get("dividend_yield")),
            "gross_margin": _num(m.get("grossMargin")),
            "op_margin": _num(m.get("operatingMargin")),
            "net_margin": _num(m.get("profitMargin")),
            "fcf_margin": None,  # derived below if possible
            "roe": _num(m.get("returnOnEquity")),
            "roa": _num(m.get("returnOnAssets")),
            "rev_growth": _num(m.get("revenueGrowth")),
            "eps_growth": _num(m.get("earningsGrowth")),
            # z187: Yahoo's debtToEquity is a PERCENT (84 = 0.84x) - stored as the multiple the app uses
            "debt_equity": (lambda v: round(v / 100, 6) if v is not None else None)(_num(m.get("debtToEquity"))),
            "current_ratio": _num(m.get("currentRatio")),
            "revenue": _num(m.get("revenue")),
            "net_income": _num(m.get("netIncome")),
            "ebitda": _num(m.get("ebitda")),
            "free_cash_flow": _num(m.get("freeCashFlow")),
            "eps": _num(m.get("eps")),
            "shares": _num(m.get("shares")),
            "short_pct_float": _num(m.get("shortPctFloat")),
            # grade
            "grade": g.get("grade"),
            "grade_score": _num(g.get("gradeScore")),
            "coverage": int(g["coverage"]) if isinstance(g.get("coverage"), (int, float)) else None,
            "coverage_total": int(g["coverageTotal"]) if isinstance(g.get("coverageTotal"), (int, float)) else None,
            "ranks": ranks,
            # signals
            "signal_tier": s.get("tier"),
            "signal_confidence": _num(s.get("confidence")),
            "signal_note": s.get("note"),
            # bookkeeping
            "data_date": m.get("date"),
            "source_repo": m.get("_repo"),
        }
        # derive FCF margin if we have the pieces
        fcf, rev = row["free_cash_flow"], row["revenue"]
        if fcf is not None and rev:
            row["fcf_margin"] = round(fcf / rev, 6)
        snapshot.append(row)
    return snapshot


def upsert(rows):
    if not SUPABASE_URL or not SERVICE_KEY:
        print("! SUPABASE_URL / SUPABASE_SERVICE_ROLE not set — dry run only.")
        print(f"  would upsert {len(rows)} rows.")
        # show a sample so a local dry run is still useful
        if rows:
            print("  sample row:", json.dumps(rows[0], default=str)[:400])
        return 0
    url = f"{SUPABASE_URL}/rest/v1/{TABLE}?on_conflict=ticker"
    headers = {
        "Content-Type": "application/json",
        **_sb_auth(SERVICE_KEY),
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    done = 0
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        body = json.dumps(_sb_finite(chunk), allow_nan=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                r.read()
                done += len(chunk)
                print(f"  upserted {done}/{len(rows)}")
        except urllib.error.HTTPError as e:
            print(f"  ! upsert HTTP {e.code}: {e.read().decode('utf-8')[:300]}")
            raise
    return done


def lost_inputs():
    """z327: what this run couldn't read -> (equity books, grades lost?, signals lost?). A missing signals file (404) is
    no signals - their columns are cleared as before; a signals file that is there but unread is not."""
    books = [repo for url, repo in MASTER_SOURCES if repo in REQUIRED_BOOKS and url in UNREAD
             and not (repo in NEW_BOOKS and UNREAD[url] == "HTTP 404")]
    grades = GRADES_URL in UNREAD
    sig = UNREAD.get(SIGNALS_URL)
    return books, grades, bool(sig) and sig != "HTTP 404"


def keep_columns(rows, drop):
    """z327: leave the columns of an input this run couldn't read out of every row - the upsert merges, so Supabase keeps
    the last good values. Same keys on every row (one batch = one column list)."""
    return [{k: v for k, v in r.items() if k not in drop} for r in rows] if drop else rows


def main():
    print("Loading master rows…")
    master = load_master_rows()
    print("Loading grades…")
    grades = load_grades()
    print("Loading signals…")
    signals = load_signals()
    books, grades_lost, signals_lost = lost_inputs()
    if books:
        # z327 (SR-164): an equity book lost = its tickers' rows missing, and a ticker it shares with a later book taken from
        # the thinner copy. Nothing is written; the table keeps the last full sync, and the run fails so the next one is not
        # stood down by the late-start gate.
        print(f"! {', '.join(books)} unread after the retries ({'; '.join(UNREAD[u] for u, r in MASTER_SOURCES if r in books)}) - "
              f"nothing synced this run; ticker_snapshot keeps the last full sync")
        return 1
    print(f"Building snapshot for {len(master)} tickers…")
    rows = build_rows(master, grades, signals)
    graded = sum(1 for r in rows if r["grade"])
    priced = sum(1 for r in rows if r["price"] is not None)
    print(f"  {priced} priced, {graded} graded")
    drop = (GRADE_KEYS if grades_lost else ()) + (SIGNAL_KEYS if signals_lost else ())
    if drop:
        print(f"  ! {'the grades' if grades_lost else ''}{' and ' if grades_lost and signals_lost else ''}{'the signals' if signals_lost else ''} "
              f"unread - those columns are left as they are in Supabase this run")
    rows = keep_columns(rows, drop)
    print("Upserting to Supabase…")
    n = upsert(rows)
    print(f"Done. {n} rows synced.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"FATAL: {e}")
        sys.exit(1)
