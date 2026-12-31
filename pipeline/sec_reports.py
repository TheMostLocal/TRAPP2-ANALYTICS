#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/sec_reports.py
#  z389 - THE REPORTS THE SEC'S COMPANY FACTS LEAVE OUT (Collin's 3:56 PM ET Market Wrap report, 12-30: 32 companies
#  missing a core figure, 18 balance sheets that don't add up). The statements are built from the SEC's XBRL company
#  facts; on 12-30 those lacked at least one report filed since November 2025 for 215 of the 2,111 companies read (156
#  10-Qs, 98 20-Fs, 27 10-Ks, 15 40-Fs) although the report itself is out with its numbers tagged: Ross Stores', Thor's
#  and Brady's October quarters, POSCO's, Turkcell's and Banco de Chile's whole 2025. z354 read such a report when a
#  company's turn came, US GAAP 10-Q / 10-K only. Here it is one step for both readers (fetch_sec.py, one company at a
#  time; sec_bulk.py, every company every night) and for every periodic form:
#    * known()    which 10-Q / 10-K / 20-F / 40-F each company filed, from the SEC's quarterly form index (five files for
#                 every company at once - no request per company)
#    * complete() the reports company facts doesn't name, read from their own XBRL (us-gaap and ifrs-full), their plain
#                 numbers added to the facts under their own form, dates and accession number
#    * a combined report's plain numbers are the PARENT's: a subsidiary with a ticker of its own (Entergy Arkansas,
#                 Pacific Gas & Electric) gets nothing from it
#    * between()  what stands between liabilities and equity (redeemable preferred, a SPAC's redeemable shares,
#                 redeemable noncontrolling interest). Company facts drops a figure a filing gives by class of share, and
#                 that is how most give it (QXO's Series C 2,942M, Eos's Series B 463.7M). Found only when the filing's own
#                 figures add up to the balance sheet's gap to within rounding - never worked out from the gap itself.
#  Nothing here writes a file. Every reader degrades: a report that can't be read is left out and named in the log.
# ============================================================
import gzip
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from itertools import combinations

FORMS = ("10-Q", "10-K", "20-F", "40-F")
DAYS = 400                                   # a year and the time to file: older periods come back in the next year's report
INDEX = "https://www.sec.gov/Archives/edgar/full-index/{y}/QTR{q}/form.gz"
_NS = (("/us-gaap/", "us-gaap"), ("/ifrs/", "ifrs-full"), ("ifrs-full", "ifrs-full"), ("/dei/", "dei"))


def fourth(year, three, given):
    """z415: a fourth quarter's own figure that can't be the quarter: it is the whole year's (NiSource's 10-K gives 6.52 billion under the
    quarter's dates, 1.89 is the quarter), or it is under half of what the year's other quarters were and the year less those three looks
    like them (Teva's 1.50 billion for 4.71). -> that rest, or None when the figure stands. A figure that merely doesn't add up stands:
    there it is as often one of the other three that was restated (Honeywell, Waters)."""
    if not year or given is None or len(three) != 3 or any(x is None for x in three) or year < 0:
        return None
    rest, usual = year - sum(three), sum(three) / 3
    if usual <= 0 or rest <= 0:
        return None
    whole = abs(given - year) <= 0.001 * year and rest <= 0.6 * year
    part = 0 <= given < 0.5 * usual and 0.7 <= rest / usual <= 1.3 and rest - given > 0.05 * year
    return rest if whole or part else None


def _ln(tag):
    return tag.split("}")[-1]


def _num(s):
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return int(v) if v.is_integer() else v


def numbers(xml_bytes):
    """Every number of an XBRL instance: ([(taxonomy, concept, unit, start | None, end, value, {axis: member})], the CIK the
    report is about). taxonomy '' = the company's own tag. One figure tagged twice for the same period (exact in the table,
    rounded in the text) keeps the more exact one."""
    root = ET.fromstring(xml_bytes)
    ctx, unit, about = {}, {}, None
    for c in root:
        ln = _ln(c.tag)
        if ln == "context":
            start = end = None
            dims = {}
            for x in c.iter():
                n = _ln(x.tag)
                if n == "startDate":
                    start = (x.text or "").strip()[:10]
                elif n in ("endDate", "instant"):
                    end = (x.text or "").strip()[:10]
                elif n in ("explicitMember", "typedMember"):
                    dims[(x.get("dimension") or "").split(":")[-1]] = "".join(x.itertext()).strip().split(":")[-1]
            if end:
                ctx[c.get("id")] = (start or None, end, dims)
        elif ln == "unit":
            top, under, below = [], [], False
            for x in c.iter():
                n = _ln(x.tag)
                if n == "unitDenominator":
                    below = True
                elif n == "measure":
                    (under if below else top).append((x.text or "").strip().split(":")[-1])
            unit[c.get("id")] = "*".join(top) + ("/" + "*".join(under) if under else "")
    best = {}
    for x in root:
        cid = x.get("contextRef")
        if cid not in ctx:
            continue
        ns = x.tag[1:].split("}")[0] if x.tag.startswith("{") else ""
        tax = next((t for k, t in _NS if k in ns), "")
        if tax == "dei":
            if _ln(x.tag) == "EntityCentralIndexKey" and not ctx[cid][2]:
                about = _num((x.text or "").strip())
            continue
        u, v = unit.get(x.get("unitRef")), _num((x.text or "").strip())
        if not u or v is None:
            continue
        start, end, dims = ctx[cid]
        d = x.get("decimals")
        exact = 99 if d in (None, "INF") else int(d) if re.fullmatch(r"-?\d+", d) else 0
        k = (tax, _ln(x.tag), u, start, end, tuple(sorted(dims.items())))
        if k not in best or exact > best[k][0]:
            best[k] = (exact, v)
    return [(*k[:5], v, dict(k[5])) for k, (_, v) in best.items()], about


def plain(rows):
    """The whole company's figures in the standard names: no axis (not a segment's, a class's or a subsidiary's)."""
    return [r for r in rows if not r[6] and r[0] in ("us-gaap", "ifrs-full")]


def instance(base, fetch, doc=None, form=None):
    """An inline-XBRL report's extracted instance (EDGAR: nvda-20261025.htm -> nvda-20261025_htm.xml). A 40-F carries its
    statements in an exhibit, and the nightly index doesn't name the document: then the filing's own list says. -> bytes."""
    d = str(doc or "").split("/")[-1]
    if d and form != "40-F" and re.search(r"\.html?$", d, re.I):
        try:
            return fetch(f"{base}/{re.sub(r'[.]html?$', '', d, flags=re.I)}_htm.xml")
        except Exception:                               # noqa: BLE001 - an older or exhibit-only filing: the list below
            pass
    idx = fetch(f"{base}/index.json")
    idx = json.loads(idx) if isinstance(idx, (bytes, str)) else idx
    names = [i.get("name") or "" for i in ((idx or {}).get("directory") or {}).get("item") or []]
    pick = [n for n in names if n.lower().endswith("_htm.xml")] or [n for n in names if re.search(r"-\d{8}\.xml$", n)]
    if not pick:
        raise FileNotFoundError("no XBRL instance")
    return fetch(f"{base}/{pick[0]}")


def named(cf):
    """The accession numbers of every report the company facts take a figure from."""
    return {v.get("accn") for tax in ("us-gaap", "ifrs-full") for c in (((cf or {}).get("facts") or {}).get(tax) or {}).values()
            for rows in (c.get("units") or {}).values() for v in rows} - {None}


def recent(sub, today, days=DAYS):
    """[(filed, accession, form, document)] of a company's periodic reports, newest first, from its submissions list."""
    r = ((sub or {}).get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    return sorted(((fd, acc, form, doc) for form, fd, acc, doc in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [],
                                                                      r.get("primaryDocument") or [])
                   if form in FORMS and fd >= cut), reverse=True)


def index_rows(text):
    """The SEC's quarterly form index (form.idx) -> [(form, cik, filed, accession)] of the periodic reports."""
    out = []
    for line in text.splitlines():
        m = re.match(r"(\S+)\s+.*?\s(\d{1,10})\s+(\d{4}-\d\d-\d\d|\d{8})\s+edgar/data/\d+/(\d{10}-\d\d-\d{6})\.txt", line)
        if m and m.group(1) in FORMS:
            f = m.group(3)
            out.append((m.group(1), int(m.group(2)), f if "-" in f else f"{f[:4]}-{f[4:6]}-{f[6:]}", m.group(4)))
    return out


def known(ciks, today, fetch, days=DAYS):
    """{cik: [(filed, accession, form, None)]}, newest first, of the periodic reports filed in the last `days` - the whole
    market's from the index files of the quarters in between. A quarter whose file can't be read is left out. -> (dict, quarters read)."""
    cut, out, read = today - timedelta(days=days), {}, 0
    y, q = cut.year, (cut.month - 1) // 3 + 1
    while (y, q) <= (today.year, (today.month - 1) // 3 + 1):
        try:
            b = fetch(INDEX.format(y=y, q=q))
            b = gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
            for form, cik, filed, acc in index_rows(b.decode("latin-1")):
                if cik in ciks and filed >= cut.isoformat():
                    out.setdefault(cik, []).append((filed, acc, form, None))
            read += 1
        except Exception:                               # noqa: BLE001 - one quarter's index: those reports wait for the next run
            pass
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return {c: sorted(set(v), reverse=True) for c, v in out.items()}, read


def complete(cf, cik, reports, fetch, most=6, held=()):
    """Add to the company facts `cf` the reports of `reports` ([(filed, accession, form, document)]) they don't name.
    held: accession numbers known to hold nothing for this company (a combined report of its parent).
    -> ({accession: form} added, {accession: why} not added)"""
    have = named(cf)
    if not have:
        return {}, {}                                   # a fund: no facts at all to complete
    facts, added, left = cf["facts"], {}, {}
    for filed, acc, form, doc in reports:
        if acc in have or acc in held or len(added) >= most:
            continue
        try:
            rows, about = numbers(instance(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}", fetch, doc, form))
        except Exception as e:                          # noqa: BLE001 - one report never stops a company
            left[acc] = f"{type(e).__name__}: {e}"[:80]
            continue
        if about is not None and int(about) != int(cik):
            left[acc] = f"a combined report of CIK {about}"
            continue
        got = plain(rows)
        for tax, c, unit, start, end, val, _ in got:
            facts.setdefault(tax, {}).setdefault(c, {}).setdefault("units", {}).setdefault(unit, []).append(
                dict({"start": start} if start else {}, end=end, val=val, accn=acc, fy=None, fp=None, form=form, filed=filed))
        if got:
            added[acc] = form
        else:
            left[acc] = "no figures in its XBRL"
    return added, left


# ------------------------------------------------------------------------ what stands between liabilities and equity --
MEZZANINE = re.compile(r"^(TemporaryEquityCarryingAmount(AttributableToParent|IncludingPortionAttributableToNoncontrollingInterests|AttributableToNoncontrollingInterest)?"
                       r"|TemporaryEquityValueExcludingAdditionalPaidInCapital"
                       r"|RedeemableNoncontrollingInterestEquity(Common|Preferred|Other)?(CarryingAmount|FairValue)"
                       r"|SharesSubjectToMandatoryRedemptionSettlementTerms(Maximum)?Amount(Noncurrent)?)$")
CLASS_AXES = {"StatementClassOfStockAxis", "ConsolidatedEntitiesAxis", "StatementEquityComponentsAxis", "DebtInstrumentAxis", "LegalEntityAxis",
              "OwnershipAxis", "CapitalUnitsByClassAxis", "LimitedPartnersCapitalAccountByClassAxis", "PartnerCapitalAccountClassAxis", "PartnerTypeOfPartnersCapitalAccountAxis"}


def _scale(*vals):
    """The unit the figures are rounded to: millions, thousands or single dollars."""
    vals = [abs(int(v)) for v in vals if v]
    return next((k for k in (1_000_000, 1000) if vals and all(v % k == 0 for v in vals)), 1)


def between(gap, rows, at):
    """The redeemable shares / interests of the balance sheet dated `at` that make up `gap` (total assets - liabilities -
    total equity), from the filing's own figures: the fewest that add up to it within rounding.
    rows: numbers()' rows, or the same shape from company facts. -> (value, 'concept (class) + concept (class)') | None"""
    if not gap or gap <= 0:
        return None
    tol = min(2.0 * _scale(gap), 0.005 * gap)
    found = {}
    for tax, c, unit, start, end, val, dims in rows:
        if tax != "us-gaap" or start or end != at or not val or val <= 0 or val > gap + tol or not MEZZANINE.match(c):
            continue
        if len(dims) > 1 or set(dims) - CLASS_AXES:
            continue
        same = [v for v in found if abs(val - v) <= tol]                 # one figure under two names or two classes is one figure
        if same and dims:
            continue
        for v in same:
            del found[v]
        found[val] = c + (f" ({re.sub(r'(Member)$', '', next(iter(dims.values())))})" if dims else "")
    vals = sorted(found, reverse=True)[:14]
    for n in range(1, min(len(vals), 7) + 1):
        for s in combinations(vals, n):
            if abs(sum(s) - gap) <= tol:
                return sum(s), " + ".join(found[v] for v in s)
    return None


def fact_rows(cf, at):
    """Company facts' redeemable-share figures at `at`, in numbers()' shape (no axis: company facts has none)."""
    out = {}
    for c, d in (((cf or {}).get("facts") or {}).get("us-gaap") or {}).items():
        if MEZZANINE.match(c):
            for unit, vals in (d.get("units") or {}).items():
                for v in vals:
                    if v.get("end") == at and not v.get("start") and v.get("val"):
                        k = (c, unit)
                        if k not in out or (v.get("filed") or "") >= out[k][0]:
                            out[k] = (v.get("filed") or "", v["val"])
    return [("us-gaap", c, unit, None, at, val, {}) for (c, unit), (_, val) in out.items()]


def reports_of(cf, at):
    """[(accession, form)] of the newest report that gives the balance sheet dated `at`, and of the first one (its own)."""
    got = {}
    us = ((cf or {}).get("facts") or {}).get("us-gaap") or {}
    for c in ("Assets", "LiabilitiesAndStockholdersEquity", "StockholdersEquity", "Liabilities"):
        for vals in ((us.get(c) or {}).get("units") or {}).values():
            for v in vals:
                if v.get("end") == at and v.get("accn") and str(v.get("form") or "").startswith(FORMS):
                    got[v["accn"]] = (v.get("filed") or "", v["accn"], v["form"])
    by = sorted(got.values())
    return [x[1:] for x in dict.fromkeys(by[-1:] + by[:1])]


class Filings:
    """The filings behind one company's sheets, each read once and at most `most` of them (fetch = bytes of a sec.gov address)."""

    def __init__(self, cf, cik=None, fetch=None, most=3):
        self.cf, self.cik, self.fetch, self.most, self.read = cf, cik, fetch if cik else None, most, {}

    def rows(self, at):
        """Yields the figures of the reports that give the sheet dated `at`; nothing where they can't be read (next run)."""
        for acc, form in reports_of(self.cf, at) if self.fetch else []:
            if acc not in self.read and len(self.read) < self.most:
                try:
                    self.read[acc] = numbers(instance(f"https://www.sec.gov/Archives/edgar/data/{int(self.cik)}/{acc.replace('-', '')}", self.fetch, None, form))[0]
                except Exception:                                              # noqa: BLE001
                    self.read[acc] = []
            if self.read.get(acc):
                yield self.read[acc]


# lines a few companies tag only under a name of their own; taken by that exact name, where no standard one is given
OWN_NAMES = {"revenue": ("VoyageRevenues", "TotalRevenues", "TotalRevenue", "TotalNetRevenues", "TotalNetRevenue"),      # Dynagas LNG Partners
             "totalLiabilities": ("TotalLiabilities",),                                                                # Tennessee Valley Authority
             "totalEquity": ("ProprietaryCapital", "NetAssetsInLiquidation"),                                          # TVA; Aimco, being wound up
             "totalStockholdersEquity": ("ProprietaryCapital", "NetAssetsInLiquidationAttributableToParent", "NetAssetsInLiquidation")}


def own_name(rows, field, at, days=None):
    """(value, name) of the line `field` under the company's own name for it, at / for the period ending `at` | None."""
    for n in OWN_NAMES[field]:
        for tax, c, unit, start, end, val, dims in rows:
            if c != n or tax in ("us-gaap", "ifrs-full") or end != at or dims or val is None or bool(start) != bool(days):
                continue
            if not days or days[0] <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= days[1]:
                return val, c
    return None


CONTRACT = ("RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax")


def _span(v):
    return (date.fromisoformat(v["end"]) - date.fromisoformat(v["start"])).days if v.get("start") and v.get("end") else 0


def gross_revenue(cf, filings):
    """A filing whose "Revenues" adds up its segments before their sales to each other, while its income statement's revenue is
    the contract figure (Republic Services, 2025: 19,027M - 2,436M = 16,591M). Proven by the elimination in the newest filing
    that gives all three -> 'Revenues 19,027M less 2,436M between its own segments = RevenueFromContract...' | None."""
    us = ((cf or {}).get("facts") or {}).get("us-gaap") or {}
    pts = lambda c: {(v.get("start"), v.get("end")): v["val"] for vals in ((us.get(c) or {}).get("units") or {}).values() for v in vals if v.get("start") and v.get("val")}      # noqa: E731
    rev = pts("Revenues")
    both = sorted(((e, s, rev[(s, e)], v, c) for c in CONTRACT for (s, e), v in pts(c).items() if rev.get((s, e), 0) > v * 1.03 > 0), reverse=True)
    for e in list(dict.fromkeys(x[0] for x in both))[:2]:
        for rows in filings.rows(e):
            for _, s, g, net, c in (x for x in both if x[0] == e):
                for tax, name, unit, start, end, val, dims in rows:
                    if name == "Revenues" and (start, end) == (s, e) and val and list(dims) == ["ConsolidationItemsAxis"] \
                            and "IntersegmentElimination" in dims["ConsolidationItemsAxis"] and abs(g - abs(val) - net) <= 0.001 * g:
                        return f"Revenues {g:,.0f} less {abs(val):,.0f} between its own segments = {c} {net:,.0f} ({s} to {e})"
    return None


def net_revenue(cf):
    """The same facts without the "Revenues" of the periods that a contract figure is given for (see gross_revenue)."""
    us = dict(((cf or {}).get("facts") or {}).get("us-gaap") or {})
    have = {(v.get("start"), v.get("end")) for c in CONTRACT for vals in ((us.get(c) or {}).get("units") or {}).values() for v in vals if v.get("val")}
    if "Revenues" in us:
        us["Revenues"] = dict(us["Revenues"], units={u: [v for v in vals if (v.get("start"), v.get("end")) not in have] for u, vals in (us["Revenues"].get("units") or {}).items()})
    return dict(cf, facts=dict(cf["facts"], **{"us-gaap": us}))


def parents(rows, at, total):
    """Shareholders' equity where only the statement of changes in equity parts it from the other owners' -> (value, name) | None."""
    who = {}
    for tax, c, unit, start, end, val, dims in rows:
        if tax == "us-gaap" and not start and end == at and val is not None and len(dims) == 1 \
                and c in ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest"):
            who.setdefault(dims.get("StatementEquityComponentsAxis"), (val, c))
    if (who.get("ParentMember") or (0,))[0]:                             # equal to the total: the other owners' part is redeemable, beside it (NET Power)
        return (who["ParentMember"][0], who["ParentMember"][1] + " (Parent)") if who["ParentMember"][0] != total else None
    if (who.get("NoncontrollingInterestMember") or (0,))[0]:
        return total - who["NoncontrollingInterestMember"][0], who["NoncontrollingInterestMember"][1] + " less its Noncontrolling Interest part"
    return None
