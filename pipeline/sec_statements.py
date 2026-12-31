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
import sec_reports as rep                          # noqa: E402 (z389: redeemable shares from the filing itself)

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
    "revenue": ["Revenues", "RegulatedAndUnregulatedOperatingRevenue", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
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
    # z389: the balance sheet's own line; the cash-flow statement's total (with restricted cash) and "Cash" apart - see _cash()
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "cashAll": ["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "cashOnly": ["Cash"],
    "cashFair": ["CashAndCashEquivalentsFairValueDisclosure"],
    "cashWithSold": ["CashAndCashEquivalentsAtCarryingValueIncludingDiscontinuedOperations"],
    "restricted": ["RestrictedCash", "RestrictedCashAndCashEquivalents"],
    "restrictedCurrent": ["RestrictedCashCurrent", "RestrictedCashAndCashEquivalentsAtCarryingValue"],
    "restrictedNoncurrent": ["RestrictedCashNoncurrent", "RestrictedCashAndCashEquivalentsNoncurrent"],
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
    "redeemableNci": ["RedeemableNoncontrollingInterestEquityCarryingAmount", "RedeemableNoncontrollingInterestEquityFairValue"],
    "redeemableNciCommon": ["RedeemableNoncontrollingInterestEquityCommonCarryingAmount"],       # z389: parts, added up when there is no total (BAM)
    "redeemableNciPreferred": ["RedeemableNoncontrollingInterestEquityPreferredCarryingAmount"],
    "redeemableNciOther": ["RedeemableNoncontrollingInterestEquityOtherCarryingAmount"],
    # z389: a partnership's or an LLC's owners (Suburban Propane, Kimbell, Greystone, Star Group, Energy Transfer, Five Point)
    "equity": ["StockholdersEquity", "PartnersCapital", "MembersEquity"],
    "equityTotal": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
                    "PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest",
                    "LimitedLiabilityCompanyLlcMembersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    # z266: the noncontrolling interest the filing reports (equity)
    "nci": ["MinorityInterest", "PartnersCapitalAttributableToNoncontrollingInterest", "MembersEquityAttributableToNoncontrollingInterest",
            "MinorityInterestInOperatingPartnerships"],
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
    # z389: a bank's or a mortgage REIT's two parts of revenue, where it tags no total (Bank of Hawaii)
    "netInterestIncome": ["InterestIncomeExpenseNet"],
    "noninterestIncome": ["NoninterestIncome"],
    "nonintExpense": ["NoninterestExpense"],
    "otherNonop": ["OtherNonoperatingIncomeExpense"],
    "provision": ["ProvisionForLoanLeaseAndOtherLosses", "ProvisionForLoanAndLeaseLosses", "ProvisionForLoanLossesExpensed"],
}

# z221: the same line items in IFRS (ifrs-full; names checked on TSM's company facts 12-18) - a foreign private issuer's
# 20-F / 40-F, in the currency it reports in
IFRS_CONCEPTS = {
    # z389: a bank's total (Banco de Chile's operating income) and an insurer's first line (Aegon), where there is no "Revenue"
    "revenue": ["Revenue", "RevenueFromContractsWithCustomers", "RevenueAndOperatingIncome", "InsuranceRevenue"],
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
    "nci": ["NoncontrollingInterests"],              # z389: Santander, BBVA: the minority was counted as the shareholders'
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
        "netChangeCash", "workingCapital", "netInterestIncome", "noninterestIncome", "nonintExpense", "provision", "otherNonop"}
INSTANT = {"cash", "stInvest", "receivables", "inventory", "assetsCurrent", "ppe", "goodwill", "intangibles", "assets", "payables",
           "debtCurrent", "shortBorrow", "deferredRevenue", "liabilitiesCurrent", "longTermDebt", "liabilities",
           "liabilitiesAndEquity", "equity", "equityTotal", "nci", "retainedEarnings", "temporaryEquity", "tempEquityParent", "redeemableNci",
           "noncurrentAssets", "noncurrentLiabilities", "commonStock", "ltInvest", "cashEnd", "ltBonds", "ltLoans",
           "cashAll", "cashOnly", "cashFair", "cashWithSold", "restricted", "restrictedCurrent", "restrictedNoncurrent", "redeemableNciCommon", "redeemableNciPreferred",
           "redeemableNciOther"}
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


def _rank(key, rec):
    """Where the record's name stands in the line's list (0 = the line itself)."""
    for names in (CONCEPTS.get(key) or [], IFRS_CONCEPTS.get(key) or []):
        if (rec.get("c") or rec.get("of")) in names:
            return names.index(rec.get("c") or rec.get("of"))
    return 99


def _pick(series, key, end, bucket):
    """The record of series[key] for period `end` in 'annual' / 'quarterly'. A balance is one instant: the year-end one sits
    in the 10-K and again, as the comparison, in the next 10-Q - z389: the better name of the two counts (AT&T's 10-K tags
    only "Cash", 3.5 billion, in a note; its 10-Q gives the balance sheet's 18.2 for the same day), else the period's own report."""
    s = series.get(key) or {}
    got = []
    for b in ([bucket] if key not in INSTANT else [bucket, "annual" if bucket == "quarterly" else "quarterly"]):
        r = next((r for r in s.get(b) or [] if r.get("end") == end), None)
        if r:
            got.append(r)
    return min(got, key=lambda r: (not r.get("val"), _rank(key, r))) if got else None


def _cash(series, end, bucket):
    """z389: cash as the balance sheet has it -> (value, source) | None. Where the filing doesn't tag that line: the total the
    cash-flow statement ends on, less the restricted cash in it when another figure of the filing confirms the rest (Chevron
    13,919M - 1,115M = the 12.8 billion of its fair-value note; American Airlines' and Sunrun's "Cash"). Not without: General
    Electric's and JPMorgan's balance sheets carry the total itself."""
    g = lambda k: _pick(series, k, end, bucket)                      # noqa: E731
    line, tot, only = g("cash"), g("cashAll"), g("cashOnly")
    if line and line.get("val"):
        return line["val"], _src(line)
    if tot and tot.get("val"):
        whole, parts = g("restricted"), [x for x in (g("restrictedCurrent"), g("restrictedNoncurrent")) if x and x.get("val")]
        for held in ([whole] if whole and whole.get("val") else []), parts, parts[:1], parts[1:]:
            rest = tot["val"] - sum(x["val"] for x in held)
            if held and rest > 0:
                for k, x in (("cashOnly", only), ("cashWithSold", g("cashWithSold")), ("cashFair", g("cashFair"))):
                    if x and x.get("val") and abs(x["val"] - rest) <= 0.01 * rest and x["val"] < tot["val"]:
                        return (rest, "derived: " + tot["c"] + "".join(f" - {h['c']}" for h in held)) if k == "cashFair" else (x["val"], _src(x))
        if only and only.get("val") and 0.95 * tot["val"] <= only["val"] < tot["val"]:
            return only["val"], _src(only)
        return tot["val"], _src(tot)
    if only and only.get("val"):
        return only["val"], _src(only)
    if tot and not line and not any(_pick(series, "ocf", end, b) for b in ("annual", "quarterly")):
        tot = None                                    # the parent alone's 0 in a note: this filing's cash flow statement isn't tagged for the group (Cinemark)
    zero = line or tot or only
    return (0, _src(zero)) if zero else None


def _lender_costs(series, end, bucket):
    """z389: a lender's expenses other than interest, where they are the whole of them -> value | None: "noninterest expense" of
    a filer that tags neither noninterest income nor a provision around then (Angel Oak Mortgage), or "operating expenses" where the
    filing's own other income closes the sum (Rithm Property Trust). Ladder's are one line of its costs: none."""
    near = lambda k: any(abs((_d(r["end"]) - _d(end)).days) <= 400 for b in ("annual", "quarterly") for r in (series.get(k) or {}).get(b) or [])      # noqa: E731
    x = _pick(series, "nonintExpense", end, bucket)
    if x and not near("noninterestIncome") and not near("provision"):
        return x.get("val")
    p, o, nii, other = ((_pick(series, k, end, bucket) or {}).get("val") for k in ("pretax", "opex", "netInterestIncome", "otherNonop"))
    if None not in (p, o, nii, other) and abs(p + o - nii - other) <= 0.02 * abs(p + o):
        return o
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
    val_of = lambda k: (_pick(series, k, end, bucket) or {}).get("val")      # noqa: E731
    bal.pop("cashAndCashEquivalents", None)
    bal["_src"].pop("cashAndCashEquivalents", None)
    if v(bal, "totalStockholdersEquity") == 0 and bal["_src"].get("totalStockholdersEquity") != "StockholdersEquity" and val_of("equityTotal"):
        bal.pop("totalStockholdersEquity")            # z389: an emptied partners' account beside the company's equity (Pershing Square)
        bal["_src"].pop("totalStockholdersEquity")
    c = _cash(series, end, bucket)                    # z389
    if c:
        bal["cashAndCashEquivalents"], bal["_src"]["cashAndCashEquivalents"] = c
    # z389: a bank that tags no total revenue: net interest income + noninterest income; never one part of it (fees under
    # contracts with customers) for the whole
    nii, noni, rr = val_of("netInterestIncome"), val_of("noninterestIncome"), _pick(series, "revenue", end, bucket)
    if nii is not None and noni is not None and (not rr or str(rr.get("c") or "").startswith("RevenueFromContract")) and nii + noni > (v(inc, "revenue") or 0):
        inc["revenue"] = nii + noni
        inc["_src"]["revenue"] = BANK_SUM
    elif nii is not None and not rr:                  # z389: a lender that tags neither: the same sum, from the bottom up (Angel Oak Mortgage)
        pre, exp, prov = val_of("pretax"), _lender_costs(series, end, bucket), val_of("provision") or 0
        if pre is not None and exp:
            inc["revenue"] = pre + exp + prov
            inc["_src"]["revenue"] = "derived: pre-tax income + expenses other than interest" + (" + the provision for credit losses" if prov else "")
    # income
    rev, cogs, gp = v(inc, "revenue"), v(inc, "costOfRevenue"), v(inc, "grossProfit")
    if cogs is not None and cogs < 0 and rev and (gp is None or abs(rev + cogs - gp) <= 0.01 * abs(rev)):      # z389: tagged as a deduction (IRSA)
        cogs = inc["costOfRevenue"] = -cogs
    derive(inc, "grossProfit", rev - cogs if rev is not None and cogs is not None else None, "revenue - cost of revenue")
    derive(inc, "costOfRevenue", rev - gp if rev is not None and gp is not None and cogs is None else None, "revenue - gross profit")
    if rev is None and cogs is None and gp is None:
        # z389: no line for sales at all. The operating result plus the operating expenses is what came in: TVA's 14.2 billion;
        # nothing at a company with no sales yet (Net Power, Alto Neuroscience, USBC: the loss IS the expenses)
        oi0 = v(inc, "operatingIncome")
        ox = val_of("costsAndExpenses") if val_of("costsAndExpenses") is not None else v(inc, "operatingExpenses")
        for x in (v(inc, "operatingExpenses"), val_of("costsAndExpenses")):
            if oi0 is not None and x is not None and abs(oi0 + x) <= 0.0005 * abs(x):
                ox = x
        if oi0 is not None and ox is not None and oi0 + ox >= -0.0005 * abs(ox):
            none_yet = abs(oi0 + ox) <= 0.0005 * abs(ox)
            derive(inc, "revenue", 0 if none_yet else oi0 + ox, "no sales: the operating loss equals the operating expenses" if none_yet
                   else "operating income + operating expenses")
            rev = v(inc, "revenue")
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
    tq = _pick(series, "temporaryEquity", end, bucket)
    if tq and tq.get("val") is not None:             # z229: mezzanine equity - between liabilities and equity
        bal["temporaryEquity"] = tq["val"]
        bal["_src"]["temporaryEquity"] = _src(tq)
    else:
        nci_red = [_pick(series, "redeemableNci", end, bucket)]
        if not (nci_red[0] and nci_red[0].get("val") is not None):     # z389: no total: its parts (Brookfield 1,529M + 1,390M)
            nci_red = [_pick(series, "redeemableNci" + x, end, bucket) for x in ("Common", "Preferred", "Other")]
        parts = [x for x in [_pick(series, "tempEquityParent", end, bucket)] + nci_red if x and x.get("val") is not None]
        if parts:
            bal["temporaryEquity"] = sum(x["val"] for x in parts)
            bal["_src"]["temporaryEquity"] = (_src(parts[0]) if len(parts) == 1 else
                                              "derived: " + " + ".join(x.get("c") or "sec" for x in parts))
    if bal.get("totalLiabilities") is None and le and le.get("val") is not None:
        base = (eqt or {}).get("val") if eqt and eqt.get("val") is not None else eq
        if base is not None:
            # z389: less the redeemable shares and interests too (McKesson 2,563M, AES 3,100M stood in both)
            red = bal.get("temporaryEquity") or 0
            derive(bal, "totalLiabilities", le["val"] - base - red, "liabilities and equity - total equity" + (" - temporary equity" if red else ""))
    ta = v(bal, "totalAssets")
    if ta is None and le and le.get("val") is not None:
        derive(bal, "totalAssets", le["val"], "liabilities and equity (= total assets)")
    if le and le.get("val") is not None:              # z229: the filing's own total - the audit checks assets against it
        bal["totalLiabilitiesAndStockholdersEquity"] = le["val"]
        bal["_src"]["totalLiabilitiesAndStockholdersEquity"] = _src(le)
    if ta is None and not le and v(bal, "totalLiabilities") is not None and (eqt or eq is not None):      # z389: neither total tagged (a new shell: 0)
        derive(bal, "totalAssets", bal["totalLiabilities"] + (bal.get("temporaryEquity") or 0) + ((eqt or {}).get("val") if eqt else eq),
               "total liabilities + total equity")
    # z229: a total-equity tag that can't be right - shareholders' equity balances the sheet, the tag misses by > 2 %
    ta, tl, te = v(bal, "totalAssets"), v(bal, "totalLiabilities"), v(bal, "totalEquity")
    tqv = v(bal, "temporaryEquity") or 0
    if None not in (ta, tl, te) and ta > 0:
        target = ta - tl - tqv
        if eq is not None and abs(te - target) > 0.02 * ta and abs(eq - target) <= 0.005 * ta:
            bal["_src"]["totalEquity"] = (f"derived: shareholders' equity - the filing's {bal['_src'].get('totalEquity') or 'total-equity tag'} "
                                          f"({te:,.0f}) doesn't balance the sheet")
            bal["totalEquity"] = eq
        else:                                        # z389: "total equity" that leaves out the other owners' part beside it (CrossAmerica)
            nv = val_of("nci")
            if nv and abs(te - target) > 0.005 * ta and abs(te + nv - target) <= 0.0005 * ta:
                bal["_src"]["totalEquity"] = f"derived: {bal['_src'].get('totalEquity') or 'total equity'} + the noncontrolling interest beside it"
                bal["totalEquity"] = te + nv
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
    for k in ("cashflow", "cashflowQuarterly"):       # z389: cash at the end alone is no cash flow statement (Ellington Credit's three-month 10-K)
        doc[k] = [r for r in doc[k] if has({a: b for a, b in r.items() if a != "cashAtEndOfPeriod"})]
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


BANK_SUM = "derived: net interest income + noninterest income"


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
            if qk == "incomeQuarterly":
                _q4_revenue(r, fy, prev)
            for f in fields + (("epsdiluted", "eps") if qk == "incomeQuarterly" else ()):
                if r.get(f) is not None or fy.get(f) is None or not all(isinstance(x.get(f), (int, float)) for x in prev):
                    continue
                v = fy[f] - sum(x[f] for x in prev)
                r[f] = round(v, 4) if f in ("epsdiluted", "eps") else v
                r["_src"][f] = ("derived: FY - Q1..Q3 (approximate - share counts differ by quarter)" if f in ("epsdiluted", "eps")
                                else "derived: FY - Q1..Q3")


def _q4_revenue(r, fy, prev):
    """z415: a bank's first three quarters are net interest income + noninterest income, and its fourth was the fees alone (SoFi: 170
    million for 1.03 billion, Northern Trust 1.31 for 2.12): the year less those three. So is a figure that can't be the quarter
    (sec_reports.fourth). What was worked out from the old figure is worked out again."""
    got, three, year = r.get("revenue"), [x.get("revenue") for x in prev], fy.get("revenue")
    bank = all((x.get("_src") or {}).get("revenue") == BANK_SUM for x in prev) and (r.get("_src") or {}).get("revenue") != BANK_SUM
    rest = year - sum(three) if bank and None not in (got, year, *three) and year - sum(three) > got else rep.fourth(year, three, got)
    if rest is None:
        return
    src, how = r["_src"], "derived: FY - Q1..Q3 (the figure on file for the quarter doesn't fit the year)"
    r["revenue"], src["revenue"] = rest, how
    v = lambda k: r.get(k) if isinstance(r.get(k), (int, float)) else None      # noqa: E731
    if str(src.get("grossProfit", "")).startswith("derived: revenue - cost") and v("costOfRevenue") is not None:
        r["grossProfit"] = rest - r["costOfRevenue"]
    elif str(src.get("costOfRevenue", "")).startswith("derived: revenue - gross") and v("grossProfit") is not None:
        r["costOfRevenue"] = rest - r["grossProfit"]
    if str(src.get("operatingExpenses", "")).startswith("derived: gross profit") and None not in (v("grossProfit"), v("operatingIncome")):
        r["operatingExpenses"] = r["grossProfit"] - r["operatingIncome"]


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


TRUST = ("AssetsHeldInTrustNoncurrent", "AssetsHeldInTrust", "AssetsHeldInTrustCurrent")      # a SPAC: the money its redeemable shares can claim


def _held(cf, names, since):
    """The company's facts give any of these a figure on or after `since`."""
    us = ((cf or {}).get("facts") or {}).get("us-gaap") or {}
    return any(v.get("val") and (v.get("end") or "") >= since for n in names for vals in ((us.get(n) or {}).get("units") or {}).values() for v in vals)


OTHER_OWNERS = ("NetIncomeLossAttributableToNoncontrollingInterest", "ComprehensiveIncomeNetOfTaxAttributableToNoncontrollingInterest", "MinorityInterest",
                "PaymentsToMinorityShareholders", "MinorityInterestDecreaseFromDistributionsToNoncontrollingInterestHolders",
                "RedeemableNoncontrollingInterestEquityPreferredCarryingAmount", "RedeemableNoncontrollingInterestEquityCommonCarryingAmount")


def from_filings(doc, cf, F, old=None, ask=()):
    """z389: what company facts drop because the filing gives it by class or by owner, or under a name of its own, looked up in
    the filing itself (`F`, at most three filings a company; what a former build found or didn't find for the same sheet is
    kept, `old`; `ask` = lines the last audit found more than 5 % from Yahoo's, looked up too):
      redeemable shares  a sheet that doesn't add up, or a SPAC's: the filing's figures that make up the gap (sec_reports.between)
      shareholders' equity  where only total equity is tagged and there are other owners (Southern Company, Brookfield)
      a line with a name of the company's own  (sec_reports.OWN_NAMES), in the newest periods
    Nothing is worked out from the gap: with no figures that add up to it, the sheet stays as it is and the audit raises it."""
    seen = {}
    redeemable(doc, cf, F, old, seen, ask)
    owners(doc, cf, F, old, seen)
    own_lines(doc, F, old, seen)
    if seen:
        doc["looked"] = seen
    return doc


def _was(old, *keys):
    return {r.get("date"): r for k in keys for r in (old or {}).get(k) or []}


def redeemable(doc, cf, F, old=None, seen=None, ask=()):
    was, looked, seen = _was(old, "balance", "balanceQuarterly"), dict((old or {}).get("looked") or {}), {} if seen is None else seen
    done, us = {}, ((cf or {}).get("facts") or {}).get("us-gaap") or {}
    held = any(v.get("val") for c in TRUST for vals in ((us.get(c) or {}).get("units") or {}).values() for v in vals)
    # liabilities worked out as "what isn't equity" hold any class of redeemable shares only the filing names (NGL's class D)
    mixed = "totalLiabilities" in ask or any(str((b.get("_src") or {}).get("temporaryEquity") or "").startswith("the filing") for b in was.values())
    for bucket in ("balanceQuarterly", "balance"):
        for r in doc.get(bucket) or []:
            g = lambda k: r.get(k) if isinstance(r.get(k), (int, float)) else None      # noqa: E731, B023
            at, ta, tl, te, tq = r.get("date"), g("totalAssets"), g("totalLiabilities"), g("totalEquity"), g("temporaryEquity") or 0
            te = te if te is not None else g("totalStockholdersEquity")
            if None in (ta, tl, te) or ta <= 0:
                continue
            derived = str(r["_src"].get("totalLiabilities") or "").startswith("derived: liabilities and equity")
            gap = ta - tl - te
            inside = derived and (held and not tq or mixed)                    # the liabilities may hold the shares: take them out
            if abs(gap - tq) <= 0.001 * ta and not inside:
                continue
            hit = done.get(at)
            if inside:
                gap = None
            if hit is None:
                hit = rep.between(gap, rep.fact_rows(cf, at), at) if gap else None
            b = was.get(at) or {}
            if hit is None and str((b.get("_src") or {}).get("temporaryEquity") or "").startswith("the filing") and b.get("totalAssets") == ta:
                hit = (b["temporaryEquity"], b["_src"]["temporaryEquity"][len("the filing: "):])
            if hit is None and looked.get(at) == ta:
                seen[at] = ta
            elif hit is None and (gap is None or gap > 0.005 * ta):
                for rows in F.rows(at):
                    seen[at] = ta
                    if gap:
                        hit = rep.between(gap, rows, at)
                    else:                                                      # every class of them, one figure each, that leaves room for the current liabilities
                        c = {}
                        for x, n, u, s, e, v, d in rows:
                            if x == "us-gaap" and not s and e == at and v and v > 0 and v != tq and len(d) <= 1 and not set(d) - rep.CLASS_AXES \
                                    and "ConsolidatedEntitiesAxis" not in d and "LegalEntityAxis" not in d and rep.MEZZANINE.match(n):
                                c.setdefault(v, n + (f" ({next(iter(d.values()))})" if d else ""))
                        room, hit = tl - (g("totalCurrentLiabilities") or 0) + 1, None
                        if held:                                               # a SPAC has one class of them, sometimes under two names
                            c = {v: c[v] for v in sorted((v for v in c if v <= room), reverse=True)[:1]}
                        if c and sum(c) <= room:
                            hit = (tq + sum(c), " + ".join(([str(r["_src"].get("temporaryEquity"))] if tq else []) + [c[v] for v in sorted(c, reverse=True)]))
                    if hit:
                        break
            if not hit:
                continue
            seen.pop(at, None)
            done[at] = hit
            r["temporaryEquity"], r["_src"]["temporaryEquity"] = hit[0], "the filing: " + hit[1]
            if gap is None:
                r["totalLiabilities"] = tl - (hit[0] - tq)
                r["_src"]["totalLiabilities"] += "" if tq else " - temporary equity"
                if g("totalCurrentLiabilities") is not None and str(r["_src"].get("totalNonCurrentLiabilities") or "").startswith("derived"):
                    r["totalNonCurrentLiabilities"] = r["totalLiabilities"] - r["totalCurrentLiabilities"]


def owners(doc, cf, F, old=None, seen=None):
    """Shareholders' equity apart from the other owners' part, for the newest sheets that tag only the total of both."""
    was, looked, done, seen = _was(old, "balance", "balanceQuarterly"), dict((old or {}).get("looked") or {}), {}, {} if seen is None else seen
    for bucket in ("balanceQuarterly", "balance"):
        for r in (doc.get(bucket) or [])[:3 if bucket == "balanceQuarterly" else 1]:
            at, te = r.get("date"), r.get("totalEquity")
            if not te or not str(r["_src"].get("totalStockholdersEquity") or "").startswith("derived: total equity (the filing reports no noncontrolling"):
                continue
            if not _held(cf, OTHER_OWNERS, f"{int(at[:4]) - 1}{at[4:]}"):
                continue
            b, hit = was.get(at) or {}, done.get(at)
            if hit is None and str((b.get("_src") or {}).get("totalStockholdersEquity") or "").startswith("the filing") and b.get("totalEquity") == te:
                hit = (b["totalStockholdersEquity"], b["_src"]["totalStockholdersEquity"][len("the filing: "):])
            if hit is None and looked.get("owners " + at) == te:
                seen["owners " + at] = te
            elif hit is None:
                for rows in F.rows(at):
                    seen["owners " + at] = te
                    hit = rep.parents(rows, at, te)
                    if hit:
                        break
            if hit:
                seen.pop("owners " + at, None)
                done[at] = hit
                r["totalStockholdersEquity"], r["_src"]["totalStockholdersEquity"] = hit[0], "the filing: " + hit[1]
                r["minorityInterest"], r["_src"]["minorityInterest"] = te - hit[0], "derived: total equity - shareholders' equity"


def own_lines(doc, F, old=None, seen=None):
    """A core line of the newest periods that the filing tags only under a name of the company's own."""
    looked, seen = dict((old or {}).get("looked") or {}), {} if seen is None else seen
    for bucket, fields, days in (("incomeQuarterly", ("revenue",), (80, 100)), ("income", ("revenue",), (330, 400)),
                                 ("balanceQuarterly", ("totalLiabilities", "totalEquity", "totalStockholdersEquity"), None),
                                 ("balance", ("totalLiabilities", "totalEquity", "totalStockholdersEquity"), None)):
        was, core = _was(old, bucket), "revenue" if days else "totalLiabilities"
        for r in (doc.get(bucket) or [])[:2]:
            at = r.get("date")
            if all(r.get(f) is not None for f in fields if f != "totalEquity") or r.get("netIncome" if days else "totalAssets") is None:
                continue
            key, mark, got = f"own {core} {at}", r.get("netIncome" if days else "totalAssets"), {}
            b = was.get(at) or {}
            for f in fields:
                if str((b.get("_src") or {}).get(f) or "").startswith("the filing's own name") and b.get("netIncome" if days else "totalAssets") == mark:
                    got[f] = (b[f], b["_src"][f].split(": ", 1)[1])
            if not got and looked.get(key) == mark:
                seen[key] = mark
            elif not got:
                for rows in F.rows(at):
                    seen[key] = mark
                    got = {f: h for f in fields for h in [rep.own_name(rows, f, at, days)] if h}
                    if got:
                        break
            if not days and got:                                              # a sheet's own totals count only where it adds up with them
                L, E = (got.get(f, (r.get(f),))[0] for f in ("totalLiabilities", "totalEquity"))
                off = mark - L - E if None not in (L, E) else None
                if off is None or min(abs(off), abs(off - (r.get("temporaryEquity") or 0))) > 0.002 * mark:
                    continue
                if abs(off) <= 0.002 * mark and r.get("temporaryEquity"):      # the sheet adds up without it: a figure from a note (Aimco)
                    r.pop("temporaryEquity")
                    r["_src"].pop("temporaryEquity", None)
            for f, (v, n) in got.items():
                seen.pop(key, None)
                if r.get(f) is None:
                    r[f], r["_src"][f] = v, f"the filing's own name: {n}"


def lost(old, new, named=()):
    """z389: the statements on file show a period from a report read past company facts (`plus`), and a new build doesn't: the
    SEC's facts still leave the report out (`named` = the reports they hold) and this run couldn't read it. -> True: keep them."""
    dates = lambda d: {r.get("date") for k in ("incomeQuarterly", "balanceQuarterly", "income", "balance") for r in (d or {}).get(k) or []}      # noqa: E731
    gone = set((old or {}).get("plus") or []) - set((new or {}).get("plus") or []) - set(named or ())
    a, b = dates(old), dates(new)
    return bool(gone) and bool(a - b) and max(a) >= max(b or {""})


def build(cf, fye=None, ticker=None, facts_from=None, cik=None, fetch=None, old=None, ask=()):
    """The whole step from a companyfacts JSON. facts_from = pipeline/fetch_sec.py's (passed in: no import cycle).
    z221: in the company's own taxonomy and currency (detect_basis).
    z389: cik + fetch (bytes of a sec.gov address): a sheet that doesn't add up is looked up in its own filing; old = the
    statements on file; ask = the lines the last audit found more than 5 % from Yahoo's."""
    tax, unit = detect_basis(cf)
    F = rep.Filings(cf, cik, fetch)
    gross = (old or {}).get("gross") or (rep.gross_revenue(cf, F) if "revenue" in ask and tax == "us-gaap" else None)
    if gross:                                         # z389: its "Revenues" counts sales between its own segments
        cf = rep.net_revenue(cf)
    concepts = CONCEPTS if tax == "us-gaap" else IFRS_CONCEPTS
    series = facts_from(cf, concepts, FLOW, INSTANT, KEEP, with_concept=True, taxonomy=tax, unit=unit)
    if not series.get("revenue") and not series.get("assets") and not series.get("netIncome"):
        return None
    doc = assemble(series, fye, ticker)
    if tax == "us-gaap":
        from_filings(doc, cf, F, old, ask)
    if gross:
        doc["gross"] = gross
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
