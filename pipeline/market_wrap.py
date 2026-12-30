#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/market_wrap.py
#  z317 - THE YEAR (periods.yearly / prevYear; off-day inspection 12-26, STATUS §1r entry 110): the year to date from the
#  last close of the year before, every line against the S&P 500: the US indices, the 11 sectors, bond funds, commodities,
#  crypto, the dollar, the 10-year and the VIX from the same histories as the other periods, plus the world's indices
#  (in their own currency) and AGG / LQD / silver / ether from data/derived/market.json, each with its own date. The S&P
#  500's path (up and down days, best and worst, the deepest fall) from its daily closes. finalClose / sessionsLeft: the
#  year's last session; once it has closed the year is "complete", and from the first session of the new year it moves to
#  prevYear while the new year starts at 0. PRICE changes: no dividends or interest (SR-138: a bond fund's year looks
#  worse than it was) - the block says so.
#  z216 - THE MARKET WRAP + THE DISCREPANCY REPORT. One file the app's Market Wrap button (wrap.js) reads,
#  data/wrap/latest.json:
#    periods   daily (the latest session, provisional while it trades), weekly (week to date), monthly (month to
#              date), prevWeek / prevMonth (the last complete ones): the indices, sectors, the 10-year, credit, the
#              dollar, oil / gold / copper, bitcoin and the VIX over the period; breadth and the sell-off read;
#              options positioning; both books (the bot's P&L against the S&P 500, its opens and closes; the quant
#              book) - each with a headline and bullets written from the numbers
#    macro     the official GDP/CPI quad and the market nowcast axis by axis (with what drives the nowcast), the
#              latest monthly hard data, regime certainty, QUANT's regime gate re-derived with its own rule
#    checks    every place two readings of the same thing disagree, an input is older than its schedule, or a
#              number is missing:
#                error       a data problem to fix: a number missing, two sources disagreeing on the same quantity,
#                            a reading built from inputs that have since changed, a loop not running
#                stale       an input older than its schedule
#                divergence  two INDEPENDENT measures disagree - information, not an error. The official GDP/CPI
#                            quad vs the market nowcast: in the z216 back-test (2006-2026, real-time GDP / CPI
#                            release lags, the nowcast rebuilt with TRAPP2-1 quad_nowcast.py's math) they named the
#                            same quad in 23 % of 247 months - 26 % is what chance gives with their mixes - and a
#                            monthly hard-data growth axis instead of GDP agreed 28 %: no definition makes them agree
#                watch       worth a look            ok    checked and consistent
#    snapshot  what the pipeline read, one line per desk - the app's Copy report puts it next to what the browser read
#  Runs right after pipeline/trends.py in .github/workflows/trends.yml (every 30 min in the session + 1845 ET) and
#  reads TRAPP2-1 through that job's t21_mirror cache. Reads: ANALYTICS' own files (trends, warning, Data Health),
#  TRAPP2-1 (quad, regime certainty, quad calls, 4 FRED series, the trends symbols' histories - mirror first, then
#  GitHub), TRAPP2 (same-symbol ETF history when TRAPP2-1 has none), TRAPP2-BOT, TRAPP2-QUANT, TRAPP2-OPTIONS (public
#  raw files). No secrets. Writes only when something other than generatedAt changed. Never fails the job.
#  Env: WRAP_NOW=ISO (tests) · WRAP_OFFLINE=1 (no fetches; tests hand build() a fixture dict).
#
#  z220 - THE FINANCIAL STATEMENTS AND THE REVIEW FEED (owner 12-17: "We can't have missing data ... the report should
#  list anything a human may miss that would send it to review ... part of the same branching and logic as Review and
#  the XTRAPP file"):
#    checks    + Financials: the audit of every equity's statements (fin_audit.py -> data/fin/audit.json): companies
#              with no statements, fields no source has (current liabilities, total liabilities, EPS ...), statements
#              older than the company's latest 10-Q / 10-K, SEC vs Yahoo disagreements, broken identities (assets =
#              liabilities + equity), ratios that don't match, and how far the SEC statements roll-out has got
#    review    every error / stale check and every open Financials card -> data/review/open.json, ONE feed the app's
#              Review hub takes in (datareview.js). Ids are stable: a wrap check is wrap:<check>:<session>, a
#              Financials card fin:<ticker>:<kind>:... What a human decides in Review (XTRAPP reviewResolved) is read
#              back here every run - a reviewed check stays in the report marked "reviewed", it isn't sent again; a
#              value entered in Review rides in XTRAPP finFixes and the audit, the Financials page and this report
#              all read it.
#
#  z392 - NOTHING LEFT OUT (Collin 12-30: "lets list all the companies that need fixed ... please be overly transparent with what needs
#  fixed including review"; SR-248): Review's feed is two files, data/review/open.json (the first 400 cards, errors first, and the news
#  cards) and data/review/rest.json (every other card, and what isn't a card with why: held). A card carries the company's name, the
#  filing's link, the last figure for the line it misses, a balance sheet's own figures. The report names every company.
#  z234 - THE BOT LEDGER AUDIT: TRAPP2-BOT writes data/ledger_audit.json with every journal write (pipeline/ledger_audit.py -
#  a loss beyond what a position could lose, an option exit at an impossible value, a stop on a quote the stock doesn't
#  explain, a round trip or an open position on a quote nobody trades, no price, a bankroll that isn't the ledger). Here:
#  "bot.ledger" in the report and ONE Review card per trade ("Bot ledger audit", id ledger:<trade>:<checks>), decided in
#  Review like a Financials card; the owner's corrections (TRAPP2-BOT config/trade_corrections.json) listed with it.
#  z233 - Financials: "fin.missing" (error) counts only the cards that are errors - a core figure missing; a secondary line or
#  a foreign filer's quarter is its own watch line, "fin.missing.watch" (12-19: the headline said 99 companies, 23 were
#  errors). The audit (fin_audit.py z233) ranks cards by market cap in dollars, so the Review feed's order is dollars too.
#  z231 - context facts gain the calendar-window fact ("window": this week's run vs the same weekdays in every earlier
#  same-month week since 2006; owner 12-18, Collin's 1930 Christmas-week stat). Only pipeline/context_facts.py changed.
#  z223 - CONTEXT FACTS (owner 12-18: "Random but important facts" - "If the year ended right now, SPX will have put up
#  its 44th best calendar return out of 70 years"):
#    credit    z247: pipeline/credit_context.py - credit spreads as context (STATUS §1r entries 8, 11): one more In-context
#              sentence while a credit-stress episode is on, set against what usually followed and the banks
#    context   pipeline/context_facts.py: the S&P 500's year-to-date price change ranked against every calendar year
#              since 1957 (config/spx_year_end.json + TRAPP2-1's daily ^GSPC), and - when notable - its distance from the
#              52-week high, a run of up / down days, the biggest one-day move in a while, and volatility at an extreme;
#              one computed sentence each. Its checks (the year-end table vs the daily file and vs Shiller) ride in
#              checks under area "Context". Reads data/warning/series/SPXM.json (ANALYTICS) as the Shiller cross-check.
# ============================================================
import gzip
import hashlib
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ontime  # noqa: E402  - the repo's NYSE calendar (holidays / trading_day): one calendar for ANALYTICS
import context_facts  # noqa: E402  - z223: the "In context" sentences (S&P 500 year rank, drawdown, streak ...)
import credit_context  # noqa: E402  - z247: credit spreads as context - one more "In context" sentence
import company_recap  # noqa: E402  - z375: which companies were bought, went bankrupt or left their exchange
import news_tickers  # noqa: E402  - z376: Review's cards for tickers the news names that no book has
import private_read  # noqa: E402  - z239: XTRAPP / TRAPP2-PORT are key-only (PRIVATE_READ_TOKEN) + the privacy guard
import review_state  # noqa: E402  - z385: Review's decisions without the ones that were put back

if os.environ.get("WRAP_OFFLINE") != "1":
    try:
        import t21_mirror  # noqa: E402
        t21_mirror.install()                      # TRAPP2-1 raw URLs: the local runner's mirror first, then GitHub
    except Exception:                             # noqa: BLE001 - GitHub only
        t21_mirror = None

BUILD = "z397+z394"               # z394: people's names first name first, "Not specific enough", name cards, answers that come back (again); z397: the holder question asks what role the person has; z392: the errors first in Review, no card dropped (data/review/rest.json), every name in the report; z276: Review asks about 5 %+ holders no officer on file matches (data/sec/holders/open.json, kind 'holder'); z273: a book's quote sources row flagged watch (the fallback carried its last pass) is a Market Wrap card; z268: the symbol registry's per-book tickers.txt cards (data/symbols/registry.json) in Review + the report line; z265: the SEC leadership's same-person questions (data/sec/same_person/open.json) in Review; z259: a whole book missing is one card (Data Health booksDown); z250: no negative zero ("-0 bp"); z239 before
SCHEMA = "valuatio-market-wrap/v1"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "wrap"
RAW = "https://raw.githubusercontent.com/TheMostLocal"
OWNER = RAW.rsplit("/", 1)[1]
ET = ZoneInfo("America/New_York")
UTC = timezone.utc
ANALYTICS, MACRO_BOOK, PROXY_BOOK = "TRAPP2-ANALYTICS", "TRAPP2-1", "TRAPP2"
XTRAPP = "XTRAPP"                                 # z220: the human corrections store (reviewResolved, finFixes)
REVIEW = DATA / "review"
REVIEW_SCHEMA = "valuatio-review-feed/v1"
TO_REVIEW = ("error", "stale")                    # what a human must look at; divergence / watch stay in the report
FIN_AGE_H = 40                                    # the audit runs after each SEC run (0705 / 1810 ET weekdays) + nightly
REVIEW_MAX = 400                                  # the first file, data/review/open.json; z392: the cards after these are in rest.json, none is dropped
FIN_FIRST = 200                                   # z392: how many SEC-vs-Yahoo / secondary-line cards go ahead of the people questions

# the trends card set (pipeline/trends.py - tests/test_market_wrap.py checks the two lists agree)
INDICES = [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^DJI", "Dow"), ("^RUT", "Russell 2000"), ("^NYA", "NYSE Composite")]
VOLS = [("^VIX", "VIX")]
SECTORS = [("XLK", "Technology"), ("XLC", "Communication Services"), ("XLY", "Consumer Discretionary"),
           ("XLF", "Financials"), ("XLV", "Healthcare"), ("XLI", "Industrials"), ("XLP", "Consumer Staples"),
           ("XLE", "Energy"), ("XLU", "Utilities"), ("XLB", "Materials"), ("XLRE", "Real Estate")]
CROSS = [("^TNX", "10-year yield"), ("DX-Y.NYB", "Dollar index"), ("CL=F", "WTI crude"), ("GC=F", "Gold"),
         ("HG=F", "Copper"), ("BTC-USD", "Bitcoin"), ("HYG", "High yield (HYG)"), ("TLT", "Long Treasuries (TLT)")]
SYMS = [s for s, _ in INDICES + VOLS + SECTORS + CROSS]
NAMES = dict(INDICES + VOLS + SECTORS + CROSS)
GROUP = dict([(s, "index") for s, _ in INDICES] + [("^VIX", "vol")] + [(s, "sector") for s, _ in SECTORS]
             + [("^TNX", "rates"), ("TLT", "rates"), ("HYG", "credit"), ("DX-Y.NYB", "fx"), ("CL=F", "commodity"),
                ("GC=F", "commodity"), ("HG=F", "commodity"), ("BTC-USD", "crypto")])
YIELDS = {"^TNX"}                                 # a yield: the change is in basis points
SAME_IN_PROXY = {s for s, _ in SECTORS} | {"HYG", "TLT"}   # TRAPP2 carries these same-symbol ETFs
CARD_KEYS = ("indices", "vol", "sectors", "cross")

QUAD_NAMES = {1: "Goldilocks", 2: "Reflation", 3: "Stagflation", 4: "Deflation"}
AXES = {1: (1, -1), 2: (1, 1), 3: (-1, 1), 4: (-1, -1)}    # (growth, inflation)
# TRAPP2-1 pipeline/quad_nowcast.py (z177): each signal is tanh(z of its 1- and 3-month change / 1.5), rising = +
NOWCAST_W = {"growth": {"BAMLH0A0HYM2": -0.30, "T10Y2Y": 0.25, "DCOILWTICO": 0.15, "VIXCLS": -0.20, "DGS2": 0.10},
             "inflation": {"DCOILWTICO": 0.45, "DGS10": 0.25, "DEXUSEU": 0.20, "T10Y2Y": 0.10}}
NOWCAST_DEAD = 0.04
DRIVER = {"VIXCLS": "VIX", "T10Y2Y": "2s10s curve", "DCOILWTICO": "WTI oil", "DEXUSEU": "EUR/USD",
          "BAMLH0A0HYM2": "HY spread", "DGS10": "10-year yield", "DGS2": "2-year yield"}
HARD = (("INDPRO", "industrial production"), ("PAYEMS", "payrolls"), ("RSAFS", "real retail sales"))
BACKTEST = {"months": 247, "from": "2006-01", "to": "2026-10", "sameQuad": 23, "chance": 26, "monthlyAxis": 28,
            "growthAxis": 50, "inflationAxis": 51, "since2023": 25,
            "method": "month ends; official = GDP once its advance print is out + the CPI released that month; the "
                      "nowcast rebuilt from FRED with quad_nowcast.py's math; monthly axis = industrial production, "
                      "payrolls, real retail sales (3-month change of each one's year-on-year rate, MAD-scaled)"}
CERT_THRESHOLD = 0.65
CERT_MAX_AGE_DAYS = 4                             # TRAPP2-QUANT quant/macro.py: an older file is no evidence NOW
SEV_ORDER = {"error": 0, "stale": 1, "divergence": 2, "watch": 3, "ok": 4}


# ------------------------------------------------------------------------------------------------ plumbing ---
def log(*a):
    print(*a, file=sys.stderr, flush=True)


def now_utc():
    v = os.environ.get("WRAP_NOW")
    if v:
        t = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    return datetime.now(UTC)


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:                             # noqa: BLE001
        return default


def fetch_json(url, tries=2, timeout=40):
    for k in range(tries):
        try:
            # z239: a key-only repo (XTRAPP) goes through the GitHub API with PRIVATE_READ_TOKEN when it is set
            req = private_read.request(url, headers={"User-Agent": "valuatio-wrap", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                    raw = gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except Exception:                         # noqa: BLE001
            pass
        time.sleep(1.5 * (k + 1))
    return None


class Sources:
    """Every input by (repo, path). ANALYTICS' own files come from the checkout; the other repos' from their public
    raw files (TRAPP2-1 through t21_mirror; z239: XTRAPP, key-only, through the GitHub API with PRIVATE_READ_TOKEN when
    it is set). fixtures={(repo, path): doc} -> nothing is read anywhere else (tests)."""

    def __init__(self, fixtures=None, root=ROOT):
        self.fx, self.root, self.seen = fixtures, Path(root), {}

    def get(self, repo, path):
        if self.fx is not None:
            doc = self.fx.get((repo, path))
        elif repo == ANALYTICS:
            doc = _read(self.root / path)
        else:
            doc = fetch_json(f"{RAW}/{repo}/main/{urllib.parse.quote(path, safe='/')}")
        self.seen[(repo, path)] = doc is not None
        return doc

    def public_status(self, repo, path):
        """z239: the HTTP status anyone with the link gets for a key-only file (no token, no cookie; HEAD only).
        Fixtures: ("public", repo, path) -> status; absent = 404 (private), so older fixture sets need nothing new."""
        if self.fx is not None:
            return self.fx.get(("public", repo, path), 404)
        return private_read.probe_public(OWNER, repo, path)


# ---------------------------------------------------------------------------------------- the NYSE calendar ---
def trading_day(d):
    return ontime.trading_day(d)


def prev_session(d):
    d -= timedelta(days=1)
    while not trading_day(d):
        d -= timedelta(days=1)
    return d


def next_session(d):
    d += timedelta(days=1)
    while not trading_day(d):
        d += timedelta(days=1)
    return d


def session_on_or_before(d):
    while not trading_day(d):
        d -= timedelta(days=1)
    return d


def sessions_in(a, b):
    """Trading days in (a, b]."""
    out, x = [], a + timedelta(days=1)
    while x <= b:
        if trading_day(x):
            out.append(x)
        x += timedelta(days=1)
    return out


def week_base(d):
    """The last session before d's week (Monday-Sunday) - the close a week-to-date change starts from."""
    return prev_session(d - timedelta(days=d.weekday()))


def month_base(d):
    return prev_session(d.replace(day=1))


def year_base(d):
    """z317: the last session of the year before d's - the close a year-to-date change starts from."""
    return prev_session(date(d.year, 1, 1))


def year_final(d):
    """z317: the last session of d's year."""
    return prev_session(date(d.year + 1, 1, 1))


def last_closed_session(now_et):
    t = now_et.date()
    if trading_day(t) and now_et.hour * 60 + now_et.minute >= 16 * 60:
        return t
    return prev_session(t)


def in_session(now_et):
    m = now_et.hour * 60 + now_et.minute
    return trading_day(now_et.date()) and 570 <= m < 960


def _d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _t(s):
    """ISO -> aware datetime (UTC when no zone), None when unreadable."""
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    except ValueError:
        return None


def tape_time(t):
    """The bot equity tape stamps Eastern wall-clock time tagged +00:00 (bot_equity_snapshot.now_iso) -> a real
    Eastern datetime."""
    x = _t(t)
    return x.replace(tzinfo=ET) if x else None


def et_label(iso):
    """An ISO time as the app shows it: 'Dec 10, 3:36 PM ET'."""
    t = _t(iso)
    if not t:
        return str(iso or "n/a")
    t = t.astimezone(ET)
    return f"{t:%b} {t.day}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'} ET"


def dlabel(d):
    return f"{d:%a} {d:%b} {d.day}"


def mlabel(d):
    return f"{d:%b} {d.day}"


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def signed(v, nd=2):
    """z250: a signed number at nd decimals with no negative zero - a change that rounds to nothing reads '0' (the 12-22
    1020 ET wrap: '10-year 5.00% (-0 bp)')."""
    r = round(float(v), nd)
    return f"{0.0:.{nd}f}" if r == 0 else f"{r:+.{nd}f}"


def pct(v, nd=2):
    return "n/a" if v is None else f"{signed(v, nd)}%"


def bp(v):
    return "n/a" if v is None else f"{signed(v, 0)} bp"


def usd(v):
    return "n/a" if v is None else f"{'-' if v < 0 else '+'}${abs(v):,.0f}"


def classify(g, i, dead=0.0):
    gu = g >= 0 if abs(g) < dead else g > 0
    iu = i >= 0 if abs(i) < dead else i > 0
    return 2 if gu and iu else 1 if gu else 3 if iu else 4


def qname(q):
    return f"Q{q} {QUAD_NAMES[q]}" if q in QUAD_NAMES else "n/a"


def qlabel_quarter(d):
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


# --------------------------------------------------------------------------------------------- the market ---
def closes(rows):
    out = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        d, c = str(r.get("date") or "")[:10], _num(r.get("close"))
        if len(d) == 10 and c and c > 0:
            out[d] = c
    return out


class Market:
    """Levels on sessions: TRAPP2-1's daily histories (TRAPP2's same-symbol ETF when TRAPP2-1 has none), the
    trends card for the latest session (provisional while it trades), a trends daily file for an older session."""

    def __init__(self, src, trends, session):
        self.src, self.tl, self.S = src, trends or {}, session
        self.alias = dict(self.tl.get("proxy") or {})          # z206: {index: ETF} when the macro book was out
        self.hist, self.hsrc, self._daily = {}, {}, {}

    def load(self, syms=SYMS):
        def one(s):
            rows, book = self.src.get(MACRO_BOOK, f"data/history/{s}.json"), MACRO_BOOK
            if not closes(rows):
                alt = self.alias.get(s) or (s if s in SAME_IN_PROXY else None)
                if alt:
                    rows, book = self.src.get(PROXY_BOOK, f"data/history/{alt}.json"), f"{PROXY_BOOK} {alt}"
            c = closes(rows)
            return s, c, (book if c else None)
        with ThreadPoolExecutor(max_workers=8) as ex:
            for s, c, b in ex.map(one, syms):
                self.hist[s], self.hsrc[s] = c, b
        return self

    def card(self, sym, doc=None):
        doc = self.tl if doc is None else doc
        for k in CARD_KEYS:
            c = (doc.get(k) or {}).get(sym)
            if isinstance(c, dict):
                return c
        return None

    def daily_doc(self, iso):
        if iso not in self._daily:
            self._daily[iso] = self.src.get(ANALYTICS, f"data/trends/daily/{iso}.json")
        return self._daily[iso]

    def _proxied(self, sym, doc):
        """z206: a card whose level is another instrument's (the index read from its ETF). A same-symbol series
        taken from TRAPP2 (XLK for XLK) is the instrument itself."""
        alt = (doc.get("proxy") or {}).get(sym)
        return bool(alt) and alt != sym

    def close_on(self, sym, day):
        """(close, source) on exactly that session, or (None, None)."""
        iso = day.isoformat()
        c = self.hist.get(sym, {}).get(iso)
        if c:
            return c, self.hsrc.get(sym)
        card = self.card(sym)
        if card and card.get("date") == iso and card.get("final") and _num(card.get("close")) and not self._proxied(sym, self.tl):
            return _num(card["close"]), "trends"
        doc = self.daily_doc(iso)
        if doc and not self._proxied(sym, doc):
            c = self.card(sym, doc)
            if c and c.get("date") == iso and _num(c.get("close")):
                return _num(c["close"]), "trends daily"
        return None, None

    def last(self, sym):
        """(level, final, source) for the latest session S."""
        iso = self.S.isoformat()
        card = self.card(sym)
        if card and card.get("date") == iso and _num(card.get("close")) and not self._proxied(sym, self.tl):
            return _num(card["close"]), bool(card.get("final")), "trends"
        c = self.hist.get(sym, {}).get(iso)
        if c:
            return c, True, self.hsrc.get(sym)
        return None, None, None

    def move(self, sym, base, end=None, daily=False):
        """The move over (base, end]: the latest session from its trends card (provisional while it trades), an
        earlier end from its close. daily: the trends card's own change (the Today's Trends number)."""
        end = end or self.S
        row = {"sym": sym, "name": NAMES.get(sym, sym), "group": GROUP.get(sym, "other")}
        card = self.card(sym)
        if daily and end == self.S and card and card.get("date") == self.S.isoformat() and _num(card.get("chg")) is not None \
                and not self._proxied(sym, self.tl):
            last, prev = _num(card.get("close")), _num(card.get("prevClose"))
            row.update(last=last, base=prev, chg=round(_num(card["chg"]), 3), final=bool(card.get("final")), src="trends")
        else:
            if end == self.S:
                last, final, s1 = self.last(sym)
            else:
                (last, s1), final = self.close_on(sym, end), True
            prev, s0 = self.close_on(sym, base)
            if last is None or prev is None:
                row.update(last=last, chg=None,
                           missing=f"no level for {end.isoformat()}" if last is None else f"no close for {base.isoformat()}")
                return row
            row.update(last=last, base=prev, chg=round((last / prev - 1) * 100, 3), final=final,
                       src=s1 if s1 == s0 else f"{s1} / {s0}")
        if sym in YIELDS and row.get("base"):
            row["chgBp"] = round((row["last"] - row["base"]) * 100, 1)
        if sym == "^VIX" and row.get("base"):
            row["points"] = round(row["last"] - row["base"], 2)
        row["last"] = round(row["last"], 4) if row.get("last") is not None else None
        row["base"] = round(row["base"], 4) if row.get("base") is not None else None
        return row


def path_stats(hist_rows, base, S, base_level, today_card=None):
    """The S&P 500 inside a period from the trends history rows (+ the provisional session not in them yet)."""
    rows = [r for r in (hist_rows or []) if base.isoformat() < str(r.get("date")) <= S.isoformat()]
    if today_card and today_card.get("date") == S.isoformat() and not any(r.get("date") == S.isoformat() for r in rows):
        rows.append({"date": S.isoformat(), "chg": today_card.get("chg"), "spx": today_card.get("close"),
                     "vix": None, "read": None, "pctUp": None})
    rows.sort(key=lambda r: r["date"])
    chg = [(r["date"], _num(r.get("chg"))) for r in rows if _num(r.get("chg")) is not None]
    out = {"sessions": len(rows), "up": sum(1 for _, c in chg if c > 0), "down": sum(1 for _, c in chg if c < 0)}
    if chg:
        b, w = max(chg, key=lambda x: x[1]), min(chg, key=lambda x: x[1])
        out.update(best={"date": b[0], "chg": b[1]}, worst={"date": w[0], "chg": w[1]})
    lvl, peak, dd = base_level, base_level, 0.0
    if lvl:
        for _, c in chg:
            lvl *= 1 + c / 100
            peak = max(peak, lvl)
            dd = min(dd, lvl / peak - 1)
        out["maxDrawdown"] = round(dd * 100, 2)
    vix = [_num(r.get("vix")) for r in rows if _num(r.get("vix"))]
    if vix:
        out["vix"] = {"low": min(vix), "high": max(vix)}
    pu = [_num(r.get("pctUp")) for r in rows if _num(r.get("pctUp")) is not None]
    if pu:
        out["avgPctUp"] = round(sum(pu) / len(pu), 1)
    reads = Counter(r.get("read") for r in rows if r.get("read"))
    if reads:
        out["reads"] = dict(reads.most_common())
    return out


# ----------------------------------------------------------------------------------------------- the books ---
def bot_period(eq, bot, base, S, spx_chg):
    pts = sorted((p for p in (eq or []) if isinstance(p, dict) and p.get("t")), key=lambda p: p["t"])
    last = {}
    for p in pts:
        last[str(p["t"])[:10]] = p
    curve = {str(c.get("date"))[:10]: _num(c.get("value")) for c in ((bot or {}).get("equityCurve") or []) if isinstance(c, dict)}
    p1, p0 = last.get(S.isoformat()), last.get(base.isoformat())
    v1 = _num(p1.get("value")) if p1 else curve.get(S.isoformat())
    v0 = _num(p0.get("value")) if p0 else curve.get(base.isoformat())
    out = {"value": v1, "start": v0, "asOf": tape_time(p1["t"]).isoformat() if p1 else None,
           "src": "equity tape" if p1 and p0 else "equity curve" if v1 and v0 else None}
    if v1 and v0:
        out.update(pnl=round(v1 - v0, 2), ret=round((v1 / v0 - 1) * 100, 3))
        if spx_chg is not None:
            out["vsSpx"] = round(out["ret"] - spx_chg, 3)
    trades = [t for t in ((bot or {}).get("trades") or []) if isinstance(t, dict)]
    lo, hi = base.isoformat(), S.isoformat()
    opened = [t for t in trades if lo < str(t.get("entryDate") or "")[:10] <= hi]
    closed = [t for t in trades if t.get("status") == "closed" and lo < str(t.get("exitDate") or "")[:10] <= hi]
    pnl = [(_num(t.get("pnl")) or 0.0) for t in closed]
    out.update(opened=len(opened), closed=len(closed), wins=sum(1 for t in closed if t.get("won") is True),
               losses=sum(1 for t, p in zip(closed, pnl) if t.get("won") is False and p < 0),
               realized=round(sum(pnl), 2) if closed else 0.0)
    if closed:
        b = max(closed, key=lambda t: _num(t.get("pnl")) or 0)
        w = min(closed, key=lambda t: _num(t.get("pnl")) or 0)
        out["best"] = {"ticker": b.get("ticker"), "pnl": _num(b.get("pnl")), "ret": _num(b.get("returnPct")), "why": b.get("exitReason")}
        out["worst"] = {"ticker": w.get("ticker"), "pnl": _num(w.get("pnl")), "ret": _num(w.get("returnPct")), "why": w.get("exitReason")}
    return out


def quant_period(summ, base, S):
    days = (summ or {}).get("byDay") or []
    if isinstance(days, dict):
        days = list(days.items())
    sel = [v for d, v in days if isinstance(v, dict) and base.isoformat() < str(d)[:10] <= S.isoformat()]
    return {"trades": int(sum(v.get("n") or 0 for v in sel)), "pnl": round(sum(_num(v.get("pnl")) or 0 for v in sel), 2)}


def options_period(opt, base, S, daily=False):
    if not opt:
        return None
    sig, br = opt.get("appSignal") or {}, opt.get("breadth") or {}
    if daily:
        sp = (opt.get("dealer") or {}).get("SPY") or {}
        return {"asOf": opt.get("asOf"), "indexIV": _num(sig.get("indexIV")), "volRegime": sig.get("volRegime"),
                "breadthIV": _num(br.get("medianAtmIv30")), "putCallOI": _num(br.get("putCallOI")),
                "unusualPutLed": _num(br.get("unusualPutLedShare")), "inverted": _num(br.get("invertedShare")),
                "spyGamma": _num(sp.get("gex")), "spyFlip": _num(sp.get("flip")), "spyFlipPct": _num(sp.get("flipPct")),
                "spyCallWall": _num(sp.get("callWall")), "spyPutWall": _num(sp.get("putWall"))}
    h = [r for r in (opt.get("history") or []) if isinstance(r, dict) and base.isoformat() < str(r.get("d")) <= S.isoformat()]
    h0 = [r for r in (opt.get("history") or []) if isinstance(r, dict) and str(r.get("d")) <= base.isoformat()]
    if not h:
        return None
    first = h0[-1] if h0 else h[0]
    return {"indexIV": _num(h[-1].get("idx")), "indexIVFrom": _num(first.get("idx")), "fromDate": first.get("d"),
            "putCallOI": _num(h[-1].get("pc")), "days": len(h)}


# --------------------------------------------------------------------------------------------- the macro ---
def fred_obs(doc):
    out = {}
    for o in ((doc or {}).get("observations") or []) if isinstance(doc, dict) else (doc or []):
        v = _num((o or {}).get("value"))
        d = str((o or {}).get("date") or "")[:10]
        if v is not None and len(d) == 10:
            out[d] = v
    return out


def _mshift(d, k):
    y, m = int(d[:4]), int(d[5:7]) - k
    while m <= 0:
        m += 12
        y -= 1
    while m > 12:
        m -= 12
        y += 1
    return f"{y:04d}-{m:02d}-01"


def _yoy(X, d):
    a, b = X.get(d), X.get(_mshift(d, 12))
    return a / b - 1 if a and b else None


def _roc(X, d, k=3):
    a, b = _yoy(X, d), _yoy(X, _mshift(d, k))
    return a - b if a is not None and b is not None else None


def _mad_scale(X, d, n=120):
    vals = [v for v in (_roc(X, _mshift(d, i)) for i in range(n)) if v is not None]
    if len(vals) < 36:
        return None
    med = statistics.median(vals)
    return 1.4826 * statistics.median([abs(v - med) for v in vals]) or None


def fill_gaps(X):
    """A month missing between two published ones (October 2025: no CPI, no retail sales - the shutdown) = the
    average of its neighbours, as TRAPP2-1 fetch_macro_quad.py (z177) does for the official quad."""
    if not X:
        return X
    out, d, last = dict(X), min(X), max(X)
    while d < last:
        d = _mshift(d, -1)
        if d not in out:
            a, b = out.get(_mshift(d, 1)), X.get(_mshift(d, -1))
            if a is not None and b is not None:
                out[d] = (a + b) / 2
    return out


def hard_data(fred):
    """The latest MONTHLY hard data on the quad's growth axis: each series' 3-month change in its year-on-year rate
    (the official inflation axis' convention), scaled by its own 10-year median absolute deviation; the composite is
    their mean. Real retail sales = retail sales / CPI. Context for the official quad's quarterly GDP axis."""
    ip, pay, rs, cpi = (fill_gaps(fred_obs(fred.get(s))) for s in ("INDPRO", "PAYEMS", "RSAFS", "CPIAUCSL"))
    series = {"INDPRO": ip, "PAYEMS": pay, "RSAFS": {d: rs[d] / cpi[d] for d in rs if d in cpi and cpi[d]}}
    comps, zs = [], []
    for code, name in HARD:
        X = series[code]
        months = sorted(d for d in X if _roc(X, d) is not None)
        if not months:
            comps.append({"series": code, "name": name, "month": None})
            continue
        m = months[-1]
        r, s = _roc(X, m), _mad_scale(X, m)
        z = r / s if s else None
        comps.append({"series": code, "name": name, "month": m[:7], "yoy": round(_yoy(X, m) * 100, 2),
                      "roc": round(r * 100, 2), "z": None if z is None else round(z, 2)})
        if z is not None:
            zs.append(z)
    out = {"components": comps}
    cm = sorted(d for d in cpi if _roc(cpi, d) is not None)
    if cm:
        out["cpi"] = {"month": cm[-1][:7], "yoy": round(_yoy(cpi, cm[-1]) * 100, 2), "roc": round(_roc(cpi, cm[-1]) * 100, 2)}
    if len(zs) >= 2:
        g = sum(zs) / len(zs)
        out["growth"] = round(g, 2)
        out["growthDir"] = "accelerating" if g > 0 else "decelerating"
        if "cpi" in out:
            out["quad"] = classify(g, out["cpi"]["roc"])
    return out


def official_cpi_roc(cpi_doc, month):
    """z216: TRAPP2-1 fetch_macro_quad.yoy_series (and app.js computeYoYSeriesFromFred) take CPI year-on-year as
    value / value 12 ROWS back. FRED has no October 2025 CPI (the shutdown), so from November 2025 to October 2026
    "12 rows back" is 13 months back. -> {official, corrected, ...} in points: the inflation axis as the official quad
    computes it for `month` and with a true 12-month change (the missing month = its neighbours' average), or None."""
    val = fred_obs(cpi_doc)
    rows = sorted(val)
    if month not in val:
        return None
    pos = {d: i for i, d in enumerate(rows)}

    def row_yoy(d):
        i = pos.get(d)
        return val[d] / val[rows[i - 12]] - 1 if i is not None and i >= 12 else None

    def off_yoy(d):                                   # the official's lookup: the month, else its neighbours' average
        if d in val:
            return row_yoy(d)
        a, b = row_yoy(_mshift(d, 1)), row_yoy(_mshift(d, -1))
        return (a + b) / 2 if a is not None and b is not None else None

    filled = fill_gaps(val)
    m3 = _mshift(month, 3)
    o1, o0, t1, t0 = off_yoy(month), off_yoy(m3), _yoy(filled, month), _yoy(filled, m3)
    if None in (o1, o0, t1, t0):
        return None
    span = lambda d: (12 * (int(d[:4]) - int(rows[pos[d] - 12][:4])) + int(d[5:7]) - int(rows[pos[d] - 12][5:7])) \
        if d in pos and pos[d] >= 12 else None              # noqa: E731
    return {"month": month[:7], "official": round((o1 - o0) * 100, 3), "corrected": round((t1 - t0) * 100, 3),
            "spans": {month[:7]: span(month), m3[:7]: span(m3)}}


def nowcast_parts(nc):
    """The nowcast's score on each axis rebuilt from its drivers x the z177 weights, with the top contributors."""
    sig = {d.get("signal"): _num(d.get("value")) for d in (nc.get("drivers") or []) if isinstance(d, dict)}
    out = {}
    for axis, w in NOWCAST_W.items():
        parts = sorted(((k, wk * sig[k]) for k, wk in w.items() if sig.get(k) is not None), key=lambda x: -abs(x[1]))
        out[axis] = {"score": round(sum(v for _, v in parts), 4),
                     "top": [{"signal": k, "name": DRIVER.get(k, k), "move": round(sig[k], 3), "weight": w[k],
                              "contribution": round(v, 3)} for k, v in parts[:3]]}
    return out


def regime_gate(quad, cert, today):
    """TRAPP2-QUANT quant/macro.py regime_gate (z180), same rule and wording."""
    cert, ag = cert or {}, ((quad or {}).get("agree") or {})
    c, dialed = cert.get("certainty"), bool(cert.get("dialedIn"))
    why = []
    if not cert:
        why.append("no regime certainty file")
    elif not dialed:
        why.append(f"certainty {c * 100:.0f}% < {float(cert.get('threshold') or CERT_THRESHOLD) * 100:.0f}% - not dialed in"
                   if isinstance(c, (int, float)) else "not dialed in")
    a = _d(cert.get("asOf"))
    if a:
        age = (today - a).days
        if age > CERT_MAX_AGE_DAYS:
            why.append(f"certainty file is {age} days old")
    agree = ag.get("sameQuad")
    if agree is not True:
        why.append("the nowcast and the official quad disagree" if agree is False else "quad agreement unknown")
    return {"ok": not why, "certainty": c, "dialedIn": dialed, "agree": agree, "asOf": cert.get("asOf"),
            "why": "; ".join(why) or "dialed in, quads agree"}


def quad_line(quad):
    """quantdesk.js quadLine's words, so the report reads like the QUANT tab."""
    off = (quad or {}).get("official") or (quad or {}).get("officialLatest") or {}
    nc = (quad or {}).get("nowcast") or {}
    s = (f"macro quad: Q{off.get('quad')} {QUAD_NAMES.get(off.get('quad'), '?')} official GDP/CPI · {off.get('asOf')} · "
         f"Q{nc.get('quad')} {QUAD_NAMES.get(nc.get('quad'), '?')} market nowcast · {nc.get('asOf')}")
    note = ((quad or {}).get("agree") or {}).get("note")
    return s + (f" ⚠ {note}" if note and ((quad or {}).get("agree") or {}).get("sameQuad") is False else "")


def macro_block(quad, cert, calls, fred, warning, today, bases):
    quad = quad or {}
    off = quad.get("official") or quad.get("officialLatest") or {}
    nc = quad.get("nowcast") or {}
    ag = quad.get("agree") or {}
    gq = _d(off.get("gdpQuarter"))
    out = {"official": None, "nowcast": None, "agree": ag or None, "line": quad_line(quad) if quad else None}
    if off.get("quad") in QUAD_NAMES:
        out["official"] = {"quad": off["quad"], "name": QUAD_NAMES[off["quad"]], "asOf": off.get("asOf"),
                           "gdpQuarter": qlabel_quarter(gq) if gq else None,
                           "growthRoC": round((_num(off.get("growthRoC")) or 0) * 100, 2) if off.get("growthRoC") is not None else None,
                           "inflationRoC": round((_num(off.get("inflationRoC")) or 0) * 100, 2) if off.get("inflationRoC") is not None else None,
                           "growthYoY": round((_num(off.get("growthYoY")) or 0) * 100, 2) if off.get("growthYoY") is not None else None,
                           "inflationYoY": round((_num(off.get("inflationYoY")) or 0) * 100, 2) if off.get("inflationYoY") is not None else None,
                           "growthDir": off.get("growthDir"), "inflationDir": off.get("inflationDir"),
                           "generatedAt": off.get("generated_at")}
        if gq:
            nq = date(gq.year + (gq.month + 2) // 12, (gq.month + 2) % 12 + 1, 1)     # the quarter after
            due = date(nq.year + (nq.month + 3 > 12), (nq.month + 3 - 1) % 12 + 1, 1)    # its end month + 1
            out["official"]["nextGdp"] = {"quarter": qlabel_quarter(nq), "due": f"late {due:%b %Y}"}
    if nc.get("quad") in QUAD_NAMES:
        parts = nowcast_parts(nc)
        out["nowcast"] = {"quad": nc["quad"], "name": QUAD_NAMES[nc["quad"]], "asOf": nc.get("asOf"),
                          "growthScore": _num(nc.get("growthScore")), "inflationScore": _num(nc.get("inflationScore")),
                          "growthDir": nc.get("growthDir"), "inflationDir": nc.get("inflationDir"),
                          "confidence": _num(nc.get("confidence")), "parts": parts,
                          "asOfInputs": nc.get("asOfInputs") or {},
                          "generatedAt": quad.get("nowcast_generated_at") or quad.get("generated_at")}
    out["hardData"] = hard_data(fred or {})
    if cert:
        comp = cert.get("components") or {}
        out["certainty"] = {"value": _num(cert.get("certainty")), "threshold": _num(cert.get("threshold")) or CERT_THRESHOLD,
                            "dialedIn": bool(cert.get("dialedIn")), "mode": cert.get("mode"), "regime": cert.get("regime"),
                            "asOf": cert.get("asOf"), "generatedAt": cert.get("generatedAt"),
                            "quadNowcast": cert.get("quadNowcast"), "quadOfficial": cert.get("quadOfficial"),
                            "components": {k: {"score": _num((v or {}).get("score")), "weight": _num((v or {}).get("weight"))}
                                           for k, v in comp.items() if isinstance(v, dict)},
                            "capped": bool(((cert.get("trackRecord") or {}).get("capped")) or ((cert.get("quadTrack") or {}).get("capped"))),
                            "why": list(cert.get("why") or [])[:6]}
    out["gate"] = regime_gate(quad, cert, today)
    cl = [c for c in (calls or []) if isinstance(c, dict) and c.get("quad") in QUAD_NAMES]
    flips = {}
    for k, base in bases.items():
        seq = [c["quad"] for c in sorted(cl, key=lambda c: str(c.get("date"))) if str(c.get("date"))[:10] > base.isoformat()]
        prior = [c["quad"] for c in cl if str(c.get("date"))[:10] <= base.isoformat()]
        if prior:
            seq = [prior[-1]] + seq
        flips[k] = {"changes": sum(1 for a, b in zip(seq, seq[1:]) if a != b), "path": seq[-12:]}
    out["nowcastFlips"] = flips
    if warning:
        out["warning"] = {k: warning.get(k) for k in ("asOf", "risk", "level", "regime", "regimeWhy", "headline")}
    out["backtest"] = BACKTEST
    return out


# ------------------------------------------------------------------------------------------- the narrative ---
def verb(chg):
    if chg is None:
        return "traded"
    for lim, w in ((-2, "fell hard"), (-0.75, "fell"), (-0.15, "edged lower"), (0.15, "were little changed"),
                   (0.75, "edged higher"), (2, "rose")):
        if chg <= lim if lim < 0 else chg < lim:
            return w
    return "rallied"


def rows_by(rows):
    return {r["sym"]: r for r in rows}


def headline(kind, label, rows, stats, read=None):
    r = rows_by(rows)
    spx = r.get("^GSPC") or {}
    if kind == "daily":
        lead = f"{label}: stocks {verb(spx.get('chg'))}"
    elif spx.get("chg") is None:
        lead = f"{label}: the S&P 500's change is n/a ({spx.get('missing') or 'no close'})"
    else:
        lead = f"{label}: the S&P 500 {pct(spx.get('chg'))}"
    if kind == "daily":
        lead += f" - S&P 500 {pct(spx.get('chg'))}"
        if spx.get("last"):
            lead += f" to {spx['last']:,.2f}"
    idx = [f"{NAMES[s]} {pct((r.get(s) or {}).get('chg'))}" for s in ("^IXIC", "^DJI", "^RUT") if (r.get(s) or {}).get("chg") is not None]
    if idx:
        lead += ", " + ", ".join(idx)
    vix, tnx = r.get("^VIX") or {}, r.get("^TNX") or {}
    tail = []
    if vix.get("last"):
        tail.append(f"VIX {vix['last']:.2f} ({'+' if (vix.get('points') or 0) >= 0 else ''}{vix.get('points', 0):.2f} pts)"
                    if vix.get("points") is not None else f"VIX {vix['last']:.2f}")
    if tnx.get("last"):
        tail.append(f"10-year {tnx['last']:.2f}% ({bp(tnx.get('chgBp'))})")
    s = lead + (". " + ", ".join(tail) if tail else "") + "."
    if kind == "daily" and read:
        s += f" Sell-off read: {read.get('label') or read.get('state')} ({read.get('on')} of {read.get('of')})."
    elif stats and stats.get("sessions"):
        s += f" {stats.get('up', 0)} up / {stats.get('down', 0)} down sessions"
        if stats.get("worst") and stats["worst"]["chg"] < 0:
            s += f"; worst {mlabel(_d(stats['worst']['date']))} {pct(stats['worst']['chg'])}"
        if stats.get("maxDrawdown") is not None and stats["maxDrawdown"] < -0.5:
            s += f"; max drawdown {stats['maxDrawdown']:.2f}%"
        s += "."
    return s


def bullets(kind, rows, stats, opt, macro, bot, quant, internals=None, flows=None):
    r, out = rows_by(rows), []
    sec = sorted((x for x in rows if x["group"] == "sector" and x.get("chg") is not None), key=lambda x: -x["chg"])
    miss = [x["sym"] for x in rows if x["group"] == "sector" and x.get("chg") is None]
    if sec:
        up = sum(1 for x in sec if x["chg"] > 0)
        out.append(f"Sectors: {up} of {len(sec)} up · best {sec[0]['name']} {pct(sec[0]['chg'])}, "
                   f"{sec[1]['name']} {pct(sec[1]['chg'])} · worst {sec[-1]['name']} {pct(sec[-1]['chg'])}, "
                   f"{sec[-2]['name']} {pct(sec[-2]['chg'])}" if len(sec) >= 2 else
                   f"Sectors: {sec[0]['name']} {pct(sec[0]['chg'])}")
    if miss:
        out.append(f"Sectors missing: {', '.join(miss)} (see Checks)")
    if kind == "daily" and internals:
        out.append(f"Breadth: {internals.get('pctUp')}% of priced S&P 500 members up ({internals.get('up')} up, "
                   f"{internals.get('down')} down) · cap-weighted {pct(internals.get('cw'))} vs equal-weight {pct(internals.get('ew'))}"
                   + (f" · flows: {flows.get('label')}" if flows and flows.get("label") else ""))
    elif stats and stats.get("avgPctUp") is not None:
        rd = ", ".join(f"{k} {v}" for k, v in (stats.get("reads") or {}).items())
        out.append(f"Breadth: {stats['avgPctUp']}% of members up on an average session" + (f" · reads: {rd}" if rd else ""))
    rc = [f"10-year {bp((r.get('^TNX') or {}).get('chgBp'))}", f"TLT {pct((r.get('TLT') or {}).get('chg'))}",
          f"HYG {pct((r.get('HYG') or {}).get('chg'))}"]
    out.append("Rates & credit: " + " · ".join(rc))
    fx = [f"{NAMES[s]} {pct((r.get(s) or {}).get('chg'))}" for s in ("DX-Y.NYB", "CL=F", "GC=F", "HG=F", "BTC-USD")]
    out.append("Dollar, commodities, crypto: " + " · ".join(fx))
    if opt:
        if kind == "daily":
            g = opt.get("spyGamma")
            out.append(f"Options: index IV {opt['indexIV'] * 100:.1f}%" if opt.get("indexIV") is not None else "Options: index IV n/a")
            out[-1] += (f" ({opt.get('volRegime')})" if opt.get("volRegime") else "") \
                + (f" · put/call OI {opt['putCallOI']:.2f}" if opt.get("putCallOI") is not None else "") \
                + (f" · SPY dealer gamma {'-' if g < 0 else '+'}${abs(g) / 1e9:.1f}B per 1% (flip {opt['spyFlip']:.0f}, "
                   f"{opt['spyFlipPct']:+.1f}%)" if g is not None and opt.get("spyFlip") and opt.get("spyFlipPct") is not None else "")
        elif opt.get("indexIV") is not None and opt.get("indexIVFrom") is not None:
            out.append(f"Options: index IV {opt['indexIVFrom'] * 100:.1f}% -> {opt['indexIV'] * 100:.1f}%"
                       + (f" · put/call OI {opt['putCallOI']:.2f}" if opt.get("putCallOI") is not None else ""))
    if macro:
        o, n, c = macro.get("official") or {}, macro.get("nowcast") or {}, macro.get("certainty") or {}
        fl = (macro.get("nowcastFlips") or {}).get(kind) or {}
        s = f"Macro: data {qname(o.get('quad'))} vs markets {qname(n.get('quad'))}"
        if c.get("value") is not None:
            s += f" · regime certainty {c['value'] * 100:.0f}% (needs {c['threshold'] * 100:.0f}%)"
        s += f" · regime gate {'OPEN' if (macro.get('gate') or {}).get('ok') else 'SHUT'}"
        if kind != "daily" and fl.get("changes"):
            path = [q for i, q in enumerate(fl.get("path") or []) if not i or q != fl["path"][i - 1]]      # z354: each quad once per stay
            s += f" · the nowcast changed {fl['changes']}x (" + " -> ".join(f"Q{q}" for q in path) + ")"
        out.append(s)
    if bot:
        if bot.get("pnl") is not None:
            s = f"Bot: {usd(bot['pnl'])} ({pct(bot.get('ret'))})"
            if bot.get("vsSpx") is not None:
                s += f" vs the S&P 500 {pct((r.get('^GSPC') or {}).get('chg'))} -> {signed(bot['vsSpx'])} pts"
        else:
            s = "Bot: P&L n/a"
        s += f" · {bot.get('opened', 0)} opened, {bot.get('closed', 0)} closed"
        if bot.get("closed"):
            s += f" ({bot.get('wins', 0)} won, realized {usd(bot.get('realized'))})"
        out.append(s)
    if quant is not None:
        out.append(f"Quant book: {quant['trades']} trades, {usd(quant.get('pnl'))}" if quant.get("trades") else "Quant book: no trades")
    return out


# ------------------------------------------------------------------------------------------------ periods ---
def period(kind, label, base, S, mk, th, tl, opt, macro, eq, bot, summ, complete):
    daily = kind == "daily"
    rows = [mk.move(s, base, end=S, daily=daily) for s in SYMS]
    r = rows_by(rows)
    spx = r.get("^GSPC") or {}
    if spx.get("base") is None:                   # no index close at the base: the trends rows can still compound
        spx_base, _ = mk.close_on("^GSPC", base)
    else:
        spx_base = spx["base"]
    stats = None if daily else path_stats((th or {}).get("rows"), base, S, spx_base,
                                          mk.card("^GSPC") if S == mk.S else None)
    o = options_period(opt, base, S, daily=daily)
    b = bot_period(eq, bot, base, S, spx.get("chg"))
    q = quant_period(summ, base, S) if summ else None
    read = (tl or {}).get("read") if daily and (tl or {}).get("date") == S.isoformat() else None
    out = {"kind": kind, "label": label, "from": base.isoformat(), "through": S.isoformat(),
           "sessions": len(sessions_in(base, S)), "complete": complete,
           "final": all(x.get("final") is not False for x in rows if x.get("chg") is not None),
           "markets": rows, "stats": stats, "options": o, "bot": b, "quant": q}
    out["headline"] = headline(kind, label, rows, stats, read)
    out["bullets"] = bullets(kind, rows, stats, o, macro, b, q,
                             internals=(tl or {}).get("internals") if read else None,
                             flows=(tl or {}).get("flows") if read else None)
    if daily and read:
        out["read"] = {"label": read.get("label") or read.get("state"), "on": read.get("on"), "of": read.get("of")}
        out["notable"] = [n.get("text") for n in sorted(((tl or {}).get("notable") or []), key=lambda n: -(n.get("sev") or 0))
                          if isinstance(n, dict) and (n.get("sev") or 0) >= 2][:6]
    return out


def compact(p):
    """prevWeek / prevMonth: numbers only."""
    return {k: p[k] for k in ("kind", "label", "from", "through", "sessions", "headline")} | {
        "markets": [{k: x.get(k) for k in ("sym", "name", "group", "chg", "chgBp", "points", "last", "missing") if x.get(k) is not None}
                    for x in p["markets"]],
        "bot": {k: (p.get("bot") or {}).get(k) for k in ("pnl", "ret", "vsSpx", "opened", "closed", "wins", "realized")},
        "quant": p.get("quant"), "stats": p.get("stats")}


# ----------------------------------------------------------------------------------------------- the year (z317) ---
# (symbol, name, group, country) read from data/derived/market.json - the wrap has no card for them
YEAR_EXTRA = [("AGG", "US bonds, all (AGG)", "bond", "US"), ("LQD", "Investment grade (LQD)", "bond", "US"),
              ("SI=F", "Silver", "commodity", "World"), ("ETH-USD", "Ether", "crypto", "World"),
              ("^GSPTSE", "Canada TSX", "world", "CA"), ("^BVSP", "Brazil Bovespa", "world", "BR"),
              ("^FTSE", "UK FTSE 100", "world", "GB"), ("^STOXX50E", "Euro Stoxx 50", "world", "EU"),
              ("^GDAXI", "Germany DAX", "world", "DE"), ("^FCHI", "France CAC 40", "world", "FR"),
              ("^N225", "Japan Nikkei 225", "world", "JP"), ("^KS11", "Korea KOSPI", "world", "KR"),
              ("^HSI", "Hong Kong Hang Seng", "world", "HK"), ("^TWII", "Taiwan TAIEX", "world", "TW"),
              ("^BSESN", "India Sensex", "world", "IN"), ("^AXJO", "Australia ASX 200", "world", "AU")]
YEAR_GROUP = {"HYG": "bond", "TLT": "bond"}       # with the other bond funds, not beside the yield
YEAR_NO_VS = ("rates", "vol")                     # a yield and a volatility index aren't returns
YEAR_NOTE = ("Price changes only: stock dividends and bond interest aren't counted, so a bond fund's year looks worse here than "
             "it was for its holder. World indices are in their own currency.")


# Days the exchange closed outside its holiday rules (a national day of mourning): the rules can't know them, a year's count must.
ONE_OFF_CLOSED = {"2025-01-09"}


def year_sessions(a, b):
    return [d for d in sessions_in(a, b) if d.isoformat() not in ONE_OFF_CLOSED]


def year_path(closes_, base, S, level=None):
    """The S&P 500 inside (base, S] from its daily closes (+ the latest level when the history hasn't got it yet)."""
    p0 = closes_.get(base.isoformat())
    if not p0:
        return None
    days = [(d, c) for d, c in sorted(closes_.items()) if base.isoformat() < d <= S.isoformat()]
    if level and (not days or days[-1][0] < S.isoformat()):
        days.append((S.isoformat(), level))
    if not days:
        return None
    chg, prev = [], p0
    peak, peak_d, dd = p0, base.isoformat(), (0.0, None, None)
    for d, c in days:
        chg.append((d, (c / prev - 1) * 100))
        prev = c
        if c > peak:
            peak, peak_d = c, d
        if c / peak - 1 < dd[0]:
            dd = (c / peak - 1, peak_d, d)
    b, w, hi = max(chg, key=lambda x: x[1]), min(chg, key=lambda x: x[1]), max(days, key=lambda x: x[1])
    return {"sessions": len(days), "expected": len(year_sessions(base, S)), "up": sum(1 for _, c in chg if c > 0), "down": sum(1 for _, c in chg if c < 0),
            "best": {"date": b[0], "chg": round(b[1], 2)}, "worst": {"date": w[0], "chg": round(w[1], 2)},
            "high": {"date": hi[0], "level": round(hi[1], 2)},
            "maxDrawdown": {"pct": round(dd[0] * 100, 2), "from": dd[1], "to": dd[2]} if dd[1] else None}


def year_extra(year, derived):
    """Rows from market.json for that calendar year: its year-to-date while the series is in it, its full-year return
    (r.py) once the series has moved on to the next year."""
    out = []
    for sym, name, group, country in YEAR_EXTRA:
        row = {"sym": sym, "name": name, "group": group, "country": country, "chg": None}
        t = ((derived or {}).get("tickers") or {}).get(sym) or {}
        r, d = t.get("r") or {}, str(t.get("d") or "")
        if d[:4] == str(year) and _num(r.get("ytd")) is not None:
            row.update(chg=_num(r["ytd"]), last=_num(t.get("px")), asOf=d)
        elif d[:4] == str(year + 1) and _num(r.get("py")) is not None:
            row.update(chg=_num(r["py"]), asOf=f"{year}-12-31", fullYear=True)
        else:
            row["missing"] = f"no {year} return on file" + (f" (its history ends {d})" if d else "")
        out.append(row)
    return out


def yearly(S, mk, derived, state="final"):
    """The calendar year through S against the S&P 500 (S = the latest session, or an earlier year's last one)."""
    base, final = year_base(S), year_final(S)
    done = S == final and state == "final"
    rows = []
    for s in SYMS:
        m = mk.move(s, base, end=S)
        rows.append(dict(m, group=YEAR_GROUP.get(s, m["group"]), country="World" if m["group"] in ("commodity", "crypto") else "US",
                         asOf=S.isoformat() if m.get("chg") is not None else None))
    rows += year_extra(S.year, derived)
    spx = next(r for r in rows if r["sym"] == "^GSPC")
    for r in rows:
        r.pop("src", None)
        if r.get("chgBp") is not None:                    # whole basis points, .5 away from zero: the sentence and the app's row say the same number
            r["chgBp"] = int(abs(r["chgBp"]) + 0.5) * (1 if r["chgBp"] >= 0 else -1)
        if r["sym"] != "^GSPC" and r["group"] not in YEAR_NO_VS and r.get("chg") is not None and spx.get("chg") is not None:
            r["vs"] = round(r["chg"] - spx["chg"], 2)
    path = year_path(mk.hist.get("^GSPC") or {}, base, S, spx.get("last"))
    label = str(S.year) if done else f"{S.year} (to date)"
    out = {"kind": "yearly", "label": label, "year": S.year, "from": base.isoformat(), "through": S.isoformat(),
           "sessions": len(year_sessions(base, S)), "complete": done, "final": state == "final" or S < mk.S,
           "finalClose": final.isoformat(), "sessionsLeft": len(year_sessions(S, final)), "markets": rows, "path": path, "note": YEAR_NOTE}
    out["headline"], out["bullets"] = year_words(out)
    return out


def year_words(y):
    r, spx = rows_by(y["markets"]), next(x for x in y["markets"] if x["sym"] == "^GSPC")
    if spx.get("chg") is None:
        head = f"{y['label']}: the S&P 500's change is n/a ({spx.get('missing') or 'no close'})."
    else:
        idx = [f"{NAMES[s]} {pct(r[s]['chg'])}" for s in ("^IXIC", "^DJI", "^RUT") if (r.get(s) or {}).get("chg") is not None]
        head = f"{y['label']}: the S&P 500 {pct(spx['chg'])}" + (", " + ", ".join(idx) if idx else "") + "."
    out, sec = [], sorted((x for x in y["markets"] if x["group"] == "sector" and x.get("chg") is not None), key=lambda x: -x["chg"])
    if len(sec) >= 4:
        up, ahead = sum(1 for x in sec if x["chg"] > 0), sum(1 for x in sec if (x.get("vs") or 0) > 0)
        out.append(f"Sectors: {up} of {len(sec)} up, {ahead} ahead of the S&P 500 · best {sec[0]['name']} {pct(sec[0]['chg'])}, {sec[1]['name']} {pct(sec[1]['chg'])}"
                   f" · worst {sec[-1]['name']} {pct(sec[-1]['chg'])}, {sec[-2]['name']} {pct(sec[-2]['chg'])}")
    p = y.get("path")
    if p:
        out.append(f"The S&P 500's path: {p['up']} up and {p['down']} down days · best {mlabel(_d(p['best']['date']))} {pct(p['best']['chg'])}, "
                   f"worst {mlabel(_d(p['worst']['date']))} {pct(p['worst']['chg'])}"
                   + (f" · deepest fall {pct(p['maxDrawdown']['pct'])} ({mlabel(_d(p['maxDrawdown']['from']))} to {mlabel(_d(p['maxDrawdown']['to']))})" if p.get("maxDrawdown") else "")
                   + f" · closing high {p['high']['level']:,.2f} on {mlabel(_d(p['high']['date']))}")
    t = r.get("^TNX") or {}
    if t.get("chgBp") is not None:
        out.append(f"10-year yield: {t['base']:.2f}% to {t['last']:.2f}% ({bp(t['chgBp'])}) - bond prices fall when it rises" if t["chgBp"] > 0
                   else f"10-year yield: {t['base']:.2f}% to {t['last']:.2f}% ({bp(t['chgBp'])})")
    w = sorted((x for x in y["markets"] if x["group"] == "world" and x.get("chg") is not None), key=lambda x: -x["chg"])
    if len(w) >= 3 and spx.get("chg") is not None:
        out.append(f"World: {sum(1 for x in w if x['vs'] > 0)} of {len(w)} indices ahead of the S&P 500, each in its own currency · best {w[0]['name']} {pct(w[0]['chg'])}"
                   f" · worst {w[-1]['name']} {pct(w[-1]['chg'])}")
    return head, out


def compact_year(y):
    return {k: y[k] for k in ("kind", "label", "year", "from", "through", "sessions", "complete", "headline", "bullets", "path", "note")} | {
        "markets": [{k: x[k] for k in ("sym", "name", "group", "country", "chg", "chgBp", "points", "vs", "last", "asOf", "missing") if x.get(k) is not None}
                    for x in y["markets"]]}


# -------------------------------------------------------------------------------------------------- checks ---
def chk(cid, sev, area, title, detail="", fix=None, **values):
    c = {"id": cid, "sev": sev, "area": area, "title": title, "detail": detail}
    if fix:
        c["fix"] = fix
    v = {k: x for k, x in values.items() if x is not None}
    if v:
        c["values"] = v
    return c


def first_null_since(src, kind_key, sym, S, back=25):
    """The first session (going back from S over the local trends daily files) since which a card has been null."""
    since, d = None, S
    for _ in range(back):
        doc = src.get(ANALYTICS, f"data/trends/daily/{d.isoformat()}.json")
        if not doc:
            break
        c = (doc.get(kind_key) or {}).get(sym, "absent")
        if c is None:
            since = d
        else:
            break
        d = prev_session(d)
    return since


def build_checks(now, S, state, tl, th, health, mk, periods, macro, quad, cert, opt, eq, bot, summ, gate, src, cpi_doc=None):
    out, now_et = [], now.astimezone(ET)
    lcs = last_closed_session(now_et)
    live = in_session(now_et)
    mins = now_et.hour * 60 + now_et.minute

    # --- markets: missing cards (Today's Trends) ---
    if tl:
        gone = {}
        for k in ("sectors", "cross", "indices", "vol"):
            for s, c in (tl.get(k) or {}).items():
                if c is None:
                    gone.setdefault(k, []).append(s)
        if gone:
            parts = []
            for k, syms in gone.items():
                since = first_null_since(src, k, syms[0], S)
                parts.append(f"{len(syms)} {k} ({', '.join(syms)})" + (f" since {mlabel(since)}" if since else ""))
            fix = ("TRAPP2-ANALYTICS .github/workflows/trends.yml (z216): T21_HISTORY lets trends read these histories "
                   "from the mirror - the z211 egress guard held them back" if any(k in gone for k in ("sectors", "cross")) else None)
            out.append(chk("markets.missing", "error", "Markets", "Today's Trends is missing " + "; ".join(parts),
                           "These cards are null in data/trends/latest.json, so the app's Today's Trends tab, the bot's "
                           "trendsAtEntry and this wrap have no number for them.", fix,
                           missing={k: v for k, v in gone.items()}))
        else:
            out.append(chk("markets.missing", "ok", "Markets", "Today's Trends has every card (indices, VIX, 11 sectors, 8 cross-asset)"))
    else:
        out.append(chk("markets.trends", "error", "Markets", "No Today's Trends file (data/trends/latest.json)"))

    # --- markets: trends freshness ---
    if tl:
        ta, td = _t(tl.get("asOf")), _d(tl.get("date"))
        if live and mins >= 10 * 60 + 15 and ta and (now - ta).total_seconds() > 75 * 60:
            out.append(chk("markets.trends_age", "stale", "Markets", f"Today's Trends last ran {int((now - ta).total_seconds() // 60)} min ago",
                           "It runs every 30 min from 0945 ET; the health loop (pipeline/ontime.py) queues it.", asOf=tl.get("asOf")))
        elif td and td < lcs and (td < prev_session(lcs) or mins >= 19 * 60 or now_et.date() != lcs):
            out.append(chk("markets.trends_age", "stale", "Markets", f"Today's Trends is for {dlabel(td)}; the last session was {dlabel(lcs)}",
                           "The 1845 ET run makes each session final.", asOf=tl.get("asOf")))
        elif td == lcs and state != "final" and (now_et.date() > lcs or mins >= 19 * 60):
            out.append(chk("markets.trends_age", "stale", "Markets", f"{dlabel(td)} is still provisional in Today's Trends",
                           "The 1845 ET run should have made it final.", asOf=tl.get("asOf")))

    # --- markets: the S&P 500 two ways ---
    g, it = mk.card("^GSPC"), (tl or {}).get("internals") or {}
    if g and _num(g.get("chg")) is not None and _num(it.get("cw")) is not None and (_num(it.get("weightPriced")) or 0) >= 0.85:
        dlt = abs(g["chg"] - it["cw"])
        sev = "ok" if dlt <= 0.35 else "watch" if dlt <= 0.75 else "error"
        out.append(chk("markets.internals", sev, "Markets",
                       f"S&P 500 {pct(g['chg'])} vs its members cap-weighted {pct(it['cw'])} ({dlt:.2f} pt apart)",
                       f"{it.get('priced')} of {it.get('members')} members priced ({(it.get('weightPriced') or 0) * 100:.0f}% of the weight). "
                       "Apart by more than 0.35 pt means stale member prices or weights.", gap=round(dlt, 3)))
    wk = (periods.get("weekly") or {})
    wr = rows_by(wk.get("markets") or []).get("^GSPC") or {}
    tw = ((g or {}).get("weeks") or {}).get("weekToDate")
    if tw is None:
        tw = ((g or {}).get("week") or {}).get("chg")
    if wr.get("chg") is not None and tw is not None and (g or {}).get("date") == S.isoformat():
        dlt = abs(wr["chg"] - tw)
        out.append(chk("markets.week", "ok" if dlt <= 0.06 else "error", "Markets",
                       f"S&P 500 week to date: wrap {pct(wr['chg'])} vs Today's Trends {pct(tw)}",
                       "Two computations of the same number (history closes here, the trends card there)." if dlt > 0.06 else "",
                       gap=round(dlt, 3)))
    # history lagging the session
    h = mk.hist.get("^GSPC") or {}
    if h:
        hl = max(h)
        need = lcs if mins >= 19 * 60 or now_et.date() != lcs else prev_session(lcs)
        if _d(hl) < need:
            out.append(chk("markets.history", "stale", "Markets", f"TRAPP2-1's S&P 500 history ends {mlabel(_d(hl))}; it should have {mlabel(need)}",
                           "Weekly / monthly changes use the latest session from Today's Trends; older closes come from history.",
                           source=mk.hsrc.get("^GSPC")))
    else:
        out.append(chk("markets.history", "error", "Markets", "No S&P 500 history (TRAPP2-1 ^GSPC, mirror or GitHub)",
                       "Weekly and monthly changes need it."))
    # z218: Today's Trends cards read across a hole in their history (a day's change over several sessions, a run that
    # can't be counted) - the 12-17 fault: every card's prior close was Dec 10's, four signs flipped
    if tl:
        span, holes, tape_prior = [], [], []
        for k in CARD_KEYS:
            for sym, c in (tl.get(k) or {}).items():
                if not isinstance(c, dict):
                    continue
                if c.get("chgSessions"):
                    span.append(f"{sym} ({c['chgSessions']} sessions)")
                elif c.get("historyGap"):
                    holes.append(sym)
                if c.get("priorFrom"):
                    tape_prior.append(sym)
        if span:
            out.append(chk("markets.span", "error", "Markets",
                           f"{len(span)} Today's Trends card(s) show a change over several sessions, not one: " + ", ".join(span),
                           "Their history lacks the previous session and the tape had no prior close for it - the day's % is "
                           "not a one-day move. The local runner's histories (valuatio run nightly) close the hole."))
        if holes or tape_prior:
            gp = ((mk.card("^GSPC") or {}).get("historyGap") or {})
            out.append(chk("markets.gaps", "stale" if holes else "watch", "Markets",
                           (f"{len(holes)} card(s) have sessions missing from their history" + (f" (S&P 500: {gp.get('n')} through {gp.get('through')})" if gp else ""))
                           if holes else f"{len(tape_prior)} card(s) took the prior close from the tape (the history lacked it)",
                           "Each day's change is still one session (the tape's prior close); runs and weekly changes that "
                           "reach back to the hole aren't counted. Missing sessions are filled from the books' day tapes where "
                           "they carry the symbol; the rest wait for TRAPP2-1's history.",
                           cards=(holes or tape_prior)))
    # VIX vs the options desk's index IV
    vx, o = mk.card("^VIX"), (periods.get("daily") or {}).get("options") or {}
    oa = _t((opt or {}).get("asOf"))
    if vx and _num(vx.get("close")) and o.get("indexIV") is not None and oa:
        same = oa.astimezone(ET).date().isoformat() == vx.get("date")
        dlt = vx["close"] - o["indexIV"] * 100
        if not same:
            out.append(chk("markets.vix_iv", "stale", "Options", f"The options read is from {mlabel(oa.astimezone(ET).date())}, the VIX from {mlabel(_d(vx.get('date')))}",
                           "TRAPP2-OPTIONS market.json - the chains refresh during the session.", asOf=opt.get("asOf")))
        else:
            out.append(chk("markets.vix_iv", "ok" if abs(dlt) <= 8 else "watch", "Options",
                           f"VIX {vx['close']:.2f} vs the options desk's index IV {o['indexIV'] * 100:.1f}% ({signed(dlt, 1)} pts)",
                           "VIX prices the whole S&P 500 strip (skew included), so it usually sits a few points above at-the-money "
                           "IV; more than 8 points apart means one of the two reads is off.", gap=round(dlt, 2)))

    # --- macro: the quad ---
    m = macro or {}
    off, nc, ag = m.get("official") or {}, m.get("nowcast") or {}, (quad or {}).get("agree") or {}
    if off and nc:
        same, axes = off["quad"] == nc["quad"], []
        go, io = AXES[off["quad"]]
        gn, inn = AXES[nc["quad"]]
        hd = m.get("hardData") or {}
        arrow = lambda v: "up" if v > 0 else "down"           # noqa: E731
        g_par = ", ".join(f"{p['name']} {p['contribution']:+.2f}" for p in ((nc.get("parts") or {}).get("growth") or {}).get("top", []))
        i_par = ", ".join(f"{p['name']} {p['contribution']:+.2f}" for p in ((nc.get("parts") or {}).get("inflation") or {}).get("top", []))
        detail = (f"Data (official, GDP {off.get('gdpQuarter')} + CPI {str(off.get('asOf'))[:7]}): growth {arrow(go)} "
                  f"({off.get('growthRoC'):+.2f} pt year-on-year vs the quarter before), inflation {arrow(io)} "
                  f"({off.get('inflationRoC'):+.2f} pt over 3 months). "
                  if off.get("growthRoC") is not None and off.get("inflationRoC") is not None else "")
        detail += (f"Markets (nowcast {nc.get('asOf')}): growth {arrow(gn)} ({(nc.get('growthScore') or 0):+.2f}: {g_par}), "
                   f"inflation {arrow(inn)} ({(nc.get('inflationScore') or 0):+.2f}: {i_par}). ")
        if hd.get("growth") is not None:
            comp = ", ".join(f"{c['name']} {c['roc']:+.2f} pt ({c['month']})" for c in hd.get("components") or [] if c.get("roc") is not None)
            h = 1 if hd["growth"] > 0 else -1
            side = ("agree with both" if h == go == gn else "side with the official read" if h == go else
                    "side with the market read" if h == gn else "disagree with both")
            detail += f"Latest monthly hard data: growth {hd.get('growthDir')} ({comp}) - on growth they {side}. "
        if same:
            out.append(chk("macro.quad", "ok", "Macro", f"Data and markets agree: {qname(off['quad'])}", detail.strip()))
        else:
            if go != gn:
                axes.append("growth")
            if io != inn:
                axes.append("inflation")
            bt = BACKTEST
            detail += (f"Not a data error: the two are independent reads of different windows (GDP is quarterly - next "
                       f"{(off.get('nextGdp') or {}).get('quarter')} print {(off.get('nextGdp') or {}).get('due')}; markets move "
                       f"daily). Back-test {bt['from']} to {bt['to']}: same quad in {bt['sameQuad']}% of {bt['months']} months "
                       f"({bt['chance']}% by chance); a monthly growth axis instead of GDP: {bt['monthlyAxis']}%. While they "
                       "differ, QUANT's regime gate stays shut and the bot runs regime-agnostic.")
            out.append(chk("macro.quad", "divergence", "Macro",
                           f"Quad: data say {qname(off['quad'])}, markets say {qname(nc['quad'])} - they differ on {' and '.join(axes)}",
                           detail, official=off["quad"], nowcast=nc["quad"], axes=axes))
        # internal consistency: each quad from its own numbers
        if off.get("growthRoC") is not None and off.get("inflationRoC") is not None:
            want = classify(off["growthRoC"], off["inflationRoC"])
            if want != off["quad"]:
                out.append(chk("macro.official_math", "error", "Macro", f"The official quad says Q{off['quad']} but its own rates of change give Q{want}",
                               "TRAPP2-1 data/macro/quad.json official block - growthRoC / inflationRoC disagree with the quad."))
        if nc.get("growthScore") is not None and nc.get("inflationScore") is not None:
            want = classify(nc["growthScore"], nc["inflationScore"], NOWCAST_DEAD)
            parts = nc.get("parts") or {}
            rg, ri = (parts.get("growth") or {}).get("score"), (parts.get("inflation") or {}).get("score")
            if want != nc["quad"]:
                out.append(chk("macro.nowcast_math", "error", "Macro", f"The nowcast says Q{nc['quad']} but its scores give Q{want}",
                               "TRAPP2-1 data/macro/quad.json nowcast block."))
            elif rg is not None and ri is not None and (abs(rg - nc["growthScore"]) > 0.01 or abs(ri - nc["inflationScore"]) > 0.01):
                out.append(chk("macro.nowcast_math", "watch", "Macro",
                               f"The nowcast's scores ({nc['growthScore']:+.3f} / {nc['inflationScore']:+.3f}) don't rebuild from its drivers "
                               f"({rg:+.3f} / {ri:+.3f})",
                               "Either quad_nowcast.py's weights changed since z177 or a driver is missing from the file - the "
                               "wrap's 'what drives it' lines use the z177 weights."))
    elif quad is None:
        out.append(chk("macro.quad", "error", "Macro", "No quad file (TRAPP2-1 data/macro/quad.json - mirror or GitHub)"))
    # freshness of the quad's inputs
    if nc:
        na = _d(nc.get("asOf"))
        need = prev_session(lcs)
        if na and na < need:
            out.append(chk("macro.nowcast_age", "stale", "Macro", f"The market nowcast is from {mlabel(na)} - it should cover {mlabel(need)} or later",
                           "TRAPP2-1's quad_nowcast.py runs after the close on the local runner.", asOf=nc.get("asOf")))
        old = {k: v for k, v in (nc.get("asOfInputs") or {}).items() if _d(v) and na and (na - _d(v)).days > 10}
        if old:
            out.append(chk("macro.nowcast_inputs", "stale", "Macro",
                           "Nowcast inputs more than 10 days old: " + ", ".join(f"{DRIVER.get(k, k)} {v}" for k, v in old.items()),
                           "TRAPP2-1 fetch_macro.py (FRED) - a stale input freezes its part of the score.", inputs=old))
    cr = official_cpi_roc(cpi_doc, str(off.get("asOf"))[:10]) if off and off.get("asOf") else None
    if cr and off.get("inflationRoC") is not None and abs(cr["official"] - off["inflationRoC"]) <= 0.02:
        long_ = {k: v for k, v in cr["spans"].items() if v and v != 12}
        if long_ or abs(cr["official"] - cr["corrected"]) > 0.02:
            flips = (cr["official"] > 0) != (cr["corrected"] > 0)
            out.append(chk("macro.cpi_yoy", "error" if flips else "watch", "Macro",
                           f"Official inflation axis {cr['official']:+.2f} pt; with true 12-month CPI changes {cr['corrected']:+.2f} pt"
                           + (" - the sign flips, so the official quad is wrong" if flips else ""),
                           "TRAPP2-1 fetch_macro_quad.py (and app.js computeYoYSeriesFromFred) take CPI year-on-year as the value "
                           "12 ROWS back; FRED has no October 2025 CPI (the shutdown), so "
                           + ", ".join(f"{k}'s is a {v}-month change" for k, v in long_.items())
                           + ". Fix: look the prior year up by date (the missing month = its neighbours' average, as the "
                             "3-month comparison already does). Every official month from November 2025 through January "
                             "2027 (whose 3-month comparison is October 2026) carries about one month of inflation too "
                             "much or too little.",
                           official=cr["official"], corrected=cr["corrected"], spans=cr["spans"]))
    if off and _d(off.get("asOf")) and (now_et.date() - _d(off["asOf"])).days > 80:
        out.append(chk("macro.official_age", "stale", "Macro", f"The official quad's CPI month is {str(off['asOf'])[:7]}",
                       "A month's CPI is out ~45 days after the month starts; older than 80 days means a missed fetch."))
    # regime certainty: fresh, and built on the quad it reports
    c = m.get("certainty") or {}
    if cert:
        ca = _d(c.get("asOf"))
        if ca and (now_et.date() - ca).days > CERT_MAX_AGE_DAYS:
            out.append(chk("macro.certainty_age", "stale", "Macro", f"Regime certainty is {(now_et.date() - ca).days} days old ({c.get('asOf')})",
                           "QUANT treats a certainty file older than 4 days as not dialed in.", asOf=c.get("asOf")))
        elif ca and ca < prev_session(lcs):
            out.append(chk("macro.certainty_age", "stale", "Macro", f"Regime certainty is from {mlabel(ca)}",
                           "TRAPP2-1 regime_certainty.py runs after the close.", asOf=c.get("asOf")))
        cq = (c.get("quadOfficial"), c.get("quadNowcast"))
        if off and nc and cq != (off.get("quad"), nc.get("quad")):
            cg, ng = _t(c.get("generatedAt")), _t(nc.get("generatedAt"))
            later = cg and ng and cg >= ng
            out.append(chk("macro.certainty_basis", "error" if later else "watch", "Macro",
                           f"Regime certainty scored official Q{cq[0]} / nowcast Q{cq[1]}; the quad file now says Q{off.get('quad')} / Q{nc.get('quad')}",
                           ("The certainty file was written after the quad but read a different one - check TRAPP2-1's local "
                            "runner order (quad_nowcast.py before regime_certainty.py)." if later else
                            "The quad changed after the certainty ran; it rescores after the next close."),
                           certainty=list(cq), quad=[off.get("quad"), nc.get("quad")]))
        elif off and nc:
            out.append(chk("macro.certainty_basis", "ok", "Macro", f"Regime certainty scored the current quads (Q{cq[0]} / Q{cq[1]})"))
        gt = m.get("gate") or {}
        cv = c.get("value")
        out.append(chk("macro.gate", "watch" if not gt.get("ok") else "ok", "Macro",
                       f"QUANT regime gate {'OPEN' if gt.get('ok') else 'SHUT'} - {gt.get('why')}",
                       (f"Certainty {cv * 100:.0f}% vs {c.get('threshold', CERT_THRESHOLD) * 100:.0f}% needed"
                        + (" (capped: the track record doesn't beat its base rate)" if c.get("capped") else "")
                        + ". Re-derived with QUANT's rule (quant/macro.py regime_gate); the app's Copy report compares "
                          "it with the live engine's own gate." if cv is not None else "")))
    else:
        out.append(chk("macro.certainty", "error", "Macro", "No regime certainty file (TRAPP2-1 data/regime_certainty.json)"))

    # --- the bot ---
    if bot:
        r = bot.get("risk") or {}
        ga = _t(bot.get("generatedAt"))
        if live and mins >= 10 * 60 + 15 and ga and (now - ga).total_seconds() > 75 * 60:
            out.append(chk("bot.loop", "error", "Bot", f"The bot's last pass was {int((now - ga).total_seconds() // 60)} min ago",
                           "In the session it passes every 30 min (TRAPP2-BOT pipeline/bot_loop.sh). Check the 'Bot loop' "
                           "workflow's latest run.", asOf=bot.get("generatedAt")))
        elif ga and ga.astimezone(ET).date() < lcs and (now_et.date() > lcs or mins >= 17 * 60):
            out.append(chk("bot.loop", "stale", "Bot", f"The bot's last pass was {dlabel(ga.astimezone(ET).date())}; the last session was {dlabel(lcs)}",
                           "TRAPP2-BOT bot_loop.sh.", asOf=bot.get("generatedAt")))
        else:
            out.append(chk("bot.loop", "ok", "Bot", "The bot loop is passing on schedule", asOf=bot.get("generatedAt")))
        ms = r.get("macroStale")
        if ms:
            out.append(chk("bot.macro_stale", "error", "Bot", "The bot set aside a stale macro file: " + "; ".join(f"{k} {v}" for k, v in ms.items()),
                           "z215: it runs regime-agnostic with the quad proxy until TRAPP2-1's local runner refreshes it."))
        if cert and "dialedIn" in r:
            ra, cg = _t(r.get("at")), _t(cert.get("generatedAt"))
            if bool(r.get("dialedIn")) != bool(cert.get("dialedIn")) and not ms:
                sev = "error" if ra and cg and ra >= cg else "watch"
                out.append(chk("bot.dialed", sev, "Bot", f"The bot says dialed-in {'YES' if r.get('dialedIn') else 'NO'}; regime certainty says {'YES' if cert.get('dialedIn') else 'NO'}",
                               "The bot reads TRAPP2-1 regime_certainty.json every pass." if sev == "error" else
                               "The certainty changed after the bot's last pass; the next pass picks it up."))
            else:
                out.append(chk("bot.dialed", "ok", "Bot", f"Bot and regime certainty agree: dialed in {'YES' if cert.get('dialedIn') else 'NO'}"))
    else:
        out.append(chk("bot.journal", "error", "Bot", "No bot journal (TRAPP2-BOT data/bot_training_data.json)"))
    pts = sorted((p for p in (eq or []) if isinstance(p, dict) and p.get("t")), key=lambda p: p["t"])
    if pts:
        lp = pts[-1]
        lt = tape_time(lp["t"])
        if live and mins >= 10 * 60 and lt and (now_et - lt).total_seconds() > 45 * 60:
            out.append(chk("bot.tape", "stale", "Bot", f"The equity tape's last point is {lt:%-I:%M %p} ET",
                           "TRAPP2-BOT bot_equity_snapshot.py - every 30 min 0730-1700 ET."))
        elif lt and lt.date() < lcs and (now_et.date() > lcs or mins >= 17 * 60 + 30):
            out.append(chk("bot.tape", "stale", "Bot", f"The equity tape stops at {dlabel(lt.date())}"))
        n, pr = lp.get("openCount"), lp.get("priced")
        if isinstance(n, int) and isinstance(pr, int) and pr < n:
            # z229: name them - the runner marks a position it can't price (unpricedSince)
            ops = [t for t in ((bot or {}).get("trades") or []) if isinstance(t, dict) and t.get("status") == "open" and t.get("unpricedSince")]
            who = ", ".join(f"{t.get('ticker')} ({str(t.get('name') or '')[:40]}, opened {str(t.get('entryDate') or '')[:10]}, "
                            f"no price since {str(t.get('unpricedSince'))[:10]})" for t in ops)
            out.append(chk("bot.priced", "watch", "Bot", f"{n - pr} of {n} open positions had no price at the tape's last point"
                           + (f": {who}" if who else ""),
                           "bot_equity_snapshot.py values an unpriced position at its cost, so the equity line ignores its move. A ticker in "
                           "no book's master has no price feed: add it to a book, or the position can't be marked or stopped out.",
                           openCount=n, priced=pr, unpriced=[t.get("ticker") for t in ops]))
        # z229: a mark that never moves - the price it was bought at, 5+ sessions on (a quote nobody trades: SSNLF, volume 0)
        frozen = []
        for t in ((bot or {}).get("trades") or []):
            if not isinstance(t, dict) or t.get("status") != "open" or t.get("instrument") in ("option", "leveraged_etf") or t.get("unpricedSince"):
                continue
            lr = t.get("lastReview") or {}
            ep, lp_ = _num(t.get("entryPrice")), _num(t.get("lastPrice"))
            if ep and lp_ is not None and lp_ == ep and (_num(lr.get("daysHeld")) or 0) >= 5:
                frozen.append(t)
        if frozen:
            out.append(chk("bot.frozen", "watch", "Bot", f"{len(frozen)} open position{'' if len(frozen) == 1 else 's'} still marked at the entry price: "
                           + ", ".join(f"{t.get('ticker')} ({_num(t.get('entryPrice')):,.2f}, {int(_num((t.get('lastReview') or {}).get('daysHeld')) or 0)} sessions)" for t in frozen),
                           "Its quote hasn't changed since the bot bought it - usually a listing nobody trades (volume 0), so its stop can't fire "
                           "and its P/L reads 0. The books' quote for it is stale.", tickers=[t.get("ticker") for t in frozen]))
        curve = [c for c in ((bot or {}).get("equityCurve") or []) if isinstance(c, dict)]
        if curve:
            cd, cv = str(curve[-1].get("date"))[:10], _num(curve[-1].get("value"))
            same_day = [p for p in pts if str(p["t"])[:10] == cd]
            if cv and same_day:
                tv = _num(same_day[-1].get("value"))
                if tv and abs(tv / cv - 1) > 0.01:
                    out.append(chk("bot.curve_tape", "watch", "Bot", f"Bot equity {mlabel(_d(cd))}: journal ${cv:,.0f} vs tape ${tv:,.0f} ({(tv / cv - 1) * 100:+.2f}%)",
                                   "The journal's curve is written at the last pass, the tape at its last point; more than 1% "
                                   "apart is more than the gap in time explains."))
    # --- QUANT ---
    if summ:
        qa = _t(summ.get("asOf"))
        if live and mins >= 10 * 60 + 30 and qa and (now - qa).total_seconds() > 60 * 60:
            out.append(chk("quant.age", "stale", "Quant", f"The quant book's summary is {int((now - qa).total_seconds() // 60)} min old",
                           "TRAPP2-QUANT commits data/quant every 15 min in the session.", asOf=summ.get("asOf")))
        lv = summ.get("live") or {}
        if lv.get("n"):
            out.append(chk("quant.live", "watch" if (lv.get("tStat") or 0) < 2 else "ok", "Quant",
                           f"Quant live: {lv.get('n')} trades, win {(lv.get('winRate') or 0) * 100:.0f}%, t {lv.get('tStat')} - {lv.get('diagnosis') or 'n/a'}"))
    if gate:
        st = gate.get("strategies") or {}
        ok = [k for k, v in st.items() if isinstance(v, dict) and v.get("pass")]
        out.append(chk("quant.gate", "ok" if ok else "watch", "Quant",
                       f"{len(ok)} of {len(st)} quant strategies pass the backtest gate" + (f": {', '.join(ok)}" if ok else ""),
                       "Rules: " + ", ".join(f"{k} {v}" for k, v in (gate.get("rules") or {}).items())))
    # --- Data Health ---
    if health:
        ha = _t(health.get("asOf"))
        if ha and (now - ha).total_seconds() > 90 * 60:
            out.append(chk("health.age", "stale", "Inputs", f"Data Health last ran {int((now - ha).total_seconds() // 60)} min ago",
                           "TRAPP2-ANALYTICS health loop (every 30 min)."))
        bad = [x for x in health.get("checks") or [] if isinstance(x, dict) and x.get("status") in ("stale", "missing", "unknown")]
        for x in bad:
            if x.get("rule") == "book":                  # z259: a book unreadable as a whole - ONE card; its files fold in
                n, ps = x.get("files"), x.get("passes")
                out.append(chk("health.book." + str(x.get("repo")), "error", "Inputs",
                               f"Data Health: {x.get('name')} is missing"
                               + (f" - all {n} of its files, {ps} check(s) in a row" if n else ""),
                               str(x.get("note") or ""), feedsBot=x.get("feedsBot"), since=x.get("since"), why=x.get("why")))
                continue
            if x.get("book") in ("dark", "github"):
                continue
            out.append(chk("health." + str(x.get("path")), "error" if x.get("status") == "missing" else "stale", "Inputs",
                           f"Data Health: {x.get('name')} ({x.get('repo')}) {x.get('status')}"
                           + (f" - {x.get('ageMinutes')} min old, limit {x.get('maxMinutes')}" if x.get("ageMinutes") is not None else ""),
                           str(x.get("note") or x.get("why") or ""), feedsBot=x.get("feedsBot")))
        for x in health.get("checks") or []:                 # z273: a fresh pass the fallback source carried
            if isinstance(x, dict) and x.get("watch") and x.get("status") == "ok":
                out.append(chk("health.feeds." + str(x.get("repo")), "watch", "Inputs",
                               f"Data Health: {x.get('name')} - the fallback carried the last pass",
                               str(x.get("watchWhy") or x.get("note") or ""),
                               fix="TRAPP2-CORE pipeline/feeds.json is the switch (an input's order, the Alpaca plan); "
                                   "the book's data/intraday/feeds.json says what served what"))
        s = health.get("summary") or {}
        if not bad:
            out.append(chk("health", "ok", "Inputs", f"Data Health: {s.get('ok', 0)} fresh, {s.get('notDue', 0)} not due, 0 stale",
                           asOf=health.get("asOf")))
    else:
        out.append(chk("health", "error", "Inputs", "No Data Health file (data/health.json)"))
    out.sort(key=lambda c: SEV_ORDER.get(c["sev"], 9))
    return out


# ------------------------------------------------------------------------------- z220: financials + review ---
FIN_KINDS = (("none", "fin.none"), ("missing", "fin.missing"), ("stale", "fin.stale"), ("disagree", "fin.disagree"),
             ("identity", "fin.identity"), ("ratio", "fin.ratio"))
FIN_SEV = {"none": "error", "stale": "stale", "disagree": "divergence", "ratio": "watch"}


def _fin_kind(x):
    return "none" if x.get("kind") == "missing" and str(x.get("id", "")).endswith(":none") else x.get("kind")


def _tickers(xs):
    """Every company on these cards, once each (Collin 12-30: "going forward lets list all the companies that need fixed").
    z392: until then six names and '+25 more'."""
    return ", ".join(dict.fromkeys(str(x["ticker"]) for x in xs if x.get("ticker")))


def fin_checks(audit, items, resolved, now):
    """The Financials section of the report, from the audit (fin_audit.py) and the cards still open after XTRAPP."""
    if not audit:
        return [chk("fin.audit", "error", "Financials", "No financial statements audit yet (TRAPP2-ANALYTICS data/fin/audit.json)",
                    "fin_audit.py checks every equity's statements (SEC as filed, Yahoo, your XTRAPP fixes) after each SEC run "
                    "(sec.yml, 0705 / 1810 ET weekdays) and in the nightly analytics run.",
                    "Run sec.yml or analytics.yml by hand once z220 is merged.")]
    out, c = [], audit.get("counts") or {}
    at = _t(audit.get("asOf"))
    if at and (now - at).total_seconds() > FIN_AGE_H * 3600:
        out.append(chk("fin.age", "stale", "Financials", f"The financial statements audit is {int((now - at).total_seconds() // 3600)} h old",
                       "It runs after each SEC run (0705 / 1810 ET weekdays) and nightly (analytics.yml).", asOf=audit.get("asOf")))
    by = {}
    for x in items:
        by.setdefault(_fin_kind(x), []).append(x)
    held = (c.get("items") or 0) - len((audit.get("items") or []))          # z392: what fin_audit.py's own limit leaves out, not what was answered
    cut = f" (the audit writes {len(audit.get('items') or [])} of its {c.get('items')} cards, the biggest companies first; {held} are only counted)" if held > 0 else ""
    if by.get("none"):
        xs = by["none"]
        out.append(chk("fin.none", "error", "Financials", f"{len(xs)} compan{'y has' if len(xs) == 1 else 'ies have'} no financial statements at all: {_tickers(xs)}",
                       "No SEC statements and no Yahoo file in any book - the Financials page is empty for them.",
                       "Each is a card in Review. A new listing waits for the books' financials refresh; a company the SEC doesn't cover "
                       "needs its figures entered.", open=len(xs)))
    if by.get("missing"):
        # z233: the error line counts the cards that are errors - a core figure (revenue, net income, assets, liabilities,
        # equity) missing for a US-style filer. A secondary line (cost of revenue, operating income, capex, EPS) or a foreign
        # filer's quarter (Yahoo's alone - no 6-K statements at the SEC) is a watch: its own line, not folded into the error
        # count (12-19: "99 companies" where 23 were errors)
        def names_of(ys):
            return Counter(f.get("label") or f.get("field") for x in ys for f in x.get("fields") or [])
        errs = [x for x in by["missing"] if x.get("sev") == "error"]
        rest = [x for x in by["missing"] if x.get("sev") != "error"]
        if errs:
            names = names_of(errs)
            out.append(chk("fin.missing", "error", "Financials",
                           f"{len(errs)} compan{'y is' if len(errs) == 1 else 'ies are'} missing a core figure no source has: {_tickers(errs)}",
                           "Fields on these cards: " + ", ".join(f"{k} ({v})" for k, v in names.most_common()) + cut + ". Each "
                           "company is one card in Review - enter the value from the filing, take the suggested one, or mark the field "
                           "not applicable.",
                           "A value entered in Review rides in XTRAPP (finFixes): the Financials page, the audit and this report read it.",
                           open=len(errs), fields=sum(names.values())))
        if rest:
            names = names_of(rest)
            out.append(chk("fin.missing.watch", "watch", "Financials",
                           f"{len(rest)} {'more ' if errs else ''}compan{'y has' if len(rest) == 1 else 'ies have'} a secondary line or a "
                           f"foreign filer's quarter missing: {_tickers(rest)}",
                           "Fields: " + ", ".join(f"{k} ({v})" for k, v in names.most_common()) + ". Watch, not error: cost of "
                           "revenue, operating income, capital expenditure and EPS aren't on every statement, and a foreign filer's "
                           "quarters are Yahoo's alone (the SEC has no 6-K statements), so its newest quarter can still be filling in.",
                           "The same Review cards (after the errors). Enter a value when the gap outlasts the books' weekly refresh.",
                           open=len(rest), fields=sum(names.values())))
    if by.get("stale"):
        xs = by["stale"]
        ex = "; ".join(f"{x['ticker']} shows {x.get('shown')} (SEC {x.get('filedPeriod')})" for x in xs)
        out.append(chk("fin.stale", "stale", "Financials", f"{len(xs)} compan{'y’s' if len(xs) == 1 else 'ies’'} statements end before the newest 10-Q / 10-K: {_tickers(xs)}",
                       ex + ". The SEC run reads a company's statements in the run that sees its new filing; the books' Yahoo files refresh "
                       "on their own schedule.", open=len(xs)))
    if by.get("disagree"):
        xs = by["disagree"]
        out.append(chk("fin.disagree", "divergence", "Financials", f"{len(xs)} place{'' if len(xs) == 1 else 's'} where the SEC filing and Yahoo differ by more than 5%: {_tickers(xs)}",
                       "The page shows the SEC figure; Yahoo's is on the row's source note. Usually a restatement, a different "
                       "definition (continuing operations, minority interest) or a different period.", open=len(xs)))
    if by.get("identity"):
        xs = by["identity"]
        out.append(chk("fin.identity", "error" if any(x.get("sev") == "error" for x in xs) else "watch", "Financials",
                       f"{len(xs)} balance sheet{'' if len(xs) == 1 else 's'} that don't add up (assets vs liabilities + equity): {_tickers(xs)}",
                       "A field from a different period, or a minority / temporary-equity figure the statements don't carry yet. Check the "
                       "card's numbers against the filing.", open=len(xs)))
    if by.get("ratio"):
        xs = by["ratio"]
        out.append(chk("fin.ratio", "watch", "Financials", f"{len(xs)} current ratio{'' if len(xs) == 1 else 's'} that don't match the quote's: {_tickers(xs)}",
                       "The page computes current assets / current liabilities from the statements; the books' master carries Yahoo's figure.",
                       open=len(xs)))
    eq, ok_n = c.get("equities") or 0, c.get("ok") or 0
    rv = sum(1 for k in resolved or {} if str(k).startswith("fin:"))
    out.append(chk("fin.coverage", "watch" if c.get("pendingSec") or c.get("none") else "ok", "Financials",
                   f"Financial statements: {ok_n} of {eq} equities complete · SEC as filed {c.get('withSec', 0)} · Yahoo {c.get('withYahoo', 0)}"
                   + (f" · {c['pendingSec']} waiting for the SEC run" if c.get("pendingSec") else "")
                   + (f" · {c['pendingBooks']} for the books' refresh" if c.get("pendingBooks") else "")
                   + (f" · {c['pendingFiling']} whose filing isn't due yet" if c.get("pendingFiling") else ""),
                   f"{c.get('heldBack', 0)} gaps a pipeline fills by itself are held back from Review (a US filer's SEC statements not built "
                   f"yet; a books file written before the z220 mapping asked Yahoo for current liabilities, total equity, share counts, or "
                   f"without the SEC's newest quarter yet; a period whose 10-Q / 10-K / 20-F / 40-F isn't due yet - z229). "
                   + (f"{c['notReported']} lines at {c.get('notReportedCompanies', 0)} companies are ones the company doesn't present (never in "
                      f"any period, either source) - not gaps. " if c.get("notReported") else "")
                   + f"{c.get('listedDebt', 0)} listed notes / preferreds use their issuer's statements. {rv} cards reviewed, {c.get('fixed', 0)} "
                   f"values fixed in XTRAPP.",
                   asOf=audit.get("asOf"), build=audit.get("build")))
    return out


LEDGER_AGE_D = 4                                   # z234: a weekend + a holiday without a bot pass is normal


def ledger_cards(led):
    """z234: the ledger audit's findings -> one Review card per trade, its problems listed (the worst first). The id carries
    the set of checks, so a new kind of problem on the same trade raises a new card; a card decided in Review stays down."""
    by = {}
    for f in ((led or {}).get("findings") or []):
        if isinstance(f, dict) and f.get("check"):
            by.setdefault(str(f.get("trade")), []).append(f)
    out = []
    for tid, fs in by.items():
        fs.sort(key=lambda f: (0 if f.get("sev") == "error" else 1, f.get("check")))
        top, checks = fs[0], sorted({f["check"] for f in fs})
        out.append({"id": f"ledger:{tid}:{'+'.join(checks)}", "type": "dataCheck", "source": "Bot ledger audit", "area": "Bot",
                    "kind": "ledger", "sev": "error" if any(f.get("sev") == "error" for f in fs) else "watch",
                    "ticker": top.get("ticker"), "trade": tid, "checks": checks, "date": top.get("date"),
                    "label": top.get("title", "") + (f" ({len(fs)} findings, all below)" if len(fs) > 1 else ""),
                    "detail": " · ".join(f"{f['check']}: {f.get('detail') or f.get('title')}" for f in fs)[:2000],
                    **({"fix": top["fix"]} if top.get("fix") else {})})
    out.sort(key=lambda c: (0 if c["sev"] == "error" else 1, str(c.get("date") or ""), c["id"]))
    return out


SAID = {"same": "Same person", "different": "Different people", "vague": "Not specific enough"}


def people_cards(doc):
    """z265: the SEC leadership's 'one person or two?' questions (fetch_sec.write_asks -> data/sec/same_person/open.json)
    -> one Review card each: 'J. E. Davis' and 'James E. Davis' at DGX. The hub answers Same person / Different people;
    the answer rides in XTRAPP (reviewResolved 'person:...#same') and pipeline/people_review.py records it.
    z394: a card with a last name alone ("bare") says so ("notice") and can be answered 'Not specific enough'; one that was answered on
    a card with a name the wrong way round comes back ("again": the answer it has and why)."""
    out = []
    for q in ((doc or {}).get("items") or []):
        if not isinstance(q, dict) or not str(q.get("id", "")).startswith("person:"):
            continue
        a, b, both, t = q.get("a") or {}, q.get("b") or {}, q.get("both") or [], q.get("ticker")

        def who(x):
            rs = [r for r in x.get("roles") or [] if r.get("status") != "former"] or (x.get("roles") or [])
            txt = ", ".join(f"{r.get('title')} ({r.get('source') or '?'}" + (f", {r['start']} on" if r.get("start") else "")
                            + (f", as of {r['asOf']}" if r.get("asOf") else "") + ")" for r in rs[:4])
            return f"'{x.get('name')}' - {txt or 'no role on file'}"
        card = {"id": q["id"], "type": "dataCheck", "source": "SEC filings", "area": "Leadership", "kind": "person",
                "sev": "divergence" if both else "watch", "ticker": t,
                "label": f"{t}: one person or two? '{a.get('name')}' and '{b.get('name')}'",
                "detail": (f"{who(a)} · {who(b)}. The SEC leadership lists them as two people ({q.get('why')})"
                           + (f" - both as the current {', '.join(both)}" if both else "")
                           + ". Same person merges them (one row, both spellings kept); Different people keeps them apart. "
                             "Neither is asked again.")[:2000],
                "names": [a.get("name"), b.get("name")], "why": q.get("why"), "both": both}
        if q.get("number"):
            card["number"] = True
            card["detail"] = (f"Both carry the same SEC person number ({a.get('cik')}). " + card["detail"])[:2000]
        if q.get("bare"):
            one, full = (a, b) if str(a.get("key")) == q["bare"] or "-" not in str(a.get("key")) else (b, a)
            src = " and ".join(dict.fromkeys(str(r.get("source")) for r in one.get("roles") or [] if r.get("source"))) or "filing"
            card["bare"] = True
            card["notice"] = (f"Not specific enough to be sure: the {src} says only '{one.get('name')}'. "
                              + (f"Counted as {full.get('name')} until you say otherwise: no one else on file at {t} fits." if q.get("assumed")
                                 else f"Not counted as anyone yet: more than one person on file at {t} could be meant."))
            card["detail"] = (f"{who(a)} · {who(b)}. Same person: that is settled. Different people: they are listed apart. Not specific enough: "
                              + (f"it stays with {full.get('name')}, marked as assumed" if q.get("assumed") else "it stays listed by itself")
                              + ". None of the three is asked again.")
        g = q.get("again")
        if g:
            card["again"] = {k: g.get(k) for k in ("answer", "at", "why")}
            card["detail"] = (f"You answered {SAID.get(g.get('answer'), g.get('answer'))} on {str(g.get('at') or '')[:10]}, and it keeps counting until you "
                              f"answer again. Back because {g.get('why')}. " + card["detail"])[:2000]
        out.append(card)
    out.sort(key=lambda c: (0 if c.get("again") else 1, 0 if c["sev"] == "divergence" else 1, str(c.get("ticker") or ""), c["id"]))
    return out


def name_cards(doc):
    """z394: 'Which word is the last name?' - a person whose filings don't say ('Chen Yu'; fetch_sec.write_names ->
    data/sec/names/open.json). The hub answers with one of the two readings, or 'Can't tell'; the answer rides in XTRAPP
    (reviewResolved 'name:...#last-chen') and pipeline/people_review.py records it."""
    out = []
    for q in ((doc or {}).get("items") or []):
        ch = [c for c in q.get("choices") or [] if c.get("last") and c.get("shows")] if isinstance(q, dict) else []
        if not str((q or {}).get("id", "")).startswith("name:") or len(ch) != 2:
            continue
        t, h = q.get("ticker"), q.get("holder")
        role = ", ".join(f"{r[0]} ({r[1]}" + (f", {r[2]}" if len(r) > 2 and r[2] else "") + ")" for r in q.get("roles") or [])
        if h:
            role = ", ".join(x for x in (role, f"holder, {h[1]}% ({h[0]}, {h[2]})" if h[1] is not None else f"holder ({h[0]}, {h[2]})") if x)
        forms = "; ".join(f"'{n}' in {'an' if s == '8-K' else 'a'} {s}" for n, s in q.get("forms") or [])
        out.append({"id": q["id"], "type": "dataCheck", "source": "SEC filings", "area": "Leadership", "kind": "name", "sev": "watch", "ticker": t,
                    "label": f"{t}: which is the last name? '{q.get('name')}'", "name": q.get("name"), "cik": q.get("cik"), "choices": ch,
                    **({"also": q["also"]} if q.get("also") else {}),
                    "detail": (f"Written {forms}. " + ("That form comes in either order" if any(s != "Form 4" for _, s in q.get("forms") or []) else
                               "A Form 4 should give the last name first, but this one reads the other way") + ", and both words are used as first and as last names. "
                               + (f"On file at {t}: {role}. " if role else "") + (f"Also at {', '.join(q['also'])}. " if q.get("also") else "")
                               + "Until you say, the name shows as filed. Your answer holds for every spelling of this person.")[:2000]})
    out.sort(key=lambda c: (str(c.get("ticker") or ""), c["id"]))
    return out


HOLDER_KEEP = ("fits", "order", "asFiled", "pct", "basis", "filed", "shares", "count", "cls", "counted", "date", "acc", "cik", "officers", "same", "others")


def holder_cards(doc):
    """z276, z397: 'Does <name> have a role at <T>, and what is it?' - an individual's 13D / 13G stake the management score can't match to the
    company's officers / directors on file (management_score.holder_questions -> data/sec/holders/open.json). The hub
    answers Yes (the stake counts as ownership held) / No (no role, never counted); the answer rides in XTRAPP
    (reviewResolved 'holder:...#yes') and pipeline/people_review.py records it. Neither is asked again.
    z370: the answer may carry a role (chairman, founder, a former CEO ...), so the card also gets what the records hold
    that helps: who runs the company, who shares the surname, the other holders, the filing itself (HOLDER_KEEP). A stake is
    never shown over 100 %: 'not known' when nothing usable gives it.
    z397: asked the way Collin wants it (12-30: "if he has a role in the company and what is it? ... 'Management' seems to not
    include a chairman or exec role"). Same ids, same answers, same score."""
    out = []
    for q in ((doc or {}).get("items") or []):
        if not isinstance(q, dict) or not str(q.get("id", "")).startswith("holder:") or not q.get("name"):
            continue
        pct = q.get("pct") if isinstance(q.get("pct"), (int, float)) and 0 <= q["pct"] <= 100 else None
        filed = f"{q.get('kind') or '13D / 13G'} {q.get('date') or ''}".strip()
        stake = ("stake not known" if pct is None else f"{pct:.1f}%, by the filing" if q.get("basis") == "filing" else f"{pct:.1f}% of the shares")
        card = {"id": q["id"], "type": "dataCheck", "source": "SEC filings", "area": "Leadership", "kind": "holder",
                "sev": "watch", "ticker": q.get("ticker"), "name": q.get("name"), "form": q.get("kind"),
                "label": f"Does {q.get('name')} have a role at {q.get('ticker')}, and what is it? ({filed}, {stake})",
                "detail": ("No officer or director on file has that name (no Form 4 in the window the records keep). With a role now, "
                           "chairman, director or any officer, the management score counts the stake as held by the company's own "
                           "people (>= 1 % +3, >= 5 % +6). No role, or only a former one: never counted. Yes or No is enough when the "
                           "role isn't known. Not asked again.")}
        card.update({k: q[k] for k in HOLDER_KEEP if q.get(k) not in (None, [], "")})
        card["pct"] = pct
        if q.get("fits"):                                    # z394
            f = q["fits"][0]
            card["notice"] = f"Likely on file already: {f[0]}, {f[1]} ({f[2]}). The names fit ({f[4]})."
            card["detail"] = card["detail"].replace("No officer or director on file has that name (no Form 4 in the window the records keep).",
                                                    "No officer or director on file has exactly that name.")
        elif q.get("order"):
            card["notice"] = "The filing doesn't say which word is the last name, so the name shows as filed. That has its own card."
        out.append(card)
    out.sort(key=lambda c: (-(c.get("pct") or 0), c["id"]))
    return out


SYMBOLS_SCHEMA = "valuatio-symbols/v1"
SYMBOL_WORDS = (("renamed", "renamed"), ("merged", "merged"), ("acquired", "acquired"), ("delisted", "delisted"),
                ("reassigned", "now another company"), ("form", "written in another form"), ("elsewhere", "listed elsewhere"),
                ("expired", "expired"), ("data-miss", "listed by the SEC, no price"), ("unknown", "no record"))


# z373: what taking a line out does to the company's saved prices - said on the card, because it can't be undone where a book still deletes
LINES_SAFE = "Safe to edit now: this book sets a dropped ticker's files aside in data/archive/ and deletes nothing."
LINES_WAIT = ("Please wait with these: until this book's z373 pull request is merged, its nightly run deletes the price history of any line "
              "you take out.")
LINES_LAPTOP = ("This one is on your laptop: take the update there first (valuatio core-update, then t21/update.py --apply), because an older script "
                "there deletes the price history of any line you take out.")


def symbol_cards(reg):
    """z268: one Review card per book whose tickers.txt has lines to change (pipeline/symbols.py -> data/symbols/
    registry.json): each line with why, its source and the line to write. The file is Collin's to edit - nothing here
    changes it. The id carries the lines, so a new or changed line raises a new card."""
    out = []
    if not isinstance(reg, dict) or reg.get("schema") != SYMBOLS_SCHEMA:
        return out
    for book, v in sorted((reg.get("lists") or {}).items()):
        lines = [x for x in ((v or {}).get("lines") or []) if isinstance(x, dict) and x.get("symbol")]
        if not lines:
            continue
        key = json.dumps([[x.get("line"), x.get("symbol"), x.get("status"), x.get("suggest")] for x in lines], sort_keys=True)
        by = Counter(x.get("status") for x in lines)
        unchecked = sum(1 for x in lines if not x.get("checked") and not x.get("detected")
                        and x.get("status") not in ("form", "expired", "data-miss", "unknown"))
        out.append({"id": f"symbols:{book}:{hashlib.sha1(key.encode()).hexdigest()[:12]}", "type": "dataCheck", "source": "Symbol registry",
                    "area": "Lists", "kind": "symbols", "sev": "divergence" if by.get("reassigned") else "watch", "book": book,
                    "label": (f"{book}'s tickers.txt: {len(lines)} line{'' if len(lines) == 1 else 's'} to change - "
                              + ", ".join(f"{by[k]} {w}" for k, w in SYMBOL_WORDS if by.get(k))),
                    "detail": ("Lines no book prices, or whose symbol now belongs to another company - each with why, its source "
                               "and the line to write. The file is yours to edit; nothing here changes it."
                               + (f" {unchecked} come from general knowledge and say 'not checked'." if unchecked else "")
                               + " " + (LINES_LAPTOP if book == "TRAPP2-1" else LINES_SAFE if v.get("keeps") else LINES_WAIT)      # z373
                               + " Mark it reviewed once the file is fixed: a new or changed line raises a new card."),
                    **({"keeps": True} if v.get("keeps") else {}),
                    "lines": [{k: x.get(k) for k in ("line", "listed", "symbol", "status", "why", "suggest", "source", "checked", "detected")
                               if x.get(k) is not None} for x in lines],
                    "asOf": reg.get("asOf")})
    return out


def symbol_checks(reg):
    """z268: the report's line for the symbol registry (the cards themselves are in Review, one per book)."""
    if not isinstance(reg, dict) or reg.get("schema") != SYMBOLS_SCHEMA:
        return [chk("lists.symbols", "watch", "Lists", "No symbol registry yet (TRAPP2-ANALYTICS data/symbols/registry.json)",
                    "pipeline/symbols.py writes it every SEC run from z268: every book's tickers.txt against what the books price, "
                    "with the symbol's history (renamed, acquired, delisted, reassigned).",
                    "Merge TRAPP2-ANALYTICS z268; the next SEC run (07:05 / 18:10 ET) writes it.")]
    c = reg.get("counts") or {}
    n = c.get("flagged") or 0
    per = ", ".join(f"{b} {v.get('flagged')}" for b, v in sorted((reg.get("lists") or {}).items()) if (v or {}).get("flagged"))
    by = c.get("byStatus") or {}
    kinds = ", ".join(f"{by[k]} {w}" for k, w in SYMBOL_WORDS if by.get(k))
    part = f" Partial run - {', '.join(reg['partial'])} unread, so a line no event explains isn't called dead." if reg.get("partial") else ""
    if not n:
        return [chk("lists.symbols", "ok", "Lists", "Every listed symbol is priced and still names the company it named",
                    f"{c.get('symbols')} symbols with a history on file.{part}", asOf=reg.get("asOf"))]
    return [chk("lists.symbols", "divergence" if by.get("reassigned") else "watch", "Lists",
                f"{n} tickers.txt line{'' if n == 1 else 's'} to change ({per})",
                f"{kinds}. Each book is one card in Review ('Symbol registry'), every line with why and the line to write; "
                f"Collin's files aren't edited here.{part}", "Edit the book's data/tickers.txt as the card says.",
                flagged=n, asOf=reg.get("asOf"))]

def ledger_checks(led, cards, now):
    """z234: the report's line for the bot ledger audit."""
    if not isinstance(led, dict):
        return [chk("bot.ledger", "watch", "Bot", "No bot ledger audit yet (TRAPP2-BOT data/ledger_audit.json)",
                    "Every bot pass writes it from z234 (pipeline/ledger_audit.py): losses beyond what a position could lose, "
                    "option exits at impossible values, stops on quotes the stock doesn't explain, quotes nobody trades, "
                    "positions with no price, a bankroll that isn't the ledger.", "Merge TRAPP2-BOT z234; the next bot pass writes it.")]
    out, c = [], led.get("counts") or {}
    at = _t(led.get("asOf"))
    if at and (now - at).total_seconds() > LEDGER_AGE_D * 86400:
        out.append(chk("bot.ledger.age", "stale", "Bot", f"The bot ledger audit is {int((now - at).total_seconds() // 86400)} days old",
                       "The runner writes it with every journal write - no bot pass has written the journal since.", asOf=led.get("asOf")))
    corr = [x for x in (led.get("corrections") or []) if isinstance(x, dict)]
    moved = round(sum(_num(x.get("ledgerChange")) or 0 for x in corr), 2)
    cnote = (f" {len(corr)} correction{'' if len(corr) == 1 else 's'} applied ({', '.join(str(x.get('ticker')) for x in corr)}"
             f"; the ledger {'+' if moved >= 0 else '-'}${abs(moved):,.2f})." if corr else "")
    errs = [x for x in cards if x["sev"] == "error"]
    look = [x for x in cards if x["sev"] != "error"]
    by = c.get("byCheck") or {}
    kinds = ", ".join(f"{k} ({v})" for k, v in sorted(by.items(), key=lambda kv: -kv[1]))
    if errs:
        out.append(chk("bot.ledger", "error", "Bot", f"{len(errs)} bot trade{'' if len(errs) == 1 else 's'} the ledger can't stand behind: "
                       + ", ".join(f"{x.get('ticker')} ({'+'.join(x['checks'])})" for x in errs),
                       f"Checked {c.get('trades')} trades ({c.get('open')} open, {c.get('closed')} closed, {c.get('void')} busted). "
                       f"Findings: {kinds}.{cnote} Each trade is one card in Review ('Bot ledger audit').",
                       "A trade that couldn't be real gets a correction in TRAPP2-BOT config/trade_corrections.json (approved by merging "
                       "it); the runner applies it once and the bankroll and the learning follow.",
                       open=len(cards), errors=len(errs), watch=len(look), corrected=len(corr)))
    elif look:
        out.append(chk("bot.ledger", "watch", "Bot", f"{len(look)} bot trade{'' if len(look) == 1 else 's'} worth a look: "
                       + ", ".join(f"{x.get('ticker')} ({'+'.join(x['checks'])})" for x in look),
                       f"Checked {c.get('trades')} trades. Findings: {kinds}.{cnote} Each is a card in Review ('Bot ledger audit').",
                       open=len(cards), watch=len(look), corrected=len(corr)))
    else:
        out.append(chk("bot.ledger", "ok", "Bot", f"The bot ledger holds up: {c.get('trades')} trades checked, the bankroll is the ledger "
                       f"(${_num(led.get('ledger')) or 0:,.2f})", cnote.strip(), corrected=len(corr)))
    return out


def privacy_checks(probes):
    """z239 SR-TOP (site review addendum 11, check 10 'privacy'): the key-only files - the portfolio (TRAPP2-PORT) and
    the corrections / Review decisions / theses / portfolio copy (XTRAPP) - must not answer a request with no key.
    probes: [(repo, path, HTTP status or None)]. 200 = public (error, so it is in Review until fixed); 401 / 403 / 404 =
    not public (ok - SR-TOP's done test); no answer = can't tell (watch)."""
    pub = [(r, p) for r, p, st in probes if st == 200]
    unk = [(r, p) for r, p, st in probes if st is None]
    shut = [(r, p, st) for r, p, st in probes if st is not None and st != 200]
    vals = {f"{r}/{p}": st for r, p, st in probes}
    if pub:
        return [chk("privacy.public", "error", "Privacy",
                    f"Key-only data answers anyone with the link: {', '.join(f'{r} {p}' for r, p in pub)}",
                    "A request with no token got HTTP 200. The portfolio, theses, corrections and Review decisions are key-only "
                    "(§1r entry 22; site review SR-TOP / addendum 11). Bets (TRAPP2-BOT) stays public by design and isn't checked.",
                    "Add the Actions secret PRIVATE_READ_TOKEN (fine-grained, Contents: Read on XTRAPP and TRAPP2-PORT) to the repos "
                    "that read XTRAPP (TRAPP2, TRAPP2-2, -3, -4, TRAPP2-ANALYTICS, TRAPP2-BOT), then make "
                    + " and ".join(sorted({r for r, _ in pub})) + " private (GitHub: Settings -> General -> Change visibility). z239.",
                    **vals)]
    if unk:
        return [chk("privacy.public", "watch", "Privacy",
                    f"Couldn't check whether key-only data is public: no answer for {', '.join(f'{r} {p}' for r, p in unk)}",
                    "raw.githubusercontent.com didn't answer the no-key request this run; the next run asks again.", **vals)]
    return [chk("privacy.public", "ok", "Privacy",
                "Key-only data isn't public: " + ", ".join(f"{r} {p} answers {st}" for r, p, st in shut) + " without a key",
                "Checked each run with no token (SR-TOP's done test).", **vals)]


WAIT_WHY = {"sec": "The company's own filing for this period isn't due yet. The SEC run reads it the day it is filed (07:05 / 18:10 ET on weekdays).",
            "books": "The SEC has this quarter and Yahoo doesn't yet. The books' weekly financials refresh brings it.",
            "secRun": "The SEC has these statements and they aren't built yet. The next SEC run builds them (07:05 / 18:10 ET on weekdays)."}
FIELD_WORDS = {"totalAssets": "total assets", "totalLiabilities": "total liabilities", "totalStockholdersEquity": "shareholders' equity",
               "cashAndCashEquivalents": "cash & equivalents", "totalCurrentAssets": "current assets", "totalCurrentLiabilities": "current liabilities",
               "revenue": "revenue", "netIncome": "net income", "epsdiluted": "diluted EPS", "operatingIncome": "operating income",
               "costOfRevenue": "cost of revenue", "operatingCashFlow": "operating cash flow", "capitalExpenditure": "capital expenditure"}
SHEET = (("totalAssets", "Total assets"), ("totalLiabilities", "Total liabilities"), ("totalStockholdersEquity", "Shareholders' equity"),
         ("totalEquity", "Total equity, minority interest included"), ("temporaryEquity", "Temporary equity"),
         ("totalLiabilitiesAndStockholdersEquity", "The filing's own total of liabilities and equity"))


def company_names(nodes):
    """{ticker: the company's name} (data/web/nodes.json, every ticker in the books)."""
    return {t: v["name"] for t, v in ((nodes or {}).get("nodes") or {}).items() if isinstance(v, dict) and v.get("name")}


def enrich(cards, get, names):
    """z392: what a person needs to act on a card without looking anything up: the company's name (co), the SEC filing itself
    (filing: form, day filed, link), the figure this company gave for the same line one period earlier (last), and for a balance
    sheet that doesn't add up each figure with its source (parts). get(path) -> a file of this repo or None. Never fails."""
    out = []
    for x in cards:
        t, y = x.get("ticker"), dict(x)
        try:
            if t and names.get(t) and names[t] != y.get("name"):
                y["co"] = names[t]
            if x.get("area") == "Financials" and t:
                per = {f.get("period") for f in x.get("fields") or []} | {x.get("period"), x.get("filedPeriod")}
                pd = (get(f"data/sec/{t}.json") or {}).get("periodic") or {}
                if pd.get("period") in per and str(pd.get("url") or "").startswith("https://www.sec.gov/"):
                    y["filing"] = {k: pd[k] for k in ("form", "filed", "period", "url") if pd.get(k)}
                doc = get(f"data/fin/{t}.json") if x.get("kind") in ("missing", "identity") else None
                if doc and x.get("kind") == "missing":
                    fs = []
                    for f in x.get("fields") or []:
                        rows = sorted((r for r in doc.get(f.get("stmt")) or [] if str(r.get("date")) < str(f.get("period")) and _num(r.get(f.get("field"))) is not None),
                                      key=lambda r: r["date"])
                        fs.append(dict(f, last=[rows[-1]["date"], rows[-1][f["field"]]]) if rows else f)
                    y["fields"] = fs
                if doc and x.get("kind") == "identity":
                    row = next((r for st in ("balanceQuarterly", "balance") for r in doc.get(st) or [] if r.get("date") == x.get("period")), None)
                    if row:
                        y["parts"] = [[w, row[k], str((row.get("_src") or {}).get(k) or "SEC filing")] for k, w in SHEET if _num(row.get(k)) is not None]
        except Exception as e:                    # noqa: BLE001 - a card without the extras is still a card
            log(f"::warning::{x.get('id')}: not enriched: {type(e).__name__}: {e}")
        out.append(y)
    return out


def held_back(audit, news_doc, names, shown_news=0):
    """z392: what isn't a card, and why - nothing is only a number (Collin 12-30: "please be overly transparent")."""
    out, a = {}, audit or {}
    lines = {t: v for t, v in (a.get("tickers") or {}).items() if isinstance(v, dict)}
    nm = lambda t: names.get(t) or t                                   # noqa: E731
    say = lambda fs: [FIELD_WORDS.get(f, f) for f in fs or []]         # noqa: E731
    wait = [{"t": x.get("ticker"), "n": x.get("name") or nm(x.get("ticker")), "why": WAIT_WHY.get(x.get("wait"), ""),
             "fields": [f"{f.get('label') or f.get('field')}, {'quarter' if str(f.get('stmt')).endswith('Quarterly') else 'year'} ending {f.get('period')}"
                        for f in x.get("fields") or []]} for x in a.get("held") or [] if isinstance(x, dict) and x.get("ticker")]
    if not wait:                                                       # an audit without the list: its line per company says which fields and why
        wait = [{"t": t, "n": nm(t), "why": WAIT_WHY["secRun" if v.get("p") else v.get("w")], "fields": say(v.get("m"))}
                for t, v in sorted(lines.items()) if v.get("p") or v.get("w") in WAIT_WHY]
    out["fin"] = wait
    out["notPresented"] = [{"t": t, "n": nm(t), "fields": say(v["na"])} for t, v in sorted(lines.items()) if v.get("na")]
    out["listedDebt"] = [[t, nm(t)] for t, v in sorted(lines.items()) if v.get("s") == "debt"]
    n = ((a.get("counts") or {}).get("items") or 0) - len(a.get("items") or [])
    if n > 0:
        out["auditCut"] = n
    ask = [(s, c) for s, c in ((news_doc or {}).get("items") or {}).items() if isinstance(c, dict) and c.get("state") == "ask" and c.get("stories")]
    ask.sort(key=lambda x: (-(x[1].get("n") or 0), -(x[1].get("cap") or 0), x[0]))          # news_tickers.cards' own order
    out["news"] = [[s, c.get("name") or s, c.get("named") or c.get("n")] for s, c in ask[shown_news:]]
    return out


def split_feed(items):
    """z392 (SR-248): Review's cards in the order they matter -> (the first file, the rest). 394 leadership questions used to fill
    the 400 places, so not one Financials error reached Review. Now: errors, then statements past their filing, then what a
    trade or a ticker list waits on, then the SEC-vs-Yahoo and secondary-line cards (the biggest FIN_FIRST companies), then the people questions, then
    everything else. The news cards come on top (their own limit is config atOnce). Nothing is dropped."""
    fin_seen = 0

    def place(x):
        nonlocal fin_seen
        if x.get("sev") == "error":
            return 0
        if x.get("sev") == "stale":
            return 1
        if x.get("kind") in ("wrap", "company", "ledger") or (x.get("kind") == "symbols" and x.get("keeps")):
            return 2
        if x.get("area") == "Financials":
            fin_seen += 1
            return 3 if fin_seen <= FIN_FIRST else 6
        return 4 if x.get("kind") in ("person", "holder", "name") else 5
    news = [x for x in items if x.get("kind") == "newticker"]
    own = [x for _, _, x in sorted(((place(x), i, x) for i, x in enumerate(items) if x.get("kind") != "newticker"), key=lambda y: y[:2])]
    return own[:REVIEW_MAX] + news, own[REVIEW_MAX:]


def review_feed(checks, audit, S, resolved, now, ledger=None, people=None, symbols=None, holders=None, news=None, companies=None, names=None, get=None, held=None):
    """Every check a human must look at + every open Financials card -> one feed for the app's Review hub. A check or card
    decided in Review (XTRAPP reviewResolved) is not sent again; its check stays in the report marked reviewed.
    z392: two files, "items" (the first REVIEW_MAX, split_feed) and "_rest" (every other card); counts say what is in each."""
    resolved = resolved or {}

    def open_(x):                                            # z394: an answered card that is asked again is open until it is answered anew
        if x["id"] not in resolved:
            return True
        try:                                                 # the decision is stamped a moment after its answer: 5 s apart is one press
            was, now_ = (datetime.fromisoformat(str(v).replace("Z", "+00:00")) for v in ((x.get("again") or {})["at"], resolved[x["id"]]))
            return now_ <= was + timedelta(seconds=5)
        except (KeyError, ValueError, TypeError):
            return False
    items = []
    for c in checks:
        if c.get("sev") not in TO_REVIEW or c.get("area") == "Financials" or c.get("client") or c.get("id") == "bot.ledger":
            continue
        rid = f"wrap:{c['id']}:{S.isoformat()}"
        c["review"] = rid
        if rid in resolved:
            c["reviewed"] = resolved[rid]
            continue
        items.append({"id": rid, "type": "dataCheck", "source": "Market Wrap", "area": c.get("area"), "kind": "wrap", "sev": c["sev"],
                      "check": c["id"], "session": S.isoformat(), "label": c.get("title"), "detail": c.get("detail") or "",
                      **({"fix": c["fix"]} if c.get("fix") else {})})
    fin = [dict(x, source="Financials audit") for x in ((audit or {}).get("items") or []) if isinstance(x, dict) and x.get("id")
           and x["id"] not in resolved]
    for c in checks:
        if c.get("area") == "Financials" and c.get("values", {}).get("open"):
            c["review"] = "fin"
        if c.get("id") == "bot.ledger" and c.get("values", {}).get("open"):
            c["review"] = "ledger"                       # z234: its cards are in the feed, one per trade
    order = {"error": 0, "stale": 1, "divergence": 2, "watch": 3}
    fin.sort(key=lambda x: (order.get(x.get("sev"), 9), -(x.get("mcap") or 0), x["id"]))
    led = [x for x in (ledger or []) if x["id"] not in resolved]
    ppl = [x for x in (people or []) if open_(x)]               # z265: same-person questions
    ppl += [x for x in (holders or []) if x["id"] not in resolved]             # z276: what role does this 5 %+ holder have?
    sym = [x for x in (symbols or []) if x["id"] not in resolved]              # z268: one card per book's tickers.txt
    items = (sorted(items, key=lambda x: order.get(x["sev"], 9)) + [x for x in (companies or []) if x["id"] not in resolved] + sym
             + led + fin + ppl + [x for x in (news or []) if x["id"] not in resolved])
    every = enrich(items, get or (lambda p: None), names or {})
    items, rest = split_feed(every)
    cnt = Counter(x["sev"] for x in every)
    area = Counter(x.get("area") for x in every)
    kinds = Counter(x.get("kind") for x in every)
    seen = sum(1 for c in checks if c.get("reviewed")) + sum(1 for k in resolved if str(k).startswith(("fin:", "ledger:", "person:", "symbols:", "holder:", "newticker:", "company:", "name:"))
                                                             and "#" not in str(k))
    head = {"_schema": REVIEW_SCHEMA, "build": BUILD, "generatedAt": now.isoformat(timespec="seconds"), "session": S.isoformat()}
    return {**head, "counts": {"open": len(items), "rest": len(rest), "total": len(every), "bySev": dict(cnt), "byArea": dict(area), "byKind": dict(kinds), "reviewed": seen},
            "restFile": "data/review/rest.json",
            "_rest": {**head, "counts": {"open": len(rest), "total": len(every)}, "items": rest, "held": held or {},
                      "note": "The cards after open.json's first ones, in the same order, and what isn't a card with why (held). The app reads both files."},
            "items": items,
            "note": "The app's Review hub takes these in (datareview.js). Decide each there: the decision (reviewResolved) and any "
                    "value you enter (finFixes) ride in XTRAPP and every pipeline reads them back. A wrap check's id carries its "
                    "session - if it is still wrong next session it comes back; a Financials card's id carries what is wrong, so "
                    "a new gap raises a new card."}


# --------------------------------------------------------------------------------------------- the build ---
def snapshot_lines(tl, macro, bot, summ, gate, opt, health, periods):
    out = []
    m = macro or {}
    if m.get("line"):
        out.append(m["line"])
    c = m.get("certainty") or {}
    if c:
        out.append(f"regime certainty: {c['value'] * 100:.0f}% (needs {c['threshold'] * 100:.0f}%) · dialed in {'YES' if c.get('dialedIn') else 'NO'}"
                   f" · {c.get('mode') or ''} · regime {c.get('regime') or 'n/a'} · {c.get('asOf')}" if c.get("value") is not None else "regime certainty: n/a")
    g = m.get("gate") or {}
    if g:
        out.append(f"regime gate (QUANT's rule, from these files): {'OPEN' if g.get('ok') else 'SHUT'} - {g.get('why')}")
    if tl:
        gs = (tl.get("indices") or {}).get("^GSPC") or {}
        rd = tl.get("read") or {}
        out.append(f"today's trends {tl.get('date')} ({tl.get('state')}): S&P 500 {pct(_num(gs.get('chg')))} · read {rd.get('label') or rd.get('state')} "
                   f"({rd.get('on')}/{rd.get('of')}) · VIX {((tl.get('vol') or {}).get('^VIX') or {}).get('close')}")
    w = m.get("warning") or {}
    if w:
        out.append(f"early warning: {str(w.get('level') or '').upper()} {w.get('risk')} · {w.get('regime')}")
    if bot:
        r = bot.get("risk") or {}
        dd = (r.get("drawdown") or {}).get("dd")
        out.append(f"bot: dialed in {'YES' if r.get('dialedIn') else 'NO'} · {len(bot.get('openPositions') or [])} open · "
                   f"gross {(_num(r.get('gross')) or 0) * 100:.0f}% net {(_num(r.get('net')) or 0) * 100:.0f}% · drawdown "
                   f"{(dd or 0) * 100:.1f}% · last pass {et_label(bot.get('generatedAt'))}")
    if summ:
        lv = summ.get("live") or {}
        ok = [k for k, v in ((gate or {}).get("strategies") or {}).items() if isinstance(v, dict) and v.get("pass")]
        out.append(f"quant: live {lv.get('n', 0)} trades · win {(lv.get('winRate') or 0) * 100:.1f}% · t {lv.get('tStat')} · "
                   f"{lv.get('diagnosis') or ''} · {len(ok)} of {len(((gate or {}).get('strategies') or {}))} strategies pass")
    o = (periods.get("daily") or {}).get("options") or {}
    if o:
        out.append(f"options: index IV {(o.get('indexIV') or 0) * 100:.1f}% · {o.get('volRegime')} · put/call OI {o.get('putCallOI')} · {et_label(o.get('asOf'))}")
    if health:
        s = health.get("summary") or {}
        out.append(f"data health: {s.get('ok', 0)} ok · {s.get('stale', 0)} stale · {s.get('missing', 0)} missing · {s.get('notDue', 0)} not due · {et_label(health.get('asOf'))}"
                   + "".join(f" · WHOLE BOOK MISSING: {b.get('repo')} ({b.get('files')} files, {b.get('passes')} check(s))"
                             for b in health.get("booksDown") or [] if isinstance(b, dict))   # z259
                   + (" · every GitHub repo unreadable at once (GitHub or the network)" if health.get("githubDown") else ""))
    return out


def input_rows(src, docs):
    """What the wrap read and how old each input was."""
    rows = []
    for name, (repo, path), doc, at in docs:
        rows.append({"name": name, "repo": repo, "path": path, "ok": doc is not None, "asOf": at})
    return rows


def build(src, now=None):
    now = now or now_utc()
    now_et = now.astimezone(ET)
    tl = src.get(ANALYTICS, "data/trends/latest.json")
    th = src.get(ANALYTICS, "data/trends/history.json")
    health = src.get(ANALYTICS, "data/health.json")
    warning = src.get(ANALYTICS, "data/warning/signals.json")
    S = _d((tl or {}).get("date")) or last_closed_session(now_et)
    state = (tl or {}).get("state") or ("final" if S <= last_closed_session(now_et) else "provisional")
    remote = {
        "quad": (MACRO_BOOK, "data/macro/quad.json"), "cert": (MACRO_BOOK, "data/regime_certainty.json"),
        "calls": (MACRO_BOOK, "data/quad_calls.json"),
        "INDPRO": (MACRO_BOOK, "data/macro/INDPRO.json"), "PAYEMS": (MACRO_BOOK, "data/macro/PAYEMS.json"),
        "RSAFS": (MACRO_BOOK, "data/macro/RSAFS.json"), "CPIAUCSL": (MACRO_BOOK, "data/macro/CPIAUCSL.json"),
        "eq": ("TRAPP2-BOT", "data/bot_equity_history.json"), "bot": ("TRAPP2-BOT", "data/bot_training_data.json"),
        "led": ("TRAPP2-BOT", "data/ledger_audit.json"),
        "summ": ("TRAPP2-QUANT", "data/quant/summary.json"), "gate": ("TRAPP2-QUANT", "data/quant/gate.json"),
        "opt": ("TRAPP2-OPTIONS", "data/options/market.json"),
        "xt": (XTRAPP, "data/xtrapp_data.json")}
    with ThreadPoolExecutor(max_workers=8) as ex:
        got = dict(zip(remote, ex.map(lambda k: src.get(*remote[k]), remote)))
    mk = Market(src, tl, S).load()
    bases = {"daily": prev_session(S), "weekly": week_base(S), "monthly": month_base(S)}
    macro = macro_block(got["quad"], got["cert"], got["calls"], {k: got[k] for k in ("INDPRO", "PAYEMS", "RSAFS", "CPIAUCSL")},
                        warning, now_et.date(), bases)
    nxt = next_session(S)
    wk_done = nxt.isocalendar()[:2] != S.isocalendar()[:2]
    mo_done = (nxt.year, nxt.month) != (S.year, S.month)
    args = dict(mk=mk, th=th, tl=tl, opt=got["opt"], macro=macro, eq=got["eq"], bot=got["bot"], summ=got["summ"])
    periods = {
        "daily": period("daily", dlabel(S) + ("" if state == "final" else " (provisional)"), bases["daily"], S, complete=state == "final", **args),
        "weekly": period("weekly", f"Week of {mlabel(S - timedelta(days=S.weekday()))}" + (" (to date)" if not wk_done else ""),
                         bases["weekly"], S, complete=wk_done and state == "final", **args),
        "monthly": period("monthly", f"{S:%B %Y}" + (" (to date)" if not mo_done else ""), bases["monthly"], S,
                          complete=mo_done and state == "final", **args)}
    pw_end = bases["weekly"]
    pm_end = bases["monthly"]
    pw = period("weekly", f"Week of {mlabel(pw_end - timedelta(days=pw_end.weekday()))}", week_base(pw_end), pw_end, complete=True,
                **dict(args, tl={}))
    pm = period("monthly", f"{pm_end:%B %Y}", month_base(pm_end), pm_end, complete=True, **dict(args, tl={}))
    periods["prevWeek"], periods["prevMonth"] = compact(pw), compact(pm)
    try:                                          # z317: the year, and the one before it
        derived = src.get(ANALYTICS, "data/derived/market.json")
        periods["yearly"] = yearly(S, mk, derived, state)
        periods["prevYear"] = compact_year(yearly(year_base(S), mk, derived))
    except Exception as e:                        # noqa: BLE001 - never stops the wrap; the tab says it is missing
        log(f"::warning::the year block was not built: {type(e).__name__}: {e}")
    sym_reg = src.get(ANALYTICS, "data/symbols/registry.json")                  # z268: the symbol registry (symbols.py)
    held = set((sym_reg or {}).get("held") or []) if isinstance(sym_reg, dict) else set()
    held |= {str(t.get("ticker")).upper() for t in ((got["bot"] or {}).get("trades") or [] if isinstance(got["bot"], dict) else []) if t.get("status") == "open" and t.get("ticker")}
    try:                                          # z375: the companies that ended, and the deals announced
        company_recap.add(periods, sym_reg, held)
        co_cards = company_recap.cards(sym_reg, held)
    except Exception as e:                        # noqa: BLE001 - never stops the wrap
        co_cards = []
        log(f"::warning::the company lines were not built: {type(e).__name__}: {e}")
    checks = build_checks(now, S, state, tl, th, health, mk, periods, macro, got["quad"], got["cert"], got["opt"], got["eq"],
                          got["bot"], got["summ"], got["gate"], src, cpi_doc=got["CPIAUCSL"])
    # z220: the financial statements audit + what a human already decided in Review (XTRAPP)
    audit = src.get(ANALYTICS, "data/fin/audit.json")
    xt = got["xt"] if isinstance(got["xt"], dict) else {}
    resolved = review_state.live(xt)                         # z385: without what was put back in Review
    if got["xt"] is None:
        checks.append(chk("review.xtrapp", "watch", "Review", "XTRAPP unreadable this run - decisions made in Review not applied",
                          "XTRAPP data/xtrapp_data.json - read with the Actions secret PRIVATE_READ_TOKEN once XTRAPP is private "
                          "(z239), the public raw file until then. Reviewed checks may show as open until the next run reads it."))
    fin_open = [x for x in ((audit or {}).get("items") or []) if isinstance(x, dict) and x.get("id") not in resolved]
    checks += fin_checks(audit, fin_open, resolved, now)
    # z234: the bot ledger audit - one Review card per trade, the report's line
    led_cards = ledger_cards(got["led"])
    checks += ledger_checks(got["led"], [x for x in led_cards if x["id"] not in resolved], now)
    # z239: SR-TOP's done test, every run - the key-only files must not answer a request with no key
    probes = [(r, p, src.public_status(r, p)) for r, p in private_read.PRIVATE_PATHS]
    checks += privacy_checks(probes)
    # z223: context facts - today's S&P 500 against history, each sentence computed (pipeline/context_facts.py)
    spxm_doc = src.get(ANALYTICS, "data/warning/series/SPXM.json")
    try:
        lvl, fin, _ = mk.last("^GSPC")
        context = context_facts.build(S, lvl, (not fin) if lvl is not None else False, mk.hist.get("^GSPC") or {},
                                      (spxm_doc or {}).get("obs"))
    except Exception as e:                        # noqa: BLE001 - the facts never stop the wrap
        context = {"facts": [], "skipped": [{"kind": "all", "why": f"{type(e).__name__}: {e}"}],
                   "checks": [{"id": "context.facts", "sev": "error", "title": "Context facts: not built",
                               "detail": f"{type(e).__name__}: {e}"}]}
    # z247: credit spreads as context, not a driver (pipeline/credit_context.py; STATUS §1r entries 8, 11) - a sentence
    # only while a credit-stress episode is on (or the high-yield spread is at a 1-year low), set against what usually
    # followed and the banks; made from data/derived/credit_context.json (the step before the wrap), else built here
    try:
        cdoc = src.get(ANALYTICS, "data/derived/credit_context.json")
        if not isinstance(cdoc, dict) or cdoc.get("schema") != credit_context.SCHEMA:
            cdoc = credit_context.build({k: src.get(ANALYTICS, p) for k, p in credit_context.INPUTS.items()})
        cf, cwhy = credit_context.wrap_fact(cdoc)
    except Exception as e:                        # noqa: BLE001 - never stops the wrap
        cf, cwhy = None, f"{type(e).__name__}: {e}"
    (context.setdefault("facts", []).append(cf) if cf else context.setdefault("skipped", []).append({"kind": "credit", "why": cwhy}))
    checks += [chk(c["id"], c["sev"], "Context", c["title"], c.get("detail", ""), c.get("fix")) for c in context.pop("checks", [])]
    checks += symbol_checks(sym_reg)
    checks.sort(key=lambda c: SEV_ORDER.get(c["sev"], 9))
    names = company_names(src.get(ANALYTICS, "data/web/nodes.json"))             # z392
    news_doc = src.get(ANALYTICS, "data/intake/news_candidates.json")
    news_cards = news_tickers.cards(news_doc)
    feed = review_feed(checks, audit, S, resolved, now, ledger=led_cards,
                       people=people_cards(src.get(ANALYTICS, "data/sec/same_person/open.json"))    # z265
                       + name_cards(src.get(ANALYTICS, "data/sec/names/open.json")),                # z394
                       holders=holder_cards(src.get(ANALYTICS, "data/sec/holders/open.json")),      # z276
                       companies=co_cards,                                                         # z375
                       symbols=symbol_cards(sym_reg),                                              # z268
                       news=news_cards,                                                            # z376
                       names=names, get=lambda p: src.get(ANALYTICS, p),                           # z392
                       held=held_back(audit, news_doc, names, len(news_cards)))
    summary = {k: sum(1 for c in checks if c["sev"] == k) for k in SEV_ORDER}
    eqp = sorted((p for p in (got["eq"] or []) if isinstance(p, dict) and p.get("t")), key=lambda p: p["t"])
    q = got["quad"] or {}
    inputs = input_rows(src, [
        ("Today's trends", (ANALYTICS, "data/trends/latest.json"), tl, (tl or {}).get("asOf")),
        ("Data Health", (ANALYTICS, "data/health.json"), health, (health or {}).get("asOf")),
        ("Early warning", (ANALYTICS, "data/warning/signals.json"), warning, (warning or {}).get("asOf")),
        ("Macro quad", remote["quad"], got["quad"], q.get("nowcast_generated_at") or q.get("generated_at")),
        ("Regime certainty", remote["cert"], got["cert"], (got["cert"] or {}).get("generatedAt")),
        ("Quad calls", remote["calls"], got["calls"], (got["calls"] or [{}])[-1].get("date") if got["calls"] else None),
        ("FRED monthly (IP, payrolls, retail, CPI)", remote["INDPRO"], got["INDPRO"], (got["INDPRO"] or {}).get("fetched_at")),
        ("S&P 500 history", (MACRO_BOOK, "data/history/^GSPC.json"), mk.hist.get("^GSPC") or None,
         max(mk.hist.get("^GSPC")) if mk.hist.get("^GSPC") else None),
        ("Bot journal", remote["bot"], got["bot"], (got["bot"] or {}).get("generatedAt")),
        ("Bot equity tape", remote["eq"], got["eq"], tape_time(eqp[-1]["t"]).isoformat() if eqp else None),
        ("Bot ledger audit", remote["led"], got["led"], (got["led"] or {}).get("asOf")),
        ("Quant summary", remote["summ"], got["summ"], (got["summ"] or {}).get("asOf")),
        ("Quant gate", remote["gate"], got["gate"], (got["gate"] or {}).get("asOf")),
        ("Options market", remote["opt"], got["opt"], (got["opt"] or {}).get("asOf")),
        ("Financial statements audit", (ANALYTICS, "data/fin/audit.json"), audit, (audit or {}).get("asOf")),
        ("Shiller S&P 500 monthly (context cross-check)", (ANALYTICS, "data/warning/series/SPXM.json"), spxm_doc,
         (spxm_doc or {}).get("fetchedAt")),
        ("XTRAPP (Review decisions, fixes)", remote["xt"], got["xt"], (got["xt"] or {}).get("lastUpdated") or (got["xt"] or {}).get("updatedAt"))])
    hist_src = Counter(v for v in mk.hsrc.values() if v)
    return {
        "_schema": SCHEMA, "build": BUILD, "generatedAt": now.isoformat(timespec="seconds"),
        "session": {"date": S.isoformat(), "state": state, "label": dlabel(S),
                    "next": next_session(S).isoformat(), "lastClosed": last_closed_session(now_et).isoformat()},
        "summary": summary, "checks": checks, "periods": periods, "macro": macro, "context": context,
        "review": {"open": feed["counts"]["open"], "rest": feed["counts"]["rest"], "total": feed["counts"]["total"], "reviewed": feed["counts"]["reviewed"],
                   "bySev": feed["counts"]["bySev"], "file": "data/review/open.json", "restFile": "data/review/rest.json"},
        "_feed": feed,
        "snapshot": snapshot_lines(tl, macro, got["bot"], got["summ"], got["gate"], got["opt"], health, periods),
        "inputs": inputs, "historySources": dict(hist_src),
        "privacy": [{"repo": r, "path": p, "status": st} for r, p, st in probes],
        "missingHistory": sorted(s for s in SYMS if not mk.hist.get(s)),
        "notes": ["Times are ISO; the app shows them in Eastern time, AM/PM.",
                  "error = fix the data · stale = older than its schedule · divergence = two independent measures disagree "
                  "(not an error) · watch = worth a look",
                  "Every error / stale check and every open Financials card is in Review (data/review/open.json, then "
                  "data/review/rest.json: z392, errors first, none dropped); a check decided there is marked reviewed here."]}


def _content(doc):
    d = dict(doc)
    d.pop("generatedAt", None)
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


def write_if_changed(path, doc):
    path = Path(path)
    old = _read(path)
    if old and _content(old) == _content(doc):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(path)
    return True


def main():
    t0 = time.time()
    try:
        doc = build(Sources())
    except Exception as e:                        # noqa: BLE001 - the wrap never fails the trends job
        import traceback
        traceback.print_exc()
        log(f"::warning::market wrap not built: {type(e).__name__}: {e}")
        return 0
    feed = doc.pop("_feed", None)
    rest = feed.pop("_rest", None) if feed else None
    changed = write_if_changed(OUT / "latest.json", doc)
    fchanged = write_if_changed(REVIEW / "open.json", feed) if feed else False
    if rest is not None:                                                         # z392
        fchanged = write_if_changed(REVIEW / "rest.json", rest) or fchanged
    s = doc["summary"]
    log(f"market wrap {doc['session']['date']} ({doc['session']['state']}) · {s['error']} error · {s['stale']} stale · "
        f"{s['divergence']} divergence · {s['watch']} watch · {s['ok']} ok · history {doc['historySources']}"
        + (f" · NO HISTORY {doc['missingHistory']}" if doc["missingHistory"] else "")
        + f" · {'written' if changed else 'unchanged'} · review {doc['review']['total']} open ({doc['review']['open']} in the first file, {doc['review']['rest']} in the rest), {doc['review']['reviewed']} reviewed"
        f" ({'written' if fchanged else 'unchanged'}) · {time.time() - t0:.1f}s")
    for c in doc["checks"]:
        if c["sev"] in ("error", "stale"):
            log(f"  {c['sev'].upper():6} {c['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
