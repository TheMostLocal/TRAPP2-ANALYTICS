#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/sec_statements.py
#  z220 - THE FINANCIAL STATEMENTS AS FILED (owner 12-17: "I really need the financials to load, all of them … We
#  can't have missing data"). The app's Financials page read only the books' Yahoo pull (data/financials/<T>.json),
#  which maps ten balance-sheet rows - no current liabilities, inventory, receivables, payables, interest expense,
#  tax - and lags the filings (NVDA on 12-17: the page showed FY2026 (Jan 2026) totals as 'TTM' while the 10-Q for the
#  quarter to 2026-10-25 had been filed 12-09). This builds every statement line the page uses from the SEC's XBRL
#  company facts - the same download pipeline/fetch_sec.py already makes for the facts - in the page's own field
#  names (FMP's), annual (5) and quarterly (8, the fourth quarter derived as FY - 9 months like the facts), with:
#    * where each number came from: the us-gaap concept, or 'derived: <formula>' (gross profit = revenue - cost of
#      revenue when not reported, total liabilities = liabilities and equity - total equity, free cash flow = operating
#      cash flow - capex, EBITDA = operating income + D&A, Q4 EPS = FY - Q1..Q3 ...)
#    * the trailing twelve months (the newest four consecutive quarters) and the newest balance sheet, so 'TTM' means TTM
#    * fiscal-year labels from the company's own fiscal year end (NVDA's 2026-10-25 quarter = Q3 FY2027)
#  -> data/fin/<T>.json (pipeline/fetch_sec.py writes it when it reads a company's facts; pipeline/fin_audit.py checks
#  it against the books' Yahoo files; the app's finmerge.js puts SEC first, Yahoo in the gaps, your XTRAPP fixes on top)
# ============================================================
from datetime import date, timedelta

VERSION = 1

# us-gaap concepts per line item, in priority order (the first a company reports for a period wins it)
CONCEPTS = {
    # income statement (flows)
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "RevenuesNetOfInterestExpense", "SalesRevenueGoodsNet", "SalesRevenueServicesNet"],
    "costOfRevenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold", "CostOfServices",
                      "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"],
    "grossProfit": ["GrossProfit"],
    "rnd": ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "opex": ["OperatingExpenses"],
    "costsAndExpenses": ["CostsAndExpenses"],
    "operatingIncome": ["OperatingIncomeLoss"],
    "interestExpense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense"],
    "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "incomeTax": ["IncomeTaxExpenseBenefit"],
    "netIncome": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "epsDiluted": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "epsBasic": ["EarningsPerShareBasic", "EarningsPerShareBasicAndDiluted"],
    "dilutedShares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    "basicShares": ["WeightedAverageNumberOfSharesOutstandingBasic"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization", "Depreciation"],
    # cash flow (flows)
    "ocf": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "dividendsPaid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    # balance sheet (instants)
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "stInvest": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "receivables": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "inventory": ["InventoryNet"],
    "assetsCurrent": ["AssetsCurrent"],
    "ppe": ["PropertyPlantAndEquipmentNet",
            "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"],
    "goodwill": ["Goodwill"],
    "intangibles": ["IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet"],
    "assets": ["Assets"],
    "payables": ["AccountsPayableCurrent", "AccountsPayableAndAccruedLiabilitiesCurrent"],
    "debtCurrent": ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "shortBorrow": ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"],
    "deferredRevenue": ["ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent"],
    "liabilitiesCurrent": ["LiabilitiesCurrent"],
    "longTermDebt": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermDebt"],
    "liabilities": ["Liabilities"],
    "liabilitiesAndEquity": ["LiabilitiesAndStockholdersEquity"],
    "equity": ["StockholdersEquity"],
    "equityTotal": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "retainedEarnings": ["RetainedEarningsAccumulatedDeficit"],
}
FLOW = {"revenue", "costOfRevenue", "grossProfit", "rnd", "sga", "opex", "costsAndExpenses", "operatingIncome", "interestExpense",
        "pretax", "incomeTax", "netIncome", "da", "ocf", "capex", "sbc", "dividendsPaid", "buybacks"}
INSTANT = {"cash", "stInvest", "receivables", "inventory", "assetsCurrent", "ppe", "goodwill", "intangibles", "assets", "payables",
           "debtCurrent", "shortBorrow", "deferredRevenue", "liabilitiesCurrent", "longTermDebt", "liabilities",
           "liabilitiesAndEquity", "equity", "equityTotal", "retainedEarnings"}
KEEP = {k: (7, 14) for k in CONCEPTS}          # records kept per item before assembly: 5 years / 8 quarters + room
N_ANNUAL, N_QUARTER = 5, 8

# the page's field (FMP's name) <- the series key; derived fields are filled in assemble()
INCOME = [("revenue", "revenue"), ("costOfRevenue", "costOfRevenue"), ("grossProfit", "grossProfit"),
          ("researchAndDevelopmentExpenses", "rnd"), ("sellingGeneralAndAdministrativeExpenses", "sga"),
          ("operatingExpenses", "opex"), ("operatingIncome", "operatingIncome"), ("interestExpense", "interestExpense"),
          ("incomeBeforeTax", "pretax"), ("incomeTaxExpense", "incomeTax"), ("netIncome", "netIncome"),
          ("epsdiluted", "epsDiluted"), ("eps", "epsBasic"), ("weightedAverageShsOutDil", "dilutedShares"),
          ("weightedAverageShsOut", "basicShares"), ("depreciationAndAmortization", "da")]
BALANCE = [("cashAndCashEquivalents", "cash"), ("shortTermInvestments", "stInvest"), ("netReceivables", "receivables"),
           ("inventory", "inventory"), ("totalCurrentAssets", "assetsCurrent"), ("propertyPlantEquipmentNet", "ppe"),
           ("goodwill", "goodwill"), ("intangibleAssets", "intangibles"), ("totalAssets", "assets"),
           ("accountPayables", "payables"), ("deferredRevenue", "deferredRevenue"), ("totalCurrentLiabilities", "liabilitiesCurrent"),
           ("totalLiabilities", "liabilities"), ("totalStockholdersEquity", "equity"), ("totalEquity", "equityTotal"),
           ("retainedEarnings", "retainedEarnings")]
CASHFLOW = [("operatingCashFlow", "ocf"), ("stockBasedCompensation", "sbc"), ("depreciationAndAmortization", "da")]


def _d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def fye_date(year, fye):
    """The fiscal year end in `year` for fiscalYearEnd 'MMDD' (a day past the month's end -> its last day)."""
    try:
        m, d = int(str(fye)[:2]), int(str(fye)[2:4])
    except (TypeError, ValueError):
        m, d = 12, 31
    if not 1 <= m <= 12:
        m, d = 12, 31
    while d > 28:
        try:
            return date(year, m, d)
        except ValueError:
            d -= 1
    return date(year, m, max(d, 1))


def fiscal_label(end, fye):
    """(fiscal year, 'Q1'..'Q4') of a period ending `end` for fiscalYearEnd 'MMDD' (52/53-week years end within ~10 days of it).
    NVDA (fye 0131): 2026-01-25 -> (2026, 'Q4'), 2026-10-25 -> (2027, 'Q3')."""
    e = _d(end)
    if not e:
        return None, None
    y = e.year - 1
    while fye_date(y, fye) + timedelta(days=10) < e:
        y += 1
    gap = (fye_date(y, fye) - e).days
    q = 4 - int(round(gap / 91.3))
    return y, f"Q{min(4, max(1, q))}"


def _pick(series, key, end, bucket):
    """The record of series[key] for period `end` in 'annual' / 'quarterly' (balance: either, the 10-K's year-end
    balance sits in the annual list)."""
    s = series.get(key) or {}
    for b in ([bucket] if key not in INSTANT else [bucket, "annual" if bucket == "quarterly" else "quarterly"]):
        for r in s.get(b) or []:
            if r.get("end") == end:
                return r
    return None


def _src(rec):
    if not rec:
        return None
    c = rec.get("c") or ""
    if rec.get("derived") or c == "derived":
        return "derived: from the year-to-date figures" + (f" ({c})" if c and c != "derived" else "")
    return c or rec.get("form") or "sec"


def _row(series, end, bucket, fye):
    """One period of all three statements -> (income, balance, cashflow) dicts with _src."""
    fy, q = fiscal_label(end, fye)
    period = "FY" if bucket == "annual" else q
    meta = {"date": end, "calendarYear": str(fy) if fy else end[:4], "period": period}
    filed = None
    out = []
    for spec, kind in ((INCOME, "income"), (BALANCE, "balance"), (CASHFLOW, "cashflow")):
        row, src = dict(meta), {}
        for field, key in spec:
            r = _pick(series, key, end, bucket)
            if r and r.get("val") is not None:
                row[field] = r["val"]
                src[field] = _src(r)
                if r.get("filed") and not r.get("derived"):
                    filed = max(filed or "", r["filed"])
        row["_src"] = src
        out.append(row)
    inc, bal, cf = out
    v = lambda r, k: r.get(k) if isinstance(r.get(k), (int, float)) else None  # noqa: E731

    def derive(r, field, val, how):
        if r.get(field) is None and val is not None:
            r[field] = val
            r["_src"][field] = "derived: " + how
    # income
    rev, cogs, gp = v(inc, "revenue"), v(inc, "costOfRevenue"), v(inc, "grossProfit")
    derive(inc, "grossProfit", rev - cogs if rev is not None and cogs is not None else None, "revenue - cost of revenue")
    derive(inc, "costOfRevenue", rev - gp if rev is not None and gp is not None and cogs is None else None, "revenue - gross profit")
    ce = _pick(series, "costsAndExpenses", end, bucket)
    cogs = v(inc, "costOfRevenue")
    if ce and ce.get("val") is not None and cogs is not None:
        derive(inc, "operatingExpenses", ce["val"] - cogs, "costs and expenses - cost of revenue")
    gp, oi = v(inc, "grossProfit"), v(inc, "operatingIncome")
    derive(inc, "operatingExpenses", gp - oi if gp is not None and oi is not None else None, "gross profit - operating income")
    da = v(inc, "depreciationAndAmortization")
    derive(inc, "ebitda", oi + da if oi is not None and da is not None else None, "operating income + D&A")
    if oi is not None:
        inc["ebit"] = oi
        inc["_src"]["ebit"] = "derived: operating income"
    # balance
    cash, sti = v(bal, "cashAndCashEquivalents"), v(bal, "shortTermInvestments")
    derive(bal, "cashAndShortTermInvestments", cash + sti if cash is not None and sti is not None else cash, "cash + short-term investments")
    dc, sb = _pick(series, "debtCurrent", end, bucket), _pick(series, "shortBorrow", end, bucket)
    std = None
    if dc or sb:
        std = (dc or {}).get("val") or 0
        std += (sb or {}).get("val") or 0
        bal["shortTermDebt"] = std
        bal["_src"]["shortTermDebt"] = " + ".join(x["c"] for x in (dc, sb) if x and x.get("c")) or "sec"
    ltd = _pick(series, "longTermDebt", end, bucket)
    lt = None
    if ltd and ltd.get("val") is not None:
        lt = ltd["val"]
        if ltd.get("c") == "LongTermDebt" and dc and dc.get("val") is not None and dc.get("c") == "LongTermDebtCurrent":
            lt = lt - dc["val"]                         # 'LongTermDebt' includes the current portion
            bal["_src"]["longTermDebt"] = "derived: LongTermDebt - LongTermDebtCurrent"
        else:
            bal["_src"]["longTermDebt"] = ltd.get("c") or "sec"
        bal["longTermDebt"] = lt
    if std is not None or lt is not None:
        bal["totalDebt"] = (std or 0) + (lt or 0)
        bal["_src"]["totalDebt"] = "derived: short-term debt + long-term debt"
        if cash is not None:
            bal["netDebt"] = bal["totalDebt"] - cash
            bal["_src"]["netDebt"] = "derived: total debt - cash"
    le, eqt, eq = _pick(series, "liabilitiesAndEquity", end, bucket), _pick(series, "equityTotal", end, bucket), v(bal, "totalStockholdersEquity")
    if bal.get("totalLiabilities") is None and le and le.get("val") is not None:
        base = (eqt or {}).get("val") if eqt and eqt.get("val") is not None else eq
        if base is not None:
            derive(bal, "totalLiabilities", le["val"] - base, "liabilities and equity - total equity")
    te = v(bal, "totalEquity")
    if te is not None and eq is not None and abs(te - eq) > 0:
        derive(bal, "minorityInterest", te - eq, "total equity - shareholders' equity")
    ta = v(bal, "totalAssets")
    if ta is None and le and le.get("val") is not None:
        derive(bal, "totalAssets", le["val"], "liabilities and equity (= total assets)")
    # cash flow
    capex = _pick(series, "capex", end, bucket)
    ocf = v(cf, "operatingCashFlow")
    if capex and capex.get("val") is not None:
        cf["capitalExpenditure"] = -abs(capex["val"])
        cf["_src"]["capitalExpenditure"] = _src(capex)
        if ocf is not None:
            cf["freeCashFlow"] = ocf - abs(capex["val"])
            cf["_src"]["freeCashFlow"] = "derived: operating cash flow - capex"
    for field, key in (("dividendsPaid", "dividendsPaid"), ("commonStockRepurchased", "buybacks")):
        r = _pick(series, key, end, bucket)
        if r and r.get("val") is not None:
            cf[field] = -abs(r["val"])
            cf["_src"][field] = _src(r)
    for r in (inc, bal, cf):
        if filed:
            r["fillingDate"] = filed
    return inc, bal, cf


def _ends(series, keys, bucket):
    out = set()
    for k in keys:
        for r in (series.get(k) or {}).get(bucket) or []:
            if r.get("end"):
                out.add(r["end"])
    return out


def assemble(series, fye=None, ticker=None):
    """facts_from(cf, CONCEPTS, FLOW, INSTANT, KEEP, with_concept=True) -> the statements doc (see the header)."""
    fye = fye or "1231"
    core = ("revenue", "netIncome", "assets", "equity", "ocf", "operatingIncome")
    a_ends = sorted(_ends(series, core, "annual"), reverse=True)[:N_ANNUAL]
    # quarters: every quarter-end with income or a balance sheet (the fiscal-year-end quarter comes in with its derived
    # Q4 flows; its balance sheet is the 10-K's, which _pick finds in the annual list)
    q_ends = sorted(_ends(series, ("revenue", "netIncome", "ocf", "operatingIncome", "assets", "equity", "cash"), "quarterly"), reverse=True)
    doc = {"ticker": ticker, "source": "sec", "version": VERSION, "fye": fye, "currency": "USD", "financialCurrency": "USD"}
    for bucket, ends, n, suffix in (("annual", a_ends, N_ANNUAL, ""), ("quarterly", q_ends, N_QUARTER, "Quarterly")):
        inc, bal, cf = [], [], []
        for e in ends[:n]:
            i, b, c = _row(series, e, bucket, fye)
            inc.append(i)
            bal.append(b)
            cf.append(c)
        doc["income" + suffix], doc["balance" + suffix], doc["cashflow" + suffix] = inc, bal, cf
    # the fourth quarter's flows a 10-K doesn't report for the quarter: FY - (Q1 + Q2 + Q3), marked
    _q4_fill(doc)
    # then no empty rows: a period one statement has and another doesn't (the app's merge dates Yahoo's row for it
    # with the SEC's period, so the page still lines the statements up)
    has = lambda r: any(isinstance(v, (int, float)) and k not in ("date", "calendarYear", "period") for k, v in r.items())  # noqa: E731
    for k in ("income", "balance", "cashflow", "incomeQuarterly", "balanceQuarterly", "cashflowQuarterly"):
        doc[k] = [r for r in doc.get(k) or [] if has(r)]
    doc["ttm"] = ttm_block(doc)
    # a bank's / insurer's balance sheet has no current assets / liabilities: say so (the app shows 'n/a', the audit
    # doesn't ask for them)
    has_assets = bool((series.get("assets") or {}).get("annual") or (series.get("assets") or {}).get("quarterly"))
    if has_assets and not any((series.get(k) or {}).get(b) for k in ("assetsCurrent", "liabilitiesCurrent") for b in ("annual", "quarterly")):
        doc["unclassified"] = True
    lq = (doc.get("balanceQuarterly") or [{}])[0].get("date")
    la = (doc.get("balance") or [{}])[0].get("date")
    filed = max([r.get("fillingDate") or "" for k in ("income", "incomeQuarterly", "balance", "balanceQuarterly") for r in doc.get(k) or []] or [""])
    doc["latest"] = {"annual": la, "quarter": lq, "balance": max([x for x in (la, lq) if x] or [None]) if (la or lq) else None,
                     "filed": filed or None}
    return doc


Q4_INCOME = ("revenue", "costOfRevenue", "grossProfit", "researchAndDevelopmentExpenses", "sellingGeneralAndAdministrativeExpenses",
             "operatingExpenses", "operatingIncome", "interestExpense", "incomeBeforeTax", "incomeTaxExpense", "netIncome",
             "depreciationAndAmortization", "ebitda")
Q4_CASH = ("operatingCashFlow", "stockBasedCompensation", "depreciationAndAmortization", "capitalExpenditure", "dividendsPaid",
           "commonStockRepurchased", "freeCashFlow")


def _q4_fill(doc):
    """The fourth quarter, which a 10-K doesn't report: FY - (Q1 + Q2 + Q3) for every flow still missing (the facts
    already derive it from year-to-date figures when the 10-Qs carry them); EPS the same way, marked approximate."""
    for qk, ak, fields in (("incomeQuarterly", "income", Q4_INCOME), ("cashflowQuarterly", "cashflow", Q4_CASH)):
        q = doc.get(qk) or []
        a = {r["date"]: r for r in doc.get(ak) or []}
        for i, r in enumerate(q):
            if r.get("period") != "Q4" or r["date"] not in a:
                continue
            fy = a[r["date"]]
            prev = [x for x in q[i + 1:i + 4] if x.get("calendarYear") == r.get("calendarYear") and x.get("period") in ("Q1", "Q2", "Q3")]
            if len(prev) != 3:
                continue
            for f in fields + (("epsdiluted", "eps") if qk == "incomeQuarterly" else ()):
                if r.get(f) is not None or fy.get(f) is None or not all(isinstance(x.get(f), (int, float)) for x in prev):
                    continue
                v = fy[f] - sum(x[f] for x in prev)
                r[f] = round(v, 4) if f in ("epsdiluted", "eps") else v
                r["_src"][f] = ("derived: FY - Q1..Q3 (approximate - share counts differ by quarter)" if f in ("epsdiluted", "eps")
                                else "derived: FY - Q1..Q3")


def ttm_block(doc):
    """The newest four CONSECUTIVE quarters summed (250-300 days end to end), else None."""
    q = doc.get("incomeQuarterly") or []
    c = {r["date"]: r for r in doc.get("cashflowQuarterly") or []}
    if len(q) < 4:
        return None
    w = q[:4]
    span = (_d(w[0]["date"]) - _d(w[3]["date"])).days if _d(w[0]["date"]) and _d(w[3]["date"]) else 0
    if not 250 <= span <= 300:
        return None
    out = {"through": w[0]["date"], "quarters": [r["date"] for r in w]}

    def s(rows, f):
        vals = [r.get(f) for r in rows]
        return sum(vals) if all(isinstance(x, (int, float)) for x in vals) else None
    for f in ("revenue", "costOfRevenue", "grossProfit", "operatingIncome", "netIncome", "epsdiluted", "interestExpense",
              "researchAndDevelopmentExpenses", "ebitda"):
        x = s(w, f)
        if x is not None:
            out[f] = round(x, 4) if f == "epsdiluted" else x
    cw = [c.get(r["date"]) or {} for r in w]
    for f in ("operatingCashFlow", "capitalExpenditure", "freeCashFlow", "dividendsPaid", "commonStockRepurchased", "stockBasedCompensation"):
        x = s(cw, f)
        if x is not None:
            out[f] = x
    return out


def build(cf, fye=None, ticker=None, facts_from=None):
    """The whole step from a companyfacts JSON. facts_from = pipeline/fetch_sec.py's (passed in: no import cycle)."""
    series = facts_from(cf, CONCEPTS, FLOW, INSTANT, KEEP, with_concept=True)
    if not series.get("revenue") and not series.get("assets") and not series.get("netIncome"):
        return None
    return assemble(series, fye, ticker)
