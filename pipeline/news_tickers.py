#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/news_tickers.py
#
#  z376 (Claude Duet) - TICKERS THE NEWS NAMES THAT NO BOOK HAS (Collin 12-30: "Can we also get tickers pulled from news
#  articles? They may have some that were missing"). fetch_news.py reads each story for the names already in the books; a
#  company none of them has was dropped. On 12-30 the store's stories named Autodesk, Cintas, DraftKings, ADP, Cadence ...
#
#  WHERE A SYMBOL COMES FROM ('how'), in the headline and the summary:
#    tag    an exchange in front of it: (NASDAQ: CTAS), NYSE: $V
#    named  in brackets right behind the company's own name: Autodesk (ADSK). '(COO)' behind 'chief operating officer' is
#           not Cooper Companies: the words in front must be the company's as the SEC (a fund: Yahoo) writes it
#    cash   $CTAS, when the text also names the company ($SKY is a token, and Champion Homes)
#    linked Yahoo's own list of tickers on the story, the ones outside the books
#  A coin's symbol (z383): 'Ethereum (ETH)' and Yahoo's ETH mean the coin, which a book has as ETH-USD, not Grayscale's fund
#  under the same letters. For those (every X-USD of the books, and config coins) only an exchange in front counts: (NYSE: ETH).
#  WHAT IS KEPT: a separate story counts once (two sites with one headline are one story). A symbol is asked about when a
#  story's text names it (a fund: two stories), or Yahoo links it to two or more stories, and it is a real US listing: on the
#  SEC's ticker map with an exchange, or priced by Yahoo on a US exchange (most ETFs are not on the SEC's map). An
#  over-the-counter company is asked about from config otcMinCap up. Not asked: a symbol a book has in any form (BRK.B / BRK-B), another share class
#  of a company in the books (ZG when Z is there), one the symbol registry (symbols.py) says is gone, a new symbol whose old
#  one is still on a book's list (that is the registry's card), warrants, units, preferreds, mutual funds.
#  A run that could not read every book changes nothing: "in no book" has to be true. (A new book, TRAPP2-5, counts from the
#  first day its files answer.)
#
#  data/intake/news_candidates.json   every symbol seen, its state ('ask' goes to Review) and why
#  data/intake/decisions.json         Collin's answers, for good: accepted / declined, the company, the book it goes to and
#                                     the day it turned up on a book's list. A master ticker list in the app can read it as is
#  THE LOOP: cards() -> market_wrap.review_feed -> data/review/open.json -> the app (newtickers.js) -> XTRAPP reviewResolved
#      newticker:<T> = decided    newticker:<T>#yes = add it    newticker:<T>#no = not for the app
#  -> record() here, on the next news run. Neither is asked again, until he takes the answer back (z385, review_state.py): the
#  symbol then goes back to the candidates with the story it was asked with.
#
#  z406 - WHICH BOOK, AND IT GOES THERE BY ITSELF (Collin 12-30 1728 ET: "I want this automatically added into TRAPP2-6 is that
#  possible?"). assign() gives every accepted symbol that is on no list yet its book: by its Yahoo sector as TRAPP2-4 was split
#  (config sectors: technology, health care, consumer and media are TRAPP2-6), never past config maxPerBook (800) lines, counting
#  the ones on their way. A sector that isn't in the table, a fund, or a book that is full: config book (TRAPP2-6), then config
#  overflow. The book's own 15-minute loop takes the line from decisions.json (TRAPP2-CORE pipeline/take_tickers.py, z405), and
#  takes it out again when the answer is taken back. This job still writes to no tickers.txt.
#    --answers   only Review's answers and their books, no stories, no look-ups: trends.yml runs it every half hour in the session,
#                so an accepted ticker doesn't wait for the next news run. One whose sector isn't known yet does.
#
#  Runs in news.yml after fetch_news.py --dump (never fails that job). First run: also the stories already in Supabase
#  news_articles. tests/test_news_tickers.py is offline.
# ============================================================
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import news_names  # noqa: E402
import review_state  # noqa: E402
import symbols  # noqa: E402

BUILD = "z406"
SCHEMA = "valuatio-news-tickers/v1"
DECISIONS_SCHEMA = "valuatio-ticker-decisions/v1"
OUT = ROOT / "data" / "intake"
CANDIDATES = OUT / "news_candidates.json"
DECISIONS = OUT / "decisions.json"
CONFIG = ROOT / "config" / "ticker_intake.json"
SHOWN = 3                 # stories kept in full per symbol
KEYS = 80                 # story keys kept per symbol, so the same story is not counted twice
KEEP_DAYS = 180           # a symbol the news hasn't named for this long leaves the file
KEEP_ONCE_DAYS = 45       # ... when it was never asked about
LOOKUPS = 90              # Yahoo look-ups a run
RETRY_DAYS = 7            # an empty Yahoo answer is asked again after this long
BACKFILL_MAX = 60000
ID = re.compile(r"^newticker:([A-Z0-9][A-Z0-9.\-]*?)(?:#(yes|no))?$")

SYM = r"[A-Z]{1,5}(?:[.\-][A-Z]{1,2})?"
_US = (r"(?:NYSE(?:\s?(?:American|AMERICAN|Arca|ARCA|MKT))?|(?:NASDAQ|Nasdaq)(?:\s?(?:GS|GM|CM|Capital\sMarket|Global\sSelect(?:\sMarket)?|"
       r"Global\sMarket))?|AMEX|CBOE|Cboe(?:\sBZX)?|BATS|TXSE|OTC(?:\s?(?:QB|QX|PK|Pink|PINK|Markets))?)")
TAG = re.compile(r"(?<![A-Za-z])" + _US + r"\s*:\s*\$?(" + SYM + r")(?![A-Za-z0-9])")
BRACKET = re.compile(r"\(\s*\$?(" + SYM + r")\s*\)")
CASH = re.compile(r"(?<![A-Za-z0-9])\$(" + SYM + r")(?![A-Za-z0-9])")
TOKEN = re.compile(r"CRYPTO\s*:\s*\$?[A-Z0-9]+")                      # (CRYPTO: $SKY) is a coin
FUND = re.compile(r"\b(?:ETFs?|ETNs?|Fund|Trust|Shares)\b")
PLAIN = re.compile(r"^[A-Z]{1,5}(?:-[A-Z])?$")                       # what a US company, share class or fund looks like
US_CODES = {"NMS": "Nasdaq", "NGM": "Nasdaq", "NCM": "Nasdaq", "NYQ": "NYSE", "ASE": "NYSE American", "PCX": "NYSE Arca", "BTS": "Cboe"}
OTC_CODES = {"PNK", "OQB", "OQX", "OTC", "OEM", "OID", "OBB"}
TYPES = {"EQUITY": "Stock", "ETF": "ETF"}


def log(msg):
    print(f"[news-tickers] {msg}", flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def config(path=None):
    c = {"book": "TRAPP2-6", "atOnce": 100, "otcMinCap": 1e9, "ignore": [], "coins": [], "maxPerBook": 800, "sectors": {}, "overflow": []}
    c.update({k: v for k, v in (read(path or CONFIG, {}) or {}).items() if k in c})
    return c


# ------------------------------------------------------------------------------------------- the company's name ---
_QUOTES = str.maketrans({"’": "'", "‘": "'", "`": "'"})
_GENERIC = {str(w).lower() for w in news_names.load_config().get("generic") or []} | {"etf", "etfs", "etn", "trust", "company", "class"}


def company(name):
    """The SEC's name without its state or series tail: 'FIRST BANCORP /NC/' -> 'FIRST BANCORP'."""
    return re.sub(r"\s*[/\\][A-Z]{2,7}[/\\]?\s*$", "", str(name or "").translate(_QUOTES)).strip()


def names_it(name, sym, text, close=False):
    """Does the text say this company's name? One word of it that isn't an ordinary one (Autodesk, Lumentum), or all its
    words side by side ('Cooper Companies', 'First American'). close: the text is what stands right in front of '(SYM)' -
    there the symbol itself as the name counts too ('SAIC (SAIC)', 'MARA Holdings (MARA)')."""
    text = str(text or "").translate(_QUOTES)
    core = news_names.core_words(company(name))
    if not core or not text:
        return False
    for w in core:
        letters = re.sub(r"[^A-Za-z0-9]", "", w)
        if len(letters) >= 3 and w.lower() not in _GENERIC and re.search(r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])", text, re.I):
            return True
    whole = core if len(core) > 1 else re.findall(r"[A-Za-z0-9&'.\-]+", company(name))[:2]           # Cooper alone is anybody: 'Cooper Companies'
    if len(whole) > 1 and re.search(r"(?<![A-Za-z0-9])" + news_names._pat(whole) + r"(?![A-Za-z0-9])", text, re.I):
        return True
    if close and re.search(r"(?<![A-Za-z0-9])" + re.escape(core[0].title()) + r"\s*$", text):       # 'Cooper (COO)'
        return True
    return bool(close and re.search(r"(?<![A-Za-z0-9])" + re.escape(sym) + r"(?:\s+[A-Z][\w.,&]*){0,2}\s*$", text))


# ------------------------------------------------------------------------------------------------- one story ---
def mentions(head, summ, sec):
    """-> {symbol: {how, near}}: every US symbol the story's own text gives, the plainest way it gives it. 'near' is the text in
    front of a bracket whose symbol the SEC's map doesn't have (a fund), for the check against Yahoo's name."""
    out = {}
    text = TOKEN.sub(" ", f"{head or ''} \n {summ or ''}")

    def put(sym, how, **more):
        sym = symbols.norm(sym)
        if PLAIN.match(sym) and sym not in out:
            out[sym] = dict({"how": how}, **more)
    for m in TAG.finditer(text):
        s = symbols.norm(m.group(1))
        row = sec.get(s)
        put(s, "tag", **({} if not row or names_it(row[1], s, text) else {"odd": True}))
    for m in BRACKET.finditer(text):
        s = symbols.norm(m.group(1))
        near = text[max(0, m.start() - 70):m.start()].split("\n")[-1]
        row = sec.get(s)
        if row and names_it(row[1], s, near, close=True):
            put(s, "named")
        elif not row and FUND.search(near):
            put(s, "named", near=near.strip()[-60:])
    for m in CASH.finditer(text):
        s = symbols.norm(m.group(1))
        row = sec.get(s)
        if row and names_it(row[1], s, text):
            put(s, "cash")
    return out


def story_key(head):
    """One headline is one story, whichever site carries it."""
    return hashlib.sha1(re.sub(r"[^a-z0-9]+", "", str(head or "").lower()).encode("utf-8")).hexdigest()[:10]


RANK = {"tag": 0, "named": 0, "cash": 0, "linked": 1}


def coin_symbols(books, conf):
    """The letters a coin goes by: BTC where a book has BTC-USD, and config coins for the ones no book has."""
    return {t[:-4] for t in books if t.endswith("-USD")} | {str(t).upper() for t in conf.get("coins") or []}


def scan(items, cands, books, sec, ignore=(), coins=()):
    """Stories -> the candidates they name, added to cands in place. -> (stories read, new story mentions)."""
    n = hits = 0
    for a in items:
        head = a.get("headline")
        if not head:
            continue
        n += 1
        found = mentions(head, a.get("summary"), sec)
        for s in a.get("outside") or []:
            s = symbols.norm(str(s))
            if PLAIN.match(s):
                found.setdefault(s, {"how": "linked"})
        key = story_key(head)
        for s, f in found.items():
            if s in books or symbols.forms(s) & books or s in ignore or (s in coins and f["how"] != "tag"):
                continue
            c = cands.setdefault(s, {"n": 0, "named": 0, "k": [], "stories": []})
            if key in c["k"]:
                continue
            hits += 1
            c["n"] += 1
            c["named"] += RANK[f["how"]] == 0
            c["k"] = (c["k"] + [key])[-KEYS:]
            day = str(a.get("datetime") or a.get("published_at") or "")[:19]
            c["first"], c["last"] = min(filter(None, [c.get("first"), day]), default=""), max(c.get("last") or "", day)
            if f.get("near"):
                c["near"] = f["near"]
            c["stories"].append({"h": str(head)[:200], "u": a.get("url"), "s": a.get("source"), "at": day, "how": f["how"],
                                 **({"odd": True} if f.get("odd") else {})})
            c["stories"].sort(key=lambda x: x["at"], reverse=True)
            c["stories"].sort(key=lambda x: RANK[x["how"]])            # the ones whose text names it first, each newest first
            del c["stories"][SHOWN:]
    return n, hits


# ------------------------------------------------------------------------------------------- is it a listing? ---
def yahoo(sym):
    """What Yahoo - the books' own price source - says the symbol is. {} when it doesn't know it."""
    import yfinance as yf
    i = yf.Ticker(sym).info or {}
    price = i.get("regularMarketPrice") or i.get("currentPrice") or i.get("previousClose")
    if not i.get("quoteType") or not price:
        return {}
    cap = i.get("marketCap") or i.get("totalAssets")
    return {"name": i.get("longName") or i.get("shortName"), "type": str(i["quoteType"]).upper(), "ex": i.get("exchange"),
            "cap": float(f"{float(cap):.3g}") if cap else None,         # three figures: the file changes with news, not with prices
            "sector": str(i.get("sector") or "")}                       # z406: '' when Yahoo has none (a fund, a new listing)


_FUND_NAME = re.compile(r"\b(?:ETFS?|ETNS?|ISHARES|SPDR|PROSHARES|DIREXION|VANGUARD|WISDOMTREE)\b", re.I)
_MAYBE_FUND = re.compile(r"\b(?:TRUST|FUNDS?|SERIES)\b", re.I)        # Northern Trust is a bank, Invesco QQQ Trust a fund: Yahoo knows


def kind_of(row, y):
    """'Stock' | 'ETF' | None: not known yet."""
    if y:
        return TYPES.get(y.get("type"))
    name = str(row[1]) if row else ""
    return "ETF" if _FUND_NAME.search(name) else None if _MAYBE_FUND.search(name) else "Stock"


def judge(sym, c, sec, reg, held, listed, conf):
    """-> {state, why, name, exchange, type, cap}. held: {SEC company number: the symbol a book has it under}; listed:
    {symbol: book} from the tickers.txt lines."""
    r = (reg or {}).get(sym) or {}
    row, y = sec.get(sym), c.get("y")
    out = {"state": "wait", "name": (y or {}).get("name") or (company(row[1]) if row else None)}
    if r.get("gone"):
        return dict(out, state="gone", why=r.get("now"))
    old = next((f for f in r.get("formerly") or [] if f.get("symbol") in listed), None)
    if old:
        return dict(out, state="old-symbol", why=f"{old['symbol']}, its symbol until {old.get('on')}, is still on {listed[old['symbol']]}'s list")
    kind = kind_of(row, y)
    if row and kind == "Stock" and held.get(row[0]):                          # one fund family files under one number: not a class
        return dict(out, state="class", why=f"another share class of a company the books have as {held[row[0]]}")
    if y and y.get("type") not in TYPES:
        return dict(out, state="not-stock", why=f"Yahoo calls it {str(y['type']).lower()}")
    enough = c["named"] >= 1 or c["n"] >= 2
    ex = str(row[2]) if row and row[2] and str(row[2]).upper() != "OTC" else US_CODES.get((y or {}).get("ex"))
    if ex:
        if not row and c.get("near") and not names_it(y.get("name"), sym, c["near"], close=True):
            return dict(out, state="other", why=f"{sym} is {y.get('name')}, which is not what the story calls it")
        out.update(exchange=ex, type=kind or "Stock", cap=(y or {}).get("cap"))
        if kind == "ETF" and c["n"] < 2:
            return dict(out, state="once", why="one story so far: a fund is asked about from two")
        return dict(out, state="ask") if enough else dict(out, state="once", why="linked to one story by Yahoo, not named in its text")
    if (row and row[2]) or (y or {}).get("ex") in OTC_CODES:                # over the counter
        cap = (y or {}).get("cap")
        if cap and cap >= conf["otcMinCap"] and enough:
            return dict(out, state="ask", exchange="OTC", type="Stock", cap=cap)
        return dict(out, state="otc", why="trades over the counter" + (f", worth {money(cap)}" if cap else ", market value not known"))
    if y is None and not c.get("tried"):
        return dict(out, why="not looked up yet") if enough else dict(out, state="once", why="linked to one story by Yahoo, not named in its text")
    return dict(out, state="unlisted", why="neither the SEC's ticker map nor Yahoo has a US listing under it")


def money(v):
    if not isinstance(v, (int, float)) or v <= 0:
        return ""
    for cut, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if v >= cut:
            return f"${v / cut:.3g}{unit}"
    return f"${v:,.0f}"


def settle(cands, sec, reg, books, listed, conf, decided=(), lookup=None, today=None, limit=LOOKUPS):
    """Every candidate judged, Yahoo asked where its answer is missing. In place. -> look-ups made."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    coins = coin_symbols(books, conf)
    for s in [s for s in cands if s in books or symbols.forms(s) & books or s in decided or s in conf["ignore"]
              or (s in coins and all(x["how"] != "tag" for x in cands[s]["stories"]))]:
        del cands[s]                                                 # a book has it now, it is answered, or it is a coin
    old = lambda days: (datetime.fromisoformat(today) - timedelta(days=days)).date().isoformat()   # noqa: E731
    for s in [s for s, c in cands.items() if (c.get("last") or today)[:10] < old(KEEP_DAYS if c.get("state") == "ask" else KEEP_ONCE_DAYS)]:
        del cands[s]
    held = {}
    for t in sorted(books):
        if t in sec:
            held.setdefault(sec[t][0], t)
    order = {t: i for i, t in enumerate(sec)}                         # the SEC's map runs from the largest company down
    calls = refused = 0
    for s in sorted(cands, key=lambda s: (-cands[s]["named"], -cands[s]["n"], order.get(s, 1e9), s)):
        c = cands[s]
        v = judge(s, c, sec, reg, held, listed, conf)
        asks = v["state"] in ("ask", "wait", "otc", "unlisted") and (c["named"] >= 1 or c["n"] >= 2)
        again = (c.get("y") or {}).get("type") == "EQUITY" and "sector" not in c["y"] and v["state"] == "ask"        # z406: looked up before the sector was kept
        if lookup and asks and calls < limit and refused < 5 and (again or (not c.get("y") and (c.get("tried") or "") <= old(RETRY_DAYS))):
            calls += 1
            try:
                got = lookup(s)
                c["tried"], refused = today, 0
                if got:
                    c["y"] = got
                elif again:
                    c["y"] = dict(c["y"], sector="")
            except Exception as e:                                   # noqa: BLE001 - asked again next run; five in a row: Yahoo is refusing
                refused += 1
                log(f"  Yahoo on {s}: {type(e).__name__}: {str(e)[:100]}")
            v = judge(s, c, sec, reg, held, listed, conf)
        for k in ("state", "why", "name", "exchange", "type", "cap"):
            c.pop(k, None)
        c.update({k: x for k, x in v.items() if x is not None})
    by = {}
    for s, c in cands.items():                                       # two classes of one new company: one question
        if c["state"] == "ask" and s in sec and c.get("type") != "ETF":
            by.setdefault(sec[s][0], []).append(s)
    for group in by.values():
        first, *rest = sorted(group, key=lambda s: (-cands[s]["named"], -cands[s]["n"], order[s]))
        for s in rest:
            cands[s].update(state="class", why=f"another share class of {first}, which is asked about")
    return calls


# ------------------------------------------------------------------------------------------- Review's answers ---
def answers(resolved):
    """XTRAPP reviewResolved -> {symbol: {answer, at}}. The later of two answers stands; a card that left Review with neither is
    'dismissed' (not asked again)."""
    out = {}
    for k, at in (resolved or {}).items():
        m = ID.match(str(k))
        if not m:
            continue
        t, a = m.groups()
        cur = out.get(t)
        new = {"answer": {"yes": "accepted", "no": "declined"}.get(a, "dismissed"), "at": str(at)}
        if cur is None or (a and (cur["answer"] == "dismissed" or cur["at"] < new["at"])):
            out[t] = new
    return out


def record(dec, resolved, cands, listed, conf, now=None, undone=None):
    """New answers -> the decisions doc, with what was known when it was asked. -> (doc, how many changed). An answer stays
    when XTRAPP forgets it (120 days); a later yes or no replaces it. z385: one that was taken back (undone:
    review_state.taken_back) leaves the doc, and its symbol is a candidate again."""
    now = now or now_iso()
    d = {t: dict(v) for t, v in ((dec or {}).get("decisions") or {}).items()}
    earlier = list((dec or {}).get("earlier") or [])
    n = 0
    for i, at in sorted((undone or {}).items()):
        m = ID.match(str(i))
        t = m.group(1) if m and not m.group(2) else None
        cur = d.get(t)
        if not cur or at <= str(cur.get("at") or ""):
            continue
        earlier.append(review_state.ended(cur, at, "put back", symbol=t))
        del d[t]
        n += 1
        st = cur.get("story") or {}
        if t not in cands and st.get("h"):                           # the news may not name it again soon: the question it was
            cands[t] = {"n": cur.get("stories") or 1, "named": int(st.get("how") != "linked"), "k": [story_key(st["h"])],
                        "stories": [{**{k: st[k] for k in ("h", "u", "s", "at") if st.get(k)}, "how": st.get("how") or "named", "at": st.get("at") or at[:19]}],
                        "first": st.get("at") or at[:19], "last": at[:19]}
    for t, a in answers(resolved).items():
        cur = d.get(t)
        if cur and (cur.get("answer") == a["answer"] or a["answer"] == "dismissed" or a["at"] < str(cur.get("at") or "")):
            continue
        c = cands.get(t) or {}
        row = {k: (cur or {}).get(k) for k in ("name", "exchange", "type", "sector", "stories", "story", *(("addedTo", "addedOn") if listed.get(t) else ()))
               if (cur or {}).get(k) is not None}                    # z406: accepted again after its line went: it isn't on a list any more
        row.update({k: c[k] for k in ("name", "exchange", "type") if c.get(k)})
        if (c.get("y") or {}).get("sector") is not None:
            row["sector"] = c["y"]["sector"]
        if c.get("stories"):
            row.update(stories=c.get("n"), story={k: c["stories"][0][k] for k in ("h", "u", "s", "at", "how") if c["stories"][0].get(k)})
        if cur and cur.get("answer") != "dismissed":
            earlier.append(review_state.ended(cur, a["at"], "changed", symbol=t))
        row.update(answer=a["answer"], at=a["at"], recordedAt=now, source="news")          # its book: assign(), below
        d[t] = row
        n += 1
    for t, row in d.items():                                         # accepted, and now a line on a book's list
        if row.get("answer") == "accepted" and not row.get("addedTo") and listed.get(t):
            row.update(addedTo=listed[t], addedOn=now[:10])
            n += 1
    doc = {"_schema": DECISIONS_SCHEMA, "note": "Collin's answers in Review to 'the news names a ticker no book has: add it?' (z376), "
           "one row per symbol, kept for good. accepted: the line goes into book's data/tickers.txt, and that book's own loop puts it there "
           "(z405, z406; addedTo / addedOn once it is there). "
           "declined / dismissed: not asked again. earlier: answers taken back or changed since (z385). Written by pipeline/news_tickers.py from XTRAPP reviewResolved.",
           "decisions": dict(sorted(d.items())), **({"earlier": earlier} if earlier else {})}
    return doc, n


# --------------------------------------------------------------------------------------- z406: which book ---
def home(sector, room, conf):
    """The book a ticker of this sector goes to: its sector's own, else config book, else the next with a free place. None: all are full."""
    first = (conf.get("sectors") or {}).get(sector or "") or conf["book"]
    return next((b for b in dict.fromkeys([first, conf["book"], *(conf.get("overflow") or [])]) if room.get(b, 0) > 0), None)


def assign(dec, cands, counts, conf, wait=False):
    """In place: 'book' for every accepted symbol that is on no list yet, the oldest answer first, each taking a place, and for every
    symbol asked about (where it would go now). counts: {book: lines in its list}. wait: a company whose sector was never looked up
    gets no book yet (the news run looks it up and assigns it). -> how many decisions changed."""
    cap = conf.get("maxPerBook") or 800
    room = {b: cap - n for b, n in counts.items()}
    changed = 0
    rows = ((dec or {}).get("decisions") or {}).items()
    for _t, row in sorted(((t, r) for t, r in rows if r.get("answer") == "accepted" and not r.get("addedTo")), key=lambda x: (str(x[1].get("at") or ""), x[0])):
        b = None if wait and "sector" not in row and row.get("type") != "ETF" else home(row.get("sector"), room, conf)
        if b:
            room[b] -= 1
        if row.get("book") != b:
            row.update(book=b) if b else row.pop("book", None)
            changed += 1
    for c in cands.values():
        c.pop("book", None)
        if c.get("state") == "ask" and ("sector" in (c.get("y") or {}) or c.get("type") == "ETF"):
            b = home((c.get("y") or {}).get("sector"), room, conf)
            if b:
                c["book"] = b
    return changed


def missing_sectors(dec, lookup, limit=25):
    """In place: the sector of an accepted company that was never looked up (it was accepted before its turn). -> look-ups made."""
    n = 0
    for t, row in ((dec or {}).get("decisions") or {}).items():
        if row.get("answer") == "accepted" and not row.get("addedTo") and "sector" not in row and row.get("type") != "ETF" and n < limit:
            n += 1
            try:
                row["sector"] = str((lookup(t) or {}).get("sector") or "")
            except Exception as e:                                   # noqa: BLE001 - it goes to config book now; asked again while it isn't listed
                log(f"  Yahoo on {t}: {type(e).__name__}: {str(e)[:100]}")
    return n


# ------------------------------------------------------------------------------------------- Review's cards ---
def cards(doc, conf=None):
    """One Review card per symbol to ask about, the most named first (then the largest), at most config atOnce at a time."""
    conf = conf or config()
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return []
    ask = [(s, c) for s, c in (doc.get("items") or {}).items() if isinstance(c, dict) and c.get("state") == "ask" and c.get("stories")]
    ask.sort(key=lambda x: (-x[1]["n"], -(x[1].get("cap") or 0), x[0]))
    out = []
    for s, c in ask[:conf["atOnce"]]:
        n, st = c["n"], c["stories"]
        kind = "fund" if c.get("type") == "ETF" else "company"
        named, more = c["named"], n - c["named"]                         # z387: SKHY read 'Named in 26 stories'; 3 name it, Yahoo links the rest
        said = ((f"Named in {named} separate stories" if named > 1 else "Named in one story") + (f", and Yahoo links it to {more} more" if more else "")
                if named else f"Yahoo links it to {n} stories, none of which names it in its text")
        out.append({"id": f"newticker:{s}", "type": "dataCheck", "source": "News", "area": "News", "kind": "newticker", "sev": "watch",
                    "ticker": s, "name": c.get("name") or s, "exchange": c.get("exchange"), "secType": c.get("type") or "Stock",
                    "mcap": c.get("cap"), "n": named or n, **({"book": c["book"]} if c.get("book") else {}), **({"sector": c["y"]["sector"]} if (c.get("y") or {}).get("sector") else {}),
                    "label": f"{s}: add {c.get('name') or 'it'} to the app? The news names this {kind}, and no book has it",
                    "detail": (f"{c.get('exchange')} {'ETF' if kind == 'fund' else 'stock'}" + (f", {money(c.get('cap'))}" if c.get("cap") else "")
                               + f". {said}: \"{st[0]['h']}\""
                               + (f" ({st[0]['s']})" if st[0].get("s") else "")
                               + (". The story doesn't write the company's name, so check that it means this one" if st[0].get("odd") else ""))[:900],
                    "stories": [{k: x[k] for k in ("h", "u", "s", "at", "how") if x.get(k)} for x in st]})
    return out


# ------------------------------------------------------------------------------------------------------- I/O ---
def stored_stories(max_rows=BACKFILL_MAX):
    """The stories already in Supabase news_articles (the first run only)."""
    import fetch_news as fn
    out = []
    while len(out) < max_rows:
        q = f"/rest/v1/{fn.SB_TABLE}?select=url,headline,summary,source,published_at&order=id.asc&limit=1000&offset={len(out)}"
        rows = json.loads(fn._sb("GET", q) or b"[]")
        out += rows
        if len(rows) < 1000:
            break
    return out


FOUNDING = ("TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4")   # the books there are on 12-30: always needed


def read_lists():
    """Every book's tickers.txt -> ({symbol: the first book that lists it}, {book: how many it lists})."""
    listed, got = {}, {}
    for b in symbols.BOOKS:
        try:
            names = {s for _i, _raw, s in symbols.parse_list(symbols.get(f"{symbols.RAW}/{b}/main/data/tickers.txt", text=True))}
            for s in names:
                listed.setdefault(s, b)
            got[b] = len(names)
        except Exception as e:                                       # noqa: BLE001
            log(f"{b} data/tickers.txt: {type(e).__name__}: {str(e)[:80]}")
    return listed, got


def run(dump, *, sec, reg, listed, resolved, prev, dec, conf, stored=None, lookup=None, now=None, undone=None, counts=None):
    """One run, no network of its own. -> (candidates doc, decisions doc, a line for the log)."""
    now = now or now_iso()
    books = {str(t).upper() for t in dump.get("universe") or []} | set(listed)
    books |= {f for t in books for f in symbols.forms(t)}
    cands = {s: c for s, c in ((prev or {}).get("items") or {}).items() if isinstance(c, dict)}
    first = not (prev or {}).get("filled")
    stories = hits = 0
    for batch in ([stored] if first and stored else []) + [dump.get("items") or []]:
        a, b = scan(batch, cands, books, sec, set(conf["ignore"]), coin_symbols(books, conf))
        stories, hits = stories + a, hits + b
    dec, changed = record(dec, resolved, cands, listed, conf, now, undone) if resolved is not None else (dec, 0)
    calls = missing_sectors(dec, lookup) if lookup else 0             # z406
    calls += settle(cands, sec, reg, books, listed, conf, decided=set((dec or {}).get("decisions") or {}), lookup=lookup, today=now[:10])
    assign(dec, cands, counts if counts is not None else {**{b: 0 for b in symbols.BOOKS}, **Counter(listed.values())}, conf)
    by = Counter(c["state"] for c in cands.values())
    doc = {"schema": SCHEMA, "build": BUILD, "asOf": now, "filled": bool((prev or {}).get("filled") or stored), "book": conf["book"],
           "states": {"ask": "in Review", "once": "one story so far, and that is not enough to ask (a fund, or a link by Yahoo alone)", "class": "a book has the company under another symbol",
                      "otc": "over the counter, small or of unknown size", "unlisted": "no US listing found", "gone": "the symbol registry says it stopped",
                      "old-symbol": "a book lists its old symbol", "not-stock": "neither a stock nor an ETF", "other": "the story means something else",
                      "wait": "not looked up yet"},
           "counts": dict(sorted(by.items())), "items": dict(sorted(cands.items()))}
    line = (f"{BUILD}: {stories} stories read, {hits} new mentions · {len(cands)} symbols outside the books: "
            + ", ".join(f"{k} {v}" for k, v in by.most_common()) + f" · {calls} Yahoo look-ups · {changed} answer(s) recorded")
    return doc, dec, line


def on_the_way(dec):
    """The accepted symbols that are on no list yet, for the log: 'SKHY to TRAPP2-6'."""
    def say(r):
        return f"to {r['book']}" if r.get("book") else "(no book has room)" if "sector" in r or r.get("type") == "ETF" else "(its sector first, at the next news run)"
    rows = [(t, r) for t, r in ((dec or {}).get("decisions") or {}).items() if r.get("answer") == "accepted" and not r.get("addedTo")]
    return (" · on the way: " + ", ".join(f"{t} {say(r)}" for t, r in rows[:8]) + (f" and {len(rows) - 8} more" if len(rows) > 8 else "")) if rows else ""


def read_answers():
    """Review's answers -> (reviewResolved as it stands, what was taken back), or (None, None) when XTRAPP can't be read."""
    import people_review
    xt = people_review.read_xtrapp()
    if not isinstance(xt, dict) or not isinstance(xt.get("reviewResolved"), dict):
        log("XTRAPP not read - Review's answers are recorded on a later run")
        return None, None
    return review_state.live(xt), review_state.taken_back(xt.get("reviewHistory"))      # z385


def answers_only(now=None):
    """z406, --answers: Review's answers recorded and given their books between two news runs. No stories, no look-ups. The
    candidates file is written only when an answer was taken back (its question goes back in there)."""
    prev, dec = read(CANDIDATES, {}) or {}, read(DECISIONS, {}) or {}
    if prev.get("schema") != SCHEMA:
        log("no candidates yet - the news run comes first")
        return 0
    listed, counts = read_lists()
    unread = sorted((set(FOUNDING) | set(prev.get("books") or [])) - set(counts))
    if unread:
        log(f"::warning::{', '.join(unread)} couldn't be read - Review's answers are recorded on a later run")
        return 0
    resolved, undone = read_answers()
    if resolved is None:
        return 0
    conf, items = config(), dict(prev.get("items") or {})
    dec, n = record(dec, resolved, items, listed, conf, now, undone)
    n += assign(dec, {}, counts, conf, wait=True)
    if set(items) != set(prev.get("items") or {}):
        symbols.write_if_changed(CANDIDATES, dict(prev, items=dict(sorted(items.items()))))
    if dec.get("decisions") or DECISIONS.exists():
        symbols.write_if_changed(DECISIONS, dec)
    log(f"{BUILD}: {n} change(s) from Review's answers{on_the_way(dec)}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="tickers the news names that no book has")
    ap.add_argument("--dump", help="the file fetch_news.py --dump wrote")
    ap.add_argument("--answers", action="store_true", help="only Review's answers and their books (z406)")
    args = ap.parse_args(argv)
    if args.answers:
        return answers_only()
    if not args.dump:
        ap.error("--dump FILE or --answers")
    dump = read(args.dump)
    if not isinstance(dump, dict) or not dump.get("items"):
        log("::warning::no stories from this run - nothing changed")
        return 0
    prev = read(CANDIDATES, {}) or {}
    listed, lists = read_lists()
    prices = set(dump.get("booksRead") or [])
    unread = sorted((set(FOUNDING) | set(prev.get("books") or [])) - (set(lists) & prices))
    if unread:
        log(f"::warning::{', '.join(unread)} couldn't be read in full - nothing changed, so no ticker is called missing by mistake")
        return 0
    try:
        sec = symbols.sec_index(symbols.get(symbols.SEC_MAP_URL, headers={"User-Agent": symbols.UA}, timeout=90)) if "@" in symbols.UA else {}
    except Exception as e:                                           # noqa: BLE001
        log(f"the SEC's ticker map: {type(e).__name__}: {str(e)[:120]}")
        sec = {}
    if not sec:
        log("::warning::the SEC's ticker map wasn't read (SEC_USER_AGENT set?) - nothing changed")
        return 0
    resolved, undone = read_answers()
    stored = None
    if not prev.get("filled"):
        try:
            stored = stored_stories()
            log(f"first run: {len(stored)} stories from the store")
        except Exception as e:                                       # noqa: BLE001 - without it: this run's stories only, the store next time
            log(f"the store wasn't read: {type(e).__name__}: {str(e)[:120]}")

    def lookup(s):
        time.sleep(0.3)
        return yahoo(s)
    reg = (read(symbols.REGISTRY, {}) or {}).get("symbols") or {}
    doc, dec, line = run(dump, sec=sec, reg=reg, listed=listed, resolved=resolved, prev=prev, dec=read(DECISIONS, {}) or {}, conf=config(),
                         stored=stored, lookup=lookup, undone=undone, counts=lists)
    doc["books"] = sorted(set(lists) & prices)
    changed = symbols.write_if_changed(CANDIDATES, doc)
    if dec.get("decisions") or DECISIONS.exists():                   # z385: the only answer can be taken back
        symbols.write_if_changed(DECISIONS, dec)
    log(line + on_the_way(dec) + ("" if changed else " (unchanged)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
