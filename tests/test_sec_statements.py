# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_sec_statements.py
#  z220 - the statements as filed (pipeline/sec_statements.py) and the SEC-first merge + audit (pipeline/fin_audit.py).
#  The companyfacts fixture is shaped like NVIDIA's (FY ends late January; FY2026 ended 2026-01-25, Q3 FY2027 ended
#  2026-10-25): income reported for each 3-month quarter, cash flow year-to-date only (the fourth quarter and Q2 / Q3
#  cash flows are derived), the 10-K holds the year-end balance sheet. Revenue, net income and the 10-Q's Q3 lines are
#  NVIDIA's published figures; the other balance-sheet lines are made up for the test. Offline, < 1 s.
#  Run: python tests/test_sec_statements.py
# ============================================================
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_sec as fs  # noqa: E402
import sec_statements as ss  # noqa: E402

M = 1_000_000


def F(rows):
    """[(start|None, end, val, form, filed)] -> companyfacts units list (USD)."""
    return [{"start": s, "end": e, "val": v, "form": f, "fy": None, "fp": None, "filed": d} for s, e, v, f, d in rows]


FY25 = ("2024-01-29", "2025-01-26")
FY26 = ("2025-01-27", "2026-01-25")
K26, K25 = "2026-02-25", "2025-02-26"            # 10-K filing dates
Q = {"q1_26": ("2025-01-27", "2025-04-27", "2025-05-28"), "q2_26": ("2025-04-28", "2025-07-27", "2025-08-27"),
     "q3_26": ("2025-07-28", "2025-10-26", "2025-11-19"), "q1_27": ("2026-01-26", "2026-04-26", "2026-05-20"),
     "q2_27": ("2026-04-27", "2026-07-26", "2026-08-26"), "q3_27": ("2026-07-27", "2026-10-25", "2026-12-09")}


def quarters(vals, form="10-Q"):
    return [(Q[k][0], Q[k][1], v * M if isinstance(v, (int, float)) and abs(v) > 50 else v, form, Q[k][2]) for k, v in vals.items()]


def ytd(vals):
    """year-to-date cash flow: {quarter: cumulative} for each fiscal year (start = the year's first day)."""
    out = []
    for k, v in vals.items():
        start = "2025-01-27" if k.endswith("_26") else "2026-01-26"
        out.append((start, Q[k][1], v * M, "10-Q", Q[k][2]))
    return out


def companyfacts(ltd_total=False, no_current=False, no_liabilities=False, income_ytd=False):
    g = {}

    def put(concept, rows, unit="USD"):
        g.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).extend(F(rows))
    put("Revenues", [(FY26[0], FY26[1], 215938 * M, "10-K", K26), (FY25[0], FY25[1], 130497 * M, "10-K", K25)]
        + quarters({"q1_26": 44062, "q2_26": 46743, "q3_26": 57006, "q1_27": 81610, "q2_27": 96221, "q3_27": 115844}))
    put("CostOfRevenue", [(FY26[0], FY26[1], 62475 * M, "10-K", K26)] + quarters({"q3_27": 29168}))
    put("GrossProfit", [(FY26[0], FY26[1], 153463 * M, "10-K", K26)] + quarters({"q3_27": 86676}))
    put("OperatingExpenses", [(FY26[0], FY26[1], 23076 * M, "10-K", K26)] + quarters({"q3_27": 9156}))
    put("OperatingIncomeLoss", [(FY26[0], FY26[1], 130387 * M, "10-K", K26)]
        + quarters({"q1_26": 21638, "q2_26": 28440, "q3_26": 36010, "q1_27": 52000, "q2_27": 62000, "q3_27": 77520}))
    put("NetIncomeLoss", [(FY26[0], FY26[1], 120067 * M, "10-K", K26), (FY25[0], FY25[1], 72880 * M, "10-K", K25)]
        + quarters({"q1_26": 18775, "q2_26": 26422, "q3_26": 31910, "q1_27": 46000, "q2_27": 55000, "q3_27": 65287}))
    if income_ytd:                                   # 10-Qs that also report six- and nine-month totals
        put("Revenues", ytd({"q2_26": 44062 + 46743, "q3_26": 44062 + 46743 + 57006, "q2_27": 81610 + 96221, "q3_27": 81610 + 96221 + 115844}))
        put("NetIncomeLoss", ytd({"q2_26": 18775 + 26422, "q3_26": 18775 + 26422 + 31910, "q2_27": 46000 + 55000, "q3_27": 46000 + 55000 + 65287}))
    put("InterestExpenseNonoperating", [(FY26[0], FY26[1], 259 * M, "10-K", K26)] + quarters({"q1_27": 70, "q2_27": 72, "q3_27": 61}))
    put("EarningsPerShareDiluted", [(FY26[0], FY26[1], 4.90, "10-K", K26)]
        + quarters({"q1_26": 0.76, "q2_26": 1.08, "q3_26": 1.30, "q1_27": 1.90, "q2_27": 2.30, "q3_27": 2.70}), unit="USD/shares")
    put("NetCashProvidedByUsedInOperatingActivities", [(FY26[0], FY26[1], 102724 * M, "10-K", K26)]
        + ytd({"q1_26": 27414, "q2_26": 42784, "q3_26": 66534, "q1_27": 50340, "q2_27": 74420, "q3_27": 122670}))
    put("PaymentsToAcquirePropertyPlantAndEquipment", [(FY26[0], FY26[1], 6100 * M, "10-K", K26)]
        + ytd({"q1_26": 1227, "q2_26": 3127, "q3_26": 4767, "q1_27": 1760, "q2_27": 4440, "q3_27": 8860}))
    # balance sheets: the 10-K's year end, the 10-Qs' quarter ends
    bal = {"Assets": (206803, 320000), "StockholdersEquity": (157293, 266666), "CashAndCashEquivalentsAtCarryingValue": (10605, 29089),
           "InventoryNet": (21400, 24100), "AccountsReceivableNetCurrent": (23065, 41000), "AccountsPayableCurrent": (9812, 15000)}
    if not no_current:
        bal["AssetsCurrent"] = (125605, 200000)
        bal["LiabilitiesCurrent"] = (31920, 40000)
    if not no_liabilities:
        bal["Liabilities"] = (49510, 53334)
    else:
        bal["LiabilitiesAndStockholdersEquity"] = (206803, 320000)
        bal["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"] = (157293, 266666)
    if ltd_total:
        bal["LongTermDebt"] = (8469, 33371)
    else:
        bal["LongTermDebtNoncurrent"] = (7469, 32371)
    bal["LongTermDebtCurrent"] = (1000, 1000)
    for c, (y, q3) in bal.items():
        put(c, [(None, FY26[1], y * M, "10-K", K26), (None, Q["q3_27"][1], q3 * M, "10-Q", Q["q3_27"][2])])
    return {"cik": 1045810, "entityName": "TEST CORP", "facts": {"us-gaap": g}}


def build(**kw):
    return ss.build(companyfacts(**kw), fye="0131", ticker="NVDA", facts_from=fs.facts_from)


def test_fiscal_label():
    assert ss.fiscal_label("2026-01-25", "0131") == (2026, "Q4")
    assert ss.fiscal_label("2026-04-26", "0131") == (2027, "Q1")
    assert ss.fiscal_label("2026-07-26", "0131") == (2027, "Q2")
    assert ss.fiscal_label("2026-10-25", "0131") == (2027, "Q3")
    assert ss.fiscal_label("2027-01-02", "1231") == (2026, "Q4")       # a 53-week year ending in January
    assert ss.fiscal_label("2026-09-27", "0926") == (2026, "Q4")       # Apple-style
    assert ss.fiscal_label("2026-12-27", "0926") == (2027, "Q1")
    assert ss.fiscal_label("2026-06-30", "1231") == (2026, "Q2")
    assert ss.fye_date(2028, "0229") == ss.fye_date(2028, "0229") and ss.fye_date(2027, "0229").day == 28


def test_annual_balance_and_debt():
    d = build()
    a = d["balance"][0]
    assert a["date"] == "2026-01-25" and a["calendarYear"] == "2026" and a["period"] == "FY"
    assert a["totalCurrentLiabilities"] == 31920 * M and a["_src"]["totalCurrentLiabilities"] == "LiabilitiesCurrent"
    assert a["totalCurrentAssets"] == 125605 * M and a["totalLiabilities"] == 49510 * M and a["totalStockholdersEquity"] == 157293 * M
    assert a["inventory"] == 21400 * M and a["netReceivables"] == 23065 * M and a["accountPayables"] == 9812 * M
    assert a["shortTermDebt"] == 1000 * M and a["longTermDebt"] == 7469 * M and a["totalDebt"] == 8469 * M
    assert a["netDebt"] == (8469 - 10605) * M and a["_src"]["totalDebt"].startswith("derived")
    i = d["income"][0]
    assert i["revenue"] == 215938 * M and i["costOfRevenue"] == 62475 * M and i["grossProfit"] == 153463 * M
    assert i["interestExpense"] == 259 * M and i["epsdiluted"] == 4.90 and i["fillingDate"] == K26
    c = d["cashflow"][0]
    assert c["operatingCashFlow"] == 102724 * M and c["capitalExpenditure"] == -6100 * M and c["freeCashFlow"] == 96624 * M


def test_quarters_derived_and_ttm():
    d = build()
    q = d["incomeQuarterly"]
    assert [r["date"] for r in q[:4]] == ["2026-10-25", "2026-07-26", "2026-04-26", "2026-01-25"]
    assert [(r["calendarYear"], r["period"]) for r in q[:4]] == [("2027", "Q3"), ("2027", "Q2"), ("2027", "Q1"), ("2026", "Q4")]
    q3 = q[0]
    assert q3["revenue"] == 115844 * M and q3["grossProfit"] == 86676 * M and q3["operatingExpenses"] == 9156 * M
    assert q3["_src"]["revenue"] == "Revenues" and q3["fillingDate"] == "2026-12-09"
    q4 = q[3]
    assert q4["revenue"] == (215938 - 147811) * M and q4["_src"]["revenue"] == "derived: FY - Q1..Q3"
    assert q4["netIncome"] == (120067 - 77107) * M
    assert q4["epsdiluted"] == round(4.90 - (0.76 + 1.08 + 1.30), 4) and "approximate" in q4["_src"]["epsdiluted"]
    cq = d["cashflowQuarterly"]
    assert cq[0]["operatingCashFlow"] == (122670 - 74420) * M and cq[0]["capitalExpenditure"] == -(8860 - 4440) * M
    assert cq[0]["freeCashFlow"] == ((122670 - 74420) - (8860 - 4440)) * M
    assert cq[3]["operatingCashFlow"] == (102724 - 66534) * M                    # Q4 = FY - 9M
    bq = d["balanceQuarterly"]
    assert [r["date"] for r in bq] == ["2026-10-25", "2026-01-25"]                # only quarters with a balance sheet
    assert bq[0]["totalCurrentLiabilities"] == 40000 * M and bq[1]["totalAssets"] == 206803 * M   # the 10-K's year end
    t = d["ttm"]
    assert t["through"] == "2026-10-25" and t["revenue"] == (81610 + 96221 + 115844 + 68127) * M
    assert t["netIncome"] == (46000 + 55000 + 65287 + 42960) * M
    assert t["operatingCashFlow"] == 122670 * M + (102724 - 66534) * M
    assert d["latest"] == {"annual": "2026-01-25", "quarter": "2026-10-25", "balance": "2026-10-25", "filed": "2026-12-09"}


def test_q4_from_year_to_date_figures():
    d = ss.build(companyfacts(income_ytd=True), fye="0131", ticker="NVDA", facts_from=fs.facts_from)
    q4 = d["incomeQuarterly"][3]
    assert q4["date"] == "2026-01-25" and q4["revenue"] == (215938 - 147811) * M
    assert q4["_src"]["revenue"].startswith("derived: from the year-to-date figures")      # the facts' own chain
    assert d["ttm"]["revenue"] == (81610 + 96221 + 115844 + 68127) * M


def test_derivations_when_not_reported():
    d = build(ltd_total=True, no_liabilities=True)
    a = d["balance"][0]
    assert a["longTermDebt"] == 7469 * M and a["_src"]["longTermDebt"].startswith("derived: LongTermDebt - LongTermDebtCurrent")
    assert a["totalDebt"] == 8469 * M
    assert a["totalLiabilities"] == (206803 - 157293) * M and a["_src"]["totalLiabilities"].startswith("derived")
    d = build(no_current=True)                                                   # a bank: no classified balance sheet
    a = d["balance"][0]
    assert "totalCurrentAssets" not in a and "totalCurrentLiabilities" not in a and a["totalAssets"] == 206803 * M
    assert d["unclassified"] is True and "unclassified" not in build()
    assert [r["date"] for r in build()["balance"]] == ["2026-01-25"]                # FY2025 has income only: no empty balance row


def test_nothing_to_build():
    assert ss.build({"facts": {"us-gaap": {}}}, fye="1231", ticker="X", facts_from=fs.facts_from) is None
    assert ss.build({"facts": {"ifrs-full": {"Revenue": {}}}}, ticker="ASML", facts_from=fs.facts_from) is None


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
