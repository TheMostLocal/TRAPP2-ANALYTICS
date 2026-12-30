#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/symbols.py
#
#  z268 - DEAD SYMBOLS: A DATED SYMBOL REGISTRY (build order #23). A ticker is not a company. It changes hands (PARA was
#  Paramount Global until 2025-08-06 and is Banzai International / Parabolic Technologies since 2026-08-07; GOLD was
#  Barrick until 2025-05-08 and is Gold.com since 2025-12-02; LAZR was Luminar until 2025-12-23 and is a Tema ETF since
#  2026-06-30), it changes (BK -> BNY 2026-05-21, PSKY -> SKYD 2026-10-06) and it stops (ROKU 2026-11-06, AES 2026-12-02).
#  On 12-23, 74 lines in the four GitHub books' tickers.txt were priced by no book - BNY Mellon, Roku, Paramount Skydance
#  and AvalonBay among them, silently, for months.
#
#  Three inputs, one file:
#    config/symbol_events.json - curated events, each dated with its source (checked = the day the source was read on the
#        web; null = general knowledge, NOT checked - the line says so)
#    the SEC's ticker map (company_tickers_exchange.json) compared run to run (data/symbols/sec_seen.json): a ticker whose
#        company number changed (reassigned), that left the map while its company kept another ticker (renamed), that
#        left with its company (dropped) or that moved to OTC. A change waits one run ('pending') and becomes an event
#        only when the next run sees it too (a one-run hiccup in the SEC's file never does) -> data/symbols/detected.json,
#        append-only
#    every book's tickers.txt against what all five books price (master.json; TRAPP2-1 from its mirror)
#  -> data/symbols/registry.json:
#    symbols - every symbol with a history: its events, what it is now, 'sameCompanySince' (data keyed by the symbol before
#              that day is another company's), 'formerly' on a successor (BNY: formerly BK)
#    lists   - per book, the tickers.txt lines no book prices (or that now mean another company), each with why and the
#              suggested line. Collin's files are NOT edited: the Market Wrap gives each book one Review card
#              (market_wrap.symbol_cards) and the app shows a symbol's history on its pages (symbols.js).
#  A book whose master.json can't be read makes the run partial: a line no event or rule explains is left out rather than
#  called dead (it may be that book's). Stdlib only. Offline self-test: tests/test_symbols.py.
# ============================================================
import json
import os
import re
import sys
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
try:
    import t21_mirror as _t21                       # TRAPP2-1's files from its mirror (GitHub disabled the repo 11-24)
    _t21.install()
except Exception:                                   # noqa: BLE001 - without it TRAPP2-1 reads as unread (a partial run)
    _t21 = None

BUILD = "z268"
SCHEMA = "valuatio-symbols/v1"
CONFIG = ROOT / "config" / "symbol_events.json"
OUT = ROOT / "data" / "symbols"
REGISTRY = OUT / "registry.json"
SEEN = OUT / "sec_seen.json"
DETECTED = OUT / "detected.json"
RAW = "https://raw.githubusercontent.com/" + (os.environ.get("VALUATIO_OWNER") or "TheMostLocal")
BOOKS = ("TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")
NEW_BOOKS = ("TRAPP2-5", "TRAPP2-6")              # z377: TRAPP2-4 split over three repos; one that isn't filled yet is left out, not unread
SEC_MAP_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
UA = os.environ.get("SEC_USER_AGENT") or ""

TYPES = {"renamed", "acquired", "merged", "delisted", "reassigned", "company-renamed", "form", "not-listed", "dropped", "otc"}
NEEDS_TO = {"renamed", "merged", "form", "not-listed"}
GONE = {"renamed", "acquired", "merged", "delisted", "dropped", "otc", "form", "not-listed"}   # the symbol no longer prices it
TIE = {"delisted": 0, "acquired": 1, "merged": 1, "renamed": 1, "dropped": 1, "otc": 1, "reassigned": 2, "company-renamed": 3,
       "form": 4, "not-listed": 4}
DATE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
INDEX = {"SPX": "^GSPC", "GSPC": "^GSPC", "VIX": "^VIX", "NDX": "^NDX", "RUT": "^RUT", "DJI": "^DJI", "DJIA": "^DJI",
         "FTSE": "^FTSE", "N225": "^N225", "HSI": "^HSI", "GDAXI": "^GDAXI", "FCHI": "^FCHI", "STOXX50E": "^STOXX50E",
         "TNX": "^TNX", "IXIC": "^IXIC", "NYA": "^NYA", "KS11": "^KS11", "MERV": "^MERV", "BVSP": "^BVSP"}
CRYPTO = {"BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "BNB", "LTC", "DOT", "AVAX", "LINK", "TRX", "SHIB", "XLM", "BCH"}
OCC = re.compile(r"^([A-Z]{1,6})(\d{2})(\d{2})(\d{2})([CP])(\d{8})$")      # an option: root + yymmdd + C/P + strike x 1000
CONT = re.compile(r"^([A-Z]{1,3})1!$")                                       # TradingView's continuous future: CL1! -> CL=F
RULE = ("A listed line is flagged when no book prices it, or when its symbol now belongs to another company than the one "
        "it named. Why comes from config/symbol_events.json (dated and sourced; 'not checked' when general knowledge), "
        "the SEC's ticker map compared run to run (a change confirmed on two runs), or a rule (index names, coins without "
        "-USD, TradingView's continuous futures, expired options, a share class without its separator). The suggestion "
        "is the line to write - Collin's tickers.txt files are never edited here.")


def log(msg):
    print(f"[symbols] {msg}", flush=True)


# ---------------------------------------------------------------------------------------------- symbols ---
def norm(t):
    """The books' z178 rule (fetch_data.norm_symbol): BRK.B -> BRK-B, ABR$D -> ABR-PD, XYZ.U -> XYZ-UN …"""
    t = (t or "").strip().upper()
    if "$" in t:
        root, ser = t.split("$", 1)
        return f"{root}-P{ser}" if ser else f"{root}-P"
    m = re.fullmatch(r"([A-Z]{1,5})\.(U|W|WS|R)", t)
    if m:
        return m.group(1) + {"U": "-UN", "W": "-WT", "WS": "-WT", "R": "-RI"}[m.group(2)]
    m = re.fullmatch(r"([A-Z]{1,5})\.([A-C]|V)", t)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return t


def forms(t):
    """The ways a book may have written one share class (BF-B / BF.B)."""
    t = norm(t)
    out = {t}
    m = re.fullmatch(r"([A-Z]{1,5})[-.]([A-Z])", t)
    if m:
        out |= {f"{m[1]}-{m[2]}", f"{m[1]}.{m[2]}"}
    return out


def parse_list(text):
    """tickers.txt -> [(line number, as written, normalized)] - the books' rule: one symbol a line, '#' starts a comment."""
    out = []
    for i, line in enumerate((text or "").splitlines(), 1):
        raw = line.split("#", 1)[0].strip()
        if raw:
            out.append((i, raw, norm(raw)))
    return out


def priced_rows(doc):
    """master.json -> {ticker: {name, exchange}} for the rows with a price."""
    rows = doc if isinstance(doc, list) else ((doc or {}).get("rows") or [])
    out = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        t = str(r.get("ticker") or "").strip().upper()
        try:
            p = float(r.get("price"))
        except (TypeError, ValueError):
            p = None
        if t and p is not None and p > 0 and p == p:
            out[t] = {"name": r.get("name"), "exchange": r.get("exchange")}
    return out


# ----------------------------------------------------------------------------------------------- events ---
def load_events(doc):
    """config/symbol_events.json -> (events, rejected). An event needs a symbol, a known type, a date and - for a
    renamed / merged / form / not-listed one - the symbol to write instead."""
    out, bad = [], []
    for e in ((doc or {}).get("events") or []):
        if (not isinstance(e, dict) or not e.get("symbol") or e.get("type") not in TYPES or not DATE.match(str(e.get("date") or ""))
                or (e["type"] in NEEDS_TO and not e.get("to"))):
            bad.append(e)
            continue
        out.append(dict(e, symbol=norm(e["symbol"])))
    return out, bad


def by_symbol(events):
    h = {}
    for e in events:
        h.setdefault(e["symbol"], []).append(e)
    for v in h.values():
        v.sort(key=lambda e: (e["date"], TIE.get(e["type"], 5)))
    return h


def _unchecked(e):
    if e.get("checked"):
        return ""
    if e.get("detected"):
        return ""
    return " (a suggestion - not checked)" if e["type"] == "form" else " (general knowledge - not checked on the web)"


def describe(e):
    """One event as a sentence."""
    t, d, s = e["type"], e["date"], e["symbol"]
    n = e.get("name") or s
    if t == "renamed":
        out = f"{n} trades as {e['to']} since {d}" + (f" ({e['exchange']})" if e.get("exchange") else "")
    elif t == "acquired":
        out = (f"{n} was acquired by {e.get('by') or 'another company'}" + (f" ({e['byTicker']})" if e.get("byTicker") else "")
               + f" on {d}" + (f" - {e['terms']}" if e.get("terms") else ""))
    elif t == "merged":
        out = f"{n} merged into {e.get('toName') or e['to']} ({e['to']}) on {d}" + (f" - {e['terms']}" if e.get("terms") else "")
    elif t == "delisted":
        out = (f"{n}: {e.get('exchange') or 'its exchange'} suspended it on {d}" + (f", then over the counter as {e['otc']}" if e.get("otc") else "")
               + (f"; removed from listing {e['removed']}" if e.get("removed") else ""))
    elif t == "reassigned":
        out = f"{s} is {n}" + (f" ({e['kind']})" if e.get("kind") else "") + f" since {d}" + (f" (it was {e['was']})" if e.get("was") else "")
    elif t == "company-renamed":
        out = f"{e.get('was') or 'the company'} renamed itself {n} on {d} (the symbol stayed {s})"
    elif t == "form":
        out = f"{s} isn't a symbol the price sources use - {n} is {e['to']}"
    elif t == "not-listed":
        out = f"{n} has no US listing - it trades as {e['to']}"
    elif t == "dropped":
        out = f"{n} (SEC company {e.get('cik')}) left the SEC's ticker list on or before {d}"
    elif t == "otc":
        out = f"{n} (SEC company {e.get('cik')}) moved to the over-the-counter market on or before {d}"
    else:
        out = f"{s}: {t} {d}"
    if e.get("note"):
        out += f"; {e['note']}"
    return out + _unchecked(e)


def _src(e):
    return {"source": e.get("source"), "checked": e.get("checked"), **({"detected": e["detected"]} if e.get("detected") else {})}


def form_hint(sym, priced, today):
    """A symbol written in a form the price sources don't use."""
    p = set(priced)

    def out(to, why):
        return {"status": "form", "why": why, "suggest": f"change the line to {to}" + (" (it is already priced - or remove the line)" if to in p else ""),
                "source": None, "checked": None}
    if sym in INDEX:
        return out(INDEX[sym], f"{sym} is an index name - the price sources' symbol is {INDEX[sym]}")
    if sym in CRYPTO:
        return out(f"{sym}-USD", f"{sym} is a coin - its price in USD is {sym}-USD")
    m = CONT.match(sym)
    if m:
        return out(f"{m[1]}=F", f"{sym} is TradingView's continuous future - the price sources' symbol is {m[1]}=F")
    m = OCC.match(sym)
    if m:
        exp = f"20{m[2]}-{m[3]}-{m[4]}"
        if exp < today:
            return {"status": "expired", "why": f"{sym} is an option that expired {exp}", "suggest": "remove the line", "source": None, "checked": None}
        return None
    m = re.fullmatch(r"([A-Z]{1,4})([A-C])", sym)
    if m and f"{m[1]}-{m[2]}" in p:
        return out(f"{m[1]}-{m[2]}", f"{sym} looks like class {m[2]} of {m[1]} without its separator - priced as {m[1]}-{m[2]}")
    return None


def follow(last, hist, today):
    """z348: where a renamed / merged symbol is today: PARA -> PSKY -> SKYD; LTHM -> ALTM, which was then bought for cash.
    -> (the symbol to write or None: gone, the later events)"""
    to, day, later = last["to"], last["date"], []
    while True:
        nxt = next((e for e in hist.get(to, []) if day <= e["date"] <= today and e["type"] in GONE and e not in later), None)
        if not nxt:
            return to, later
        later.append(nxt)
        if nxt["type"] not in NEEDS_TO:
            return None, later
        to, day = nxt["to"], nxt["date"]


def classify(sym, priced, hist, sec, today, where, partial=False):
    """One listed symbol -> None (it's fine) or {status, why, suggest, source, checked}."""
    if sym.endswith(".PVT"):
        return None                                                   # a private company: no price by design (the app's rule)
    evs = [e for e in hist.get(sym, []) if e["date"] <= today]
    last = evs[-1] if evs else None
    if forms(sym) & set(priced):
        if last and last["type"] in ("reassigned", "company-renamed"):
            re_ev = next((e for e in reversed(evs) if e["type"] == "reassigned"), last)
            prev = [e for e in evs if e["date"] < re_ev["date"]]
            prev = prev[-1] if prev else None
            why = describe(re_ev) + (f". Before that: {describe(prev)}" if prev else "")
            sug = f"keep {sym} only if you mean {last.get('name')}"
            if prev and prev.get("to"):
                w = where.get(prev["to"])
                sug += (f"; {prev.get('toName') or prev.get('name')} trades as {prev['to']}"
                        + (f" (already in {w})" if w else " - add it if that's the company you meant"))
            elif prev:
                sug += f"; {prev.get('name')} no longer trades under {sym}"
            return {"status": "reassigned", "why": why, "suggest": sug, **_src(re_ev)}
        return None
    if last:
        t = last["type"]
        if t in NEEDS_TO:
            to, later = follow(last, hist, today)
            w = where.get(to) if to else None
            sug = f"change the line to {to}" + (f" ({to} is already in {w} - or remove the line)" if w else "") if to else "remove the line"
            status = {"renamed": "renamed", "merged": "merged", "form": "form", "not-listed": "elsewhere"}[t]
        elif t == "acquired":
            bt = last.get("byTicker")
            w = where.get(bt) if bt else None
            by = last.get("by") or "the buyer"
            who = bt if by.upper() == str(bt).upper() else f"{by} is {bt}"
            sug = "remove the line" + (f" ({who}, already in {w})" if w else (f" ({by} trades as {bt})" if bt and by.upper() != bt.upper() else ""))
            status = "acquired"
        elif t in ("delisted", "dropped", "otc"):
            sug = "remove the line" + (f" (it trades over the counter as {last['otc']}, which the books' price sources don't carry)" if last.get("otc") else "")
            status = "delisted"
        else:                                          # reassigned / company-renamed, and no book prices it (PARA today)
            sug = f"{sym} is {last.get('name')} now - keep the line only if that's the company you mean; no book prices it today"
            status = "reassigned"
        why = describe(last) + "".join(f". Then {describe(e)}" for e in (later if t in NEEDS_TO else [])) + ("" if len(evs) < 2 else ". Earlier: " + "; ".join(describe(e) for e in evs[:-1][-2:]))
        return {"status": status, "why": why, "suggest": sug, **_src(last)}
    hint = form_hint(sym, priced, today)
    if hint:
        return hint
    if partial:
        return None                                    # a book's prices unread: no "dead" call without a reason
    s = sec.get(sym) if sec else None
    if s:
        cik, name, exch = s
        otc = str(exch or "").upper() == "OTC"
        return {"status": "data-miss", "why": (f"the SEC lists {sym} for {name} (company {cik}" + (f", {exch}" if exch else "") + ") but no book's price source "
                                               "answers for it" + (" - it trades over the counter" if otc else "")),
                "suggest": "check the symbol the price sources use" + (" (an over-the-counter name may not be carried)" if otc else ""),
                "source": None, "checked": None}
    return {"status": "unknown", "why": ("no book prices it" + (" and the SEC's ticker list doesn't have it" if sec else " (the SEC's ticker list wasn't read this run)")
                                         + " - no record here of what happened to it"),
            "suggest": "check the symbol, or remove the line", "source": None, "checked": None}


# ---------------------------------------------------------------------------------- the SEC, run to run ---
def sec_index(doc):
    """company_tickers_exchange.json ({fields, data}) -> {ticker: (cik, name, exchange)} in the books' form (BRK-B)."""
    f = (doc or {}).get("fields") or []
    try:
        ic, iname, it, ix = f.index("cik"), f.index("name"), f.index("ticker"), f.index("exchange")
    except ValueError:
        return {}
    out = {}
    for r in (doc or {}).get("data") or []:
        try:
            t = norm(str(r[it]).replace(".", "-"))
            if t:
                out.setdefault(t, (int(r[ic]), r[iname], r[ix]))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def sec_diff(prev, cur, watch, today):
    """prev: {tickers: {T: [cik, exchange, name]}, pending: {T: {key, first}}}; cur: sec_index(); watch: the symbols to keep.
    -> (the new snapshot, confirmed events). A change seen once waits in 'pending'; the next run seeing the same change
    makes it an event dated the day it was first seen (a one-run hiccup in the SEC's file never does)."""
    old = (prev or {}).get("tickers") or {}
    pend = (prev or {}).get("pending") or {}
    by_cik = {}
    for t, (c, _n, _x) in cur.items():
        by_cik.setdefault(c, []).append(t)
    changes = {}
    for t, row in old.items():
        c0, x0, n0 = (list(row) + [None, None, None])[:3]
        now = cur.get(t)
        if now and now[0] != c0:
            changes[t] = {"type": "reassigned", "cik": now[0], "name": now[1], "was": n0, "wasCik": c0}
        elif not now:
            other = sorted(x for x in by_cik.get(c0, []) if x != t)
            changes[t] = ({"type": "renamed", "to": other[0], "name": n0, "cik": c0} if other else {"type": "dropped", "name": n0, "cik": c0})
        elif str(now[2] or "").upper() == "OTC" and str(x0 or "").upper() != "OTC":
            changes[t] = {"type": "otc", "name": n0, "cik": c0, "was": x0}
    events, new_pend = [], {}
    for t, ch in sorted(changes.items()):
        key = json.dumps(ch, sort_keys=True)
        p = pend.get(t)
        if p and p.get("key") == key:
            events.append(dict(ch, symbol=t, date=p.get("first") or today, detected=today,
                               source="the SEC's ticker map (company_tickers_exchange.json), the same change on two runs", checked=None))
        else:
            new_pend[t] = {"key": key, "first": today}
    tickers = {}
    for t in sorted(set(watch) | set(old)):
        if t in new_pend and t in old:
            tickers[t] = list(old[t])                  # a pending change keeps the old row until it is confirmed
        elif t in cur:
            c, n, x = cur[t]
            tickers[t] = [c, x, n]
    return {"tickers": tickers, "pending": new_pend}, events


# ------------------------------------------------------------------------------------------------ build ---
def _slim(e):
    return {k: v for k, v in e.items() if v not in (None, "") or k in ("source", "checked")}


def build(lists, masters, events, detected, sec, today, now, errors=()):
    """lists / masters: {book: tickers.txt text | master.json doc | None}. -> the registry document."""
    priced, where = {}, {}
    for b in BOOKS:
        for t, info in priced_rows(masters.get(b)).items():
            priced.setdefault(t, info)
            where.setdefault(t, b)
    absent = {b for b in NEW_BOOKS if b not in lists and b not in masters}          # z377: not filled yet (main)
    partial = [b for b in BOOKS if masters.get(b) is None and b not in absent]
    hist = by_symbol(list(events) + [dict(e) for e in (detected or []) if isinstance(e, dict) and e.get("symbol") and e.get("type") in TYPES])
    out_lists, counts = {}, Counter()
    for b in BOOKS:
        if b in absent:
            continue
        txt = lists.get(b)
        if txt is None:
            out_lists[b] = {"error": "tickers.txt not read this run"}
            continue
        parsed = parse_list(txt)
        lines = []
        for i, raw, sym in parsed:
            r = classify(sym, priced, hist, sec, today, where, partial=bool(partial))
            if r:
                lines.append(dict({"line": i, "listed": raw, "symbol": sym}, **r))
                counts[r["status"]] += 1
        out_lists[b] = {"listed": len(parsed), "flagged": len(lines), "byStatus": dict(Counter(x["status"] for x in lines)), "lines": lines}
    symbols = {}
    for s, evs in sorted(hist.items()):
        past = [e for e in evs if e["date"] <= today]
        if not past:
            continue
        rec = {"events": [dict(_slim(e), text=describe(e)) for e in past], "now": describe(past[-1]), "nowType": past[-1]["type"]}
        re_ev = [e for e in past if e["type"] == "reassigned"]
        if re_ev:
            rec["sameCompanySince"] = re_ev[-1]["date"]
        if past[-1]["type"] in GONE:
            rec["gone"] = True
        symbols[s] = rec
    for s, evs in sorted(hist.items()):                # the successor knows where it came from (BNY: formerly BK)
        for e in evs:
            if e["date"] <= today and e.get("to") and e["type"] in ("renamed", "merged"):
                symbols.setdefault(e["to"], {}).setdefault("formerly", []).append(
                    {"symbol": s, "on": e["date"], "name": e.get("name"), "type": e["type"], "source": e.get("source"), "checked": e.get("checked"),
                     "text": f"{e['to']} was {s} until {e['date']} ({e.get('name') or s}" + (", merged" if e["type"] == "merged" else "") + ")"})
    flagged = sum(counts.values())
    return {"schema": SCHEMA, "build": BUILD, "asOf": now, "date": today, "rule": RULE,
            "counts": {"flagged": flagged, "byStatus": dict(counts), "symbols": len(symbols), "events": sum(len(v) for v in hist.values()),
                       "detected": len(detected or []), "priced": len(priced)},
            "secMap": {"read": bool(sec), "tickers": len(sec or {})},
            "partial": partial, "errors": list(errors),
            "symbols": symbols, "lists": out_lists}


def watch_set(lists, masters, events):
    out = set()
    for b in BOOKS:
        out |= {sym for _i, _r, sym in parse_list(lists.get(b) or "")}
        out |= set(priced_rows(masters.get(b)))
    for e in events:
        out.add(e["symbol"])
        if e.get("to"):
            out.add(norm(e["to"]))
    return {t for t in out if re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,11}", t)}


# ------------------------------------------------------------------------------------------------- I/O ---
def read(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def write_if_changed(path, doc, ignore=("asOf",)):
    old = read(path)
    strip = (lambda d: {k: v for k, v in d.items() if k not in ignore}) if isinstance(doc, dict) else (lambda d: d)
    if isinstance(old, dict) and strip(old) == strip(doc):
        return False
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    return True


def get(url, timeout=60, headers=None, text=False):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "valuatio-symbols"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    return body.decode("utf-8", "replace") if text else json.loads(body)


def main():
    today = date.today().isoformat()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lists, masters, errors = {}, {}, []
    for b in BOOKS:
        for path, dst, text in (("data/tickers.txt", lists, True), ("data/master.json", masters, False)):
            try:
                dst[b] = get(f"{RAW}/{b}/main/{path}", text=text)
            except Exception as e:                     # noqa: BLE001 - one unread file makes the run partial, not failed
                if b in NEW_BOOKS and getattr(e, "code", None) == 404:
                    continue                           # z377: the book isn't filled yet
                dst[b] = None
                errors.append(f"{b} {path}: {type(e).__name__}: {e}"[:200])
    events, bad = load_events(read(CONFIG, {}) or {})
    for x in bad:
        log(f"skipped a config/symbol_events.json line: {json.dumps(x)[:160]}")
    det = read(DETECTED, {}) or {}
    detected = [e for e in (det.get("events") or []) if isinstance(e, dict)]
    sec = {}
    if UA and "@" in UA:
        try:
            sec = sec_index(get(SEC_MAP_URL, headers={"User-Agent": UA}, timeout=90))
        except Exception as e:                         # noqa: BLE001
            errors.append(f"SEC ticker map: {type(e).__name__}: {e}"[:200])
    else:
        errors.append("SEC_USER_AGENT not set - the SEC's ticker map not read")
    if sec:
        snap, new = sec_diff(read(SEEN, {}) or {}, sec, watch_set(lists, masters, events), today)
        write_if_changed(SEEN, dict(snap, asOf=now, schema="valuatio-symbols-sec-seen/v1"))
        have = {(e.get("symbol"), e.get("type"), e.get("date")) for e in detected}
        new = [e for e in new if (e["symbol"], e["type"], e["date"]) not in have]
        if new:
            detected += new
            write_if_changed(DETECTED, {"schema": "valuatio-symbols-detected/v1", "asOf": now,
                                        "note": "Append-only: SEC ticker-map changes confirmed on two runs (symbols.sec_diff).", "events": detected})
            for e in new:
                log(f"detected: {describe(e)}")
        if snap["pending"]:
            log(f"{len(snap['pending'])} SEC change(s) seen once - waiting for the next run: " + ", ".join(sorted(snap["pending"]))[:300])
    reg = build(lists, masters, events, detected, sec, today, now, errors)
    changed = write_if_changed(REGISTRY, reg)
    c = reg["counts"]
    per = ", ".join(f"{b} {v.get('flagged')}" for b, v in reg["lists"].items() if "flagged" in v)
    log(f"z268: {c['flagged']} listed line(s) to look at ({per}) - " + ", ".join(f"{k} {v}" for k, v in sorted(c["byStatus"].items()))
        + f"; {c['symbols']} symbols with a history; the SEC map {reg['secMap']['tickers']} tickers"
        + (f"; partial (unread: {', '.join(reg['partial'])})" if reg["partial"] else "") + ("" if changed else " (unchanged)"))
    for e in errors:
        log(f"  {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
