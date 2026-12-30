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
#
#  z221 - MORE COMPANIES, EVERY LINE (owner 12-18 0028 ET: "Can we find a more accurate balance sheet to read from the
#  net. I really need more data filled in here for more companies than just Nvidia"):
#    * foreign private issuers: their 20-F / 40-F statements in IFRS (ifrs-full) or US GAAP, in the currency they report
#      in (TSM: IFRS in TWD; BABA: US GAAP in CNY) - detect_basis() takes the taxonomy and currency of the newest annual
#      facts with the most history (TSM's 20-F also carries a USD convenience translation of the latest year only)
#    * every line of the page's three tables: non-current totals, common stock, long-term investments, investing /
#      financing totals, acquisitions, investment purchases / sales, debt repaid, stock issued, the change in cash, cash
#      at the end, the change in working capital
#    * pipeline/sec_bulk.py builds them for every company at once from the SEC's nightly bulk file (companyfacts.zip)
#  z222 - "eps": split-adjusted, point-in-time diluted EPS and TTM (pipeline/eps_history.py) for the Technical Analysis
#  chart's P/E history pane (domestic US-GAAP filers in USD).
#  z229 - THE BALANCE SHEET ADDS UP (Collin's 1611 ET Market Wrap report, 12-18: 49 "don't add up"):
#    * temporaryEquity: mezzanine equity between liabilities and equity - redeemable noncontrolling interest, redeemable
#      preferred (SPGI, THC, HEI, BLK, BAM): the filing's total, or its parts summed
#    * totalLiabilitiesAndStockholdersEquity: the filing's own total (the audit checks assets against it)
#    * a total-equity tag that can't be right is replaced by the figure that balances the sheet (A, 2026-07-31:
#      StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest = -233M while shareholders' equity 7,363M
#      balances 13,967M of assets to the dollar) - its _src says so
#    * capex under the concepts oil and gas, REIT and other filers use (exploration and development, capital
#      improvements, other PP&E); IFRS's combined purchases of PP&E and intangibles
#    * readThrough: the newest periodic filing date in the company facts vs the newest read (90 foreign filers' newest
#      20-F read is from 2025 - this says on the next run whether the bulk file has a newer one that isn't read)
# ============================================================
from datetime import date, timedelta

import eps_history                                 # noqa: E402 (z222: the P/E history's EPS)

VERSION = 4                                        # z221: IFRS / any currency, every line; z222: "eps" (P/E history); z229: temporary equity

# z354: the names a debt or investments line also goes under, after the usual ones (a name fills only a date no better one
# covers) - pipeline/fetch_sec.py reads the same lists for the facts
LTD_ALSO = ["LongTermNotesAndLoans", "LongTermNotesPayable", "SeniorLongTermNotes", "ConvertibleDebtNoncurrent",
            "ConvertibleLongTermNotesPayable", "ConvertibleNotesPayableNoncurrent", "UnsecuredLongTermDebt", "SecuredLongTermDebt",
            "LongTermLoansPayable", "LongTermLineOfCredit", "OtherLongTermDebtNoncurrent"]
DC_ALSO = ["NotesPayableCurrent", "NotesAndLoansPayableCurrent", "ConvertibleDebtCurrent", "ConvertibleNotesPayableCurrent",
           "SeniorNotesCurrent", "LoansPayableCurrent", "LinesOfCreditCurrent"]
STI_ALSO = ["DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent", "DebtSecuritiesCurrent", "AvailableForSaleSecuritiesCurrent",
            "HeldToMaturitySecuritiesCurrent", "DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLossCurrent",
            "OtherShortTermInvestments"]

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
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              # z229: what oil and gas, REIT and other filers tag their capital spending as
              "PaymentsToAcquireOilAndGasPropertyAndEquipment", "PaymentsToExploreAndDevelopOilAndGasProperties",
              "PaymentsToAcquireOtherPropertyPlantAndEquipment", "PaymentsForCapitalImprovements"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "dividendsPaid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    # balance sheet (instants)
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "stInvest": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"] + STI_ALSO,
    "receivables": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "inventory": ["InventoryNet"],
    "assetsCurrent": ["AssetsCurrent"],
    "ppe": ["PropertyPlantAndEquipmentNet",
            "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"],
    "goodwill": ["Goodwill"],
    "intangibles": ["IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet"],
    "assets": ["Assets"],
    "payables": ["AccountsPayableCurrent", "AccountsPayableAndAccruedLiabilitiesCurrent"],
    "debtCurrent": ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"] + DC_ALSO,
    "shortBorrow": ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"],
    "deferredRevenue": ["ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent"],
    "liabilitiesCurrent": ["LiabilitiesCurrent"],
    "longTermDebt": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermDebt"] + LTD_ALSO,
    "liabilities": ["Liabilities"],
    "liabilitiesAndEquity": ["LiabilitiesAndStockholdersEquity"],
    # z229: temporary (mezzanine) equity - the total, else redeemable preferred / common of the parent + redeemable NCI
    "temporaryEquity": ["TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests"],
    "tempEquityParent": ["TemporaryEquityCarryingAmountAttributableToParent"],
    "redeemableNci": ["RedeemableNoncontrollingInterestEquityCarryingAmount", "RedeemableNoncontrollingInterestEquityFairValue",
                      "RedeemableNoncontrollingInterestEquityCommonCarryingAmount", "RedeemableNoncontrollingInterestEquityOtherCarryingAmount"],
    "equity": ["StockholdersEquity"],
    "equityTotal": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "nci": ["MinorityInterest"],                     # z266: the noncontrolling interest the filing reports (equity)
    "retainedEarnings": ["RetainedEarningsAccumulatedDeficit"],
    # z221 - the rest of the page's lines
    "noncurrentAssets": ["AssetsNoncurrent", "NoncurrentAssets"],
    "noncurrentLiabilities": ["LiabilitiesNoncurrent"],
    "commonStock": ["CommonStockValue", "CommonStocksIncludingAdditionalPaidInCapital"],
    "ltInvest": ["LongTermInvestments", "MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent"],
    "cashEnd": ["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "CashAndCashEquivalentsAtCarryingValue"],
    "investingCF": ["NetCashProvidedByUsedInInvestingActivities", "NetCashProvidedByUsedInInvestingActivitiesContinuingOperations"],
    "financingCF": ["NetCashProvidedByUsedInFinancingActivities", "NetCashProvidedByUsedInFinancingActivitiesContinuingOperations"],
    "acquisitions": ["PaymentsToAcquireBusinessesNetOfCashAcquired", "PaymentsToAcquireBusinessesGross"],
    "investPurchases": ["PaymentsToAcquireInvestments", "PaymentsToAcquireAvailableForSaleSecuritiesDebt", "PaymentsToAcquireMarketableSecurities",
                        "PaymentsToAcquireShortTermInvestments"],
    "investSales": ["ProceedsFromSaleMaturityAndCollectionsOfInvestments", "ProceedsFromMaturitiesPrepaymentsAndCallsOfAvailableForSaleSecurities",
                    "ProceedsFromSaleAndMaturityOfMarketableSecurities", "ProceedsFromSaleOfAvailableForSaleSecuritiesDebt"],
    "debtRepay": ["RepaymentsOfLongTermDebt", "RepaymentsOfDebt", "RepaymentsOfSeniorDebt"],
    "stockIssued": ["ProceedsFromIssuanceOfCommonStock", "ProceedsFromStockOptionsExercised",
                    "ProceedsFromIssuanceOfSharesUnderIncentiveAndShareBasedCompensationPlansIncludingStockOptions"],
    "netChangeCash": ["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
                      "CashAndCashEquivalentsPeriodIncreaseDecrease",
                      "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseExcludingExchangeRateEffect"],
    "workingCapital": ["IncreaseDecreaseInOperatingCapital"],
}

# z221: the same line items in IFRS (ifrs-full; names checked on TSM's company facts 12-18) - a foreign private issuer's
# 20-F / 40-F, in the currency it reports in
IFRS_CONCEPTS = {
    "revenue": ["Revenue", "RevenueFromContractsWithCustomers"],
    "costOfRevenue": ["CostOfSales"],
    "grossProfit": ["GrossProfit"],
    "rnd": ["ResearchAndDevelopmentExpense"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "opex": ["OperatingExpenseExcludingCostOfSales"],
    "operatingIncome": ["ProfitLossFromOperatingActivities"],
    "interestExpense": ["InterestExpense", "FinanceCosts"],
    "pretax": ["ProfitLossBeforeTax"],
    "incomeTax": ["IncomeTaxExpenseContinuingOperations"],
    "netIncome": ["ProfitLossAttributableToOwnersOfParent", "ProfitLoss"],
    "epsDiluted": ["DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"],
    "epsBasic": ["BasicEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"],
    "dilutedShares": ["AdjustedWeightedAverageShares"],
    "basicShares": ["WeightedAverageShares"],
    "da": ["DepreciationAndAmortisationExpense",
           "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"],
    "depr": ["DepreciationExpense"],
    "amort": ["AmortisationExpense"],
    "ocf": ["CashFlowsFromUsedInOperatingActivities"],
    "capex": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
              "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"],
    "sbc": ["AdjustmentsForSharebasedPayments", "ExpenseFromSharebasedPaymentTransactionsWithEmployees"],
    "dividendsPaid": ["DividendsPaidClassifiedAsFinancingActivities", "DividendsPaid"],
    "buybacks": ["PaymentsToAcquireOrRedeemEntitysShares"],
    "cash": ["CashAndCashEquivalents"],
    "stInvest": ["ShorttermInvestments", "CurrentInvestments"],
    "receivables": ["TradeAndOtherCurrentReceivables", "CurrentTradeReceivables"],
    "inventory": ["Inventories"],
    "assetsCurrent": ["CurrentAssets"],
    "ppe": ["PropertyPlantAndEquipment"],
    "goodwill": ["Goodwill"],
    "intangibles": ["IntangibleAssetsOtherThanGoodwill"],
    "assets": ["Assets"],
    "payables": ["TradeAndOtherCurrentPayables", "TradeAndOtherCurrentPayablesToTradeSuppliers", "CurrentTradePayables"],
    "debtCurrent": ["CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "CurrentPortionOfLongtermBorrowings",
                    "CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued"],
    "shortBorrow": ["ShorttermBorrowings"],
    "deferredRevenue": ["CurrentContractLiabilities"],
    "liabilitiesCurrent": ["CurrentLiabilities"],
    "longTermDebt": ["NoncurrentPortionOfNoncurrentBorrowings", "NoncurrentBorrowings"],
    "ltBonds": ["NoncurrentPortionOfNoncurrentBondsIssued"],
    "ltLoans": ["LongtermBorrowings", "NoncurrentPortionOfNoncurrentLoansReceived"],
    "liabilities": ["Liabilities"],
    "liabilitiesAndEquity": ["EquityAndLiabilities"],
    "equity": ["EquityAttributableToOwnersOfParent"],
    "equityTotal": ["Equity"],
    "retainedEarnings": ["RetainedEarnings"],
    "noncurrentAssets": ["NoncurrentAssets"],
    "noncurrentLiabilities": ["NoncurrentLiabilities"],
    "commonStock": ["IssuedCapital"],
    "ltInvest": ["NoncurrentInvestments", "InvestmentsAccountedForUsingEquityMethod"],
    "cashEnd": ["CashAndCashEquivalents"],
    "investingCF": ["CashFlowsFromUsedInInvestingActivities"],
    "financingCF": ["CashFlowsFromUsedInFinancingActivities"],
    "acquisitions": ["CashFlowsUsedInObtainingControlOfSubsidiariesOrOtherBusinessesClassifiedAsInvestingActivities"],
    "debtRepay": ["RepaymentsOfBorrowingsClassifiedAsFinancingActivities", "RepaymentsOfBondsNotesAndDebentures", "RepaymentsOfNoncurrentBorrowings"],
    "stockIssued": ["ProceedsFromIssuingShares", "ProceedsFromExerciseOfOptions"],
    "netChangeCash": ["IncreaseDecreaseInCashAndCashEquivalents", "IncreaseDecreaseInCashAndCashEquivalentsBeforeEffectOfExchangeRateChanges"],
}
# a current-debt concept that already includes short-term borrowings (not added to them)
TOTAL_CURRENT_DEBT = {"CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "DebtCurrent"}
FLOW = {"revenue", "costOfRevenue", "grossProfit", "rnd", "sga", "opex", "costsAndExpenses", "operatingIncome", "interestExpense",
        "pretax", "incomeTax", "netIncome", "da", "ocf", "capex", "sbc", "dividendsPaid", "buybacks",
        "depr", "amort", "investingCF", "financingCF", "acquisitions", "investPurchases", "investSales", "debtRepay", "stockIssued",
        "netChangeCash", "workingCapital"}
INSTANT = {"cash", "stInvest", "receivables", "inventory", "assetsCurrent", "ppe", "goodwill", "intangibles", "assets", "payables",
           "debtCurrent", "shortBorrow", "deferredRevenue", "liabilitiesCurrent", "longTermDebt", "liabilities",
           "liabilitiesAndEquity", "equity", "equityTotal", "nci", "retainedEarnings", "temporaryEquity", "tempEquityParent", "redeemableNci",
           "noncurrentAssets", "noncurrentLiabilities", "commonStock", "ltInvest", "cashEnd", "ltBonds", "ltLoans"}
KEEP = {k: (7, 14) for k in set(CONCEPTS) | set(IFRS_CONCEPTS)}   # records kept per item before assembly: 5 years / 8 quarters + room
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
           ("retainedEarnings", "retainedEarnings"), ("totalNonCurrentAssets", "noncurrentAssets"),
           ("totalNonCurrentLiabilities", "noncurrentLiabilities"), ("commonStock", "commonStock"), ("longTermInvestments", "ltInvest")]
CASHFLOW = [("operatingCashFlow", "ocf"), ("stockBasedCompensation", "sbc"), ("depreciationAndAmortization", "da"),
            ("netCashUsedForInvestingActivites", "investingCF"), ("netCashUsedProvidedByFinancingActivities", "financingCF"),
            ("netChangeInCash", "netChangeCash"), ("cashAtEndOfPeriod", "cashEnd")]
# z221: cash-flow lines with the page's sign whatever the filing's (payments negative, receipts positive)
CF_SIGNED = (("acquisitionsNet", "acquisitions", -1), ("purchasesOfInvestments", "investPurchases", -1),
             ("salesMaturitiesOfInvestments", "investSales", 1), ("debtRepayment", "debtRepay", -1),
             ("commonStockIssued", "stockIssued", 1))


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
        return "derived: " + (rec.get("how") or "from the year-to-date figures") + (f" ({c})" if c and c != "derived" else "")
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
    if da is None:                                   # z221: IFRS filers often tag depreciation and amortisation apart
        dp, am = _pick(series, "depr", end, bucket), _pick(series, "amort", end, bucket)
        if dp and dp.get("val") is not None:
            da = dp["val"] + ((am or {}).get("val") or 0)
            for r in (inc, cf):
                r["depreciationAndAmortization"] = da
                r["_src"]["depreciationAndAmortization"] = "derived: " + " + ".join(x["c"] for x in (dp, am) if x and x.get("c"))
    derive(inc, "ebitda", oi + da if oi is not None and da is not None else None, "operating income + D&A")
    if oi is not None:
        inc["ebit"] = oi
        inc["_src"]["ebit"] = "derived: operating income"
    # balance
    # z354: a total is given only when its parts are here. NVIDIA's "cash + short-term investments" was its cash alone, 29.1
    # billion of 76.7 (its securities moved to another name), and Chevron's total debt 0.7 billion of 33.5: the short-term
    # part without the long-term one. Left out, the page takes the book's figure for it
    cash, sti = v(bal, "cashAndCashEquivalents"), v(bal, "shortTermInvestments")
    had_sti = any(x.get("val") for k in ("annual", "quarterly") for x in (series.get("stInvest") or {}).get(k) or [] if x.get("end", "") < end)
    derive(bal, "cashAndShortTermInvestments", cash + sti if cash is not None and sti is not None else None if had_sti else cash,
           "cash + short-term investments")
    dc, sb = _pick(series, "debtCurrent", end, bucket), _pick(series, "shortBorrow", end, bucket)
    std = None
    name = lambda x: (x or {}).get("like") or (x or {}).get("c")     # noqa: E731 - z354: a line under its new name is still that line
    if dc and name(dc) in TOTAL_CURRENT_DEBT:
        sb = None                                    # z221: that concept already includes short-term borrowings
    if dc or sb:
        std = (dc or {}).get("val") or 0
        std += (sb or {}).get("val") or 0
        bal["shortTermDebt"] = std
        bal["_src"]["shortTermDebt"] = " + ".join(x["c"] for x in (dc, sb) if x and x.get("c")) or "sec"
    ltd = _pick(series, "longTermDebt", end, bucket)
    lt = None
    if ltd and ltd.get("val") is not None:
        lt = ltd["val"]
        if name(ltd) == "LongTermDebt" and dc and dc.get("val") is not None and name(dc) == "LongTermDebtCurrent":
            lt = lt - dc["val"]                         # 'LongTermDebt' includes the current portion
            bal["_src"]["longTermDebt"] = "derived: LongTermDebt - LongTermDebtCurrent"
        else:
            bal["_src"]["longTermDebt"] = ltd.get("c") or "sec"
        bal["longTermDebt"] = lt
    else:                                            # z221: IFRS - bonds issued + borrowings, each non-current, when no total
        bo, lo = _pick(series, "ltBonds", end, bucket), _pick(series, "ltLoans", end, bucket)
        parts = [x for x in (bo, lo) if x and x.get("val") is not None]
        if parts:
            lt = sum(x["val"] for x in parts)
            ncl = _pick(series, "noncurrentLiabilities", end, bucket)
            if len(parts) == 2 and ncl and ncl.get("val") is not None and lt > ncl["val"]:
                lt = max(x["val"] for x in parts)    # more than all non-current liabilities: one includes the other
                bal["_src"]["longTermDebt"] = "derived: the larger of " + " / ".join(x["c"] for x in parts) + " (their sum exceeds non-current liabilities)"
            else:
                bal["_src"]["longTermDebt"] = "derived: " + " + ".join(x["c"] for x in parts)
            bal["longTermDebt"] = lt
    if lt is not None:                               # z354: never the short-term part alone
        bal["totalDebt"] = (std or 0) + lt
        bal["_src"]["totalDebt"] = "derived: short-term debt + long-term debt"
        if cash is not None:
            bal["netDebt"] = bal["totalDebt"] - cash
            bal["_src"]["netDebt"] = "derived: total debt - cash"
    le, eqt, eq = _pick(series, "liabilitiesAndEquity", end, bucket), _pick(series, "equityTotal", end, bucket), v(bal, "totalStockholdersEquity")
    if bal.get("totalLiabilities") is None and le and le.get("val") is not None:
        base = (eqt or {}).get("val") if eqt and eqt.get("val") is not None else eq
        if base is not None:
            derive(bal, "totalLiabilities", le["val"] - base, "liabilities and equity - total equity")
    ta = v(bal, "totalAssets")
    if ta is None and le and le.get("val") is not None:
        derive(bal, "totalAssets", le["val"], "liabilities and equity (= total assets)")
    if le and le.get("val") is not None:              # z229: the filing's own total - the audit checks assets against it
        bal["totalLiabilitiesAndStockholdersEquity"] = le["val"]
        bal["_src"]["totalLiabilitiesAndStockholdersEquity"] = _src(le)
    tq = _pick(series, "temporaryEquity", end, bucket)
    if tq and tq.get("val") is not None:             # z229: mezzanine equity - between liabilities and equity
        bal["temporaryEquity"] = tq["val"]
        bal["_src"]["temporaryEquity"] = _src(tq)
    else:
        parts = [x for x in (_pick(series, "tempEquityParent", end, bucket), _pick(series, "redeemableNci", end, bucket))
                 if x and x.get("val") is not None]
        if parts:
            bal["temporaryEquity"] = sum(x["val"] for x in parts)
            bal["_src"]["temporaryEquity"] = (_src(parts[0]) if len(parts) == 1 else
                                              "derived: " + " + ".join(x.get("c") or "sec" for x in parts))
    # z229: a total-equity tag that can't be right - shareholders' equity balances the sheet, the tag misses by > 2 %
    ta, tl, te = v(bal, "totalAssets"), v(bal, "totalLiabilities"), v(bal, "totalEquity")
    tqv = v(bal, "temporaryEquity") or 0
    if None not in (ta, tl, te, eq) and ta > 0:
        target = ta - tl - tqv
        if abs(te - target) > 0.02 * ta and abs(eq - target) <= 0.005 * ta:
            bal["_src"]["totalEquity"] = (f"derived: shareholders' equity - the filing's {bal['_src'].get('totalEquity') or 'total-equity tag'} "
                                          f"({te:,.0f}) doesn't balance the sheet")
            bal["totalEquity"] = eq
    te = v(bal, "totalEquity")
    if te is not None and eq is None:
        # z266 (§1r entry 45): the filing tags only total equity - 184 companies' newest balance sheet on 12-23 (AVGO,
        # SNOW ...), and 7 of the 11 values entered by hand in Review were this line. Shareholders' equity = total equity
        # less the noncontrolling interest the filing reports (MinorityInterest), or total equity itself when it reports none
        nci = _pick(series, "nci", end, bucket)
        nv = nci["val"] if nci and nci.get("val") is not None else None
        if nv:
            bal["minorityInterest"], bal["_src"]["minorityInterest"] = nv, _src(nci)
        derive(bal, "totalStockholdersEquity", te - (nv or 0),
               "total equity - noncontrolling interest" if nv else "total equity (the filing reports no noncontrolling interest)")
        eq = v(bal, "totalStockholdersEquity")
    if te is not None and eq is not None and abs(te - eq) > 0:
        derive(bal, "minorityInterest", te - eq, "total equity - shareholders' equity")
    ta, tca, tl, tcl = v(bal, "totalAssets"), v(bal, "totalCurrentAssets"), v(bal, "totalLiabilities"), v(bal, "totalCurrentLiabilities")
    derive(bal, "totalNonCurrentAssets", ta - tca if ta is not None and tca is not None else None, "total assets - current assets")
    derive(bal, "totalNonCurrentLiabilities", tl - tcl if tl is not None and tcl is not None else None, "total liabilities - current liabilities")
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
    for field, key, sign in CF_SIGNED:
        r = _pick(series, key, end, bucket)
        if r and r.get("val") is not None:
            cf[field] = sign * abs(r["val"])
            cf["_src"][field] = _src(r)
    wc = _pick(series, "workingCapital", end, bucket)
    if wc and wc.get("val") is not None:             # us-gaap's increase in operating capital is a use of cash
        cf["changeInWorkingCapital"] = -wc["val"]
        cf["_src"]["changeInWorkingCapital"] = "derived: - " + _src(wc)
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
           "commonStockRepurchased", "freeCashFlow", "netCashUsedForInvestingActivites", "netCashUsedProvidedByFinancingActivities",
           "acquisitionsNet", "purchasesOfInvestments", "salesMaturitiesOfInvestments", "debtRepayment", "commonStockIssued",
           "netChangeInCash", "changeInWorkingCapital")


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


BASIS_CONCEPTS = ("Assets", "Revenues", "Revenue", "NetIncomeLoss", "ProfitLoss", "StockholdersEquity", "Equity", "Liabilities")
PERIODIC = ("10-K", "10-Q", "20-F", "40-F")


def detect_basis(cf):
    """(taxonomy, currency) the company's statements are filed in: the newest periodic facts on its core lines, the
    currency with the most of them on that filing date (TSM's 20-F also carries a USD convenience translation of the
    latest year - TWD has the history). -> ('us-gaap', 'USD') when nothing says otherwise."""
    facts = (cf or {}).get("facts") or {}
    score = {}
    for tax in ("us-gaap", "ifrs-full"):
        t = facts.get(tax) or {}
        for concept in BASIS_CONCEPTS:
            for unit, vals in ((t.get(concept) or {}).get("units") or {}).items():
                if len(unit) != 3 or not unit.isalpha() or not unit.isupper():
                    continue                         # a currency (ISO 4217), not shares / pure / a per-share unit
                for x in vals:
                    if not str(x.get("form") or "").startswith(PERIODIC) or x.get("val") is None:
                        continue
                    k = (tax, unit)
                    last, n = score.get(k, ("", 0))
                    score[k] = (max(last, str(x.get("filed") or "")), n + 1)
    if not score:
        return "us-gaap", "USD"
    (tax, unit), _ = max(score.items(), key=lambda kv: (kv[1][0], kv[1][1]))
    return tax, unit


def newest_periodic(cf):
    """z229: (filed, form, taxonomy, unit) of the newest 10-K / 10-Q / 20-F / 40-F fact on the core lines, any taxonomy or
    currency - what the company facts hold, to compare with what was read."""
    best = None
    for tax in ("us-gaap", "ifrs-full"):
        t = ((cf or {}).get("facts") or {}).get(tax) or {}
        for concept in BASIS_CONCEPTS:
            for unit, vals in ((t.get(concept) or {}).get("units") or {}).items():
                for x in vals:
                    form = str(x.get("form") or "")
                    if form.startswith(PERIODIC) and x.get("val") is not None:
                        k = (str(x.get("filed") or ""), form, tax, unit)
                        if best is None or k[0] > best[0]:
                            best = k
    return best


def build(cf, fye=None, ticker=None, facts_from=None):
    """The whole step from a companyfacts JSON. facts_from = pipeline/fetch_sec.py's (passed in: no import cycle).
    z221: in the company's own taxonomy and currency (detect_basis)."""
    tax, unit = detect_basis(cf)
    concepts = CONCEPTS if tax == "us-gaap" else IFRS_CONCEPTS
    series = facts_from(cf, concepts, FLOW, INSTANT, KEEP, with_concept=True, taxonomy=tax, unit=unit)
    if not series.get("revenue") and not series.get("assets") and not series.get("netIncome"):
        return None
    doc = assemble(series, fye, ticker)
    doc["currency"] = doc["financialCurrency"] = unit
    doc["taxonomy"] = tax
    nb = newest_periodic(cf)                          # z229: the facts hold a newer filing than was read?
    read = ((doc.get("latest") or {}).get("filed") or "")
    if nb and nb[0] > read:
        doc["readThrough"] = {"read": read or None, "newestFiled": nb[0], "form": nb[1], "taxonomy": nb[2], "unit": nb[3]}
    if tax == "us-gaap" and unit == "USD":             # z222: split-adjusted, point-in-time EPS for the P/E history
        try:
            eh = eps_history.eps_history(cf, unit)
        except Exception:                               # noqa: BLE001 - never costs the statements
            eh = None
        if eh:
            doc["eps"] = eh
    return doc
