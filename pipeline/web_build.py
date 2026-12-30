#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/web_build.py
#
#  z197 - THE BUSINESS WEB, first build (STATUS §1e). Owner (11-19): "I need the system to understand every single business
#  inside of the system … how different companies are invested in each other and how they also use each other …
#  Nvidia in the circular financing … it needs to be understood for their profits and their debts."
#
#  In:  config/supply_chains.json   - the 27 chains (from the app) + subsector chains (z197), each link with a confidence
#       config/web_relationships.json - curated, sourced money relationships (owns / funds / commits / supplies /
#                                      underwrites); first slice: the AI complex
#       config/ipo_watch.json        - IPO lock-ups, quiet periods, underwriters and fees
#       data/sec/<T>.json            - SEC XBRL facts (revenue, cash flow, capex, debt, cash)
#       data/earnings/universe.json  - S&P 500 / Nasdaq-100 / Dow members and weights
#       the five books' master.json, TRAPP2-CREDIT ratings.json (raw; optional)
#  Out: data/web/nodes.json   - every ticker in the books: what it is, where it sits (chains, stage), money structure,
#                              index weights, rating, money-web links, upcoming IPO events
#       data/web/money.json   - the money web for the app's WEB view: entities, edges, LOOPS (money that comes back to its
#                              origin), per-company circularity (who it funds that buys from it, and how much)
#       data/web/chains.json  - every chain (the app merges the ones it doesn't have)
#       data/web/ipo.json     - upcoming lock-up releases / quiet-period ends (the bot avoids new longs into big unlocks)
#       data/web/geo.json     - z348: each filer's share of revenue from the United States, as filed (the valuation page)
#  z199 - OWNERSHIP FROM THE FILINGS: data/sec/<T>.json now carries each company's 5 %+ holders (Schedule 13D / 13G) and
#         its SEC profile. A holder that is itself a company in the universe (matched by CIK) becomes an 'owns' edge with
#         confidence 'filing' - or confirms the curated edge it duplicates. Passive 13G stakes of asset managers, banks,
#         brokers and life insurers filing as institutions (IA / HC / BK / BD / IC ...) are client money, not cross-
#         ownership, and are left out; a 13D (activist / control) from anyone, and a sponsor's own stake, stay in.
#         The stakes a company files about others count too (its own doc), and a company's corporate 13F holdings
#         (mapped CUSIP -> ticker with data/sec/cusips.json) become owns edges with value, shares and an approximate %
#         (or attach their 13F figures to the edge that already links the pair).
#  z200 - one holder summary per company (GOOG / GOOGL: the chosen ticker carries `own`); chains.json carries the config's
#         revised chains (`rev`: dead / renamed tickers fixed) and 8 more subsector chains - the app swaps them in at load.
#  z288 - WHO BUYS FROM WHOM, FROM THE 10-K: data/sec/<T>.json carries the newest 10-K's named customers with their share
#         of revenue as filed (fetch_sec / sec_more.customers_10k). A name that maps to a company in the books (its legal,
#         former or SEC name, or config/company_aliases.json - exact names only, one company per name) becomes a
#         'supplies' edge with confidence 'filing' (supplier -> customer; ~$ = the share x the supplier's revenue), or
#         confirms the curated edge it duplicates. A share of purchases names a supplier (the edge runs the other way).
#         Nodes carry `customers` / `suppliers` (as filed, mapped or not), `customerGroups` ('our ten largest customers:
#         38 %'), `customerOf` / `supplierOf` (other 10-Ks naming it) and `profile10k` (Item 1's opening); Item 1's
#         opening also goes to data/web/about/<shard>.json for the app's description box (rewritten only on change).
#  z289 - WHERE THE REVENUE COMES FROM: each node's `geo` - its revenue by country / region from the newest 10-Q / 10-K
#         (the region split, else geographic segments; parts and 'Total' rows left out), in a few keys the web can rank
#         by (us, china, taiwan, japan, korea, india, europe, uk, canada, mexico, other), with `geoOf` [form, period, from];
#         `segN` / `prodN` - how many segments / product lines it reports. The full splits stay in data/sec (the app's
#         filings card).
#  z290 - THE BOOKS' ETFs IN THE WEB, AND THE WEB FOR THE BOT: from z287's N-PORT read (data/funds) each company's `etf`
#         - how many of the books' funds hold it, the share of its stock they hold together (N-PORT balances / shares
#         outstanding), their value, the three that weigh it most - and each fund's `holds` (holdings, top-10 weight, the
#         five largest, period, derivatives). data/web/context.json: a compact per-company read of the web for TRAPP2-BOT
#         (money links, loops, back-to-revenue, 5%+ holders, 13D filers and a fresh one (30 days), the largest named
#         customer, other 10-Ks naming it, China / Taiwan revenue, the books' ETFs' share, chains) - the bot records it on
#         every trade as context and grades it; nothing in the bot's decisions reads it.
#  Env: WEB_OFFLINE=1 (no raw fetches) · WEB_NOW=YYYY-MM-DD (tests)
#  z354 - A SHARE SAYS WHAT IT IS A SHARE OF: `base` (a segment's or a unit's figure), `yr` (an older year's), `min` (more
#         than n %), `each` (unnamed customers, a share each). Only a share of the whole company, this year, becomes
#         pctOfRevenue, a dollar figure or the bot's context (cust). Blocks of the older reader are made over here.
#  z293 - live check #944 / #945 (the 12-24 runs): z288's reader listed headings and sentence words as customers ('Operating
#         Expenses Operating' 32 % for AAPL - into context.json's cust -, 'Minimum', 'Furthermore', 'INC AND SUBSIDIARIES
#         Dollars' …, ≈140 of 185 names) and read KIM's 'respectively' list as one share. A 10-K block kept by that reader
#         (ver 1) is made over here from the sentences it kept (sec_more.k10_refresh - a suffix, a company the name index
#         knows or the government only; Item 1's opening up to its first contents line / definition) until fetch_sec reads
#         the 10-K again; a slash name ('Amazon/Whole Foods Market') maps by either part.
# ============================================================
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sec_more as _sm                 # noqa: E402  z288: name_core - one company name, one key

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CFG = ROOT / "config"
OUT = DATA / "web"
OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER") or "TheMostLocal"
RAW = f"https://raw.githubusercontent.com/{OWNER}"
BOOKS = ("TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")
STAGES = (("upstream", "up"), ("midstream", "mid"), ("downstream", "down"))
BUILD = "z290"


def _get_json(url, timeout=60):
    if os.environ.get("WEB_OFFLINE") == "1":
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TRAPP2-ANALYTICS web"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"  (unavailable: {url.split('/main/')[-1]} - {type(e).__name__})")
        return None


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def _num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _flag(v):
    """master.json carries isetf as the string 'true' / 'false' (bool('false') is True - z197 dry-run bug)."""
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def book_row(r, b):
    return {"name": r.get("name"), "sector": r.get("sector"), "industry": r.get("industry"), "book": b,
            "assetClass": r.get("asset_class"), "isEtf": _flag(r.get("isetf")), "mc": _num(r.get("marketcap")),
            "price": _num(r.get("price")), "currency": r.get("currency")}


def books_from(masters):
    """{book: [master rows]} -> {ticker: row}; the first book that lists a ticker owns it (BOOKS order)."""
    out = {}
    for b in BOOKS:
        for r in (masters.get(b) or []):
            if not isinstance(r, dict):
                continue
            t = str(r.get("ticker") or "").upper()
            if t and t not in out:
                out[t] = book_row(r, b)
    return out


def load_books():
    return books_from({b: _get_json(f"{RAW}/{b}/main/data/master.json") or [] for b in BOOKS})


# ---- money structure from SEC XBRL facts ---------------------------------------------------------------------------
FACT_KEYS = {"revenue": "rev", "operatingIncome": "opInc", "netIncome": "ni", "operatingCashFlow": "ocf", "capex": "capex",
             "cash": "cash", "longTermDebt": "debt", "equity": "eq",
             # z198 (fetch_sec FACTS_VERSION 3): the money structure behind the relationships
             "rpo": "rpo", "purchaseObligations": "purchOb", "equityMethod": "eqMethod", "equitySecurities": "eqListed",
             "equityPrivate": "eqPrivate"}


def latest_annual(fact):
    """Trailing twelve months when the SEC doc has it (z187 v2 docs), else the latest instant / annual figure."""
    fact = fact or {}
    for k in ("ttm", "latest"):
        v = fact.get(k)
        if isinstance(v, dict) and v.get("val") is not None and v.get("end"):
            return v["val"], v["end"]
    rows = [r for r in (fact.get("annual") or []) if r.get("end") and r.get("val") is not None]
    if not rows:
        return None, None
    r = max(rows, key=lambda r: r["end"])
    return r["val"], r["end"]


def sec_facts(sec_dir, today):
    out = {}
    d = Path(sec_dir)
    if not d.exists():
        return out
    for p in d.glob("*.json"):
        if p.name == "index.json":
            continue
        try:
            j = json.loads(p.read_text())
        except Exception:
            continue
        rec = facts_record(j, today)
        if rec:
            out[str(j.get("ticker") or p.stem).upper()] = rec
    return out


def facts_record(j, today, max_age=460):
    """One company's money structure. Each line item stands on its own date: a figure whose period ended more than
    ~15 months ago is dropped and named in staleKeys (pre-z187 docs kept MSFT's 2010 'Revenues' while cash was current -
    one shared date hid it). v = the SEC doc's facts version (1 = pre-merge series, refresh pending)."""
    f = (j or {}).get("facts") or {}
    rec, stale, ends = {}, [], []
    for k, short in FACT_KEYS.items():
        v, end = latest_annual(f.get(k))
        if v is None:
            continue
        try:
            age = (today - date.fromisoformat(str(end)[:10])).days
        except (TypeError, ValueError):
            continue
        if age > max_age:
            stale.append(short)
            continue
        rec[short] = v
        ends.append(str(end)[:10])
    if not rec and not stale:
        return None
    rec["fy"] = max(ends) if ends else None
    rec["v"] = (j or {}).get("factsV") or 1
    if stale:
        rec["staleKeys"] = stale
    if "rev" not in rec:
        rec["stale"] = True          # no current revenue -> ratios that need it stay blank
    return rec


def index_weights(universe):
    out = {}
    for idx, v in ((universe or {}).get("indices") or {}).items():
        for m in v.get("members") or []:
            t = str(m.get("ticker") or "").upper()
            w = _num(m.get("weight"))
            if t:
                out.setdefault(t, {})[idx] = round(w * 100, 4) if w is not None and w < 1 else (round(w, 4) if w is not None else None)
    return out


# ---- the money web -------------------------------------------------------------------------------------------------
def flow(e):
    """Money / value direction of an edge: owns and funds - investor -> investee (a warrant: value from the issuer to the
    holder), commits - buyer -> seller, supplies - customer pays supplier (to -> from), underwrites - issuer pays fees."""
    t = e["type"]
    if t == "owns":
        return (e["to"], e["from"]) if e.get("instrument") == "warrant" else (e["from"], e["to"])
    if t in ("funds", "commits"):
        return e["from"], e["to"]
    if t in ("supplies", "underwrites"):
        return e["to"], e["from"]
    return e["from"], e["to"]


def find_loops(edges, max_len=4):
    """Simple cycles in the money-flow graph (length 2..max_len) - money or value that comes back to where it started.
    -> [{"path": [A, B, (C), A], "edges": [ids]}], each cycle once."""
    g = {}
    for e in edges:
        a, b = flow(e)
        g.setdefault(a, []).append((b, e["id"]))
    seen, loops = set(), []

    def dfs(start, node, path, eids):
        for nxt, eid in g.get(node, []):
            if nxt == start and len(path) >= 2:
                key = tuple(sorted(path))
                ekey = (key, tuple(sorted(eids + [eid])))
                if ekey not in seen:
                    seen.add(ekey)
                    loops.append({"path": path + [start], "edges": eids + [eid]})
            elif nxt not in path and len(path) < max_len and nxt > start:
                dfs(start, nxt, path + [nxt], eids + [eid])
    for s in sorted(g):
        dfs(s, s, [s], [])
    return loops


def circularity(edges, loops, facts):
    """Per company: the counterparties it funds / owns that are committed buyers of it, the money each way, and the
    commitments back as a multiple of its annual revenue (multi-year commitments vs one year's revenue - a scale, not a
    ratio of like for like)."""
    out = {}
    pairs = {}
    for e in edges:
        if e["type"] in ("owns", "funds") and e.get("instrument") != "warrant":
            pairs.setdefault((e["from"], e["to"]), []).append(e)
    for (a, b), fund in pairs.items():
        back = [x for x in edges if x["type"] == "commits" and x["from"] == b and x["to"] == a]
        if not back:
            continue
        c = out.setdefault(a, {"fundedBuyers": [], "investedUSD": 0.0, "committedBackUSD": 0.0, "committedBackGW": 0.0})
        inv = sum(e.get("amountUSD") or 0.0 for e in fund)
        com = sum(x.get("amountUSD") or 0.0 for x in back)
        gw = sum(x.get("gw") or 0.0 for x in back)
        c["fundedBuyers"].append({"to": b, "how": " + ".join(sorted({e["type"] for e in fund})), "investedUSD": inv or None,
                                  "committedBackUSD": com or None, "committedBackGW": gw or None,
                                  "edges": [e["id"] for e in fund] + [x["id"] for x in back]})
        c["investedUSD"] += inv
        c["committedBackUSD"] += com
        c["committedBackGW"] += gw
    # warrants granted by a seller to a buyer (AMD -> OpenAI): equity handed to a customer that commits to buy
    for e in edges:
        if e["type"] == "owns" and e.get("instrument") == "warrant":
            seller, buyer = e["to"], e["from"]
            back = [x for x in edges if x["type"] == "commits" and x["from"] == buyer and x["to"] == seller]
            if back:
                c = out.setdefault(seller, {"fundedBuyers": [], "investedUSD": 0.0, "committedBackUSD": 0.0, "committedBackGW": 0.0})
                c["fundedBuyers"].append({"to": buyer, "how": "warrant (equity to a customer)", "pct": e.get("pct"),
                                          "committedBackUSD": sum(x.get("amountUSD") or 0.0 for x in back) or None,
                                          "committedBackGW": sum(x.get("gw") or 0.0 for x in back) or None,
                                          "edges": [e["id"]] + [x["id"] for x in back]})
                c["committedBackGW"] += sum(x.get("gw") or 0.0 for x in back)
    for a, c in out.items():
        f = facts.get(a) or {}
        rev = f.get("rev")                                       # current only - facts_record drops stale line items
        c["revenueUSD"] = rev
        c["committedBackToRevenue"] = round(c["committedBackUSD"] / rev, 3) if rev and c["committedBackUSD"] else None
        c["loops"] = sum(1 for L in loops if a in L["path"])
        for k in ("investedUSD", "committedBackUSD", "committedBackGW"):
            c[k] = round(c[k], 2) or None
    return out


# z199: 13G holders whose business is holding other people's money - their passive 5 % stakes are client assets, not
# corporate cross-ownership (BlackRock, State Street, the banks' asset-management arms). A 13D (active / control) from
# anyone - a private-equity sponsor, Berkshire, a strategic buyer - is always a relationship.
INSTITUTIONAL = {"Asset Management", "Banks - Diversified", "Banks - Regional", "Capital Markets", "Insurance - Life"}
# the Schedule 13G type codes of a filer holding for clients (13d-1(b) institutions); CO / PN / OO / IN hold their own
PASSIVE_TYPES = {"IA", "HC", "BK", "BD", "IC", "IV", "EP", "SA", "FI", "CP"}


def sec_owners(sec_dir, today=None):
    """z199: one pass over the SEC docs - each company's 5 %+ holders and the 5 %+ stakes it holds in others (Schedule
    13D / 13G), its corporate 13F holdings, its SEC profile, CIK, and shares (the latest diluted count, for an
    approximate % of a 13F stake), z288: its newest 10-K's customers / Item 1 (k10) and SEC name.
    z289: the newest 10-Q / 10-K's revenue splits (split).
    -> {"holders", "stakes", "f13", "profiles", "ciks", "shares", "k10", "secNames", "split"} keyed by ticker"""
    out = {k: {} for k in ("holders", "stakes", "f13", "profiles", "ciks", "shares", "k10", "secNames", "split")}
    today = today or date.today()
    sec_dir = Path(sec_dir)
    for p in sorted(sec_dir.glob("*.json")) if sec_dir.exists() else []:
        if p.name in ("index.json", "cusips.json"):
            continue
        try:
            j = json.loads(p.read_text())
        except Exception:
            continue
        if not isinstance(j, dict):
            continue
        t = str(j.get("ticker") or p.stem).upper()
        try:
            if j.get("cik"):
                out["ciks"][t] = int(j["cik"])
        except (TypeError, ValueError):
            pass
        for k, src in (("holders", "holders"), ("stakes", "stakes"), ("profiles", "profile")):
            if j.get(src):
                out[k][t] = j[src]
        if (j.get("f13") or {}).get("holdings"):
            out["f13"][t] = j["f13"]
        k = j.get("k10") or {}
        if k.get("customers") or k.get("groups") or k.get("profile"):    # z288
            out["k10"][t] = k
        if j.get("secName"):
            out["secNames"][t] = j["secName"]
        pr = j.get("periodic") or {}
        if pr.get("split"):                                               # z289: revenue by segment / product / region
            out["split"][t] = {"form": pr.get("form") or pr.get("formFiled"), "period": pr.get("period"), "split": pr["split"]}
        ds = ((j.get("facts") or {}).get("dilutedShares") or {})
        pts = [x for x in (ds.get("quarterly") or []) + (ds.get("annual") or []) if x.get("val") and x.get("end")]
        if pts:
            last = max(pts, key=lambda x: x["end"])
            try:
                if (today - date.fromisoformat(str(last["end"])[:10])).days <= 460:
                    out["shares"][t] = float(last["val"])
            except (TypeError, ValueError):
                pass
    return out


def _pick_by_cik(ciks, curated=(), books=()):
    """One ticker per CIK (GOOG / GOOGL, BRK-A / BRK-B share one): the one the curated web uses, else one in the books,
    else the first alphabetically."""
    out = {}
    for t, c in ciks.items():
        cur = out.get(c)
        if cur is None or (t not in curated, t not in books, t) < (cur not in curated, cur not in books, cur):
            out[c] = t
    return out


def _passive(h):
    """A 13G filed as an institution holding for clients: under Rule 13d-1(b) (qualified institutions) when the filing
    says which rule; otherwise by its type codes (IA / HC / BK ...), or no type at all."""
    if h.get("rule"):
        return "13d-1(b)" in str(h["rule"])
    types = {x.strip().upper() for x in str(h.get("type") or "").split("/") if x.strip()}
    return not types or bool(types & PASSIVE_TYPES)


def filing_edges(holders, ciks, edges, books, curated=(), stakes=None):
    """z199: a 5 %+ stake one company in the universe holds in another, straight from its Schedule 13D / 13G -> an 'owns'
    edge with confidence 'filing'. Both sides of a filing count: the holders filed about a company (the owner matched by
    its CIK) and the stakes a company filed about others (the issuer matched by its CIK) - whichever doc was read first;
    where both have it, the latest filing wins. Where the curated web already has that owner -> company pair, the filing
    CONFIRMS it (an event on the curated edge, pctFiled - under 5 % when the filing reports an exit) instead of a
    duplicate. Passive 13G stakes of asset managers / banks are skipped. -> (new edges, confirmations)"""
    by_cik = _pick_by_cik(ciks, set(curated), set(books))
    have = {(e["from"], e["to"]): e for e in edges if e.get("type") == "owns"}
    best = {}                                          # (owner, subject) -> its latest filing row

    def offer(owner, t, h):
        if not owner or not t or owner == t:
            return
        k = (owner, t)
        if k not in best or (h.get("filed") or "", h.get("pct") or 0) > (best[k].get("filed") or "", best[k].get("pct") or 0):
            best[k] = h
    for t, hs in holders.items():
        if by_cik.get(ciks.get(t)) in (None, t):       # skip the other share class of the same company
            for h in hs or []:
                offer(by_cik.get(h.get("cik")), t, h)
    for t, ss in (stakes or {}).items():
        if by_cik.get(ciks.get(t)) in (None, t):
            for h in ss or []:
                offer(t, by_cik.get(h.get("issuerCik")), h)
    out, confirmed = [], 0
    for (owner, t), h in sorted(best.items()):
        if h.get("kind") != "13D" and (books.get(owner) or {}).get("industry") in INSTITUTIONAL and _passive(h):
            continue
        ev = {"date": h.get("event") or h.get("filed"), "text": f"Schedule {h.get('kind')}: {h.get('pct')} % of the class"
              + (f" ({h.get('type')})" if h.get("type") else "") + (f", Rule {h.get('rule')}" if h.get("rule") else ""),
              "src": "SEC", "acc": h.get("acc"), "confidence": "filing"}
        cur = have.get((owner, t))
        if cur is not None:
            if not any(x.get("acc") == h.get("acc") for x in cur.get("events") or []):
                cur.setdefault("events", []).append(ev)
            cur["pctFiled"] = h.get("pct")
            cur["holder"] = h.get("name")
            confirmed += 1
            continue
        if (h.get("pct") or 0) < 5:
            continue                                   # below 5 %: an exit, not a stake
        out.append({"id": f"F-{owner}-{t}", "type": "owns", "from": owner, "to": t, "pct": h.get("pct"), "confidence": "filing",
                    "label": f"{(books.get(owner) or {}).get('name') or owner}: {h.get('pct')} % of {(books.get(t) or {}).get('name') or t}"
                             f" (Schedule {h.get('kind')})", "events": [ev],
                    "kind13": h.get("kind"), "holder": h.get("name"), "rule": h.get("rule"), "purpose": h.get("purpose")})
    return out, confirmed


def _usd(v):
    v = float(v or 0)
    return f"${v / 1e9:.1f}bn" if v >= 1e9 else f"${v / 1e6:.0f}M"


def f13_edges(f13, cusip_by, ciks, books, edges, curated=(), shares=None, doubt=None):
    """z199: corporate 13F holdings -> 'owns' edges with confidence 'filing' (kind13 '13F'): every listed equity a
    company in the universe reports holding at quarter end, mapped from CUSIP to ticker (data/sec/cusips.json), its value
    and shares, and an approximate % of the issuer (shares / the issuer's latest diluted count; ≈). A holding the web
    already links (curated or a 13D / 13G edge) gets the 13F figures attached (`f13`) instead of a second edge. Left
    out: institutions (INSTITUTIONAL industries - client money), options, unmapped CUSIPs, and for financial-sector
    holders (Berkshire, insurers' float portfolios) positions under ~1 % of the issuer and under $1 bn.
    z348: a doubtful CUSIP (fetch_sec.class_book: one filer's number against the others') only when the names agree.
    -> (new edges, attached)"""
    by_cik = _pick_by_cik(ciks, set(curated), set(books))
    first = lambda v: (v[0] if v else None) if isinstance(v, list) else v       # noqa: E731

    def tick(h):
        t = first((cusip_by or {}).get(h.get("cusip")))
        if not t:
            t = first((doubt or {}).get(h.get("cusip")))
            t = t if t and _sm.same_company(h.get("name"), (books.get(t) or {}).get("name"), t) else None
        if not t:
            return None
        return by_cik.get(ciks.get(t), t) if ciks.get(t) else t
    have = {(e["from"], e["to"]): e for e in edges if e.get("type") == "owns"}
    out, attached = [], 0
    for owner, f in sorted((f13 or {}).items()):
        if by_cik.get(ciks.get(owner)) not in (None, owner):
            continue                                         # BRK-A / BRK-B: one filer
        b = books.get(owner) or {}
        if b.get("industry") in INSTITUTIONAL:
            continue
        fin = b.get("sector") in ("Financial Services", "Financials")
        for h in f.get("holdings") or []:
            if h.get("putCall"):
                continue
            t = tick(h)
            if not t or t == owner:
                continue
            so = (shares or {}).get(t)
            pct = round(100.0 * h["shares"] / so, 2) if so and h.get("shares") else None
            if pct is not None and pct > 100:
                pct = None                                   # ADS vs ordinary shares, or a bad count - no %
            if fin and not ((pct or 0) >= 1 or (h.get("value") or 0) >= 1e9):
                continue
            info = {"valueUSD": h.get("value"), "shares": h.get("shares"), "period": f.get("period"), "acc": f.get("acc"), "pctApprox": pct}
            cur = have.get((owner, t))
            if cur is not None:
                cur["f13"] = info
                attached += 1
                continue
            oname, tname = b.get("name") or owner, (books.get(t) or {}).get("name") or t
            e = {"id": f"F13-{owner}-{t}", "type": "owns", "from": owner, "to": t, "confidence": "filing", "kind13": "13F",
                 "valueUSD": h.get("value"), "shares": h.get("shares"), "pct": pct, "pctApprox": pct is not None,
                 "label": f"{oname}: {_usd(h.get('value'))} of {tname} (13F, {f.get('period')})",
                 "events": [{"date": f.get("period"), "text": f"13F-HR: {int(h.get('shares') or 0):,} shares, {_usd(h.get('value'))} at quarter end",
                             "src": "SEC", "acc": f.get("acc"), "confidence": "filing"}]}
            out.append(e)
            have[(owner, t)] = e
    return out, attached


def name_index(books, ents, profiles, sec_names, aliases, pick=None, prefer=None):
    """z288: {name core: ticker} for every company the web can map a 10-K's customer to - the books' names (funds left
    out), the curated entities, the SEC's current and former names, config/company_aliases.json. A core two companies
    answer to maps to None: never guessed - unless one of them carries it as its name today and the others only as a
    former name ('Alcoa Inc.' was Howmet's name; 'Alcoa' today is Alcoa Corporation). The same company listed twice
    under the same name (TM / 7203.T, BF-A / BF-B after `pick`, the home and the US listing) is one company: `prefer`
    picks the ticker (the curated web's, one with a CIK, the first book's, then A-Z)."""
    pick = pick or (lambda t: t)
    prefer = prefer or (lambda ts: sorted(ts)[0])
    seen, now = {}, {}

    def add(t, nm, current=True):
        c = _sm.name_core(nm)
        if len(c) >= 2 and t:
            seen.setdefault(c, set()).add(pick(t))
            if current:
                now.setdefault(c, set()).add(pick(t))
    for t, b in books.items():
        if not b.get("isEtf"):
            add(t, b.get("name"))
    for t, e in (ents or {}).items():
        add(t, e.get("name"))
    for t, pf in (profiles or {}).items():
        for f in pf.get("formerNames") or []:
            add(t, (f or {}).get("name"), current=False)
    for t, n in (sec_names or {}).items():
        add(t, n)
    full = lambda t: " ".join(str((books.get(t) or (ents or {}).get(t) or {}).get("name") or "").lower().split())   # noqa: E731
    idx = {}
    for c, ts in seen.items():
        cur = now.get(c) or set()
        if len(ts) == 1:
            idx[c] = next(iter(ts))
        elif len(cur) == 1:
            idx[c] = next(iter(cur))                               # 'Alcoa': Alcoa Corp's name today, Howmet's former one
        elif all(full(t) and full(t) == full(next(iter(ts))) for t in ts):
            idx[c] = prefer(ts)                                    # one company, two listings
        else:
            idx[c] = None
    for nm, t in (aliases or {}).items():
        c = _sm.name_core(nm)
        if t is None or t in books or t in (ents or {}):
            idx[c] = pick(t) if t else None
        else:
            idx.setdefault(c, None)                                # z354: a company outside the books ('Walgreens') is known, not linked
    return idx


def _share_text(c, whose):
    """'27 % of The Clorox Company's net sales' / 'more than 10 % of Skyworks' revenue' / 'with B, C: substantially all of
    AbbVie's sales' / 'more than 25 % of the net sales of Post's Foodservice segment (with US Foods, 2024)' - the share as
    filed, of whose figure (z354: a segment's is not the company's; an older year is said)."""
    of = {"revenues": "revenue"}.get(c.get("of"), c.get("of") or "revenue")      # z354: 'net sales' is read as such
    pos = f"{whose}'" if str(whose).endswith("s") else f"{whose}'s"
    b = c.get("base")
    if b and (re.search(r"\b(?:segments?|business(?:es)?|division|unit|mine|field|plant|facility)$", b) or all(w[:1].isupper() or w in ("&", "and") for w in b.split())):
        what = f"the {of} of {pos} {b}"
    else:
        what = f"{pos} {b} {of}" if b else f"{pos} {of}"
    x = [f"with {', '.join(c['with'])}" if c.get("with") else None, str(c["yr"]) if c.get("yr") else None]
    w = f" ({', '.join(y for y in x if y)})" if any(x) else ""
    if c.get("pct") is not None:
        return f"{c['pct']:g}{'-%g' % c['hi'] if c.get('hi') else ''} % of {what}{w}"
    if c.get("together") is not None:
        return f"{c['together']:g} % of {what} together{w}"
    if c.get("all"):
        return f"substantially all of {what}{w}"
    if c.get("atLeast"):
        return f"more than {c.get('min') or 10:g} % of {what}{w}"
    return f"a share of {what}{w}"


def _k10_row(c, year=None):
    """z354: a share as the web carries it - its year only where it is older than the 10-K's."""
    r = {k: c.get(k) for k in ("pct", "together", "hi", "min", "base", "each", "of", "kind") if c.get(k) not in (None, [])}
    r.update({k: True for k in ("all", "atLeast") if c.get(k)})
    if c.get("yr") and year and c["yr"] < year:
        r["yr"] = c["yr"]
    return r


def customer_edges(k10, idx, books, edges, facts, pick=None):
    """z288: the customers (and suppliers) a company's newest 10-K names -> 'supplies' edges with confidence 'filing':
    supplier -> customer, the share as filed (pctOfRevenue for a share of the supplier's revenue; ~$ from its current
    revenue), the 10-K sentence as the event. A pair the web already links with a 'supplies' edge gets the filing as an
    event instead of a second edge. Names without a cue (the sentence never says customer / sales to / supplier and the
    name has no Inc. / Corp.) are listed, not linked - drugs and brands get past the reader that way. -> (new edges,
    confirmed, per-ticker lists {customers, suppliers, customerGroups, customerOf, supplierOf, k10})"""
    pick = pick or (lambda t: t)
    have = {(e["from"], e["to"]): e for e in edges if e.get("type") == "supplies"}
    out, confirmed, lists, made = [], 0, {}, {}
    for t, k in sorted((k10 or {}).items()):
        me = pick(t)
        L = lists.setdefault(t, {})
        L["k10"] = {x: k.get(x) for x in ("acc", "filed", "period", "url") if k.get(x)}
        if k.get("profile"):
            L["profile10k"] = k["profile"]
        year = int(str(k.get("period") or k.get("filed") or "0")[:4] or 0)       # a fiscal year named for its start ('fiscal 2025' to 01-2026) isn't old
        year -= 1 if str(k.get("period") or "")[5:7] in ("01", "02", "03") else 0
        if k.get("groups"):
            L["customerGroups"] = [dict({"pct": g.get("pct"), "who": g.get("who")}, **_k10_row(g, year)) for g in k["groups"]]
        for c in k.get("customers") or []:
            o = idx.get(_sm.name_core(c.get("name")))
            if not o and "/" in str(c.get("name")):                # z293: 'Amazon/Whole Foods Market', 'Walmart/Sam’s Club'
                o = next((idx.get(_sm.name_core(x)) for x in str(c["name"]).split("/") if idx.get(_sm.name_core(x))), None)
            o = pick(o) if o else None
            if o == me:
                o = None
            row = dict({"name": c.get("name")}, **({"t": o} if o else {}), **_k10_row(c, year), **({"with": c["with"]} if c.get("with") else {}))
            old = row.get("yr")
            sup = c.get("kind") == "supplier"
            L.setdefault("suppliers" if sup else "customers", []).append(row)
            if not o or not c.get("cue", True):
                continue
            a, b = (o, me) if sup else (me, o)                     # supplier, customer
            rev = (facts.get(a) or {}).get("rev")
            pct = c.get("pct") if c.get("kind") == "revenue" and not sup and not c.get("base") and not old else None      # z354: the company's, this year
            ev = {"date": k.get("filed"), "text": f"10-K ({k.get('period') or k.get('filed')}): " + (c.get("text") or "")[:300],
                  "src": "SEC", "acc": k.get("acc"), "url": k.get("url"), "confidence": "filing"}
            back = {x: y for x, y in dict({"t": t}, **_k10_row(c, year), filed=k.get("filed")).items() if y is not None and x != "kind"}
            lists.setdefault(o, {}).setdefault("supplierOf" if sup else "customerOf", []).append(back)
            cur = have.get((a, b))
            if cur is not None:
                if not any(x.get("acc") == k.get("acc") for x in cur.get("events") or []):
                    cur.setdefault("events", []).append(ev)
                if pct is not None:
                    cur["pctOfRevenue"] = pct
                confirmed += 1
                continue
            eid = f"K10-{a}-{b}"
            if eid in made:                                       # both 10-Ks name the pair: one edge, both sentences
                e = made[eid]
                if not any(x.get("acc") == k.get("acc") for x in e["events"]):
                    e["events"].append(ev)
                if pct is not None and e.get("pctOfRevenue") is None:
                    e["pctOfRevenue"], e["amountUSD"] = pct, (round(pct / 100 * rev) if rev else None)
                continue
            na, nb = (books.get(a) or {}).get("name") or a, (books.get(b) or {}).get("name") or b
            e = {"id": eid, "type": "supplies", "from": a, "to": b, "confidence": "filing", "src10k": t,
                 "label": f"{na} {'supplies' if sup else 'sells to'} {nb}: {_share_text(dict(c, yr=old), nb if sup else na)} (10-K)",
                 "events": [ev], "kind10k": c.get("kind")}
            if pct is not None:
                e["pctOfRevenue"] = pct
                if rev:
                    e["amountUSD"] = round(pct / 100 * rev)
                    e["amountNote"] = "≈ share of revenue × the supplier's current annual revenue"
            elif c.get("pct") is not None:
                e["pctOf"] = [c["pct"], " ".join(x for x in (c.get("base"), c.get("of"), f"({old})" if old else None) if x)]
            made[eid] = e
            out.append(e)
    for t, L in lists.items():
        for key in ("customerOf", "supplierOf"):
            if L.get(key):
                L[key] = sorted(L[key], key=lambda x: -(x.get("pct") or x.get("together") or 0))[:12]
    return out, confirmed, lists


GEO_KEYS = (("china", r"\b(?:greater\s+)?china\b|\bprc\b|\bmainland\b"), ("taiwan", r"\btaiwan\b"), ("japan", r"\bjapan\b"),
            ("korea", r"\bkorea\b"), ("india", r"\bindia\b"),
            ("us", r"^(?:the\s+)?(?:u\.?\s?s\.?(?:a\.?)?|united\s+states(?:\s+of\s+america)?|domestic)$|\bunited\s+states\b"),
            ("uk", r"\bunited\s+kingdom\b|^u\.?k\.?$"), ("canada", r"\bcanada\b"), ("mexico", r"\bmexico\b"),
            ("europe", r"\beurope\b|\bemea\b"))


def funds_view(funds_dir):
    """z290: the books' ETFs from z287's N-PORT read -> (held {company: {funds: [[fund, % of the fund, $, shares, period]],
    sharesHeld, pctOfCompany, swaps}}, index {fund: summary}); ({}, {}) when there is none yet."""
    d = Path(funds_dir) if funds_dir else None
    if not d or not d.exists():
        return {}, {}
    held = {}
    for p in sorted((d / "held").glob("*.json")):
        held.update((_read(p, {}) or {}).get("by") or {})
    return held, (_read(d / "index.json", {}) or {}).get("funds") or {}


def etf_of(h):
    """A company's line from the books' funds: {n, pct (of its shares), usd, top [[fund, % of the fund]] (3), swaps}."""
    fl = [f for f in (h or {}).get("funds") or [] if isinstance(f, (list, tuple)) and len(f) >= 2]
    if not fl:
        return None
    usd = sum(float(f[2] or 0) for f in fl if len(f) > 2)
    out = {"n": len(fl), "pct": h.get("pctOfCompany"), "usd": round(usd) if usd else None,
           "top": [[f[0], f[1]] for f in sorted(fl, key=lambda f: -(f[1] or 0))[:3]], "swaps": len(h.get("swaps") or []) or None}
    return {k: v for k, v in out.items() if v is not None}


def holds_of(fi):
    """A fund's line from its newest N-PORT: {n, top10 (% of net assets), top [[ticker or name, %]] (5), period, filed,
    netAssets, mappedPct, derivPct}."""
    if not fi:
        return None
    top = [x for x in fi.get("top") or [] if isinstance(x, (list, tuple)) and len(x) >= 2]
    out = {"n": fi.get("n"), "top10": round(sum(float(x[1] or 0) for x in top), 1) if top else None,
           "top": [[x[0], x[1]] for x in top[:5]], "period": fi.get("period"), "filed": fi.get("filed"),
           "netAssets": fi.get("netAssets"), "mappedPct": fi.get("mappedPct"), "derivPct": fi.get("derivPct")}
    return {k: v for k, v in out.items() if v not in (None, [])}


def web_context(nodes, holders, today):
    """z290: data/web/context.json's rows - for each company, the web in a few numbers the bot can record on a trade:
    links (money links), loops, backToRev (commitments back / revenue), n5 / sum5 (5%+ holders, their % within the main
    class), d13 (13D filers on file) and d13new [filer, filed, %] (one filed in the last 30 days), cust [name, ticker, %]
    (the largest customer its 10-K names, % of revenue), namedBy (other 10-Ks naming it as a customer), china / taiwan
    (% of revenue), etfPct (% of its shares the books' ETFs hold), chains. Absent = none on file."""
    cut = (today - timedelta(days=30)).isoformat()
    out = {}
    for t, n in nodes.items():
        if n.get("kind") == "private":
            continue
        c = {}
        mo, ci, own = n.get("money") or {}, n.get("circularity") or {}, n.get("own") or {}
        if mo.get("edges"):
            c["links"] = len(mo["edges"])
        if ci.get("loops"):
            c["loops"] = ci["loops"]
        if ci.get("committedBackToRevenue") is not None:
            c["backToRev"] = ci["committedBackToRevenue"]
        if own.get("n5"):
            c["n5"], c["sum5"] = own["n5"], own.get("sum5")
        d13 = sorted([h for h in holders.get(t) or [] if str(h.get("kind") or "").upper() == "13D"], key=lambda h: h.get("filed") or "", reverse=True)
        if d13:
            c["d13"] = len(d13)
            if (d13[0].get("filed") or "") >= cut:
                c["d13new"] = [d13[0].get("name"), d13[0].get("filed"), d13[0].get("pct")]
        cu = [x for x in n.get("customers") or [] if x.get("pct") is not None and x.get("kind", "revenue") == "revenue"
              and not x.get("base") and not x.get("yr")]            # z354: of the whole company, this year
        if cu:
            top = max(cu, key=lambda x: x["pct"])
            c["cust"] = [top.get("name"), top.get("t"), top["pct"]]
        if n.get("customerOf"):
            c["namedBy"] = len(n["customerOf"])
        g = n.get("geo") or {}
        for k in ("china", "taiwan"):
            if g.get(k) is not None:
                c[k] = g[k]
        if (n.get("etf") or {}).get("pct") is not None:
            c["etfPct"] = n["etf"]["pct"]
        if n.get("chains"):
            c["chains"] = len(n["chains"])
        if c:
            out[t] = c
    return out


def geo_key(label):
    """A region label as filed -> one of GEO_KEYS' keys, else 'other' ('China (including Hong Kong)' -> china, 'U.S.' ->
    us, 'Rest of Asia Pacific' -> other)."""
    raw = str(label or "").strip()
    if re.fullmatch(r"[A-Z]{2}", raw) and raw in _sm.COUNTRY:        # 'CN' / 'TW': the pre-z289 reader's country codes
        raw = _sm.COUNTRY[raw]
    x = re.sub(r"\s+", " ", raw.lower())
    for k, pat in GEO_KEYS:
        if re.search(pat, x):
            return k
    return "other"


def geo_of(sp):
    """z289: a company's revenue by place from its newest 10-Q / 10-K split -> ({key: % of revenue}, 'region'|'segment')
    or (None, None). The region split first; else the segments when at least two of them are places (Apple's Americas /
    Europe / Greater China / Japan / Rest of Asia Pacific). Parts (rows inside a parent) and 'Total' rows are left out; a
    split whose rows add up to more than 102 % of revenue (parents beside their parts - read before z289) is not used."""
    for kind in ("region", "segment"):
        rows = [r for r in ((sp or {}).get(kind) or []) if not r.get("in") and not r.get("total") and r.get("share") is not None]
        keys = [geo_key(r.get("label")) for r in rows]
        if not rows or (kind == "segment" and sum(1 for k in keys if k != "other") < 2):
            continue
        if sum(float(r["share"]) for r in rows) > 102:
            continue                                 # parents and parts not told apart (a pre-z289 read): not added up
        out = {}
        for r, k in zip(rows, keys):
            out[k] = round(out.get(k, 0) + float(r["share"]), 1)
        return out, kind
    return None, None


def shard_of(t):
    """'AAPL' -> 'a', '7203.T' -> '7', '^GSPC' -> '_' (the management score's shards, the same rule)."""
    c = str(t or "_")[:1].lower()
    return c if c.isascii() and c.isalnum() else "_"


def write_about(about, asof, out_dir):
    """z288: data/web/about/<shard>.json - {asOf, build, about: {T: {p: Item 1's opening, f: filed, per: period, u: the
    10-K}}}; a shard is rewritten only when a profile in it changed (no daily churn). -> shards written"""
    d = Path(out_dir) / "about"
    d.mkdir(parents=True, exist_ok=True)
    n = 0
    for sh, rows in sorted(about.items()):
        p = d / f"{sh}.json"
        try:
            if (json.loads(p.read_text()) or {}).get("about") == rows:
                continue
        except Exception:
            pass
        p.write_text(json.dumps({"asOf": asof, "build": BUILD, "about": rows}, separators=(",", ":"), ensure_ascii=False))
        n += 1
    return n


def backlog_view(edges, facts):
    """z198 - for each company that tracked buyers have committed to: the commitments in our web vs the backlog it
    reports (RPO), and vs a year's revenue. A commitment from a buyer that is itself funded by this company (or by its
    suppliers) is the circular part of the backlog. Indicative: an announced commitment may not be in RPO yet (signed
    later, conditional, capacity-based), so a share above 100 % means 'announced beyond what's booked'.
    -> {ticker: {"commitIn": $, "commitGW", "from": [...], "rpo", "rpoEnd", "shareOfRpo", "yearsOfRevenue"}}"""
    out = {}
    for e in edges:
        if e.get("type") != "commits":
            continue
        b = out.setdefault(e["to"], {"commitIn": 0.0, "commitGW": 0.0, "from": []})
        b["commitIn"] += e.get("amountUSD") or 0.0
        b["commitGW"] += e.get("gw") or 0.0
        b["from"].append({"buyer": e["from"], "usd": e.get("amountUSD"), "gw": e.get("gw"), "edge": e["id"]})
    for t, b in out.items():
        f = facts.get(t) or {}
        rpo, rev = f.get("rpo"), f.get("rev")
        b["rpo"] = rpo
        b["shareOfRpo"] = round(b["commitIn"] / rpo, 3) if rpo and b["commitIn"] else None
        b["yearsOfRevenue"] = round(b["commitIn"] / rev, 2) if rev and b["commitIn"] else None
        b["commitIn"] = b["commitIn"] or None
        b["commitGW"] = b["commitGW"] or None
    return out


def ipo_events(ipo_cfg, today, horizon=400):
    ev = []
    for t, v in ((ipo_cfg or {}).get("ipos") or {}).items():
        for e in v.get("events") or []:
            d = e.get("date")
            days = None
            if d:
                try:
                    days = (date.fromisoformat(d) - today).days
                except ValueError:
                    continue
                if days < -5 or days > horizon:
                    continue
            ev.append(dict(e, ticker=t, name=v.get("name"), daysAway=days))
    ev.sort(key=lambda e: (e["daysAway"] is None, e["daysAway"] if e["daysAway"] is not None else 0))
    return ev


def chain_index(chains):
    """ticker -> [[chain id, stage, confidence, role]]"""
    out = {}
    for ch in chains:
        for key, st in STAGES:
            for m in ch.get(key) or []:
                t = str(m.get("ticker") or "").upper()
                if t:
                    out.setdefault(t, []).append([ch["id"], st, m.get("confidence"), m.get("role")])
    return out


def build(today=None, books=None, sec_dir=None, universe=None, ratings=None, funds_dir=None):
    today = today or date.today()
    chains_doc = _read(CFG / "supply_chains.json", {}) or {}
    chains = chains_doc.get("chains") or []
    rel = _read(CFG / "web_relationships.json", {}) or {}
    ipo_cfg = _read(CFG / "ipo_watch.json", {}) or {}
    books = books if books is not None else {}
    facts = sec_facts(sec_dir or DATA / "sec", today)
    idxw = index_weights(universe if universe is not None else _read(DATA / "earnings" / "universe.json", {}))
    rt = (ratings or {}).get("ratings") if isinstance(ratings, dict) else None
    edges = list(rel.get("edges") or [])
    # z199: 5 %+ stakes from Schedule 13D / 13G - corporate cross-ownership straight from the filings
    so = sec_owners(sec_dir or DATA / "sec", today)
    f_held, f_idx = funds_view(funds_dir)                              # z290: z287's N-PORT read (data/funds)
    holders, stakes, profiles, ciks = so["holders"], so["stakes"], so["profiles"], so["ciks"]
    curated_names = {x for e in edges for x in (e["from"], e["to"])}
    f_edges, f_confirmed = filing_edges(holders, ciks, edges, books, curated_names, stakes)
    edges += f_edges
    # z199: corporate 13F holdings, CUSIPs mapped with the map the SEC run builds from the same filings
    cu_map = _read(Path(sec_dir or DATA / "sec") / "cusips.json", {}) or {}
    cus = cu_map.get("byCusip") or {}
    f13e, f13_att = f13_edges(so["f13"], cus, ciks, books, edges, curated_names, so["shares"], cu_map.get("doubt"))
    edges += f13e
    one_class = _pick_by_cik(ciks, curated_names, set(books))         # z200: GOOG / GOOGL - one carries the holder summary
    # z288: who buys from whom, named in the 10-Ks
    pick = lambda t: one_class.get(ciks.get(t), t) if ciks.get(t) else t       # noqa: E731
    border = {b: i for i, b in enumerate(BOOKS)}
    prefer = lambda ts: sorted(ts, key=lambda t: (t not in curated_names, t not in ciks, border.get((books.get(t) or {}).get("book"), 9), t))[0]   # noqa: E731
    nidx = name_index(books, rel.get("entities") or {}, profiles, so["secNames"],
                      (_read(CFG / "company_aliases.json", {}) or {}).get("aliases") or {}, pick, prefer)
    known = {c for c in nidx if c}                                  # z293: a 10-K block kept by an older reader, made over
    for t in list(so["k10"]):
        own = [x for x in ((books.get(t) or {}).get("name"), so["secNames"].get(t)) if x]
        so["k10"][t] = _sm.k10_refresh(so["k10"][t], known=known, tickers=set(books), company=(own[0].split()[0] if own else t), names=own)
    k10e, k10_conf, k10_lists = customer_edges(so["k10"], nidx, books, edges, facts, pick)
    edges += k10e
    loops = find_loops(edges)
    circ = circularity(edges, loops, facts)
    backlog = backlog_view(edges, facts)
    cidx = chain_index(chains)
    ipos = ipo_events(ipo_cfg, today)
    # nodes: every ticker in the books + every web / chain participant
    tickers = set(books) | set(cidx) | {e["from"] for e in edges} | {e["to"] for e in edges}
    ents = rel.get("entities") or {}
    notes = rel.get("nodeNotes") or {}
    nodes = {}
    for t in sorted(tickers):
        b = books.get(t) or {}
        ent = ents.get(t) or {}
        nm = b.get("name") or ent.get("name")                      # z348: 'CDNS', 'FITB' … outside the books had no name: the SEC's
        nm = nm if nm and nm.upper() != t else _sm.company_display(so["secNames"].get(t)) or nm
        n = {"name": nm or t, "sector": b.get("sector") or ent.get("sector"),
             "industry": b.get("industry") or ent.get("industry"), "book": b.get("book"), "kind": ent.get("kind") or ("fund" if b.get("isEtf") else "public" if b else "outside the books")}
        if b.get("mc"):
            n["mc"] = b["mc"]
        if cidx.get(t):
            n["chains"] = cidx[t]
        if facts.get(t):
            n["facts"] = facts[t]
        if idxw.get(t):
            n["idx"] = idxw[t]
        if rt and isinstance(rt.get(t), dict):
            n["rating"] = {"r": rt[t].get("r"), "n": rt[t].get("n")}
        mine = [e for e in edges if t in (e["from"], e["to"])]
        if mine:
            n["money"] = {"owns": sum(1 for e in mine if e["type"] == "owns" and e["from"] == t),
                          "ownedBy": sum(1 for e in mine if e["type"] == "owns" and e["to"] == t),
                          "funds": sum(1 for e in mine if e["type"] == "funds" and e["from"] == t),
                          "commitsOutUSD": sum(e.get("amountUSD") or 0 for e in mine if e["type"] == "commits" and e["from"] == t) or None,
                          "commitsInUSD": sum(e.get("amountUSD") or 0 for e in mine if e["type"] == "commits" and e["to"] == t) or None,
                          "edges": [e["id"] for e in mine]}
        if circ.get(t):
            n["circularity"] = {k: circ[t][k] for k in ("investedUSD", "committedBackUSD", "committedBackGW", "committedBackToRevenue", "loops")}
        if backlog.get(t):
            n["backlog"] = backlog[t]
        if notes.get(t):
            n["notes"] = notes[t]
        pf = profiles.get(t) or {}
        if pf.get("sic"):
            n["sic"] = [pf.get("sic"), pf.get("sicDescription")]
        if pf.get("formerNames"):
            n["formerNames"] = [f.get("name") for f in pf["formerNames"]][:3]
        hs = [h for h in holders.get(t) or [] if (h.get("pct") or 0) >= 5]
        if hs and one_class.get(ciks.get(t)) not in (None, t):
            hs = []                                                   # the other share class: summarised once, on the chosen ticker
        if hs:
            cls = {}
            for h in hs:                                # sum within one class: the one most holders filed on
                cls[h.get("cusip") or ""] = cls.get(h.get("cusip") or "", 0) + 1
            main = max(cls, key=cls.get)
            n["own"] = {"n5": len(hs), "sum5": round(sum(h.get("pct") or 0 for h in hs if (h.get("cusip") or "") == main), 1),
                        "top": [hs[0].get("name"), hs[0].get("pct")]}
        st = [h for h in stakes.get(t) or [] if (h.get("pct") or 0) >= 5]
        if st:
            n["stakes"] = {"n5": len(st), "top": [st[0].get("issuer"), st[0].get("pct")]}
        f3 = so["f13"].get(t)
        if f3:
            n["f13"] = {"period": f3.get("period"), "n": f3.get("n"), "total": f3.get("total")}
        for key, val in (k10_lists.get(t) or {}).items():         # z288: customers / suppliers / groups / named by / Item 1
            n[key] = val
        etf = etf_of(f_held.get(t))                                # z290: the books' ETFs holding it / a fund's holdings
        if etf:
            n["etf"] = etf
        hold = holds_of(f_idx.get(t))
        if hold:
            n["holds"] = hold
        sg = so["split"].get(t)                                    # z289: where the revenue comes from
        if sg:
            g, src = geo_of(sg["split"])
            if g:
                n["geo"], n["geoOf"] = g, [sg.get("form"), sg.get("period"), src]
            for kind, key in (("segment", "segN"), ("product", "prodN")):
                k_rows = [r for r in sg["split"].get(kind) or [] if not r.get("in") and not r.get("total")]
                if k_rows:
                    n[key] = len(k_rows)
        up = [e for e in ipos if e["ticker"] == t]
        if up:
            n["ipo"] = up
        nodes[t] = n
    in_books = set(books)
    missing = sorted(t for t in cidx if books and t not in in_books and t.replace(".", "").isalnum() and "." not in t)
    asof = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    money = {"asOf": asof, "build": BUILD, "types": rel.get("types"), "sources": rel.get("sources"), "entities": ents,
             "edges": edges, "loops": loops, "circularity": circ, "backlog": backlog, "nodeNotes": notes,
             "names": {t: nodes[t]["name"] for t in nodes if any(t in (e["from"], e["to"]) for e in edges)},
             "sectors": {t: nodes[t].get("sector") for t in nodes if any(t in (e["from"], e["to"]) for e in edges)}}
    stats = {"tickers": len(nodes), "inBooks": len(in_books), "withChains": sum(1 for t in nodes if nodes[t].get("chains")),
             "withFacts": sum(1 for t in nodes if nodes[t].get("facts")), "withIndexWeight": sum(1 for t in nodes if nodes[t].get("idx")),
             "chains": len(chains), "subsectorChains": sum(1 for c in chains if c.get("level") == "subsector"),
             "moneyEdges": len(edges), "filingEdges": len(f_edges), "filingConfirmed": f_confirmed,
             "withHolders": len(holders), "withStakes": len(stakes), "withSic": sum(1 for t in nodes if nodes[t].get("sic")),
             "f13Filers": len(so["f13"]), "f13Edges": len(f13e), "f13Attached": f13_att, "cusipsMapped": len(cus),
             "k10Read": len(so["k10"]), "k10NamingCustomers": sum(1 for k in so["k10"].values() if k.get("customers")),
             "customerNames": sum(len(k.get("customers") or []) for k in so["k10"].values()),
             "customerNamesMapped": sum(1 for L in k10_lists.values() for c in (L.get("customers") or []) + (L.get("suppliers") or []) if c.get("t")),
             "customerEdges": len(k10e), "customerConfirmed": k10_conf,
             "withSplits": len(so["split"]), "withGeo": sum(1 for t in nodes if nodes[t].get("geo")),
             "withChinaRevenue": sum(1 for t in nodes if (nodes[t].get("geo") or {}).get("china")),
             "etfHeld": sum(1 for t in nodes if nodes[t].get("etf")), "fundsRead": sum(1 for t in nodes if nodes[t].get("holds")),
             "loops": len(loops), "chainNamesNotInBooks": missing}
    about = {}                                                       # z288: Item 1's opening per company, sharded for the app
    for t, k in so["k10"].items():
        if k.get("profile"):
            about.setdefault(shard_of(t), {})[t] = {x: y for x, y in (("p", k["profile"]), ("f", k.get("filed")), ("per", k.get("period")),
                                                                      ("u", k.get("url"))) if y}
    ctx = web_context(nodes, so["holders"], today)                   # z290: the web, compact, for the bot
    stats["contextRows"] = len(ctx)
    return {"nodes": {"asOf": asof, "build": BUILD, "stats": stats, "nodes": nodes},
            "about": about,
            "context": {"asOf": asof, "build": BUILD,
                        "note": ("Per company, the Business Web in a few numbers (z290) - TRAPP2-BOT records it on each trade as "
                                 "webAtEntry and grades it on closed trades; no decision reads it. links: money links · loops · "
                                 "backToRev: commitments back from companies it funds or owns / one year's revenue · n5 / sum5: "
                                 "5%+ holders and their % in the main class · d13: 13D filers on file · d13new: [filer, filed, %] "
                                 "within 30 days · cust: [the largest customer its 10-K names, its ticker, % of revenue] · "
                                 "namedBy: other 10-Ks naming it as a customer · china / taiwan: % of revenue (newest 10-Q / 10-K) "
                                 "· etfPct: % of its shares the books' ETFs hold (N-PORT) · chains: supply chains it is in."),
                        "ctx": ctx},
            "money": money,
            # z348: the share of revenue from the United States, as filed - a small file for the valuation page (z351), which
            # took 30 % abroad for every company
            "geo": {"asOf": asof, "build": BUILD, "note": "us: ticker -> [% of revenue from the United States, form, period] (newest 10-Q / 10-K that splits it)",
                    "us": {t: [n["geo"]["us"]] + n["geoOf"][:2] for t, n in nodes.items() if (n.get("geo") or {}).get("us") is not None}},
            "chains": {"asOf": asof, "build": BUILD, "note": chains_doc.get("note"), "chains": chains},
            "ipo": {"asOf": asof, "build": BUILD, "note": ipo_cfg.get("note"), "events": ipos, "ipos": ipo_cfg.get("ipos") or {}},
            "stats": stats}


def main():
    today = date.fromisoformat(os.environ["WEB_NOW"]) if os.environ.get("WEB_NOW") else datetime.now(timezone.utc).date()
    books = load_books()
    ratings = _get_json(f"{RAW}/TRAPP2-CREDIT/main/data/ratings.json")
    out = build(today, books, DATA / "sec", None, ratings, funds_dir=DATA / "funds")
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ("nodes", "money", "chains", "ipo", "context", "geo"):
        (OUT / f"{name}.json").write_text(json.dumps(out[name], separators=(",", ":"), default=str))
    n_about = write_about(out["about"], out["nodes"]["asOf"], OUT)                 # z288
    s = out["stats"]
    print(f"about (10-K Item 1): {sum(len(v) for v in out['about'].values())} companies in {len(out['about'])} shards, {n_about} rewritten")
    print(f"business web {today}: {s['tickers']} tickers ({s['inBooks']} in the books) · {s['withChains']} placed in {s['chains']} chains "
          f"({s['subsectorChains']} subsector) · {s['withFacts']} with SEC facts · {s['withIndexWeight']} with index weights · "
          f"{s['moneyEdges']} money edges ({s['filingEdges']} from 13D / 13G filings, {s['filingConfirmed']} curated confirmed by one; "
          f"{s['withHolders']} companies with 5 %+ holders on file; {s['f13Edges']} from {s['f13Filers']} corporate 13Fs, "
          f"{s['f13Attached']} attached; {s['cusipsMapped']} CUSIPs mapped; {s['customerEdges']} from 10-K customers - "
          f"{s['customerNamesMapped']} of {s['customerNames']} names mapped in {s['k10NamingCustomers']} 10-Ks naming any, "
          f"{s['customerConfirmed']} curated confirmed), {s['loops']} loops · z289: {s['withSplits']} companies with revenue splits, "
          f"{s['withGeo']} with revenue by place ({s['withChinaRevenue']} report China) · z290: {s['etfHeld']} companies held by the "
          f"books' ETFs, {s['fundsRead']} funds' holdings, context.json {s['contextRows']} rows")
    for L in out["money"]["loops"]:
        print("  loop:", " -> ".join(L["path"]), L["edges"])
    if s["chainNamesNotInBooks"]:
        print(f"  chain names not in any book ({len(s['chainNamesNotInBooks'])}): {' '.join(s['chainNamesNotInBooks'])}")
    for e in out["ipo"]["events"][:8]:
        print(f"  ipo: {e['ticker']} {e.get('date') or e.get('rule')} {e['kind']} - {e['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
