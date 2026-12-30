#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fin_audit.py
#  z220 - IS EVERY FINANCIAL STATEMENT THERE, CURRENT AND RIGHT? (owner 12-17: "We can't have missing data. Please
#  include this in the Market Wrap - report and check for any missing data like this so we can get it fixed. The
#  report should list anything a human may miss that would send it to review … the same branching and logic as
#  review and XTRAPP".) For every equity in the four books (ETFs and funds aside):
#    1. what the app shows: merge() - the SEC statements as filed (data/fin/<T>.json, pipeline/sec_statements.py)
#       first, the book's Yahoo file (data/financials/<T>.json) in the gaps and for periods the SEC file lacks, your
#       XTRAPP fixes on top. The app's finmerge.js does exactly this (the same rules; tests/test_fin_audit.py pins them)
#    2. the checks a human would miss:
#         missing    a field the Financials page needs is in no source for the newest period (a bank's / insurer's
#                    unclassified balance sheet has no current assets / liabilities: not required there)
#         stale      the page's newest balance sheet is older than the newest 10-Q / 10-K the SEC has (NVDA on 12-17:
#                    2026-07-31 shown, the 10-Q for 2026-10-25 filed 12-09)
#         disagree   the SEC's figure and Yahoo's differ by more than 5 % on the same period (the page shows the SEC's)
#         identity   the balance sheet doesn't add up (assets vs liabilities + equity), current assets above total
#         ratio      our current ratio vs Yahoo's own (the master's currentRatio) more than 10 % apart
#    3. review items in the Review hub's shape (type 'dataCheck', a stable id per problem, a suggested value where a
#       formula or the other source gives one); an item you resolved (XTRAPP reviewResolved) or fixed (XTRAPP
#       finFixes) is not raised again
#  -> data/fin/audit.json (counts, a line per ticker, the open review items, biggest companies first). The Market Wrap
#  (pipeline/market_wrap.py) reports it and puts the items in data/review/open.json, which the app's Review hub reads.
#  Env: FIN_BOOKS_DIR (default ./books - the analytics job's checkout; the SEC job checks out the books' statements
#  sparsely), FIN_AUDIT_OFFLINE=1 (no XTRAPP fetch). Never fails the job.
#  z229 (Collin's 1611 ET Market Wrap report, 12-18: 146 companies "missing" fields, 49 balance sheets that "don't add
#  up", 22 current ratios) - fewer false alarms, every rule counted, nothing silently dropped:
#    * not applicable: a bank's / insurer's / REIT's capex (as its cost of revenue already was); a line a company has
#      never reported in any period in either source (cost of revenue with no gross profit either, operating income,
#      revenue before a first sale, capex, an unclassified balance sheet's current items) - listed on its ticker line
#      ("na") and counted (counts.notReported), not sent to Review
#    * held back, a pipeline fills it (counts.heldBack, the ticker line's "w"): a period newer than the SEC's newest of
#      that kind, still inside the filing deadline (10-Q 50 days, 10-K 95, 20-F / 40-F 125) - wait "sec"; the SEC's
#      newest quarter that the books' Yahoo file doesn't have yet, for a line Yahoo gave in earlier periods, the filing
#      under 14 days old - wait "books" (the weekly financials refresh)
#    * a foreign filer's quarter (no quarterly XBRL at the SEC - 6-K): Yahoo's only, raised as watch, not error
#    * the balance-sheet identity with temporary (mezzanine) equity - redeemable noncontrolling interest, redeemable
#      preferred (SPGI, THC, HEI, BLK, BAM) - and the filing's own total liabilities + equity; any equity the filing
#      gives that balances counts (A: a -233M total-equity tag, shareholders' equity balances to the dollar)
#    * current ratio: not for a bank / insurer / REIT (an unclassified balance sheet), and not when Yahoo's figure is
#      our previous quarter's (Yahoo hasn't taken the newest balance sheet yet - MU, ACN reported 12-17 / 12-18)
#    * cash: not compared for a bank / broker (cash and due from banks vs deposits at central banks)
#    * a listed note / preferred that shares its issuer's CIK (Saratoga's SAJ / SAV / SAY / SAZ beside SAR; TVA's TVC
#      beside TVE): the issuer's statements, raised once under the issuer - counted in listedDebt
# z233: cards rank by market cap in DOLLARS. The books quote a listing in its own currency (master.json "currency"),
#    so the twelve Korean listings (z230, KRW) sat above every US company in Review. The rate is the books' own FX
#    pair (EURUSD=X, USDJPY=X, Yahoo's short KRW=X); a currency with no pair in any book - KRW today - or a minor unit
#    (GBp, ZAc) has no dollar figure: the card carries mcap null and ranks after the rest of its severity, and
#    counts.noFx names the currencies. No made-up rate.
# ============================================================
import copy
import hashlib
import json
import re
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_state  # noqa: E402  - z385: Review's decisions without the ones that were put back

BUILD = "z389"                   # z389: see the header; z266: manual values - a history never deleted, expiry, the SEC-first recheck (§1r entry 45)
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BOOKS = ("TRAPP2", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")
STMTS = (("income", ""), ("balance", ""), ("cashflow", ""), ("income", "Quarterly"), ("balance", "Quarterly"), ("cashflow", "Quarterly"))
CAP = {"": 5, "Quarterly": 8}
WINDOW = 20                      # days: Yahoo dates quarters at the month end (NVDA 2026-01-31 = the SEC's 2026-01-25)
TOL = 0.02                       # a SEC / Yahoo difference recorded on the row (_chk)
REVIEW_TOL = 0.05                # ... and raised for review
META = {"date", "calendarYear", "period", "fillingDate", "form", "_src", "_chk", "_na", "_ydate", "_ym", "reportedCurrency", "acceptedDate",
        "cik", "link", "finalLink", "symbol"}
# what the Financials page needs on the newest period (the cards, the snapshot, the pies' anchors)
NEED = {"balance": ["totalAssets", "totalLiabilities", "totalStockholdersEquity", "cashAndCashEquivalents", "totalCurrentAssets",
                    "totalCurrentLiabilities"],
        "income": ["revenue", "netIncome", "epsdiluted", "operatingIncome", "costOfRevenue"],
        "cashflow": ["operatingCashFlow", "capitalExpenditure"]}
# the lines the books' Yahoo mapping reads since z220 (TRAPP2..-4 fetch_financials.py, "mapping": "z220"). A file written
# before it never asked Yahoo for them, so their gaps - and the balance-sheet identity, which needs total equity incl.
# minority interest - wait for the weekly financials refresh instead of going to a human. So does a missing diluted EPS:
# the refresh brings the diluted share count, and the card then comes with net income / diluted shares to approve.
Z220_FIELDS = {"totalCurrentLiabilities", "inventory", "netReceivables", "accountPayables", "shortTermDebt", "longTermDebt",
               "totalEquity", "minorityInterest", "retainedEarnings", "deferredRevenue", "propertyPlantEquipmentNet", "goodwill",
               "intangibleAssets", "interestExpense", "incomeBeforeTax", "incomeTaxExpense", "researchAndDevelopmentExpenses",
               "sellingGeneralAndAdministrativeExpenses", "depreciationAndAmortization", "weightedAverageShsOut",
               "weightedAverageShsOutDil", "commonStockRepurchased", "ebit"}
CLASSIFIED_ONLY = {"totalCurrentAssets", "totalCurrentLiabilities", "costOfRevenue", "operatingIncome"}   # not a bank's / insurer's
FIN_NA = CLASSIFIED_ONLY | {"capitalExpenditure"}  # z229: nor capex - a bank's premises spending isn't a line the page needs
# z229: lines a company may simply not present - never reported in any period by either source = not applicable to it
NEVER_NA = {"revenue", "costOfRevenue", "operatingIncome", "capitalExpenditure", "totalCurrentAssets", "totalCurrentLiabilities"}
DEADLINE = {"quarter": 50, "annual": 95, "foreign": 125}   # z229: days after a period end until its SEC filing is late
COMPARE = ("revenue", "netIncome", "totalAssets", "totalLiabilities", "totalStockholdersEquity", "cashAndCashEquivalents",
           "totalCurrentAssets", "operatingCashFlow")
LABEL = {"totalAssets": "total assets", "totalLiabilities": "total liabilities", "totalStockholdersEquity": "shareholders' equity",
         "cashAndCashEquivalents": "cash & equivalents", "totalCurrentAssets": "current assets",
         "totalCurrentLiabilities": "current liabilities", "revenue": "revenue", "netIncome": "net income", "epsdiluted": "diluted EPS",
         "operatingIncome": "operating income", "costOfRevenue": "cost of revenue", "operatingCashFlow": "operating cash flow",
         "capitalExpenditure": "capital expenditure", "totalDebt": "total debt", "interestExpense": "interest expense"}
# z389: every finding is in the file - the admin page lists all of them by name; market_wrap.py keeps the Review feed's size
HEADLINE = 120                   # z389: days a foreign quarter may stand on Yahoo's headline (revenue, EPS) before its gaps go to Review
# z266 (§1r entry 45, owner 12-22 1511 ET): A VALUE YOU ENTERED BY HAND. "make sure it's set to expire whenever the next
# filing comes out and pull the next value but also it must stay in history and be checked to see if we can eventually pull
# that value accurately ... manually will tend to be pretty accurate. Yahoo seems to not be very accurate sometimes".
#   * a fix (XTRAPP finFixes "stmt|period|field") covers its one period - the page pulls every newer period by itself; the
#     fix is marked EXPIRED the day a newer period of that line is on the page (expiredBy: the period and its source)
#   * every audit rechecks it: the SEC filing first (as filed, data/fin), Yahoo (the books' file) as a back-check
#       matches SEC     within MANUAL_TOL - confirmed; the filing now carries it
#       differs from SEC -> a Review card (kind 'manual': Keep mine / Use the SEC's); the page keeps yours until you decide
#       SEC has none    kept, rechecked next run; Yahoo alone never overrides it (yahooDiffers is recorded, no card)
#       not shown       no period ending on that date is on the page (the statements date it differently) - recorded,
#                       and compared at the nearest period within WINDOW days, so a filing that differs is still raised
#   * never deleted: data/fin/manual_values.json keeps every value ever entered - re-entered values under 'previous', a
#     fix taken out of XTRAPP marked removedAt - with what the SEC / Yahoo said and since when. No time stamps that move
#     each run (statusSince is the day the status last changed), so an unchanged history isn't rewritten.
MANUAL_FILE = "manual_values.json"         # under data/fin
MANUAL_TOL = 0.005                          # a manual value and the filing agree within 0.5 %
MANUAL_SCHEMA = "valuatio-manual-values/v1"


def log(*a):
    print("[fin-audit]", *a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def _d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def fmtv(v):
    """A figure in a card: per-share numbers keep their cents, statement lines are whole units."""
    return f"{v:,.2f}" if abs(v) < 1e4 else f"{v:,.0f}"


def old_mapping(yahoo):
    """A books file written before the z220 mapping (it never asked Yahoo for current liabilities, total equity ...)."""
    if not yahoo or yahoo.get("mapping"):
        return False
    return not any("totalCurrentLiabilities" in r or "totalEquity" in r
                   for st in ("balance", "balanceQuarterly") for r in yahoo.get(st) or [] if isinstance(r, dict))


def _pct(a, b):
    m = max(abs(a), abs(b))
    return 0.0 if m == 0 else abs(a - b) / m


# ------------------------------------------------------------------------------------------------- the merge --
def fix_hits(key_stmt, stmt, suf):
    """A fix's statement key is the table's: 'income' (the year) or 'incomeQuarterly' (the quarter) - a year and its 4th
    quarter end on the same date but are different numbers. A balance sheet is one instant: either key fixes both
    tables' row for that date."""
    return key_stmt == stmt + suf or (stmt == "balance" and key_stmt in ("balance", "balanceQuarterly"))


def live_fix(fx):
    """A fix in force: a value or 'not applicable' (a removed fix travels as {del, setAt} so the newer one wins)."""
    return isinstance(fx, dict) and (bool(fx.get("na")) or _num(fx.get("value")))


def has_fix(fixes, stmt, suf, date, field):
    for k, fx in (fixes or {}).items():
        if not live_fix(fx):
            continue
        st, dt, fl = (str(k).split("|") + ["", "", ""])[:3]
        if dt == date and fl == field and fix_hits(st, stmt, suf):
            return True
    return False


def impossible(r):
    """z389: a Yahoo balance row whose total liabilities ARE its total assets, with shareholders' equity beside them (POSCO's
    September quarter 106.1 trillion won each, equity 56.2; First American, California Resources): it filled the line with
    'liabilities and equity'. That figure fills nothing and is compared with nothing (finmerge.js is the same)."""
    a, l, e = r.get("totalAssets"), r.get("totalLiabilities"), r.get("totalStockholdersEquity")
    return _num(a) and _num(l) and _num(e) and a > 0 and abs(a - l) <= 0.0005 * a and abs(e) > 0.02 * a


def merge(yahoo, sec, fixes=None):
    """What the Financials page shows (finmerge.js is the same): SEC rows first, Yahoo filling the fields they lack (and
    the periods they don't have), XTRAPP fixes on top. Yahoo in another currency than the SEC's USD fills nothing.
    -> the books' file shape + per-row _src (field -> concept / 'derived: …' / 'yahoo' / 'fixed'), _chk (field ->
    {yahoo, pct} where both had it and they differ by more than 2 %), _na (field -> why it doesn't apply)."""
    yahoo, sec, fixes = yahoo or None, sec or None, fixes or {}
    yccy = str(((yahoo or {}).get("financialCurrency") or (yahoo or {}).get("currency") or "USD")).upper()
    # z221: the SEC statements are in the company's reporting currency (TSM: TWD) - Yahoo fills only in the same one
    sccy = str(((sec or {}).get("financialCurrency") or (sec or {}).get("currency") or "USD")).upper()
    usd_ok = not sec or yccy == sccy
    out = {"ticker": (sec or yahoo or {}).get("ticker"), "source": "sec+yahoo" if sec and yahoo else "sec" if sec else "yahoo" if yahoo else None,
           "currency": ((sec or {}).get("currency") or "USD") if sec else (yahoo or {}).get("currency"),
           "financialCurrency": sccy if sec else (yahoo or {}).get("financialCurrency"),
           "updated": max(x for x in ((sec or {}).get("updated") or "", (yahoo or {}).get("updated") or "")) or None,
           "unclassified": bool((sec or {}).get("unclassified"))}
    sec_dates = {suf: sorted({r.get("date") for st in ("income", "balance", "cashflow") for r in (sec or {}).get(st + suf) or [] if r.get("date")})
                 for suf in ("", "Quarterly")}
    for stmt, suf in STMTS:
        key = stmt + suf
        S = sorted((sec or {}).get(key) or [], key=lambda r: r.get("date") or "", reverse=True)
        # one currency per company: Yahoo in another currency than the SEC's fills nothing - not even a table the SEC
        # lacks (z221; a TWD quarterly table under a USD annual one read as dollars)
        Y = sorted((yahoo or {}).get(key) or [], key=lambda r: r.get("date") or "", reverse=True) if usd_ok else []
        if stmt == "balance":                              # z389
            Y = [{k: v for k, v in y.items() if k != "totalLiabilities"} if impossible(y) else y for y in Y]
        rows, used = [], set()
        for s in S:
            r = copy.deepcopy(s)
            r["_src"] = dict(s.get("_src") or {})
            for k, v in s.items():
                if k not in META and _num(v) and k not in r["_src"]:
                    r["_src"][k] = "sec"
            sd, best, bi = _d(s.get("date")), None, None
            for i, y in enumerate(Y):
                yd = _d(y.get("date"))
                if i in used or not sd or not yd:
                    continue
                gap = abs((yd - sd).days)
                if gap <= WINDOW and (best is None or gap < best):
                    best, bi = gap, i
            if bi is not None:
                used.add(bi)
                r["_ym"] = Y[bi].get("date")              # z229: Yahoo has this period (the audit's hold-back rule)
                for k, v in Y[bi].items():
                    if k in META or not _num(v):
                        continue
                    if not _num(r.get(k)):
                        r[k] = v
                        r["_src"][k] = "yahoo"
                    elif _pct(r[k], v) > TOL:
                        r.setdefault("_chk", {})[k] = {"yahoo": v, "pct": round(_pct(r[k], v) * 100, 2)}
            rows.append(r)
        have = {r.get("date") for r in rows}
        for i, y in enumerate(Y):
            if i in used:
                continue
            r = copy.deepcopy(y)
            r["_ym"] = y.get("date")
            r["_src"] = {k: "yahoo" for k, v in y.items() if k not in META and _num(v)}
            # the SEC has this period in another statement: use its date, so the page lines the statements up
            yd, near = _d(y.get("date")), None
            for sd in sec_dates[suf]:
                g = abs((_d(sd) - yd).days) if yd and _d(sd) else 999
                if g <= WINDOW and (near is None or g < near[0]) and sd not in have:
                    near = (g, sd)
            if near:
                r["_ydate"], r["date"] = y.get("date"), near[1]
            rows.append(r)
            have.add(r.get("date"))
        # z221: a period with no figures isn't a period (Yahoo's fifth annual column is often all blank)
        rows = [r for r in rows if any(k not in META and _num(v) for k, v in r.items())]
        rows.sort(key=lambda r: r.get("date") or "", reverse=True)
        rows = rows[:CAP[suf]]
        for r in rows:
            for f, fx in fixes.items():
                st, dt, field = (f.split("|") + ["", "", ""])[:3]
                if not fix_hits(st, stmt, suf) or dt != r.get("date") or not field or not isinstance(fx, dict):
                    continue
                if fx.get("na"):
                    r.pop(field, None)
                    r.setdefault("_na", {})[field] = fx.get("note") or "doesn't apply (your review)"
                    r["_src"].pop(field, None)
                elif _num(fx.get("value")):
                    r[field] = fx["value"]
                    r["_src"][field] = "fixed (XTRAPP)"
                    (r.get("_chk") or {}).pop(field, None)
        out[key] = rows
    out["ttm"] = (sec or {}).get("ttm") if (sec or {}).get("ttm") and (out.get("incomeQuarterly") or [{}])[0].get("date") == (sec or {}).get("ttm", {}).get("through") else ttm_of(out)
    b = [r.get("date") for r in (out.get("balance") or [])[:1] + (out.get("balanceQuarterly") or [])[:1] if r.get("date")]
    out["latestBalance"] = max(b) if b else None
    return out


def ttm_of(doc):
    q = doc.get("incomeQuarterly") or []
    if len(q) < 4:
        return None
    w = q[:4]
    a, b = _d(w[0].get("date")), _d(w[3].get("date"))
    if not a or not b or not 250 <= (a - b).days <= 300:
        return None
    out = {"through": w[0]["date"], "quarters": [r["date"] for r in w]}
    for f in ("revenue", "netIncome", "operatingIncome", "grossProfit", "epsdiluted"):
        vals = [r.get(f) for r in w]
        if all(_num(x) for x in vals):
            out[f] = round(sum(vals), 4) if f == "epsdiluted" else sum(vals)
    c = {r.get("date"): r for r in doc.get("cashflowQuarterly") or []}
    for f in ("operatingCashFlow", "capitalExpenditure", "freeCashFlow"):
        vals = [(c.get(r["date"]) or {}).get(f) for r in w]
        if all(_num(x) for x in vals):
            out[f] = sum(vals)
    return out


# ------------------------------------------------------------------------------------------------- the checks --
def is_financial(sic, sector=None, industry=None, unclassified=False):
    """Banks, insurers, brokers, REITs: an unclassified balance sheet (no current assets / liabilities) and no cost of
    revenue - those fields don't apply."""
    try:
        s = int(sic)
        if 6000 <= s <= 6799:
            return True
    except (TypeError, ValueError):
        pass
    if unclassified:
        return True
    t = f"{sector or ''} {industry or ''}".lower()
    return any(w in t for w in ("bank", "insurance", "reit", "capital markets", "credit services", "asset management",
                                "mortgage finance", "financial conglomerates"))


def item(t, kind, sev, label, detail, key, mcap=None, **extra):
    it = {"id": f"fin:{t}:{key}", "type": "dataCheck", "area": "Financials", "kind": kind, "sev": sev, "ticker": t,
          "label": label, "detail": detail, "mcap": mcap}
    it.update({k: v for k, v in extra.items() if v is not None})
    return it


def suggest(field, row):
    """A value a formula gives for a missing field (the human approves it in Review) - or None."""
    g = lambda k: row.get(k) if _num(row.get(k)) else None  # noqa: E731
    if field == "totalLiabilities" and g("totalAssets") is not None and g("totalStockholdersEquity") is not None:
        return g("totalAssets") - g("totalStockholdersEquity"), "total assets - shareholders' equity (ignores minority interest)"
    if field == "costOfRevenue" and g("revenue") is not None and g("grossProfit") is not None:
        return g("revenue") - g("grossProfit"), "revenue - gross profit"
    if field == "totalStockholdersEquity" and g("totalAssets") is not None and g("totalLiabilities") is not None:
        return g("totalAssets") - g("totalLiabilities"), "total assets - total liabilities"
    if field == "epsdiluted" and g("netIncome") is not None and g("weightedAverageShsOutDil"):
        return round(g("netIncome") / g("weightedAverageShsOutDil"), 4), ("net income / diluted average shares (per ordinary share, in the "
                                                                          "statements' currency - an ADR's EPS is this x its ADR ratio)")
    return None


def _never(merged, stmt, f):
    """z229: no row of this statement - year or quarter, either source - has ever carried the line."""
    rows = (merged.get(stmt) or []) + (merged.get(stmt + "Quarterly") or [])
    return len(rows) >= 3 and not any(_num(r.get(f)) and r.get(f) != 0 for r in rows)    # only ever 0 = never (no sales yet)


def _not_reported(merged, sec, stmt, f):
    """z229: the company doesn't present this line (both sources looked, never in any period) -> True."""
    if f not in NEVER_NA or not ((sec or {}).get(stmt) or (sec or {}).get(stmt + "Quarterly")):
        return False
    if f == "costOfRevenue":
        return _never(merged, stmt, f) and _never(merged, stmt, "grossProfit")
    if f in ("totalCurrentAssets", "totalCurrentLiabilities"):
        return _never(merged, stmt, "totalCurrentAssets") and _never(merged, stmt, "totalCurrentLiabilities")
    return _never(merged, stmt, f)


def headline(merged, today):
    """z389: the newest quarter is Yahoo's headline only - revenue, net income or EPS from the press release, no balance sheet, no
    cash flow - while the quarter before it is whole (Lenovo, Cadeler, three Korean listings, every foreign filer after its
    6-K). Those figures exist in no source yet: the quarter before is checked, and this one waits. -> its date | None"""
    q = merged.get("incomeQuarterly") or []
    if len(q) < 2 or not today:
        return None
    r, dt = q[0], _d(q[0].get("date"))
    if not dt or (today - dt).days > HEADLINE or set((r.get("_src") or {}).values()) - {"yahoo"}:
        return None
    core = lambda x: sum(1 for f in ("revenue", "netIncome", "epsdiluted", "operatingIncome", "costOfRevenue", "grossProfit", "incomeBeforeTax") if _num(x.get(f)))      # noqa: E731
    near = lambda st: any(x.get("date") == r.get("date") for x in merged.get(st + "Quarterly") or [])      # noqa: E731
    return r["date"] if core(r) <= 3 and core(q[1]) > 3 and not near("balance") and not near("cashflow") else None


def _na_reason(merged, sec, prof, stmt, r, f):
    """z389: why a missing line isn't on this company's statement at all, from its own figures - or None (then it's a gap)."""
    if f == "costOfRevenue" and r.get("revenue") == 0:
        return "no sales in the period, so no cost of sales"
    rows = lambda st: (merged.get(st) or []) + (merged.get(st + "Quarterly") or [])      # noqa: E731
    if f == "epsdiluted":
        inc = rows("income")
        if len(inc) >= 3 and not any(_num(x.get(k)) for x in inc for k in ("epsdiluted", "eps", "weightedAverageShsOutDil", "weightedAverageShsOut")):
            return "no period reports earnings per share or a share count: the issuer has no common shares (a cooperative, a federal corporation, a fund)"
    if f == "cashAndCashEquivalents" and str(prof.get("sic") or "") == "6770" and _num(r.get("totalAssets")):
        later = [x for x in rows("balance") if (x.get("date") or "") > (r.get("date") or "") and _num(x.get(f))]
        if later or r["totalAssets"] < 5e6:
            return "a blank-check company before it raised its money: the filed balance sheet lists no cash"
    if stmt.startswith(("cashflow", "income")) and any("NetAssetsInLiquidation" in str((x.get("_src") or {}).get("totalStockholdersEquity"))
                                                       and (x.get("date") or "") >= (r.get("date") or "9") for x in rows("balance")):
        return "the company is being wound up: its filing gives net assets in liquidation, and no income or cash flow statement"
    if f == "cashAndCashEquivalents" and r.get("totalAssets") == 0:
        return "the filed balance sheet has no assets"
    if not sec and f in NEVER_NA and len(rows(stmt)) >= 4 and _never(merged, stmt, f):
        return "the only source (Yahoo) gives it in none of the periods it has, and the SEC has no tagged statements to read it from"
    return None


def _why(merged, sec, stmt, r, f, fpi):
    """z389: one sentence for the person who fixes it: why the figure is missing."""
    lab, src = LABEL.get(f, f), set((r.get("_src") or {}).values())
    rows = (merged.get(stmt) or []) + (merged.get(stmt + "Quarterly") or [])
    if src <= {"yahoo"}:
        return (f"The SEC has no quarterly statements of a foreign filer (6-K, not tagged), and Yahoo gives no {lab} for this period." if fpi else
                f"Yahoo is the only source of this period and gives no {lab}." if not sec else
                f"The SEC's data has no report for this period, and Yahoo gives no {lab}.")
    if any((x.get("_src") or {}).get(f) not in (None, "yahoo") for x in rows):
        return f"The filing for this period gives no {lab} under a standard name, though the company's other filings do."
    return f"The company's filings give no {lab} under a standard name in any period" + (
        "; the older ones shown are Yahoo's." if any(_num(x.get(f)) for x in rows) else ".")


def explained(merged, stmt, suf, r, f, v, y):
    """z389: a SEC / Yahoo difference that isn't a wrong reading, proved from the figures on the page - what each of the two
    counts. -> the reason, or None (then it goes to Review)."""
    near = lambda a, b: abs(a - b) <= 0.01 * max(abs(a), abs(b), 1)      # noqa: E731
    tq = r.get("temporaryEquity") if _num(r.get("temporaryEquity")) else 0
    if f == "totalStockholdersEquity":
        if y == 0:
            return "Yahoo has 0"
        te = r.get("totalEquity") if _num(r.get("totalEquity")) else None
        if tq and (near(v + tq, y) or te is not None and near(te + tq, y)):
            return f"Yahoo counts the {fmtv(tq)} of redeemable shares as shareholders' equity; the filing puts them between liabilities and equity"
        if te is not None and not near(te, v) and near(te, y):
            return "Yahoo's figure includes the noncontrolling owners' part"
    if f == "totalLiabilities" and tq and near(v + tq, y):
        return f"Yahoo counts the {fmtv(tq)} of redeemable shares as a liability; the filing puts them between liabilities and equity"
    if suf and stmt in ("income", "cashflow"):
        run = 0.0
        for i, x in enumerate((merged.get(stmt + suf) or [])[:4]):
            if x.get("calendarYear") != r.get("calendarYear") or not _num(x.get(f)):
                break
            run += x[f]
            if i and near(run, y):
                return f"Yahoo's quarter is the year to date ({i + 1} quarters added up)"
        if near(-v, y):
            return "Yahoo has it with the opposite sign"
    return None


def _hold(merged, sec, stmt, suf, r, f, today):
    """z229: -> 'sec' / 'books' when a pipeline will fill this gap by itself, else None."""
    if not sec or not today:
        return None
    lat = (sec.get("latest") or {})
    dt = _d(r.get("date"))
    if not dt:
        return None
    has_q = bool(sec.get("incomeQuarterly") or sec.get("balanceQuarterly") or sec.get("cashflowQuarterly"))
    if suf:
        newest = lat.get("balance") if stmt == "balance" else lat.get("quarter")
        files_it = has_q
        days = DEADLINE["quarter"]
    else:
        newest = lat.get("annual")
        files_it = bool(sec.get("income") or sec.get("balance"))
        days = DEADLINE["foreign"] if (sec.get("taxonomy") == "ifrs-full" or not has_q) else DEADLINE["annual"]
    nd = _d(newest)
    if files_it and nd and dt > nd and (today - dt).days <= days:
        return "sec"                                   # the filing for this period isn't due yet - the SEC run reads it
    # the SEC's newest period, which the books' Yahoo file doesn't have yet, for a line Yahoo gave before
    rows = merged.get(stmt + suf) or []
    filed = _d(lat.get("filed"))
    if r.get("_ym") is None and filed and (today - filed).days <= 14 and any((x.get("_src") or {}).get(f) == "yahoo" for x in rows[1:]):
        return "books"
    return None


def audit_ticker(t, merged, sec, secdoc, master_row, fixes, resolved, ymap_old=False, today=None, fx=None):
    """-> (line for audit.tickers, [review items]). z229: today (a date) turns on the filing-deadline hold-back.
    z233: fx ({currency: dollars per unit}, fx_rates) puts every card's mcap in dollars."""
    fixes = fixes or {}
    resolved = resolved or {}
    prof = (secdoc or {}).get("profile") or {}
    mrow = master_row or {}
    fin = is_financial(prof.get("sic"), mrow.get("sector"), mrow.get("industry"), merged.get("unclassified"))
    mcap = usd_mcap(mrow, fx if fx is not None else {"USD": 1.0})
    items, line = [], {"src": merged.get("source"), "l": merged.get("latestBalance")}
    name = str(mrow.get("name") or (secdoc or {}).get("secName") or t)      # z389: in full
    if not merged.get("source"):
        line["s"] = "none"
        items.append(item(t, "missing", "error", f"{t}: no financial statements at all",
                          f"{name}: no SEC statements (data/fin) and no Yahoo file (data/financials) in any book - the Financials page is empty.",
                          "none", mcap))
        return line, items
    missing, na = [], set()
    naw = {}                                              # z389: a line that isn't on the statement -> why
    hl = headline(merged, today)
    if hl:
        line["hl"] = hl
    for stmt, fields in NEED.items():
        for suf in ("", "Quarterly"):
            rows = merged.get(stmt + suf) or []
            if suf and hl and rows and rows[0].get("date") == hl:
                rows = rows[1:]                           # z389: the newest whole quarter; the headline one waits (held)
            if not rows:
                continue
            r = rows[0]
            for f in fields:
                if f in FIN_NA and fin:
                    continue
                if _num(r.get(f)) or f in (r.get("_na") or {}):
                    continue
                if has_fix(fixes, stmt, suf, r.get("date"), f):
                    continue
                if f == "costOfRevenue" and _num(r.get("grossProfit")):
                    continue                              # gross profit carries the same information
                if _not_reported(merged, sec, stmt, f):
                    na.add(f)                             # z229: the company doesn't present this line
                    naw.setdefault(f, "neither the filings nor Yahoo give it in any period: not a line of this company's statements")
                    continue
                why = _na_reason(merged, sec, prof, stmt, r, f)
                if why:
                    na.add(f)
                    naw.setdefault(f, why)
                    continue
                missing.append((stmt, suf, r.get("date"), f, r))
    seen = set()
    fpi = bool(sec and (sec.get("income") or sec.get("balance")) and not (sec.get("incomeQuarterly") or sec.get("balanceQuarterly")))
    for stmt, suf, dt, f, r in missing:
        key = stmt if stmt == "balance" else stmt + suf          # one balance instant; a year and a quarter are two flows
        if (key, dt, f) in seen:
            continue
        seen.add((key, dt, f))
        sug = suggest(f, r)
        sev = "error" if f in ("totalAssets", "totalStockholdersEquity", "revenue", "netIncome", "totalCurrentLiabilities", "totalLiabilities") else "watch"
        why = ""                                          # z389: _why() below says it in every other case
        if suf and fpi:
            sev = "watch"                                 # z229: a foreign filer's quarter - Yahoo's only (6-K, no XBRL)
            why = " A foreign filer: the SEC has no quarterly statements (6-K), so the quarter is Yahoo's" + (
                " - its newest quarter is incomplete." if any(_num(x.get(f)) for x in (merged.get(stmt + suf) or [])[1:]) else ".")
        wait = "books" if ymap_old and (f in Z220_FIELDS or f == "epsdiluted") else _hold(merged, sec, stmt, suf, r, f, today)
        why = why or " " + _why(merged, sec, stmt, r, f, fpi)
        items.append(item(t, "missing", sev, f"{t}: {LABEL.get(f, f)} missing ({'quarter' if suf else 'year'} ending {dt})",
                          f"{name}: no source has {LABEL.get(f, f)} for the {stmt} {'quarter' if suf else 'year'} ending {dt} "
                          f"(shown from {merged.get('source')}).{why} " + (f"Suggested {fmtv(sug[0])} = {sug[1]}." if sug else
                          "Enter it from the filing, or mark it not applicable."),
                          f"missing:{stmt + suf}:{dt}:{f}", mcap, stmt=stmt + suf, period=dt, field=f,
                          wait=wait, why=why.strip(), suggested={"value": sug[0], "how": sug[1]} if sug else None))
    line["m"] = sorted({f for _, _, _, f, _ in missing})
    if na:
        line["na"], line["naw"] = sorted(na), {f: naw[f] for f in sorted(naw)}
    # stale: the SEC has a newer period than the page shows
    sec_latest = ((sec or {}).get("latest") or {}).get("balance") or ((secdoc or {}).get("periodic") or {}).get("period") or facts_latest(secdoc)
    shown = merged.get("latestBalance")
    if sec_latest and shown and _d(sec_latest) and _d(shown) and (_d(sec_latest) - _d(shown)).days > WINDOW:
        filed = ((secdoc or {}).get("periodic") or {}).get("filed") or ((sec or {}).get("latest") or {}).get("filed")
        line["st"] = [shown, sec_latest]
        items.append(item(t, "stale", "stale", f"{t}: the statements end {shown}; the SEC has the period to {sec_latest}",
                          f"{name}: the Financials page's newest balance sheet is {shown}; the 10-Q / 10-K for {sec_latest} "
                          f"was filed{(' ' + filed) if filed else ''}. " + ("Its SEC statements are read on the next SEC run (a company with a new "
                          "filing is read in the run it's seen)." if not sec else "The SEC file is older than the filing - re-read it."),
                          f"stale:{sec_latest}", mcap, shown=shown, filedPeriod=sec_latest))
    # disagreements on the newest matched periods
    dis = []
    for stmt, suf in STMTS:
        rows = merged.get(stmt + suf) or []
        if not rows:
            continue
        r = rows[0]
        for f, c in (r.get("_chk") or {}).items():
            if f not in COMPARE or c.get("pct", 0) <= REVIEW_TOL * 100:
                continue
            if fin and f in ("revenue", "totalCurrentAssets", "cashAndCashEquivalents"):
                continue                                   # banks' revenue / cash definitions differ (net vs gross; due from banks vs central-bank deposits)
            why = explained(merged, stmt, suf, r, f, r.get(f), c["yahoo"])      # z389: proved from the figures: no wrong reading
            if why:
                line.setdefault("x", []).append({"stmt": stmt + suf, "period": r.get("date"), "field": f, "sec": r.get(f), "yahoo": c["yahoo"], "why": why})
                continue
            dis.append((stmt, suf, r.get("date"), f, r.get(f), c))
    dseen = set()
    for stmt, suf, dt, f, v, c in dis:
        if (dt, f) in dseen:
            continue
        dseen.add((dt, f))
        src = ((merged.get(stmt + suf) or [{}])[0].get("_src") or {}).get(f, "sec")
        items.append(item(t, "disagree", "watch", f"{t}: {LABEL.get(f, f)} - SEC {v:,.0f} vs Yahoo {c['yahoo']:,.0f} ({c['pct']:.1f} % apart)",
                          f"{name}, {stmt} {'quarter' if suf else 'year'} ending {dt}: the page shows the SEC's figure ({src}). "
                          "Keep it, or enter the right one.", f"disagree:{stmt}:{dt}:{f}", mcap, stmt=stmt, period=dt, field=f,
                          values={"sec": v, "yahoo": c["yahoo"]}))
    line["d"] = len(dseen)
    # the balance sheet adds up
    bal = (merged.get("balanceQuarterly") or merged.get("balance") or [None])[0] or {}
    A, L, E, TE = bal.get("totalAssets"), bal.get("totalLiabilities"), bal.get("totalStockholdersEquity"), bal.get("totalEquity")
    TQ = bal.get("temporaryEquity") if _num(bal.get("temporaryEquity")) else 0.0     # z229: mezzanine equity (SPGI, THC, HEI)
    LSE = bal.get("totalLiabilitiesAndStockholdersEquity")
    if _num(A) and _num(LSE) and A > 0 and abs(A - LSE) / A > 0.02:
        items.append(item(t, "identity", "error", f"{t}: assets {A:,.0f} vs the filing's total liabilities and equity {LSE:,.0f} ({bal.get('date')})",
                          f"{name}: the filing's own two totals differ - one of them is from another period.", f"identity3:{bal.get('date')}",
                          mcap, period=bal.get("date")))
    if _num(A) and _num(L) and (_num(TE) or _num(E)) and A > 0:
        # with total equity (incl. minority interest - the SEC's) the sheet must balance; Yahoo's equity excludes minority
        # interest (Blackstone, Brookfield: 20 %+ of assets), so without it only a gross gap is raised. z229: temporary
        # equity sits between the two; any equity figure the filing gives that balances the sheet counts
        eq = TE if _num(TE) else E
        cands = [x for x in (TE, E, (E or 0) + (bal.get("minorityInterest") or 0) if _num(E) else None) if _num(x)]
        gap = min(abs(A - (L + c + TQ)) / A for c in cands)
        lim, err = (0.02, 0.05) if _num(TE) else (0.40, 0.40)
        if gap > lim:
            items.append(item(t, "identity", "error" if gap > err else "watch",
                              f"{t}: assets {A:,.0f} vs liabilities + equity {L + eq:,.0f} ({gap * 100:.1f} % apart, {bal.get('date')})",
                              f"{name}: the balance sheet for {bal.get('date')} doesn't add up "
                              + ("(total equity includes minority interest" + (f" and temporary equity {TQ:,.0f} counted" if TQ else "") + " - a field is wrong)" if _num(TE) else "(no minority-interest figure; this gap is beyond what it explains)")
                              + f" - sources: {', '.join(sorted(set((bal.get('_src') or {}).get(k, '?') for k in ('totalAssets', 'totalLiabilities', 'totalStockholdersEquity'))))}.",
                              f"identity:{bal.get('date')}", mcap, period=bal.get("date"),
                              wait="books" if ymap_old and not _num(TE) else None))
    CA, CL = bal.get("totalCurrentAssets"), bal.get("totalCurrentLiabilities")
    if _num(CA) and _num(A) and CA > A * 1.001:
        items.append(item(t, "identity", "error", f"{t}: current assets {CA:,.0f} above total assets {A:,.0f} ({bal.get('date')})",
                          f"{name}: impossible - one of the two is wrong.", f"identity2:{bal.get('date')}", mcap, period=bal.get("date")))
    # our current ratio vs Yahoo's own
    yr = _f(mrow.get("currentRatio"))
    if _num(CA) and _num(CL) and CL > 0 and yr and not fin:          # z229: a bank / insurer / REIT has no current ratio
        ours = CA / CL
        bq = merged.get("balanceQuarterly") or []
        prev = (bq[1] if len(bq) > 1 else {}) if bq and bq[0].get("date") == bal.get("date") else {}
        pca, pcl = prev.get("totalCurrentAssets"), prev.get("totalCurrentLiabilities")
        lag = bool(_num(pca) and _num(pcl) and pcl > 0 and _pct(pca / pcl, yr) <= 0.03)   # z229: Yahoo's is last quarter's
        if _pct(ours, yr) > 0.10 and not lag and (merged.get("balanceQuarterly") or [{}])[0].get("date") == bal.get("date"):
            items.append(item(t, "ratio", "watch", f"{t}: current ratio {ours:.2f} (statements, {bal.get('date')}) vs Yahoo's {yr:.2f}",
                              f"{name}: a difference this size usually means different periods or a field picked differently.",
                              f"ratio:{bal.get('date')}", mcap, values={"ours": round(ours, 3), "yahoo": yr}))
    where = report_link(sec, secdoc)
    for x in items:                                       # z389: the company in full, and the filing to enter a figure from
        x["name"] = name
        if where:
            x["filing"] = where
    open_items = [x for x in items if x["id"] not in resolved]
    for x in open_items:
        if x.get("suf") == "annual":
            x["suf"] = ""
    line["s"] = ("stale" if line.get("st") else "gaps" if line.get("m") else "check" if open_items else "ok")
    line["n"] = len(open_items)
    return line, open_items


def report_link(sec, secdoc):
    """z389: {form, filed, period, url} of the newest 10-Q / 10-K on file, or the company's list of filings at the SEC."""
    p = (secdoc or {}).get("periodic") or {}
    if p.get("url"):
        return {"form": p.get("formFiled") or p.get("form"), "filed": p.get("filed"), "period": p.get("period"), "url": p["url"]}
    cik = (secdoc or {}).get("cik") or (sec or {}).get("cik")
    return {"url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={int(cik):010d}"} if cik else None


def facts_latest(secdoc):
    """The newest period end in the SEC facts we already hold (data/sec/<T>.json) - before the statements exist."""
    ends = []
    for k in ("equity", "cash", "revenue", "netIncome"):
        f = ((secdoc or {}).get("facts") or {}).get(k) or {}
        for b in ("quarterly", "annual"):
            for r in f.get(b) or []:
                if r.get("end") and not r.get("derived"):
                    ends.append(r["end"])
    return max(ends) if ends else None


def _f(v):
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------- the run --
DEBT_NAME = re.compile(r"\d+(\.\d+)?\s*%|\bnotes?\b|debentures?|\bbonds?\b|\bBD\b|\bNT\b|\bDB\b|\btrust\b|preferred|"
                       r"\bseries\b|ZONES|PARRS|CAP SECS|1ST MTG|JR SUB|\bsub(ordinated)?\b|fixed[- ]rate|certificates", re.I)


def listed_debt(row, has_statements):
    """Exchange-traded notes, debentures, trust preferreds (DTE 'JR SUB DB', TVA 'PARRS', Saratoga '8.00% notes'): no
    sector, no industry, a debt-like name, no statements - the issuer's statements are the ones that apply."""
    if has_statements or (row.get("sector") or row.get("industry")):
        return False
    return bool(DEBT_NAME.search(str(row.get("name") or ""))) or not row.get("marketcap")


def universe(books_dir):
    """{ticker: master row} for every equity in the books (ETFs / funds aside), plus {ticker: book}."""
    rows, where = {}, {}
    for b in BOOKS:
        m = _read(Path(books_dir) / b / "data" / "master.json")
        lst = m if isinstance(m, list) else ((m or {}).get("rows") or [])
        for r in lst:
            t = str(r.get("ticker") or "").upper()
            if not t or str(r.get("asset_class")) != "Equity":
                continue
            if str(r.get("isetf")).lower() == "true" or str(r.get("isfund")).lower() == "true":
                continue
            rows.setdefault(t, r)
            where.setdefault(t, b)
    return rows, where


MINOR_UNITS = {"GBp", "GBX", "ZAc", "ZAC", "ILA", "USX"}      # z233: Yahoo quotes in pence / cents / agorot


def fx_rates(books_dir):
    """z233: {currency: dollars per unit} from the books' FX pairs - EURUSD=X is dollars per euro; USDJPY=X and Yahoo's
    short form KRW=X are units per dollar. The first book that prices a pair wins."""
    out = {"USD": 1.0}
    for b in BOOKS:
        m = _read(Path(books_dir) / b / "data" / "master.json")
        for r in (m if isinstance(m, list) else ((m or {}).get("rows") or [])):
            t = str((r or {}).get("ticker") or "").upper()
            px = _f(r.get("price")) or _f(r.get("close"))
            if not t.endswith("=X") or not px or px <= 0:
                continue
            pair = t[:-2]
            if len(pair) == 6 and pair[3:] == "USD":
                out.setdefault(pair[:3], px)
            elif len(pair) == 6 and pair[:3] == "USD":
                out.setdefault(pair[3:], 1 / px)
            elif len(pair) == 3 and pair.isalpha():
                out.setdefault(pair, 1 / px)
    return out


def usd_mcap(row, fx):
    """z233: a master row's market cap in dollars, or None - its currency has no FX pair in the books, or it is a minor
    unit (GBp pence, ZAc cents: which unit Yahoo's market cap is in isn't certain). Never a made-up rate."""
    v = _f((row or {}).get("marketcap"))
    if v is None:
        return None
    c = str((row or {}).get("currency") or "USD").strip() or "USD"
    if c in MINOR_UNITS:
        return None
    rate = (fx or {}).get(c.upper())
    return v * rate if rate else None


def load_xtrapp(offline=False):
    if offline:
        return {}
    try:
        import human_corrections as hc
        xt = hc.load_xtrapp()
    except Exception as e:                                # noqa: BLE001
        xt = None
        log(f"{type(e).__name__}: {e}")
    if xt is None:                                        # z389: not read is not empty: his values stay as they stand
        log("::warning::XTRAPP not read - fixes and review decisions not applied this run, the manual values' history not touched")
        return {"_unread": True}
    return xt


SEVR = {"error": 0, "stale": 1, "watch": 2}


def cards(t, its, mcap, resolved):
    """One ticker's findings -> Review cards: the missing fields together (one card, each field listed with its period
    and any suggested value), every other finding its own card. The grouped card's id carries the set of fields, so a
    new gap raises a new card; a card you resolved (XTRAPP reviewResolved) stays down."""
    out, miss = [], [x for x in its if x["kind"] == "missing" and x.get("field")]
    for x in its:
        if x not in miss:
            out.append(x)
    if miss:
        keys = sorted(f"{x['stmt']}|{x['period']}|{x['field']}" for x in miss)
        names = []
        for x in miss:
            n = LABEL.get(x["field"], x["field"])
            if n not in names:
                names.append(n)
        sev = min((x["sev"] for x in miss), key=lambda v: SEVR.get(v, 3))
        out.append({"id": f"fin:{t}:missing:" + hashlib.sha1(",".join(keys).encode()).hexdigest()[:12], "type": "dataCheck",
                    "area": "Financials", "kind": "missing", "sev": sev, "ticker": t, "mcap": mcap, "name": miss[0].get("name") or t,
                    **({"filing": miss[0]["filing"]} if miss[0].get("filing") else {}),
                    "label": f"{t}: {len(keys)} financial field{'s' if len(keys) != 1 else ''} missing - {', '.join(names)}",
                    "detail": " · ".join(f"{LABEL.get(x['field'], x['field'])} ({x['stmt'].replace('Quarterly', '')} "
                                         f"{'quarter' if x['stmt'].endswith('Quarterly') else 'year'} ending {x['period']})" + (f" - suggested {fmtv(x['suggested']['value'])} = {x['suggested']['how']}" if x.get("suggested") else "")
                                         for x in miss) + ". " + " ".join(dict.fromkeys(x["why"] for x in miss if x.get("why")))
                              + " Enter them from the filing, or mark them not applicable.",
                    "fields": [{"stmt": x["stmt"], "period": x["period"], "field": x["field"], "label": LABEL.get(x["field"], x["field"]),
                                **({"why": x["why"]} if x.get("why") else {}),
                                **({"suggested": x["suggested"]} if x.get("suggested") else {})} for x in miss]})
    return [c for c in out if c["id"] not in resolved]


def _near_row(rows, date, window=WINDOW):
    """The row dated `date`, else the nearest within `window` days -> (row, exact) or (None, False)."""
    d0, best = _d(date), None
    for r in rows or []:
        if r.get("date") == date:
            return r, True
        dd = _d(r.get("date"))
        if d0 and dd and abs((dd - d0).days) <= window and (best is None or abs((dd - d0).days) < best[0]):
            best = (abs((dd - d0).days), r)
    return (best[1], False) if best else (None, False)


def _tables(doc, st):
    """The rows a fix key's statement reads: 'balance' / 'balanceQuarterly' are one instant - either table."""
    if st.startswith("balance"):
        return list((doc or {}).get("balance") or []) + list((doc or {}).get("balanceQuarterly") or [])
    return list((doc or {}).get(st) or [])


def manual_check(t, fixes, sec, yahoo, merged, today, mcap=None):
    """z266: every value this ticker has in XTRAPP finFixes -> ({'<T>|<key>': record}, [Review cards]). Never raises."""
    recs, out = {}, []
    for key, fx in sorted((fixes or {}).items()):
        if not isinstance(fx, dict) or fx.get("na") or not _num(fx.get("value")):
            continue
        st, dt, field = (str(key).split("|") + ["", "", ""])[:3]
        if not st or not dt or not field:
            continue
        v = fx["value"]
        shown, exact = _near_row(_tables(merged, st), dt, 0)
        srow, sexact = _near_row(_tables(sec, st), dt)
        yrow, _ = _near_row(_tables(yahoo, st), dt)
        sv = srow.get(field) if srow is not None and _num(srow.get(field)) else None
        yv = yrow.get(field) if yrow is not None and _num(yrow.get(field)) else None
        rec = {"ticker": t, "stmt": st, "period": dt, "field": field, "value": v, "note": fx.get("note"), "enteredAt": fx.get("setAt"),
               "sec": sv, "secPeriod": (srow or {}).get("date") if sv is not None else None,
               "secSource": ((srow or {}).get("_src") or {}).get(field) if sv is not None else None, "yahoo": yv,
               "yahooDiffers": bool(yv is not None and _pct(v, yv) > TOL)}
        if sv is None:
            rec["status"] = "SEC has none"
        elif _pct(v, sv) <= MANUAL_TOL:
            rec["status"] = "matches SEC"
        else:
            rec["status"] = "differs from SEC"
        if shown is None:
            rec["notShown"] = True                     # the statements date this period differently - the fix shows nowhere
        newer = sorted((r.get("date"), r.get("_src", {}).get(field)) for r in _tables(merged, st)
                       if r.get("date") and r["date"] > dt and _d(r["date"]) and _d(dt) and (_d(r["date"]) - _d(dt)).days > WINDOW
                       and _num(r.get(field)))
        if newer:
            src = str(newer[0][1] or "")
            rec["expiredBy"] = {"period": newer[0][0], "source": "Yahoo" if src == "yahoo" else "your fix" if src.startswith("fixed")
                                else "SEC"}
        recs[f"{t}|{key}"] = rec
        if rec["status"] == "differs from SEC":
            per = "quarter" if st.endswith("Quarterly") else "year"
            lab = LABEL.get(field, field)
            gap = round(_pct(v, sv) * 100, 2)
            h = hashlib.sha1(f"{key}|{v}|{sv}".encode()).hexdigest()[:12]
            out.append(item(t, "manual", "watch",
                            f"{t}: your {lab} ({st.replace('Quarterly', '')} {per} ending {dt}) {fmtv(v)} differs from the SEC filing "
                            f"{fmtv(sv)} ({gap}% apart)",
                            f"You entered {fmtv(v)} on {str(fx.get('setAt') or '?')[:10]}" + (f" ({fx['note']})" if fx.get("note") else "")
                            + f". The SEC filing (as filed, period ending {rec['secPeriod']}) says {fmtv(sv)}"
                            + (f"; Yahoo {fmtv(yv)}" if yv is not None else "") + ". The page keeps your value until you decide: keep "
                            "yours, or use the SEC's. Either way your value stays in the history (data/fin/manual_values.json).",
                            f"manual:{h}", mcap, fixKey=key, stmt=st, period=dt, field=field,
                            values={"manual": v, "sec": sv, "yahoo": yv}))
    return recs, out


def manual_history(old, recs, fixes_all, audited, today):
    """z266: the history of every manual value - never deleted. old: the file as it was; recs: this run's records;
    fixes_all: XTRAPP finFixes (a value no longer live there is marked removedAt); audited: the tickers checked this run."""
    vals = {k: dict(v) for k, v in ((old or {}).get("values") or {}).items() if isinstance(v, dict)}
    day = today.isoformat() if hasattr(today, "isoformat") else str(today)[:10]
    for k, r in recs.items():
        prev = vals.get(k) or {}
        r = dict(r)
        r["firstSeen"] = prev.get("firstSeen") or day
        r["previous"] = list(prev.get("previous") or [])
        if prev and prev.get("value") != r["value"]:          # re-entered: the old value stays in the history
            r["previous"].append({"value": prev.get("value"), "enteredAt": prev.get("enteredAt"), "until": r.get("enteredAt"),
                                  "status": prev.get("status")})
        if not r["previous"]:
            r.pop("previous")
        same = prev and prev.get("status") == r["status"] and prev.get("value") == r["value"] and not prev.get("removedAt")
        r["statusSince"] = prev.get("statusSince") if same else day
        if r.get("expiredBy"):
            r["expiredAt"] = prev.get("expiredAt") or day
        if r["status"] == "matches SEC":
            r["confirmedAt"] = prev.get("confirmedAt") or day
        vals[k] = r
    for k, v in vals.items():                                  # taken out of XTRAPP (deleted, or 'use the SEC's'): kept
        t, key = k.split("|", 1)
        fx = ((fixes_all or {}).get(t) or {}).get(key)
        live = isinstance(fx, dict) and not fx.get("na") and _num(fx.get("value"))
        if k not in recs and not live and not v.get("removedAt") and (t in audited or not (fixes_all or {}).get(t)):
            v["removedAt"] = day
    c = {"values": len(vals), "inForce": sum(1 for v in vals.values() if not v.get("removedAt")),
         "matchesSec": sum(1 for v in vals.values() if not v.get("removedAt") and v.get("status") == "matches SEC"),
         "differsSec": sum(1 for v in vals.values() if not v.get("removedAt") and v.get("status") == "differs from SEC"),
         "secNone": sum(1 for v in vals.values() if not v.get("removedAt") and v.get("status") == "SEC has none"),
         "yahooDiffers": sum(1 for v in vals.values() if not v.get("removedAt") and v.get("yahooDiffers")),
         "expired": sum(1 for v in vals.values() if v.get("expiredAt")), "notShown": sum(1 for v in vals.values() if not v.get("removedAt") and v.get("notShown")),
         "removed": sum(1 for v in vals.values() if v.get("removedAt"))}
    return {"_schema": MANUAL_SCHEMA, "counts": c, "values": dict(sorted(vals.items())),
            "note": "Every financial statement value entered by hand in Review (XTRAPP finFixes), kept forever (§1r entry 45, z266). "
                    "A value covers its one period; expiredAt: the day a newer period of that line was on the page. status: the "
                    "SEC filing first (matches / differs / has none), Yahoo a back-check only (yahooDiffers). A value that differs "
                    "from the SEC's is in Review until you keep it or use the SEC's; removedAt: the day it left XTRAPP."}


def run(books_dir, data_dir=DATA, xt=None, now=None):
    xt = xt or {}
    fixes_all = xt.get("finFixes") or {}
    resolved = review_state.live(xt)                        # z385: without what was put back in Review
    rows, where = universe(books_dir)
    fx = fx_rates(books_dir)                                # z233: dollars per unit, from the books' FX pairs
    lines, items = {}, []
    held_out, explain = [], []                              # z389: what waits for a source, and the differences that are no fault
    bulk = _read(Path(data_dir) / "fin" / "_bulk.json")      # z221: the nightly bulk build has run (sec_bulk.py)
    counts = {"equities": len(rows), "withSec": 0, "withYahoo": 0, "none": 0, "ok": 0, "gaps": 0, "stale": 0, "check": 0,
              "items": 0, "resolved": 0, "fixed": sum(1 for v in fixes_all.values() if isinstance(v, dict) for fx in v.values() if live_fix(fx)), "listedDebt": 0, "heldBack": 0, "pendingBooks": 0,
              "pendingFiling": 0, "headline": 0, "explained": 0, "notReported": 0, "notReportedCompanies": 0, "noFx": {}}
    today = _d(now) if now else datetime.now(timezone.utc).date()
    pending = 0
    manual, audited = {}, set()                            # z266
    # z229: one issuer, one set of cards - a debt-named ticker sharing a CIK with the issuer's stock (or, when every
    # ticker of the CIK is debt-named, with the first of them) is a listed note / preferred
    by_cik = {}
    for t in sorted(rows):
        c = (_read(Path(data_dir) / "fin" / f"{t}.json") or {}).get("cik")
        if c:
            by_cik.setdefault(c, []).append(t)
    note_of = set()
    for c, ts in by_cik.items():
        if len(ts) < 2:
            continue
        debt = [t for t in ts if DEBT_NAME.search(str(rows[t].get("name") or ""))]
        keep = [t for t in ts if t not in debt] or debt[:1]
        note_of.update(t for t in debt if t not in keep)
    for t in sorted(rows):
        y = None
        for b in ([where.get(t)] + [x for x in BOOKS if x != where.get(t)]):
            y = _read(Path(books_dir) / b / "data" / "financials" / f"{t}.json")
            if y:
                break
        sec = _read(Path(data_dir) / "fin" / f"{t}.json")
        secdoc = _read(Path(data_dir) / "sec" / f"{t}.json")
        if listed_debt(rows[t], bool(y or sec)) or t in note_of:
            counts["listedDebt"] += 1                       # a listed note / preferred: the issuer's statements apply
            lines[t] = {"s": "debt"}
            continue
        counts["withSec"] += bool(sec)
        counts["withYahoo"] += bool(y)
        m = merge(y, sec, fixes_all.get(t))
        line, its = audit_ticker(t, m, sec, secdoc, rows[t], fixes_all.get(t), resolved, ymap_old=old_mapping(y), today=today, fx=fx)
        nm = str(rows[t].get("name") or (secdoc or {}).get("secName") or t)
        is_fin = is_financial(((secdoc or {}).get("profile") or {}).get("sic"), rows[t].get("sector"), rows[t].get("industry"), m.get("unclassified"))

        def hold(why, xs, t=t, nm=nm):
            held_out.append({"ticker": t, "name": nm, "wait": why, "fields": [
                {"stmt": x.get("stmt"), "period": x.get("period") or x.get("filedPeriod"), "field": x.get("field") or x["kind"],
                 "label": LABEL.get(x.get("field"), x.get("field") or x["label"])} for x in xs]})
        if fixes_all.get(t):                               # z266: your manual values, rechecked (SEC first)
            try:
                mrec, mcards = manual_check(t, fixes_all.get(t), sec, y, m, today, usd_mcap(rows[t], fx))
                manual.update(mrec)
                its = its + mcards
                audited.add(t)
            except Exception as e:                         # noqa: BLE001 - never stops the audit
                log(f"{t}: manual values not checked: {type(e).__name__}: {e}")
        if line.get("na"):
            counts["notReported"] += len(line["na"])       # z229: lines the company doesn't present - not a gap
            counts["notReportedCompanies"] += 1
        for why, ck in (("books", "pendingBooks"), ("sec", "pendingFiling")):
            held = [x for x in its if x.get("wait") == why]
            if held:
                counts[ck] += 1                            # books: the weekly financials refresh; sec: the filing isn't due yet
                counts["heldBack"] += len(held)
                line["w"] = why
                its = [x for x in its if x.get("wait") != why]
                hold(why, held)
        if line.get("hl"):                                 # z389: the newest quarter is a headline - its other lines exist nowhere yet
            counts["headline"] += 1
            held_out.append({"ticker": t, "name": nm, "wait": "headline", "period": line["hl"], "fields": [
                {"stmt": st + "Quarterly", "period": line["hl"], "field": f, "label": LABEL.get(f, f)} for st, fs in NEED.items() for f in fs
                if not (is_fin and f in FIN_NA) and not any(x.get("date") == line["hl"] and _num(x.get(f)) for x in m.get(st + "Quarterly") or [])]})
        for x in line.pop("x", None) or []:
            counts["explained"] += 1
            explain.append(dict(x, ticker=t, name=nm))
        # a company the SEC has statements for that aren't built yet: facts / a 10-Q read, or (z221) any filer with a CIK
        # until the nightly bulk build has run once - after that, no data/fin means the SEC has none (its gaps are real)
        waiting = not sec and bool(secdoc and (secdoc.get("facts") or secdoc.get("periodic") or (secdoc.get("cik") and not bulk)))
        if waiting:
            pending += 1                                   # a US filer whose statements the SEC run hasn't built yet
            line["p"] = 1
            held = [x for x in its if x["kind"] in ("missing", "stale")]
            counts["heldBack"] += len(held)                # the SEC run fills these itself - not a human's job
            if held:
                hold("secRun", held)
            its = [x for x in its if x not in held]
        counts[line["s"]] = counts.get(line["s"], 0) + 1
        lines[t] = line
        usd = usd_mcap(rows[t], fx)
        if usd is None and _f(rows[t].get("marketcap")) is not None:
            ccy = str(rows[t].get("currency") or "?")
            counts["noFx"][ccy] = counts["noFx"].get(ccy, 0) + 1   # z233: no dollar figure - ranked after its severity's rest
        items += cards(t, its, usd, resolved)
    counts["resolved"] = sum(1 for k in resolved if str(k).startswith("fin:"))
    counts["pendingSec"] = pending
    items.sort(key=lambda x: (SEVR.get(x["sev"], 3), -(x.get("mcap") or 0), x["id"]))
    counts["items"] = len(items)
    was = _read(Path(data_dir) / "fin" / MANUAL_FILE)
    if xt.get("_unread"):                                   # z389: the nightly build had no key on 12-30 and marked all 9 of his values removed
        hist, counts["xtrappUnread"], counts["manual"] = None, True, (was or {}).get("counts") or {}
    else:
        hist = manual_history(was, manual, fixes_all, audited, today)   # z266
        counts["manual"] = hist["counts"]
    by_kind = {}
    for x in items:
        by_kind[x["kind"]] = by_kind.get(x["kind"], 0) + 1
    return {"build": BUILD, "asOf": (now or now_iso()), "counts": counts, "byKind": by_kind, "tickers": lines,
            "items": items, "held": held_out, "explained": explain, "_manual": hist,
            "note": "The Financials page shows the SEC statements as filed (data/fin) first, the books' Yahoo files in the gaps, "
                    "your XTRAPP fixes on top. Review cards: missing (fields no source has, grouped per company) / stale / disagree / "
                    "identity / ratio. Gaps a pipeline fills by itself are counted in heldBack, not sent to Review: a US filer whose "
                    "SEC statements aren't built yet (pendingSec), a books file written before the z220 mapping asked Yahoo for "
                    "current liabilities, total equity ... or a newest SEC quarter Yahoo hasn't taken yet (pendingBooks - the weekly "
                    "financials refresh), a period whose 10-Q / 10-K / 20-F isn't due yet (pendingFiling - z229). Lines a company "
                    "doesn't present (never in any period, either source) are not gaps: each ticker line's 'na', counts.notReported (z229). "
                    "held (z389): what waits, by company - sec: the filing isn't due; books: Yahoo's weekly refresh; secRun: the next SEC run; "
                    "headline: Yahoo has only the press release's figures of that quarter, and the quarter before it is checked meanwhile. explained: "
                    "SEC / Yahoo differences that are no wrong reading, each with its reason. Every finding is in items. "
                    "Cards rank by market cap in dollars (the books' FX pairs); a listing whose currency has no pair - counts.noFx - "
                    "has mcap null and ranks last in its severity (z233)."}


def main():
    t0 = time.time()
    books = Path(os.environ.get("FIN_BOOKS_DIR") or ROOT / "books")
    if not books.exists():
        log(f"::warning::no books at {books} - nothing audited")
        return 0
    try:
        xt = load_xtrapp(os.environ.get("FIN_AUDIT_OFFLINE") == "1")
        doc = run(books, DATA, xt)
    except Exception as e:                                # noqa: BLE001 - never fails the job
        import traceback
        traceback.print_exc()
        log(f"::warning::financial audit not built: {type(e).__name__}: {e}")
        return 0
    hist = doc.pop("_manual", None)                       # z266: the manual values' history - its own file, never deleted
    if hist:
        hp = DATA / "fin" / MANUAL_FILE
        if (_read(hp) or {}) != json.loads(json.dumps(hist)):
            hp.parent.mkdir(parents=True, exist_ok=True)
            hp.write_text(json.dumps(hist, indent=1, sort_keys=True))
            log(f"manual values: {hist['counts']} (written)")
    p = DATA / "fin" / "audit.json"
    old = _read(p) or {}
    if {k: v for k, v in old.items() if k != "asOf"} != json.loads(json.dumps({k: v for k, v in doc.items() if k != "asOf"})):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, separators=(",", ":")))
        w = "written"
    else:
        w = "unchanged"
    c = doc["counts"]
    log(f"{c['equities']} equities · SEC statements {c['withSec']} · Yahoo {c['withYahoo']} · none {c['none']} · ok {c['ok']} · "
        f"gaps {c['gaps']} · stale {c['stale']} · check {c['check']} · waiting for the SEC run {c['pendingSec']} · "
        f"for the books' z220 refresh {c['pendingBooks']} · held back {c['heldBack']} · "
        f"review items {c['items']} {doc['byKind']} · resolved {c['resolved']} · fixed {c['fixed']} · {w} · {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
