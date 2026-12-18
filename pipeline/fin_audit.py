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

BUILD = "z220"
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BOOKS = ("TRAPP2", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4")
STMTS = (("income", ""), ("balance", ""), ("cashflow", ""), ("income", "Quarterly"), ("balance", "Quarterly"), ("cashflow", "Quarterly"))
CAP = {"": 5, "Quarterly": 8}
WINDOW = 20                      # days: Yahoo dates quarters at the month end (NVDA 2026-01-31 = the SEC's 2026-01-25)
TOL = 0.02                       # a SEC / Yahoo difference recorded on the row (_chk)
REVIEW_TOL = 0.05                # ... and raised for review
META = {"date", "calendarYear", "period", "fillingDate", "form", "_src", "_chk", "_na", "_ydate", "reportedCurrency", "acceptedDate",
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
COMPARE = ("revenue", "netIncome", "totalAssets", "totalLiabilities", "totalStockholdersEquity", "cashAndCashEquivalents",
           "totalCurrentAssets", "operatingCashFlow")
LABEL = {"totalAssets": "total assets", "totalLiabilities": "total liabilities", "totalStockholdersEquity": "shareholders' equity",
         "cashAndCashEquivalents": "cash & equivalents", "totalCurrentAssets": "current assets",
         "totalCurrentLiabilities": "current liabilities", "revenue": "revenue", "netIncome": "net income", "epsdiluted": "diluted EPS",
         "operatingIncome": "operating income", "costOfRevenue": "cost of revenue", "operatingCashFlow": "operating cash flow",
         "capitalExpenditure": "capital expenditure", "totalDebt": "total debt", "interestExpense": "interest expense"}
MAX_ITEMS = 300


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


def audit_ticker(t, merged, sec, secdoc, master_row, fixes, resolved, ymap_old=False):
    """-> (line for audit.tickers, [review items])."""
    fixes = fixes or {}
    resolved = resolved or {}
    prof = (secdoc or {}).get("profile") or {}
    mrow = master_row or {}
    fin = is_financial(prof.get("sic"), mrow.get("sector"), mrow.get("industry"), merged.get("unclassified"))
    mcap = _f(mrow.get("marketcap"))
    items, line = [], {"src": merged.get("source"), "l": merged.get("latestBalance")}
    name = (mrow.get("name") or t)[:40]
    if not merged.get("source"):
        line["s"] = "none"
        items.append(item(t, "missing", "error", f"{t}: no financial statements at all",
                          f"{name}: no SEC statements (data/fin) and no Yahoo file (data/financials) in any book - the Financials page is empty.",
                          "none", mcap))
        return line, items
    missing = []
    for stmt, fields in NEED.items():
        for suf in ("", "Quarterly"):
            rows = merged.get(stmt + suf) or []
            if not rows:
                continue
            r = rows[0]
            for f in fields:
                if f in CLASSIFIED_ONLY and fin:
                    continue
                if _num(r.get(f)) or f in (r.get("_na") or {}):
                    continue
                if has_fix(fixes, stmt, suf, r.get("date"), f):
                    continue
                if f == "costOfRevenue" and _num(r.get("grossProfit")):
                    continue                              # gross profit carries the same information
                missing.append((stmt, suf, r.get("date"), f, r))
    seen = set()
    for stmt, suf, dt, f, r in missing:
        key = stmt if stmt == "balance" else stmt + suf          # one balance instant; a year and a quarter are two flows
        if (key, dt, f) in seen:
            continue
        seen.add((key, dt, f))
        sug = suggest(f, r)
        sev = "error" if f in ("totalAssets", "totalStockholdersEquity", "revenue", "netIncome", "totalCurrentLiabilities", "totalLiabilities") else "watch"
        items.append(item(t, "missing", sev, f"{t}: {LABEL.get(f, f)} missing ({'quarter' if suf else 'year'} ending {dt})",
                          f"{name}: no source has {LABEL.get(f, f)} for the {stmt} {'quarter' if suf else 'year'} ending {dt} "
                          f"(shown from {merged.get('source')}). " + (f"Suggested {fmtv(sug[0])} = {sug[1]}." if sug else
                          "Enter it from the filing, or mark it not applicable."),
                          f"missing:{stmt + suf}:{dt}:{f}", mcap, stmt=stmt + suf, period=dt, field=f,
                          wait="books" if ymap_old and (f in Z220_FIELDS or f == "epsdiluted") else None,
                          suggested={"value": sug[0], "how": sug[1]} if sug else None))
    line["m"] = sorted({f for _, _, _, f, _ in missing})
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
            if fin and f in ("revenue", "totalCurrentAssets"):
                continue                                   # banks' revenue definitions differ (net revenue vs gross)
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
    if _num(A) and _num(L) and (_num(TE) or _num(E)) and A > 0:
        # with total equity (incl. minority interest - the SEC's) the sheet must balance; Yahoo's equity excludes minority
        # interest (Blackstone, Brookfield: 20 %+ of assets), so without it only a gross gap is raised
        eq = TE if _num(TE) else E
        gap = abs(A - (L + eq)) / A
        lim, err = (0.02, 0.05) if _num(TE) else (0.40, 0.40)
        if gap > lim:
            items.append(item(t, "identity", "error" if gap > err else "watch",
                              f"{t}: assets {A:,.0f} vs liabilities + equity {L + eq:,.0f} ({gap * 100:.1f} % apart, {bal.get('date')})",
                              f"{name}: the balance sheet for {bal.get('date')} doesn't add up "
                              + ("(total equity includes minority interest - a field is wrong)" if _num(TE) else "(no minority-interest figure; this gap is beyond what it explains)")
                              + f" - sources: {', '.join(sorted(set((bal.get('_src') or {}).get(k, '?') for k in ('totalAssets', 'totalLiabilities', 'totalStockholdersEquity'))))}.",
                              f"identity:{bal.get('date')}", mcap, period=bal.get("date"),
                              wait="books" if ymap_old and not _num(TE) else None))
    CA, CL = bal.get("totalCurrentAssets"), bal.get("totalCurrentLiabilities")
    if _num(CA) and _num(A) and CA > A * 1.001:
        items.append(item(t, "identity", "error", f"{t}: current assets {CA:,.0f} above total assets {A:,.0f} ({bal.get('date')})",
                          f"{name}: impossible - one of the two is wrong.", f"identity2:{bal.get('date')}", mcap, period=bal.get("date")))
    # our current ratio vs Yahoo's own
    yr = _f(mrow.get("currentRatio"))
    if _num(CA) and _num(CL) and CL > 0 and yr:
        ours = CA / CL
        if _pct(ours, yr) > 0.10 and (merged.get("balanceQuarterly") or [{}])[0].get("date") == bal.get("date"):
            items.append(item(t, "ratio", "watch", f"{t}: current ratio {ours:.2f} (statements, {bal.get('date')}) vs Yahoo's {yr:.2f}",
                              f"{name}: a difference this size usually means different periods or a field picked differently.",
                              f"ratio:{bal.get('date')}", mcap, values={"ours": round(ours, 3), "yahoo": yr}))
    open_items = [x for x in items if x["id"] not in resolved]
    for x in open_items:
        if x.get("suf") == "annual":
            x["suf"] = ""
    line["s"] = ("stale" if line.get("st") else "gaps" if line.get("m") else "check" if open_items else "ok")
    line["n"] = len(open_items)
    return line, open_items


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


def load_xtrapp(offline=False):
    if offline:
        return {}
    try:
        import human_corrections as hc
        return hc.load_xtrapp() or {}
    except Exception as e:                                # noqa: BLE001
        log(f"::warning::XTRAPP not read ({type(e).__name__}) - fixes and review decisions not applied this run")
        return {}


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
                    "area": "Financials", "kind": "missing", "sev": sev, "ticker": t, "mcap": mcap,
                    "label": f"{t}: {len(keys)} financial field{'s' if len(keys) != 1 else ''} missing - {', '.join(names)}",
                    "detail": " · ".join(f"{LABEL.get(x['field'], x['field'])} ({x['stmt'].replace('Quarterly', '')} "
                                         f"{'quarter' if x['stmt'].endswith('Quarterly') else 'year'} ending {x['period']})" + (f" - suggested {fmtv(x['suggested']['value'])} = {x['suggested']['how']}" if x.get("suggested") else "")
                                         for x in miss) + ". No source has these; enter them from the filing, or mark them not applicable.",
                    "fields": [{"stmt": x["stmt"], "period": x["period"], "field": x["field"], "label": LABEL.get(x["field"], x["field"]),
                                **({"suggested": x["suggested"]} if x.get("suggested") else {})} for x in miss]})
    return [c for c in out if c["id"] not in resolved]


def run(books_dir, data_dir=DATA, xt=None, now=None):
    xt = xt or {}
    fixes_all = xt.get("finFixes") or {}
    resolved = xt.get("reviewResolved") or {}
    rows, where = universe(books_dir)
    lines, items = {}, []
    bulk = _read(Path(data_dir) / "fin" / "_bulk.json")      # z221: the nightly bulk build has run (sec_bulk.py)
    counts = {"equities": len(rows), "withSec": 0, "withYahoo": 0, "none": 0, "ok": 0, "gaps": 0, "stale": 0, "check": 0,
              "items": 0, "resolved": 0, "fixed": sum(1 for v in fixes_all.values() if isinstance(v, dict) for fx in v.values() if live_fix(fx)), "listedDebt": 0, "heldBack": 0, "pendingBooks": 0}
    pending = 0
    for t in sorted(rows):
        y = None
        for b in ([where.get(t)] + [x for x in BOOKS if x != where.get(t)]):
            y = _read(Path(books_dir) / b / "data" / "financials" / f"{t}.json")
            if y:
                break
        sec = _read(Path(data_dir) / "fin" / f"{t}.json")
        secdoc = _read(Path(data_dir) / "sec" / f"{t}.json")
        if listed_debt(rows[t], bool(y or sec)):
            counts["listedDebt"] += 1                       # a listed note / preferred: the issuer's statements apply
            lines[t] = {"s": "debt"}
            continue
        counts["withSec"] += bool(sec)
        counts["withYahoo"] += bool(y)
        m = merge(y, sec, fixes_all.get(t))
        line, its = audit_ticker(t, m, sec, secdoc, rows[t], fixes_all.get(t), resolved, ymap_old=old_mapping(y))
        books = [x for x in its if x.get("wait") == "books"]
        if books:
            counts["pendingBooks"] += 1                    # the books' weekly financials refresh (z220 mapping) asks Yahoo for these
            counts["heldBack"] += len(books)
            line["w"] = "books"
            its = [x for x in its if x.get("wait") != "books"]
        # a company the SEC has statements for that aren't built yet: facts / a 10-Q read, or (z221) any filer with a CIK
        # until the nightly bulk build has run once - after that, no data/fin means the SEC has none (its gaps are real)
        waiting = not sec and bool(secdoc and (secdoc.get("facts") or secdoc.get("periodic") or (secdoc.get("cik") and not bulk)))
        if waiting:
            pending += 1                                   # a US filer whose statements the SEC run hasn't built yet
            line["p"] = 1
            held = [x for x in its if x["kind"] in ("missing", "stale")]
            counts["heldBack"] += len(held)                # the SEC run fills these itself - not a human's job
            its = [x for x in its if x not in held]
        counts[line["s"]] = counts.get(line["s"], 0) + 1
        lines[t] = line
        items += cards(t, its, _f(rows[t].get("marketcap")), resolved)
    counts["resolved"] = sum(1 for k in resolved if str(k).startswith("fin:"))
    counts["pendingSec"] = pending
    items.sort(key=lambda x: (SEVR.get(x["sev"], 3), -(x.get("mcap") or 0), x["id"]))
    counts["items"] = len(items)
    by_kind = {}
    for x in items:
        by_kind[x["kind"]] = by_kind.get(x["kind"], 0) + 1
    return {"build": BUILD, "asOf": (now or now_iso()), "counts": counts, "byKind": by_kind, "tickers": lines,
            "items": items[:MAX_ITEMS],
            "note": "The Financials page shows the SEC statements as filed (data/fin) first, the books' Yahoo files in the gaps, "
                    "your XTRAPP fixes on top. Review cards: missing (fields no source has, grouped per company) / stale / disagree / "
                    "identity / ratio. Gaps a pipeline fills by itself are counted in heldBack, not sent to Review: a US filer whose "
                    "SEC statements aren't built yet (pendingSec), a books file written before the z220 mapping asked Yahoo for "
                    "current liabilities, total equity ... (pendingBooks - the weekly financials refresh)."}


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
