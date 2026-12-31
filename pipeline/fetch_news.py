#!/usr/bin/env python3
"""
fetch_news.py — backend news puller for TRAPP2-ANALYTICS.

Pulls recent news per ticker via yfinance (free, keyless) for every ticker in
the master.json files and writes one compact corpus:

    data/news/latest.json
      { generatedAt, count, items: [ {url, headline, summary, ticker,
                                      source, datetime, _fetchedByTicker,
                                      _tickerConfident} ] }

TICKER ATTRIBUTION (the important part):
yfinance's per-ticker news endpoint returns a mix of (a) news genuinely about
the ticker and (b) general market/macro news that Yahoo merely surfaces on that
ticker's page. The old version tagged EVERYTHING with the ticker it was fetched
under, so popular names (esp. NVDA, first popular symbol scanned) collected a
pile of Fed/crypto/SpaceX articles mis-labeled NVDA.

Now an article keeps its fetched ticker ONLY when we're confident it's about it:
  1. yfinance lists the ticker in the article's related/stock tickers, OR
  2. the symbol appears as a standalone token in the headline/summary, OR
  3. a distinctive company-name token (e.g. "Nvidia", "Tesla") appears.
Otherwise the ticker is left BLANK ("") and the frontend routes the article to
the review queue for a human to assign — no more silent NVDA defaulting.

FALLBACK (z87): if yfinance comes back (nearly) empty - Yahoo throttling or
blocking the Actions runner, or an API change - the run falls back to keyless
RSS: Google News search feeds for (a) the topics the crypto/futures research
layer reads (bitcoin, crude oil, grains, metals, rates ...) and (b) the largest
RSS_TICKERS names in the universe. Same attribution rules; topic items carry
`topic` and a blank ticker. Every item records `via` (yfinance | google-news-rss).
"""
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import argparse
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import private_read  # noqa: E402  - z239: XTRAPP is key-only (PRIVATE_READ_TOKEN)
import news_names  # noqa: E402  - z348: which companies a headline names
import news_enrich  # noqa: E402  - z336: author, tickers it is about, topics, analyst targets word for word, product, award, time check

# Repo owner — resolved at runtime so the pipeline follows the repos to any
# GitHub account. Actions sets GITHUB_REPOSITORY_OWNER automatically;
# VALUATIO_OWNER (repo variable/env) overrides; TheMostLocal is the fallback.
_GH_OWNER = (__import__("os").environ.get("VALUATIO_OWNER")
             or __import__("os").environ.get("GITHUB_REPOSITORY_OWNER")
             or "TheMostLocal").strip()

REPOS = [
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2/main/data/master.json",
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2-1/main/data/master.json",
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2-2/main/data/master.json",
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2-3/main/data/master.json",
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2-4/main/data/master.json",   # z178 - its largest names only (below)
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2-5/main/data/master.json",   # z377 - TRAPP2-4 split over three repos:
    f"https://raw.githubusercontent.com/{_GH_OWNER}/TRAPP2-6/main/data/master.json",   # z377 - one cap for the three together
]
# z178: TRAPP2-4 holds ~1,600 NYSE equities; news for all of them would add ~25 minutes to a 45-minute job, so it
# contributes its NEWS_TRAPP2_4_MAX largest names by market cap (the other books are taken whole, as before).
NEWS_TRAPP2_4_MAX = int(os.environ.get("NEWS_TRAPP2_4_MAX") or 400)
CAPPED_BOOKS = ("TRAPP2-4", "TRAPP2-5", "TRAPP2-6")       # z377: they share that cap, so the split changes neither the names nor the time
OUT = Path(__file__).resolve().parent.parent / "data" / "news" / "latest.json"
XTRAPP_URL = f"https://raw.githubusercontent.com/{_GH_OWNER}/XTRAPP/main/data/xtrapp_data.json"
PER_TICKER = 4
GLOBAL_CAP = 2500
SLEEP = 0.12
# RSS fallback (see module docstring)
RSS_FALLBACK = (os.environ.get("NEWS_RSS_FALLBACK") or "1") not in ("0", "false", "no")
RSS_MIN_ITEMS = 100          # fewer yfinance items than this = treat the source as failed
RSS_TICKERS = int(os.environ.get("NEWS_RSS_TICKERS") or 150)
RSS_PER_FEED = 6
RSS_SLEEP = 0.4
GN_URL = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
RSS_TOPICS = {   # alt_research groups -> search queries (its keyword matching does the rest)
    "crypto": ["bitcoin", "ethereum crypto"],
    "energy": ["crude oil OPEC", "natural gas prices"],
    "grains": ["corn wheat soybeans USDA"],
    "softs": ["coffee cocoa sugar prices"],
    "precious": ["gold price"],
    "base": ["copper price"],
    "rates": ["treasury yields Fed"],
    "livestock": ["cattle hog prices"],
    "markets": ["stock market today"],
}

# Common corporate-suffix / filler tokens that aren't distinctive enough to
# attribute an article to a company on their own.
_STOP = {
    "INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED", "PLC",
    "HOLDINGS", "HOLDING", "GROUP", "CLASS", "COMMON", "STOCK", "SHARES",
    "ETF", "FUND", "TRUST", "ISHARES", "SPDR", "VANGUARD", "INDEX", "THE",
    "AND", "OF", "FOR", "MSCI", "ULTRA", "PROSHARES", "TECHNOLOGIES",
    "TECHNOLOGY", "INTERNATIONAL", "AMERICAN", "GLOBAL", "SYSTEMS",
    "SERVICES", "PARTNERS", "ADR", "NV", "SA", "AG", "REIT",
}


def _sb_auth(key):
    """z345 (STATUS ⏰ 168 (a)): Supabase's new keys (sb_secret_... / sb_publishable_...) are not JWTs and go on the `apikey`
    header only. A legacy JWT key also goes on `Authorization: Bearer`, exactly as before - today's requests don't change,
    and a new key works the day it is swapped into the secret."""
    h = {"apikey": key}
    if isinstance(key, str) and key.startswith("eyJ") and key.count(".") == 2:
        h["Authorization"] = f"Bearer {key}"
    return h


def _name_tokens(name):
    """Distinctive uppercase tokens from a company name for loose matching."""
    if not name:
        return []
    toks = re.findall(r"[A-Za-z][A-Za-z&\.]{2,}", name.upper())
    out = []
    for t in toks:
        t = t.replace(".", "").replace("&", "")
        if len(t) >= 4 and t not in _STOP:
            out.append(t)
    return out[:3]  # first few distinctive words are enough


def load_universe(whole=False):
    """Return (ordered_tickers, {ticker: [name_tokens]}); market caps are kept in
    MCAPS so the RSS fallback can pick the largest names. z336: whole=True (news.yml) takes every TRAPP2-4 name.
    z377: TRAPP2-4, -5 and -6 are ranked together under the one cap, a name that is in two of them counted once."""
    tickers, seen, names = [], set(), {}
    capped, books = {}, []                                  # z377: the capped books' rows by ticker, taken last (as before)
    for url in REPOS:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ValuatioAnalytics"}), timeout=30) as r:
                d = json.load(r)
            rows = d if isinstance(d, list) else (d.get("rows") or list(d.values()))
            if isinstance(rows, dict):
                rows = list(rows.values())
        except Exception as e:
            print(f"  ✗ {url.split('/')[4]}: {e}", file=sys.stderr)
            continue
        ROWS.extend(r for r in rows if isinstance(r, dict) and r.get("ticker"))     # z348: every name in the books, also past the cap
        BOOKS_READ.append(url.split("/")[4])
        if url.split("/")[4] in CAPPED_BOOKS and not whole:
            for r in rows:
                capped.setdefault((r.get("ticker") or "").upper(), r)
            continue
        books.append(rows)

    def _mc(r):
        try:
            return float(r.get("marketcap") or 0)
        except (TypeError, ValueError):
            return 0.0
    books.append(sorted(capped.values(), key=_mc, reverse=True)[:NEWS_TRAPP2_4_MAX])
    for rows in books:
        for row in rows:
            t = (row.get("ticker") or "").upper()
            if not t or t in seen:
                continue
            seen.add(t)
            tickers.append(t)
            names[t] = _name_tokens(row.get("name") or row.get("Name") or "")
            try:
                MCAPS[t] = float(row.get("marketcap") or 0)
            except (TypeError, ValueError):
                MCAPS[t] = 0.0
            ASSET[t] = str(row.get("asset_class") or "")
            CCY[t] = str(row.get("currency") or "USD").upper()
    return tickers, names


MCAPS, ASSET, CCY = {}, {}, {}
ROWS = []              # z348: every master row read, for the name index
BOOKS_READ = []        # z376: a ticker is only called missing when every book was read


def _strip_html(x):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()


def fetch_rss(url, timeout=20):
    """-> [{url, headline, summary, source, datetime}] from an RSS 2.0 feed."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ValuatioAnalytics news fallback)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        if not title or not link:
            continue
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
        # Google News titles end with " - Publisher"
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)]
        ts = it.findtext("pubDate")
        try:
            ts = parsedate_to_datetime(ts).astimezone(timezone.utc).isoformat(timespec="seconds") if ts else None
        except Exception:
            ts = None
        out.append({"url": link, "headline": title, "summary": _strip_html(it.findtext("description"))[:400],
                    "source": source or "Google News", "datetime": ts})
    return out


def rss_fallback(tickers, names, have_urls, index=None):
    """Keyless RSS when yfinance failed. -> (items, stats)"""
    items, stats = [], {"topicFeeds": 0, "tickerFeeds": 0, "feedErrors": 0, "firstError": None}

    def pull(url):
        try:
            got = fetch_rss(url)
        except Exception as e:
            stats["feedErrors"] += 1
            stats["firstError"] = stats["firstError"] or f"{type(e).__name__}: {str(e)[:120]}"
            got = []
        time.sleep(RSS_SLEEP)
        return got

    for topic, queries in RSS_TOPICS.items():
        for q in queries:
            stats["topicFeeds"] += 1
            for a in pull(GN_URL.format(q=urllib.parse.quote(q)))[:RSS_PER_FEED]:
                if a["url"] in have_urls:
                    continue
                have_urls.add(a["url"])
                items.append(dict(a, ticker="", topic=topic, via="google-news-rss",
                                  _fetchedByTicker=False, _tickerConfident=False, _suggestedTicker=""))
    # Largest US-listed equities (market caps are in LOCAL currency, so foreign
    # listings in yen/won would otherwise crowd the list; the feed is US-English).
    ranked = sorted((t for t in tickers if ASSET.get(t, "").lower() in ("equity", "")
                     and CCY.get(t, "USD") == "USD"),
                    key=lambda t: -MCAPS.get(t, 0))[:RSS_TICKERS]
    for t in ranked:
        stats["tickerFeeds"] += 1
        tok = (names.get(t) or [None])[0]
        q = f'"{t}" stock' + (f' OR "{tok.title()}"' if tok else "")
        for a in pull(GN_URL.format(q=urllib.parse.quote(q)))[:PER_TICKER]:
            if a["url"] in have_urls:
                continue
            have_urls.add(a["url"])
            if index:                                         # z348: the company the headline names, not one word of a name
                tk, confident = news_enrich.pick_primary(t, set(), a["headline"], a["summary"], set(tickers), names, _symbol_hit, _name_hit, index)
            else:
                tk, confident = t, _is_about(t, names.get(t), f"{a['headline']} {a['summary']}", set())
            items.append(dict(a, ticker=tk if confident else "", via="google-news-rss",
                              _fetchedByTicker=True, _tickerConfident=confident, _suggestedTicker=t))
    return items, stats


def _related_tickers(c, n):
    """Best-effort extraction of tickers yfinance associates with an article."""
    out = set()
    for src in (c, n):
        if not isinstance(src, dict):
            continue
        # Newer shapes nest under finance/stockTickers; older used relatedTickers.
        rel = src.get("relatedTickers")
        if isinstance(rel, list):
            out.update(str(x).upper() for x in rel if x)
        fin = src.get("finance") or {}
        st = fin.get("stockTickers") if isinstance(fin, dict) else None
        if isinstance(st, list):
            for x in st:
                sym = (x.get("symbol") if isinstance(x, dict) else x)
                if sym:
                    out.add(str(sym).upper())
    return out


# Symbols that are also everyday words: only count them in explicit forms
# ("$IT", "(IT)", "NYSE: IT"), never as a bare word ("it", "IT department").
_WORD_SYMBOLS = {
    "A", "AI", "ALL", "ANY", "ARE", "BE", "BIG", "CAN", "CAR", "CASH", "CAT", "EAT", "FOR", "FUN", "GO", "HAS",
    "HIGH", "IT", "KEY", "LIFE", "LOW", "MAN", "NEW", "NOW", "ON", "ONE", "OPEN", "OUT", "PEAK", "PLAY", "REAL",
    "RUN", "SAVE", "SEE", "SO", "TEAM", "TOP", "TRUE", "TWO", "UP", "WELL", "WIN", "YOU",
}
# "price target", "target price", "raises target" ... are analyst language, not Target Corp.
_FIN_PHRASE = re.compile(
    r"\b(?:price|stock|share|analyst|earnings|revenue|sales|profit|margin|inflation|growth|return|upside|downside|"
    r"valuation|raise[sd]?|cut[s]?|lower(?:s|ed)?|boost(?:s|ed)?)\s+targets?\b|\btargets?\s+(?:price|prices|of|range|"
    r"for|at|to|on|above|below)\b|\btarget(?:ed|ing)\b", re.I)


def _symbol_hit(ticker, text):
    """Ticker mentioned explicitly ($X, (X), exchange prefix) or, for ordinary
    symbols, as an UPPERCASE standalone word in the original text (z88: the old
    test upper-cased the text first, so "it" counted as Gartner's IT)."""
    t = re.escape(ticker)
    if re.search(r"(?:\$|\(|(?:NYSE|NASDAQ|NYSEARCA|AMEX|OTC)\s*:\s*)" + t + r"(?![A-Za-z0-9])", text):
        return True
    if ticker in _WORD_SYMBOLS or len(ticker) < 3:
        return False
    return re.search(r"(?<![A-Za-z0-9$])" + t + r"(?![A-Za-z0-9])", text) is not None


def _name_hit(tok, text):
    """Company-name token, whole word, Capitalized or ALL-CAPS as a name would be
    written (z88: was case-insensitive, so "price target" tagged Target Corp)."""
    for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(tok) + r"(?![A-Za-z0-9])", text, re.I):
        w = m.group(0)
        if not w[0].isupper():
            continue                      # "apple pie", "a target"
        if tok == "TARGET" and _FIN_PHRASE.search(text[max(0, m.start() - 30): m.end() + 30]):
            continue
        return True
    return False


def _is_about(ticker, name_toks, text, related):
    """True if we're confident the article is about `ticker`."""
    if related:
        return ticker in related          # explicit association wins
    if _symbol_hit(ticker, text):
        return True
    return any(_name_hit(tok, text) for tok in (name_toks or []))

def fix_tickers(f):
    """(main ticker or "", every ticker with the main one first) of one fix, by the app's own rule (app.js articleFixTickers, z411).
    'confirmed' is "All correct" on what the card said, so the main ticker is the one the story had (main, or originalTicker in
    fixes made before 12-31), and none stays none. Until z411 a general story he confirmed got the first of its other tickers
    as its main one, here and in the app. 'noticker' = general news; its tickers are the ones he left on it."""
    every = [str(t).upper() for t in f.get("tickers") or [] if t]
    v = f.get("verdict")
    if v == "noticker":
        main = ""
    elif f.get("main"):
        main = str(f["main"]).upper()
    elif v == "confirmed" and "originalTicker" in f:
        main = str(f["originalTicker"] or "").upper()
    else:
        main = every[0] if every else ""
    return main, ([main] + [t for t in every if t != main]) if main else every


def apply_xtrapp_fixes(items):
    """XTRAPP is the system override (z90): every human article fix made in the
    app's Review / news editor is applied to the pipeline corpus, so the
    backend (bot research, analytics) sees the same truth the app shows.
      bad      -> article dropped
      fixed / confirmed -> ticker + tickers from the fix
      noticker -> general news (no main ticker; the other tickers he left on it, z411)
      headline / summary / sentiment / impact overrides -> applied
    Keyed like the app: url, else id, else "TICKER:headline".
    -> (items, stats)"""
    stats = {"loaded": 0, "dropped": 0, "retagged": 0, "untagged": 0, "edited": 0, "error": None}
    try:
        # z239: XTRAPP is key-only - through the GitHub API with PRIVATE_READ_TOKEN when it is set (pipeline/private_read.py)
        req = private_read.request(XTRAPP_URL, headers={"User-Agent": "ValuatioAnalytics/xtrapp"})
        with urllib.request.urlopen(req, timeout=30) as r:
            x = json.loads(r.read().decode("utf-8"))
        fixes = x.get("articleFixes") or {}
    except Exception as e:
        stats["error"] = f"{type(e).__name__}: {str(e)[:100]}"
        return items, stats
    stats["loaded"] = len(fixes)
    if not fixes:
        return items, stats
    out = []
    for a in items:
        key = a.get("url") or a.get("id") or f"{a.get('ticker', '')}:{a.get('headline', '')}"
        f = fixes.get(key)
        if not isinstance(f, dict):
            out.append(a)
            continue
        v = f.get("verdict")
        if v == "bad":
            stats["dropped"] += 1
            continue
        main, every = fix_tickers(f)
        if v in ("fixed", "confirmed") and main:
            a["ticker"], a["tickers"], a["_tickerConfident"] = main, every, True
            stats["retagged"] += 1
        elif v in ("confirmed", "noticker"):
            a["ticker"], a["tickers"], a["_noTicker"], a["_tickerConfident"] = "", every, True, False
            stats["untagged"] += 1
        edited = False
        for src, dst in (("fixHeadline", "headline"), ("fixSummary", "summary"), ("sentiment", "sentiment"), ("impact", "impact")):
            if f.get(src):
                a[dst] = f[src]
                edited = True
        if edited:
            stats["edited"] += 1
        a["humanFixed"] = True
        out.append(a)
    return out, stats


SB_TABLE = "news_articles"
KEEP_DAYS = int(os.environ.get("NEWS_KEEP_DAYS") or 180)


def _sb_creds():
    url = re.sub(r"/rest/v1/?$", "", (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/"))
    key = next((os.environ.get(n, "").strip() for n in ("SUPABASE_SERVICE_ROLE", "SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY")
                if os.environ.get(n, "").strip()), "")
    return url, key


def _sb(method, path, body=None, prefer=None):
    url, key = _sb_creds()
    h = {**_sb_auth(key), "Content-Type": "application/json"}
    if prefer:
        h["Prefer"] = prefer
    req = urllib.request.Request(url + path, method=method, headers=h, data=None if body is None else json.dumps(body).encode("utf-8"))
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def push_supabase(items, keep_days=KEEP_DAYS):
    """z336: every article into news_articles (one row per story; first_seen_at stays the first time), then rows
    published more than keep_days ago are removed. Without the secrets or the table it says so and returns."""
    url, key = _sb_creds()
    if not url or not key:
        print("  supabase: SUPABASE_URL / SUPABASE_SERVICE_ROLE not set - not pushed")
        return 0
    rows, seen = [], set()
    for a in items:
        r = news_enrich.row_for_supabase(a)
        if r["id"] not in seen:
            seen.add(r["id"])
            rows.append(r)
    done = 0
    try:
        for i in range(0, len(rows), 500):
            _sb("POST", f"/rest/v1/{SB_TABLE}?on_conflict=id", rows[i:i + 500], prefer="resolution=merge-duplicates,return=minimal")
            done += len(rows[i:i + 500])
        cutoff = (datetime.now(timezone.utc) - __import__("datetime").timedelta(days=keep_days)).isoformat(timespec="seconds").replace("+00:00", "Z")
        _sb("DELETE", f"/rest/v1/{SB_TABLE}?published_at=lt.{cutoff}", prefer="return=minimal")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:240]
        if e.code == 404 or "PGRST205" in body or "does not exist" in body:
            print(f"::warning::news: the {SB_TABLE} table isn't in Supabase yet - apply supabase/news_articles.sql ({done} pushed)")
            return done
        print(f"::warning::news: Supabase answered {e.code} after {done} rows: {body}")
        return done
    print(f"  supabase: {done} articles upserted into {SB_TABLE} · rows published before {cutoff[:10]} removed ({keep_days}-day window)")
    return done


def rescore_store(universe, names, max_rows=40000, index=None):
    """z342: the stored rows filed before the evidence rule (SR-194) are re-scored once - each row's own headline,
    summary and candidate tickers - and the changed ones written back; every row read is stamped with the rule in 'via',
    so later runs read nothing. -> (read, changed)"""
    url, key = _sb_creds()
    if not url or not key:
        return 0, 0
    rule = news_enrich.RULES
    read = changed = 0
    out = []
    try:
        while read < max_rows:
            q = (f"/rest/v1/{SB_TABLE}?select=id,url,headline,summary,ticker,tickers,suggested,confident,targets,published_at,via"
                 f"&or=(via.is.null,via.not.like.*{rule})&order=id.asc&limit=1000")
            rows = json.loads(_sb("GET", q) or b"[]")
            if not rows:
                break
            batch = []
            for r in rows:
                fix = news_enrich.rescore_row(r, universe, names, _symbol_hit, _name_hit, index) or {}
                changed += 1 if fix else 0
                batch.append({"id": r["id"], "url": r["url"], "headline": r["headline"], "published_at": r["published_at"],
                              "ticker": fix.get("ticker", r.get("ticker") or ""), "tickers": fix.get("tickers", r.get("tickers") or []),
                              "confident": fix.get("confident", bool(r.get("confident"))), "suggested": fix.get("suggested", r.get("suggested")),
                              "targets": fix.get("targets", r.get("targets") or []),
                              "via": f"{(r.get('via') or 'pipeline').split('·')[0]}·{rule}"})
            for i in range(0, len(batch), 500):
                _sb("POST", f"/rest/v1/{SB_TABLE}?on_conflict=id", batch[i:i + 500], prefer="resolution=merge-duplicates,return=minimal")
            read += len(rows)
            out += batch
            if len(rows) < 1000:
                break
    except urllib.error.HTTPError as e:
        print(f"::warning::news: re-scoring the store stopped after {read} rows: Supabase {e.code}")
    if read:
        print(f"  supabase: {read} stored stories re-scored under the evidence rule (SR-194) · {changed} changed ticker or confidence")
    return read, changed


def _fetch_raw(t):
    try:
        raw = yf.Ticker(t).news or []
        err = None
    except Exception as e:                                  # noqa: BLE001
        raw, err = [], f"{t}: {type(e).__name__}: {str(e)[:160]}"
    time.sleep(SLEEP)
    return t, raw, err


def main(argv=None):
    ap = argparse.ArgumentParser(description="the news corpus (z336: whole book, enriched, Supabase)")
    ap.add_argument("--all", action="store_true", help="every ticker in every book (no TRAPP2-4 cap, no global cap)")
    ap.add_argument("--supabase", action="store_true", help="upsert into Supabase news_articles and prune old rows")
    ap.add_argument("--no-latest", action="store_true", help="don't write data/news/latest.json")
    ap.add_argument("--workers", type=int, default=int(os.environ.get("NEWS_WORKERS") or 1))
    ap.add_argument("--keep-days", type=int, default=KEEP_DAYS)
    ap.add_argument("--dump", help="z376: write this run's stories here, each with Yahoo's tickers outside the books (news_tickers.py reads it)")
    args = ap.parse_args(argv)
    tickers, names = load_universe(whole=args.all)
    universe = set(tickers)
    index = news_names.NameIndex(ROWS) if ROWS else None    # z348: whose name a headline has
    run_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    print(f"Pulling news for {len(tickers)} tickers ({max(1, args.workers)} at a time) …")

    items, have_urls = [], set()
    outside = {}                                            # z376: url -> the tickers Yahoo links that no book has
    confident_n = 0
    errors, first_err, empty = 0, None, 0
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers))
    try:
        for i, (t, raw, err) in enumerate(pool.map(_fetch_raw, tickers), 1):
            if err:
                errors += 1
                first_err = first_err or err
            if not raw:
                empty += 1
            for n in raw[:PER_TICKER]:
                c = n.get("content") or n
                url = (c.get("canonicalUrl") or {}).get("url") or c.get("link") or n.get("link")
                title = c.get("title") or n.get("title")
                if not url or not title or url in have_urls:
                    continue
                have_urls.add(url)
                summary = (c.get("summary") or c.get("description") or "")[:400]
                related = _related_tickers(c, n)
                outside[url] = sorted(related - universe)
                # z342 (SR-194): the ticker the text names, among this feed's ticker, Yahoo's links in the book and $X forms -
                # not whichever book ticker's feed reached the story first; confident only when the text names it
                primary, confident = news_enrich.pick_primary(t, related & universe, title, summary, universe, names, _symbol_hit, _name_hit, index)
                ts = c.get("pubDate") or n.get("providerPublishTime")
                if isinstance(ts, (int, float)):
                    ts = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
                item = {
                    "via": "yfinance",
                    "url": url, "headline": title, "summary": summary,
                    # Confident → keep the ticker. Not confident → BLANK so the
                    # frontend sends it to review instead of mis-attributing it.
                    "ticker": primary if confident else "",
                    "source": ((c.get("provider") or {}).get("displayName")
                               or n.get("publisher") or "Yahoo"),
                    "datetime": ts,
                    "_fetchedByTicker": True,
                    "_tickerConfident": confident,
                    # Keep the fetch-origin so the frontend can SUGGEST it in review
                    # without treating it as confirmed.
                    "_suggestedTicker": primary or t,
                    "_fetchedUnder": t,
                }
                item = news_enrich.enrich(item, related=related & universe, universe=universe, names=names,
                                          symbol_hit=_symbol_hit, name_hit=_name_hit, fetched_at=run_at, index=index)
                confident_n += 1 if item.get("_tickerConfident") else 0
                items.append(item)
            if i % 100 == 0:
                print(f"  … {i}/{len(tickers)} · {len(items)} articles ({confident_n} confident)")
            if not args.all and len(items) >= GLOBAL_CAP:
                print("  global cap reached")
                break
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    print(f"  fetch stats: {len(tickers)} tickers · {errors} raised · {empty} returned no news")
    if RSS_FALLBACK and len(items) < RSS_MIN_ITEMS:
        print(f"  yfinance gave {len(items)} items (< {RSS_MIN_ITEMS}) - falling back to keyless RSS"
              + (f"; first yfinance error: {first_err}" if first_err else ""))
        extra, rs = rss_fallback(tickers, names, have_urls, index)
        extra = [news_enrich.enrich(a, universe=universe, names=names, symbol_hit=_symbol_hit, name_hit=_name_hit, fetched_at=run_at, index=index) for a in extra]
        items += extra
        confident_n += sum(1 for a in extra if a.get("_tickerConfident"))
        print(f"  rss fallback: {len(extra)} items from {rs['topicFeeds']} topic + {rs['tickerFeeds']} ticker feeds"
              f" · {rs['feedErrors']} feed errors" + (f" (first: {rs['firstError']})" if rs['firstError'] else ""))
    if not items:
        # Never overwrite a good corpus with an empty one. A zero-article run is
        # a source failure (Yahoo throttling/blocking the runner, or a yfinance
        # API change), not "no news" - keep yesterday's file and say so.
        print(f"::error::news: 0 articles from {len(tickers)} tickers ({errors} raised"
              + (f"; first: {first_err}" if first_err else "") + ") - latest.json left unchanged")
        return 1

    items, xs = apply_xtrapp_fixes(items)
    print(f"  XTRAPP article fixes: {xs['loaded']} on file · {xs['retagged']} retagged · {xs['untagged']} general news"
          f" · {xs['dropped']} dropped as bad · {xs['edited']} text edits" + (f" · read failed: {xs['error']}" if xs['error'] else ""))
    items.sort(key=lambda a: a.get("datetime") or "", reverse=True)
    nt = sum(len(a.get("targets") or []) for a in items)
    tops = {}
    for a in items:
        for k in a.get("topics") or []:
            tops[k] = tops.get(k, 0) + 1
    print(f"  read from the text: {nt} analyst targets · {sum(1 for a in items if a.get('author'))} bylines · "
          f"{sum(1 for a in items if a.get('awardOf'))} awards paired · times {sum(1 for a in items if a.get('timeCheck') != 'ok')} not ok · topics {tops}")
    if args.dump:                                           # z376
        Path(args.dump).write_text(json.dumps({"generatedAt": run_at, "booksRead": sorted(set(BOOKS_READ)), "universe": sorted({str(r["ticker"]).upper() for r in ROWS}),
                                               "items": [{**{k: a.get(k) for k in ("url", "headline", "summary", "source", "datetime")},
                                                          "outside": outside.get(a.get("url")) or []} for a in items]}, separators=(",", ":")))
    if args.supabase:
        push_supabase(items, args.keep_days)
        rescore_store(universe, names, index=index)         # z342: once per stored row (then a no-op)
    if not args.no_latest:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps({
            "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "count": len(items), "items": items,
        }, separators=(",", ":")))
    blank = len(items) - confident_n
    via = {}
    for a in items:
        via[a.get("via", "?")] = via.get(a.get("via", "?"), 0) + 1
    print(f"✓ news: {len(items)} articles · {confident_n} confidently tagged · {blank} → review (blank ticker)"
          f" · by source {via}" + ("" if args.no_latest else " · news/latest.json written"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
