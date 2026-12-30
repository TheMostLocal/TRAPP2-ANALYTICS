# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_fin_audit.py
#  z220 - the SEC-first merge (what the Financials page shows - the app's finmerge.js follows the same rules) and the
#  audit (missing / stale / disagree / identity / ratio -> Review items; XTRAPP fixes and decisions respected).
#  The Yahoo side is shaped like the books' real NVDA file on 12-17 (month-end dates, no current liabilities, ends
#  2026-07-31); the SEC side is tests/test_sec_statements.py's NVIDIA-shaped build. Offline, < 1 s.
#  Run: python tests/test_fin_audit.py
# ============================================================
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import fin_audit as fa  # noqa: E402
import test_sec_statements as T  # noqa: E402

M = 1_000_000


def yahoo(netincome=120067, ccy="USD", with_cl=False):
    """The books' Yahoo file: annual + quarterly, month-end dates, no totalCurrentLiabilities (as on 12-17)."""
    def bal(date, ta, tl, eq, ca, cash, debt):
        r = {"calendarYear": date[:4], "date": date, "totalAssets": ta * M, "totalLiabilities": tl * M, "totalStockholdersEquity": eq * M,
             "totalCurrentAssets": ca * M, "cashAndCashEquivalents": cash * M, "totalDebt": debt * M, "netDebt": (debt - cash) * M}
        if with_cl:
            r["totalCurrentLiabilities"] = 31920 * M
        return r
    return {"ticker": "NVDA", "source": "yahoo", "currency": "USD", "financialCurrency": ccy, "updated": "2026-12-13T20:51:19Z",
            "income": [{"calendarYear": "2026", "date": "2026-01-31", "revenue": 215938 * M, "costOfRevenue": 62475 * M,
                        "grossProfit": 153463 * M, "operatingIncome": 130387 * M, "netIncome": netincome * M, "ebitda": 133000 * M, "epsdiluted": 4.90},
                       {"calendarYear": "2022", "date": "2022-01-31", "revenue": 26914 * M, "netIncome": 9752 * M}],
            "balance": [bal("2026-01-31", 206803, 49510, 157293, 125605, 10605, 11040), bal("2022-01-31", 44187, 17575, 26612, 28829, 1990, 11687)],
            "cashflow": [{"calendarYear": "2026", "date": "2026-01-31", "operatingCashFlow": 102724 * M, "capitalExpenditure": -6100 * M,
                          "freeCashFlow": 96624 * M}],
            "incomeQuarterly": [{"date": d, "revenue": v * M, "netIncome": n * M} for d, v, n in
                                (("2026-07-31", 96221, 55000), ("2026-04-30", 81610, 46000), ("2026-01-31", 68127, 42960), ("2025-10-31", 57006, 31910))],
            "balanceQuarterly": [bal("2026-07-31", 320272, 91288, 228984, 197412, 22443, 38351)],
            "cashflowQuarterly": []}


def sec():
    d = T.build()
    d["updated"] = "2026-12-18T01:00:00Z"
    return d


def test_merge_sec_first_yahoo_in_the_gaps():
    m = fa.merge(yahoo(netincome=110000), sec())
    assert m["source"] == "sec+yahoo" and m["currency"] == "USD"
    a = m["balance"][0]
    assert a["date"] == "2026-01-25" and a["totalCurrentLiabilities"] == 31920 * M and a["_src"]["totalCurrentLiabilities"] == "LiabilitiesCurrent"
    i = m["income"][0]
    assert i["ebitda"] == 133000 * M and i["_src"]["ebitda"] == "yahoo"              # the SEC fixture has no D&A: Yahoo fills
    assert i["_chk"]["netIncome"] == {"yahoo": 110000 * M, "pct": round((120067 - 110000) / 120067 * 100, 2)}
    assert "revenue" not in i.get("_chk", {})
    assert [r["date"] for r in m["balance"]][-1] == "2022-01-31" and m["balance"][-1]["_src"]["totalAssets"] == "yahoo"   # older Yahoo year kept
    assert m["balanceQuarterly"][0]["date"] == "2026-10-25" and m["latestBalance"] == "2026-10-25"
    q = {r["date"]: r for r in m["balanceQuarterly"]}
    assert "2026-07-31" not in q and q["2026-07-26"]["totalAssets"] == 320272 * M     # Yahoo's 07-31 balance, dated as the SEC's 07-26 quarter
    assert q["2026-07-26"]["_ydate"] == "2026-07-31" and q["2026-07-26"]["_src"]["totalAssets"] == "yahoo"
    assert m["ttm"]["through"] == "2026-10-25" and m["ttm"]["revenue"] == (81610 + 96221 + 115844 + 68127) * M


def test_merge_other_currency_and_yahoo_only():
    m = fa.merge(yahoo(ccy="TWD"), sec())
    assert m["source"] == "sec+yahoo" and all("yahoo" not in (r.get("_src") or {}).values() for r in m["balance"])
    m = fa.merge(yahoo(), None)
    assert m["source"] == "yahoo" and m["balance"][0]["date"] == "2026-01-31" and m["latestBalance"] == "2026-07-31"
    assert "totalCurrentLiabilities" not in m["balance"][0]
    assert m["ttm"]["through"] == "2026-07-31" and m["ttm"]["revenue"] == (96221 + 81610 + 68127 + 57006) * M   # four consecutive quarters
    m = fa.merge(None, None)
    assert m["source"] is None and m["balance"] == []


def test_merge_fixes_on_top():
    fx = {"balance|2026-10-25|inventory": {"value": 1.0, "setAt": "2026-12-18T01:00:00Z"},
          "balance|2026-01-25|accountPayables": {"na": True, "note": "not reported separately"}}
    m = fa.merge(yahoo(), sec(), fx)
    q = m["balanceQuarterly"][0]
    assert q["inventory"] == 1.0 and q["_src"]["inventory"] == "fixed (XTRAPP)"
    a = m["balance"][0]
    assert "accountPayables" not in a and a["_na"]["accountPayables"] == "not reported separately"
    # a year and its 4th quarter end on the same date: an income fix names its table; a balance fix covers the instant
    y = {"source": "yahoo", "income": [{"date": "2026-01-31", "revenue": 100.0}], "incomeQuarterly": [{"date": "2026-01-31", "revenue": 30.0}],
         "balance": [{"date": "2026-01-31", "totalAssets": 9.0}], "balanceQuarterly": [{"date": "2026-01-31", "totalAssets": 9.0}]}
    m = fa.merge(y, None, {"incomeQuarterly|2026-01-31|netIncome": {"value": 7.0}, "balance|2026-01-31|totalCurrentLiabilities": {"value": 2.0}})
    assert m["incomeQuarterly"][0]["netIncome"] == 7.0 and "netIncome" not in m["income"][0]
    assert m["balance"][0]["totalCurrentLiabilities"] == 2.0 == m["balanceQuarterly"][0]["totalCurrentLiabilities"]
    assert fa.has_fix({"incomeQuarterly|2026-01-31|netIncome": {"value": 7.0}}, "income", "Quarterly", "2026-01-31", "netIncome")
    assert not fa.has_fix({"incomeQuarterly|2026-01-31|netIncome": {"value": 7.0}}, "income", "", "2026-01-31", "netIncome")
    assert not fa.has_fix({"incomeQuarterly|2026-01-31|netIncome": {"del": True, "setAt": "x"}}, "income", "Quarterly", "2026-01-31", "netIncome")


def test_merge_reporting_currency_and_empty_periods():
    """z221: TSM's SEC statements in TWD + its Yahoo file in TWD -> Yahoo fills (the quarters); a USD Yahoo file doesn't;
    Yahoo's all-blank fifth year is dropped."""
    import test_sec_statements as S
    sec = S.ss.build(S.tsm_facts(), fye="1231", ticker="TSM", facts_from=S.fs.facts_from)
    y = {"ticker": "TSM", "source": "yahoo", "currency": "USD", "financialCurrency": "TWD", "updated": "2026-12-13T20:51:19Z",
         "income": [{"date": "2024-12-31", "revenue": 2894.3e9, "ebitda": 2100e9, "researchAndDevelopmentExpenses": 204.2e9}, {"date": "2021-12-31"}],
         "incomeQuarterly": [{"date": d, "revenue": v * 1e9, "netIncome": n * 1e9} for d, v, n in
                             (("2025-09-30", 989.9, 452.3), ("2025-06-30", 933.8, 398.3), ("2025-03-31", 839.3, 361.6), ("2024-12-31", 868.5, 374.7))],
         "balance": [], "cashflow": [], "balanceQuarterly": [{"date": "2025-09-30", "totalAssets": 7300e9}], "cashflowQuarterly": []}
    m = fa.merge(y, sec)
    assert m["currency"] == "TWD" and m["financialCurrency"] == "TWD" and m["source"] == "sec+yahoo"
    a = m["income"][0]
    assert a["revenue"] == 2894.3e9 and a["_src"]["revenue"] == "Revenue" and a["researchAndDevelopmentExpenses"] == 204.2e9
    assert a["_src"]["researchAndDevelopmentExpenses"] == "yahoo" and a["ebitda"] == 1981.3e9 and a["_chk"]["ebitda"]["yahoo"] == 2100e9
    assert [r["date"] for r in m["income"]] == ["2024-12-31", "2023-12-31", "2022-12-31"]          # the blank 2021 row dropped
    assert [r["date"] for r in m["incomeQuarterly"]][:2] == ["2025-09-30", "2025-06-30"] and m["ttm"]["through"] == "2025-09-30"
    assert m["latestBalance"] == "2025-09-30"
    m = fa.merge(dict(y, financialCurrency="USD"), sec)                                            # another currency: no fill
    assert m["incomeQuarterly"] == [] and "researchAndDevelopmentExpenses" not in m["income"][0]


def test_audit_yahoo_only_today():
    """NVDA on 12-17: Yahoo only, no current liabilities, the SEC has the quarter to 2026-10-25."""
    secdoc = {"profile": {"sic": "3674"}, "periodic": {"period": "2026-10-25", "filed": "2026-12-09"}}
    m = fa.merge(yahoo(), None)
    line, items = fa.audit_ticker("NVDA", m, None, secdoc, {"name": "NVIDIA Corp", "marketcap": "3.1e12"}, None, {})
    ids = {x["id"]: x for x in items}
    assert "fin:NVDA:missing:balance:2026-01-31:totalCurrentLiabilities" in ids
    assert ids["fin:NVDA:missing:balance:2026-01-31:totalCurrentLiabilities"]["sev"] == "error"
    st = ids["fin:NVDA:stale:2026-10-25"]
    assert st["sev"] == "stale" and st["shown"] == "2026-07-31" and "2026-12-09" in st["detail"]
    assert line["s"] == "stale" and "totalCurrentLiabilities" in line["m"] and line["st"] == ["2026-07-31", "2026-10-25"]
    assert all(x["type"] == "dataCheck" and x["ticker"] == "NVDA" and x["mcap"] == 3.1e12 for x in items)


def test_audit_with_sec_resolved_and_fixed():
    s = sec()
    m = fa.merge(yahoo(netincome=110000), s)
    line, items = fa.audit_ticker("NVDA", m, s, {"profile": {"sic": "3674"}, "periodic": {"period": "2026-10-25"}}, {}, None, {})
    kinds = sorted({x["kind"] for x in items})
    assert kinds == ["disagree"] and items[0]["field"] == "netIncome" and items[0]["values"] == {"sec": 120067 * M, "yahoo": 110000 * M}
    assert line["s"] == "check" and not line.get("m") and not line.get("st")
    line, items = fa.audit_ticker("NVDA", m, s, {}, {}, None, {items[0]["id"]: "2026-12-18T02:00:00Z"})
    assert items == [] and line["s"] == "ok"                                          # resolved in Review = not raised again
    # a missing field fixed through Review (XTRAPP finFixes) isn't missing any more
    y = yahoo()
    m = fa.merge(y, None, {"balance|2026-01-31|totalCurrentLiabilities": {"value": 31920 * M}})
    _, items = fa.audit_ticker("NVDA", m, None, {}, {}, {"balance|2026-01-31|totalCurrentLiabilities": {"value": 31920 * M}}, {})
    assert not any(x["id"].endswith(":balance:2026-01-31:totalCurrentLiabilities") for x in items)


def test_audit_bank_identity_ratio():
    bank = {"source": "yahoo", "balance": [{"date": "2026-09-30", "totalAssets": 100.0, "totalLiabilities": 90.0, "totalStockholdersEquity": 10.0,
                                             "cashAndCashEquivalents": 5.0}],
            "income": [{"date": "2026-09-30", "revenue": 10.0, "netIncome": 2.0, "epsdiluted": 1.0}],
            "cashflow": [{"date": "2026-09-30", "operatingCashFlow": 3.0, "capitalExpenditure": -1.0}]}
    m = fa.merge(bank, None)
    _, items = fa.audit_ticker("JPM", m, None, {"profile": {"sic": "6021"}}, {}, None, {})
    assert items == []                                                                 # no current items, no cost of revenue: n/a
    bad = json.loads(json.dumps(bank))
    bad["balance"][0].update(totalLiabilities=50.0, totalStockholdersEquity=30.0, totalCurrentAssets=120.0)
    _, items = fa.audit_ticker("XYZ", fa.merge(bad, None), None, {"profile": {"sic": "6021"}}, {}, None, {})
    k = {x["id"]: x for x in items}
    assert "fin:XYZ:identity:2026-09-30" not in k and "fin:XYZ:identity2:2026-09-30" in k   # 20 % off without minority interest: not raised
    bad["balance"][0].update(totalStockholdersEquity=5.0)
    _, items = fa.audit_ticker("XYZ", fa.merge(bad, None), None, {"profile": {"sic": "6021"}}, {}, None, {})
    assert {x["id"]: x for x in items}["fin:XYZ:identity:2026-09-30"]["sev"] == "error"     # 45 % off: raised
    nci = json.loads(json.dumps(bank))
    nci["balance"][0].update(totalLiabilities=60.0, totalStockholdersEquity=30.0, totalEquity=37.0)   # with minority interest: must balance
    _, items = fa.audit_ticker("BX", fa.merge(nci, None), None, {"profile": {"sic": "6282"}}, {}, None, {})
    assert {x["id"]: x for x in items}["fin:BX:identity:2026-09-30"]["sev"] == "watch"      # 3 % off
    s = sec()
    m = fa.merge(None, s)
    _, items = fa.audit_ticker("NVDA", m, s, {}, {"currentRatio": "2.0"}, None, {})
    r = [x for x in items if x["kind"] == "ratio"]
    assert r and r[0]["values"]["ours"] == round(200000 / 40000, 3) and r[0]["values"]["yahoo"] == 2.0


def test_suggestions():
    assert fa.suggest("totalLiabilities", {"totalAssets": 100.0, "totalStockholdersEquity": 60.0}) == (40.0, "total assets - shareholders' equity (ignores minority interest)")
    assert fa.suggest("costOfRevenue", {"revenue": 10.0, "grossProfit": 7.0})[0] == 3.0
    assert fa.suggest("totalCurrentLiabilities", {"totalAssets": 1.0}) is None
    v, how = fa.suggest("epsdiluted", {"netIncome": 120.0, "weightedAverageShsOutDil": 24.5})
    assert v == round(120 / 24.5, 4) and "ADR ratio" in how and fa.fmtv(v) == "4.90" and fa.fmtv(31920e6) == "31,920,000,000"
    assert fa.old_mapping({"balance": [{"totalAssets": 1}]}) and not fa.old_mapping({"mapping": "z220", "balance": [{"totalAssets": 1}]})
    assert not fa.old_mapping({"balance": [{"totalAssets": 1, "totalCurrentLiabilities": None}]}) and not fa.old_mapping(None)


def test_run_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        books, data = Path(tmp) / "books", Path(tmp) / "data"
        for b, rows in (("TRAPP2", [{"ticker": "NVDA", "asset_class": "Equity", "isetf": "false", "isfund": "false", "marketcap": "3e12", "name": "NVIDIA"},
                                    {"ticker": "SPY", "asset_class": "Equity", "isetf": "true", "isfund": "false"},
                                    {"ticker": "GC=F", "asset_class": "Future"}]),
                        ("TRAPP2-4", [{"ticker": "ZZZ", "asset_class": "Equity", "isetf": "false", "isfund": "false", "marketcap": "1e9", "sector": "Industrials"},
                                      {"ticker": "DTW", "asset_class": "Equity", "isetf": "false", "isfund": "false", "name": "DTE Energy Company JR SUB DB 2017 E"},
                                      {"ticker": "TSM", "asset_class": "Equity", "isetf": "false", "isfund": "false", "marketcap": "1.2e12", "sector": "Technology"}])):
            (books / b / "data" / "financials").mkdir(parents=True)
            (books / b / "data" / "master.json").write_text(json.dumps(rows))
        (books / "TRAPP2" / "data" / "financials" / "NVDA.json").write_text(json.dumps(yahoo()))
        (books / "TRAPP2-4" / "data" / "financials" / "TSM.json").write_text(json.dumps(dict(yahoo(), ticker="TSM")))
        (data / "fin").mkdir(parents=True)
        (data / "sec").mkdir(parents=True)
        (data / "sec" / "NVDA.json").write_text(json.dumps({"profile": {"sic": "3674"}, "periodic": {"period": "2026-10-25", "filed": "2026-12-09"}, "facts": {"x": 1}}))
        doc = fa.run(books, data, {}, now="2026-12-18T03:00:00Z")
        c = doc["counts"]
        assert c["equities"] == 4 and c["withYahoo"] == 2 and c["withSec"] == 0 and c["none"] == 1 and c["pendingSec"] == 1 and c["listedDebt"] == 1
        assert doc["tickers"]["ZZZ"]["s"] == "none" and doc["tickers"]["DTW"]["s"] == "debt"
        n = doc["tickers"]["NVDA"]
        assert n["s"] == "stale" and n["p"] == 1 and "totalCurrentLiabilities" in n["m"]
        ids = [x["id"] for x in doc["items"]]
        assert not any(i.startswith("fin:NVDA:") for i in ids) and c["heldBack"] >= 2       # the SEC run fills NVDA's gaps itself
        # TSM's file predates the z220 mapping: its current-liabilities gap waits for the books' refresh, the rest go to Review
        assert c["pendingBooks"] == 2 and doc["tickers"]["TSM"]["w"] == "books"
        card = [x for x in doc["items"] if x["ticker"] == "TSM"][0]
        assert not {"totalCurrentLiabilities", "epsdiluted"} & {f["field"] for f in card["fields"]} and card["sev"] == "watch"
        assert ids[0] == "fin:ZZZ:none"                                                      # errors first
        # z221: TSM has a CIK - until the nightly bulk build has run, its gaps wait for it; after, they're real
        (data / "sec" / "TSM.json").write_text(json.dumps({"ticker": "TSM", "cik": 1046179, "facts": {}}))
        d2 = fa.run(books, data, {}, now="2026-12-18T03:05:00Z")
        assert not any(x["ticker"] == "TSM" for x in d2["items"]) and d2["tickers"]["TSM"].get("p") == 1
        (data / "fin" / "_bulk.json").write_text(json.dumps({"build": "z221", "counts": {"companies": 1800}}))
        d2 = fa.run(books, data, {}, now="2026-12-18T03:06:00Z")
        assert any(x["ticker"] == "TSM" for x in d2["items"]) and not d2["tickers"]["TSM"].get("p")
        # refreshed with the z220 mapping and Yahoo still has no current liabilities: a real gap, an error card, resolvable once
        (books / "TRAPP2-4" / "data" / "financials" / "TSM.json").write_text(json.dumps(dict(yahoo(), ticker="TSM", mapping="z220")))
        doc = fa.run(books, data, {}, now="2026-12-18T03:10:00Z")
        ids = [x["id"] for x in doc["items"]]
        card = [x for x in doc["items"] if x["ticker"] == "TSM"][0]
        assert card["kind"] == "missing" and card["id"].startswith("fin:TSM:missing:") and {f["field"] for f in card["fields"]} >= {"totalCurrentLiabilities"}
        assert "current liabilities" in card["label"] and card["sev"] == "error" and ids[0] == card["id"]   # biggest error first
        assert doc["counts"]["pendingBooks"] == 1 and not doc["tickers"]["TSM"].get("w")
        doc = fa.run(books, data, {"reviewResolved": {card["id"]: "2026-12-18T05:00:00Z"}}, now="2026-12-18T03:30:00Z")
        assert not any(x["ticker"] == "TSM" for x in doc["items"]) and doc["counts"]["resolved"] == 1
        # z385: put back in Review since - the card is raised again
        doc = fa.run(books, data, {"reviewResolved": {card["id"]: "2026-12-18T05:00:00Z"}, "reviewHistory": [{"id": card["id"], "a": "undo", "at": "2026-12-18T06:00:00Z"}]}, now="2026-12-18T06:30:00Z")
        assert any(x["id"] == card["id"] for x in doc["items"]) and doc["counts"].get("resolved", 0) == 0
        # with the SEC statements built, NVDA is no longer stale or missing its current liabilities
        (data / "fin" / "NVDA.json").write_text(json.dumps(sec()))
        doc = fa.run(books, data, {}, now="2026-12-18T04:00:00Z")
        n = doc["tickers"]["NVDA"]
        assert n["src"] == "sec+yahoo" and not n.get("st") and "totalCurrentLiabilities" not in (n.get("m") or []) and not n.get("p")



# z229 - fewer false alarms (Collin's 1611 ET Market Wrap report, 12-18)
from datetime import date  # noqa: E402

TODAY = date(2026, 12, 18)


def _co(stmts, latest, taxonomy="us-gaap"):
    """A small SEC doc: {key: [rows]} + latest."""
    d = {"ticker": "X", "source": "sec", "currency": "USD", "financialCurrency": "USD", "taxonomy": taxonomy, "latest": latest}
    d.update(stmts)
    return d


def _inc(date_, **kw):
    r = {"date": date_, "revenue": 100.0, "netIncome": 10.0, "epsdiluted": 1.0, "operatingIncome": 15.0, "costOfRevenue": 60.0}
    r.update(kw)
    return {k: v for k, v in r.items() if v is not None}


def _bal(date_, **kw):
    r = {"date": date_, "totalAssets": 100.0, "totalLiabilities": 60.0, "totalStockholdersEquity": 40.0, "cashAndCashEquivalents": 5.0,
         "totalCurrentAssets": 30.0, "totalCurrentLiabilities": 20.0}
    r.update(kw)
    return {k: v for k, v in r.items() if v is not None}


def _cf(date_, **kw):
    r = {"date": date_, "operatingCashFlow": 12.0, "capitalExpenditure": -3.0}
    r.update(kw)
    return {k: v for k, v in r.items() if v is not None}


def test_z229_not_reported_lines_and_bank_capex():
    years = ("2025-12-31", "2024-12-31", "2023-12-31")
    sec_ = _co({"income": [_inc(d, costOfRevenue=None) for d in years], "balance": [_bal(d) for d in years],
                "cashflow": [_cf(d, capitalExpenditure=None) for d in years]}, {"annual": "2025-12-31", "filed": "2026-02-20"})
    m = fa.merge(None, sec_)
    line, items = fa.audit_ticker("SVC", m, sec_, {"profile": {"sic": "7370"}}, {}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "missing"]                     # never presented: not a gap
    assert line["na"] == ["capitalExpenditure", "costOfRevenue"] and not line.get("m")
    # once a line has ever been there, its absence is a gap again
    sec_["income"][2]["costOfRevenue"] = 55.0
    _, items = fa.audit_ticker("SVC", fa.merge(None, sec_), sec_, {"profile": {"sic": "7370"}}, {}, None, {}, today=TODAY)
    assert any(x["field"] == "costOfRevenue" for x in items if x["kind"] == "missing")
    # a bank's capex doesn't apply even when other banks show one
    bank = _co({"income": [_inc("2025-12-31", costOfRevenue=None, operatingIncome=None)], "balance": [_bal("2025-12-31")],
                "cashflow": [_cf("2025-12-31", capitalExpenditure=None)]}, {"annual": "2025-12-31"})
    _, items = fa.audit_ticker("BK", fa.merge(None, bank), bank, {"profile": {"sic": "6021"}}, {}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "missing"]


def test_z229_held_back_until_the_filing_is_due():
    # RY: the SEC has FY2025 (40-F); Yahoo has FY2026 (ended 2026-10-31) without net income - the 40-F isn't late yet
    sec_ = _co({"income": [_inc("2025-10-31")], "balance": [_bal("2025-10-31")], "cashflow": [_cf("2025-10-31")]},
               {"annual": "2025-10-31", "filed": "2025-12-03"}, taxonomy="ifrs-full")
    y = {"ticker": "RY", "currency": "USD", "financialCurrency": "USD",
         "income": [_inc("2026-10-31", netIncome=None), _inc("2025-10-31")], "balance": [_bal("2026-10-31"), _bal("2025-10-31")],
         "cashflow": [_cf("2026-10-31"), _cf("2025-10-31")]}
    m = fa.merge(y, sec_)
    _, items = fa.audit_ticker("RY", m, sec_, {"profile": {"sic": "6029"}}, {}, None, {}, today=TODAY)
    ni = [x for x in items if x["kind"] == "missing" and x["field"] == "netIncome"]
    assert ni and ni[0].get("wait") == "sec"
    _, items = fa.audit_ticker("RY", m, sec_, {"profile": {"sic": "6029"}}, {}, None, {}, today=date(2027, 4, 1))
    assert [x for x in items if x["kind"] == "missing" and x["field"] == "netIncome"][0].get("wait") is None   # 40-F late: raised


def test_z229_foreign_quarter_is_a_watch():
    sec_ = _co({"income": [_inc("2025-12-31")], "balance": [_bal("2025-12-31")], "cashflow": [_cf("2025-12-31")]},
               {"annual": "2025-12-31", "filed": "2026-04-20"}, taxonomy="ifrs-full")
    y = {"ticker": "PDD", "currency": "USD", "financialCurrency": "USD", "income": [_inc("2025-12-31")],
         "incomeQuarterly": [_inc("2026-09-30", revenue=None), _inc("2026-06-30")]}
    m = fa.merge(y, sec_)
    _, items = fa.audit_ticker("PDD", m, sec_, {}, {}, None, {}, today=TODAY)
    rv = [x for x in items if x["kind"] == "missing" and x["field"] == "revenue"][0]
    assert rv["sev"] == "watch" and "newest quarter is incomplete" in rv["detail"] and rv.get("wait") is None


def test_z229_newest_sec_quarter_waits_for_the_books():
    # ORCL: the 10-Q to 2026-11-30 was filed 12-12; the books' Yahoo file stops at 2026-08-31; Oracle tags no cost of
    # revenue, Yahoo gave one for every earlier quarter
    q = ("2026-11-30", "2026-08-31", "2026-05-31")
    sec_ = _co({"incomeQuarterly": [_inc(d, costOfRevenue=None) for d in q], "income": [_inc("2026-05-31", costOfRevenue=None)]},
               {"annual": "2026-05-31", "quarter": "2026-11-30", "balance": "2026-11-30", "filed": "2026-12-12"})
    y = {"ticker": "ORCL", "currency": "USD", "financialCurrency": "USD", "incomeQuarterly": [_inc(d) for d in q[1:]],
         "income": [_inc("2026-05-31")]}
    m = fa.merge(y, sec_)
    _, items = fa.audit_ticker("ORCL", m, sec_, {}, {}, None, {}, today=TODAY)
    c = [x for x in items if x["kind"] == "missing" and x["field"] == "costOfRevenue" and x["stmt"] == "incomeQuarterly"]
    assert c and c[0].get("wait") == "books"
    _, items = fa.audit_ticker("ORCL", m, sec_, {}, {}, None, {}, today=date(2027, 1, 20))
    c = [x for x in items if x["kind"] == "missing" and x["field"] == "costOfRevenue" and x["stmt"] == "incomeQuarterly"]
    assert c and c[0].get("wait") is None                                            # five weeks on: a human's


def test_z229_identity_temporary_equity_and_the_filings_total():
    s_ = _co({"balanceQuarterly": [_bal("2026-09-30", totalAssets=100.0, totalLiabilities=50.0, totalStockholdersEquity=35.0,
                                        totalEquity=38.0, temporaryEquity=12.0, totalLiabilitiesAndStockholdersEquity=100.0)]}, {})
    _, items = fa.audit_ticker("THC", fa.merge(None, s_), s_, {}, {}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "identity"]                     # 50 + 38 + 12 = 100
    s_["balanceQuarterly"][0].pop("temporaryEquity")
    _, items = fa.audit_ticker("THC", fa.merge(None, s_), s_, {}, {}, None, {}, today=TODAY)
    assert [x for x in items if x["kind"] == "identity"][0]["sev"] == "error"     # 12 % off without it
    a_ = _co({"balanceQuarterly": [_bal("2026-07-31", totalAssets=13967.0, totalLiabilities=6604.0, totalStockholdersEquity=7363.0,
                                        totalEquity=-233.0)]}, {})
    _, items = fa.audit_ticker("A", fa.merge(None, a_), a_, {}, {}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "identity"]                     # shareholders' equity balances to the dollar
    a_["balanceQuarterly"][0]["totalLiabilitiesAndStockholdersEquity"] = 12000.0
    _, items = fa.audit_ticker("A", fa.merge(None, a_), a_, {}, {}, None, {}, today=TODAY)
    assert {x["id"] for x in items if x["kind"] == "identity"} == {"fin:A:identity3:2026-07-31"}


def test_z229_ratio_banks_and_yahoo_a_quarter_behind():
    s_ = _co({"balanceQuarterly": [_bal("2026-11-30", totalCurrentAssets=30.0, totalCurrentLiabilities=20.0),
                                   _bal("2026-08-31", totalCurrentAssets=28.0, totalCurrentLiabilities=20.0)]}, {})
    m = fa.merge(None, s_)
    _, items = fa.audit_ticker("MU", m, s_, {}, {"currentRatio": "1.40"}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "ratio"]                         # Yahoo's 1.40 is last quarter's 28 / 20
    _, items = fa.audit_ticker("MU", m, s_, {}, {"currentRatio": "1.10"}, None, {}, today=TODAY)
    assert [x for x in items if x["kind"] == "ratio"]                             # neither quarter: raised
    _, items = fa.audit_ticker("WELL", m, s_, {}, {"currentRatio": "1.10", "industry": "REIT - Healthcare Facilities"}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "ratio"]                         # a REIT has no current ratio


def test_z229_bank_cash_not_compared():
    s_ = _co({"balance": [_bal("2025-12-31", cashAndCashEquivalents=100.0)]}, {"annual": "2025-12-31"})
    y = {"ticker": "HSBC", "currency": "USD", "financialCurrency": "USD", "balance": [_bal("2025-12-31", cashAndCashEquivalents=300.0)]}
    m = fa.merge(y, s_)
    _, items = fa.audit_ticker("HSBC", m, s_, {"profile": {"sic": "6029"}}, {}, None, {}, today=TODAY)
    assert not [x for x in items if x["kind"] == "disagree"]
    _, items = fa.audit_ticker("CVX", m, s_, {"profile": {"sic": "2911"}}, {}, None, {}, today=TODAY)
    assert [x for x in items if x["kind"] == "disagree" and x["field"] == "cashAndCashEquivalents"]


# ------------------------------------------------------------------------------------------------ z266 ---
def _avgo(se=None, newer=False):
    """AVGO's FY2026 year-end balance sheet (the SEC file tags only total equity); se: a shareholders' equity on the row."""
    row = {"date": "2026-11-01", "totalAssets": 203203000000, "totalLiabilities": 90715000000, "totalEquity": 112488000000,
           "_src": {"totalAssets": "Assets", "totalLiabilities": "Liabilities", "totalEquity": "StockholdersEquityIncludingPortion..."}}
    if se is not None:
        row["totalStockholdersEquity"] = se
        row["_src"]["totalStockholdersEquity"] = "derived: total equity (the filing reports no noncontrolling interest)"
    sec = {"ticker": "AVGO", "balance": [row]}
    if newer:
        sec["balanceQuarterly"] = [dict(row, date="2027-01-31", totalStockholdersEquity=118000000000,
                                        _src={"totalStockholdersEquity": "StockholdersEquity"})]
    return sec


FIX = {"balance|2026-11-01|totalStockholdersEquity": {"value": 112488000000, "note": "suggested: total assets - total liabilities",
                                                       "setAt": "2026-12-18T20:04:26.492Z"}}


def test_z266_manual_values_rechecked_sec_first():
    """§1r entry 45 (owner 12-22 1511 ET): a manual value is rechecked - the SEC filing first, Yahoo only a back-check."""
    today = fa._d("2026-12-23")
    sec = _avgo()
    recs, cards = fa.manual_check("AVGO", FIX, sec, None, fa.merge(None, sec, FIX), today)
    r = recs["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert r["status"] == "SEC has none" and not cards and r["value"] == 112488000000 and r["enteredAt"].startswith("2026-12-18")
    sec = _avgo(se=112488000000)                                       # z266's derivation: the filing's total equity
    recs, cards = fa.manual_check("AVGO", FIX, sec, None, fa.merge(None, sec, FIX), today)
    r = recs["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert r["status"] == "matches SEC" and r["secSource"].startswith("derived: total equity") and not cards
    sec = _avgo(se=110000000000)                                       # the filing says otherwise: Review, the page keeps yours
    m = fa.merge(None, sec, FIX)
    assert m["balance"][0]["totalStockholdersEquity"] == 112488000000 and m["balance"][0]["_src"]["totalStockholdersEquity"] == "fixed (XTRAPP)"
    recs, cards = fa.manual_check("AVGO", FIX, sec, None, m, today, mcap=1.6e12)
    assert recs["AVGO|balance|2026-11-01|totalStockholdersEquity"]["status"] == "differs from SEC" and len(cards) == 1
    c = cards[0]
    assert c["kind"] == "manual" and c["id"].startswith("fin:AVGO:manual:") and c["fixKey"] == "balance|2026-11-01|totalStockholdersEquity"
    assert c["values"] == {"manual": 112488000000, "sec": 110000000000, "yahoo": None} and c["sev"] == "watch" and c["mcap"] == 1.6e12
    assert "differs from the SEC filing" in c["label"] and "keep yours, or use the SEC's" in c["detail"]
    # Yahoo alone never overrides it: recorded, no card
    y = {"ticker": "AVGO", "balance": [{"date": "2026-11-02", "totalStockholdersEquity": 99000000000}]}
    recs, cards = fa.manual_check("AVGO", FIX, _avgo(), y, fa.merge(y, _avgo(), FIX), today)
    r = recs["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert r["status"] == "SEC has none" and r["yahooDiffers"] and r["yahoo"] == 99000000000 and not cards
    # the next filing for that line: expired (the page shows the new period by itself; the fix stays on its own period)
    sec = _avgo(se=112488000000, newer=True)
    m = fa.merge(None, sec, FIX)
    recs, _ = fa.manual_check("AVGO", FIX, sec, None, m, today)
    assert recs["AVGO|balance|2026-11-01|totalStockholdersEquity"]["expiredBy"] == {"period": "2027-01-31", "source": "SEC"}
    assert m["balanceQuarterly"][0]["totalStockholdersEquity"] == 118000000000
    # a fix whose period the page dates differently shows nowhere: recorded, compared at the nearest period
    fx2 = {"balance|2026-10-31|totalStockholdersEquity": dict(FIX["balance|2026-11-01|totalStockholdersEquity"])}
    sec = _avgo(se=110000000000)
    recs, cards = fa.manual_check("AVGO", fx2, sec, None, fa.merge(None, sec, fx2), today)
    r = recs["AVGO|balance|2026-10-31|totalStockholdersEquity"]
    assert r["notShown"] and r["secPeriod"] == "2026-11-01" and r["status"] == "differs from SEC" and len(cards) == 1


def test_z266_manual_history_never_deleted():
    d1, d2, d3 = fa._d("2026-12-23"), fa._d("2026-12-24"), fa._d("2026-12-26")
    recs, _ = fa.manual_check("AVGO", FIX, _avgo(), None, fa.merge(None, _avgo(), FIX), d1)
    h1 = fa.manual_history({}, recs, {"AVGO": FIX}, {"AVGO"}, d1)
    v = h1["values"]["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert v["firstSeen"] == v["statusSince"] == "2026-12-23" and h1["counts"]["secNone"] == 1 and h1["_schema"] == fa.MANUAL_SCHEMA
    h2 = fa.manual_history(h1, recs, {"AVGO": FIX}, {"AVGO"}, d2)
    assert h2 == h1                                                   # nothing changed: the file isn't rewritten
    sec = _avgo(se=112488000000)                                      # confirmed by the filing
    recs, _ = fa.manual_check("AVGO", FIX, sec, None, fa.merge(None, sec, FIX), d2)
    h2 = fa.manual_history(h1, recs, {"AVGO": FIX}, {"AVGO"}, d2)
    v = h2["values"]["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert v["status"] == "matches SEC" and v["statusSince"] == v["confirmedAt"] == "2026-12-24" and v["firstSeen"] == "2026-12-23"
    fx = {"balance|2026-11-01|totalStockholdersEquity": {"value": 112500000000, "setAt": "2026-12-25T10:00:00Z"}}   # re-entered
    recs, _ = fa.manual_check("AVGO", fx, sec, None, fa.merge(None, sec, fx), d3)
    h3 = fa.manual_history(h2, recs, {"AVGO": fx}, {"AVGO"}, d3)
    v = h3["values"]["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert v["value"] == 112500000000 and v["previous"] == [{"value": 112488000000, "enteredAt": "2026-12-18T20:04:26.492Z",
                                                             "until": "2026-12-25T10:00:00Z", "status": "matches SEC"}]
    gone = {"AVGO": {"balance|2026-11-01|totalStockholdersEquity": {"del": True, "setAt": "2026-12-26T09:00:00Z"}}}
    h4 = fa.manual_history(h3, {}, gone, {"AVGO"}, d3)                # 'use the SEC's' / deleted: kept, marked
    v = h4["values"]["AVGO|balance|2026-11-01|totalStockholdersEquity"]
    assert v["removedAt"] == "2026-12-26" and v["value"] == 112500000000 and h4["counts"]["removed"] == 1 and h4["counts"]["inForce"] == 0
    h5 = fa.manual_history(h3, {}, {"AVGO": fx}, set(), d3)           # not audited this run (no books): left as it was
    assert "removedAt" not in h5["values"]["AVGO|balance|2026-11-01|totalStockholdersEquity"]


def test_z266_run_writes_the_history_and_raises_a_mismatch():
    with tempfile.TemporaryDirectory() as tmp:
        books, data = Path(tmp) / "books", Path(tmp) / "data"
        (books / "TRAPP2" / "data" / "financials").mkdir(parents=True)
        (books / "TRAPP2" / "data" / "master.json").write_text(json.dumps([{"ticker": "AVGO", "asset_class": "Equity", "isetf": "false",
                                                                           "isfund": "false", "marketcap": "1.6e12", "name": "Broadcom"}]))
        (data / "fin").mkdir(parents=True)
        (data / "sec").mkdir(parents=True)
        (data / "fin" / "AVGO.json").write_text(json.dumps(_avgo(se=110000000000)))
        doc = fa.run(books, data, {"finFixes": {"AVGO": FIX}}, now="2026-12-23T12:00:00Z")
        assert doc["counts"]["manual"]["differsSec"] == 1 and doc["build"] == "z389"
        card = [x for x in doc["items"] if x["kind"] == "manual"][0]
        assert doc["_manual"]["values"]["AVGO|balance|2026-11-01|totalStockholdersEquity"]["status"] == "differs from SEC"
        doc = fa.run(books, data, {"finFixes": {"AVGO": FIX}, "reviewResolved": {card["id"]: "2026-12-23T13:00:00Z"}}, now="2026-12-23T14:00:00Z")
        assert not [x for x in doc["items"] if x["kind"] == "manual"]                             # 'Keep mine': stays down

def z389_books(tmp, ticker, yahoo, row=None, sec=None, secdoc=None):
    """A small market: one company in TRAPP2, its Yahoo file, its SEC statements and SEC doc when it has them."""
    books, data = Path(tmp) / "books", Path(tmp) / "data"
    (books / "TRAPP2" / "data" / "financials").mkdir(parents=True)
    (data / "fin").mkdir(parents=True)
    (data / "sec").mkdir()
    (books / "TRAPP2" / "data" / "financials" / f"{ticker}.json").write_text(json.dumps(dict(yahoo, mapping="z221")))
    (books / "TRAPP2" / "data" / "master.json").write_text(json.dumps([dict({"ticker": ticker, "asset_class": "Equity", "marketcap": 1e10, "currency": "USD"}, **(row or {}))]))
    (data / "fin" / "_bulk.json").write_text("{}")
    if sec:
        (data / "fin" / f"{ticker}.json").write_text(json.dumps(sec))
    if secdoc:
        (data / "sec" / f"{ticker}.json").write_text(json.dumps(secdoc))
    return books, data


def lenovo():
    full = lambda d, y, q: {"date": d, "calendarYear": y, "period": q, "revenue": 20000, "netIncome": 300, "epsdiluted": 0.5, "operatingIncome": 500, "costOfRevenue": 16000, "grossProfit": 4000}      # noqa: E731
    bal = lambda d: {"date": d, "totalAssets": 50000, "totalLiabilities": 40000, "totalStockholdersEquity": 9000, "totalEquity": 10000, "cashAndCashEquivalents": 4000,      # noqa: E731
                     "totalCurrentAssets": 30000, "totalCurrentLiabilities": 29000}
    cf = lambda d: {"date": d, "operatingCashFlow": 400, "capitalExpenditure": -100}      # noqa: E731
    ds = [("2026-06-30", "2026", "Q1"), ("2026-03-31", "2026", "Q4"), ("2025-12-31", "2025", "Q3")]
    return {"currency": "USD", "financialCurrency": "USD", "incomeQuarterly": [{"date": "2026-09-30", "calendarYear": "2026", "period": "Q2", "revenue": 21000, "epsdiluted": 0.6}] + [full(*d) for d in ds],
            "balanceQuarterly": [bal(d[0]) for d in ds], "cashflowQuarterly": [cf(d[0]) for d in ds], "income": [full("2026-03-31", "2026", "FY")],
            "balance": [bal("2026-03-31")], "cashflow": [cf("2026-03-31")]}


def test_z389_a_quarter_that_is_only_a_headline_waits_and_the_one_before_is_checked():
    """Lenovo (no SEC filer): Yahoo has September's revenue and EPS, no balance sheet, no cash flow. The other lines are in no
    source yet: no error for a person, but named in "held"; after 120 days they are gaps like any other."""
    with tempfile.TemporaryDirectory() as tmp:
        books, data = z389_books(tmp, "LNVGY", lenovo(), {"name": "Lenovo Group Limited"})
        doc = fa.run(books, data, {}, now="2026-12-30T21:00:00Z")
        h = doc["held"][0]
        assert not doc["items"] and doc["counts"]["headline"] == 1 and doc["tickers"]["LNVGY"]["hl"] == "2026-09-30", doc["items"]
        assert (h["ticker"], h["name"], h["wait"], h["period"]) == ("LNVGY", "Lenovo Group Limited", "headline", "2026-09-30")
        assert {f["field"] for f in h["fields"]} >= {"netIncome", "totalAssets", "operatingCashFlow"} and not {"revenue", "epsdiluted"} & {f["field"] for f in h["fields"]}
        late = fa.run(books, data, {}, now="2027-02-15T21:00:00Z")
        assert late["items"][0]["kind"] == "missing" and late["items"][0]["name"] == "Lenovo Group Limited" and not late["held"], late["items"]
        y = lenovo()
        del y["incomeQuarterly"][1]["revenue"], y["balanceQuarterly"][0]["totalAssets"]             # a hole in the whole quarter is still raised
    with tempfile.TemporaryDirectory() as tmp:
        books, data = z389_books(tmp, "LNVGY", y)
        got = fa.run(books, data, {}, now="2026-12-30T21:00:00Z")["items"]
        assert got and {f["field"] for f in got[0]["fields"]} == {"revenue", "totalAssets"} and got[0]["sev"] == "error" and "Yahoo is the only source" in got[0]["detail"], got


def test_z389_an_impossible_yahoo_total_fills_nothing():
    q = {"date": "2026-09-30", "totalAssets": 106093, "totalLiabilities": 106093, "totalStockholdersEquity": 56158}
    r = fa.merge({"balanceQuarterly": [q], "currency": "USD"}, None, {})["balanceQuarterly"][0]
    assert "totalLiabilities" not in r and "totalLiabilities" not in r["_src"] and r["totalStockholdersEquity"] == 56158          # POSCO
    s = {"currency": "USD", "balanceQuarterly": [{"date": "2026-09-30", "totalAssets": 106093, "totalLiabilities": 45000}]}
    r = fa.merge({"balanceQuarterly": [q], "currency": "USD"}, s, {})["balanceQuarterly"][0]
    assert r["totalLiabilities"] == 45000 and "totalLiabilities" not in (r.get("_chk") or {})                                     # nor is the filing held against it
    ok = dict(q, totalLiabilities=106093, totalStockholdersEquity=0)
    assert fa.merge({"balanceQuarterly": [ok], "currency": "USD"}, None, {})["balanceQuarterly"][0]["totalLiabilities"] == 106093


def test_z389_a_difference_the_figures_explain_is_listed_with_its_reason_not_sent_to_review():
    sec = {"currency": "USD", "financialCurrency": "USD", "latest": {"balance": "2026-09-30"}, "incomeQuarterly": [
        {"date": "2026-09-30", "calendarYear": "2026", "period": "Q3", "revenue": 100, "netIncome": 9, "operatingIncome": 10, "costOfRevenue": 50, "epsdiluted": 1.0}],
        "balanceQuarterly": [{"date": "2026-09-30", "totalAssets": 5000, "totalLiabilities": 1000, "totalStockholdersEquity": 2189, "totalEquity": 2189, "temporaryEquity": 600,
                              "cashAndCashEquivalents": 90, "totalCurrentAssets": 300, "totalCurrentLiabilities": 200}],
        "cashflowQuarterly": [{"date": d, "calendarYear": "2026", "period": p, "operatingCashFlow": v, "capitalExpenditure": -5}
                              for d, p, v in (("2026-09-30", "Q3", 93), ("2026-06-30", "Q2", 70), ("2026-03-31", "Q1", 63))]}
    yahoo = {"currency": "USD", "balanceQuarterly": [{"date": "2026-09-30", "totalStockholdersEquity": 2789, "cashAndCashEquivalents": 45}],
             "cashflowQuarterly": [{"date": "2026-09-30", "operatingCashFlow": 226}]}
    m = fa.merge(yahoo, sec, {})
    line, items = fa.audit_ticker("GTN", m, sec, {"profile": {"sic": "4833"}}, {"name": "Gray Media, Inc."}, {}, {}, today=date(2026, 12, 30))
    why = {x["field"]: x["why"] for x in line["x"]}
    assert "redeemable shares as shareholders' equity" in why["totalStockholdersEquity"] and why["operatingCashFlow"] == "Yahoo's quarter is the year to date (3 quarters added up)", why
    assert [x["field"] for x in items if x["kind"] == "disagree"] == ["cashAndCashEquivalents"] and items[0]["name"] == "Gray Media, Inc.", items      # that one it can't explain


def test_z389_a_line_that_isnt_on_the_statement_says_why():
    row = lambda d, p, **k: dict({"date": d, "calendarYear": d[:4], "period": p, "revenue": 0, "netIncome": -5, "operatingIncome": -6, "_src": {}}, **k)      # noqa: E731
    sec = {"currency": "USD", "income": [row("2025-12-31", "FY"), row("2024-12-31", "FY", costOfRevenue=3, revenue=2), row("2023-12-31", "FY")],
           "incomeQuarterly": [row("2026-09-30", "Q3")], "balance": [], "cashflow": []}
    line, items = fa.audit_ticker("NPWR", fa.merge(None, sec, {}), sec, {"profile": {"sic": "3620"}}, {}, {}, {}, today=date(2026, 12, 30))
    assert line["naw"]["costOfRevenue"] == "no sales in the period, so no cost of sales" and "no common shares" in line["naw"]["epsdiluted"] and not items, (line, items)
    sec["income"][0]["epsdiluted"] = None
    sec["income"][1]["epsdiluted"] = -0.4                                   # an older year has it: then it is a gap, and the card says so
    line, items = fa.audit_ticker("NPWR", fa.merge(None, sec, {}), sec, {"profile": {"sic": "3620"}, "cik": 1845437}, {"name": "Net Power Inc."}, {}, {}, today=date(2026, 12, 30))
    assert {x["field"] for x in items} == {"epsdiluted"} and "though the company's other filings do" in items[0]["why"] and "CIK=0001845437" in items[0]["filing"]["url"], items


def test_z389_when_his_answers_cant_be_read_his_values_stay():
    """The nightly build had no key for XTRAPP: "not read" passed for "empty", and all nine values entered by hand were marked
    removed on 12-30."""
    import human_corrections as hc
    keep, hc.load_xtrapp = hc.load_xtrapp, lambda: None
    try:
        xt = fa.load_xtrapp()
    finally:
        hc.load_xtrapp = keep
    assert xt == {"_unread": True}
    with tempfile.TemporaryDirectory() as tmp:
        books, data = z389_books(tmp, "LNVGY", lenovo())
        was = {"counts": {"values": 1, "inForce": 1, "removed": 0}, "values": {"LNVGY|balance|2026-03-31|totalEquity": {"value": 1}}}
        (data / "fin" / fa.MANUAL_FILE).write_text(json.dumps(was))
        doc = fa.run(books, data, xt, now="2026-12-30T21:00:00Z")
        assert doc["_manual"] is None and doc["counts"]["xtrappUnread"] and doc["counts"]["manual"] == was["counts"]
        doc = fa.run(books, data, {}, now="2026-12-30T21:00:00Z")           # read and empty: he took it out
        assert doc["_manual"]["values"]["LNVGY|balance|2026-03-31|totalEquity"]["removedAt"] == "2026-12-30"


if __name__ == "__main__":
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except Exception as e:  # noqa: BLE001
            fails += 1
            import traceback
            print("FAIL", n, type(e).__name__, e)
            traceback.print_exc()
    print(f"{len(tests) - fails} passed, {fails} failed")
    sys.exit(1 if fails else 0)


def test_z233_fx_rates_and_usd_market_caps():
    with tempfile.TemporaryDirectory() as tmp:
        books = Path(tmp) / "books"
        rows = {"TRAPP2": [{"ticker": "EURUSD=X", "asset_class": "FX", "price": "1.25"},
                           {"ticker": "USDJPY=X", "asset_class": "FX", "price": "160"},
                           {"ticker": "KRW=X", "asset_class": "FX", "price": "1500"},
                           {"ticker": "USDCHF=X", "asset_class": "FX", "price": ""}],
                "TRAPP2-4": [{"ticker": "EURUSD=X", "asset_class": "FX", "price": "9.99"}]}   # the first book's price wins
        for b, r in rows.items():
            (books / b / "data").mkdir(parents=True)
            (books / b / "data" / "master.json").write_text(json.dumps(r))
        fx = fa.fx_rates(books)
        assert fx["USD"] == 1.0 and fx["EUR"] == 1.25 and abs(fx["JPY"] - 1 / 160) < 1e-12 and abs(fx["KRW"] - 1 / 1500) < 1e-12
        assert "CHF" not in fx                                                       # no price, no rate
        assert fa.usd_mcap({"marketcap": "3e12"}, fx) == 3e12                         # no currency field = dollars
        assert fa.usd_mcap({"marketcap": "1e10", "currency": "EUR"}, fx) == 1.25e10
        assert fa.usd_mcap({"marketcap": "2.4975e12", "currency": "KRW"}, fx) == 2.4975e12 / 1500
        assert fa.usd_mcap({"marketcap": "1e9", "currency": "CHF"}, fx) is None       # no pair: no dollar figure, no made-up rate
        assert fa.usd_mcap({"marketcap": "1e9", "currency": "GBp"}, fx) is None       # a minor unit
        assert fa.usd_mcap({"currency": "EUR"}, fx) is None


def test_z233_review_ranks_by_dollars():
    with tempfile.TemporaryDirectory() as tmp:
        books, data = Path(tmp) / "books", Path(tmp) / "data"
        (books / "TRAPP2-4" / "data" / "financials").mkdir(parents=True)
        (books / "TRAPP2-4" / "data" / "master.json").write_text(json.dumps([
            {"ticker": "017800.KS", "asset_class": "Equity", "isetf": "false", "isfund": "false", "marketcap": "2497600000000",
             "currency": "KRW", "name": "Hyundai Elevator Co., Ltd"},
            {"ticker": "MC.PA", "asset_class": "Equity", "isetf": "false", "isfund": "false", "marketcap": "3e11", "currency": "EUR"},
            {"ticker": "ZZZ", "asset_class": "Equity", "isetf": "false", "isfund": "false", "marketcap": "1e9", "currency": "USD"},
            {"ticker": "EURUSD=X", "asset_class": "FX", "price": "1.05"}]))
        (data / "fin").mkdir(parents=True)
        doc = fa.run(books, data, {}, now="2026-12-19T13:00:00Z")
        order = [x["ticker"] for x in doc["items"]]
        assert order == ["MC.PA", "ZZZ", "017800.KS"]                                # dollars first; no KRW pair -> last
        mc = [x for x in doc["items"] if x["ticker"] == "MC.PA"][0]
        assert abs(mc["mcap"] - 3.15e11) < 1 and [x for x in doc["items"] if x["ticker"] == "017800.KS"][0]["mcap"] is None
        assert doc["counts"]["noFx"] == {"KRW": 1} and doc["build"] == "z233"
