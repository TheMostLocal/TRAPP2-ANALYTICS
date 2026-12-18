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
        # with the SEC statements built, NVDA is no longer stale or missing its current liabilities
        (data / "fin" / "NVDA.json").write_text(json.dumps(sec()))
        doc = fa.run(books, data, {}, now="2026-12-18T04:00:00Z")
        n = doc["tickers"]["NVDA"]
        assert n["src"] == "sec+yahoo" and not n.get("st") and "totalCurrentLiabilities" not in (n.get("m") or []) and not n.get("p")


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
