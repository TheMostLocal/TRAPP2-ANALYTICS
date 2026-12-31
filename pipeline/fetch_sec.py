#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fetch_sec.py
#  z197 - facts queue: Business Web names first; unreadable companies (ETFs: no XBRL facts) stamped so they stop
#         jumping the queue every run.
#  z198 - five money-structure items (RPO / backlog, purchase obligations, equity-method, listed and private equity
#         stakes); FACTS_VERSION 3 re-reads every company over ~a week, Business Web names first.
#  z204 - FUNDAMENTALS BY THE FORMULA (owner 11-21: "rely on the formulas"): FACTS_VERSION 4 - the inputs every
#         multiple needs, as filed: D&A (EBITDA = operating income + D&A), gross profit, interest expense, dividends
#         declared per share (dividend yield by the formula), net revenue for banks, and the whole of debt and cash -
#         current maturities, short-term borrowings / commercial paper, short-term investments, operating and finance
#         lease liabilities, preferred stock (P/B on common equity). Revenue now takes "Revenues" (the total) before the contract-revenue names: a REIT's,
#         insurer's or lender's RevenueFromContractWithCustomer... is one component of its revenue (REXR 0.2 M vs
#         ~1 B, CPT, OSCR on 11-21), and the merge picked it first. New items keep a short history (a TTM needs a
#         fiscal year + 3 quarters + the 3 a year earlier). pipeline/fundamentals.py reads them.
#  z199 - WHO OWNS 5 %+ OF EVERY COMPANY, from the filings: Schedule 13D / 13G (structured XML since Dec 2024) filed
#         about each company - each reporting person's name, CIK (13D), percent of the class, shares, type (IA / CO /
#         IN …), the 13G rule (13d-1(b) institution / (c) passive / (d) pre-IPO), the event date, and a 13D's stated
#         purpose (activists say what they want) -> holders. A company's own submissions also list the schedules IT
#         filed about others -> stakes (NVIDIA's 7 % of CoreWeave). Each filing read once (s13Seen), even when two docs
#         list it; the unread queue lives in each doc (s13Pend) and drains run after run - Business Web names first, then
#         every company's newest before anyone's second. Mass filers' own portfolio filings (asset managers, banks) are
#         skipped. Plus the company's SEC profile from the same submissions read: SIC industry, state, fiscal year end,
#         former names. A self-test gates it (tests/test_sec.py; a failure sets SEC_SCHED13_DOCS=0 for that run).
#         CORPORATE 13F: a company that files 13F-HR as a manager (NVIDIA, Alphabet, Amazon, Berkshire) - its newest
#         quarter's information table, read once per filing (cover first: an institution-size table, > 300 entries, is
#         recorded as skipped), holdings per CUSIP (value, shares, class; options apart) -> doc.f13. CUSIP <-> ticker from
#         the schedules -> data/sec/cusips.json (13F holdings, ours and TRAPP2-1's, are keyed by CUSIP).
#
#  z158 - SEC EDGAR, official and free:
#    events   - 8-K filings (last 180 days) with their item numbers in words, and red flags:
#               1.03 bankruptcy, 4.02 non-reliance on past financials, 3.01 delisting notice, 4.01 auditor
#               change, 2.04 debt acceleration, 2.06 impairment; caution: 5.02 officer / director change,
#               2.05 restructuring, 1.05 cybersecurity incident
#    insiders - Form 4 (last 90 days), each filing's XML read once: open-market buys (P) and sales (S) by
#               officers, directors and 10 % holders; net value, distinct buyers / sellers, cluster buying
#    facts    - XBRL company facts AS FILED: revenue, net income, diluted EPS, operating income, operating
#               cash flow, capex, cash, long-term debt, equity, diluted shares - annual (10-K) and quarterly
#  z187 - facts are CURRENT: every alternative name of a line item is read and merged by period (Apple's revenue was
#               "Revenues" to 2018 and RevenueFromContractWithCustomer... since - the table showed FY2015-2018 as the
#               latest years; UNH / V / QCOM equity stopped years ago the same way), the quarters a 10-Q only reports
#               year-to-date (cash flow, every Q4) are derived from the YTD figures, and each flow item carries its
#               trailing-12-month total (ttm) and each balance item its latest value. Companies filed before z187 refresh first.
#  z219 - MORE THAN THE 10-K (pipeline/sec_more.py; owner 12-17): Form 144 notices of planned insider sales; 8-K
#         Item 5.02 READ (who left, who was appointed / elected / reinstated, as what, effective when) - the main source
#         for leadership changes; the newest 10-Q / 10-K's own XBRL instance (segment / product / region revenue,
#         customer concentration, buybacks, 10b5-1 plans, subsequent events); Form 4 adds the owner's CIK, shares held
#         after, the 10b5-1 box and option / RSU rows. Per company -> doc.form144, doc.k502 (+ k502Review: 5.02s with no
#         change recognised, never guessed), doc.periodic, doc.leadership (the timeline: who holds what, since when,
#         from which filing); across companies -> data/sec/people.json; pipeline/sec_leadership_sync.py -> Supabase
#         (leadership_people / leadership_roles / leadership_events / insider_sales_144 / sec_filing_digest).
#  z277 - the 5.02's pay sentences too (sec_more.pay_502 -> doc.k502Pay, each filing once - doc.k502PaySeen): a
#         clawback, a recovery not made, a pay cut, awards given up, retention money, and the conduct a compensation-only
#         5.02(e) gives as the reason (NVIDIA 12-09-2026). The 5.02s read before z277 are read again for them, the last
#         24 months, SEC_K502_PAY_DOCS a run (300) - compensation-only filings first, then departures.
#  z285 - the board, from the newest proxy (DEF 14A, within ~18 months; sec_more.proxy_board -> doc.proxy): how many
#         directors the board calls independent, a 'controlled company' (the exchange's governance exemptions), the
#         CEO also Chair or not, and a lead independent director - each sentence kept as the reason. Each filing read
#         once (doc.proxyAcc), again when the reader's version moves (sm.PROXY_VER); SEC_PROXY_DOCS a run (250). A
#         special meeting's proxy (a merger, a plan) says nothing of the board: then the one before it is read.
#  z288 - the newest 10-K's text (within ~15 months; sec_more.customers_10k / business_profile -> doc.k10): the customers
#         it names with their share of revenue (or of receivables / purchases / backlog) as filed - the XBRL concentration
#         members are anonymised ('Customer A'), the names are in the wording - groups of unnamed ones ('our ten largest
#         customers: 38 %'), the U.S. government as a customer, and Item 1's opening (what the company says it is). Each
#         filing read once (doc.k10Acc), again when the reader's version moves (sm.K10_VER); SEC_K10_DOCS a run (120).
#         pipeline/web_build.py maps the names to tickers ('supplies' edges, confidence 'filing').
#  z289 - SEGMENTS (#21 Business Web continued): the 10-Q / 10-K read also fetches the filing's label file (<base>_lab.xml,
#         from the instance's schemaRef) - member names become the filing's own words ('iPhone', not 'I Phone'); segment
#         revenue tagged with two dimensions (ASU 2023-07: the segment + 'operating segments') is read; parts sit under
#         their parent. doc.periodic.ver = sm.PERIODIC_VER; the splits on file are read again, SEC_PERIODIC_REREAD a run
#         (60). SEC_PERIODIC_DOCS 80 -> 150 (631 of 2,266 companies had one on 12-23). A run's hot companies go in a fair
#         order - the Business Web's names first, then the one whose reads are oldest (doc.moreAt) - not by ticker, which
#         left late-alphabet companies (NVDA) without a 10-Q read while A-M took each run's budget.
#  z292 - live check #938 (the 12-24 07:05 ET run): the board reader misread some proxies (sec_more's z292 note) -
#         PROXY_VER 2; the proxies read by z285 are read again from their own budget (SEC_PROXY_REREAD, 250) and their
#         companies go first among the rest of a run, so the ~250 on file are read again in a run or two. The 25 10-Q /
#         10-K label files not found (24 filed by Donnelley, 0001193125-: no <base>_lab.xml - its linkbases sit inside the
#         schema, <base>.xsd): the labels are read from the schema then; a report read without labels is read once more
#         (sm.LABELS_V, the z289 re-read budget).
#  z354 - sm.K10_VER 3: the 10-K's customers read again (sec_more, 'the customer sentences read again'), SEC_K10_REREAD
#         (120) a run; every name of config/company_aliases.json counts as a company; a 10-K the SEC didn't serve is
#         asked for on the next runs (three times), and an older read is never lost to a failed one.
#  z293 - live checks #944 / #947 (the 12-24 runs): sm.K10_VER 2 - the 10-K customer reader asks for evidence (sec_more's
#         z293 note); the 10-Ks read by z288 are read again from their own budget (SEC_K10_REREAD, 120) and their
#         companies go first among a run's rest with the older proxies; customers_10k gets the books' names and tickers
#         (known). NVDA had no 10-Q / 10-K / proxy read: the Business Web's names went first only among the companies with
#         filings in the day's feeds - now a web name with none of those reads goes first among the rest too.
#  z220 - THE STATEMENTS AS FILED (pipeline/sec_statements.py; owner 12-17 "I really need the financials to load, all of
#         them"): every facts read also builds the full income statement, balance sheet and cash flow - annual and
#         quarterly, in the app's field names, each number's concept or formula kept - -> data/fin/<T>.json (written
#         only when it changed). FACTS_VERSION 5 re-reads every company once (400 a run, ~6 runs); after that a company
#         whose newest 10-Q / 10-K is newer than its facts is read in the same run its filing is seen.
#  z354 - REPORTS AND LINES THAT WERE MISSING: a 10-Q / 10-K the SEC's company facts don't have is read from its own XBRL
#         (complete_facts); a quarter in no filing comes from the year-to-date figures (solve_quarters, "ytd"); a balance-
#         sheet line that changed its name is followed (followed, "like"); operating and finance leases also by their two
#         parts. pipeline/fundamentals.py proves a newer balance sheet at Yahoo's own date before anything uses it.
#  Timely: EDGAR's "current filings" feed is read each run and any company with a new 8-K or Form 4 is
#  refreshed first; the rest rotate (oldest first). SEC asks for <= 10 requests / s and a contact in the
#  User-Agent (SEC_USER_AGENT).
#    -> data/sec/<T>.json, data/sec/index.json
# ============================================================
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import person_names  # noqa: E402  (z394)
import sec_more as sm  # noqa: E402  (z219)
try:
    import company_changes as cch  # noqa: E402  (z372: the deal forms, 25 / 15 / 13E3 / tender / merger proxy)
except Exception:                  # noqa: BLE001 - this job runs without it
    cch = None
import sec_reports as rep  # noqa: E402  (z389)
import sec_statements as sst  # noqa: E402  (z220)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sec"
UA = (os.environ.get("SEC_USER_AGENT") or "").strip()
PER_RUN = int(os.environ.get("SEC_COMPANIES_PER_RUN", "400"))
FORM4_DOCS = int(os.environ.get("SEC_FORM4_DOCS", "700"))
FACTS_PER_RUN = int(os.environ.get("SEC_FACTS_PER_RUN", "400"))   # z204: 150 -> 250; z220: 400 - the v5 re-read in ~6 runs
SCHED13_DOCS = int(os.environ.get("SEC_SCHED13_DOCS", "600"))          # z199: 13D / 13G XML reads per run
SCHED13_DAYS = 500                                                      # filings older than this aren't read
SCHED13_PER_CO = 40                                                     # unread filings kept queued per company (s13Pend)
SCHED13_FORMS = {"SCHEDULE 13D", "SCHEDULE 13D/A", "SCHEDULE 13G", "SCHEDULE 13G/A"}
SCHED13_MASS = 60                    # a company that files more of its own than this is an institution reporting its portfolio
SCHED13_ROWS = 15                    # holders / stakes kept per company (the card shows 15)
SCHED13_KEEP = 40                    # filings kept per company and side (s13 / s13out), newest
CUSIP_TAGS = ("issuerCusip", "issuerCUSIP", "issuerCusipNumber")      # z348: since EDGAR Release 26.1 (2026-03-16) a schedule lists
SCHED13_LIST_FROM = "2026-03-16"     # up to 20 CUSIPs (<issuerCusips><issuerCusipNumber>); every filing after that day was read without one
HOLDERS_V = 2                        # z348: holders / stakes by holder and class (current13) - a doc on an older version is rebuilt once
F13_DOCS = int(os.environ.get("SEC_F13_DOCS", "60"))                   # z199: corporate 13F reads per run (3 requests each)
F13_MAX_ROWS = 300                   # a longer information table is an institution's client portfolio - not read
F13_KEEP = 120                       # holdings kept per filer (largest by value)
F144_DOCS = int(os.environ.get("SEC_F144_DOCS", "500"))                # z219: Form 144 notices read per run
F144_DAYS = 365
K502_DOCS = int(os.environ.get("SEC_K502_DOCS", "400"))                # z219: 8-K Item 5.02 documents read per run - z348: the new ones only
# z348 (Claude Duet's data check, STATUS §1r entry 153): 193 of the 634 leadership 8-Ks filed since Oct 1 had been read. One
# budget served both the day's filings and three years of history, company by company, so a few long histories used it up
# and a CEO change filed last week waited. A filing's first K502_NEW_DAYS days have their own budget; history gets the other.
K502_OLD_DOCS = int(os.environ.get("SEC_K502_OLD_DOCS", "150")) if K502_DOCS else 0
K502_NEW_DAYS = 120
K502_DAYS = 1100                     # ~3 years of leadership history from the 8-Ks (the submissions' recent window)
K502_PAY_DOCS = int(os.environ.get("SEC_K502_PAY_DOCS", "600"))        # z277: 5.02s read by an older reader, read again (z348: 300 -> 600, ~3 min a run)
K502_PAY_DAYS = 730                  # z277: ... the last 24 months of them (what the management score reads)
PERIODIC_DOCS = int(os.environ.get("SEC_PERIODIC_DOCS", "150"))        # z219: 10-Q / 10-K XBRL instances read per run (z289: 80 -> 150)
PERIODIC_REREAD = int(os.environ.get("SEC_PERIODIC_REREAD", "60"))     # z289: the same filing read again for its labels / segments
PROXY_DOCS = int(os.environ.get("SEC_PROXY_DOCS", "250"))             # z285: proxies (DEF 14A) read per run - the board
PROXY_REREAD = int(os.environ.get("SEC_PROXY_REREAD", "250"))         # z292: proxies read by an older board reader, read again
K301_DOCS = int(os.environ.get("SEC_K301_DOCS", "120"))               # z348: 8-K Item 3.01s read per run (about 80 in 180 days)
K10_DOCS = int(os.environ.get("SEC_K10_DOCS", "120"))                 # z288: 10-K documents read per run - customers, Item 1
K10_REREAD = int(os.environ.get("SEC_K10_REREAD", "120"))             # z293: 10-Ks read by an older customer reader, read again

ITEMS = {"1.01": "material agreement", "1.02": "agreement terminated", "1.03": "bankruptcy / receivership", "1.04": "mine safety",
         "1.05": "cybersecurity incident", "2.01": "acquisition / disposition completed", "2.02": "results of operations",
         "2.03": "new debt obligation", "2.04": "debt acceleration", "2.05": "restructuring / exit costs", "2.06": "material impairment",
         "3.01": "delisting notice", "3.02": "unregistered equity sale", "3.03": "holders' rights modified", "4.01": "auditor change",
         "4.02": "non-reliance on past financials", "5.01": "change in control", "5.02": "officer / director change",
         "5.03": "bylaws amended", "5.07": "shareholder vote", "7.01": "Reg FD disclosure", "8.01": "other events", "9.01": "exhibits"}
RED = {"1.03", "4.02", "3.01", "4.01", "2.04", "2.06"}
CAUTION = {"5.02", "2.05", "1.05", "5.01"}
# z354: Oracle's and Deere's long-term debt, NVIDIA's and Zscaler's securities stood under names the list didn't have, so
# their debt read 10.5 (its finance leases) and 0.1 billion, their cash without the investments. The names a line also goes under, after the
# usual ones (a name fills only a date no better one covers; pipeline/fundamentals.py uses the sum only where Yahoo's
# figure for the same date matched it) - and FOLLOW below: a line that stopped is followed to the name that carries on
LTD_ALSO, DC_ALSO, STI_ALSO = sst.LTD_ALSO, sst.DC_ALSO, sst.STI_ALSO                      # one list, both readers
# a total the filing gives only by its parts, on the date both parts are there
PARTS = {"opLease": ("OperatingLeaseLiabilityCurrent", "OperatingLeaseLiabilityNoncurrent"),
         "finLease": ("FinanceLeaseLiabilityCurrent", "FinanceLeaseLiabilityNoncurrent")}
# balance-sheet lines whose name may change: what the new name may hold, and what makes it another figure
FOLLOW = {"longTermDebt": r"Debt|Notes|Loans?Pay|Borrow|Bonds?|Obligations", "debtCurrent": r"Debt|Notes|Loans?Pay|Borrow|Bonds?|Obligations",
          "shortDebt": r"Debt|Notes|Loans?Pay|Borrow|CommercialPaper", "stInvest": r"Securities|Investments"}
NOT_THE_LINE = (r"FairValue|Disclosure|Unamortized|Maturit(?!ySecurities)|Proceeds|Payments|Repay|Gain|Loss(?!Current)|Percent|Rate|Face|Unused|"
                r"Capacity|Pledge|Collateral|Guarant|Parent|Elimin|Policy|Tax|Impair|Receivable|Income|Restricted|Equity(?!Securities)|Lessor|"
                r"Operating|Purchase|Expense|Issued|Weighted|Number|Trading(?!Securities)|Contractual|Undiscounted|DueNext|Remainder")
# z187: every name a company may file the line item under, in priority order - merged by period, so a company that
# switched names (ASC 606 moved most revenue to RevenueFromContractWithCustomer... in 2018) keeps a current series
CONCEPTS = {
    # z204: "Revenues" (the total) first - where a company tags both, the contract-revenue figure is a component
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "RevenuesNetOfInterestExpense", "SalesRevenueGoodsNet", "SalesRevenueServicesNet"],
    "netIncome": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "epsDiluted": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "operatingIncome": ["OperatingIncomeLoss"],
    "operatingCashFlow": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "longTermDebt": ["LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"] + LTD_ALSO,
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "dilutedShares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    # z198 - THE BUSINESS WEB, P1: the money structure behind the relationships (owner 11-19: "how much of a company is
    # tied into another … understood for their profits and their debts"). Non-dimensional us-gaap facts only - the
    # companyfacts API carries no axis members, so customer concentration (ConcentrationRiskPercentage by customer)
    # needs the filing itself (a later build).
    "rpo": ["RevenueRemainingPerformanceObligation"],                       # contracted backlog not yet recognised
    "purchaseObligations": ["PurchaseObligation", "UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount"],
    "equityMethod": ["EquityMethodInvestments"],                            # stakes with significant influence
    "equitySecurities": ["EquitySecuritiesFvNi", "MarketableSecuritiesEquitySecurities"],   # listed stakes at fair value
    "equityPrivate": ["EquitySecuritiesWithoutReadilyDeterminableFairValueAmount"],          # private stakes (measurement alternative)
    # z204 - what the multiples need, as filed (pipeline/fundamentals.py)
    "revenueNet": ["RevenuesNetOfInterestExpense"],                          # a bank's revenue as the market quotes it
    "grossProfit": ["GrossProfit"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization",
           "Depreciation"],                                                  # cash-flow statement: EBITDA = operating income + D&A
    "interestExpense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "dps": ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"],     # USD per share, additive
    "debtCurrent": ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"] + DC_ALSO,
    "shortDebt": ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"],
    "stInvest": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"] + STI_ALSO,
    "opLease": ["OperatingLeaseLiability"],
    "finLease": ["FinanceLeaseLiability"],
    "preferred": ["PreferredStockValue", "PreferredStockValueOutstanding", "PreferredStockIncludingAdditionalPaidInCapital"]}   # P/B on COMMON equity
FLOW_USD = {"revenue", "netIncome", "operatingIncome", "operatingCashFlow", "capex",     # quarters derivable from YTD
            "revenueNet", "grossProfit", "da", "interestExpense", "dps"}
PER_SHARE = {"epsDiluted"}                                                # not additive to the cent, but FY + 9M - 9M is how it's quoted
INSTANT = {"cash", "longTermDebt", "equity", "rpo", "purchaseObligations", "equityMethod", "equitySecurities", "equityPrivate",
           "debtCurrent", "shortDebt", "stInvest", "opLease", "finLease", "preferred"}
SHORT_KEEP = {"rpo", "purchaseObligations", "equityMethod", "equitySecurities", "equityPrivate"}   # z198: latest + a year of trend
KEEP = {k: (4, 4) for k in SHORT_KEEP}                                     # (annual, quarterly) records kept; default (10, 12)
KEEP.update({k: (3, 7) for k in ("revenueNet", "grossProfit", "da", "interestExpense", "dps")})   # z204: FY + 3 quarters + 3 prior
KEEP.update({k: (2, 3) for k in ("debtCurrent", "shortDebt", "stInvest", "opLease", "finLease", "preferred")})  # z204: the latest balance sheet
LEADERSHIP_V = 5           # z394 (5): every name first name first (person_names.py) - a Form 144's was turned round whatever its order
                           # z264: unit heads ("CEO, BDS") are not the company's CEO; 8-K titles read again from their
                           # stored sentences; every file rebuilt once (offline - no SEC call) when its version is older
                           # z348 (4): rows whose name was never one ('Her de', 'Neither Mr') leave the file
                           # z265 (3): one person under two spellings - asked in Review (leadership 'ask'), merged when
                           # answered 'same' (data/sec/same_person/decisions.json, written by pipeline/people_review.py)
SAME_DIR = ROOT / "data" / "sec" / "same_person"   # z265: its own folder - nothing that reads data/sec/*.json takes it for a company
DECIDED_FILE = SAME_DIR / "decisions.json"         # what Review answered (people_review.py writes it from XTRAPP)
ASK_FILE = SAME_DIR / "open.json"                  # the questions still open -> the Market Wrap's Review feed
DEC = {}                                           # z265: DECIDED_FILE, read at the start of main()
NAME_DIR = ROOT / "data" / "sec" / "names"         # z394: which word is the last name - questions, answers, every spelling by company
NAME_DECIDED = NAME_DIR / "decisions.json"
NAME_DEC = {}                                      # z394: NAME_DECIDED, read at the start of main()
SIB = {}                                           # z265: SEC filer (CIK) -> its tickers (GOOG / GOOGL), set in main()
FACTS_VERSION = 5          # z204: +the multiples' inputs, revenue's total first; z220: + the statements (data/fin) -> every company re-reads
FIN_OUT = ROOT / "data" / "fin"                                    # z220: the statements as filed
FIN_ON = os.environ.get("SEC_FIN", "1") != "0"                     # z220: off when the statements self-test fails (sec.yml)


def log(*a):
    print("[sec]", *a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def write(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, separators=(",", ":")))


def get(url, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        b = r.read()
    time.sleep(0.12)
    return b if raw else json.loads(b.decode())


def current_ciks(form):
    """CIKs with a filing of `form` in EDGAR's current-filings feed (the newest ~400)."""
    ciks = set()
    for start in range(0, 400, 100):
        try:
            b = get(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={form}&company=&dateb=&owner=include&start={start}&count=100&output=atom", raw=True).decode("utf-8", "replace")
        except Exception as e:
            log(f"current {form} feed: {e}")
            break
        found = re.findall(r"/edgar/data/(\d+)/", b)
        ciks |= {int(c) for c in found}
        if len(found) < 50:
            break
    return ciks


def events_from(sub, today):
    r = (sub.get("filings") or {}).get("recent") or {}
    rows = zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [], r.get("items") or [], r.get("primaryDocument") or [])
    out = []
    cut = (today - timedelta(days=180)).isoformat()
    for form, fd, acc, items, doc in rows:
        if form not in ("8-K", "8-K/A") or fd < cut:
            continue
        its = [i.strip() for i in str(items or "").split(",") if i.strip()]
        out.append({"date": fd, "form": form, "items": its, "labels": [ITEMS.get(i, i) for i in its],
                    "red": sorted(set(its) & RED), "caution": sorted(set(its) & CAUTION), "acc": acc, "doc": doc})
    return out


LISTING = {"moves": "listing moves", "cured": "back in compliance with a listing rule", "redeemed": "a class of securities leaves the exchange",
           "merger": "listing ends with a completed deal", "other": "a listing notice", "missed": "a listing rule not met"}      # z348: read_301's kinds


def apply_301(doc):
    """z348: what each 8-K 3.01 was found to say (doc.k301, sec_more.read_301) on the event itself: its label, and - when it
    is a move to another exchange, a cure, a redeemed class or a completed deal - no red flag. The bot opens no new long for
    30 days after a red 3.01; Hilton's and GM's moves to Nasdaq were two."""
    got = doc.get("k301") or {}
    for e in doc.get("events") or []:
        x = got.get(e.get("acc"))
        if "3.01" not in (e.get("items") or []) or not x:
            continue
        e["listing"] = {k: x[k] for k in ("kind", "to", "text") if x.get(k)}
        lab = LISTING.get(x["kind"], "a listing notice") + (f" to {x['to']}" if x.get("to") else "")
        e["labels"] = [lab if i == "3.01" else ITEMS.get(i, i) for i in e["items"]]
        e["red"] = sorted((set(e["items"]) & RED) - (set() if x["kind"] == "missed" else {"3.01"}))
    return doc


def read_listing_notices(docs, cik, budget, fetch=None):
    """z348: the 8-K 3.01s of the last 180 days, each read once -> doc.k301. -> number read"""
    fetch = fetch or (lambda u: get(u, raw=True))
    n, got = 0, {}
    todo = sorted(((e.get("date") or "", t, e) for t, d in docs.items() for e in d.get("events") or []
                   if "3.01" in (e.get("items") or []) and e.get("acc") and e.get("doc") and e["acc"] not in (d.get("k301") or {})), key=lambda x: x[:2], reverse=True)
    for _, t, e in todo:
        doc, acc = docs[t], e["acc"]
        if acc not in got:
            if n >= budget:
                continue
            n += 1
            try:
                got[acc] = sm.read_301(sm.html_text(fetch(f"https://www.sec.gov/Archives/edgar/data/{cik.get(t)}/{acc.replace('-', '')}/{str(e['doc']).split('/')[-1]}"))) or {"kind": "other"}
            except Exception as ex:                          # noqa: BLE001 - asked for again on the next runs, three times at most
                log(f"{t}: 8-K 3.01 {acc} {type(ex).__name__}")
                tries = dict(doc.get("k301Tries") or {})
                tries[acc] = tries.get(acc, 0) + 1
                doc["k301Tries"] = tries
                got[acc] = {"kind": "unread"} if tries[acc] >= 3 else None
        if got[acc]:
            keep = {x.get("acc") for x in doc.get("events") or []}
            doc["k301"] = {k: v for k, v in dict(doc.get("k301") or {}, **{acc: got[acc]}).items() if k in keep}
            apply_301(doc)
        write(OUT / f"{t}.json", doc)
    return n


def form4_list(sub, today):
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=90)).isoformat()
    return [(fd, acc, doc) for form, fd, acc, doc in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [], r.get("primaryDocument") or [])
            if form == "4" and fd >= cut]


def sched13_list(sub, today, days=SCHED13_DAYS):
    """z199: the structured Schedule 13D / 13G filings about this company (newest first): [(filed, acc, doc, form)]."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    rows = [(fd, acc, doc, form) for form, fd, acc, doc in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [], r.get("primaryDocument") or [])
            if form in SCHED13_FORMS and fd >= cut]
    return sorted(rows, reverse=True)


def _ln(tag):
    return str(tag).rsplit("}", 1)[-1]


def _xfirst(el, *names):
    for x in el.iter():
        if _ln(x.tag) in names and (x.text or "").strip():
            return x.text.strip()
    return None


def _xnum(v):
    try:
        return float(str(v).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _mdy(v):
    """MM/DD/YYYY (the schedules' format) or YYYY-MM-DD -> YYYY-MM-DD."""
    v = str(v or "").strip()
    try:
        if "/" in v:
            m, d, y = v.split("/")
            return date(int(y), int(m), int(d)).isoformat()
        return date.fromisoformat(v[:10]).isoformat()
    except Exception:
        return None


def parse_sched13(xml_bytes):
    """One Schedule 13D / 13G XML (the two schemas differ: 13G issuerCik / classPercent / reportingPerson-
    BeneficiallyOwnedAggregateNumberOfShares under coverPageHeaderReportingPersonDetails; 13D issuerCIK / percentOfClass /
    aggregateAmountOwned under reportingPersons/reportingPersonInfo, with the person's CIK and Item 4's purpose).
    -> {kind, amendment, issuerCik, issuerName, cusip, event, filerCik, persons: [{name, cik, pct, shares, type}], purpose}"""
    root = ET.fromstring(xml_bytes)
    form = (_xfirst(root, "submissionType") or "").upper()
    kind = "13D" if "13D" in form else "13G"
    persons = []
    for el in root.iter():
        if _ln(el.tag) not in ("coverPageHeaderReportingPersonDetails", "reportingPersonInfo"):
            continue
        name = _xfirst(el, "reportingPersonName")
        if not name:
            continue
        types = [(x.text or "").strip() for x in el.iter() if _ln(x.tag) == "typeOfReportingPerson" and (x.text or "").strip()]
        persons.append({"name": name[:120], "cik": (lambda c: int(c) if c and c.isdigit() else None)(_xfirst(el, "reportingPersonCIK")),
                        "pct": _xnum(_xfirst(el, "classPercent", "percentOfClass")),
                        "shares": _xnum(_xfirst(el, "reportingPersonBeneficiallyOwnedAggregateNumberOfShares", "aggregateAmountOwned")),
                        "type": "/".join(types[:3]) or None})
    head = next((x for x in root.iter() if _ln(x.tag) == "headerData"), None)
    filer = _xfirst(head, "cik") if head is not None else None
    ic = _xfirst(root, "issuerCik", "issuerCIK")
    purpose = _xfirst(root, "transactionPurpose") if kind == "13D" else None
    # 13G: the rule it is filed under - 13d-1(b) a qualified institution holding in the ordinary course (client money),
    # 13d-1(c) a passive investor under 20 %, 13d-1(d) an exempt holder (owned before the company registered: pre-IPO)
    rules = sorted({re.sub(r"(?i)^rule\s*", "", (x.text or "").strip()) for x in root.iter()
                    if _ln(x.tag) == "designateRulePursuantThisScheduleFiled" and (x.text or "").strip()})
    return {"kind": kind, "amendment": form.endswith("/A"), "issuerCik": int(ic) if ic and ic.isdigit() else None,
            "issuerName": _xfirst(root, "issuerName"),
            "cusip": " ".join(dict.fromkeys((x.text or "").strip() for x in root.iter() if _ln(x.tag) in CUSIP_TAGS and (x.text or "").strip())) or None,
            "cls": (_xfirst(root, "securitiesClassTitle", "titleOfClassOfSecurities") or "")[:60] or None,
            "event": _mdy(_xfirst(root, "eventDateRequiresFilingThisStatement", "dateOfEvent")),
            "filerCik": int(filer) if filer and filer.isdigit() else None, "persons": persons,
            "rule": "/".join(rules) or None, "purpose": (purpose or "")[:280] or None}


def compact13(rec, filed=None, acc=None):
    """z199: what we keep of one filing - its lead reporting person (the largest stake in it) and how many filed together."""
    ps = [p for p in rec.get("persons") or [] if p.get("name")]
    if not ps:
        return None
    lead = max(ps, key=lambda p: (p.get("pct") or 0))
    return {"kind": rec.get("kind"), "amend": bool(rec.get("amendment")), "event": rec.get("event"), "filed": filed, "acc": acc,
            "cusip": rec.get("cusip"), "cls": rec.get("cls"),
            "filerCik": rec.get("filerCik"), "name": lead["name"], "cik": lead.get("cik") or rec.get("filerCik"),
            "pct": lead.get("pct"), "shares": lead.get("shares"), "type": lead.get("type"), "n": len(ps), "rule": rec.get("rule"),
            "purpose": rec.get("purpose") if rec.get("kind") == "13D" else None}


def self_filed(acc, cik):
    """The accession number starts with the filer's CIK when it files for itself (not through an agent)."""
    try:
        return int(str(acc).split("-")[0]) == int(cik)
    except (TypeError, ValueError):
        return False


def filed_by_it(sub, cik):
    """z199: the accessions of 13D / 13G filings this company filed about OTHER companies. Two tells: the accession starts
    with its own CIK (filed for itself, not through an agent), or the file number is another subject's - a schedule's
    file number (005-…) belongs to the company it is about, so the one most of its schedules share is its own."""
    r = (sub.get("filings") or {}).get("recent") or {}
    forms, accs, fns = r.get("form") or [], r.get("accessionNumber") or [], r.get("fileNumber") or []
    rows = [(a, (fns[i] if i < len(fns) else "") or "") for i, (f, a) in enumerate(zip(forms, accs)) if f in SCHED13_FORMS]
    counts = {}
    for _, fn in rows:
        if fn.startswith("005-"):
            counts[fn] = counts.get(fn, 0) + 1
    mine = max(counts, key=counts.get) if counts and max(counts.values()) >= 2 else None
    return {a for a, fn in rows if self_filed(a, cik) or (mine and fn.startswith("005-") and fn != mine)}


def queue13(sub, today, cik, seen):
    """z199: this company's unread 13D / 13G filings (about it, or filed by it about others), newest first, capped. A mass
    filer's own filings (an asset manager / bank reporting its clients' portfolio: more than SCHED13_MASS of them) are
    left out - not strategic stakes, and they'd eat the budget. -> ([[filed, acc, doc, form]], mass filer?)"""
    rows = sched13_list(sub, today)
    by_it = filed_by_it(sub, cik)
    own = {r[1] for r in rows if r[1] in by_it}
    mass = len(own) > SCHED13_MASS
    if mass:
        rows = [r for r in rows if r[1] not in own]
    return [[fd, acc, pdoc, form] for fd, acc, pdoc, form in rows if acc not in seen][:SCHED13_PER_CO], mass


def _cusips(v):
    """The 9-character CUSIPs in a filing's CUSIP field (some list two classes, some add spaces or dashes)."""
    v = str(v or "").upper()
    flat = re.sub(r"[\s-]", "", v)
    if len(flat) == 9 and flat.isalnum():
        return [flat]
    return sorted({x for x in re.split(r"[^0-9A-Z]+", v) if len(x) == 9})


def cusip_ok(c):
    """z348: the ninth character is a check digit - a mistyped number (or a broker's own: 'CIB882000') fails it."""
    tot = 0
    for i, ch in enumerate(c[:8]):
        v = int(ch) if ch.isdigit() else ord(ch) - 55
        v *= 1 + i % 2
        tot += v // 10 + v % 10
    return c[8:] == str((10 - tot % 10) % 10)


def _name13(r):
    return re.sub(r"[^A-Z0-9]+", " ", str(r.get("name") or "").upper()).strip()


def _label13(r):
    """The class a schedule's title names: 'Class A Common Stock' -> 'A', 'Series B Preferred' -> 'PB', 'Common Stock' -> ''.
    A SPAC's units ('Units, each consisting of one Class A share …') are read as the shares in them."""
    s = re.sub(r"[^A-Z0-9]+", " ", str(r.get("cls") or "").upper()).strip()
    if s.startswith("UNIT"):
        return ""
    if s.startswith("WARRANT"):
        return "W"
    m = re.search(r"\b(?:CLASS|SERIES) ([A-Z0-9])\b", s)
    return ("P" if "PREFERRED" in s or "PREFERENCE" in s else "") + (m.group(1) if m else "")


def _unit13(r):
    return str(r.get("cls") or "").upper().strip().startswith("UNIT")


def _own_cusips(r):
    return [] if _unit13(r) else [c for c in _cusips(r.get("cusip")) if cusip_ok(c)]


def by_holder(records):
    """z348: one issuer's schedules by who filed: the same filer, the same lead person or the same name is one holder (Embraer's
    stake in Eve was filed once by the parent and once by the subsidiary). -> [[records]]"""
    groups, at = [], {}
    for r in records:
        ks = [k for k in (("f", r.get("filerCik")), ("p", r.get("cik")), ("n", _name13(r))) if k[1]]
        hit = sorted({at[k] for k in ks if k in at})
        g = hit[0] if hit else len(groups)
        if not hit:
            groups.append([])
        groups[g].append(r)
        for o in hit[1:]:                                    # two groups meet in this record
            groups[g] += groups[o]
            groups[o] = []
            at.update({k: g for k, v in at.items() if v == o})
        at.update({k: g for k in ks})
    return [g for g in groups if g]


def class_book(records):
    """z348: the CUSIPs of one issuer's schedules -> {cusip: the live CUSIP of its class, or None: doubtful}. Two things a
    filing's own number can't say:
      - doubtful: one filer alone gave it, it starts with other six characters than the number two or more filers use, and
        that one was still being filed on after it - usually another company's, typed by mistake (Duolingo's 13G of 2025-08
        carries Denali Therapeutics' CUSIP, a Tempus AI one Personalis'), sometimes the ADS (BTI);
      - replaced (a reverse split, a move of the home country): every filing on it is older than every filing on the next one,
        or a holder went from it to the next one between two reports - and nobody filed on both within a month."""
    use = {}
    for g in by_holder([r for r in records or [] if r and r.get("name")]):
        for r in g:
            for c in _own_cusips(r):
                use.setdefault(c, []).append((r.get("filed") or "", id(g), _label13(r)))
    if not use:
        return {}
    filers = {c: {w for _, w, _ in v} for c, v in use.items()}
    first, last = {c: min(v)[0] for c, v in use.items()}, {c: max(v)[0] for c, v in use.items()}
    labels = {c: {x for _, _, x in v} for c, v in use.items()}
    top = max(use, key=lambda c: (len(filers[c]), last[c], c))
    canon = {c: None if (c[:6] != top[:6] and len(filers[c]) == 1 and len(filers[top]) >= 2 and last[top] >= last[c]) else c for c in use}

    def days(c, w):
        return [d for d, x, _ in use[c] if x == w]

    def replaced(c, n):
        if not labels[c] & labels[n]:
            return False                                     # two classes by their titles
        both = filers[c] & filers[n]
        if any((date.fromisoformat(min(days(n, w))) - date.fromisoformat(max(days(c, w)))).days < 30 for w in both):
            return False                                     # one holder filed on both within a month: two classes
        return last[c] < first[n] or (bool(both) and last[c] < last[n])
    live = sorted((c for c in canon if canon[c]), key=lambda c: (first[c], c))
    for i, c in enumerate(live):
        canon[c] = next((n for n in live[i + 1:] if replaced(c, n)), c)
    for c in live:                                           # A -> B -> C: straight to the newest
        while canon[canon[c]] != canon[c]:
            canon[c] = canon[canon[c]]
    return canon


def current13(records, vague=None):
    """z348: one issuer's schedules -> the current ones: each holder's newest filing per share class. The class is the
    CUSIP's (class_book); a filing without one takes it from the holder's own filings under the same class title, then from
    anyone's, then from the only class there is. When none of that settles it (State Street's 'Common Stock' on both of Fox's
    classes), its newest day of such filings stands and the older ones go. Without this every filing since 2026-03-16 (no
    CUSIP read) stood BESIDE the holder's earlier one: 1,234 of 2,059 companies listed a holder twice (Apple: The Vanguard
    Group at 9.47 % and, after it left, at 0 %). An exit (0 %) is a row only when the holder has nothing else on file.
    vague: a list that gets the filings (acc) whose class couldn't be told - recusip13 reads those first."""
    recs = [r for r in records or [] if r and r.get("name")]
    canon = class_book(recs)
    groups = by_holder(recs)
    own, anyone = {}, {}
    for g in groups:
        for r in g:
            for k in {canon.get(c) for c in _own_cusips(r)} - {None}:
                own.setdefault((id(g), _label13(r)), set()).add(k)
                anyone.setdefault(_label13(r), set()).add(k)
    every = {k for k in canon.values() if k}

    def cls_of(g, r):                                        # -> the classes a filing is about, or None: can't be told
        ks = {canon.get(c) for c in _own_cusips(r)} - {None}
        la = _label13(r)
        if ks:
            return ks
        for hit in (own.get((id(g), la)), anyone.get(la)):
            if hit:
                return hit if len(hit) == 1 else None
        if len(every) == 1 and (not la or not any(anyone)):
            return every
        return None if every and not la else {"class " + la}

    out = []
    for g in groups:
        rows = sorted(g, key=lambda r: (r.get("filed") or "", str(r.get("acc") or "")), reverse=True)
        named = {_label13(r) for r in rows} - {""}
        kept = []
        for r in rows:
            c, la, fd = cls_of(g, r), _label13(r), r.get("filed") or ""
            if c is None and vague is not None:
                vague.append(r.get("acc"))

            def same(k):
                kr, kc, kl, kd = k
                if c and kc and c & kc:
                    return True
                if kd == fd:                                 # the same day: one filing sent twice, or two classes
                    return r.get("pct") == kr.get("pct") and r.get("shares") == kr.get("shares") and la == kl
                if la and la == kl:
                    return True
                if la == kl and (c is None or kc is None):
                    return True
                return not every and len(named) == 1 and "" in (la, kl)     # no CUSIP on file: 'Common Stock' is the one class named
            if not any(same(k) for k in kept):
                kept.append((r, c, la, fd))
        if any((k[0].get("pct") or 0) > 0 for k in kept):
            kept = [k for k in kept if (k[0].get("pct") or 0) > 0 or k[0].get("pct") is None]
        for r, c, _, _ in kept:
            k = sorted(c)[0] if c else ""
            out.append(dict(r, cusip=k) if len(c or ()) == 1 and len(k) == 9 else dict(r))
    return out


def new_13d(records, since):
    """z381: the newest Schedule 13D that opened a stake (not an amendment), filed on or after `since`: [filed, who, stake in %, the
    holder's CIK], or None. A 13D is the form of a holder who may push for change; a 13G is passive. The stake is the filing's own -
    under 5 % or the owner of the company included; what counts as an activist is the reader's call (TRAPP2-BOT trader_vance.py)."""
    rows = [r for r in records or [] if r.get("kind") == "13D" and not r.get("amend") and str(r.get("filed") or "") >= since and r.get("pct") is not None]
    if not rows:
        return None
    r = max(rows, key=lambda r: (str(r["filed"]), r["pct"], str(r.get("name") or "")))
    return [str(r["filed"])[:10], str(r.get("name") or "")[:60], r["pct"], r.get("cik")]


def holders_from(records):
    """z199: the current 5 %+ holders from the 13D / 13G filings on file: one row per holder and class (Alphabet's A and C
    shares are filed separately), its latest filing wins (an amendment to below 5 % keeps the holder at its new, lower
    stake - the exit is information too). -> rows by stake. z348: current13 says which filings are current."""
    return sorted(({k: v for k, v in r.items() if k not in ("amend", "filerCik", "cu0", "cuTry") and v is not None} for r in current13(records)),
                  key=lambda x: -(x.get("pct") or 0))[:SCHED13_ROWS]


def stakes_from(records):
    """z199: the 5 %+ stakes this company holds in OTHER companies - the schedules it filed (its own submissions list
    them as well as the ones filed about it): one row per issuer and class, the latest filing wins. -> rows by stake."""
    by = {}
    for r in records or []:
        if r and r.get("issuerCik"):
            by.setdefault(r["issuerCik"], []).append(r)
    return sorted(({k: v for k, v in r.items() if k not in ("amend", "filerCik", "cu0", "cuTry") and v is not None}
                   for rows in by.values() for r in current13(rows)),
                  key=lambda x: -(x.get("pct") or 0))[:SCHED13_ROWS]


def cusip_map(docs, cik):
    """z199: CUSIP <-> ticker from the schedules - every 13D / 13G names its issuer's CIK and CUSIP, so the companies
    with a 5 % holder on file get their CUSIPs for free (what 13F holdings are keyed by; TRAPP2-1's 13F index has CUSIPs
    and no tickers). A CIK with two listed classes (GOOG / GOOGL) maps to both - the class title says which. z348: a doubtful
    number (class_book) goes to 'doubt', to be used only where the holding's own name agrees - Denali's shares counted as
    Duolingo's in the funds; a number that fails its check digit is a typing error and is left out.
    -> {"byCusip": {cusip: ticker | [tickers]}, "byTicker": {ticker: [cusips]}, "classes": {cusip: title}, "doubt": {cusip: ticker | [tickers]}}"""
    by_cik = {}
    for t, c in (cik or {}).items():
        by_cik.setdefault(c, set()).add(t)
    issuer = {}                                              # every schedule about one issuer, from both sides, once
    for t, d in docs.items():
        for side, key in (("s13", None), ("s13out", "issuerCik")):
            for r in d.get(side) or []:
                ts = by_cik.get(r.get(key)) if key else (by_cik.get(cik.get(t)) or {t})
                if ts:
                    issuer.setdefault(frozenset(ts), {})[r.get("acc") or id(r)] = r
    by, cls, doubt = {}, {}, {}
    for ts, recs in issuer.items():
        canon = class_book(recs.values())
        for r in recs.values():
            for cu in _cusips(r.get("cusip")):
                if not cusip_ok(cu):
                    continue
                (doubt if canon.get(cu, cu) is None else by).setdefault(cu, set()).update(ts)
                if r.get("cls"):
                    cls[cu] = r["cls"]
    doubt = {cu: ts for cu, ts in doubt.items() if cu not in by}
    by_t = {}
    for cu, ts in by.items():
        for t in ts:
            by_t.setdefault(t, set()).add(cu)
    one = lambda m: {cu: (sorted(ts)[0] if len(ts) == 1 else sorted(ts)) for cu, ts in sorted(m.items())}      # noqa: E731
    return {"byCusip": one(by), "byTicker": {t: sorted(v) for t, v in sorted(by_t.items())}, "classes": dict(sorted(cls.items())),
            "doubt": one(doubt)}


def profile_from(sub):
    """z199: what the SEC knows about the company itself (the submissions read we already make)."""
    fn = [{"name": f.get("name"), "to": str(f.get("to") or "")[:10]} for f in (sub.get("formerNames") or []) if f.get("name")]
    return {k: v for k, v in {"sic": sub.get("sic") or None, "sicDescription": sub.get("sicDescription") or None,
                              "category": sub.get("category") or None, "fiscalYearEnd": sub.get("fiscalYearEnd") or None,
                              "stateOfIncorporation": sub.get("stateOfIncorporation") or None, "entityType": sub.get("entityType") or None,
                              "exchanges": [x for x in (sub.get("exchanges") or []) if x] or None,
                              "formerNames": fn[:4] or None}.items() if v}


def parse_form4(xml_bytes):
    """[(date, code, shares, price, acquired/disposed, owner, role)] - non-derivative transactions."""
    root = ET.fromstring(xml_bytes)
    owner = (root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName") or "").strip()
    ocik = (root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerCik") or "").strip()
    icik = (root.findtext(".//issuer/issuerCik") or "").strip()                                 # z362: whose shares
    ocks = [int(x.strip()) for x in (e.text or "" for e in root.findall(".//reportingOwner/reportingOwnerId/rptOwnerCik")) if x.strip().isdigit()]
    plan = (root.findtext(".//aff10b5One") or "").strip().lower() in ("1", "true")                 # z219: the 10b5-1 box
    rel = root.find(".//reportingOwner/reportingOwnerRelationship")
    role = []
    if rel is not None:
        if (rel.findtext("isDirector") or "").strip() in ("1", "true"):
            role.append("director")
        if (rel.findtext("isOfficer") or "").strip() in ("1", "true"):
            role.append((rel.findtext("officerTitle") or "officer").strip())
        if (rel.findtext("isTenPercentOwner") or "").strip() in ("1", "true"):
            role.append("10% owner")
    out = []
    for t in root.findall(".//nonDerivativeTable/nonDerivativeTransaction"):
        code = (t.findtext("transactionCoding/transactionCode") or "").strip()
        d = (t.findtext("transactionDate/value") or "").strip()[:10]
        try:
            sh = float(t.findtext("transactionAmounts/transactionShares/value") or 0)
            px = float(t.findtext("transactionAmounts/transactionPricePerShare/value") or 0)
        except ValueError:
            continue
        ad = (t.findtext("transactionAmounts/transactionAcquiredDisposedCode/value") or "").strip()
        r = {"date": d, "code": code, "shares": sh, "price": px, "ad": ad, "owner": owner, "role": ", ".join(role)}
        try:                                                                                    # z219
            after = t.findtext("postTransactionAmounts/sharesOwnedFollowingTransaction/value")
            if after not in (None, ""):
                r["after"] = float(after)
        except ValueError:
            pass
        if ocik.isdigit():
            r["ownerCik"] = int(ocik)
        if icik.isdigit():
            r["issuerCik"] = int(icik)
        if len(ocks) > 1:
            r["ownerCiks"] = ocks
        if plan:
            r["plan"] = True
        if (t.findtext("ownershipNature/directOrIndirectOwnership/value") or "").strip() == "I":
            r["indirect"] = True
        out.append(r)
    for t in root.findall(".//derivativeTable/derivativeTransaction"):                           # z219: options / RSUs
        code = (t.findtext("transactionCoding/transactionCode") or "").strip()
        try:
            sh = float(t.findtext("transactionAmounts/transactionShares/value") or 0)
            px = float(t.findtext("conversionOrExercisePrice/value") or 0)
        except ValueError:
            continue
        r = {"date": (t.findtext("transactionDate/value") or "").strip()[:10], "code": code, "shares": sh, "price": px,
             "ad": (t.findtext("transactionAmounts/transactionAcquiredDisposedCode/value") or "").strip(), "owner": owner,
             "role": ", ".join(role), "deriv": (t.findtext("securityTitle/value") or "").strip()[:40]}
        if ocik.isdigit():
            r["ownerCik"] = int(ocik)
        if icik.isdigit():
            r["issuerCik"] = int(icik)
        if len(ocks) > 1:
            r["ownerCiks"] = ocks
        out.append(r)
    return out


def insider_summary(tx, today):
    cut = (today - timedelta(days=90)).isoformat()
    tx = [t for t in tx if t.get("date", "") >= cut and not t.get("deriv")]
    buys = [t for t in tx if t["code"] == "P"]
    sells = [t for t in tx if t["code"] == "S"]
    bv = sum(t["shares"] * t["price"] for t in buys)
    sv = sum(t["shares"] * t["price"] for t in sells)
    c30 = (today - timedelta(days=30)).isoformat()
    recent_buyers = {t["owner"] for t in buys if t["date"] >= c30}
    return {"buyValue": round(bv), "sellValue": round(sv), "net": round(bv - sv), "buyers": len({t["owner"] for t in buys}),
            "sellers": len({t["owner"] for t in sells}), "cluster": len(recent_buyers) >= 3,
            "ceoCfoBuy": any(re.search(r"\b(CEO|Chief Executive|CFO|Chief Financial)\b", t["role"], re.I) for t in buys)}


# z362: a company's own list of filings also holds the Form 4s it files as an OWNER of another company (Berkshire
# buying another company's shares as its 10 % owner). Those trades are in the other company's stock, never insider
# trades in its own: a filing counts only for its issuer. An issuer is never a reporting owner of its own stock, so a
# row whose owner is the company itself is the other kind too (the rows read before z362 carry no issuer number).
def _name_eq(a, b):
    n = lambda s: re.sub(r"[^a-z0-9]+", "", str(s or "").lower())
    return bool(n(a)) and n(a) == n(b)


def is_own_stock(row, cik, sec_name=None):
    """z362: True when a Form 4 row is a trade in this company's (cik) own shares."""
    ic = row.get("issuerCik")
    if ic:
        return int(ic) == int(cik)
    if row.get("ownerCik") is not None:
        return int(row["ownerCik"]) != int(cik) and int(cik) not in (row.get("ownerCiks") or [])
    return not (sec_name and _name_eq(row.get("owner"), sec_name))         # before z219: no owner number either


def drop_other_issuers(doc, today):
    """z362: take another company's Form 4 rows out of this company's insiders (insiderTx, f4People) and sum again.
    -> how many rows left (0 = nothing changed)."""
    c, nm = doc.get("cik"), doc.get("secName")
    if not c:
        return 0
    tx = doc.get("insiderTx") or []
    keep = [x for x in tx if is_own_stock(x, c, nm)]
    n = len(tx) - len(keep)
    f4p = doc.get("f4People") or {}
    gone = [k for k, v in f4p.items() if isinstance(v, dict) and (v.get("cik") == c or (not v.get("cik") and nm and _name_eq(v.get("name"), nm)))]
    if not n and not gone:
        return 0
    doc["insiderTx"] = keep
    doc["insider"] = insider_summary(keep, today)
    for k in gone:
        f4p.pop(k, None)
    return n + len(gone)


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# z221: a foreign private issuer's annual report (20-F, 40-F) counts as a 10-K; quarters come only from 10-Qs
ANNUAL_FORMS = ("10-K", "20-F", "40-F")
PERIODIC_FORMS = ANNUAL_FORMS + ("10-Q",)


def is_annual(form):
    return (form or "").startswith(ANNUAL_FORMS)


def _concept_points(us, n, unit="USD"):
    """[(start|None, end, val, form, fy, fp, filed)] for one concept, the latest filing's figure per (start, end).
    z221: `unit` = the statements' currency (TWD for TSM's IFRS, CNY for BABA's US GAAP); per-share figures in
    '<unit>/shares'."""
    units = (us.get(n) or {}).get("units") or {}
    vals = units.get(unit) or units.get(unit + "/shares") or units.get("shares") or []
    best = {}
    for v in vals:
        end, start, form = v.get("end"), v.get("start"), v.get("form") or ""
        if not end or v.get("val") is None or not form.startswith(PERIODIC_FORMS):
            continue
        k = (start, end)
        if k not in best or (v.get("filed") or "") >= best[k][6]:
            best[k] = (start, end, v.get("val"), form, v.get("fy"), v.get("fp"), v.get("filed") or "")
    return list(best.values())


def _day_before(d):
    return (date.fromisoformat(d) - timedelta(days=1)).isoformat()


def _vintages(us, n, unit="USD"):
    """z389: {(start, end): [(filed, val)]} - every report's own figure for a period, first to last."""
    units, out = (us.get(n) or {}).get("units") or {}, {}
    for v in units.get(unit) or units.get(unit + "/shares") or units.get("shares") or []:
        if v.get("start") and v.get("end") and v.get("val") is not None and (v.get("form") or "").startswith(PERIODIC_FORMS):
            out.setdefault((v["start"], v["end"]), []).append((v.get("filed") or "", v["val"]))
    return {k: sorted(x) for k, x in out.items()}


def solve_quarters(pts, vintages=None):
    """z354: one concept's quarters from what its filings give - three-month figures and year-to-date ones, both ways:
    Q2 = H1 - Q1, and Q1 = H1 - Q2 where the first quarter's own 10-Q isn't in the SEC's company facts (Molson Coors, NNN,
    Kroger, CAVA, United Rentals, Dow: 16 companies stood at a year-old total for it). pts = [(start, end, value, filed)]
    of 80 to 400 days -> {end: (value, filed, how)} of the quarters no filing gives by themselves (how: None = one
    year-to-date figure less another).
    z389: `vintages` (_vintages): a shorter year-to-date figure restated after the longer one was filed is tried as it stood
    then, too, and the one the quarter fits counts (nearest the average of the quarters before it): S&P Global's nine months
    of 2025, restated in 2026 without the business it spun off, made a fourth quarter of 5.2 billion (3.9 as reported); Occidental's
    10-K was itself already without its chemicals, so there the restated nine months are the right ones."""
    span = {}
    for s, e, v, filed in pts:
        try:
            span[(s, e)] = (_days(s, e), v, filed)
        except (ValueError, TypeError):
            continue
    given = {e for (s, e), (n, _, _) in span.items() if 80 <= n <= 100}
    out = {}
    for start in {s for (s, e), (n, _, _) in span.items() if n > 100}:
        zero = _day_before(start)
        cum = {zero: (0, "")}
        cum.update({e: (v, f) for (s, e), (n, v, f) in span.items() if s == start})
        filed_as = set(cum)
        steps = [(_day_before(s), e, v, f) for (s, e), (n, v, f) in span.items() if 80 <= n <= 100 and s >= start]
        again = True
        while again:
            again = False
            for a, b, v, f in steps:
                if a in cum and b not in cum:
                    cum[b], again = (cum[a][0] + v, max(cum[a][1], f)), True
                elif b in cum and a not in cum and a > zero:
                    cum[a], again = (cum[b][0] - v, max(cum[b][1], f)), True
        ends = sorted(cum)
        for a, b in zip(ends, ends[1:]):
            if 80 <= _days(a, b) <= 100 and b not in given:
                how = None if {a, b} <= filed_as else "FY - Q1..Q3" if _days(start, b) >= 330 else "the year to date less the other quarters"
                less = cum[a][0]
                if how is None and cum[a][1] > cum[b][1]:
                    then = next((v for f, v in reversed((vintages or {}).get((start, a)) or []) if f <= cum[b][1]), less)
                    n = max(1, round(_days(zero, a) / 91.3))
                    less = min((less, then), key=lambda x: abs(cum[b][0] - x - x / n))      # noqa: B023
                out.setdefault(b, (cum[b][0] - less, max(cum[a][1], cum[b][1]), how))
    return out


def year_to_date(pts, fy_end):
    """z354: this year so far and the same months a year earlier, from the newest filing: {start, end, val, prior: {end, val}}
    - what a trailing twelve months needs where a quarter in between is in no filing we can read."""
    after = [p for p in pts if p[0] and fy_end and 0 < _days(fy_end, p[0]) <= 7]
    if not after:
        return None
    s, e, v, filed = max(after, key=lambda p: (p[1], p[3]))
    for s0, e0, v0, _ in sorted(pts, key=lambda p: p[3], reverse=True):
        if s0 and 357 <= _days(s0, s) <= 373 and 357 <= _days(e0, e) <= 373:
            return {"start": s, "end": e, "val": v, "filed": filed, "prior": {"end": e0, "val": v0}}
    return None


def followed(us, key, have, at, unit="USD"):
    """z354: a balance-sheet line that stopped (`have` = {end: value}, none at the newest balance sheet `at`) -> the name
    that carries it on: it holds the old line's own values on every date both have (one at least within its last 400
    days, none that differs) and has the newest date. Two such names that disagree at the newest date: none."""
    old = {e: v for e, v in have.items() if v}
    if not old or not at:
        return None
    last, best = max(old), []
    for n in us:
        if not re.search(FOLLOW[key], n) or re.search(NOT_THE_LINE, n):
            continue
        if key == "stInvest" and re.search(r"Noncurrent|LongTerm", n) or key in ("debtCurrent", "shortDebt") and re.search(r"Noncurrent|LongTerm(?!.*Current)", n):
            continue
        p = {end: (val, form, fy, fp, filed) for start, end, val, form, fy, fp, filed in _concept_points(us, n, unit) if not start}
        now = [e for e in p if abs(_days(e, at)) <= 5]
        both = [e for e in p if e in old]
        if not now or not both or any(abs(p[e][0] - old[e]) > 0.001 * abs(old[e]) for e in both) or min(_days(e, last) for e in both) > 400:
            continue
        best.append((len(both), n, p[now[0]][0], p))
    if not best or len({round(b[2]) for b in best}) > 1:
        return None
    _, n, _, p = max(best, key=lambda b: (b[0], -len(b[1])))
    return n, {e: x for e, x in p.items() if e > last}


def flows(us, names, unit="USD"):
    """z389: {'annual': {end: value}, 'quarterly': {end: value}} of a flow line, the first of `names` a company gives for each;
    'filed': the same shape, the day of the newest report that gives it."""
    out = {"annual": {}, "quarterly": {}, "filed": {"annual": {}, "quarterly": {}}}
    for n in names:
        pts = _concept_points(us, n, unit)
        mine = {"annual": {}, "quarterly": {}}
        for start, end, val, form, fy, fp, filed in pts:
            try:
                days = _days(start, end) if start else 0
            except ValueError:
                continue
            if 330 <= days <= 400 and is_annual(form):
                mine["annual"][end] = (val, filed)
            elif 80 <= days <= 100:
                mine["quarterly"][end] = (val, filed)
        for e, (v, filed, _) in solve_quarters([(p[0], p[1], p[2], p[6]) for p in pts if p[0]], _vintages(us, n, unit)).items():
            mine["quarterly"].setdefault(e, (v, filed))
        for b in mine:
            for e, (v, filed) in mine[b].items():
                if e not in out[b]:
                    out[b][e], out["filed"][b][e] = v, filed
    return out


NCI_NAMES = ["NetIncomeLossAttributableToNoncontrollingInterest", "ProfitLossAttributableToNoncontrollingInterests",
             "ProfitLossFromContinuingOperationsAttributableToNoncontrollingInterests"]      # the last: Femsa
NCI_RED = ["NetIncomeLossAttributableToRedeemableNoncontrollingInterest"]
NCI_HELD = ["MinorityInterest", "MinorityInterestInOperatingPartnerships", "NoncontrollingInterests", "PartnersCapitalAttributableToNoncontrollingInterest",
            "RedeemableNoncontrollingInterestEquityCarryingAmount", "RedeemableNoncontrollingInterestEquityCommonCarryingAmount"]
PARENT = ["NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent"]      # the company's own share, as filed
COMMON = ["NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLossAttributableToOrdinaryEquityHoldersOfParentEntity"]
PREFERRED = ["PreferredStockDividendsAndOtherAdjustments", "PreferredStockDividendsIncomeStatementImpact", "DividendsPreferredStock", "DividendsPreferredStockCash"]
CONTRACT = ["RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax"]


def own_income(p, n, r, c, pref, held, eps):
    """z389: the company's own share of net income where the filing doesn't tag it. p = consolidated, n / r = the noncontrolling
    owners' and the redeemable noncontrolling owners' share, c = what is left for the common shares, pref = preferred dividends,
    held = other owners on the balance sheet, eps = EPS x average shares. -> (value, how, the name it is filed under | None)"""
    less = [p - (n or 0) - (r or 0)] + ([p - n] if n is not None and r else []) if n is not None or r is not None else []
    HOW = "consolidated net income - the noncontrolling owners' share"
    if c is None:
        if not less or eps and abs(p - eps) <= 0.002 * abs(p) < abs(less[0] - eps) * 2:      # Mastercard: its shares earn the whole
            return p, "consolidated net income", "ProfitLoss"
        return less[0], HOW, None
    t = c + (pref or 0)
    if not less and abs(p - c) <= 0.01 * abs(c):                         # Ameren, Eversource: the few million between them are a subsidiary's preferred dividends
        return c, "net income for the common shares", None
    whole = [p] if pref and abs(p - t) <= 0.005 * abs(t) else []
    near = [x for x in less if abs(x - t) <= 0.03 * abs(t)] + whole
    if near:
        v = min(near, key=lambda x: abs(x - t))
        return (v, HOW, None) if v in less else (v, "consolidated net income", "ProfitLoss")
    if pref:                                                # a share of the other owners the filing gives only in parts (Highwoods, Empire State Realty)
        return t, "net income for the common shares + preferred dividends", None
    if less and abs(min(less, key=lambda x: abs(x - c)) - c) > 0.05 * abs(c):
        return min(less, key=lambda x: abs(x - c)), HOW, None
    if not less and not held:
        return p, "consolidated net income (no other owners)", "ProfitLoss"
    return c, "net income for the common shares", None


def _held_any(us, names):
    return any(v.get("val") for n in names for vals in ((us.get(n) or {}).get("units") or {}).values() for v in vals)


def fix_line(us, key, unit, buckets, tag=False):
    """z389: the periods where the first name a filing uses is not the line it stands for, put right from the filing's own
    other figures (`buckets` = {'annual': {end: record}, 'quarterly': ...}, changed in place):
      netIncome   a filing without NetIncomeLoss: own_income() (PNC, Oxy, Invesco stood at what is left after preferred
                  dividends; Hagerty at 149 million, 100 of them other owners')
      cash flow   "continuing operations" only: plus the discontinued ones where the statement's own change in cash proves that
                  the first leaves them out (Dollar Tree, Teleflex, Fidelity National Information Services)
      revenue     a "Revenues" that is one small part of it (Xponential 11.1 of 314.9 million, Autohome), and of two contract
                  figures the one its cost and gross profit come from (Molson Coors: 13.0 billion before excise taxes, 11.1 after)"""
    def put(rec, val, how, c=None):
        rec["val"] = val
        if tag:
            rec["how"], rec["derived"] = how, True
            rec.pop("of", None)
            if c:
                rec["c"] = c
            else:
                rec.pop("c", None)
    F = lambda *names: flows(us, list(names), unit)      # noqa: E731
    if key == "netIncome":
        own, cons = F(*PARENT), F("ProfitLoss")
        if not any(e in cons[b] and e not in own[b] for b, recs in buckets.items() for e in recs):
            return
        com, nci, red, pref = F(*COMMON), F(*NCI_NAMES), F(*NCI_RED), F(*PREFERRED)
        eps, sh = F("EarningsPerShareBasic", "BasicEarningsLossPerShare"), F("WeightedAverageNumberOfSharesOutstandingBasic", "WeightedAverageShares")
        held = {e for n in NCI_HELD for _, e, v, *_ in _concept_points(us, n, unit) if v}
        for b, recs in buckets.items():
            for e, rec in recs.items():
                if e in own[b] or e not in cons[b]:
                    continue
                x = eps[b][e] * sh[b][e] if eps[b].get(e) and sh[b].get(e) else None
                v, how, c = own_income(cons[b][e], nci[b].get(e), red[b].get(e), com[b].get(e), pref[b].get(e), any(abs(_days(h, e)) <= 5 for h in held), x)
                if rec["val"] != v:
                    put(rec, v, how, c)
    elif key in ("ocf", "operatingCashFlow"):
        disc = F("CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations")
        if not disc["annual"] and not disc["quarterly"]:
            return
        total, cont = F("NetCashProvidedByUsedInOperatingActivities"), F("NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")
        I = [F(f"NetCashProvidedByUsedIn{k}Activities{s}") for k in ("Investing", "Financing") for s in ("", "ContinuingOperations")]      # noqa: E741
        D = [F(f"CashProvidedByUsedIn{k}ActivitiesDiscontinuedOperations") for k in ("Investing", "Financing")]
        fx = F("EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
               "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations",
               "EffectOfExchangeRateOnCashAndCashEquivalents")
        moved = [F(n) for n in ("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
                                "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseExcludingExchangeRateEffect",
                                "CashAndCashEquivalentsPeriodIncreaseDecrease")]
        for b, recs in buckets.items():
            for e, rec in recs.items():
                d = disc[b].get(e)
                if e in total[b] or not d or cont[b].get(e) != rec["val"]:
                    continue
                inv, fin = (next((x[b][e] for x in I[i:i + 2] if e in x[b]), None) for i in (0, 2))
                delta = [x[b][e] for x in moved if e in x[b]]
                if inv is None or fin is None or not delta:
                    continue
                rest = [inv + fin + a + c for a in {0, fx[b].get(e, 0)} for c in {0, sum(x[b].get(e, 0) for x in D), D[0][b].get(e, 0), D[1][b].get(e, 0)}]
                proves = lambda v: any(abs(v + r - m) <= max(0.002 * abs(v), 1) for r in rest for m in delta)      # noqa: E731, B023
                if proves(rec["val"] + d) and not proves(rec["val"]):
                    put(rec, rec["val"] + d, "continuing + discontinued operations")
    elif key == "revenue":
        part = {n: F(n) for n in ["Revenues"] + CONTRACT}
        gp, cost = F("GrossProfit"), F("CostOfRevenue", "CostOfGoodsAndServicesSold")
        oi, costs = F("OperatingIncomeLoss"), F("CostsAndExpenses")
        hedged = _held_any(us, ("GainLossOnDerivativeInstrumentsNetPretax", "DerivativeGainLossOnDerivativeNet", "UnrealizedGainLossOnDerivativesAndCommodityContracts",
                                "DerivativeInstrumentsNotDesignatedAsHedgingInstrumentsGainLossNet"))
        for b, recs in buckets.items():
            for e, rec in recs.items():
                now, alt = rec["val"], {n: part[n][b][e] for n in part if part[n][b].get(e)}
                mine = next((n for n, v in alt.items() if v == now), None)
                if not now or not mine or len(set(alt.values())) < 2:
                    continue
                fits = lambda v: any(e in x[b] and e in y[b] and abs(v - x[b][e] - y[b][e]) <= 0.002 * abs(v) for x, y in ((gp, cost), (oi, costs)))      # noqa: E731, B023
                for n, v in alt.items():
                    if n == mine or v == now or part[n]["filed"][b].get(e, "") < part[mine]["filed"][b].get(e, ""):
                        continue                              # an older report's figure, before a restatement (Array Digital)
                    if mine in CONTRACT and n in CONTRACT and fits(v) and not fits(now):
                        put(rec, v, "the figure its costs and profit come from", n)
                        break
                    if v >= 5 * now > 0 and not fits(now) and (fits(v) or not hedged):      # California Resources: 119 is the total, a hedging loss in it
                        put(rec, v, 'the filing\'s "Revenues" is one part of it', n)
                        break


def facts_from(cf, concepts=None, flow=None, instant=None, keep=None, with_concept=False, taxonomy="us-gaap", unit="USD"):
    """Compact as-filed series per line item: annual (10-K, ~1-year periods) and quarterly (~3-month). z187: all the
    item's concept names merged by period (priority order breaks ties), quarters a 10-Q reports only year-to-date
    derived from the YTD figures (Q2 = H1 - Q1, Q3 = 9M - H1, Q4 = FY - 9M; marked derived), plus ttm / latest.
    z220: concepts / flow / instant / keep default to the facts set; pipeline/sec_statements.py passes its own (the
    full statements); with_concept=True tags each record with the concept it came from ("c").
    z221: taxonomy ('us-gaap' / 'ifrs-full') and unit (the currency) - the statements read a foreign filer's own; the
    facts stay us-gaap in USD. A 20-F / 40-F is an annual report like a 10-K.
    z354: quarters solved per concept both ways (solve_quarters), a total given by its two parts (PARTS), a balance-sheet
    line followed to its new name (followed; "like" = the old one), and "ytd" where a quarter is in no filing we can read."""
    concepts = CONCEPTS if concepts is None else concepts
    FLOW_USD = globals()["FLOW_USD"] if flow is None else flow           # noqa: N806 - the module names, shadowed
    INSTANT = globals()["INSTANT"] if instant is None else instant       # noqa: N806
    KEEP = globals()["KEEP"] if keep is None else keep                   # noqa: N806
    us = ((cf or {}).get("facts") or {}).get(taxonomy) or {}
    at = max((p[1] for n in ("Assets", "StockholdersEquity", "LiabilitiesAndStockholdersEquity", "CashAndCashEquivalentsAtCarryingValue")
              for p in _concept_points(us, n, unit) if not p[0]), default=None)      # z354: the newest balance sheet
    out = {}
    for key, names in concepts.items():
        ann, qtr, ytd, used = {}, {}, {}, {}
        solved, dated, like = {}, [], None
        for rank, n in enumerate(names):
            pts = _concept_points(us, n, unit)
            if key in FLOW_USD:
                for e, vf in solve_quarters([(p[0], p[1], p[2], p[6]) for p in pts if p[0]], _vintages(us, n, unit)).items():
                    if e not in solved or not solved[e][0] and vf[0]:
                        solved[e] = (*vf, n)
            if key in FLOW_USD or key in PER_SHARE:
                dated += [[p[0], p[1], p[2], p[6]] for p in pts if p[0] and p[3].startswith("10-Q")] if not dated else []
            for start, end, val, form, fy, fp, filed in pts:
                rec = {"end": end, "val": val, "fy": fy, "fp": fp, "form": form, "filed": filed}
                if with_concept:
                    rec["c"] = n
                if start:
                    try:
                        days = _days(start, end)
                    except ValueError:
                        continue
                    if 330 <= days <= 400 and is_annual(form):
                        bucket = ann
                    elif 80 <= days <= 100:
                        bucket = qtr
                    elif 170 <= days <= 290 and form.startswith("10-Q"):
                        ytd.setdefault(start, {}).setdefault(end, (val, filed))   # 6- / 9-month year-to-date
                        continue
                    else:
                        continue
                    if key in FLOW_USD and bucket is ann:
                        ytd.setdefault(start, {}).setdefault(end, (val, filed))   # the full year closes the chain
                    if key in FLOW_USD and bucket is qtr:
                        ytd.setdefault(start, {}).setdefault(end, (val, filed))  # Q1 opens it
                else:
                    bucket = ann if is_annual(form) else qtr
                prev = bucket.get(end)
                # higher-priority concept wins a period it covers; within one concept the latest filing wins
                # z389: a zero under one name never hides a figure under another (Flowserve tags "Revenues" 0 beside its 4.7 billion)
                if (prev is None or used.get((id(bucket), end), 99) > rank or (used.get((id(bucket), end)) == rank and filed >= prev["filed"])
                        or (not prev["val"] and val)):
                    bucket[end] = rec
                    used[(id(bucket), end)] = rank
                    used.setdefault(("concept", end), n)
        for e, (val, filed, how, n) in solved.items():                          # z354: within one concept, forwards and backwards
            if e not in qtr:
                qtr[e] = {"end": e, "val": val, "fy": None, "fp": None, "form": "derived (YTD)", "filed": filed, "derived": True}
                if with_concept:
                    qtr[e]["of"] = n                      # z389: the line it was worked out from
                if how and with_concept:
                    qtr[e]["how"] = how
        if key in PARTS:                                                       # z354: the total from its two parts
            a, b = ({p[1]: p for p in _concept_points(us, n, unit) if not p[0]} for n in PARTS[key])
            for e in set(a) & set(b):
                bucket = ann if is_annual(a[e][3]) else qtr
                if e not in ann and e not in qtr:
                    bucket[e] = {"end": e, "val": a[e][2] + b[e][2], "fy": a[e][4], "fp": a[e][5], "form": a[e][3], "filed": a[e][6]}
                    if with_concept:
                        bucket[e]["c"] = " + ".join(PARTS[key])
                    used.setdefault(("concept", e), " + ".join(PARTS[key]))
        if key in FOLLOW and taxonomy == "us-gaap" and (ann or qtr) and at and not any(abs(_days(e, at)) <= 5 for e in {**ann, **qtr}):
            had = {e: r["val"] for e, r in {**ann, **qtr}.items()}
            was = used.get(("concept", max(had)))
            f = followed(us, key, had, at, unit)
            if f:
                like = was
                for e, (val, form, fy, fp, filed) in f[1].items():
                    (ann if is_annual(form) else qtr)[e] = dict({"end": e, "val": val, "fy": fy, "fp": fp, "form": form, "filed": filed},
                                                                **({"c": f[0], "like": was} if with_concept else {}))
                    used[("concept", e)] = f[0]
        if key in FLOW_USD:                                                    # fill quarters from year-to-date figures
            for start, chain in ytd.items():
                ends = sorted(chain)
                prev_end, prev_val = None, None
                for e in ends:
                    val, filed = chain[e]
                    try:
                        span = _days(start, e)
                    except ValueError:
                        break
                    if prev_end is None:
                        if 80 <= span <= 100:
                            prev_end, prev_val = e, val
                            continue
                        break                                                 # no Q1 for this year - can't difference
                    gap = _days(prev_end, e)
                    if 80 <= gap <= 100 and e not in qtr and val is not None and prev_val is not None:
                        qtr[e] = {"end": e, "val": val - prev_val, "fy": None, "fp": None, "form": "derived (YTD)", "filed": filed,
                                  "derived": True}
                    if 80 <= gap <= 100:
                        prev_end, prev_val = e, val
                    else:
                        break
        if not (ann or qtr):
            continue
        fix_line(us, key, unit, {"annual": ann, "quarterly": qtr}, with_concept)
        if key == "revenue":                                                   # z415
            for e, y in ann.items():
                r = qtr.get(e)
                three = [x["val"] for d, x in qtr.items() if 60 <= _days(d, e) <= 300]
                rest = rep.fourth(y["val"], three, r["val"]) if r and is_annual(r["form"]) else None
                if rest is not None:
                    qtr[e] = {"end": e, "val": rest, "fy": None, "fp": None, "form": "derived (FY - Q1..Q3)", "filed": y["filed"], "derived": True,
                              **({"c": "derived", "how": "FY - Q1..Q3 (the report's own figure for the quarter doesn't fit the year)"} if with_concept else {})}
        ka, kq = KEEP.get(key, (10, 12))
        a = sorted(ann.values(), key=lambda x: x["end"])[-ka:]
        q = sorted(qtr.values(), key=lambda x: x["end"])[-kq:]
        latest_end = max([x["end"] for x in a] + [x["end"] for x in q])
        doc = {"concept": used.get(("concept", latest_end)) or names[0], "annual": a, "quarterly": q}
        if like:
            doc["like"] = like
        if dated and a:                                                        # z354: a quarter since the year-end is missing
            since = sorted({x["end"] for x in q if x["end"] > a[-1]["end"]} | {p[1] for p in dated if p[1] > a[-1]["end"]})
            steps = [a[-1]["end"]] + since
            if since and (any(not 80 <= _days(x, y) <= 100 for x, y in zip(steps, steps[1:])) or since[-1] not in {x["end"] for x in q}):
                y = year_to_date(dated, a[-1]["end"])
                if y:
                    doc["ytd"] = y
        if key in FLOW_USD and len(q) >= 4:
            last4 = q[-4:]
            try:
                span = _days(last4[0]["end"], last4[-1]["end"])
            except ValueError:
                span = 0
            if 250 <= span <= 300 and all(x.get("val") is not None for x in last4):
                doc["ttm"] = {"end": last4[-1]["end"], "val": sum(x["val"] for x in last4)}
        if key in INSTANT:
            pts = a + q
            last = max(pts, key=lambda x: x["end"])
            doc["latest"] = {"end": last["end"], "val": last["val"]}
        out[key] = doc
    return out


def complete_facts(cf, sub, arch, today, fetch, most=6, why=None):
    """z354: the SEC's company facts lack whole reports. Since mid-2026 the combined ones of a parent and its subsidiaries are
    missing (NextEra, Prologis, Southern, Duke, Constellation, Digital Realty ... 58 companies on 12-30, Citigroup from its
    first quarter), and here and there a single 10-Q (Molson Coors, Kroger, Dow): the figures stop at an older quarter, or a
    year's chain breaks, with the report out for weeks. A 10-Q / 10-K of the last 400 days that company facts doesn't name
    is read from its own XBRL and its plain numbers added under its form and dates. -> the accession numbers added
    z389: the step is pipeline/sec_reports.py's, shared with the nightly build: 20-F and 40-F too, in US GAAP or IFRS, and a
    combined report counts only for the parent it is about. why: a dict that takes the reports not added, with the reason."""
    added, left = rep.complete(cf, str(arch).rstrip("/").split("/")[-1], rep.recent(sub, today), fetch, most)
    if why is not None:
        why.update(left)
    return list(added)


def read_sched13(pend, docs, cik, today, prio, budget, fetch=None):
    """z199: read the pending 13D / 13G XMLs and fold them into each company's holders. Order: Business Web names first,
    then breadth before depth - every company's newest unread filing before anyone's second - newest first within each
    round. A filing that can't be read is marked seen (skipped next time). The queue lives in each doc (s13Pend), so a
    company's backlog drains run after run without waiting for its submissions to be re-read. -> number read."""
    fetch = fetch or (lambda url: get(url, raw=True))
    q = sorted((t not in prio, k, -int(fd.replace("-", "")), t, fd, acc, pdoc, form)
               for t, rows in pend.items() for k, (fd, acc, pdoc, form) in enumerate(sorted(rows, reverse=True)) if fd)
    n, touched, got, empty, lost = 0, set(), {}, 0, set()
    for _, _, _, t, fd, acc, pdoc, form in q:
        doc = docs.get(t)
        if doc is None:
            continue
        c = cik.get(t) if isinstance(cik, dict) else None
        if acc not in got:                                   # GOOG and GOOGL (filer and subject too) list the same filing: read it once
            if n >= budget:
                continue
            try:
                rec = parse_sched13(fetch(f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}/{pdoc.split('/')[-1]}"))
                rec.update(kind="13D" if "13D" in form else "13G", amendment=form.endswith("/A"))   # the index's form type rules
                got[acc] = (rec.get("issuerCik"), rec.get("issuerName"), compact13(rec, fd, acc))
                empty += got[acc][2] is None
            except Exception as e:
                log(f"{t}: {form} {acc}: {type(e).__name__}")
                got[acc] = (None, None, None)                # unreadable once = skipped next time
                if isinstance(e, OSError):                   # z348: not served - asked for again (three times at most)
                    lost.add(acc)
            n += 1
        ic, iname, r = got[acc]
        if r and ic and c and ic != c:                       # filed BY this company about another: a stake it holds
            if not any(x.get("acc") == acc for x in doc.get("s13out") or []):
                doc.setdefault("s13out", []).append(dict(r, issuerCik=ic, issuer=(iname or "")[:120] or None))
        elif r and not any(x.get("acc") == acc for x in doc.get("s13") or []):
            doc.setdefault("s13", []).append(dict(r))
        doc.setdefault("s13Seen", {})[acc] = fd
        if acc in lost:
            ask_again(doc, acc, doc["s13Seen"])
        touched.add(t)
    cut = (today - timedelta(days=SCHED13_DAYS)).isoformat()
    for t in touched:
        doc = docs[t]
        doc["s13Seen"] = {k: v for k, v in doc.get("s13Seen", {}).items() if v >= cut}
        doc["s13Pend"] = [x for x in doc.get("s13Pend") or [] if x[1] not in doc["s13Seen"] and x[0] >= cut]
        doc["s13"] = sorted([r for r in doc.get("s13") or [] if (r.get("filed") or "") >= cut], key=lambda r: r.get("filed") or "")[-SCHED13_KEEP:]
        if doc.get("s13out") is not None:
            doc["s13out"] = sorted([r for r in doc["s13out"] if (r.get("filed") or "") >= cut], key=lambda r: r.get("filed") or "")[-SCHED13_KEEP:]
        refold13(doc)
        doc["holdersAt"] = now_iso()
        write(OUT / f"{t}.json", doc)
    if empty:                                                # a schema change shows here, not as silently empty holders
        log(f"13D/13G: {empty} of {n} filings read had no reporting persons - check the XML element names")
    bare = sum(1 for x in got.values() if x[2] and not x[2].get("cusip"))
    if bare >= 5 and bare * 2 > len(got):                    # z348: the change of 2026-03-16 went unseen for nine months
        log(f"::warning::13D/13G: {bare} of {len(got)} filings read had no CUSIP - the form carries one always: check the XML element names")
    return n


def refold13(doc):
    """The company's current holders and stakes from its filings on file (HOLDERS_V says by which rule)."""
    doc["holders"] = holders_from(doc.get("s13"))
    if doc.get("s13out") is not None:
        doc["stakes"] = stakes_from(doc["s13out"])
    doc["holdersV"] = HOLDERS_V


def recusip13(docs, cik, prio, budget, fetch=None):
    """z348: the filings read without a CUSIP (every one since 2026-03-16, see CUSIP_TAGS) read once more for the number -
    with what the run's 13D / 13G budget has left. First those whose share class can't be told, then companies with no
    number on file at all (two filers each: one can be mistyped), then the newest filing of every company (a number that
    changed since). The rest take their class from these. -> number read"""
    fetch = fetch or (lambda url: get(url, raw=True))
    at, want = {}, {}                                        # acc -> its records; acc -> (order, ticker, filed)
    for t, doc in docs.items():
        for side in ("s13", "s13out"):
            for r in doc.get(side) or []:
                if r.get("acc") and not r.get("cusip") and not r.get("cu0") and (r.get("filed") or "") >= SCHED13_LIST_FROM:
                    at.setdefault(r["acc"], []).append((t, r))
    for t, doc in docs.items():
        unclear, by = [], {}
        current13(doc.get("s13"), unclear)
        for r in doc.get("s13out") or []:
            by.setdefault(r.get("issuerCik"), []).append(r)
        for rows in by.values():
            current13(rows, unclear)
        rows = sorted((r for r in doc.get("s13") or [] if r.get("acc") in at), key=lambda r: r.get("filed") or "", reverse=True)
        known = [r.get("filed") or "" for r in doc.get("s13") or [] if _own_cusips(r)]
        two = []
        for r in rows:
            if len(two) < 2 and (r.get("filerCik") or _name13(r)) not in [x.get("filerCik") or _name13(x) for x in two]:
                two.append(r)
        order = [(0, a) for a in unclear if a in at] + [(1, r["acc"]) for r in two if not known]
        if rows and known and max(known) < SCHED13_LIST_FROM:
            order.append((2, rows[0]["acc"]))
        for k, a in order:
            want[a] = min(want.get(a, (9,)), (k, t not in prio, t))
    n, touched, down = 0, set(), 0
    for a, (_, _, t) in sorted(want.items(), key=lambda x: (x[1], x[0])):
        if n >= budget or down >= 8:                         # eight in a row not served: the SEC is turning this run away
            break
        n += 1
        cu, out_of_reach = None, False
        try:
            cu = parse_sched13(fetch(f"https://www.sec.gov/Archives/edgar/data/{cik.get(t)}/{a.replace('-', '')}/primary_doc.xml")).get("cusip")
        except Exception as e:                               # noqa: BLE001
            log(f"{t}: {a} read again for its CUSIP: {type(e).__name__}")
            out_of_reach = isinstance(e, OSError)
        down = down + 1 if out_of_reach else 0
        for t2, r in at[a]:
            tries = (r.pop("cuTry", 0) + 1) if out_of_reach else 0
            r.update({"cusip": cu} if cu else {"cuTry": tries} if 0 < tries < 3 else {"cu0": 1})
            touched.add(t2)
    for t in touched:
        refold13(docs[t])
        write(OUT / f"{t}.json", docs[t])
    return n


# ---- z199: corporate 13F - the stakes a company reports as an institutional manager (NVIDIA, Alphabet, Amazon,
# Berkshire file 13F-HR): every listed equity it holds at quarter end, under 5 % too. Keyed by CUSIP - mapped to tickers
# with data/sec/cusips.json in the web build. Institutions (thousands of rows) are skipped by table size.
def f13_latest(sub, today, days=200):
    """The company's newest 13F-HR (a 13F is listed only under the manager that files it) -> (filed, acc, doc) or None."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    rows = [(fd, acc, doc) for form, fd, acc, doc in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [],
                                                         r.get("primaryDocument") or []) if form == "13F-HR" and fd >= cut]
    return max(rows) if rows else None


def _md_y(v):
    """13F's MM-DD-YYYY -> YYYY-MM-DD."""
    try:
        m, d, y = str(v).strip().split("-")
        return date(int(y), int(m), int(d)).isoformat()
    except Exception:
        return _mdy(v)


def parse_f13_cover(xml_bytes):
    """The 13F-HR cover / summary page -> {period, entries, total, amendment}."""
    root = ET.fromstring(xml_bytes)
    n = _xnum(_xfirst(root, "tableEntryTotal"))
    return {"period": _md_y(_xfirst(root, "reportCalendarOrQuarter", "periodOfReport")), "entries": int(n) if n is not None else None,
            "total": _xnum(_xfirst(root, "tableValueTotal")), "amendment": (_xfirst(root, "isAmendment") or "").lower() == "true"}


def f13_info_name(index_json):
    """The information table's file name in a filing's index.json (its name varies; it is the XML that isn't the cover)."""
    items = ((index_json or {}).get("directory") or {}).get("item") or []
    xmls = [str(i.get("name") or "") for i in items if str(i.get("name") or "").lower().endswith(".xml")]
    xmls = [x for x in xmls if "primary_doc" not in x.lower()]
    pick = [x for x in xmls if any(k in x.lower() for k in ("info", "table", "13f"))] or xmls
    return pick[0] if pick else None


def parse_f13_table(xml_bytes):
    """The 13F information table -> holdings per CUSIP (rows split across managers / discretion summed); share positions
    and options kept apart. -> [{cusip, name, cls, value, shares, putCall}] largest value first."""
    root = ET.fromstring(xml_bytes)
    agg = {}
    for el in root.iter():
        if _ln(el.tag) != "infoTable":
            continue
        cu = (_xfirst(el, "cusip") or "").upper().replace(" ", "")
        if len(cu) != 9:
            continue
        pc = (_xfirst(el, "putCall") or "").upper() or None
        typ = (_xfirst(el, "sshPrnamtType") or "SH").upper()
        if typ != "SH" and not pc:
            continue                                         # principal amounts (bonds, notes) - not equity
        k = (cu, pc)
        h = agg.setdefault(k, {"cusip": cu, "name": (_xfirst(el, "nameOfIssuer") or "")[:80], "cls": (_xfirst(el, "titleOfClass") or "")[:40],
                               "value": 0.0, "shares": 0.0, "putCall": pc})
        h["value"] += _xnum(_xfirst(el, "value")) or 0.0
        h["shares"] += _xnum(_xfirst(el, "sshPrnamt")) or 0.0
    return sorted(agg.values(), key=lambda h: -h["value"])


def read_f13(pend, docs, cik, prio, budget, fetch=None, fetch_json=None):
    """z199: read the pending corporate 13F-HRs (web names first, newest first): the cover first - an institution-size
    table is recorded as skipped, not read - then the information table. -> number of filings read."""
    fetch = fetch or (lambda url: get(url, raw=True))
    fetch_json = fetch_json or (lambda url: get(url))
    n = 0
    for _, _, t, (fd, acc, pdoc) in sorted((t not in prio, -int(v[0].replace("-", "")), t, v) for t, v in pend.items()):
        if n >= budget:
            break
        doc, c = docs.get(t), (cik or {}).get(t)
        if doc is None or not c:
            continue
        base = f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}"
        rec = {"acc": acc, "filed": fd}
        try:
            cov = parse_f13_cover(fetch(f"{base}/{pdoc.split('/')[-1]}"))
            rec.update(period=cov["period"], entries=cov["entries"])
            if (cov["entries"] or 0) > F13_MAX_ROWS:
                rec["skipped"] = f"{cov['entries']} entries - an institution's portfolio"
            else:
                name = f13_info_name(fetch_json(f"{base}/index.json"))
                hold = parse_f13_table(fetch(f"{base}/{name}")) if name else []
                rec.update(total=round(sum(h["value"] for h in hold)), n=len(hold),
                           holdings=[{k: (round(v) if k in ("value", "shares") else v) for k, v in h.items() if v not in (None, "")} for h in hold[:F13_KEEP]])
        except Exception as e:
            log(f"{t}: 13F-HR {acc}: {type(e).__name__}")
            rec["error"] = type(e).__name__
        doc["f13"] = rec
        doc["f13Acc"] = acc                                  # read once per quarter's filing, whatever happened
        write(OUT / f"{t}.json", doc)
        n += 1
    return n


def web_priority(root=None):
    """z197: the companies the Business Web leans on (config/web_relationships.json edges + config/ipo_watch.json) refresh
    pre-z187 facts first - money-flow ratios shouldn't wait a week behind the alphabet."""
    cfg = Path(root or ROOT) / "config"
    out = set()
    try:
        for e in json.loads((cfg / "web_relationships.json").read_text()).get("edges") or []:
            out.update(str(e.get(k) or "").upper() for k in ("from", "to"))
    except Exception:
        pass
    try:
        out.update(str(t).upper() for t in (json.loads((cfg / "ipo_watch.json").read_text()).get("ipos") or {}))
    except Exception:
        pass
    out.discard("")
    return out


def run_order(tick, cik, hot, old, prio):
    """z289: (first, rest) - the companies with filings in today's feeds first: the Business Web's names, then the one
    whose reads are oldest (doc.moreAt, set when read_more read something), never by ticker - by ticker the per-run
    budgets (10-Q / 10-K, proxies, 10-Ks) went to A-M every run and NVDA had no 10-Q read on 12-23. Then the rest, the
    longest unvisited first (secAt)."""
    first = sorted([t for t in tick if cik.get(t) in hot], key=lambda t: (t not in prio, (old.get(t) or {}).get("moreAt") or "", t))
    seen = set(first)

    def stale(t):                                                # z292: a proxy read by an older board reader (z293: or a 10-K)
        d = old.get(t) or {}
        px, kx = d.get("proxy") or {}, d.get("k10") or {}
        return ((bool(px.get("acc")) and (px.get("ver") or 0) < sm.PROXY_VER)
                or (bool(kx.get("acc")) and not kx.get("err") and (kx.get("ver") or 0) < sm.K10_VER))

    def unread(t):                                               # z293: a web name never read for its 10-Q / 10-K / proxy (NVDA)
        d = old.get(t) or {}
        return t in prio and not (d.get("periodicAcc") and d.get("k10Acc") and d.get("proxyAcc"))
    rest = sorted([t for t in tick if t not in seen],
                  key=lambda t: (not stale(t), not unread(t), (old.get(t) or {}).get("secAt") or "", t))
    return first, rest


def behind(d):
    """z389: the newest 10-Q / 10-K filed reaches a later period than the facts on file (67 companies on 12-30, Ross Stores
    and Thor among them: company facts leaves the report out and z354's step waited for the company's turn)."""
    per = ((d or {}).get("periodic") or {}).get("period")
    ends = [r.get("end") for k in ("equity", "cash", "netIncome", "revenue") for b in ("annual", "quarterly")
            for r in (((d or {}).get("facts") or {}).get(k) or {}).get(b) or [] if r.get("end")]
    try:
        return bool(per and ends) and _days(max(ends), per) > 20
    except (TypeError, ValueError):
        return False


def facts_queue(tick, old, prio, n):
    """z197: which companies re-read XBRL facts this run. Pre-z187 docs first (Business Web names first among them), then
    the oldest read. A company whose facts can't be read (an ETF / trust with no XBRL facts -> 404) is stamped when it
    fails (factsErr), so it waits its turn instead of jumping the queue every run - from 11-16 to 11-19 SPY, DIA and the
    other never-read funds took most of the 150 reads each run and MSFT / AVGO / AMD / META still carried 2010-18 revenue."""
    def key(t):
        d = old.get(t) or {}
        done = (d.get("factsV") or 0) >= FACTS_VERSION
        return (done, done or t not in prio, not behind(d), d.get("factsAt") or "", t)
    return set(sorted(tick, key=key)[:n])


def universe():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fetch_headcount import universe as hc_universe
    return hc_universe()


def k502_list(sub, today, days=K502_DAYS):
    """z219: [(filed, acc, doc, reportDate)] the 8-Ks that carry Item 5.02, newest first."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    n = len(r.get("form") or [])
    rows = [(fd, acc, doc, rd) for form, fd, acc, doc, it, rd in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [],
                                                                     r.get("primaryDocument") or [], r.get("items") or [""] * n, r.get("reportDate") or [""] * n)
            if form in ("8-K", "8-K/A") and fd >= cut and "5.02" in str(it or "")]
    return sorted(rows, reverse=True)


def ask_again(doc, acc, seen, tries=3):
    """z348: a filing that couldn't be fetched was marked read all the same, and lost. It is asked for again on the next
    runs, three times at most (doc.secTries: accession -> failed reads)."""
    n = dict(doc.get("secTries") or {})
    n[acc] = n.get(acc, 0) + 1
    if n[acc] < tries:
        seen.pop(acc, None)
    else:
        n.pop(acc)
    doc.pop("secTries", None)
    if n:
        doc["secTries"] = n


def read_more(t, c, sub, doc, today, budget, fetch=None, company=None, entity=None, decided=None, known=None, tickers=None):
    """z219: Form 144s, 8-K 5.02s and the newest 10-Q / 10-K for one company, each filing read once; then its
    leadership timeline. budget: {"f144", "k502", "periodic"} counters, decremented (+ "k502pay" z277, "proxy" z285 - the
    newest DEF 14A's board, "k10" z288 - the newest 10-K's customers and Item 1, "proxyRe" z292 - a proxy read by an
    older board reader read again). -> True when anything new was read."""
    fetch = fetch or (lambda u: get(u, raw=True))
    arch = f"https://www.sec.gov/Archives/edgar/data/{c}"
    new = False
    if sub.get("name") and doc.get("secName") != sub["name"]:
        doc["secName"] = sub["name"]                                # z288: the SEC's name - the web maps 10-K customer names with it
    # Form 144 - planned sales
    seen = dict(doc.get("f144Seen") or {})
    rows = [x for x in doc.get("form144") or [] if (x.get("filed") or "") >= (today - timedelta(days=F144_DAYS)).isoformat()]
    for fd, acc, pdoc in sm.form144_list(sub, today, F144_DAYS):
        if acc in seen or budget["f144"] <= 0:
            continue
        budget["f144"] -= 1
        seen[acc] = fd
        try:
            x = sm.parse_form144(fetch(f"{arch}/{acc.replace('-', '')}/{pdoc.split('/')[-1] or 'primary_doc.xml'}"))
            rows.append(dict(x, filed=fd, acc=acc))
            new = True
        except Exception as e:
            ask_again(doc, acc, seen)
            new = True
            log(f"{t}: Form 144 {acc} {type(e).__name__}")
    doc["f144Seen"] = {k: v for k, v in seen.items() if v >= (today - timedelta(days=F144_DAYS)).isoformat()}
    doc["form144"] = sorted(rows, key=lambda x: (x.get("filed") or "", x.get("acc") or ""), reverse=True)[:80]
    # 8-K Item 5.02 - leadership changes; z277: + its pay sentences (clawbacks, forfeitures, pay cuts, retention money,
    # the conduct a compensation-only 5.02(e) gives as the reason) -> doc.k502Pay, each filing once (k502PaySeen).
    # A 5.02 read before z277 is read again for them, within K502_PAY_DAYS, under its own budget ("k502pay"): the
    # filings that changed no one first (compensation-only - where the pay decisions are), then departures.
    seen = dict(doc.get("k502Seen") or {})
    evs = list(doc.get("k502") or [])
    review = list(doc.get("k502Review") or [])
    pay = list(doc.get("k502Pay") or [])
    pay_seen = dict(doc.get("k502PaySeen") or {})
    # z280: sentences kept by an older reader (z277's first run kept terms as conduct - SNOW, CPRI, AXS …) are dropped and
    # their filings read again with the whole text (a kept sentence is cut at 300 chars, too short to judge again)
    old = [p for p in pay if (p.get("v") or 1) < sm.PAY_V]
    if old:
        pay = [p for p in pay if (p.get("v") or 1) >= sm.PAY_V]
        for p in old:
            pay_seen.pop(p.get("acc"), None)
        new = True
    # z348: the 5.02s an older reader read, read once more - the persons too: from 12-23 a second function of the same name
    # stood in for its sentence splitter and a title broken across two lines was lost (101 of 347 departures had none)
    if seen and (doc.get("k502Ver") or 1) < sm.K502_VER:
        pay_seen, new = {}, True
    doc["k502Ver"] = sm.K502_VER
    pay_cut = (today - timedelta(days=K502_PAY_DAYS)).isoformat()
    ev_by_acc = {}
    for e in evs:
        ev_by_acc.setdefault(e.get("acc"), []).append(e.get("action"))
    todo, new_cut = [], (today - timedelta(days=K502_NEW_DAYS)).isoformat()
    for fd, acc, pdoc, rd in k502_list(sub, today):
        if acc not in seen:
            todo.append((0, fd, acc, pdoc, rd, False))
        elif acc not in pay_seen and fd >= pay_cut:
            acts = ev_by_acc.get(acc) or []
            rank = 1 if not acts else 2 if any(a in ("resigned", "terminated", "not standing") for a in acts) else 3
            todo.append((rank, fd, acc, pdoc, rd, True))
    todo.sort(key=lambda x: x[1], reverse=True)                      # newest first ...
    todo.sort(key=lambda x: x[0])                                     # ... within: new filings, then re-reads by rank
    for rank, fd, acc, pdoc, rd, again in todo:
        key = "k502pay" if again else "k502" if fd >= new_cut else "k502old"
        if budget.get(key, 0) <= 0:
            continue
        budget[key] -= 1
        if not again:
            seen[acc] = fd
        pay_seen[acc] = fd
        try:
            text = sm.html_text(fetch(f"{arch}/{acc.replace('-', '')}/{pdoc.split('/')[-1]}"))
            ed = rd or sm.report_date(text)
            ev, ok = sm.parse_502(text, filed=fd, acc=acc, event_date=ed, company=company, entity=entity)
            evs = [e for e in evs if e.get("acc") != acc] + [dict(e, acc=acc, filed=fd, eventDate=ed) for e in ev]
            review = [r for r in review if r.get("acc") != acc]
            if not ok:
                review.append({"acc": acc, "filed": fd, "eventDate": ed, "excerpt": (sm.item502_text(text) or text[:600])[:900]})
            pay = [p for p in pay if p.get("acc") != acc] + [dict(p, acc=acc, filed=fd, eventDate=ed) for p in sm.pay_502(text)]
            new = True
        except Exception as e:
            log(f"{t}: 8-K {acc} {type(e).__name__}")
            ask_again(doc, acc, pay_seen if again else seen)
            if not again:
                pay_seen.pop(acc, None)
            new = True                                               # the count of failed reads, or the re-read marked done, is saved
    doc["k502Seen"] = seen
    doc["k502"] = sorted(evs, key=lambda e: (e.get("effective") or "", e.get("acc") or ""))[-200:]
    doc["k502Review"] = review[-30:]
    doc["k502PaySeen"] = {k: v for k, v in pay_seen.items() if v >= pay_cut}
    doc["k502Pay"] = sorted((p for p in pay if (p.get("filed") or "") >= (today - timedelta(days=K502_DAYS)).isoformat()),
                            key=lambda p: (p.get("filed") or "", p.get("acc") or ""))[-60:]
    # the newest 10-Q / 10-K, read once per filing (z289: with its label file; the same filing read again when the
    # reader's version moves - a budget of its own, so new filings never wait behind the re-reads)
    per = sm.periodic_list(sub, today)
    if per:
        fd, acc, pdoc, form, rd = per[0]
        cur = doc.get("periodic") or {}
        newf = acc != doc.get("periodicAcc")
        stale = (not newf and cur.get("acc") == acc and not cur.get("err")
                 and ((cur.get("ver") or 1) < sm.PERIODIC_VER
                      or (cur.get("labels") is False and not cur.get("reErr") and (cur.get("labelsV") or 1) < sm.LABELS_V)))   # z292
        key = "periodic" if newf else "periodicRe" if stale else None
        if key and budget.get(key, 0) > 0:
            budget[key] -= 1
            inst = sm.instance_name(pdoc)
            folder = f"{arch}/{acc.replace('-', '')}"
            if inst:
                try:
                    raw_i = fetch(f"{folder}/{inst}")
                    labels, lab_from = None, None
                    xsd = sm.schema_ref(raw_i)
                    xsd = xsd if xsd and "/" not in xsd and xsd.lower().endswith(".xsd") else re.sub(r"_htm\.xml$", ".xsd", inst)
                    lab = sm.lab_name(xsd)
                    if lab:
                        try:
                            labels, lab_from = sm.lab_labels(fetch(f"{folder}/{lab}")), "lab"
                        except Exception as e:                      # z292: no _lab.xml - Donnelley's labels sit inside the schema
                            try:
                                labels = sm.lab_labels(fetch(f"{folder}/{xsd}")) or None
                                lab_from = "xsd" if labels else None
                                if not labels:
                                    log(f"{t}: {form} {acc} labels {type(e).__name__} (none in {xsd} either)")
                            except Exception as e2:                 # no labels anywhere: the member names, as before
                                log(f"{t}: {form} {acc} labels {type(e).__name__} / schema {type(e2).__name__}")
                    d = sm.parse_instance(raw_i, labels=labels)
                    if newf and cur and cur.get("acc") != acc:
                        hist = [h for h in doc.get("periodicHist") or [] if h.get("acc") != cur.get("acc")]
                        hist.append({k: cur.get(k) for k in ("acc", "form", "period", "filed", "quarter")})
                        doc["periodicHist"] = hist[-8:]
                    doc["periodic"] = dict(d, acc=acc, filed=fd, formFiled=form, doc=pdoc, ver=sm.PERIODIC_VER,
                                           url=f"{folder}/{pdoc.split('/')[-1]}", labelsFrom=lab_from, labelsV=sm.LABELS_V)
                    new = True
                except Exception as e:
                    log(f"{t}: {form} {acc} instance {type(e).__name__}")
                    if newf:
                        doc["periodic"] = dict(cur, err=f"{acc}: {type(e).__name__}")
                    else:                                           # a failed re-read keeps what was read, not asked again
                        doc["periodic"] = dict(cur, ver=sm.PERIODIC_VER, reErr=type(e).__name__, labelsV=sm.LABELS_V)
            elif stale:
                doc["periodic"] = dict(cur, ver=sm.PERIODIC_VER)    # nothing to read again
            doc["periodicAcc"] = acc
    # z285: the newest proxy (DEF 14A) - the board's independence, a controlled company, the Chair / CEO, the lead
    # independent director (sm.proxy_board); each filing read once, again when the reader's version moves
    px = sm.proxy_list(sub, today)
    pnew = bool(px) and px[0][1] != doc.get("proxyAcc")
    pold = bool(px) and not pnew and ((doc.get("proxy") or {}).get("ver") or 0) < sm.PROXY_VER
    pkey = "proxy" if pnew else "proxyRe" if pold and "proxyRe" in budget else "proxy" if pold else None   # z292: its own budget
    if pkey and budget.get(pkey, 0) > 0:
        rec = None
        for fd, acc, pdoc in px[:2]:            # a special meeting's proxy says nothing of the board: then the one before it
            if budget[pkey] <= 0:
                break
            budget[pkey] -= 1
            url = f"{arch}/{acc.replace('-', '')}/{pdoc.split('/')[-1]}"
            r = {"acc": acc, "filed": fd, "doc": pdoc, "url": url, "ver": sm.PROXY_VER}
            try:
                r["board"] = sm.proxy_board(sm.html_text(fetch(url)), company=company)
            except Exception as e:
                log(f"{t}: DEF 14A {acc} {type(e).__name__}")
                r["err"] = type(e).__name__                         # read once: an unreadable proxy waits for the next one
            rec = rec or r                                          # the newest, unless an older one reads the board
            if (r.get("board") or {}).get("read"):
                rec = r
                break
        if rec:
            doc["proxy"], doc["proxyAcc"] = rec, px[0][1]
            new = True
    # z288: the newest 10-K - the customers it names and their share of revenue as filed, groups of unnamed ones, and
    # Item 1's opening; each filing read once, again when the reader's version moves
    kx = sm.k10_list(sub, today)
    knew = bool(kx) and kx[0][1] != doc.get("k10Acc")
    kold = bool(kx) and not knew and ((doc.get("k10") or {}).get("ver") or 0) < sm.K10_VER
    kkey = "k10" if knew else "k10Re" if kold and "k10Re" in budget else "k10" if kold else None    # z293: its own budget
    if kkey and budget.get(kkey, 0) > 0:
        fd, acc, kdoc, rd = kx[0]
        budget[kkey] -= 1
        url = f"{arch}/{acc.replace('-', '')}/{kdoc.split('/')[-1]}"
        r = {"acc": acc, "filed": fd, "period": rd or None, "doc": kdoc, "url": url, "ver": sm.K10_VER}
        own = list((entity or {}).get("names") or []) + list((entity or {}).get("former") or [])
        asked = {acc: fd}
        try:
            raw = fetch(url)
        except Exception as e:                                   # z354: not served - asked for again, three times at most
            raw = None
            log(f"{t}: 10-K {acc} {type(e).__name__}")
            ask_again(doc, acc, asked)
            if acc in asked:                                       # the third time: a new filing waits with its error, an older read stays
                doc["k10"] = dict(r, err=type(e).__name__) if knew else dict(
                    sm.k10_refresh(doc.get("k10"), known=known, tickers=tickers, company=company, names=own), ver=sm.K10_VER)
                doc["k10Acc"] = acc
        if raw is not None:
            try:
                txt = sm.html_text(raw)
                cu = sm.customers_10k(txt, company=company, names=own, known=known, tickers=tickers)     # z293: known names
                r["customers"], r["groups"] = cu["customers"], cu["groups"]
                r["profile"] = sm.business_profile(txt, company=company, names=own)
                r["chars"] = len(txt)
            except Exception as e:
                log(f"{t}: 10-K {acc} {type(e).__name__}")
                r["err"] = type(e).__name__                         # read once: an unreadable 10-K waits for the next one
            doc["k10"], doc["k10Acc"] = r, acc
        new = True
    # Form 4 people seen over time (insiderTx keeps 120 days; who holds a title needs longer)
    f4p = dict(doc.get("f4People") or {})
    for x in doc.get("insiderTx") or []:
        k = sm.name_key(x.get("owner"))
        if not k:
            continue
        p = f4p.setdefault(k, {"name": x.get("owner"), "first": x.get("date"), "last": x.get("date"), "role": ""})
        if x.get("ownerCik"):
            p["cik"] = x["ownerCik"]
        if (x.get("date") or "") >= (p.get("last") or ""):
            p["last"], p["role"] = x.get("date"), x.get("role") or p.get("role")
        p["first"] = min(p.get("first") or x.get("date"), x.get("date") or p.get("first"))
    doc["f4People"] = f4p
    rebuild_leadership(doc, today, entity, decided)
    return new


def entity_names(sub_or_doc, name=None, ticker=None):
    """z264: the company's names for the title reader - {"names": the SEC's (company_tickers title / submissions name)
    and its ticker, "former": its former names (a unit may carry a former name's acronym: UHC at UnitedHealth Group)}."""
    d = sub_or_doc if isinstance(sub_or_doc, dict) else {}
    cur = [name, d.get("name"), ticker or d.get("ticker")]
    former = [f.get("name") for f in list(d.get("formerNames") or []) + list((d.get("profile") or {}).get("formerNames") or [])
              if isinstance(f, dict)]
    uniq = lambda xs: [x for i, x in enumerate(xs) if x and x not in xs[:i]]     # noqa: E731
    return {"names": uniq(cur), "former": uniq(former)}


def decided_for(dec, t, siblings=(), names=None, ciks=None):
    """z265: one company's answers from Review -> {"same": [[key, key]], "apart": [[key, key]]} (None when none).
    'different' and 'dismissed' (marked reviewed without an answer) keep the two apart. siblings: the company's other
    tickers (one SEC filer - GOOG / GOOGL): an answer given for one holds for all.
    z394: + "vague" ('Not specific enough': a last name alone, taken for the one person who has it), "asked" (pairs answered on a card
    from before z394: {pair: {answer, at, names}}) and "said" ({name key: its last name} from names, Review's answers on a name's
    order; one given at another company holds for the same SEC filer number, ciks: {name key: {numbers}})."""
    rows, team = {}, [t] + sorted(x for x in (siblings or ()) if x != t)
    for tk in team:
        for pid, r in (((dec or {}).get("decisions") or {}).get(tk) or {}).items():
            rows.setdefault(pid, r)
    out = {"same": [], "apart": []}
    for pid, r in sorted(rows.items()):
        a, b = (pid.split("+", 1) + [""])[:2]
        if a and b and isinstance(r, dict):
            out.setdefault({"same": "same", "vague": "vague"}.get(r.get("answer"), "apart"), []).append([a, b])
            if r.get("answer") in ("same", "different") and not r.get("v"):
                out.setdefault("asked", {})[pid] = {"answer": r["answer"], "at": r.get("answeredAt"), "names": r.get("names")}
    for tk, ks in sorted(((names or {}).get("decisions") or {}).items()):
        for k, r in sorted((ks or {}).items()):
            if isinstance(r, dict) and r.get("answer") and (tk in team or (r.get("cik") and str(r["cik"]) in (ciks or {}).get(k, ()))):
                out.setdefault("said", {})[k] = r["answer"]
    return out if any(out.values()) else None


def person_numbers(doc):
    """z394: {name key: {SEC filer numbers}} of the people in a company's filings."""
    out = {}
    for _n, _s, c, k in sm.name_rows(None, [{"owner": x.get("owner"), "ownerCik": x.get("ownerCik")} for x in doc.get("insiderTx") or []],
                                     doc.get("form144"), None, doc.get("s13")):
        if c and k:
            out.setdefault(k, set()).add(str(c))
    return out


def decided_now(doc, t):
    """z394: the answers that hold for this company file (decided_for with what main() read)."""
    return decided_for(DEC, t, SIB.get(doc.get("cik")) if doc else (), NAME_DEC, person_numbers(doc) if doc and NAME_DEC.get("decisions") else None)


def names13(doc):
    """z394: the people behind the company's 13D / 13G filings (their names are read with the others)."""
    return sorted({str(x.get("name")) for x in doc.get("s13") or [] if "IN" in str(x.get("type") or "").split("/") and x.get("name")})


def decided_sig(decided):
    return json.dumps(decided, sort_keys=True) if decided else ""


def rebuild_leadership(doc, today, entity=None, decided=None):
    """z264: the leadership from what the file holds - the Form 4 people, the 8-K 5.02 changes (their titles read again
    from the stored sentence with the z264 rules when the file is older than LEADERSHIP_V), Form 144, 10-Q plans.
    No SEC call. -> True when the leadership or the 8-K titles changed (then leadershipAt moves: sec_leadership_sync.py
    sends only what changed); the version moves either way (the caller writes the file when it writes anyway)."""
    k502_changed = False
    if doc.get("leadershipV") != LEADERSHIP_V:
        k502, have, more = [], {(c.get("acc"), c.get("key"), c.get("action")) for c in doc.get("k502") or []}, []
        for c in doc.get("k502") or []:
            c = dict(c)
            nm = re.sub(r"\s+", " ", str(c.get("name") or "")).strip()     # z348: 'J. Michael\nHansen'
            if nm != c.get("name"):
                c["name"], k502_changed = nm, True
            if not sm._ok_name(sm._clean_name(nm)):                   # z348: 'Her decision not to stand' is not a person
                k502_changed = True
                continue
            cut = len(c.get("sentence") or "") >= 400              # a sentence cut at 400 characters keeps the titles it has
            if c.get("sentence"):
                try:
                    ev, _ = sm.parse_502(c["sentence"], filed=c.get("filed"), acc=c.get("acc"), event_date=c.get("effective"),
                                         entity=entity)
                    hit = next((e for e in ev if e.get("key") == c.get("key") and e.get("action") == c.get("action")), None)
                    if hit and hit["titles"] and (not cut or not c.get("titles")) and (
                            hit["titles"] != c.get("titles") or bool(hit["interim"]) != bool(c.get("interim"))):
                        c["titles"], c["interim"] = hit["titles"], hit["interim"]
                        k502_changed = True
                    elif not hit and not cut and not any(e.get("key") == c.get("key") for e in ev) and (
                            not c.get("titles") or sm._COMMITTEE.search(c["sentence"])):
                        k502_changed = True                        # z348: a committee seat ('Chair of the Audit Committee'), or a
                        continue                                   # new director's past job - not a change of office here
                    for e in ev if not cut else []:                # z348: 'each of Peter Kight and Scott Wagner': both
                        k = (c.get("acc"), e["key"], e["action"])
                        if k not in have and c.get("acc"):
                            have.add(k)
                            more.append(dict(e, acc=c["acc"], filed=c.get("filed"), eventDate=c.get("eventDate")))
                            k502_changed = True
                except Exception:                            # noqa: BLE001 - the titles as they were
                    pass
            k502.append(c)
        k502 = sorted(k502 + more, key=lambda e: (e.get("effective") or "", e.get("acc") or ""))
        if k502_changed:
            doc["k502"] = k502
    f4 = [{"owner": v["name"], "ownerCik": v.get("cik"), "role": v.get("role"), "date": v.get("last")}
          for v in (doc.get("f4People") or {}).values()]
    lead = sm.leadership_timeline(doc.get("k502") or [], f4, doc.get("form144") or [], (doc.get("periodic") or {}).get("plans"),
                                  today, entity=entity, s13=doc.get("s13"),
                                  **{k: (decided or {}).get(k) for k in ("same", "apart", "vague", "asked", "said")})
    order = lead.pop("names")                                    # z394: how each name in this file is written first name first
    doc["names"] = {"shown": {n: v for n, v in sorted(order["shown"].items()) if n != v}, "unsure": order["unsure"], "s13": names13(doc)}
    doc["leadershipV"] = LEADERSHIP_V
    if decided:
        doc["peopleDecided"] = decided_sig(decided)              # z265: the answers this leadership was built with
    else:
        doc.pop("peopleDecided", None)
    if k502_changed or json.dumps(lead, sort_keys=True) != json.dumps(doc.get("leadership"), sort_keys=True):
        doc["leadership"] = lead
        doc["leadershipAt"] = now_iso()                          # sec_leadership_sync.py sends only what changed
        return True
    return False


def write_asks(docs, path=None, now=None):
    """z265: every company's open same-person questions -> data/sec/same_person/open.json (the Market Wrap turns each
    into a Review card 'person:<T>:<key>+<key>'). Written only when the questions changed. -> how many are open."""
    path = Path(path or ASK_FILE)
    items, asked = [], set()
    for t, doc in sorted((docs or {}).items()):
        for q in ((doc or {}).get("leadership") or {}).get("ask") or []:
            if ((doc or {}).get("cik"), q["id"]) in asked:
                continue                                         # GOOG / GOOGL: one filer, asked once
            asked.add(((doc or {}).get("cik"), q["id"]))
            items.append(dict(q, id=f"person:{t}:{q['id']}", ticker=t))
    cur = read(path, {}) or {}
    if cur.get("items") != items:
        write(path, {"_schema": "valuatio-same-person/v1", "generatedAt": now or now_iso(), "n": len(items), "items": items,
                     "note": "One company's two people who could be one (the 8-K / Form 4 / 10-Q spell names differently). "
                             "Answered in the app's Review hub: 'same' merges them in the SEC leadership, 'different' keeps "
                             "them apart - pipeline/people_review.py reads the answer from XTRAPP into decisions.json."})
    return len(items)


def write_names(docs, path=None, ask_path=None, now=None):
    """z394: data/sec/names/ - open.json: the names whose last name can't be told ('Chen Yu'), one Review question per person
    ('name:<T>:<name key>'); <letter>.json: by company, every person with every spelling on file, for whoever has to know whom a text
    means (person_names.who: a news reader, a person's page). A file is written only when it changed. -> (questions, people)."""
    path, items, seen, shards, n = Path(path or NAME_DIR), {}, {}, {}, 0
    for t, doc in sorted((docs or {}).items()):
        nm, ppl = (doc or {}).get("names") or {}, ((doc or {}).get("leadership") or {}).get("people") or {}
        if not nm:
            continue
        said = {}
        for name, _src, c, k in sm.name_rows(doc.get("k502"), [{"owner": x.get("name"), "ownerCik": x.get("cik")} for x in (doc.get("f4People") or {}).values()],
                                             doc.get("form144"), (doc.get("periodic") or {}).get("plans"), doc.get("s13")):
            r = said.setdefault(k, {"names": set(), "cik": None})
            r["names"].add(str(name))
            r["cik"] = r["cik"] or c
        rows = []
        for k, p in sorted(ppl.items()):
            if person_names.is_entity(p.get("name")) or not (p.get("roles") or p.get("sold144")):
                continue
            also = (said.pop(k, {}).get("names") or set()) | set(p.get("aka") or []) | {x["said"] for x in p.get("assumed") or []}
            rows.append({"key": k, "name": p.get("name"), "last": p.get("last"), "also": sorted(also - {p.get("name")}), "cik": p.get("cik"),
                         "roles": list(dict.fromkeys(r["title"] for r in p.get("roles") or [] if r.get("status") != "former"))[:3]})
        for name in nm.get("s13") or []:                         # a 5 % holder who isn't on the leadership's list
            k = sm.name_key(name)
            if k in said and k not in {r["key"] for r in rows} and not person_names.is_entity(name):
                shown = (nm.get("shown") or {}).get(name, name)
                rows.append({"key": k, "name": shown, "also": sorted(said[k]["names"] - {shown}), "cik": said[k]["cik"], "roles": ["5 % holder"]})
        n += len(rows)
        if rows:
            shards.setdefault(t[0].lower() if t[:1].isalpha() else "_", {})[t] = [{a: b for a, b in r.items() if b} for r in rows]
        for k, forms in sorted((nm.get("unsure") or {}).items()):
            who = next((str(f[2]) for f in forms if f[2]), None)
            same = next((x for x in ((who and f"{k} {who}"), f"{k} {doc.get('cik')}") if x and x in seen), None)
            if same:                                             # one person at two companies, or one company's two tickers: asked once
                items[seen[same]]["also"].append(t)
                continue
            i = f"name:{t}:{k}"
            for x in ((who and f"{k} {who}"), f"{k} {doc.get('cik')}"):
                if x:
                    seen[x] = i
            p = ppl.get(k) or {}
            own = next((x for x in doc.get("holders") or [] if sm.name_key(x.get("name")) == k), None)
            items[i] = {"id": i, "ticker": t, "key": k, "name": person_names.plain(forms[0][0]), "forms": [f[:2] for f in forms], "cik": who, "also": [],
                        "choices": person_names.either(forms[0][0]), "company": doc.get("secName"),
                        "roles": [[r.get("title"), r.get("source"), r.get("asOf") or r.get("start")] for r in p.get("roles") or []][:4],
                        "holder": [own.get("kind"), own.get("pct"), own.get("event")] if own else None}
    said = {k for v in ((NAME_DEC or {}).get("decisions") or {}).values() for k, r in v.items() if r.get("answer") == "unsure"}
    q = [{a: b for a, b in x.items() if b} for x in items.values() if len(x["choices"]) == 2 and x["key"] not in said]
    ask_path = Path(ask_path or path / "open.json")
    if (read(ask_path, {}) or {}).get("items") != q:
        write(ask_path, {"_schema": "valuatio-name-order/v1", "generatedAt": now or now_iso(), "n": len(q), "items": q,
                         "note": "z394: people whose filings don't say which word is the last name ('Chen Yu'). Asked in the app's Review hub; "
                                 "pipeline/people_review.py reads the answer from XTRAPP into decisions.json."})
    for letter, part in shards.items():
        f = path / f"{letter}.json"
        if (read(f, {}) or {}).get("companies") != part:
            write(f, {"asOf": now or now_iso(), "note": "z394: by company, its people first name first, the last name, and every other spelling on "
                      "file ('also', as filed). Read it with pipeline/person_names.py who().", "companies": part})
    return len(q), n


def write_fin(t, st, named=()):
    """z220: data/fin/<T>.json when its content changed (the 'updated' stamp alone doesn't count). -> True if written."""
    p = FIN_OUT / f"{t}.json"
    old = read(p)
    if old and sst.lost(old, st, named):                            # z389: a report this read couldn't get stays, with its figures
        return False
    body = {k: v for k, v in st.items() if k != "updated"}
    if old and {k: v for k, v in old.items() if k != "updated"} == json.loads(json.dumps(body)):
        return False
    write(p, dict(st, updated=now_iso()))
    return True


def people_index(docs):
    """z219: every person in the leadership timelines, across companies -> {key: {n, c, r: [[ticker, title, status,
    start, end, source]], s144: [ticker, n, value]}} (data/sec/people.json - the app's profile lookup)."""
    out = {}
    for t, d in docs.items():
        for k, p in ((d.get("leadership") or {}).get("people") or {}).items():
            if not p.get("roles") and not p.get("sold144"):
                continue
            o = out.setdefault(k, {"n": p.get("name"), "c": p.get("cik"), "r": []})
            if p.get("cik") and not o.get("c"):
                o["c"] = p["cik"]
            for r in p.get("roles") or []:
                o["r"].append([t, r.get("title"), r.get("status"), r.get("start"), r.get("end"), r.get("source")])
            if p.get("sold144"):
                o.setdefault("s144", []).append([t, p["sold144"]["n"], round(p["sold144"]["value"])])
    return out


def main():
    global DEC, NAME_DEC
    DEC = read(DECIDED_FILE, {}) or {}                       # z265: Review's same-person answers (people_review.py)
    NAME_DEC = read(NAME_DECIDED, {}) or {}                  # z394: Review's answers on which word is the last name
    if not UA or "@" not in UA:
        log("SEC_USER_AGENT not set - skipped")
        return 0
    today = date.today()
    uni = universe()
    cmap = get("https://www.sec.gov/files/company_tickers.json")
    cik = {str(v["ticker"]).upper().replace(".", "-"): int(v["cik_str"]) for v in cmap.values()}
    sec_name = {str(v["ticker"]).upper().replace(".", "-"): v.get("title") for v in cmap.values()}   # z264: for the titles
    tick = [t for t in uni if t in cik]
    hot = current_ciks("8-K") | current_ciks("4") | current_ciks("144") | current_ciks("10-Q")   # z219: + 144, 10-Q
    old = {t: read(OUT / f"{t}.json") or {} for t in tick}
    cleaned = []
    for t, d in old.items():                                     # z362: every company, once per run (cheap, no reads)
        if d and drop_other_issuers(d, today):
            write(OUT / f"{t}.json", d)
            cleaned.append(t)
    if cleaned:
        log(f"z362: another company's Form 4s taken out of {len(cleaned)} companies' insiders: {', '.join(cleaned[:30])}")
    global SIB
    SIB = {}
    for t in tick:                                               # z265: one filer's tickers share Review's answers
        SIB.setdefault(cik[t], []).append(t)
    prio = web_priority()
    deals = set()                                                     # z372: a company being bought, going private or leaving its exchange
    for f in ("25", "15-12", "SC%2013E3", "SC%20TO-T", "SC%2014D9", "DEFM14A") if cch else ():
        deals |= current_ciks(f)
    hot |= deals
    first, rest = run_order(tick, cik, hot, old, prio)                # z289: a fair order for the hot companies
    first = sorted(first, key=lambda t: cik.get(t) not in deals)      # z372: ... those before the rest
    tick_set = set(tick)                                              # z293: what the 10-K customer reader may name
    known_names = {sm.name_core(n) for n in sec_name.values() if n}
    try:
        known_names |= {sm.name_core(a) for a in (json.loads((ROOT / "config" / "company_aliases.json").read_text()).get("aliases") or {})}      # z354: + the private and foreign ones
    except Exception:
        pass
    known_names.discard("")
    order = (first + rest)[:PER_RUN]
    log(f"{len(tick)} companies with a CIK · {len(first)} with new 8-K / Form 4 filings first · {len(order)} this run")
    f4_budget, facts_budget, filled = FORM4_DOCS, FACTS_PER_RUN, 0
    more = {"f144": F144_DOCS, "k502": K502_DOCS, "periodic": PERIODIC_DOCS,          # z219
            "k502old": K502_OLD_DOCS,                                                  # z348: leadership 8-Ks over 120 days old
            "periodicRe": PERIODIC_REREAD,                                             # z289: labels / segments re-read
            "k502pay": K502_PAY_DOCS,                                                  # z277: the pay re-read
            "proxy": PROXY_DOCS,                                                       # z285: the board (DEF 14A)
            "proxyRe": PROXY_REREAD,                                                   # z292: read again by the z292 reader
            "k10": K10_DOCS,                                                           # z288: the 10-K's customers, Item 1
            "k10Re": K10_REREAD}                                                       # z293: read again by the z293 reader
    more_new = 0
    fin_written = 0                                                                    # z220
    mass13 = []                                                              # z199: mass filers (institutions)
    f13pend = {}                                                             # z199: ticker -> its newest unread 13F-HR
    # z187: companies whose facts were read before the concept merge (stale series) refresh first, then the oldest
    # z197: Business Web names first among them; unreadable ones stamped (see facts_queue)
    facts_order = facts_queue(tick, old, prio, FACTS_PER_RUN)
    order = order + [t for t in tick if t in facts_order and t not in set(order)]
    for t in order:
        c = cik[t]
        doc = dict(old[t]) or {"ticker": t}
        doc.update(ticker=t, cik=c)
        try:
            sub = get(f"https://data.sec.gov/submissions/CIK{c:010d}.json")
        except Exception as e:
            log(f"{t}: submissions {e}")
            continue
        doc["events"] = events_from(sub, today)
        if cch:
            doc["dealForms"] = cch.forms_from(sub, today)                     # z372: company_changes.py reads them
        apply_301(doc)
        try:
            doc["profile"] = profile_from(sub)                                # z199
        except Exception:
            pass
        doc["s13Pend"], mass = queue13(sub, today, c, doc.get("s13Seen") or {})
        if mass:
            mass13.append(t)
        nf = f13_latest(sub, today)                          # z199: a corporate 13F, once per quarter's filing
        if nf and nf[1] != doc.get("f13Acc"):
            f13pend[t] = nf
        seen = dict(doc.get("form4Seen") or {})
        tx = [x for x in doc.get("insiderTx") or [] if x.get("date", "") >= (today - timedelta(days=120)).isoformat()]
        for fd, acc, pdoc in form4_list(sub, today):
            if acc in seen or f4_budget <= 0:
                continue
            xml_name = pdoc.split("/")[-1]                          # the raw XML, not the xsl-rendered view
            try:
                rows = parse_form4(get(f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}/{xml_name}", raw=True))
                tx += [dict(r, acc=acc) for r in rows if is_own_stock(r, c)]          # z362: never another issuer's
                seen[acc] = fd
            except Exception:
                seen[acc] = fd                                       # unreadable once = skipped next time
            f4_budget -= 1
        doc["form4Seen"] = {k: v for k, v in seen.items() if v >= (today - timedelta(days=120)).isoformat()}
        doc["insiderTx"] = sorted([x for x in tx if is_own_stock(x, c, doc.get("secName"))], key=lambda x: x.get("date", ""))[-80:]
        doc["insider"] = insider_summary(doc["insiderTx"], today)
        try:                                                     # z219: Form 144, 8-K 5.02, 10-Q / 10-K, leadership
            got = bool(read_more(t, c, sub, doc, today, more, company=(sub.get("name") or "").split()[0] if sub.get("name") else None,
                                 entity=entity_names(dict(sub, profile=doc.get("profile")), sec_name.get(t), t),
                                 decided=decided_now(dict(doc, cik=c), t), known=known_names, tickers=tick_set))
            more_new += got
            if got:
                doc["moreAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")    # z289: the fair order's clock
        except Exception as e:
            log(f"{t}: z219 read failed: {type(e).__name__}: {e}")
        # z220: + a company whose newest 10-Q / 10-K (read_more) is newer than its facts - read in the run it's seen
        newer = bool(doc.get("periodicAcc")) and doc.get("periodicAcc") != doc.get("factsAcc")
        reports = [a for _, a, _, _ in rep.recent(sub, today)]       # z389: + a 20-F / 40-F, or any report of the year the last read didn't know
        newer = newer or bool(doc.get("factsReports") is not None and set(reports) - set(doc["factsReports"]))
        if (t in facts_order or newer) and facts_budget > 0:
            try:
                cf = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json")
                raw = lambda u: get(u, raw=True)                      # noqa: E731
                try:                                                  # z354: the reports company facts doesn't have
                    unread = {}
                    more_acc = complete_facts(cf, sub, f"https://www.sec.gov/Archives/edgar/data/{c}", today, raw, why=unread)
                    if unread:                                        # z389: said, not swallowed
                        log(f"{t}: report(s) company facts lacks, not read: " + "; ".join(f"{a} {w}" for a, w in unread.items()))
                    doc["factsReports"] = [a for a in reports if a not in unread or "combined" in unread[a] or "no figures" in unread[a]]
                    if more_acc:
                        filled += 1
                        doc["factsPlus"] = more_acc
                    else:
                        doc.pop("factsPlus", None)
                except Exception as e:
                    log(f"{t}: a report company facts lacks: {type(e).__name__}: {e}")
                was = (read(FIN_OUT / f"{t}.json") if FIN_ON else None) or {}
                doc["facts"] = facts_from(rep.net_revenue(cf) if was.get("gross") else cf)      # z389: Republic Services
                doc["factsAt"] = now_iso()
                doc["factsV"] = FACTS_VERSION
                doc["factsAcc"] = doc.get("periodicAcc")
                doc.pop("factsErr", None)
                try:                                                  # z220: the statements as filed -> data/fin/<T>.json
                    st = sst.build(cf, fye=(doc.get("profile") or {}).get("fiscalYearEnd"), ticker=t, facts_from=facts_from,
                                   cik=c, fetch=raw, old=was) if FIN_ON else None
                    if st:
                        st["cik"] = c
                        if doc.get("factsPlus"):
                            st["plus"] = doc["factsPlus"]             # z389: the reports read past company facts: the nightly build keeps them
                        fin_written += write_fin(t, st, rep.named(cf) - set(st.get("plus") or []))
                        doc["fin"] = {"latest": st.get("latest"), "at": now_iso()}
                except Exception as e:
                    log(f"{t}: statements {type(e).__name__}: {e}")
            except Exception as e:
                log(f"{t}: facts {e}")
                doc["factsAt"] = now_iso()                    # z197: to the back of its queue, not the front every run
                doc["factsAcc"] = doc.get("periodicAcc")      # z220: the same filing doesn't call for another try
                if not doc.get("facts"):
                    doc["factsV"] = FACTS_VERSION             # nothing to keep fresh (ETF / trust): rotate with the read ones
                doc["factsErr"] = f"{type(e).__name__}: {e}"[:120]
            facts_budget -= 1
        doc["secAt"] = now_iso()
        write(OUT / f"{t}.json", doc)
        old[t] = doc
    # z264: every other file's leadership rebuilt at LEADERSHIP_V - from what it holds, no SEC call; written only when it
    # changed (an unchanged file keeps its old version on disk until the rotation reaches it - the pass is cheap)
    rebuilt = 0
    for t, doc in (old.items() if K502_DOCS > 0 else ()):      # off when the z219 self-test failed (sec.yml sets 0)
        dz = decided_now(doc, t) if doc else None              # z265: + a company whose Review answers changed
        if doc and doc.get("leadershipV") is not None and (doc.get("leadershipV") != LEADERSHIP_V
                                                           or doc.get("peopleDecided", "") != decided_sig(dz)):
            try:
                if rebuild_leadership(doc, today, entity_names(doc, sec_name.get(t), t), dz):
                    write(OUT / f"{t}.json", doc)
                    rebuilt += 1
            except Exception as e:                           # noqa: BLE001
                log(f"{t}: leadership rebuild {type(e).__name__}: {e}")
    if rebuilt:
        log(f"z264: {rebuilt} compan(y/ies)' leadership rebuilt at version {LEADERSHIP_V} (unit heads, titles read again; "
            f"z265: Review's same-person answers)")
    try:                                                     # z265: the same-person questions still open -> Review
        n_ask = write_asks(old)
        log(f"z265: {n_ask} same-person question(s) open (data/sec/same_person/open.json -> the Market Wrap's Review feed); "
            f"{sum(len(v) for v in ((DEC or {}).get('decisions') or {}).values())} answered")
    except Exception as e:                                   # noqa: BLE001
        log(f"same-person questions not written: {type(e).__name__}: {e}")
    try:                                                     # z348: a listing that moves is not a delisting
        n301 = read_listing_notices(old, cik, K301_DOCS)
        kinds = {}
        for d in old.values():
            for x in (d.get("k301") or {}).values():
                kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
        log(f"z348: 8-K 3.01s read {n301}; on file: " + (", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) or "none"))
    except Exception as e:                                   # noqa: BLE001
        log(f"8-K 3.01 read failed: {type(e).__name__}: {e}")
    # z199: Schedule 13D / 13G - Business Web names first, then the newest filings, within a budget
    pend13 = {t: [tuple(x) for x in d["s13Pend"]] for t, d in old.items() if d.get("s13Pend")}
    try:
        read13 = read_sched13(pend13, old, cik, today, web_priority(), SCHED13_DOCS)
    except Exception as e:                                   # never let the ownership read stop the index
        log(f"13D/13G read failed: {type(e).__name__}: {e}")
        read13 = 0
    if SCHED13_DOCS > 0:                                     # z348 (0: the reader's self-test failed - nothing here is touched)
        try:
            read_cu = recusip13(old, cik, web_priority(), SCHED13_DOCS - read13)
            stale = [t for t, d in old.items() if (d.get("s13") or d.get("s13out")) and (d.get("holdersV") or 0) < HOLDERS_V]
            for t in stale:
                refold13(old[t])
                write(OUT / f"{t}.json", old[t])
            log(f"z348: {read_cu} schedule(s) read again for their CUSIP; holders put together again at {len(stale)} compan(y/ies)")
        except Exception as e:                               # noqa: BLE001
            log(f"z348 CUSIP re-read failed: {type(e).__name__}: {e}")
    try:                                                     # z394: names from the 13D / 13G filings read above, then the names' own files
        for t, doc in (old.items() if K502_DOCS > 0 else ()):
            if doc and doc.get("names") and names13(doc) != doc["names"].get("s13"):
                rebuild_leadership(doc, today, entity_names(doc, sec_name.get(t), t), decided_now(doc, t))
                write(OUT / f"{t}.json", doc)
        n_name, n_ppl = write_names(old, OUT / "names") if K502_DOCS > 0 else (0, 0)
        person_names.save(person_names.build(old.values()), OUT / "names" / "lexicon.json")   # for the next run: a word's place on the forms whose order is known
        log(f"z394: {n_ppl} people by company in data/sec/names/; {n_name} whose last name can't be told -> Review")
    except Exception as e:                                   # noqa: BLE001
        log(f"z394 names failed: {type(e).__name__}: {e}")
    try:                                                     # z199: corporate 13F holdings
        read_f13n = read_f13(f13pend, old, cik, web_priority(), F13_DOCS)
    except Exception as e:
        log(f"13F read failed: {type(e).__name__}: {e}")
        read_f13n = 0
    try:                                                     # z199: CUSIP <-> ticker for the 13F side
        cm = cusip_map(old, cik)
        write(OUT / "cusips.json", dict(asOf=now_iso(), note="from Schedule 13D / 13G filings: issuer CIK + CUSIP; a list = one CIK, several listed classes", **cm))
    except Exception as e:
        log(f"cusip map failed: {type(e).__name__}: {e}")
        cm = {"byCusip": {}}
    idx = {}
    c30, c60 = (today - timedelta(days=30)).isoformat(), (today - timedelta(days=60)).isoformat()
    for t, doc in old.items():
        if not doc.get("secAt"):
            continue
        ev = doc.get("events") or []
        recent = [e for e in ev if e["date"] >= c30]
        idx[t] = {"events30": len(recent), "red30": sorted({i for e in recent for i in e["red"]}), "caution30": sorted({i for e in recent for i in e["caution"]}),
                  "lastEvent": ({"date": ev[0]["date"], "labels": ev[0]["labels"]} if ev else None), "insider": doc.get("insider"),
                  "hasFacts": bool(doc.get("facts")), "secAt": doc.get("secAt"),
                  **{k: v for k, v in {"holders5": sum(1 for h in doc.get("holders") or [] if (h.get("pct") or 0) >= 5),
                                       "topHolder": (((doc.get("holders") or [{}])[0] or {}).get("name") or "")[:40],
                                       "d13": new_13d(doc.get("s13"), c60),            # z381: a stake opened with a 13D in 60 days
                                       "stakes5": sum(1 for h in doc.get("stakes") or [] if (h.get("pct") or 0) >= 5),
                                       "f13n": len((doc.get("f13") or {}).get("holdings") or []),
                                       "sic": (doc.get("profile") or {}).get("sic"),
                                       # z219: leadership changes (8-K) and planned insider sales (Form 144) in 30 days
                                       "mgmt30": [[c.get("date"), c.get("name"), c.get("action"), "/".join(c.get("titles") or [])]
                                                  for c in ((doc.get("leadership") or {}).get("changes") or []) if (c.get("date") or "") >= c30][:6],
                                       "f144n30": sum(1 for x in doc.get("form144") or [] if (x.get("filed") or "") >= c30),
                                       "f144v30": round(sum(x.get("value") or 0 for x in doc.get("form144") or [] if (x.get("filed") or "") >= c30)),
                                       "periodic": ([(doc.get("periodic") or {}).get("formFiled"), (doc.get("periodic") or {}).get("period")]
                                                    if (doc.get("periodic") or {}).get("period") else None),
                                       "review502": len(doc.get("k502Review") or [])}.items() if v}}
    try:                                                     # z219: people across companies, one file per first letter
        ppl = people_index(old)
        shards = {}
        for k, v in ppl.items():
            shards.setdefault(k[:1] if k[:1].isalpha() else "_", {})[k] = v
        for letter, part in shards.items():
            write(OUT / "people" / f"{letter}.json", {"asOf": now_iso(), "note": "z219: leadership from 8-K Item 5.02 (primary), Form 4 titles, Form 144 relationships, 10-Q plan tables. r = [ticker, title, status, start, end, source]; s144 = [ticker, notices, $]. Keyed by the name key (sec_more.name_key), filed by its first letter.", "people": part})
    except Exception as e:
        log(f"people index failed: {type(e).__name__}: {e}")
        ppl = {}
    write(OUT / "index.json", {"asOf": now_iso(), "tickers": idx, "items": ITEMS, "red": sorted(RED), "caution": sorted(CAUTION)})
    flagged = [t for t, v in idx.items() if v["red30"]]
    log(f"index: {len(idx)} companies · red flags in the last 30 days: {', '.join(flagged[:20]) or 'none'} · Form 4 reads left {f4_budget} · facts left {facts_budget}"
        f" · 13D/13G read {read13} (queued {sum(len(d.get('s13Pend') or []) for d in old.values())}"
        f"{'; own portfolio filings skipped for ' + ', '.join(mass13[:12]) if mass13 else ''}) · CUSIPs mapped {len(cm.get('byCusip') or {})}"
        f" · z220: statements written {fin_written} · z354: {filled} compan(y/ies) with a report the SEC's company facts lack, read from its own XBRL"
        f" · z219: Form 144 read {F144_DOCS - more['f144']} · 8-K 5.02 read {K502_DOCS - more['k502']} · 10-Q/10-K read {PERIODIC_DOCS - more['periodic']} (+{PERIODIC_REREAD - more['periodicRe']} read again for z289's labels / segments)"
        f" · people {len(ppl)} · 5.02s for review {sum(len(d.get('k502Review') or []) for d in old.values())}"
        f" · z277: 5.02s re-read for pay {K502_PAY_DOCS - more['k502pay']}, pay sentences kept "
        f"{sum(len(d.get('k502Pay') or []) for d in old.values())} (clawbacks {sum(1 for d in old.values() for x in d.get('k502Pay') or [] if x.get('kind') in ('clawback', 'clawback_waived'))}), "
        f"5.02s still to re-read {sum(1 for d in old.values() for a, fd in (d.get('k502Seen') or {}).items() if fd >= (today - timedelta(days=K502_PAY_DAYS)).isoformat() and a not in (d.get('k502PaySeen') or {}))}"
        f" · z292: proxies read again by the z292 reader {PROXY_REREAD - more['proxyRe']}, still on the z285 reader "
        f"{sum(1 for d in old.values() if (d.get('proxy') or {}).get('acc') and ((d.get('proxy') or {}).get('ver') or 0) < sm.PROXY_VER)}"
        f" · labels from the schema (no _lab.xml) {sum(1 for d in old.values() if (d.get('periodic') or {}).get('labelsFrom') == 'xsd')}"
        f" · z293: 10-Ks read again by the z293 customer reader {K10_REREAD - more['k10Re']}, still on the z288 reader "
        f"{sum(1 for d in old.values() if (d.get('k10') or {}).get('acc') and not d['k10'].get('err') and ((d.get('k10') or {}).get('ver') or 0) < sm.K10_VER)}"
        f" · z285: proxies read {PROXY_DOCS - more['proxy']}, on file {sum(1 for d in old.values() if (d.get('proxy') or {}).get('board'))} "
        f"(controlled {sum(1 for d in old.values() if ((d.get('proxy') or {}).get('board') or {}).get('controlled'))}, CEO also Chair "
        f"{sum(1 for d in old.values() if ((d.get('proxy') or {}).get('board') or {}).get('chair') == 'combined')}, wording not recognised "
        f"{sum(1 for d in old.values() if (d.get('proxy') or {}).get('board') and not d['proxy']['board'].get('read'))}, unreadable "
        f"{sum(1 for d in old.values() if (d.get('proxy') or {}).get('err'))})"
        f" · z288: 10-Ks read {K10_DOCS - more['k10']}, on file {sum(1 for d in old.values() if d.get('k10') and not d['k10'].get('err'))} "
        f"(naming customers {sum(1 for d in old.values() if (d.get('k10') or {}).get('customers'))}, unnamed groups only "
        f"{sum(1 for d in old.values() if (d.get('k10') or {}).get('groups') and not d['k10'].get('customers'))}, Item 1 profile "
        f"{sum(1 for d in old.values() if (d.get('k10') or {}).get('profile'))}, unreadable {sum(1 for d in old.values() if (d.get('k10') or {}).get('err'))})"
        f" · 13F-HR read {read_f13n} of {len(f13pend)} ({', '.join(t for t in sorted(f13pend) if (old.get(t) or {}).get('f13', {}).get('holdings'))[:200] or 'none with a corporate-size table'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
