#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fetch_nport.py
#
#  z287 - #21 BUSINESS WEB, P3: ETF LOOK-THROUGH FROM SEC FORM N-PORT (owner 11-19: "each ticker inside an ETF is
#  weighted"). Every registered fund - mutual fund or ETF, unit investment trusts that are ETFs too (SPY, QQQ, DIA) -
#  reports its whole portfolio to the SEC each quarter on Form N-PORT (the public NPORT-P, ~60 days after the quarter):
#  every holding's value, share count, % of net assets, asset category and identifiers, and every derivative with its
#  notional and the reference it tracks. This reads the newest one for each fund in the books and writes:
#    data/funds/<T>.json        - the fund: the filing (period, filed, link), net assets, asset mix, derivatives (a
#                                 leveraged / inverse fund's swaps and futures by the reference they track, long or
#                                 short, as % of net assets), and its holdings - mapped to the books' tickers by the
#                                 fund's own ticker, else CUSIP / ISIN through data/sec/cusips.json (13D / 13G) and the
#                                 CUSIPs learned here - weights as the fund filed them
#    data/funds/index.json      - every fund in the books: read (summary + top 10), or why not (no N-PORT: a commodity
#                                 pool or grantor trust - GLD, SLV, USO, IBIT, UVXY … file 10-K / 10-Q, not N-PORT)
#    data/funds/held/<l>.json   - the other way: each company, the books' funds holding it (weight in the fund, value,
#                                 shares, period) and, with the SEC share count (data/sec/shares.json), how much of the
#                                 company they hold together; plus exposure the leveraged funds hold through swaps
#    data/funds/cusips.json     - CUSIP -> ticker pairs learned from filings that give both (only unambiguous ones)
#    data/funds/_run.json       - this run: what was asked and read, when each fund's list was last asked (the only file
#                                 rewritten every run - the others change when a fund's filing does)
#  Which fund is which: the SEC's fund ticker list (company_tickers_mf.json: ticker -> trust CIK, series, class); a fund
#  with no series there (a unit investment trust: SPY, QQQ, DIA) is read under its own CIK (data/sec/<T>.json) and only
#  when the filing's registrant name is the fund's. Filing lists come from EDGAR's company browse (the series ID as the
#  CIK, atom - the HTML table when the atom gives nothing). Each filing is read once (the fund file keeps its
#  accession); a fund's list is asked again after 20 hours. NPORT_DOCS documents a run (40), NPORT_LISTS lists (150).
#  Weights are the fund's own pctVal (% of net assets); a derivative's pctVal is its mark-to-market, so its exposure is
#  its notional over net assets, kept apart. Nothing is guessed: an unmapped holding keeps its name and identifier.
#  Env: SEC_USER_AGENT (required to fetch), NPORT_DOCS, NPORT_LISTS, NPORT_OFFLINE=1 (tests).
#
#  z293 (live check #942, the 12-24 07:05 ET run): a unit investment trust's N-PORT names its series 'N/A' - the name
#  check now reads the registrant then (DIA was refused as 'another fund's (N/A)'; SPY would have been), and the funds
#  refused that way are asked again at once. A share holding with no ticker on file and no CUSIP the maps know (IVV:
#  Microsoft, Broadcom, Meta - 51 % of IVV mapped, MSFT 'held' 0.012 %) maps by the issuer's name when exactly one
#  company in the books has that name (sec_more.name_core - 'Microsoft Corp.' = 'Microsoft Corporation'); two listings
#  under one name (Alphabet's GOOGL / GOOG) stay unmapped. Only a US / Canadian CUSIP's row, or an ISIN held in US
#  dollars (Linde, Eaton, Seagate: Irish companies listed in New York) - never a local foreign share for an ADR (TSMC in
#  Taiwan dollars) - and the pair is kept (data/funds/cusips.json byName) so the CUSIP maps it from then on. The funds
#  already on file are mapped again from their own rows - nothing fetched; their rows carry no currency (ver 1), so
#  VERSION 2 rows keep it (col 11, 'currency') and the funds on file are read once more as the run's budget allows.
# ============================================================
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sec_more as _sm                                                   # noqa: E402 - z293: name_core

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "funds"
NODES = DATA / "web" / "nodes.json"
SEC_DIR = DATA / "sec"
UA = (os.environ.get("SEC_USER_AGENT") or "").strip()
DOCS = int(os.environ.get("NPORT_DOCS", "40"))
LISTS = int(os.environ.get("NPORT_LISTS", "150"))
RECHECK_H = 20
MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"
BROWSE = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=NPORT-P&dateb=&owner=include&count=10"
ARCH = "https://www.sec.gov/Archives/edgar/data"
TOP_ROWS = 1000                  # holdings kept per fund by weight; beyond them only the ones the books trade
KEEP_ROWS = 3000                 # … up to this many rows in all; the rest summed
BUILD, VERSION = "z287", 3         # z293: ver 2 rows keep the holding's currency (col 11); z348: ver 3 a foreign listing's ticker
#                                    isn't the US company's (own_ticker) - funds on file read once more each time

PAIR_RULES = 2                   # z348: the rules data/funds/cusips.json's pairs were learned by (own_ticker, name_map)

CAT = {"EC": "equity", "EP": "preferred", "DBT": "debt", "ABS-MBS": "mortgage-backed", "ABS-APCP": "asset-backed CP",
       "ABS-CBDO": "CDO / CBO", "ABS-O": "asset-backed", "DCO": "commodity derivative", "DCR": "credit derivative",
       "DE": "equity derivative", "DFE": "FX derivative", "DIR": "rate derivative", "DO": "other derivative", "SN": "structured note",
       "LON": "loan", "RA": "repo", "STIV": "cash / short-term vehicle", "COMM": "commodity", "RE": "real estate", "OTHER": "other"}
DERIV = ("DCO", "DCR", "DE", "DFE", "DIR", "DO")
RATE_WORDS = re.compile(r"\b(?:SOFR|LIBOR|OBFR|FED\s*FUNDS|EFFR|T-?BILL|TREASURY\s+BILL|SONIA|ESTR|EURIBOR|FIXED)\b", re.I)


def log(*a):
    print("[nport]", *a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(url):
    if os.environ.get("NPORT_OFFLINE") == "1":
        raise OSError("offline")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=120) as r:
        b = r.read()
    time.sleep(0.12)                                     # the SEC's fair-access limit is 10 requests a second
    return b


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def write(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))


def _num(v):
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------- who is which fund
def mf_map(doc):
    """company_tickers_mf.json ({"fields": [...], "data": [[...]]}) -> {TICKER: (cik, seriesId, classId)}."""
    out = {}
    if not isinstance(doc, dict):
        return out
    f = doc.get("fields") or []
    try:
        ic, iser, icl, isym = f.index("cik"), f.index("seriesId"), f.index("classId"), f.index("symbol")
    except ValueError:
        return out
    for row in doc.get("data") or []:
        try:
            t = str(row[isym]).strip().upper()
            out.setdefault(t, (int(row[ic]), str(row[iser] or "") or None, str(row[icl] or "") or None))
        except Exception:
            continue
    return out


def book_funds(nodes, mf):
    """The tickers to look through: every fund in the Business Web (kind 'fund') and any book ticker the SEC lists as
    a fund class. -> sorted list."""
    nd = (nodes or {}).get("nodes") or {}
    return sorted(t for t, n in nd.items() if (n or {}).get("kind") == "fund" or t in mf)


def norm_ticker(s):
    """A fund's own ticker for a holding ('AAPL', 'BRK/B', 'BRK.B', 'AAPL UW', 'TSLA US Equity') -> the books' form."""
    s = str(s or "").strip().upper()
    if not s or s in ("N/A", "NA", "NONE", "0"):
        return None
    s = s.split()[0]
    s = s.replace("/", "-").replace(".", "-")
    return s if re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", s) else None


def cusip_of(cusip, isin):
    """A 9-character CUSIP from the CUSIP field, else from a US / CA ISIN (the CUSIP is characters 3-11)."""
    c = str(cusip or "").strip().upper()
    if re.fullmatch(r"[0-9A-Z]{8}[0-9]", c) and c != "000000000":
        return c
    i = str(isin or "").strip().upper()
    if re.fullmatch(r"(US|CA)[0-9A-Z]{9}[0-9]", i):
        c = i[2:11]
        return c if c != "000000000" else None
    return None


def us_id(h):
    """A US / Canadian security number: a CUSIP that starts with a digit (a letter: a foreign issuer's CINS), or a US / CA ISIN."""
    return bool(re.match(r"[0-9]", str(h.get("cusip") or ""))) or bool(re.match(r"US|CA", str(h.get("isin") or "").upper()))


def own_ticker(h, universe, nodes=None):
    """z348: the ticker the fund itself gives, when it is the book company's. A foreign share carries its home ticker: JETS'
    'AIR' is Airbus (not AAR Corp.), its 'IAG' the airline group (not IAMGOLD), CIBR's 'ATO' Atos (not Atmos Energy). So with a
    foreign number the names must agree - and where the books have no name to compare, the line must be in US dollars."""
    own = norm_ticker(h.get("sym"))
    if not own or own not in universe:
        return None
    if us_id(h) or not nodes:
        return own
    same = _sm.same_company(h.get("name") or h.get("title"), (nodes.get(own) or {}).get("name"), own)
    return own if same or (same is None and h.get("cur") == "USD") else None


def map_ticker(h, universe, cus, names=None, nodes=None, doubt=None):
    """The book ticker for one holding, or None: its own ticker when the books have it (own_ticker), else its CUSIP through
    the maps (a CUSIP that maps to several tickers only when the fund's own ticker picks one of them; z348: a doubtful one -
    data/sec/cusips.json 'doubt' - only when the issuer's name agrees), else (z293) a share holding's issuer name when
    exactly one company in the books has it (names: name core -> ticker, None when two). z348: a currency forward, a rate or
    credit swap has no company ('INR/USD FWD' was Infinity Natural Resources, 'PEN/USD FWD' Penumbra)."""
    if h.get("cat") in DERIV and h.get("cat") != "DE":
        return None
    own = own_ticker(h, universe, nodes)
    if own:
        return own
    own, c = norm_ticker(h.get("sym")), h.get("cusip")
    v = cus.get(c) if c else None
    if isinstance(v, list):
        v = [x for x in v if x in universe]
        v = own if own in v else (v[0] if len(v) == 1 else None)
    if v in universe:
        return v
    for d in [(doubt or {}).get(c)] if c else []:
        for x in d if isinstance(d, list) else [d]:
            if x in universe and _sm.same_company(h.get("name") or h.get("title"), ((nodes or {}).get(x) or {}).get("name"), x):
                return x
    return by_name(h, universe, names)


def name_map(nodes):
    """z293: {name core: ticker} over the books' companies (funds left out); a core two tickers answer to -> None."""
    out = {}
    for t, n in ((nodes or {}).get("nodes") or {}).items():
        if (n or {}).get("kind") == "fund":
            continue
        nm = (n or {}).get("name")
        if str(nm or "").upper() == t:                       # z348: the books only have its ticker: 'CSL Ltd' of Australia and
            continue                                         # Belgium's 'UCB SA' became Carlisle (CSL) and United Community Banks
        c = _sm.name_core(nm)
        if len(c) >= 3:
            out[c] = t if c not in out else (None if out[c] != t else t)
    return out


def by_name(h, universe, names):
    """z293: a share holding (EC / EP, counted in shares) with a US / Canadian CUSIP - or an ISIN held in US dollars
    (Linde plc, Eaton: Irish companies listed in New York) -> the one book company with its issuer's name, else None."""
    if not names or h.get("cat") not in ("EC", "EP") or h.get("deriv"):
        return None
    if not h.get("cusip") and not (h.get("isin") and h.get("cur") == "USD"):
        return None                                       # a local foreign share (TWD, JPY …) is not the US listing's ADR
    if h.get("units") not in (None, "NS") or "CVR" in str(h.get("cusip") or "").upper():
        return None                                       # z348: a contingent value right (CUSIP '009CVR044') isn't the buyer's share
    t = names.get(_sm.name_core(h.get("name") or h.get("title")))
    return t if t and t in universe else None


# ---------------------------------------------------------------------------------------------- filing lists
def list_filings(page):
    """EDGAR company browse (atom or HTML) -> [(filed, acc, form, cik)] NPORT-P / NPORT-P/A, newest first."""
    s = page.decode("utf-8", "replace") if isinstance(page, (bytes, bytearray)) else str(page or "")
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", s, re.S):
        acc = re.search(r"<accession-number>\s*([\d-]{20})\s*</accession-number>", e)
        fd = re.search(r"<filing-date>\s*(\d{4}-\d{2}-\d{2})\s*</filing-date>", e)
        ft = re.search(r"<filing-type>\s*([^<]+?)\s*</filing-type>", e)
        href = re.search(r"/Archives/edgar/data/(\d+)/", e)
        if acc and fd and ft and ft.group(1).startswith("NPORT-P"):
            out.append((fd.group(1), acc.group(1), ft.group(1), int(href.group(1)) if href else None))
    if not out:                                          # the HTML table: one <tr> per filing
        for row in re.split(r"<tr[\s>]", s)[1:]:
            ft = re.search(r"<td[^>]*>\s*(NPORT-P(?:/A)?)\s*</td>", row)
            href = re.search(r"/Archives/edgar/data/(\d+)/(\d{18})/(\d{10}-\d{2}-\d{6})-index\.html?", row)
            fd = re.search(r"<td[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</td>", row)
            if ft and href and fd:
                out.append((fd.group(1), href.group(3), ft.group(1), int(href.group(1))))
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: (r[0], r[1]), reverse=True):
        if r[1] not in seen:
            seen.add(r[1])
            uniq.append(r)
    return uniq


# ---------------------------------------------------------------------------------------------- the N-PORT document
def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _kid(el, name):
    if el is None:
        return None
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _txt(el, name):
    c = _kid(el, name)
    return (c.text or "").strip() if c is not None and c.text else None


def _find(el, name):
    """The first descendant called name (any namespace)."""
    if el is None:
        return None
    for c in el.iter():
        if _local(c.tag) == name:
            return c
    return None


def _deriv(inv, universe):
    di = _kid(inv, "derivativeInfo")
    if di is None:
        return None
    d = next(iter(di), None)
    if d is None:
        return None
    kind = _local(d.tag)
    notional = _num(_txt(d, "notionalAmt"))
    if notional is None:
        nn = [_num(x.text) for x in d.iter() if _local(x.tag) == "notionalAmt"]
        nn = [x for x in nn if x is not None]
        notional = sum(nn) if nn else None
    ref_el = _find(d, "descRefInstrmnt")
    ref, ref_t = None, None
    if ref_el is not None:
        ib = _find(ref_el, "indexBasketInfo")
        if ib is not None:
            ident = _txt(ib, "indexIdentifier")
            nm = _txt(ib, "indexName")
            ref = (ident if ident and ident.upper() != "N/A" else None) or (nm if nm and nm.upper() != "N/A" else None)
            ref_t = norm_ticker(ident) if ident else None
        oth = _find(ref_el, "otherRefInst")
        if oth is not None:
            ids = _find(oth, "identifiers")
            tk = _find(ids, "ticker") if ids is not None else None
            ref_t = ref_t or (norm_ticker(tk.get("value")) if tk is not None else None)
            ref = ref or _txt(oth, "issueTitle") or _txt(oth, "issuerName")
    if ref_t and ref_t not in universe:
        ref_t = None
    sign = None
    pay = (_txt(d, "payOffProf") or "").lower()
    if pay.startswith("long"):
        sign = 1
    elif pay.startswith("short"):
        sign = -1
    elif kind == "swapDeriv":
        rec = _kid(d, "floatingRecDesc")
        pmt = _kid(d, "floatingPmntDesc")
        ri = (rec.get("floatingRtIndex") if rec is not None else "") or ""
        pi = (pmt.get("floatingRtIndex") if pmt is not None else "") or ""
        if ri and not RATE_WORDS.search(ri) and (RATE_WORDS.search(pi) or _kid(d, "fixedPmntDesc") is not None):
            sign = 1                                     # receives the reference's return, pays a rate
        elif pi and not RATE_WORDS.search(pi) and (RATE_WORDS.search(ri) or _kid(d, "fixedRecDesc") is not None):
            sign = -1                                    # pays the reference's return: short it
    return {"kind": kind, "cat": d.get("derivCat"), "notional": notional, "ref": ref, "refT": ref_t, "sign": sign}


def parse_nport(xml_bytes, universe=frozenset()):
    """primary_doc.xml of an NPORT-P -> {reg, regCik, series, seriesName, period, fyEnd, netAssets, totAssets, rows}."""
    root = ET.fromstring(xml_bytes)
    gi = _find(root, "genInfo")
    fi = _find(root, "fundInfo")
    out = {"reg": _txt(gi, "regName"), "regCik": _txt(gi, "regCik"), "series": _txt(gi, "seriesId"),
           "seriesName": _txt(gi, "seriesName"), "period": _txt(gi, "repPdDate"), "fyEnd": _txt(gi, "repPdEnd"),
           "final": _txt(gi, "isFinalFiling"), "netAssets": _num(_txt(fi, "netAssets")), "totAssets": _num(_txt(fi, "totAssets")),
           "rows": []}
    inv_all = _find(root, "invstOrSecs")
    for inv in (inv_all if inv_all is not None else []):
        if _local(inv.tag) != "invstOrSec":
            continue
        ids = _kid(inv, "identifiers")
        isin = sym = other = None
        if ids is not None:
            for c in ids:
                n = _local(c.tag)
                if n == "isin":
                    isin = c.get("value")
                elif n == "ticker":
                    sym = c.get("value")
                elif n == "other" and not other:
                    other = c.get("value")
        cat = _txt(inv, "assetCat")
        if not cat:
            ac = _kid(inv, "assetConditional")
            cat = ac.get("assetCat") if ac is not None else None
        icat = _txt(inv, "issuerCat")
        if not icat:
            ic = _kid(inv, "issuerConditional")
            icat = ic.get("issuerCat") if ic is not None else None
        name = _txt(inv, "name")
        title = _txt(inv, "title")
        if not name or name.upper() == "N/A":
            name = title
        h = {"name": name, "title": title, "cusip": cusip_of(_txt(inv, "cusip"), isin), "isin": isin, "sym": sym, "other": other,
             "bal": _num(_txt(inv, "balance")), "units": _txt(inv, "units"), "cur": _txt(inv, "curCd"),
             "val": _num(_txt(inv, "valUSD")), "pct": _num(_txt(inv, "pctVal")), "payoff": _txt(inv, "payoffProfile"),
             "cat": cat, "icat": icat, "cty": _txt(inv, "invCountry")}
        dv = _deriv(inv, universe)
        if dv:
            h["deriv"] = dv
        out["rows"].append(h)
    return out


# ---------------------------------------------------------------------------------------------- one fund's document
def fund_doc(t, filing, parsed, universe, cus, read_at, names=None, nodes=None, doubt=None):
    """The fund's file: the filing, its mix, derivatives and mapped holdings (compact rows, heaviest first)."""
    fd, acc, form, cik = filing
    net = parsed.get("netAssets")
    rows, mix, refs = [], {}, {}
    n_mapped, mapped_pct, dn, dnot = 0, 0.0, 0, 0.0
    for h in parsed["rows"]:
        tk = map_ticker(h, universe, cus, names, nodes, doubt)
        pct = h.get("pct")
        c = h.get("cat") or "OTHER"
        m = mix.setdefault(c, [0.0, 0])
        m[0] += pct or 0.0
        m[1] += 1
        dv = h.get("deriv")
        if dv or c in DERIV:
            dn += 1
            no = abs((dv or {}).get("notional") or 0.0)
            dnot += no
            if dv:
                key = dv.get("refT") or dv.get("ref") or h.get("title") or h.get("name") or "?"
                r = refs.setdefault(key, {"ref": key, "t": dv.get("refT"), "kind": dv.get("kind"), "long": 0.0, "short": 0.0, "unk": 0.0, "n": 0})
                r["n"] += 1
                r["long" if dv.get("sign") == 1 else "short" if dv.get("sign") == -1 else "unk"] += no
        elif tk and pct is not None:
            n_mapped += 1
            mapped_pct += pct
        rows.append([tk, (h.get("name") or h.get("title") or "")[:80], h.get("cusip") or h.get("isin") or h.get("other"),
                     round(pct, 4) if pct is not None else None, round(h["val"]) if h.get("val") is not None else None,
                     round(h["bal"], 2) if h.get("bal") is not None else None, h.get("units"), c, h.get("cty"),
                     round(abs(dv["notional"])) if dv and dv.get("notional") else None, h.get("icat"), h.get("cur")])
    rows.sort(key=lambda r: -abs(r[3] or 0))
    kept = (rows[:TOP_ROWS] + [r for r in rows[TOP_ROWS:] if r[0]])[:KEEP_ROWS]
    ks = {id(r) for r in kept}
    rest = [r for r in rows if id(r) not in ks]
    deriv = None
    if dn:
        deriv = {"n": dn, "notional": round(dnot), "pctOfNet": round(dnot / net * 100, 2) if net else None,
                 "refs": sorted(([r["ref"], r["t"], r["kind"], round((r["long"] - r["short"]) / net * 100, 2) if net else None,
                                  round(r["unk"] / net * 100, 2) if net and r["unk"] else 0, r["n"]] for r in refs.values()),
                                key=lambda x: -abs(x[3] or 0) - abs(x[4] or 0))[:20]}
    return {"ticker": t, "name": parsed.get("seriesName") or parsed.get("reg"), "reg": parsed.get("reg"), "cik": cik,
            "series": parsed.get("series"), "acc": acc, "form": form, "filed": fd, "period": parsed.get("period"),
            "url": f"{ARCH}/{cik}/{acc.replace('-', '')}/primary_doc.xml",
            "index": f"{ARCH}/{cik}/{acc.replace('-', '')}/{acc}-index.htm",
            "netAssets": round(net) if net else None, "totAssets": round(parsed["totAssets"]) if parsed.get("totAssets") else None,
            "n": len(rows), "nMapped": n_mapped, "mappedPct": round(mapped_pct, 2),
            "mix": sorted(([k, CAT.get(k, k), round(v[0], 2), v[1]] for k, v in mix.items()), key=lambda x: -abs(x[2])),
            "deriv": deriv,
            "cols": ["ticker", "name", "id", "pct", "valueUSD", "balance", "units", "cat", "country", "notional", "issuerCat", "currency"],
            "rows": kept, "rest": {"n": len(rest), "pct": round(sum(r[3] or 0 for r in rest), 4)} if rest else None,
            "read": read_at, "ver": VERSION}


def summary(doc):
    """The index line for a fund read."""
    top = [[r[0] or r[1], r[3], bool(r[0])] for r in doc["rows"] if r[7] not in DERIV][:10]
    return {"name": doc.get("name"), "series": doc.get("series"), "cik": doc.get("cik"), "acc": doc.get("acc"),
            "filed": doc.get("filed"), "period": doc.get("period"), "netAssets": doc.get("netAssets"), "n": doc.get("n"),
            "mappedPct": doc.get("mappedPct"), "mix": doc.get("mix", [])[:4], "top": top,
            "derivPct": (doc.get("deriv") or {}).get("pctOfNet"), "url": doc.get("url")}


def learn_by_name(rows, universe, known, names):
    """z293: CUSIP -> ticker pairs from rows mapped by the issuer's name (a fund file's rows or a parsed filing's
    holdings), when no map says otherwise and one CUSIP never answers to two tickers. -> {cusip: ticker} new ones."""
    new = {}
    for h in rows:
        t = by_name(h, universe, names)
        c = h.get("cusip")
        if not t or not c or (c in known and known[c] != t):
            continue
        new[c] = t if new.get(c, t) == t else None
    return {c: t for c, t in new.items() if t and c not in known}


def remap(doc, universe, cus, names, nodes=None, doubt=None):
    """z293: a fund file already on disk, its unmapped share rows mapped again (CUSIP maps, then the issuer's name) -
    nothing fetched. z348: and a row mapped by the older rules loses a ticker they no longer give: a currency forward, a
    foreign listing whose name isn't the company's, a doubtful CUSIP. -> True when a row changed (nMapped / mappedPct recounted)."""
    changed = False
    for r in doc.get("rows") or []:
        if r[0]:
            idv = str(r[2] or "")
            is_us = us_id({"cusip": idv if len(idv) == 9 else None, "isin": idv if len(idv) == 12 else None})
            if (r[7] in DERIV and r[7] != "DE") or "CVR" in idv or (
                    r[7] not in DERIV and nodes and cus.get(idv) != r[0] and (not is_us or idv in (doubt or {}))
                    and _sm.same_company(r[1], (nodes.get(r[0]) or {}).get("name"), r[0]) is False):
                r[0] = None
                changed = True
        if r[0] or r[7] in DERIV:
            continue
        idv = r[2] if isinstance(r[2], str) else ""
        h = {"name": r[1], "cusip": idv if re.fullmatch(r"[0-9A-Z]{8}[0-9]", idv) else None,
             "isin": idv if re.fullmatch(r"[A-Z]{2}[0-9A-Z]{9}[0-9]", idv) else None,
             "cur": r[11] if len(r) > 11 else None, "cat": r[7], "units": r[6]}      # ver 1 rows: no currency, ISIN rows wait
        t = map_ticker(h, universe, cus, names, nodes, doubt)
        if t:
            r[0] = t
            changed = True
    if changed:
        m = [r for r in doc["rows"] if r[0] and r[7] not in DERIV and r[3] is not None]
        doc["nMapped"], doc["mappedPct"] = len(m), round(sum(r[3] for r in m), 2)
    return changed


def learn_cusips(parsed, universe, known, nodes=None):
    """CUSIP -> ticker pairs a filing gives itself (its ticker + CUSIP / ISIN), when the books have the ticker and no
    map already says otherwise. -> {cusip: ticker} new ones."""
    new = {}
    for h in parsed.get("rows") or []:
        t, c = own_ticker(h, universe, nodes), h.get("cusip")
        if not (t and c) or h.get("deriv") or h.get("cat") in DERIV:
            continue
        if c in known and known[c] != t:
            continue
        if new.get(c, t) != t:
            new[c] = None                                 # two tickers for one CUSIP in the filings: not used
            continue
        new[c] = t
    return {c: t for c, t in new.items() if t and c not in known}


def names_match(a, b):
    """The registrant on the filing is the fund the books name (for funds read under their own CIK)."""
    w = lambda s: {x for x in re.sub(r"\(R\)|\(TM\)|[^a-z0-9& ]", " ", str(s or "").lower()).split()   # noqa: E731
                   if x not in ("the", "trust", "fund", "etf", "inc", "series", "1", "shares", "state", "street")}
    A, B = w(a), w(b)
    return bool(A and B) and len(A & B) / min(len(A), len(B)) >= 0.5


# ---------------------------------------------------------------------------------------------- the other way
def held_by(fund_docs, shares, universe):
    """{company: {funds: [[fund, pct, value, shares, period], …], sharesHeld, pctOfCompany, swaps: [[fund, % of net]]}}."""
    by = {}
    for f, d in fund_docs.items():
        for r in d.get("rows") or []:
            t, pct, val, bal, units, cat = r[0], r[3], r[4], r[5], r[6], r[7]
            if not t or t == f or cat not in ("EC", "EP") or pct is None or pct <= 0:
                continue                                  # shares only - a bond of the company is not a stake in it
            e = by.setdefault(t, {"funds": [], "sharesHeld": 0.0})
            e["funds"].append([f, pct, val, bal if units == "NS" else None, d.get("period")])
            if units == "NS" and bal:
                e["sharesHeld"] += bal
        for ref, rt, kind, net_pct, unk_pct, n in ((d.get("deriv") or {}).get("refs") or []):
            if rt and rt in universe and rt != f and (net_pct or unk_pct):
                e = by.setdefault(rt, {"funds": [], "sharesHeld": 0.0})
                e.setdefault("swaps", []).append([f, net_pct, unk_pct, kind])
    for t, e in by.items():
        e["funds"].sort(key=lambda x: -x[1])
        so = shares.get(t)
        e["pctOfCompany"] = round(e["sharesHeld"] / so * 100, 3) if so and e["sharesHeld"] else None
        e["sharesHeld"] = round(e["sharesHeld"]) if e["sharesHeld"] else None
    return by


def shard_of(t):
    c = str(t or "_")[:1].lower()
    return c if re.fullmatch(r"[a-z0-9]", c) else "_"


def share_counts(path):
    out = {}
    for t, rec in ((_read(path, {}) or {}).get("tickers") or {}).items():
        s_ = _num((rec or {}).get("s"))
        if s_ and s_ > 0:
            out[str(t).upper()] = s_
    return out


# ---------------------------------------------------------------------------------------------- the run
def run(get_fn=get, now=None, out=OUT, nodes_path=NODES, sec_dir=SEC_DIR, docs=None, lists=None):
    now = now or datetime.now(timezone.utc)
    docs = DOCS if docs is None else docs
    lists = LISTS if lists is None else lists
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    nodes = _read(nodes_path, {}) or {}
    universe = frozenset(((nodes.get("nodes") or {}).keys()))
    idx = _read(Path(out) / "index.json", {}) or {}
    funds_idx, none_idx = dict(idx.get("funds") or {}), dict(idx.get("none") or {})
    checked = dict((_read(Path(out) / "_run.json", {}) or {}).get("checked") or {})
    try:
        mf = mf_map(json.loads(get_fn(MF_URL).decode()))
    except Exception as e:
        log(f"the SEC's fund ticker list unreadable ({type(e).__name__}) - no lists asked this run")
        mf = {}
    sec_map = _read(Path(sec_dir) / "cusips.json", {}) or {}
    cus_sec, doubt = sec_map.get("byCusip") or {}, sec_map.get("doubt") or {}      # z348: doubt - one filer's number against the others'
    nd = nodes.get("nodes") or {}
    kept = _read(Path(out) / "cusips.json", {}) or {}
    learned, by_nm = kept.get("byCusip") or {}, kept.get("byName") or {}               # z293: byName - pairs learned by name
    if (kept.get("rules") or 1) < PAIR_RULES:                                          # z348: foreign numbers are learned again
        learned, by_nm = ({c: x for c, x in m.items() if c[:1].isdigit() and "CVR" not in c} for m in (learned, by_nm))
    cus = dict(by_nm)
    cus.update(learned)
    cus.update(cus_sec)                                   # the 13D / 13G map wins over learned pairs
    names = name_map(nodes)                               # z293
    for t in [k for k, why in none_idx.items() if str(why).startswith("the newest N-PORT under its CIK is another fund's (N/A)")]:
        none_idx.pop(t, None)                             # z293: a unit investment trust refused for its 'N/A' series name
        checked.pop(t, None)
    tickers = book_funds(nodes, mf)
    cut = (now - timedelta(hours=RECHECK_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cut_none = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")      # no N-PORT: asked again weekly
    order = sorted(tickers, key=lambda t: (t in funds_idx or t in none_idx, checked.get(t) or "", t))
    n_list = n_read = n_new = 0
    learned_new, name_new = {}, {}
    for t in order:
        if not mf or n_list >= lists:
            break
        if (checked.get(t) or "") >= (cut_none if t in none_idx and t not in funds_idx else cut):
            continue
        m = mf.get(t)
        sec_doc = _read(Path(sec_dir) / f"{t}.json", {}) or {}
        cik, series = (m[0], m[1]) if m else (sec_doc.get("cik"), None)
        if not cik:
            none_idx[t] = "no CIK - not in the SEC's fund list and no SEC record"
            checked[t] = stamp
            continue
        n_list += 1
        try:
            fl = list_filings(get_fn(BROWSE.format(cik=series or f"{int(cik):010d}") + "&output=atom"))
            if not fl:
                fl = list_filings(get_fn(BROWSE.format(cik=series or f"{int(cik):010d}")))
        except Exception as e:
            log(f"{t}: filing list {type(e).__name__}")
            continue                                      # asked again next run
        if not fl:
            checked[t] = stamp
            none_idx[t] = ("no NPORT-P filed under its series" if series else
                           "no N-PORT under its CIK - not a registered fund (a commodity pool, grantor trust or ETN files 10-K / 10-Q)")
            funds_idx.pop(t, None)
            continue
        fd, acc, form, fcik = fl[0]
        have = _read(Path(out) / f"{t}.json", {}) or {}
        if have.get("acc") == acc and (have.get("ver") or 0) >= VERSION:
            checked[t] = stamp                            # nothing new
            continue
        if n_read >= docs:
            continue                                      # not marked checked: listed again next run
        n_read += 1
        checked[t] = stamp
        fcik = fcik or int(cik)
        try:
            parsed = parse_nport(get_fn(f"{ARCH}/{fcik}/{acc.replace('-', '')}/primary_doc.xml"), universe)
        except Exception as e:
            log(f"{t}: NPORT-P {acc} unreadable ({type(e).__name__})")
            continue
        sname = parsed.get("seriesName")
        sname = None if not sname or str(sname).strip().upper() in ("N/A", "NA", "NONE") else sname   # z293: a UIT has no series
        if not series and not names_match(sname or parsed.get("reg"), sec_doc.get("name")
                                          or ((nodes.get("nodes") or {}).get(t) or {}).get("name") or t):
            none_idx[t] = f"the newest N-PORT under its CIK is another fund's ({parsed.get('seriesName') or parsed.get('reg')}) - not used"
            continue
        if series and parsed.get("series") and parsed["series"] != series:
            none_idx[t] = f"the filing listed for series {series} is series {parsed['series']}'s - not used"
            continue
        learned_new.update({c: tk for c, tk in learn_cusips(parsed, universe, cus, nd).items()})
        name_new.update(learn_by_name(parsed.get("rows") or [], universe, cus, names))
        doc = fund_doc(t, (fd, acc, form, fcik), parsed, universe, cus, stamp, names, nd, doubt)
        write(Path(out) / f"{t}.json", doc)
        funds_idx[t] = summary(doc)
        none_idx.pop(t, None)
        n_new += 1
    # the other way: every fund file on disk (each fund's newest filing) - z293: its unmapped share rows mapped again
    fund_docs, n_remapped = {}, 0
    for t in funds_idx:
        d = _read(Path(out) / f"{t}.json")
        if d and d.get("rows") is not None:
            rows_h = [{"name": r[1], "cusip": r[2] if re.fullmatch(r"[0-9A-Z]{8}[0-9]", str(r[2] or "")) else None, "cat": r[7],
                       "units": r[6]} for r in d["rows"] if not r[0] and r[7] not in DERIV]
            name_new.update(learn_by_name(rows_h, universe, cus, names))
            if remap(d, universe, cus, names, nd, doubt):
                write(Path(out) / f"{t}.json", d)
                funds_idx[t] = summary(d)
                n_remapped += 1
            fund_docs[t] = d
    by = held_by(fund_docs, share_counts(Path(sec_dir) / "shares.json"), universe)
    shards = {}
    for t, e in by.items():
        shards.setdefault(shard_of(t), {})[t] = e
    for k, part in shards.items():                       # rewritten only when its content changed (no churn per run)
        f = Path(out) / "held" / f"{k}.json"
        body = dict(sorted(part.items()))
        if ((_read(f, {}) or {}).get("by")) != json.loads(json.dumps(body)):
            write(f, {"asOf": stamp, "build": BUILD, "by": body})
    if learned_new or name_new or (kept and (kept.get("rules") or 1) < PAIR_RULES):
        learned.update(learned_new)
        by_nm.update(name_new)
        write(Path(out) / "cusips.json", {"asOf": stamp, "rules": PAIR_RULES, "note": ("CUSIP -> ticker pairs from N-PORT filings that give both (z287); "
                                                                 "byName: share holdings mapped by the issuer's name, one book company "
                                                                 "with that name (z293)"),
                                          "byCusip": dict(sorted(learned.items())), "byName": dict(sorted(by_nm.items()))})
    counts = {"funds": len(tickers), "read": len(funds_idx), "none": len(none_idx), "pending": len([t for t in tickers if t not in funds_idx
              and t not in none_idx]), "companies": len(by), "listsAsked": n_list, "docsRead": n_read, "newFilings": n_new,
              "cusipsLearned": len(learned_new), "cusipsByName": len(name_new), "fundsRemapped": n_remapped}
    body = {"funds": dict(sorted(funds_idx.items())), "none": dict(sorted(none_idx.items()))}
    old_idx = {k: idx.get(k) for k in ("funds", "none")}
    if json.loads(json.dumps(body)) != old_idx or idx.get("build") != BUILD:   # the index changes when a fund does
        write(Path(out) / "index.json", dict({
            "asOf": stamp, "build": BUILD, "version": VERSION,
            "counts": {k: counts[k] for k in ("funds", "read", "none", "pending", "companies")},
            "note": ("Each fund's newest SEC Form N-PORT (NPORT-P, public ~60 days after each quarter): holdings as % of net assets as "
                     "the fund filed them, mapped to the books' tickers by the fund's ticker, else CUSIP / ISIN; a derivative's exposure "
                     "is its notional over net assets. data/funds/<T>.json per fund; data/funds/held/<letter>.json per company.")}, **body))
    write(Path(out) / "_run.json", {"asOf": stamp, "build": BUILD, "counts": counts, "checked": dict(sorted(checked.items()))})
    log(f"z287: {len(tickers)} funds in the books · lists asked {n_list} · N-PORTs read {n_read} ({n_new} new) · on file {len(funds_idx)} · "
        f"no N-PORT {len(none_idx)} · companies held {len(by)} · CUSIPs learned {len(learned_new)} · z293: by issuer name "
        f"{len(name_new)}, funds on file mapped again {n_remapped}")
    return counts


def main():
    if not UA and os.environ.get("NPORT_OFFLINE") != "1":
        log("SEC_USER_AGENT not set - skipped")
        return 0
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
