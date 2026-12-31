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


# z221 - a foreign private issuer: TSM files a 20-F in IFRS (ifrs-full), in TWD, with a USD convenience translation of the
# latest year. The FY2024 figures marked * are TSM's own (SEC company facts, read 12-18: cash, operating / investing /
# financing cash flow, cost of sales, current assets, equity, equity to owners, diluted EPS, dividends, finance costs,
# non-current assets / liabilities, long-term borrowings, profit, profit to owners, pre-tax profit); total assets and
# liabilities follow from them; the rest (revenue, bonds, FY2022-2023) is made up for the test.
TW = 1_000_000_000            # NT$ billions -> units


def tsm_facts():
    g = {}

    def put(concept, rows, unit="TWD"):
        g.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).extend(F(rows))
    Y = {2024: ("2024-01-01", "2024-12-31", "2025-04-17"), 2023: ("2023-01-01", "2023-12-31", "2024-04-18"),
         2022: ("2022-01-01", "2022-12-31", "2023-04-13")}

    def flow(concept, vals, unit="TWD", scale=TW):
        put(concept, [(Y[y][0], Y[y][1], v * scale, "20-F", Y[y][2]) for y, v in vals.items()], unit)

    def inst(concept, vals, unit="TWD"):
        put(concept, [(None, Y[y][1], v * TW, "20-F", Y[y][2]) for y, v in vals.items()], unit)
    flow("Revenue", {2024: 2894.3, 2023: 2161.7, 2022: 2263.9})
    flow("CostOfSales", {2024: 1269.9541, 2023: 986.6, 2022: 915.5})                        # *
    flow("ProfitLossFromOperatingActivities", {2024: 1322.3, 2023: 921.5, 2022: 1121.3})
    flow("FinanceCosts", {2024: 10.4954, 2023: 11.9})                                       # *
    flow("ProfitLossBeforeTax", {2024: 1405.84, 2023: 1006.4})                              # *
    flow("ProfitLoss", {2024: 1157.5239, 2023: 838.5, 2022: 1016.9})                        # *
    flow("ProfitLossAttributableToOwnersOfParent", {2024: 1158.3802, 2023: 838.5, 2022: 1016.5})   # *
    flow("DilutedEarningsLossPerShare", {2024: 44.67, 2023: 32.34}, unit="TWD/shares", scale=1)  # *
    flow("DilutedEarningsLossPerShare", {2024: 1.36}, unit="USD/shares", scale=1)          # * the convenience translation
    flow("AdjustedWeightedAverageShares", {2024: 25.93, 2023: 25.93}, unit="shares")
    flow("DepreciationExpense", {2024: 650.0})
    flow("AmortisationExpense", {2024: 9.0})
    flow("CashFlowsFromUsedInOperatingActivities", {2024: 1826.1771, 2023: 1241.8})         # *
    flow("CashFlowsFromUsedInInvestingActivities", {2024: -864.8428})                        # *
    flow("CashFlowsFromUsedInFinancingActivities", {2024: -346.301})                         # *
    flow("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", {2024: 956.0, 2023: 949.8})
    flow("DividendsPaidClassifiedAsFinancingActivities", {2024: 363.0552})                   # *
    flow("ProceedsFromIssuingShares", {2024: 0.3})
    inst("CashAndCashEquivalents", {2024: 2127.627, 2023: 1465.4})                           # *
    inst("CurrentAssets", {2024: 3088.3521, 2023: 2194.0})                                   # *
    inst("NoncurrentAssets", {2024: 3603.4126, 2023: 3338.2})                                # *
    inst("Assets", {2024: 3088.3521 + 3603.4126, 2023: 5532.2})
    inst("NoncurrentLiabilities", {2024: 1103.8372, 2023: 1004.0})                           # *
    inst("Liabilities", {2024: 3088.3521 + 3603.4126 - 4279.2716, 2023: 1883.0})
    inst("CurrentLiabilities", {2024: 3088.3521 + 3603.4126 - 4279.2716 - 1103.8372, 2023: 879.0})
    inst("Equity", {2024: 4279.2716, 2023: 3649.2})                                          # *
    inst("EquityAttributableToOwnersOfParent", {2024: 4244.2665, 2023: 3614.7})              # *
    inst("LongtermBorrowings", {2024: 31.8244, 2023: 32.4})                                  # *
    inst("NoncurrentPortionOfNoncurrentBondsIssued", {2024: 900.0, 2023: 914.0})
    inst("CurrentPortionOfLongtermBorrowings", {2024: 2.0})
    inst("ShorttermBorrowings", {2024: 5.0})
    inst("Inventories", {2024: 286.9})
    inst("IssuedCapital", {2024: 259.3})
    put("Equity", [(None, "2024-12-31", 130505400000, "20-F", "2025-04-17")], unit="USD")     # * (convenience)
    put("Assets", [(None, "2024-12-31", 204100000000, "20-F", "2025-04-17")], unit="USD")
    return {"cik": 1046179, "entityName": "TAIWAN SEMICONDUCTOR MANUFACTURING CO LTD", "facts": {"ifrs-full": g, "dei": {}}}


def test_ifrs_foreign_filer_tsm():
    assert ss.detect_basis(tsm_facts()) == ("ifrs-full", "TWD")             # the USD convenience translation doesn't win
    d = ss.build(tsm_facts(), fye="1231", ticker="TSM", facts_from=fs.facts_from)
    assert d["currency"] == d["financialCurrency"] == "TWD" and d["taxonomy"] == "ifrs-full"
    assert [r["date"] for r in d["income"]] == ["2024-12-31", "2023-12-31", "2022-12-31"] and d["incomeQuarterly"] == []
    i, b, c = d["income"][0], d["balance"][0], d["cashflow"][0]
    assert i["period"] == "FY" and i["calendarYear"] == "2024"
    assert i["revenue"] == 2894.3 * TW and i["costOfRevenue"] == 1269.9541 * TW and i["_src"]["costOfRevenue"] == "CostOfSales"
    assert i["netIncome"] == 1158.3802 * TW and i["_src"]["netIncome"] == "ProfitLossAttributableToOwnersOfParent"
    assert i["epsdiluted"] == 44.67 and i["interestExpense"] == 10.4954 * TW and i["_src"]["interestExpense"] == "FinanceCosts"
    assert abs(i["grossProfit"] - (2894.3 - 1269.9541) * TW) < 1 and i["_src"]["grossProfit"].startswith("derived")
    assert i["depreciationAndAmortization"] == 659.0 * TW and "DepreciationExpense + AmortisationExpense" in i["_src"]["depreciationAndAmortization"]
    assert b["totalCurrentLiabilities"] == (3088.3521 + 3603.4126 - 4279.2716 - 1103.8372) * TW
    assert b["totalStockholdersEquity"] == 4244.2665 * TW and b["totalEquity"] == 4279.2716 * TW
    assert abs(b["minorityInterest"] - (4279.2716 - 4244.2665) * TW) < 1
    assert b["totalNonCurrentAssets"] == 3603.4126 * TW and b["_src"]["totalNonCurrentAssets"] == "NoncurrentAssets"
    assert b["longTermDebt"] == (900.0 + 31.8244) * TW and "NoncurrentPortionOfNoncurrentBondsIssued + LongtermBorrowings" in b["_src"]["longTermDebt"]
    assert b["shortTermDebt"] == 7.0 * TW and b["inventory"] == 286.9 * TW and b["commonStock"] == 259.3 * TW
    assert c["operatingCashFlow"] == 1826.1771 * TW and c["netCashUsedForInvestingActivites"] == -864.8428 * TW
    assert c["netCashUsedProvidedByFinancingActivities"] == -346.301 * TW and c["capitalExpenditure"] == -956.0 * TW
    assert c["dividendsPaid"] == -363.0552 * TW and c["commonStockIssued"] == 0.3 * TW and c["cashAtEndOfPeriod"] == 2127.627 * TW
    assert abs(c["freeCashFlow"] - (1826.1771 - 956.0) * TW) < 1
    assert d["ttm"] is None and d["latest"]["annual"] == "2024-12-31" and d["latest"]["filed"] == "2025-04-17"
    assert fs.facts_from(tsm_facts()) == {}                                   # the facts stay US GAAP in USD


def test_us_gaap_in_another_currency_and_20f_annuals():
    """BABA-like: a 20-F in US GAAP, in CNY - the statements in CNY; a 20-F in USD now counts as an annual report."""
    cny = {"facts": {"us-gaap": {
        "Revenues": {"units": {"CNY": F([("2024-04-01", "2025-03-31", 996347e6, "20-F", "2025-05-15"), ("2023-04-01", "2024-03-31", 941168e6, "20-F", "2024-05-23")])}},
        "Assets": {"units": {"CNY": F([(None, "2025-03-31", 1804227e6, "20-F", "2025-05-15")])}},
        "NetIncomeLoss": {"units": {"CNY": F([("2024-04-01", "2025-03-31", 129470e6, "20-F", "2025-05-15")])}}}}}
    assert ss.detect_basis(cny) == ("us-gaap", "CNY")
    d = ss.build(cny, fye="0331", ticker="BABA", facts_from=fs.facts_from)
    assert d["currency"] == "CNY" and d["income"][0]["revenue"] == 996347e6 and d["income"][0]["calendarYear"] == "2025"
    usd20f = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": F([("2025-01-01", "2025-12-31", 2.6e9, "20-F", "2026-03-20")])}}}}}
    f = fs.facts_from(usd20f)
    assert f["revenue"]["annual"][0]["val"] == 2.6e9                          # CHKP-like: was dropped (10-K / 10-Q only)
    assert ss.detect_basis({}) == ("us-gaap", "USD")


def test_eps_history_attached_us_gaap_usd_only():
    """z222: build() carries the P/E history's EPS for a domestic USD filer, never for TSM (IFRS, TWD)."""
    d = ss.build(companyfacts(), fye="0131", ticker="NVDA", facts_from=fs.facts_from)
    e = d["eps"]
    assert e["concept"] == "EarningsPerShareDiluted" and e["splits"] == [] and d["version"] == 4
    t = {r[0]: r for r in e["ttm"]}
    assert t["2026-01-25"][2:] == [4.9, "fy"]
    assert t["2026-10-25"][3] == "4q" and abs(t["2026-10-25"][2] - round(4.90 - (0.76 + 1.08 + 1.30) + 1.90 + 2.30 + 2.70, 4)) < 1e-9
    assert "eps" not in ss.build(tsm_facts(), fye="1231", ticker="TSM", facts_from=fs.facts_from)


def test_every_line_of_the_page():
    """z221: the page's remaining lines - non-current totals, common stock, investing / financing, signs."""
    cf = companyfacts()
    g = cf["facts"]["us-gaap"]

    def put(concept, rows, unit="USD"):
        g.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).extend(F(rows))
    put("NetCashProvidedByUsedInInvestingActivities", [(FY26[0], FY26[1], -20421 * M, "10-K", K26)])
    put("NetCashProvidedByUsedInFinancingActivities", [(FY26[0], FY26[1], -48364 * M, "10-K", K26)])
    put("PaymentsToAcquireBusinessesNetOfCashAcquired", [(FY26[0], FY26[1], 1007 * M, "10-K", K26)])
    put("RepaymentsOfLongTermDebt", [(FY26[0], FY26[1], 1250 * M, "10-K", K26)])
    put("ProceedsFromIssuanceOfCommonStock", [(FY26[0], FY26[1], 490 * M, "10-K", K26)])
    put("IncreaseDecreaseInOperatingCapital", [(FY26[0], FY26[1], 9000 * M, "10-K", K26)])
    put("CommonStockValue", [(None, FY26[1], 24 * M, "10-K", K26)])
    d = ss.build(cf, fye="0131", ticker="NVDA", facts_from=fs.facts_from)
    b, c = d["balance"][0], d["cashflow"][0]
    assert b["totalNonCurrentAssets"] == (206803 - 125605) * M and b["_src"]["totalNonCurrentAssets"] == "derived: total assets - current assets"
    assert b["totalNonCurrentLiabilities"] == (49510 - 31920) * M and b["commonStock"] == 24 * M
    assert c["netCashUsedForInvestingActivites"] == -20421 * M and c["netCashUsedProvidedByFinancingActivities"] == -48364 * M
    assert c["acquisitionsNet"] == -1007 * M and c["debtRepayment"] == -1250 * M and c["commonStockIssued"] == 490 * M
    assert c["changeInWorkingCapital"] == -9000 * M and c["_src"]["changeInWorkingCapital"].startswith("derived: - ")
    q = d["balanceQuarterly"][0]
    assert q["date"] == "2026-10-25" and q["totalNonCurrentAssets"] == (320000 - 200000) * M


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


def test_z415_a_fourth_quarter_that_cant_be_one():
    import sec_reports as rep
    f = rep.fourth
    near = lambda a, b: a is not None and abs(a - b) < 0.05      # noqa: E731
    assert near(f(6522.8, [2149.5, 1246.5, 1240.2], 6522.8), 1886.6)      # NiSource: the whole year under the quarter's dates
    assert near(f(17258.0, [3891.0, 4176.0, 4480.0], 1500.0), 4711.0)     # Teva: a part of it
    assert f(400.0, [100.0, 100.0, 100.0], 100.0) is None                 # it adds up
    assert f(37442.0, [8925.0, 9322.0, 4929.0], 9758.0) is None           # Honeywell: one of the other three was restated
    assert f(3165.3, [771.3, 800.0, 799.9], 932.4) is None                # Waters: the 10-K's own quarter stands
    assert f(15336.0, [3777.0, 3755.0, 3443.0], 5219.0) is None           # S&P Global: too much, not a part - z389 has its own answer
    assert f(400.0, [180.0, 170.0, 10.0], 40.0) is None                   # a season: the quarter is small and the year agrees
    assert f(400.0, [None, 100.0, 100.0], 10.0) is None and f(None, [1, 1, 1], 1) is None and f(-55.0, [-9.0, -3.0, 6.0], -49.0) is None


def test_z415_a_banks_fourth_quarter_is_the_rest_of_its_year():
    bank, fees = ss.BANK_SUM, "derived: from the year-to-date figures"
    row = lambda d, p, rev, by, more=None, **k: dict({"date": d, "calendarYear": "2025", "period": p, "revenue": rev, "_src": {"revenue": by, **(more or {})}}, **k)      # noqa: E731
    def doc(src=bank, q4=170.3):
        return {"income": [row("2025-12-31", "FY", 3613.4, bank)], "cashflow": [], "cashflowQuarterly": [], "incomeQuarterly": [
            row("2025-12-31", "Q4", q4, fees, costOfRevenue=20.0, grossProfit=q4 - 20.0, operatingIncome=50.0, operatingExpenses=q4 - 70.0,
                more={"grossProfit": "derived: revenue - cost of revenue", "operatingExpenses": "derived: gross profit - operating income"}),
            row("2025-09-30", "Q3", 961.6, src), row("2025-06-30", "Q2", 854.9, src), row("2025-03-31", "Q1", 771.8, src)]}
    d = doc()
    ss._q4_fill(d)
    r = d["incomeQuarterly"][0]
    assert abs(r["revenue"] - 1025.1) < 0.01 and "FY - Q1..Q3" in r["_src"]["revenue"], r
    assert abs(r["grossProfit"] - 1005.1) < 0.01 and abs(r["operatingExpenses"] - 955.1) < 0.01, r
    d = doc(src="Revenues", q4=700.0)                                        # not a bank's sum, and not a figure that can't be one: it stands
    ss._q4_fill(d)
    assert d["incomeQuarterly"][0]["revenue"] == 700.0
    d = doc(q4=1200.0)                                                       # a bank whose own figure is more than the rest: not fees alone
    ss._q4_fill(d)
    assert d["incomeQuarterly"][0]["revenue"] == 1200.0


def test_z415_the_facts_take_the_same_rest():
    import fetch_sec as fs
    rows = [("2025-01-01", "2025-03-31", 2149.5, "10-Q", "2025-05-01"), ("2025-04-01", "2025-06-30", 1246.5, "10-Q", "2025-08-01"), ("2025-07-01", "2025-09-30", 1240.2, "10-Q", "2025-11-01"),
            ("2025-10-01", "2025-12-31", 6522.8, "10-K", "2026-02-11"), ("2025-01-01", "2025-12-31", 6522.8, "10-K", "2026-02-11"), ("2026-01-01", "2026-03-31", 2322.3, "10-Q", "2026-05-01")]
    cf = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [{"start": a, "end": b, "val": v, "form": f, "filed": d, "fy": 2025, "fp": "FY" if f == "10-K" else "Q1", "accn": d} for a, b, v, f, d in rows]}}}}}
    x = fs.facts_from(cf)["revenue"]
    q = {r["end"]: r for r in x["quarterly"]}
    assert abs(q["2025-12-31"]["val"] - 1886.6) < 0.01 and q["2025-12-31"]["derived"] is True, q["2025-12-31"]
    assert abs(x["ttm"]["val"] - (1246.5 + 1240.2 + 1886.6 + 2322.3)) < 0.01, x["ttm"]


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



# z229 - the balance sheet adds up: temporary (mezzanine) equity, the filing's own total, a total-equity tag that can't be
# right (A on 2026-07-31), capex under an oil and gas concept, and readThrough (the facts hold a newer filing than read)
def _bs_facts(extra, te=None, tq_total=None, rnci=None, lse=True, capex_concept="PaymentsToAcquirePropertyPlantAndEquipment", newer=None):
    g = {}

    def put(concept, rows, unit="USD"):
        g.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).extend(F(rows))
    put("Revenues", [(FY26[0], FY26[1], 1000 * M, "10-K", K26)])
    put("NetIncomeLoss", [(FY26[0], FY26[1], 100 * M, "10-K", K26)])
    put(capex_concept, [(FY26[0], FY26[1], 50 * M, "10-K", K26)])
    bal = {"Assets": 1000, "Liabilities": 600, "StockholdersEquity": 300}
    bal.update(extra)
    if lse:
        bal["LiabilitiesAndStockholdersEquity"] = 1000
    if te is not None:
        bal["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"] = te
    if tq_total is not None:
        bal["TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests"] = tq_total
    if rnci is not None:
        bal["RedeemableNoncontrollingInterestEquityCarryingAmount"] = rnci
    for c, v in bal.items():
        put(c, [(None, FY26[1], v * M, "10-K", K26)])
    if newer:                                         # a newer annual report the read can't use (a 15-month transition year)
        put("Revenues", [("2026-01-26", "2027-04-30", 1300 * M, "10-K", newer)])
    return {"cik": 1, "entityName": "TEST", "facts": {"us-gaap": g}}


def test_z229_temporary_equity_and_total():
    d = ss.build(_bs_facts({}, te=320, rnci=80), fye="0125", ticker="THC", facts_from=fs.facts_from)
    b = d["balance"][0]
    assert b["temporaryEquity"] == 80 * M and b["_src"]["temporaryEquity"] == "RedeemableNoncontrollingInterestEquityCarryingAmount"
    assert b["totalLiabilitiesAndStockholdersEquity"] == 1000 * M
    assert b["totalAssets"] == b["totalLiabilities"] + b["totalEquity"] + b["temporaryEquity"]          # 600 + 320 + 80
    assert b["totalEquity"] == 320 * M and b["minorityInterest"] == 20 * M
    d = ss.build(_bs_facts({}, te=320, tq_total=80, rnci=999), fye="0125", ticker="SPGI", facts_from=fs.facts_from)
    assert d["balance"][0]["temporaryEquity"] == 80 * M                # the total wins over a part


def test_z229_total_equity_tag_that_cant_be_right():
    # Agilent 2026-07-31: StockholdersEquityIncludingPortion... = -233M; shareholders' equity balances to the dollar
    d = ss.build(_bs_facts({"Liabilities": 700}, te=-23, lse=False), fye="0125", ticker="A", facts_from=fs.facts_from)
    b = d["balance"][0]
    assert b["totalEquity"] == 300 * M and "doesn't balance the sheet" in b["_src"]["totalEquity"]
    assert "minorityInterest" not in b                                   # no -323M minority interest any more
    d = ss.build(_bs_facts({}, te=320, rnci=80), fye="0125", ticker="THC", facts_from=fs.facts_from)
    assert d["balance"][0]["totalEquity"] == 320 * M                      # a tag that balances (with temporary equity) stays


def test_z229_capex_concepts_and_read_through():
    d = ss.build(_bs_facts({}, capex_concept="PaymentsToExploreAndDevelopOilAndGasProperties"), fye="0125", ticker="EOG", facts_from=fs.facts_from)
    assert d["cashflow"][0]["capitalExpenditure"] == -50 * M and "readThrough" not in d
    d = ss.build(_bs_facts({}, newer="2027-03-30"), fye="0125", ticker="TSM", facts_from=fs.facts_from)
    rt = d["readThrough"]
    assert rt["read"] == K26 and rt["newestFiled"] == "2027-03-30" and rt["unit"] == "USD" and rt["form"] == "10-K"


def test_z266_only_total_equity_tagged():
    """12-23: AVGO and 183 others tag only StockholdersEquityIncludingPortion... - shareholders' equity was blank and went to
    Review by hand (assets - liabilities). Now: total equity less the noncontrolling interest the filing reports."""
    d = _bs_facts({}, te=400)
    del d["facts"]["us-gaap"]["StockholdersEquity"]
    b = ss.build(d, fye="0125", ticker="AVGO", facts_from=fs.facts_from)["balance"][0]
    assert b["totalStockholdersEquity"] == 400 * M and b["totalEquity"] == 400 * M
    assert b["_src"]["totalStockholdersEquity"] == "derived: total equity (the filing reports no noncontrolling interest)"
    assert "minorityInterest" not in b
    d = _bs_facts({}, te=400)
    del d["facts"]["us-gaap"]["StockholdersEquity"]
    d["facts"]["us-gaap"]["MinorityInterest"] = {"units": {"USD": F([(None, FY26[1], 25 * M, "10-K", K26)])}}
    b = ss.build(d, fye="0125", ticker="NCI", facts_from=fs.facts_from)["balance"][0]
    assert b["totalStockholdersEquity"] == 375 * M and b["minorityInterest"] == 25 * M
    assert b["_src"]["minorityInterest"] == "MinorityInterest" and "noncontrolling" in b["_src"]["totalStockholdersEquity"]
    b = ss.build(_bs_facts({}, te=320, rnci=80), fye="0125", ticker="THC", facts_from=fs.facts_from)["balance"][0]
    assert b["totalStockholdersEquity"] == 300 * M and b["_src"]["totalStockholdersEquity"] == "StockholdersEquity"   # tagged: as filed

def test_z354_a_total_only_when_its_parts_are_here():
    """Chevron's 'total debt' was its 0.7 billion of short-term borrowings (33.5 in all), NVIDIA's 'cash + short-term
    investments' its cash alone (29.1 of 76.7): one part under a name the reader doesn't know. The page then takes the
    book's figure - a derived total would have stood in its way."""
    def at(e, v, form="10-Q"):
        return {"end": e, "val": v, "form": form, "filed": e, "fy": 2026, "fp": "Q"}
    def flow(a, e, v, form="10-Q"):
        return dict(at(e, v, form), start=a)
    base = {"Revenues": [flow("2026-07-01", "2026-09-30", 5e10), flow("2025-01-01", "2025-12-31", 19e10, "10-K")],
            "NetIncomeLoss": [flow("2026-07-01", "2026-09-30", 4e9), flow("2025-01-01", "2025-12-31", 15e9, "10-K")],
            "Assets": [at("2025-12-31", 25e10, "10-K"), at("2026-09-30", 26e10)],
            "StockholdersEquity": [at("2025-12-31", 19e10, "10-K"), at("2026-09-30", 19.4e10)],
            "CashAndCashEquivalentsAtCarryingValue": [at("2025-12-31", 6e9, "10-K"), at("2026-09-30", 13.9e9)]}

    def newest(**more):
        us = {k: {"units": {"USD": v}} for k, v in dict(base, **more).items()}
        return ss.build({"facts": {"us-gaap": us}}, fye="1231", ticker="CVX", facts_from=fs.facts_from)["balanceQuarterly"][0]
    b = newest(ShortTermBorrowings=[at("2026-09-30", 0.731e9)])
    assert b["date"] == "2026-09-30" and b["shortTermDebt"] == 0.731e9 and "totalDebt" not in b and "netDebt" not in b, b
    b = newest(ShortTermBorrowings=[at("2026-09-30", 0.731e9)], LongTermNotesPayable=[at("2026-09-30", 32.8e9)])      # z354's name
    assert b["totalDebt"] == 33.531e9 and b["_src"]["longTermDebt"] == "LongTermNotesPayable" and b["netDebt"] == 33.531e9 - 13.9e9
    b = newest(LongTermDebtNoncurrent=[at("2026-09-30", 32.8e9)])                                    # no current part filed: none
    assert b["totalDebt"] == 32.8e9
    assert b["cashAndShortTermInvestments"] == 13.9e9                                                # never filed investments
    b = newest(MarketableSecuritiesCurrent=[at("2025-12-31", 4.9e9, "10-K")])
    assert "cashAndShortTermInvestments" not in b and b["cashAndCashEquivalents"] == 13.9e9, b       # filed before, not here
    b = newest(MarketableSecuritiesCurrent=[at("2025-12-31", 4.9e9, "10-K"), at("2026-09-30", 0)])
    assert b["cashAndShortTermInvestments"] == 13.9e9                                                # a filed zero is a zero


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
