#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_sec_reports.py
#  z389 - the reports the SEC's company facts leave out, and the figures read under the wrong name (pipeline/sec_reports.py,
#  fetch_sec.fix_line, sec_statements.py, sec_bulk.py). The companies are the ones the owner's report named on 12-30-2026, their
#  figures as filed. Offline, < 2 s. Run: python tests/test_sec_reports.py
# ============================================================
import gzip
import json
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_sec as fs  # noqa: E402
import sec_bulk as sb  # noqa: E402
import sec_reports as rep  # noqa: E402
import sec_statements as sst  # noqa: E402

M = 1_000_000
TODAY = date(2026, 12, 30)
NS = ('xmlns="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:us-gaap="http://fasb.org/us-gaap/2026" '
      'xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full" xmlns:dei="http://xbrl.sec.gov/dei/2026" xmlns:own="http://x.com/20261031"')


def xml(rows, cik=745732, unit="USD"):
    """An XBRL instance of [(prefix:concept, start | None, end, value, {axis: member} | None, decimals)]."""
    ctx, out = {}, []
    for r in rows:
        c, s, e, v, dims, dec = (*r, None, None)[:6]
        k = (s, e, tuple(sorted((dims or {}).items())))
        ctx.setdefault(k, f"c{len(ctx)}")
        out.append(f'<{c} contextRef="{ctx[k]}" unitRef="u" decimals="{dec if dec is not None else -3}">{v}</{c}>')
    cx = "".join(f'<context id="{i}"><entity><identifier scheme="s">{cik}</identifier>'
                 + ("<segment>" + "".join(f'<xbrldi:explicitMember dimension="us-gaap:{a}">own:{m}</xbrldi:explicitMember>' for a, m in d) + "</segment>" if d else "")
                 + "</entity><period>" + (f"<startDate>{s}</startDate><endDate>{e}</endDate>" if s else f"<instant>{e}</instant>") + "</period></context>"
                 for (s, e, d), i in ctx.items())
    return (f'<xbrl {NS}>{cx}<context id="dei"><entity><identifier scheme="s">{cik}</identifier></entity><period><instant>2026-10-31</instant></period></context>'
            f'<unit id="u"><measure>iso4217:{unit}</measure></unit><dei:EntityCentralIndexKey contextRef="dei">{cik:010d}</dei:EntityCentralIndexKey>'
            + "".join(out) + "</xbrl>").encode()


def facts(rows, tax="us-gaap", unit="USD"):
    """A companyfacts JSON of [(concept, start | None, end, value, form, filed)]."""
    out = {}
    for c, s, e, v, form, filed in rows:
        r = {"end": e, "val": v, "form": form, "filed": filed, "accn": f"A-{form}-{filed}", "fy": None, "fp": None}
        if s:
            r["start"] = s
        out.setdefault(c, {"units": {unit: []}})["units"][unit].append(r)
    return {"facts": {tax: out}}


def build(rows, fye="1231", **kw):
    return sst.build(facts(rows), fye=fye, ticker="X", facts_from=fs.facts_from, **kw)


Q3, Q3S, FILED = "2026-09-30", "2026-07-01", "2026-11-05"
Q = lambda c, v: (c, Q3S, Q3, v, "10-Q", FILED)      # noqa: E731
B = lambda c, v: (c, None, Q3, v, "10-Q", FILED)     # noqa: E731


# ------------------------------------------------------------------------------ the reports company facts leave out --
def ross():
    """Ross Stores: company facts to August, the 10-Q for October filed December 7 and not in them."""
    old = facts([("Revenues", "2026-05-03", "2026-08-01", 5900 * M, "10-Q", "2026-09-08"), ("NetIncomeLoss", "2026-05-03", "2026-08-01", 540 * M, "10-Q", "2026-09-08"),
                 ("Assets", None, "2026-08-01", 16000 * M, "10-Q", "2026-09-08"), ("StockholdersEquity", None, "2026-08-01", 6700 * M, "10-Q", "2026-09-08")])
    new = xml([("us-gaap:Revenues", "2026-08-02", "2026-10-31", 6255954000), ("us-gaap:NetIncomeLoss", "2026-08-02", "2026-10-31", 606321000),
               ("us-gaap:NetIncomeLoss", "2026-08-02", "2026-10-31", 606000000, None, -6), ("us-gaap:Assets", None, "2026-10-31", 16653541000),
               ("us-gaap:StockholdersEquity", None, "2026-10-31", 6920091000),
               ("us-gaap:Revenues", "2026-08-02", "2026-10-31", 1, {"StatementBusinessSegmentsAxis": "HomeMember"}), ("own:Thing", None, "2026-10-31", 5)])
    return old, new


def test_a_left_out_10q_is_read_and_its_exact_figures_count():
    cf, new = ross()
    asked = []

    def fetch(u):
        asked.append(u)
        return new
    added, left = rep.complete(cf, 745732, [("2026-12-07", "0000745732-26-000050", "10-Q", "rost-20261031.htm"), ("2026-09-08", "A-10-Q-2026-09-08", "10-Q", "x.htm")], fetch)
    assert added == {"0000745732-26-000050": "10-Q"} and not left and asked == ["https://www.sec.gov/Archives/edgar/data/745732/000074573226000050/rost-20261031_htm.xml"], (added, left, asked)
    st = sst.build(cf, fye="0201", ticker="ROST", facts_from=fs.facts_from)
    i, b = st["incomeQuarterly"][0], st["balanceQuarterly"][0]
    assert (i["date"], i["revenue"], i["netIncome"], b["totalAssets"], b["totalStockholdersEquity"]) == ("2026-10-31", 6255954000, 606321000, 16653541000, 6920091000), (i, b)
    assert rep.complete(cf, 745732, [("2026-12-07", "0000745732-26-000050", "10-Q", "rost-20261031.htm")], fetch) == ({}, {}) and len(asked) == 1      # named now


def test_a_left_out_20f_in_ifrs_and_a_40f_in_its_exhibit():
    cf = facts([("Revenue", "2024-01-01", "2024-12-31", 73459, "20-F", "2025-04-29"), ("Assets", None, "2024-12-31", 103443, "20-F", "2025-04-29"),
                ("ProfitLossAttributableToOwnersOfParent", "2024-01-01", "2024-12-31", 1125, "20-F", "2025-04-29")], "ifrs-full", "KRW")
    x = xml([("ifrs-full:Revenue", "2025-01-01", "2025-12-31", 68986), ("ifrs-full:Assets", None, "2025-12-31", 105287),
             ("ifrs-full:ProfitLossAttributableToOwnersOfParent", "2025-01-01", "2025-12-31", 690)], 889132, "KRW")
    files = {"index.json": json.dumps({"directory": {"item": [{"name": "d40f.htm"}, {"name": "ex99-2_htm.xml"}, {"name": "FilingSummary.xml"}]}}).encode(), "ex99-2_htm.xml": x, "pkx-20251231_htm.xml": x}
    for form, doc in (("20-F", "pkx-20251231.htm"), ("40-F", "d40f.htm"), ("20-F", None)):       # None: the nightly index names no document
        c = json.loads(json.dumps(cf))
        added, left = rep.complete(c, 889132, [("2026-04-29", "0001-26-1", form, doc)], lambda u: files[u.split("/")[-1]])
        st = sst.build(c, fye="1231", ticker="PKX", facts_from=fs.facts_from)
        assert list(added) == ["0001-26-1"] and st["income"][0]["date"] == "2025-12-31" and st["income"][0]["revenue"] == 68986 and st["currency"] == "KRW", (form, doc, left)


def test_a_parents_combined_report_is_not_its_subsidiarys():
    cf = facts([("Revenues", "2026-04-01", "2026-06-30", 700 * M, "10-Q", "2026-08-01"), ("Assets", None, "2026-06-30", 9000 * M, "10-Q", "2026-08-01")])
    parent = xml([("us-gaap:Assets", None, Q3, 70000 * M), ("us-gaap:Assets", None, Q3, 9100 * M, {"LegalEntityAxis": "SubsidiaryMember"})], 65984)
    added, left = rep.complete(cf, 7323, [("2026-11-04", "0000065984-26-000100", "10-Q", "etr-20260930.htm")], lambda u: parent)
    assert not added and left == {"0000065984-26-000100": "a combined report of CIK 65984"} and len(cf["facts"]["us-gaap"]["Assets"]["units"]["USD"]) == 1
    asked = []
    rep.complete(cf, 7323, [("2026-11-04", "0000065984-26-000100", "10-Q", "etr-20260930.htm")], asked.append, held=left)
    assert not asked, "known to be the parent's: not asked for again"


def test_a_report_that_cant_be_read_is_named_not_raised():
    def boom(u):
        raise OSError("refused")
    cf = facts([("Assets", None, "2026-06-30", 1, "10-Q", "2026-08-01")])
    assert rep.complete(cf, 1, [("2026-11-04", "Z", "10-Q", "z.htm")], boom) == ({}, {"Z": "OSError: refused"})
    assert rep.complete({"facts": {}}, 1, [("2026-11-04", "Z", "10-Q", "z.htm")], boom) == ({}, {})       # a fund has no such facts


def test_which_reports_exist_from_the_secs_form_index():
    idx = ("Description: x\n\nForm Type   Company Name                CIK         Date Filed  File Name\n" + "-" * 100 + "\n"
           "10-K        ROSS STORES, INC.            745732      2026-03-30  edgar/data/745732/0000745732-26-000008.txt\n"
           "10-Q        ROSS STORES, INC.            745732      2026-12-07  edgar/data/745732/0000745732-26-000050.txt\n"
           "10-Q/A      ROSS STORES, INC.            745732      2026-12-08  edgar/data/745732/0000745732-26-000051.txt\n"
           "20-F        POSCO HOLDINGS INC.          889132      20260429  edgar/data/889132/0001-26-000001.txt\n"
           "20-F        POSCO HOLDINGS INC. 2        889132      20260429  edgar/data/889132/0001193125-26-000001.txt\n"
           "8-K         ROSS STORES, INC.            745732      2026-12-07  edgar/data/745732/0000745732-26-000049.txt\n")
    asked = []

    def fetch(u):
        asked.append(u)
        if "2026/QTR4" in u:
            return gzip.compress(idx.encode("latin-1"))
        raise OSError("not there")
    got, read = rep.known({745732, 889132}, TODAY, fetch)
    assert read == 1 and [u.split("full-index/")[1] for u in asked] == ["2025/QTR4/form.gz"] + [f"2026/QTR{q}/form.gz" for q in (1, 2, 3, 4)], asked
    assert got == {745732: [("2026-12-07", "0000745732-26-000050", "10-Q", None), ("2026-03-30", "0000745732-26-000008", "10-K", None)],
                   889132: [("2026-04-29", "0001193125-26-000001", "20-F", None)]}, got


def test_the_nightly_build_reads_them_and_never_loses_one():
    cf, new = ross()
    with tempfile.TemporaryDirectory() as tmp:
        zp, fin = Path(tmp) / "z.zip", Path(tmp) / "fin"
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("CIK0000745732.json", json.dumps(cf))
        uni, reports = {745732: [("ROST", "0201")]}, {745732: [("2026-12-07", "N1", "10-Q", "rost-20261031.htm")]}
        c = sb.build_all(zp, uni, fin, lambda u: new, reports)
        doc = json.loads((fin / "ROST.json").read_text())
        assert c["plusReports"] == 1 and c["written"] == 1 and doc["plus"] == ["N1"] and doc["incomeQuarterly"][0]["revenue"] == 6255954000, dict(c)

        def down(u):
            raise OSError("the SEC is down")
        c = sb.build_all(zp, uni, fin, down, reports)                       # it can't be read tonight: what is on file stays
        assert c["kept"] == 1 and list(c["plusUnread"]) == ["ROST N1"] and json.loads((fin / "ROST.json").read_text()) == doc
        c = sb.build_all(zp, uni, fin)                                      # no network at all: the same
        assert c["kept"] == 1 and json.loads((fin / "ROST.json").read_text()) == doc
        rep.complete(cf, 745732, reports[745732], lambda u: new)            # the SEC's file names it at last: its own figures take over
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("CIK0000745732.json", json.dumps(cf))
        c = sb.build_all(zp, uni, fin, down, reports)
        d2 = json.loads((fin / "ROST.json").read_text())
        assert c["written"] == 1 and "plus" not in d2 and d2["incomeQuarterly"] == doc["incomeQuarterly"], dict(c)


def test_a_company_that_stands_behind_its_filing_is_read_first():
    d = lambda per, end, at: {"factsV": fs.FACTS_VERSION, "factsAt": at, "periodic": {"period": per}, "facts": {"equity": {"quarterly": [{"end": end}]}}}      # noqa: E731
    old = {"AAA": d("2026-09-30", "2026-09-30", "2026-12-01"), "ROST": d("2026-10-31", "2026-08-01", "2026-12-29"), "BBB": d("2026-09-30", "2026-09-30", "2026-12-02")}
    assert fs.facts_queue(list(old), old, {}, 1) == {"ROST"} and fs.facts_queue(list(old), old, {}, 2) == {"ROST", "AAA"}


# ----------------------------------------------------------------------- what stands between liabilities and equity --
def sheet(assets, liab, eq, extra=(), eqt=None):
    r = [B("Assets", assets), B("LiabilitiesAndStockholdersEquity", assets), B("StockholdersEquity", eq)] + ([B("Liabilities", liab)] if liab is not None else [])
    return r + ([B("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", eqt)] if eqt is not None else []) + [B(c, v) for c, v in extra]


def adds_up(b):
    return abs(b["totalAssets"] - b["totalLiabilities"] - b.get("temporaryEquity", 0) - b.get("totalEquity", b["totalStockholdersEquity"]))


def test_redeemable_shares_given_by_class_are_found_in_the_filing():
    P = "TemporaryEquityCarryingAmountAttributableToParent"
    own = {  # total assets, liabilities, equity, what company facts has, what the filing gives by class
        "QXO": (34470, 15847, 15681, (), [(P, "SeriesCPreferredStockMember", 2942), ("TemporaryEquityValueExcludingAdditionalPaidInCapital", "SeriesCPreferredStockMember", 2942)]),
        "EOSE": (1068.485, 1064.751, -460.012, (), [(P, "SeriesBPreferredStockMember", 463.746)]),
        "KRSP": (360.226799, 16.526498, -14.192738, (), [(P, "ClassAOrdinarySharesSubjectToPossibleRedemptionMember", 357.893039), (P, "CommonClassAMember", 357.893039)]),
        "BHR": (1227.7, 1021.033, -105.462, (("RedeemableNoncontrollingInterestEquityCarryingAmount", 11.173 * M),),
                [(P, "SeriesBPreferredStockMember", 65.426), (P, "SeriesEPreferredStockMember", 203.764), (P, "SeriesMPreferredStockMember", 31.766)])}
    for t, (a, li, e, extra, cls) in own.items():
        n = lambda v: round(v * M)      # noqa: E731
        inst = xml([("us-gaap:Assets", None, Q3, n(a))] + [(f"us-gaap:{c}", None, x[0], x[1]) for c, *x in [(c, Q3, round(v)) for c, v in extra]]
                   + [(f"us-gaap:{c}", None, Q3, n(v), {"StatementClassOfStockAxis": m}) for c, m, v in cls])
        fetch = lambda u, inst=inst: inst if u.endswith("_htm.xml") else json.dumps({"directory": {"item": [{"name": "x_htm.xml"}]}}).encode()      # noqa: E731
        rows = sheet(n(a), n(li), n(e), extra)
        b = build(rows, cik=1, fetch=fetch)["balanceQuarterly"][0]
        assert adds_up(b) <= 2 and b["_src"]["temporaryEquity"].startswith("the filing: "), (t, b)
        again = build(rows, cik=1, fetch=None, old={"balanceQuarterly": [b]})["balanceQuarterly"][0]          # kept, not asked for again
        assert again == b, t
    off = build(sheet(1000 * M, 500 * M, 300 * M), cik=1, fetch=lambda u: xml([("us-gaap:" + P, None, Q3, 150 * M, {"StatementClassOfStockAxis": "AMember"})])
                if u.endswith("_htm.xml") else b'{"directory": {"item": [{"name": "x_htm.xml"}]}}')["balanceQuarterly"][0]
    assert "temporaryEquity" not in off and adds_up(off) == 200 * M, "150 of a gap of 200 is no match: the sheet stays open"


def test_parts_without_a_total_and_liabilities_worked_out_without_them():
    b = build(sheet(27409 * M, 12680 * M, 9426 * M, [("RedeemableNoncontrollingInterestEquityOtherCarryingAmount", 1529 * M),
                                                     ("RedeemableNoncontrollingInterestEquityPreferredCarryingAmount", 1390 * M)], 11810 * M))["balanceQuarterly"][0]
    assert b["temporaryEquity"] == 2919 * M and adds_up(b) == 0, b                                                    # Brookfield Asset Management
    b = build(sheet(92323 * M, None, -3954 * M, [("RedeemableNoncontrollingInterestEquityCommonCarryingAmount", 2563 * M)], -3579 * M))["balanceQuarterly"][0]
    assert b["totalLiabilities"] == (92323 + 3579 - 2563) * M and adds_up(b) == 0 and b["_src"]["totalLiabilities"].endswith("- temporary equity"), b      # McKesson
    r = [("Assets", 1510963000), ("LiabilitiesAndStockholdersEquity", 1510963000), ("Liabilities", 570905000), ("PartnersCapital", 662809000),
         ("PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest", 780675000), ("TemporaryEquityCarryingAmountAttributableToParent", 159383000)]
    b = build([B(c, v) for c, v in r])["balanceQuarterly"][0]
    assert (b["totalStockholdersEquity"], b["totalEquity"], adds_up(b)) == (662809000, 780675000, 0), b              # Kimbell Royalty Partners
    r = [("Assets", 975818000), ("LiabilitiesAndStockholdersEquity", 975818000), ("Liabilities", 1060530000), ("PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest", -115586000),
         ("MembersEquityAttributableToNoncontrollingInterest", 30874000)]
    b = build([B(c, v) for c, v in r])["balanceQuarterly"][0]
    assert b["totalEquity"] == -84712000 and b["totalStockholdersEquity"] == -115586000 and adds_up(b) == 0, b        # CrossAmerica


def test_a_blank_check_companys_shares_leave_the_liabilities():
    rows = sheet(249400 * 1000, None, -400 * 1000, [("LiabilitiesCurrent", 700 * 1000), ("AssetsHeldInTrustNoncurrent", 249000 * 1000)])
    inst = xml([("us-gaap:TemporaryEquityCarryingAmountAttributableToParent", None, Q3, 249000 * 1000, {"StatementClassOfStockAxis": "CommonClassAMember"})])
    b = build(rows, cik=1, fetch=lambda u: inst if u.endswith("_htm.xml") else b'{"directory": {"item": [{"name": "x_htm.xml"}]}}')["balanceQuarterly"][0]
    assert b["totalLiabilities"] == 800 * 1000 and b["temporaryEquity"] == 249000 * 1000 and adds_up(b) == 0, b      # JACS: 0.8 million owed, not 249.8


def filing(rows, count=None):
    """fetch() of a filing whose instance holds `rows`; count = a list that gets every address asked for."""
    inst = xml(rows)

    def fetch(u):
        if count is not None:
            count.append(u)
        return inst if u.endswith("_htm.xml") else b'{"directory": {"item": [{"name": "x_htm.xml"}]}}'
    return fetch


def test_shareholders_equity_apart_from_the_other_owners():
    TE, AX = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StatementEquityComponentsAxis"
    rows = lambda total: [r for r in sheet(164204 * M, 119398 * M, None, (), total) if r[0] != "StockholdersEquity"] + [Q("PaymentsToMinorityShareholders", 127 * M)]      # noqa: E731
    f = filing([("us-gaap:" + TE, None, Q3, 44806 * M), ("us-gaap:" + TE, None, Q3, 2750 * M, {AX: "NoncontrollingInterestMember"}),
                ("us-gaap:" + TE, None, Q3, 25301 * M, {AX: "AdditionalPaidInCapitalMember"})])
    b = build(rows(44806 * M), cik=1, fetch=f)["balanceQuarterly"][0]
    assert (b["totalStockholdersEquity"], b["minorityInterest"], b["totalEquity"]) == (42056 * M, 2750 * M, 44806 * M), b        # Southern Company
    again = build(rows(44806 * M), cik=1, old={"balanceQuarterly": [b]})["balanceQuarterly"][0]
    assert again["totalStockholdersEquity"] == 42056 * M, "kept, not asked for again"
    f = filing([("us-gaap:" + TE, None, Q3, 9426 * M, {AX: "ParentMember"}), ("us-gaap:" + TE, None, Q3, 1762 * M, {AX: "OtherMember"})])
    assert build(rows(11810 * M), cik=1, fetch=f)["balanceQuarterly"][0]["totalStockholdersEquity"] == 9426 * M                  # Brookfield Asset Management
    net = filing([("us-gaap:" + TE, None, Q3, 44806 * M, {AX: "ParentMember"}), ("us-gaap:" + TE, None, Q3, 2750 * M, {AX: "NoncontrollingInterestMember"})])
    assert build(rows(44806 * M), cik=1, fetch=net)["balanceQuarterly"][0]["totalStockholdersEquity"] == 44806 * M, "NET Power: the other owners' part is redeemable, beside it"
    asked = []
    alone = [r for r in rows(44806 * M) if r[0] != "PaymentsToMinorityShareholders"]
    build(alone, cik=1, fetch=filing([], asked))
    assert not asked, "no other owners anywhere: total equity is the shareholders', nothing to look up"


def test_a_line_under_the_companys_own_name():
    base = [r for r in sheet(62331 * M, None, None) if r[0] not in ("StockholdersEquity", "Liabilities")]
    tva = filing([("own:TotalLiabilities", None, Q3, 41676 * M), ("own:ProprietaryCapital", None, Q3, 20655 * M)])
    b = build(base, cik=1, fetch=tva)["balanceQuarterly"][0]
    assert (b["totalLiabilities"], b["totalStockholdersEquity"]) == (41676 * M, 20655 * M) and adds_up(b) == 0, b                # Tennessee Valley Authority
    assert b["_src"]["totalLiabilities"] == "the filing's own name: TotalLiabilities", b["_src"]
    off = build(base, cik=1, fetch=filing([("own:TotalLiabilities", None, Q3, 41676 * M), ("own:ProprietaryCapital", None, Q3, 20 * M)]))["balanceQuarterly"][0]
    assert "totalLiabilities" not in off, "own totals that don't add up to the assets aren't taken"
    aiv = build([B("Assets", 1106174000), B("Liabilities", 711155000), B("RedeemableNoncontrollingInterestEquityCarryingAmount", 20 * M)], cik=1,
                fetch=filing([("own:NetAssetsInLiquidation", None, Q3, 395019000), ("own:NetAssetsInLiquidationAttributableToParent", None, Q3, 382200000)]))["balanceQuarterly"][0]
    assert (aiv["totalEquity"], aiv["totalStockholdersEquity"]) == (395019000, 382200000) and "temporaryEquity" not in aiv, aiv      # Aimco, being wound up
    q = [B("Assets", 900 * M), Q("NetIncomeLoss", 17 * M)]
    r = build(q, cik=1, fetch=filing([("own:VoyageRevenues", "2026-07-01", Q3, 39 * M), ("own:VoyageRevenues", "2026-01-01", Q3, 118 * M)]))["incomeQuarterly"][0]
    assert r["revenue"] == 39 * M, r                                                                                             # Dynagas LNG Partners: the quarter, not nine months


def test_sales_between_a_companys_own_segments_are_no_revenue():
    X, AX = "RevenueFromContractWithCustomerExcludingAssessedTax", "ConsolidationItemsAxis"
    rows = [B("Assets", 34000 * M), Q("Revenues", 5205 * M), Q(X, 4559 * M), Q("NetIncomeLoss", 500 * M)]
    f = filing([("us-gaap:Revenues", "2026-07-01", Q3, 5205 * M), ("us-gaap:Revenues", "2026-07-01", Q3, -646 * M, {AX: "IntersegmentEliminationMember"})])
    d = build(rows, cik=1, fetch=f, ask={"revenue"})
    assert d["incomeQuarterly"][0]["revenue"] == 4559 * M and "between its own segments" in d["gross"], d                        # Republic Services
    asked = []
    assert build(rows, cik=1, fetch=filing([], asked), old=d)["incomeQuarterly"][0]["revenue"] == 4559 * M and not asked, "known once, for every period after"
    f = fs.facts_from(rep.net_revenue(facts(rows)))
    assert f["revenue"]["quarterly"][-1]["val"] == 4559 * M, "and in the bot's figures"
    assert build(rows, cik=1, fetch=filing([]), ask={"revenue"})["incomeQuarterly"][0]["revenue"] == 5205 * M, "leases or interest on top of the contracts: it stands"


def test_a_class_of_shares_inside_worked_out_liabilities():
    PC, AX = "PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest", "StatementClassOfStockAxis"
    rows = [B("Assets", 4295812000), B("LiabilitiesAndStockholdersEquity", 4295812000), B(PC, -297172000), B("RedeemableNoncontrollingInterestEquityCarryingAmount", 617000)]
    f = filing([("us-gaap:TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests", None, Q3, 289782000, {AX: "SeriesDPreferredStockMember"}),
                ("us-gaap:RedeemableNoncontrollingInterestEquityCarryingAmount", None, Q3, 617000), ("us-gaap:LiabilitiesCurrent", None, Q3, 754 * M)])
    was = build(rows, cik=1, fetch=f)["balanceQuarterly"][0]
    assert was["totalLiabilities"] == 4592367000, "nothing says so in the figures themselves"
    d = build(rows, cik=1, fetch=f, ask={"totalLiabilities"})
    b = d["balanceQuarterly"][0]
    assert b["totalLiabilities"] == 4592367000 - 289782000 and b["temporaryEquity"] == 290399000 and adds_up(b) == 0, b           # NGL Energy Partners
    assert build(rows, cik=1, old=d)["balanceQuarterly"][0] == b, "kept"
    rows = [B("Assets", 1374707000), B("LiabilitiesAndStockholdersEquity", 1374707000), B("Liabilities", 281994000), B(PC, 792235000)]
    f = filing([("us-gaap:TemporaryEquityCarryingAmountAttributableToParent", None, Q3, 300478000, {"LimitedPartnersCapitalAccountByClassAxis": "SeriesBMember"})])
    assert adds_up(build(rows, cik=1, fetch=f)["balanceQuarterly"][0]) == 0                                                       # Black Stone Minerals


def test_a_restated_nine_months_is_not_taken_from_the_year_as_filed():
    y = lambda s, e, v, form, filed: ("OperatingIncomeLoss", s, e, v * M, form, filed)      # noqa: E731
    d = build([("Assets", None, "2025-12-31", M, "10-K", "2026-02-20"), y("2025-01-01", "2025-12-31", 660, "10-K", "2026-02-20"), y("2025-01-01", "2025-09-30", 547, "10-Q", "2025-10-30"),
               y("2025-01-01", "2025-09-30", 1479, "10-Q", "2026-10-30")])
    q4 = next(r for r in d["incomeQuarterly"] if r["date"] == "2025-12-31")
    assert q4["operatingIncome"] == 113 * M, q4                                                                                 # Digital Realty: not -819
    d = build([("Assets", None, "2025-12-31", M, "10-K", "2026-02-20"), y("2025-01-01", "2025-12-31", 21600, "10-K", "2026-02-20"), y("2025-01-01", "2025-09-30", 19800, "10-Q", "2025-11-05"),
               y("2025-01-01", "2025-09-30", 16500, "10-Q", "2026-11-05")])
    q4 = next(r for r in d["incomeQuarterly"] if r["date"] == "2025-12-31")
    assert q4["operatingIncome"] == 5100 * M, "Occidental: the 10-K's year was already without the business it sold"


def test_cash_at_the_end_alone_is_no_cash_flow_statement():
    d = build([("Assets", None, "2025-03-31", 783 * M, "10-K", "2025-06-23"), ("Assets", None, "2024-12-31", 824 * M, "10-K", "2025-06-23"),
               ("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", None, "2025-03-31", 17 * M, "10-K", "2025-06-23"),
               ("NetCashProvidedByUsedInOperatingActivities", "2024-01-01", "2024-12-31", 9 * M, "10-K", "2025-06-23")], "0331")
    assert [r["date"] for r in d["cashflow"]] == ["2024-12-31"] and d["balance"][0]["date"] == "2025-03-31", d["cashflow"]        # Ellington Credit


def test_a_filing_is_read_once():
    asked, rows = [], sheet(1000 * M, 500 * M, 300 * M)
    d = build(rows, cik=1, fetch=filing([("us-gaap:Assets", None, Q3, 1000 * M)], asked))
    assert asked and d["looked"] == {Q3: 1000 * M}, d.get("looked")
    n = len(asked)
    e = build(rows, cik=1, fetch=filing([("us-gaap:Assets", None, Q3, 1000 * M)], asked), old=d)
    assert len(asked) == n and e["looked"] == d["looked"], "nothing adds up there: not asked for again the next night"


# -------------------------------------------------------------------------------- the right line under several names --
def quarter(*rows):
    return build([B("Assets", 100 * M)] + list(rows))


def test_net_income_is_the_companys_own_share():
    ni = lambda *r: (lambda q: (q["netIncome"], q["_src"]["netIncome"]))(quarter(*[Q(c, v * M) for c, v in r])["incomeQuarterly"][0])      # noqa: E731
    COM, ALL, NCI, RED = ("NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss", "NetIncomeLossAttributableToNoncontrollingInterest",
                          "NetIncomeLossAttributableToRedeemableNoncontrollingInterest")
    assert ni((COM, 1627), (ALL, 1821), (NCI, 15))[0] == 1806 * M                       # Occidental: before its preferred dividends
    assert ni((ALL, 149), (NCI, 100))[0] == 49 * M                                      # Hagerty: 100 of 149 are other owners'
    assert ni((ALL, 228), (RED, 147))[0] == 81 * M                                      # Hamilton
    assert ni((ALL, 33053), ("ProfitLossFromContinuingOperationsAttributableToNoncontrollingInterests", 13622))[0] == 19431 * M        # Femsa
    assert ni((COM, 2260), (ALL, 2733), (NCI, 36), (RED, 167))[0] == 2530 * M           # Venture Global: both kinds
    assert ni((COM, -269), (ALL, -225)) == (-225 * M, "derived: consolidated net income (no other owners) (ProfitLoss)")      # Global Net Lease
    assert ni((COM, 104), (ALL, 158), (NCI, 1), ("PreferredStockDividendsAndOtherAdjustments", 2))[0] == 106 * M              # Highwoods: other owners given in part only
    assert ni(("NetIncomeLoss", 22), (ALL, 51), (NCI, 9)) == (22 * M, "NetIncomeLoss")  # the filing's own line stands
    got = quarter(Q(COM, 1182 * M), Q(ALL, 1187 * M), B("MinorityInterest", 129 * M), Q("PreferredStockDividendsIncomeStatementImpact", 5 * M))["incomeQuarterly"][0]
    assert got["netIncome"] == 1182 * M, "5 million apart, and a subsidiary's preferred stock beside it: the common figure stands (Ameren)"
    got = quarter(Q(COM, 43 * M), Q(ALL, 73 * M), B("MinorityInterest", 800 * M))["incomeQuarterly"][0]
    assert got["netIncome"] == 43 * M, "other owners, their share not given: never the whole for the part (Empire State Realty)"


def test_cash_is_the_balance_sheets():
    cash = lambda *r: build([B("Assets", 90000 * M)] + [B(c, v * M) for c, v in r])["balanceQuarterly"][0].get("cashAndCashEquivalents")      # noqa: E731
    TOT = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
    held = (("RestrictedCashCurrent", 289), ("RestrictedCashNoncurrent", 826))
    assert cash((TOT, 13919), ("CashAndCashEquivalentsFairValueDisclosure", 12800), *held) == 12804 * M                # Chevron: its fair-value note confirms it
    assert cash((TOT, 13919), *held) == 13919 * M                                                                      # nothing confirms it: the total stands
    assert cash((TOT, 343338), ("RestrictedCashAndCashEquivalents", 29000)) == 343338 * M                              # JPMorgan: the balance sheet carries the total
    assert cash((TOT, 1228), ("Cash", 1124), ("RestrictedCashCurrent", 104)) == 1124 * M                               # American Airlines
    assert cash((TOT, 5488), ("Cash", 250)) == 5488 * M                                                                # Target: 250 is the cash in its stores
    assert cash(("CashAndCashEquivalentsAtCarryingValue", 0), ("Cash", 5)) == 5 * M                                    # Indonesia Energy
    assert cash((TOT, 0)) is None                                                                                      # Cinemark: the parent alone's 0, no cash flow statement
    zero = build([B("Assets", 90000 * M), B(TOT, 0), Q("NetCashProvidedByUsedInOperatingActivities", 575 * M)])["balanceQuarterly"][0]
    assert zero["cashAndCashEquivalents"] == 0, "Antero Resources holds no cash, and says so"
    y = build([("Cash", None, "2025-12-31", 3521 * M, "10-K", "2026-02-10"), ("Assets", None, "2025-12-31", 90000 * M, "10-K", "2026-02-10"),
               ("CashAndCashEquivalentsAtCarryingValue", None, "2025-12-31", 18234 * M, "10-Q", FILED), ("NetIncomeLoss", "2025-01-01", "2025-12-31", M, "10-K", "2026-02-10")])
    assert y["balance"][0]["cashAndCashEquivalents"] == 18234 * M, "AT&T: the 10-K tags a note's cash, the next 10-Q the balance sheet's"


def test_revenue_and_cash_flow_are_the_totals():
    rev = lambda *r: (lambda q: q.get("revenue"))(quarter(Q("NetIncomeLoss", M), *[Q(c, v * M) for c, v in r])["incomeQuarterly"][0])      # noqa: E731
    X, I = "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax"      # noqa: E741
    assert rev(("Revenues", 0), (X, 1238)) == 1238 * M                                                                 # Flowserve
    assert rev(("Revenues", 326), (X, 6452), ("GrossProfit", 4668), ("CostOfRevenue", 1784)) == 6452 * M               # Autohome
    assert rev((X, 13040), (I, 11141), ("GrossProfit", 4275), ("CostOfGoodsAndServicesSold", 6866)) == 11141 * M       # Molson Coors: after excise taxes
    assert rev(("Revenues", 119), (X, 905), ("OperatingIncomeLoss", -640), ("CostsAndExpenses", 759)) == 119 * M         # California Resources: hedging losses inside the total
    assert rev(("Revenues", 11.1), (X, 314.9), ("OperatingIncomeLoss", 20), ("CostsAndExpenses", 294.9)) == 314.9 * M  # Xponential Fitness
    assert rev(("Revenues", 1959), (X, 2239)) == 1959 * M                                                              # a hedging loss is part of the total: it stands
    assert rev((X, 10), ("InterestIncomeExpenseNet", 156), ("NoninterestIncome", 43)) == 199 * M                       # Bank of Hawaii
    assert rev(("OperatingIncomeLoss", 3292), ("OperatingExpenses", 10926)) == 14218 * M                               # TVA
    PRE = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    assert rev(("InterestIncomeExpenseNet", 41.1), (PRE, 44.6), ("NoninterestExpense", 16.4)) == 61 * M                # Angel Oak Mortgage: with its gains
    assert rev(("InterestIncomeExpenseNet", 20), (PRE, 21), ("OperatingExpenses", 4)) is None                          # Ladder: operating expenses are one of its costs
    assert rev(("InterestIncomeExpenseNet", 6.1), (PRE, 2.8), ("OperatingExpenses", 4.6), ("OtherNonoperatingIncomeExpense", 1.3)) == 7.4 * M      # Rithm Property Trust: its other income closes the sum
    none = quarter(Q("OperatingIncomeLoss", -20577000), Q("OperatingExpenses", 20577000), Q("NetIncomeLoss", -6464000))["incomeQuarterly"][0]
    assert none["revenue"] == 0 and none["_src"]["revenue"].startswith("derived: no sales"), none                      # Net Power
    odd = quarter(Q("OperatingIncomeLoss", -30 * M), Q("OperatingExpenses", 20 * M))["incomeQuarterly"][0]
    assert "revenue" not in odd, "a loss above the expenses isn't revenue below zero"
    Y = lambda c, v: (c, "2025-02-02", "2026-01-31", v * M, "10-K", "2026-03-20")      # noqa: E731
    flow = lambda moved: build([B("Assets", M), Y("NetCashProvidedByUsedInOperatingActivitiesContinuingOperations", 2191),      # noqa: E731
                                Y("CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations", 343), Y("NetCashProvidedByUsedInInvestingActivities", -1000),
                                Y("NetCashProvidedByUsedInFinancingActivities", -1400),
                                Y("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect", moved)], "0131")["cashflow"][0]
    cf = flow(2191 + 343 - 1000 - 1400)
    assert cf["operatingCashFlow"] == 2534 * M and "discontinued" in cf["_src"]["operatingCashFlow"], cf               # Dollar Tree: its change in cash holds both
    assert flow(2191 - 1000 - 1400)["operatingCashFlow"] == 2191 * M, "DuPont: the first name is the statement's own total"


def test_the_bots_facts_get_the_same_lines():
    """data/sec/<T>.json "facts" (pipeline/fundamentals.py -> the bot) comes from the same reader."""
    f = fs.facts_from(facts([Q("Revenues", 0), Q("RevenueFromContractWithCustomerExcludingAssessedTax", 1238 * M), Q("ProfitLoss", 149 * M),
                             Q("NetIncomeLossAttributableToNoncontrollingInterest", 100 * M), B("StockholdersEquity", 5 * M)]))
    assert f["revenue"]["quarterly"][-1]["val"] == 1238 * M and f["netIncome"]["quarterly"][-1]["val"] == 49 * M and "how" not in f["netIncome"]["quarterly"][-1], f


if __name__ == "__main__":
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception:                        # noqa: BLE001
            import traceback
            fail += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
