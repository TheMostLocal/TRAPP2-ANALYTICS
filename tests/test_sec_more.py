# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_sec_more.py
#  z219 - Form 144, 8-K Item 5.02, 10-Q / 10-K XBRL instance and the leadership timeline (pipeline/sec_more.py).
#  Fixtures follow NVIDIA's real filings read on EDGAR 12-17: 8-Ks 0001045810-26-000082 (11-11: Huang resigns, Kress
#  interim CEO, Jones Chair), -000090 (11-22: Huang reinstated), -000100 (12-07: compensation only); Form 144s
#  0001921094-26-001326 (Teter, 30,463 sh, $3,915,374, plan 05/22/2026) and 0001958244-26-000786 (Kress, 34,912 sh).
#  The 8-K sentences are written in the filings' standard wording (EDGAR isn't reachable from the build sandbox; the
#  live run reads the real text - live check #712). Offline, < 1 s.  Run: python tests/test_sec_more.py
#  z285 - the board from the proxy (DEF 14A). z288 - the 10-K's customers by name and Item 1's opening.
#  z289 - segments: two-dimension segment facts, the filing's label file, parts under their parent, the re-read, run order.
# ============================================================
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import sec_more as sm  # noqa: E402

F144 = b"""<?xml version="1.0" encoding="UTF-8"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/form144" xmlns:com="http://www.sec.gov/edgar/common">
 <headerData><submissionType>144</submissionType>
  <filerInfo><filer><filerCredentials><cik>0001696841</cik><ccc>XXXXXXXX</ccc></filerCredentials></filer></filerInfo></headerData>
 <formData>
  <issuerInfo><issuerCik>0001045810</issuerCik><issuerName>NVIDIA CORP</issuerName><secFileNumber>000-23985</secFileNumber>
   <issuerAddress><com:street1>2788 SAN TOMAS EXPRESSWAY</com:street1><com:city>SANTA CLARA</com:city></issuerAddress>
   <issuerContactPhone>408-486-2000</issuerContactPhone>
   <nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>Teter Timothy S.</nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>
   <relationshipsToIssuer><relationshipToIssuer>Officer</relationshipToIssuer></relationshipsToIssuer></issuerInfo>
  <securitiesInformation><securitiesClassTitle>Common</securitiesClassTitle>
   <brokerOrMarketmakerDetails><name>Charles Schwab &amp; Co., Inc.</name><address><com:city>Westlake</com:city></address></brokerOrMarketmakerDetails>
   <noOfUnitsSold>30463</noOfUnitsSold><aggregateMarketValue>3915374.00</aggregateMarketValue>
   <noOfUnitsOutstanding>24000000000</noOfUnitsOutstanding><approxSaleDate>12/14/2026</approxSaleDate>
   <securitiesExchangeName>NASDAQ</securitiesExchangeName></securitiesInformation>
  <securitiesToBeSold><securitiesClassTitle>Common</securitiesClassTitle><acquiredDate>12/09/2026</acquiredDate>
   <natureOfAcquisitionTransaction>PSU / RSU</natureOfAcquisitionTransaction><nameOfPersonfromWhomAcquired>NVIDIA Corporation</nameOfPersonfromWhomAcquired>
   <isGiftTransaction>N</isGiftTransaction><amountOfSecuritiesAcquired>30463</amountOfSecuritiesAcquired>
   <paymentDate>12/09/2026</paymentDate><natureOfPayment>Equity Compensation</natureOfPayment></securitiesToBeSold>
  <nothingToReportFlagOnSecuritiesSoldInPast3Months>N</nothingToReportFlagOnSecuritiesSoldInPast3Months>
  <securitiesSoldInPast3Months><sellerDetails><name>Teter Timothy S.</name></sellerDetails><securitiesClassTitle>Common</securitiesClassTitle>
   <saleDate>09/21/2026</saleDate><amountOfSecuritiesSold>30460</amountOfSecuritiesSold><grossProceeds>6786532.00</grossProceeds></securitiesSoldInPast3Months>
  <securitiesSoldInPast3Months><sellerDetails><name>Teter Timothy S.</name></sellerDetails><securitiesClassTitle>Common</securitiesClassTitle>
   <saleDate>11/19/2026</saleDate><amountOfSecuritiesSold>30000</amountOfSecuritiesSold><grossProceeds>4542782.00</grossProceeds></securitiesSoldInPast3Months>
  <remarks>SHARES SOLD IN THE HORNE TETER FAMILY LIVING TRUST.</remarks>
  <noticeSignature><noticeDate>12/14/2026</noticeDate><planAdoptionDates><planAdoptionDate>05/22/2026</planAdoptionDate></planAdoptionDates>
   <signature>TIMOTHY S. TETER TTEE</signature></noticeSignature>
 </formData></edgarSubmission>"""

K1111 = """<html><body><p>UNITED STATES SECURITIES AND EXCHANGE COMMISSION</p><p>FORM 8-K</p>
<p>Date of Report (Date of earliest event reported): November 11, 2026</p><p>NVIDIA CORPORATION</p>
<p><b>Item 5.02 Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers.</b></p>
<p>On November 11, 2026, the Board of Directors (the &#8220;Board&#8221;) of NVIDIA Corporation (the &#8220;Company&#8221;) accepted the resignation of Jen-Hsun Huang as President, Chief Executive Officer and a member of the Board, effective immediately.</p>
<p>On November 11, 2026, the Board appointed Colette M. Kress, age 59, as interim Chief Executive Officer while the Board conducts a search for a permanent Chief Executive Officer. Ms. Kress will continue to serve as Executive Vice President and Chief Financial Officer.</p>
<p>Also on November 11, 2026, the Board appointed Harvey C. Jones, age 73, as Chair of the Board. Mr. Jones has served as a member of the Board since 1993 and has been the Managing Partner of Square Wave Ventures since 2004.</p>
<p><b>Item 9.01 Financial Statements and Exhibits.</b></p><p>SIGNATURES</p><p>/s/ Colette M. Kress</p></body></html>"""

K1122 = """<p>Date of Report (Date of earliest event reported): November 22, 2026</p>
<p>Item 5.02 Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers.</p>
<p>On November 22, 2026, the Board of Directors of NVIDIA Corporation reinstated Jen-Hsun Huang as NVIDIA&#8217;s President and Chief Executive Officer and as a member of the Board, effective immediately. Colette M. Kress will continue to serve as Executive Vice President and Chief Financial Officer.</p>
<p>Item 9.01 Financial Statements and Exhibits.</p>"""

K1207 = """<p>Date of Report (Date of earliest event reported): December 7, 2026</p>
<p>Item 5.02(e) Compensatory Arrangements of Certain Officers.</p>
<p>On December 7, 2026, the Compensation Committee approved retention RSU awards with a target value of $15,000,000 for each of Colette M. Kress, Nicholas Parker, Debora Shoquist and Timothy S. Teter, effective December 8, 2026. Ms. Kress also received a $250,000 cash stipend and RSUs with a $20,000,000 target value for her service as interim Chief Executive Officer.</p>
<p>SIGNATURES</p>"""

MORE = [   # other common 8-K wordings, (text, expected (name, action, titles))
    ("On March 3, 2026, John A. Smith notified the Company of his decision to retire as Chief Financial Officer, effective April 1, 2026.",
     ("John A. Smith", "resigned", ["CFO"])),
    ("The Board elected Maria Lopez to the Board of Directors, effective January 5, 2026.", ("Maria Lopez", "elected", ["Director"])),
    ("Jane Q. Public was appointed as the Company's Chief Operating Officer, effective February 2, 2026.", ("Jane Q. Public", "appointed", ["COO"])),
    ("On May 1, 2026, Robert Brown resigned as a member of the Board of Directors.", ("Robert Brown", "resigned", ["Director"])),
    ("The Company announced that it has promoted Ana Silva to Executive Vice President and Chief Operating Officer, effective June 1, 2026.",
     ("Ana Silva", "appointed", ["Executive Vice President", "COO"])),
]


def test_name_key():
    assert sm.name_key("Kress Colette") == sm.name_key("Colette M. Kress") == "colette-kress"
    assert sm.name_key("Huang Jen Hsun") == sm.name_key("Jen-Hsun Huang") == "hsun-huang-jen"
    assert sm.name_key("TIMOTHY S. TETER TTEE") == sm.name_key("Teter Timothy S.") == "teter-timothy"
    assert sm.name_key("Mr. Harvey C. Jones, Jr.") == "harvey-jones"


def test_canon_titles():
    assert sm.canon_titles("President, Chief Executive Officer and a member of the Board") == ["President", "CEO", "Director"]
    assert sm.canon_titles("interim Chief Executive Officer") == ["Interim CEO"]
    assert sm.canon_titles("EVP & Chief Financial Officer") == ["EVP", "CFO"]
    assert sm.canon_titles("Executive Vice President and Chief Financial Officer") == ["Executive Vice President", "CFO"]
    assert sm.canon_titles("Chair of the Board") == ["Chair"]
    assert sm.canon_titles("EVP, General Counsel and Sec") == ["EVP", "General Counsel"]
    assert sm.canon_titles("Principal Accounting Officer") == ["CAO"]
    assert sm.canon_titles("EVP, Operations") == ["EVP, Operations"]
    assert sm.flip_name("Kress Colette") == "Colette Kress" and sm.flip_name("Huang Jen Hsun") == "Jen Hsun Huang"
    assert sm.flip_name("Teter Timothy S.") == "Timothy S. Teter" and sm.flip_name("BlackRock Holdings LLC") == "BlackRock Holdings LLC"


def test_form144_teter():
    x = sm.parse_form144(F144)
    assert x["seller"] == "Teter Timothy S." and x["sellerCik"] == 1696841 and x["relationship"] == ["Officer"]
    assert x["broker"] == "Charles Schwab & Co., Inc." and x["shares"] == 30463 and x["value"] == 3915374.0
    assert x["saleDate"] == "2026-12-14" and x["planDate"] == "2026-05-22" and x["noticeDate"] == "2026-12-14"
    assert x["acquired"][0] == {"date": "2026-12-09", "nature": "PSU / RSU", "from": "NVIDIA Corporation", "shares": 30463.0,
                                "payment": "Equity Compensation", "gift": False}
    assert [(p["date"], p["shares"], p["proceeds"]) for p in x["past3m"]] == [("2026-09-21", 30460.0, 6786532.0), ("2026-11-19", 30000.0, 4542782.0)]
    assert abs(x["price"] - 128.5292) < 1e-3 and "HORNE TETER" in x["remarks"] and x["exchange"] == "NASDAQ"
    assert x["issuerCik"] == 1045810


def test_form144_list():
    sub = {"filings": {"recent": {"form": ["4", "144", "144", "8-K", "144"], "filingDate": ["2026-12-11", "2026-12-14", "2026-12-10", "2026-12-09", "2025-01-01"],
                                  "accessionNumber": ["a", "b", "c", "d", "e"], "primaryDocument": ["x.xml", "xslForm144X01/primary_doc.xml", "p.xml", "k.htm", "old.xml"]}}}
    assert sm.form144_list(sub, date(2026, 12, 17)) == [("2026-12-14", "b", "xslForm144X01/primary_doc.xml"), ("2026-12-10", "c", "p.xml")]


def _ev(html, acc, filed):
    t = sm.html_text(html)
    rd = sm.report_date(t)
    ev, ok = sm.parse_502(t, filed=filed, acc=acc, event_date=rd, company="NVIDIA")
    return [dict(e, acc=acc, filed=filed) for e in ev], ok, rd


def test_502_nvda_resign_interim_chair():
    ev, ok, rd = _ev(K1111, "0001045810-26-000082", "2026-11-12")
    assert ok and rd == "2026-11-11"
    got = [(e["name"], e["action"], e["titles"], e["effective"]) for e in ev]
    assert ("Jen-Hsun Huang", "resigned", ["President", "CEO", "Director"], "2026-11-11") in got
    assert ("Colette M. Kress", "appointed", ["Interim CEO"], "2026-11-11") in got
    assert ("Harvey C. Jones", "appointed", ["Chair"], "2026-11-11") in got
    assert len(ev) == 3                                          # 'will continue to serve' and 'has served' are not changes


def test_502_reinstated_and_comp_only():
    ev, ok, rd = _ev(K1122, "0001045810-26-000090", "2026-11-23")
    assert ok and [(e["name"], e["action"], e["titles"], e["effective"]) for e in ev] == [
        ("Jen-Hsun Huang", "reinstated", ["President", "CEO", "Director"], "2026-11-22")]
    ev, ok, rd = _ev(K1207, "0001045810-26-000100", "2026-12-09")
    assert ok and ev == []                                       # 5.02(e) compensation: recognised, nothing to change


def test_502_other_wordings():
    for text, (name, action, titles) in MORE:
        ev, ok = sm.parse_502("Item 5.02 Departure of Directors. " + text, filed="2026-01-01")
        assert ok, text
        assert (name, action, titles) in [(e["name"], e["action"], e["titles"]) for e in ev], (text, ev)
    ev, ok = sm.parse_502("Item 5.02 Departure of Directors. On June 1, 2026 the Company entered into an amendment to the plan.", filed="2026-06-02")
    assert ev == [] and not ok                                   # unrecognised: kept for review, never guessed
    ev, _ = sm.parse_502("Item 5.02. Effective April 1, 2026, John A. Smith notified the Company of his decision to retire as Chief Financial Officer.", filed="2026-03-03")
    assert ev[0]["effective"] == "2026-04-01"


def test_502_names_are_people_z348():
    """SR-190: 54 of the 1,389 rows on file were 'Her de', 'Neither Mr', 'Sweet’s de' - a sentence about a decision, not a name."""
    for t in ("Her decision not to stand for re-election is not as a result of any disagreement with management.",
              "Ms. Sweet’s decision not to stand for reelection was solely for personal reasons.",
              "Neither Mr. Levitan’s nor Dr. Satchu’s decision not to stand for re-election was a result of any disagreement.",
              "There was no arrangement pursuant to which Ms Gray was appointed as Chief Financial Officer."):
        assert sm.parse_502(t, filed="2026-05-02")[0] == [], t
    ev = lambda t: [(e["name"], e["action"], e["titles"]) for e in sm.parse_502(t, filed="2026-05-02")[0]]      # noqa: E731
    assert ev("On March 3, 2026, Jane Q. Roe notified the Board of Acme that she will not stand for re-election.") == [("Jane Q. Roe", "not standing", ["Director"])]
    assert ev("Maria van der Berg’s decision not to stand for re-election was announced.") == [("Maria van der Berg", "not standing", ["Director"])]
    assert ev("On May 1, 2026, the Board appointed Oscar de la Hoya as Chief Financial Officer, effective June 1, 2026.") == [("Oscar de la Hoya", "appointed", ["CFO"])]


def test_timeline_nvda_kress_profile():
    ev = _ev(K1111, "0001045810-26-000082", "2026-11-12")[0] + _ev(K1122, "0001045810-26-000090", "2026-11-23")[0]
    f4 = [{"owner": "Kress Colette", "ownerCik": 1588670, "role": "EVP & Chief Financial Officer", "date": "2026-12-09", "acc": "x"},
          {"owner": "Teter Timothy S.", "ownerCik": 1696841, "role": "EVP, General Counsel and Sec", "date": "2026-12-14", "acc": "y"},
          {"owner": "Huang Jen Hsun", "ownerCik": 1197647, "role": "director, President and CEO", "date": "2026-12-02", "acc": "z"}]
    x144 = [dict(sm.parse_form144(F144), filed="2026-12-14", acc="0001921094-26-001326")]
    tl = sm.leadership_timeline(ev, f4, x144)
    P = tl["people"]
    k = P["colette-kress"]
    assert k["cik"] == 1588670
    interim = [r for r in k["roles"] if r["title"] == "Interim CEO"][0]
    assert interim["start"] == "2026-11-11" and interim["end"] == "2026-11-22" and interim["status"] == "former" and interim["endInferred"]
    assert any(r["title"] == "CFO" and r["status"] == "reported" and r["source"] == "Form 4" for r in k["roles"])
    h = P["hsun-huang-jen"]
    assert [(r["title"], r["status"], r["start"], r["end"]) for r in h["roles"] if r["source"] == "8-K"] == [
        ("President", "former", None, "2026-11-11"), ("CEO", "former", None, "2026-11-11"), ("Director", "former", None, "2026-11-11"),
        ("President", "current", "2026-11-22", None), ("CEO", "current", "2026-11-22", None), ("Director", "current", "2026-11-22", None)]
    assert P["harvey-jones"]["roles"][0]["title"] == "Chair" and P["harvey-jones"]["roles"][0]["status"] == "current"
    t = P["teter-timothy"]
    assert t["sold144"]["n"] == 1 and t["sold144"]["shares"] == 30463 and t["cik"] == 1696841
    assert {r["title"] for r in t["roles"]} == {"EVP", "General Counsel"}
    assert [c["action"] for c in tl["changes"]][:1] == ["reinstated"] and len(tl["changes"]) == 4


INST = b"""<?xml version="1.0" encoding="utf-8"?>
<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:us-gaap="http://fasb.org/us-gaap/2025"
 xmlns:dei="http://xbrl.sec.gov/dei/2025" xmlns:ecd="http://xbrl.sec.gov/ecd/2025" xmlns:srt="http://fasb.org/srt/2025" xmlns:nvda="http://www.nvidia.com/20261025">
 <context id="Q"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier></entity><period><startDate>2026-07-27</startDate><endDate>2026-10-25</endDate></period></context>
 <context id="QP"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier></entity><period><startDate>2025-07-28</startDate><endDate>2025-10-26</endDate></period></context>
 <context id="YTD"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier></entity><period><startDate>2026-01-26</startDate><endDate>2026-10-25</endDate></period></context>
 <context id="I"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier></entity><period><instant>2026-10-25</instant></period></context>
 <context id="QDC"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier><segment><xbrldi:explicitMember dimension="srt:ProductOrServiceAxis">nvda:DataCenterMember</xbrldi:explicitMember></segment></entity><period><startDate>2026-07-27</startDate><endDate>2026-10-25</endDate></period></context>
 <context id="QPDC"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier><segment><xbrldi:explicitMember dimension="srt:ProductOrServiceAxis">nvda:DataCenterMember</xbrldi:explicitMember></segment></entity><period><startDate>2025-07-28</startDate><endDate>2025-10-26</endDate></period></context>
 <context id="QEC"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier><segment><xbrldi:explicitMember dimension="srt:ProductOrServiceAxis">nvda:EdgeComputingMember</xbrldi:explicitMember></segment></entity><period><startDate>2026-07-27</startDate><endDate>2026-10-25</endDate></period></context>
 <context id="QCA"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier><segment><xbrldi:explicitMember dimension="us-gaap:ConcentrationRiskByBenchmarkAxis">us-gaap:RevenueFromContractWithCustomerMember</xbrldi:explicitMember><xbrldi:explicitMember dimension="srt:MajorCustomersAxis">nvda:CustomerAMember</xbrldi:explicitMember></segment></entity><period><startDate>2026-07-27</startDate><endDate>2026-10-25</endDate></period></context>
 <context id="PL"><entity><identifier scheme="http://www.sec.gov/CIK">0001045810</identifier><segment><xbrldi:explicitMember dimension="ecd:IndividualAxis">nvda:MelissaLoraMember</xbrldi:explicitMember></segment></entity><period><startDate>2026-07-27</startDate><endDate>2026-10-25</endDate></period></context>
 <dei:DocumentType contextRef="Q">10-Q</dei:DocumentType><dei:DocumentPeriodEndDate contextRef="Q">2026-10-25</dei:DocumentPeriodEndDate>
 <dei:DocumentFiscalYearFocus contextRef="Q">2027</dei:DocumentFiscalYearFocus><dei:DocumentFiscalPeriodFocus contextRef="Q">Q3</dei:DocumentFiscalPeriodFocus>
 <dei:EntityCommonStockSharesOutstanding contextRef="I" decimals="-6">24300000000</dei:EntityCommonStockSharesOutstanding>
 <us-gaap:Revenues contextRef="Q" unitRef="usd" decimals="-6">115844000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="QP" unitRef="usd" decimals="-6">57006000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="QDC" unitRef="usd" decimals="-6">107610000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="QPDC" unitRef="usd" decimals="-6">51215000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="QEC" unitRef="usd" decimals="-6">8234000000</us-gaap:Revenues>
 <us-gaap:GrossProfit contextRef="Q" unitRef="usd" decimals="-6">86676000000</us-gaap:GrossProfit>
 <us-gaap:OperatingIncomeLoss contextRef="Q" unitRef="usd" decimals="-6">77520000000</us-gaap:OperatingIncomeLoss>
 <us-gaap:NetIncomeLoss contextRef="Q" unitRef="usd" decimals="-6">65287000000</us-gaap:NetIncomeLoss>
 <us-gaap:NetIncomeLoss contextRef="QP" unitRef="usd" decimals="-6">31910000000</us-gaap:NetIncomeLoss>
 <us-gaap:EarningsPerShareDiluted contextRef="Q" unitRef="usdPerShare" decimals="2">2.70</us-gaap:EarningsPerShareDiluted>
 <us-gaap:NetCashProvidedByUsedInOperatingActivities contextRef="YTD" unitRef="usd" decimals="-6">122675000000</us-gaap:NetCashProvidedByUsedInOperatingActivities>
 <us-gaap:StockRepurchasedDuringPeriodShares contextRef="Q" unitRef="shares" decimals="-6">100000000</us-gaap:StockRepurchasedDuringPeriodShares>
 <us-gaap:StockRepurchasedDuringPeriodValue contextRef="Q" unitRef="usd" decimals="-6">22212000000</us-gaap:StockRepurchasedDuringPeriodValue>
 <us-gaap:StockRepurchaseProgramRemainingAuthorizedRepurchaseAmount1 contextRef="I" unitRef="usd" decimals="-8">227300000000</us-gaap:StockRepurchaseProgramRemainingAuthorizedRepurchaseAmount1>
 <us-gaap:CashAndCashEquivalentsAtCarryingValue contextRef="I" unitRef="usd" decimals="-6">29089000000</us-gaap:CashAndCashEquivalentsAtCarryingValue>
 <us-gaap:LongTermDebtNoncurrent contextRef="I" unitRef="usd" decimals="-6">32371000000</us-gaap:LongTermDebtNoncurrent>
 <us-gaap:CommonStockDividendsPerShareDeclared contextRef="Q" unitRef="usdPerShare" decimals="2">0.25</us-gaap:CommonStockDividendsPerShareDeclared>
 <us-gaap:ConcentrationRiskPercentage1 contextRef="QCA" unitRef="pure" decimals="2">0.14</us-gaap:ConcentrationRiskPercentage1>
 <ecd:TrdArrIndName contextRef="PL">Melissa Lora</ecd:TrdArrIndName>
 <ecd:TrdArrIndTitle contextRef="PL">Director</ecd:TrdArrIndTitle>
 <ecd:Rule10b51ArrAdoptedFlag contextRef="PL">true</ecd:Rule10b51ArrAdoptedFlag>
 <ecd:TrdArrAdoptionDate contextRef="PL">9/11/2026</ecd:TrdArrAdoptionDate>
 <ecd:TrdArrExpirationDate contextRef="PL">9/7/2027</ecd:TrdArrExpirationDate>
 <ecd:TrdArrSecuritiesAggAvailAmt contextRef="PL" unitRef="shares" decimals="INF">1044</ecd:TrdArrSecuritiesAggAvailAmt>
 <us-gaap:SubsequentEventsTextBlock contextRef="YTD">&lt;div&gt;&lt;p&gt;In November 2026, one non-marketable equity security had an estimated unrealized gain of $12.7 billion based on an observable transaction.&lt;/p&gt;&lt;/div&gt;</us-gaap:SubsequentEventsTextBlock>
</xbrl>"""


def test_instance_10q():
    d = sm.parse_instance(INST)
    assert d["form"] == "10-Q" and d["period"] == "2026-10-25" and d["fp"] == "Q3" and d["shares"] == 24.3e9
    q = d["quarter"]
    assert q["revenue"] == 115844e6 and q["netIncome"] == 65287e6 and q["epsDiluted"] == 2.70 and q["dps"] == 0.25
    assert q["grossMargin"] == 74.82 and q["revenueYoY"] == 103.21 and q["operatingCashFlowYtd"] == 122675e6
    assert q["buybackShares"] == 100e6 and q["buybackValue"] == 22212e6 and d["prior"]["revenue"] == 57006e6
    assert d["balance"] == {"buybackLeft": 227.3e9, "cash": 29089e6, "longTermDebt": 32371e6}
    dc = d["split"]["product"][0]
    assert dc["label"] == "Data Center" and dc["value"] == 107610e6 and dc["yoy"] == 110.11 and dc["share"] == 92.89
    assert d["split"]["product"][1]["label"] == "Edge Computing"
    assert d["concentration"] == [{"customer": "Customer A", "of": "Revenue From Contract With Customer", "pct": 14.0}]
    p = d["plans"][0]
    assert (p["name"], p["title"], p["adopted"], p["expires"], p["shares"], p["action"], p["rule"]) == (
        "Melissa Lora", "Director", "2026-09-11", "2027-09-07", 1044.0, "adopted", "Rule 10b5-1")
    assert d["text"]["subsequentEvents"].startswith("In November 2026, one non-marketable equity security")
    assert sm.instance_name("nvda-20261025.htm") == "nvda-20261025_htm.xml" and sm.instance_name("x.txt") is None


def test_read_more_end_to_end_and_people():
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "NVIDIA CORP", "filings": {"recent": {
        "form": ["144", "10-Q", "8-K", "8-K", "8-K", "8-K", "4"],
        "filingDate": ["2026-12-14", "2026-12-09", "2026-12-09", "2026-11-23", "2026-11-17", "2026-11-12", "2026-12-11"],
        "reportDate": ["", "2026-10-25", "2026-12-07", "2026-11-22", "2026-11-17", "2026-11-11", "2026-12-09"],
        "accessionNumber": ["0001921094-26-001326", "0001045810-26-000101", "0001045810-26-000100", "0001045810-26-000090",
                            "0001045810-26-000088", "0001045810-26-000082", "0001588670-26-000018"],
        "primaryDocument": ["xslForm144X01/primary_doc.xml", "nvda-20261025.htm", "nvda-20261207.htm", "nvda-20261122.htm",
                            "nvda-20261117.htm", "nvda-20261111.htm", "xslF345X05/form4.xml"],
        "items": ["", "", "5.02", "5.02,9.01", "2.02,9.01", "5.02,9.01", ""]}}}
    pages = {"000192109426001326/primary_doc.xml": F144, "000104581026000101/nvda-20261025_htm.xml": INST,
             "000104581026000100/nvda-20261207.htm": K1207.encode(), "000104581026000090/nvda-20261122.htm": K1122.encode(),
             "000104581026000082/nvda-20261111.htm": K1111.encode()}
    asked = []

    def fetch(u):
        asked.append(u)
        for k, v in pages.items():
            if u.endswith(k):
                return v
        raise OSError("404 " + u)
    doc = {"ticker": "NVDA", "insiderTx": [{"date": "2026-12-09", "code": "F", "shares": 40740.0, "price": 129.86, "ad": "D",
                                            "owner": "Kress Colette", "role": "EVP & Chief Financial Officer", "ownerCik": 1588670}]}
    budget = {"f144": 10, "k502": 10, "periodic": 2}
    assert fs.read_more("NVDA", 1045810, sub, doc, today, budget, fetch=fetch, company="NVIDIA")
    assert budget == {"f144": 9, "k502": 7, "periodic": 1} and not any("nvda-20261117" in u for u in asked)   # 2.02 not read
    assert doc["form144"][0]["seller"] == "Teter Timothy S." and doc["form144"][0]["acc"] == "0001921094-26-001326"
    assert len(doc["k502"]) == 4 and doc["k502Review"] == []
    assert doc["periodic"]["quarter"]["revenue"] == 115844e6 and doc["periodic"]["acc"] == "0001045810-26-000101"
    k = doc["leadership"]["people"]["colette-kress"]
    assert [(r["title"], r["start"], r["end"]) for r in k["roles"] if r["title"] == "Interim CEO"] == [("Interim CEO", "2026-11-11", "2026-11-22")]
    assert any(r["title"] == "CFO" for r in k["roles"]) and k["cik"] == 1588670
    ml = [p for p in doc["leadership"]["people"].values() if p["name"] == "Melissa Lora"][0]
    assert ml["plans"][0]["adopted"] == "2026-09-11" and ml["roles"] == [{"title": "Director", "kind": "director", "status": "reported", "start": None,
                                                                           "end": None, "source": "10-Q", "asOf": "2026-09-11"}]
    at = doc["leadershipAt"]
    n = len(asked)
    assert not fs.read_more("NVDA", 1045810, sub, doc, today, budget, fetch=fetch, company="NVIDIA")   # each filing once
    assert len(asked) == n and doc["leadershipAt"] == at                                                  # unchanged: no new stamp
    ppl = fs.people_index({"NVDA": doc})
    assert ppl["colette-kress"]["c"] == 1588670 and ["NVDA", "Interim CEO", "former", "2026-11-11", "2026-11-22", "8-K"] in ppl["colette-kress"]["r"]
    assert ppl["teter-timothy"]["s144"] == [["NVDA", 1, 3915374]]


def test_leadership_sync_rows_and_calls():
    import fetch_sec as fs
    import sec_leadership_sync as sy
    today = date(2026, 12, 17)
    ev = _ev(K1111, "0001045810-26-000082", "2026-11-12")[0] + _ev(K1122, "0001045810-26-000090", "2026-11-23")[0]
    doc = {"ticker": "NVDA", "cik": 1045810, "k502": ev, "form144": [dict(sm.parse_form144(F144), filed="2026-12-14", acc="0001921094-26-001326")],
           "periodic": dict(sm.parse_instance(INST), acc="0001045810-26-000101", filed="2026-12-09", formFiled="10-Q", url="u"),
           "k502Review": [{"acc": "r1", "filed": "2026-06-02", "excerpt": "Item 5.02 ..."}], "leadershipAt": "2026-12-18T00:00:00Z"}
    doc["leadership"] = sm.leadership_timeline(ev, [{"owner": "Kress Colette", "ownerCik": 1588670, "role": "EVP & Chief Financial Officer", "date": "2026-12-09"}],
                                               doc["form144"], doc["periodic"]["plans"], today)
    r = sy.rows_for("NVDA", doc)
    keys = {x["person_key"] for x in r["leadership_people"]}
    assert {"colette-kress", "hsun-huang-jen", "harvey-jones", "teter-timothy", "lora-melissa"} <= keys
    assert len(r["leadership_events"]) == 4 and r["leadership_events"][0]["url"].startswith("https://www.sec.gov/Archives/edgar/data/1045810/")
    ic = [x for x in r["leadership_roles"] if x["role_id"] == "NVDA|colette-kress|Interim CEO|2026-11-11"][0]
    assert ic["status"] == "former" and ic["end_date"] == "2026-11-22" and ic["end_inferred"] and ic["source"] == "8-K"
    assert r["insider_sales_144"][0]["person_key"] == "teter-timothy" and r["insider_sales_144"][0]["plan_date"] == "2026-05-22"
    assert r["sec_filing_digest"][0]["digest"]["quarter"]["revenue"] == 115844e6 and r["leadership_review"][0]["acc"] == "r1"
    json.dumps(r)                                             # everything serialisable

    class DB:
        def __init__(self, have):
            self.calls, self.have = [], have

        def upsert(self, table, rows, key):
            self.calls.append(("up", table, len(rows), key))

        def delete(self, table, q):
            self.calls.append(("del", table, q))

        def select(self, table, q):
            self.calls.append(("get", table, q))
            return self.have.get(table, [])
    keep_roles = [x["role_id"] for x in r["leadership_roles"]]
    keep_ev = [x["event_id"] for x in r["leadership_events"]]
    have = {"leadership_roles": [{"role_id": i} for i in keep_roles] + [{"role_id": "NVDA|kress-colette|Senior Vice President|-"},
                                                                         {"role_id": "NVDA|x-y|CEO, Old Unit|-"}],
            "leadership_events": [{"event_id": i, "acc": "0001045810-26-000082"} for i in keep_ev]
            + [{"event_id": "0001045810-26-000082|kress-colette|appointed|Interim CEO", "acc": "0001045810-26-000082"},
               {"event_id": "0000000000-19-000001|someone|resigned|CFO", "acc": "0000000000-19-000001"}]}   # a filing no longer held
    db = DB(have)
    n, tick = sy.sync({"NVDA": doc, "OLD": {"ticker": "OLD", "leadershipAt": "2026-01-01T00:00:00Z"}}, db, since="2026-12-17T00:00:00Z")
    assert tick == ["NVDA"] and n["leadership_events"] == 4 and n["insider_sales_144"] == 1
    order = [c[1] for c in db.calls if c[0] == "up"]
    assert order[0] == "leadership_people" and order.index("leadership_roles") < order.index("leadership_events")
    # z267: read first, then only the stale ids - quoted and URL-encoded (spaces / commas sent raw failed every cleanup)
    g = [c for c in db.calls if c[0] == "get"]
    assert g[0] == ("get", "leadership_roles", "ticker=eq.NVDA&select=role_id&limit=10000")
    dl = [c for c in db.calls if c[0] == "del" and c[1] == "leadership_roles"]
    assert len(dl) == 1 and dl[0][2] == ("ticker=eq.NVDA&role_id=in.(%22NVDA%7Ckress-colette%7CSenior%20Vice%20President%7C-%22,"
                                         "%22NVDA%7Cx-y%7CCEO%2C%20Old%20Unit%7C-%22)"), dl
    assert " " not in dl[0][2] and all(ord(ch) > 32 for ch in dl[0][2])
    de = [c for c in db.calls if c[0] == "del" and c[1] == "leadership_events"]          # z264: same filing, old titles
    assert len(de) == 1 and "kress-colette%7Cappointed%7CInterim%20CEO" in de[0][2] and "0000000000-19-000001" not in de[0][2], de
    import urllib.parse as up                                       # the encoded list reads back as PostgREST's quoted list
    assert up.unquote(dl[0][2].split("in.", 1)[1]) == '("NVDA|kress-colette|Senior Vice President|-","NVDA|x-y|CEO, Old Unit|-")'
    assert len(sy._chunks(["x" * 300] * 30)) > 1 and all(sum(len(e) + 1 for e in ch) <= 1800 for ch in sy._chunks(["x" * 300] * 30))



def test_z267_one_full_cleanup_pass():
    """Every cleanup since z219 had failed (raw spaces in the URL), so the first run with z267 syncs every company once."""
    import os
    import tempfile
    from pathlib import Path
    import sec_leadership_sync as sy
    td = Path(tempfile.mkdtemp())
    state0, sec0, sync0 = sy.STATE, sy.SEC, sy.sync
    env0 = {k: os.environ.get(k) for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE", "SEC_SYNC_ALL")}
    seen = []
    try:
        sy.STATE, sy.SEC = td / "_sync.json", td
        (td / "A.json").write_text(json.dumps({"ticker": "A", "leadershipAt": "2026-01-01T00:00:00Z"}))
        sy.STATE.write_text(json.dumps({"at": "2026-12-20T00:00:00Z"}))
        sy.sync = lambda docs, db, since=None, all_=False: (seen.append(since), ({}, list(docs)))[1]
        os.environ.update(SUPABASE_URL="https://x.supabase.co", SUPABASE_SERVICE_ROLE="k")
        os.environ.pop("SEC_SYNC_ALL", None)
        sy.main()
        assert seen[-1] is None and json.loads(sy.STATE.read_text())["cleanupV"] == sy.CLEANUP_V
        sy.main()
        assert seen[-1] is not None                                    # then only the companies that changed
    finally:
        sy.STATE, sy.SEC, sy.sync = state0, sec0, sync0
        for k, v in env0.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_z264_unit_heads_keep_their_unit():
    """12-22: 49 companies had 2+ Form 4 'CEOs' - BA four (Ortberg and the BDS / BGS / BCA unit heads)."""
    c = sm.canon_titles
    assert c("EVP, Pres. & CEO, BDS", ["BOEING CO"]) == ["EVP", "President, BDS", "CEO, BDS"]
    assert c("director, President & CEO", ["BOEING CO"]) == ["Director", "President", "CEO"]
    assert c("Chief Executive Officer, Optum") == ["CEO, Optum"]
    assert c("CEO-Americas") == ["CEO, Americas"] and c("Chief Executive Officer-EMEA") == ["CEO, EMEA"]
    assert c("CEO of Business Group", ["ALIBABA GROUP HOLDING LTD"]) == ["CEO, Business Group"]
    assert c("PrimeLending President and CEO") == ["President, PrimeLending", "CEO, PrimeLending"]
    assert c("Hilltop Securities CEO") == ["CEO, Hilltop Securities"]
    assert c("Co-Pres.& CEO, Markel Ventures", ["MARKEL GROUP INC."]) == ["President, Markel Ventures", "CEO, Markel Ventures"]
    assert c("SVP, COS to the Chairman & CEO") == ["SVP", "Chief of Staff"]          # a chief of staff, not the CEO
    # not units: the company itself, a filing word, a group-wide title
    assert c("director, Chief Executive Officer, 10% owner") == ["Director", "CEO"]
    assert c("President and Chief Executive Officer of the Company") == ["President", "CEO"]
    assert c("Chief Executive Officer of The Boeing Company", ["BOEING CO"]) == ["CEO"]
    assert c("Executive Vice President and Chief Executive Officer of Boeing Global Services", ["BOEING CO"]) == \
        ["Executive Vice President", "CEO, Boeing Global Services"]
    assert c("Group Chief Executive Officer") == ["CEO"] and c("interim Chief Executive Officer") == ["Interim CEO"]
    assert c("CEO, PEO") == ["CEO"] and c("director, CEO & PRESIDENT") == ["Director", "CEO", "President"]
    assert "CEO, BDS" not in sm.UNIQUE and sm.base_title("Interim CEO, Optum") == "CEO, Optum"
    # 12-22 corpus checks: titles, qualifiers and the company's own names are not units
    assert c("Exec. Advisor to CEO") == [] and c("SVP, Senior Advisor to the CEO") == ["SVP, Senior Advisor"]
    assert c("Sr. V.P. CFO") == ["CFO"] and c("EVP - Chief Financial Officer") == ["CFO"] and c("EVP: CFO") == ["CFO"]
    assert c("Contracted CEO") == ["CEO"] and c("COO-Designate") == ["COO"] and c("CHIEF FINANCIAL OFFICER (PAO)") == ["CFO"]
    assert c("director, President & CEO, Co-Founder, 10% owner") == ["Director", "President", "CEO"]
    assert c("EVP, Pres, GM, Server") == ["EVP", "President, Server"] and c("EVP, Pres GM Networking") == ["EVP", "President, Networking"]
    assert c("V Chair & Pres Strategic Grwth") == ["Vice Chair", "President, Strategic Grwth"] and c("Vice Chairman") == ["Vice Chair"]
    assert c("EVP AND GROUP PRESIDENT") == ["EVP", "President, Group"] and c("Group President, Americas") == ["President, Americas"]
    assert c("President of CFR", {"names": ["CULLEN/FROST BANKERS, INC.", "CFR"]}) == ["President"]
    assert c("director, President & CEO, Caleres", {"names": ["CALERES INC", "CAL"]}) == ["Director", "President", "CEO"]
    assert c("CEO of Tempur Sealy", {"names": ["Somnigroup International Inc.", "SGI"], "former": ["TEMPUR SEALY INTERNATIONAL, INC."]}) == ["CEO"]
    assert c("EVP and CEO of Reinsurance", {"names": ["EVEREST GROUP, LTD.", "EG"], "former": ["EVEREST REINSURANCE GROUP LTD"]}) == \
        ["EVP", "CEO, Reinsurance"]
    assert c("Chief Executive Officer,  UHC", {"names": ["UNITEDHEALTH GROUP INC", "UNH"], "former": ["UNITED HEALTHCARE CORP"]}) == ["CEO, UHC"]
    assert c("Co-Chair and Chief Operating Officer, Warner Chappell Music, Inc.", {"names": ["Warner Music Group Corp."]}) == \
        ["Chair, Warner Chappell Music", "COO, Warner Chappell Music"]
    assert c("President and CEO of the Corporation and the Bank and as a member of the Boards") == ["President", "CEO", "Director"]


def test_z264_timeline_unit_heads_and_the_director_rule():
    f4 = [{"owner": "HEMSLEY STEPHEN J", "role": "director, CEO, UHG", "date": "2026-12-15"},
          {"owner": "Conway Patrick Hugh", "role": "Chief Executive Officer, Optum", "date": "2026-12-15"},
          {"owner": "Noel Timothy John", "role": "Chief Executive Officer,  UHC", "date": "2026-12-15"}]
    lead = sm.leadership_timeline([], f4, [], None, date(2026, 12, 22), entity=["UNITEDHEALTH GROUP INC"])
    roles = {p["name"]: [r["title"] for r in p["roles"]] for p in lead["people"].values()}
    assert roles["Stephen J. Hemsley"] == ["Director", "CEO"], roles                 # the director among the unit heads
    assert roles["Patrick Hugh Conway"] == ["CEO, Optum"] and roles["Timothy John Noel"] == ["CEO, UHC"], roles
    hem = next(p for p in lead["people"].values() if p["name"] == "Stephen J. Hemsley")
    assert next(r for r in hem["roles"] if r["title"] == "CEO")["unitAsFiled"] == "UHG"
    # Boeing: the plain CEO is there - the unit heads stay unit heads
    f4b = [{"owner": "Ortberg Robert Kelly", "role": "director, President & CEO", "date": "2026-12-01"},
           {"owner": "Pope Stephanie F", "role": "EVP, Pres. & CEO, BCA", "date": "2026-12-01"}]
    lead = sm.leadership_timeline([], f4b, [], None, date(2026, 12, 22), entity=["BOEING CO"])
    roles = {p["name"]: [r["title"] for r in p["roles"]] for p in lead["people"].values()}
    assert roles == {"Robert Kelly Ortberg": ["Director", "President", "CEO"], "Stephanie F. Pope": ["EVP", "President, BCA", "CEO, BCA"]}, roles


def test_z264_an_8k_naming_a_unit_head():
    text = ("Item 5.02 Departure of Directors or Certain Officers. On December 1, 2026, Stephanie Pope resigned as Executive "
            "Vice President and Chief Executive Officer of Boeing Commercial Airplanes, effective December 31, 2026.")
    ev, ok = sm.parse_502(text, filed="2026-12-02", acc="0000012927-26-000099", company="BOEING", entity=["BOEING CO"])
    hit = [e for e in ev if e["key"] == sm.name_key("Stephanie Pope")]
    assert hit and all("CEO" != t for e in hit for t in e["titles"]), ev
    assert any(t == "CEO, Boeing Commercial Airplanes" for e in hit for t in e["titles"]), ev
    # a second appointee's clause is not the first one's title; a title runs past 'U.S.'; 'upon' ends it
    ev, _ = sm.parse_502("On July 15, 2025, Marvell Technology, Inc. promoted Chris Koopmans to President and Chief Operating "
                         "Officer and Sandeep Bharathi to President, Data Center Group.", entity={"names": ["MARVELL TECHNOLOGY, INC."]})
    assert [(e["name"], e["titles"]) for e in ev][:1] == [("Chris Koopmans", ["President", "COO"])], ev
    ev, _ = sm.parse_502("On November 1, 2026, the Company appointed David Guggina as Executive Vice President, President and "
                         "Chief Executive Officer, Walmart U.S.", entity={"names": ["Walmart Inc.", "WMT"]})
    assert ev and ev[0]["titles"] == ["Executive Vice President", "President, Walmart U.S", "CEO, Walmart U.S"], ev
    ev, _ = sm.parse_502("Effective March 3, 2025, Linda McMahon resigned from the Board, upon her confirmation by the U.S. Senate "
                         "as Secretary of the U.S. Department of Education.")
    assert ev and ev[0]["titles"] == ["Director"], ev

# ------------------------------------------------------------------------------------------------- z277: pay sentences
# NVIDIA's 8-K 0001045810-26-000100 (event 12-07, filed 12-09), Item 5.02 as it reads on EDGAR (copied 12-23 through a
# browser - not the shortened K1207 above): a compensation-only 5.02(e) that gives the reason for the 11-11 resignation.
K1207_REAL = """<div>Date of Report (Date of earliest event reported): <b>December 7, 2026</b></div><div>NVIDIA CORPORATION</div>
<div>Item 5.02. Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers.</div>
<div>(e)</div>
<div>On December 7, 2026, the Compensation Committee, or the Committee, of the Board of Directors of NVIDIA Corporation, or the Company, approved certain compensation changes for the Company’s executive officers, as described below.</div>
<div>Chief Executive Officer Compensation</div>
<div>Jen-Hsun Huang, the Company’s President and Chief Executive Officer, resigned on November 11, 2026 due to his violations of the Company’s Code of Conduct and Conflict of Interest Policy. Upon his resignation, Mr. Huang forfeited all equity awards that were unvested, valued at approximately $189 million based on the Company’s closing stock price on November 11, 2026, assuming maximum achievement of associated corporate performance goals.</div>
<div>After Mr. Huang’s reinstatement as the Company’s President and Chief Executive Officer, the Committee determined, and Mr. Huang agreed, to reduce his annual base salary to $1 (after deductions for amounts necessary to cover employee benefit contributions), and that he will not participate in any cash incentive plan, through the end of the Company’s fiscal year 2028, or Fiscal 2028, nor receive any new equity awards during the Fiscal 2028 annual executive compensation process expected in March 2027.</div>
<div>Other Executive Officer Retention Awards</div>
<div>The Committee approved the grant, effective December 8, 2026, of retention awards of restricted stock units, or RSUs, under the Company’s Amended and Restated 2007 Equity Incentive Plan, or the Plan, to each executive officer set forth below, vesting quarterly over a two-year period, subject to the executive officer’s continuous service to the Company through each applicable vesting date. The awards are intended to support leadership team continuity and consistent execution of the Company’s strategic and operating priorities.</div>
<table><tr><td>Executive Officer</td><td></td><td>Retention RSU Target Value</td></tr>
<tr><td><div>Colette M. Kress</div><div>Executive Vice President and Chief Financial Officer</div></td><td></td><td>$15,000,000</td></tr>
<tr><td><div>Nicholas Parker</div><div>Chief Commercial Officer</div></td><td></td><td>$15,000,000</td></tr>
<tr><td><div>Debora Shoquist</div><div>Executive Vice President, Operations</div></td><td></td><td>$15,000,000</td></tr>
<tr><td><div>Timothy S. Teter</div><div>Executive Vice President, General Counsel and Secretary</div></td><td></td><td>$15,000,000</td></tr></table>
<div>Interim Chief Executive Officer Compensation</div>
<div>In recognition of the significant additional responsibilities assumed by Ms. Kress during her tenure as the Company’s Interim Chief Executive Officer in November 2026, the Committee determined that Ms. Kress would also receive (i) a cash stipend of $250,000 and, (ii) effective December 8, 2026, a grant of RSUs under the Plan with a target value of $20,000,000, vesting quarterly over a two-year period, subject to Ms. Kress’s continuous service to the Company through each applicable vesting date.</div>
<div>SIGNATURE</div><div>Pursuant to the requirements of the Securities Exchange Act of 1934, the registrant has duly caused this report to be signed on its behalf by the undersigned hereunto duly authorized.</div>
"""

# Real 5.02 wording read on EDGAR 12-23 with nothing to keep: Fastly 0001517413-26-000343 (a retirement + transition
# agreement), NIKE 0000320187-26-000211 (a director resigns, 'not because of a disagreement').
FSLY_1030 = """<div>Item 5.02. Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers.</div>
<div>Retirement of President, Go to Market</div>
<div>On October 30, 2026, Scott R. Lovett notified Fastly, Inc. (the “Company”) of his planned retirement as the Company's President, Go to Market, on a date to be determined during 2027.</div>
<div>During this period, Mr. Lovett will continue to receive his annual base salary of $450,000, remain eligible to earn commissions under the Company’s Global Sales Compensation Plan with a target annual commission amount of $450,000, and remain eligible for the Company’s employee benefits, but will not be eligible for any new equity awards.</div>
<div>Following the Retirement Date (or, if earlier, a termination of his employment without “cause” or his resignation for “good reason”), Mr. Lovett will serve as a non-employee Senior Advisor during a consulting period (the “Consulting Period”), through June 30, 2027 (the “Initial Consulting End Date”), or such later date as may be agreed to in writing.</div>
<div>Mr. Lovett will continue to vest in his outstanding equity awards in accordance with their existing vesting schedules through the Consulting Period End Date.</div>
<div>In addition, if a Change in Control (as defined in the Company's 2022 Change in Control and Severance Benefit Plan (the “Severance Plan”)) occurs (i) at any time prior to the Retirement Date, or (ii) within three months following a termination of Mr. Lovett’s employment by the Company without “cause” or by Mr. Lovett for “good reason” (each as defined in the Severance Plan) prior to the Retirement Date, 100% of Mr. Lovett’s then-unvested equity awards will vest, with any performance-based vesting conditions deemed achieved at the greater of target level and actual performance.</div>
<div>Item 7.01. Regulation FD Disclosure.</div>"""
NKE_1113 = """<div>Item 5.02. Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers</div>
<div>On November 13, 2026, Mónica Gil notified NIKE, Inc. (the “Company”) of her decision to resign as a member of the Board of Directors of the Company (the “Board”) and the Compensation Committee of the Board, effective November 19, 2026. In connection with Ms. Gil’s resignation, the size of the Board will decrease to eleven directors, effective November 19, 2026. Ms. Gil was a director in good standing, and her decision to resign is not because of a disagreement with the Company or the Board on any matter relating to the Company’s operations, policies, or practices.</div>
<div>SIGNATURES</div>"""


def _kinds(text, item=False):
    return [p["kind"] for p in sm.pay_502(text, item=item)]


def test_z277_nvda_1209_real():
    text = sm.html_text(K1207_REAL)
    ev, ok = sm.parse_502(text, filed="2026-12-09", acc="0001045810-26-000100", event_date="2026-12-07", company="NVIDIA")
    assert ok and ev == []                                   # recognised, no one changed - before z277 its text was dropped
    pay = {p["kind"]: p["sentence"] for p in sm.pay_502(text)}
    assert list(pay) == ["pay_cut", "forfeit", "retention", "conduct"], pay
    assert pay["conduct"].startswith("Jen-Hsun Huang, the Company’s President and Chief Executive Officer, resigned on November 11, 2026 "
                                     "due to his violations of the Company’s Code of Conduct"), pay["conduct"]
    assert pay["forfeit"].startswith("Upon his resignation, Mr. Huang forfeited all equity awards that were unvested"), pay["forfeit"]
    assert "reduce his annual base salary to $1" in pay["pay_cut"], pay["pay_cut"]
    assert pay["retention"].startswith("The Committee approved the grant, effective December 8, 2026, of retention awards"), pay["retention"]
    assert all(len(v) <= 300 for v in pay.values())


def test_z277_real_filings_with_nothing_to_keep():
    assert _kinds(sm.html_text(FSLY_1030), item=True) == []     # a retiring officer's terms are not a pay cut
    assert _kinds(sm.html_text(NKE_1113), item=True) == []      # 'not because of a disagreement'
    assert sm.conduct_hit("Ms. Gil was a director in good standing, and her decision to resign is not because of a disagreement") is None


def test_z277_terms_are_not_events():
    for s in ["In the event of a termination for cause, all unvested awards will be forfeited.",
              "If Mr. Smith's employment is terminated for Cause, he will forfeit all unvested equity awards.",
              "The RSUs are subject to forfeiture if Ms. Lee resigns before the first anniversary of the grant date.",
              "All awards are subject to the Company's Compensation Recovery Policy.",
              "The Policy provides for the recovery of erroneously awarded incentive-based compensation in the event of an accounting restatement.",
              "On December 1, 2023, the Board adopted a Compensation Recovery Policy, which requires the recovery of erroneously awarded compensation.",
              "Had Mr. Smith been terminated for cause, he would have forfeited his unvested awards.",
              "Any unvested RSUs will be forfeited upon a termination of employment.",
              "In connection with his appointment, Mr. Park will receive a sign-on retention bonus of $500,000.",
              "Other Executive Officer Retention Awards",
              "Mr. Smith repaid the outstanding principal of the loan.",
              "Mr. Smith has returned to the Company as Chief Financial Officer and will receive an annual base salary of $600,000.",
              "The Company will reimburse Mr. Smith for legal fees up to $25,000."]:
        assert _kinds(s) == [], (s, _kinds(s))


def test_z277_events():
    cases = [
        ("On June 2, 2026, the Compensation Committee determined to seek recovery of $2.4 million of incentive compensation paid to "
         "Mr. Smith under the Company's Compensation Recovery Policy.", ["clawback"]),
        ("Mr. Smith has agreed to repay $1.2 million of his fiscal 2025 annual bonus.", ["clawback"]),
        ("The Committee exercised its discretion under the Clawback Policy to cancel 25,000 of Mr. Smith's unvested PSUs.", ["clawback"]),
        ("The Committee determined that recovery of the erroneously awarded compensation from Ms. Lee would be impracticable because "
         "the direct costs would exceed the amount to be recovered.", ["clawback_waived"]),
        ("The Company will not seek recovery of any compensation previously paid to Mr. Smith.", ["clawback_waived"]),
        ("The Board waived the forfeiture of Mr. Smith's unvested equity awards.", ["forfeit_waived"]),
        ("The Board reduced Mr. Smith's target bonus by 50% for fiscal 2026.", ["pay_cut"]),
        ("Ms. Lee voluntarily forfeited her fiscal 2026 annual cash bonus.", ["forfeit_voluntary"]),
        ("Mr. Smith requested that the Committee reduce his 2026 annual incentive payout to zero.", ["forfeit_voluntary"]),
        ("On May 1, 2026, Mr. Smith forfeited 10,000 unvested RSUs.", ["forfeit"]),
        ("The Committee approved a special one-time retention award of 50,000 RSUs to Ms. Lee.", ["retention"]),
        ("On May 3, 2026, the Board terminated Mr. Smith's employment for cause following an investigation by the Audit Committee.", ["conduct"]),
        ("Mr. Smith resigned not for personal reasons but due to violations of the Company's insider trading policy.", ["conduct"]),
    ]
    for s, exp in cases:
        assert _kinds(s) == exp, (s, _kinds(s))


def test_z277_conduct_hit_negations():
    assert sm.conduct_hit("Mr. Smith's resignation was not the result of any disagreement with the Company or any violation of its policies.") is None
    assert sm.conduct_hit("Mr. Smith's employment was terminated other than for cause, effective March 1, 2026.") is None
    assert sm.conduct_hit("The Board's investigation, which found no wrongdoing by Mr. Smith, concluded on May 1, 2026.") is None
    assert sm.conduct_hit("The Company does not believe that Mr. Smith engaged in any misconduct.") is None
    assert sm.conduct_hit("If Mr. Smith is terminated for cause, he forfeits the award.") is None
    m = sm.conduct_hit("On May 3, 2026, the Board terminated Mr. Smith's employment for cause.")
    assert m and m.group(1) == "for cause"


def test_z277_read_more_pay_and_reread():
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "NVIDIA CORP", "filings": {"recent": {
        "form": ["8-K", "8-K", "8-K", "8-K"],
        "filingDate": ["2026-12-09", "2026-11-23", "2026-11-12", "2024-03-01"],
        "reportDate": ["2026-12-07", "2026-11-22", "2026-11-11", "2024-02-28"],
        "accessionNumber": ["0001045810-26-000100", "0001045810-26-000090", "0001045810-26-000082", "0001045810-24-000010"],
        "primaryDocument": ["nvda-20261207.htm", "nvda-20261122.htm", "nvda-20261111.htm", "nvda-20240228.htm"],
        "items": ["5.02", "5.02,9.01", "5.02,9.01", "5.02"]}}}
    pages = {"000104581026000100/nvda-20261207.htm": K1207_REAL.encode(), "000104581026000090/nvda-20261122.htm": K1122.encode(),
             "000104581026000082/nvda-20261111.htm": K1111.encode(), "000104581024000010/nvda-20240228.htm": K1207_REAL.encode()}
    asked = []

    def fetch(u):
        asked.append(u)
        for k, v in pages.items():
            if u.endswith(k):
                return v
        raise OSError("404 " + u)
    # a record from before z277: all four 5.02s read, the 11-11 and 11-22 ones with their events, no pay sentences
    ev11 = sm.parse_502(sm.html_text(K1111), filed="2026-11-12", acc="0001045810-26-000082", event_date="2026-11-11", company="NVIDIA")[0]
    ev22 = sm.parse_502(sm.html_text(K1122), filed="2026-11-23", acc="0001045810-26-000090", event_date="2026-11-22", company="NVIDIA")[0]
    doc = {"ticker": "NVDA", "k502Seen": {"0001045810-26-000100": "2026-12-09", "0001045810-26-000090": "2026-11-23",
                                          "0001045810-26-000082": "2026-11-12", "0001045810-24-000010": "2024-03-01"},
           "k502": [dict(e, acc="0001045810-26-000082", filed="2026-11-12", eventDate="2026-11-11") for e in ev11]
           + [dict(e, acc="0001045810-26-000090", filed="2026-11-23", eventDate="2026-11-22") for e in ev22]}
    k502_before = [dict(e) for e in doc["k502"]]
    budget = {"f144": 0, "k502": 5, "periodic": 0}            # an old-style budget: no "k502pay" -> no re-read, no error
    fs.read_more("NVDA", 1045810, sub, doc, today, budget, fetch=fetch, company="NVIDIA")
    assert not asked and doc["k502Pay"] == [] and doc["k502PaySeen"] == {}
    budget = {"f144": 0, "k502": 5, "periodic": 0, "k502pay": 2}
    assert fs.read_more("NVDA", 1045810, sub, doc, today, budget, fetch=fetch, company="NVIDIA")
    # the compensation-only 12-09 first (it changed no one), then the 11-11 departure; the 11-22 waits; 2024 is past 24 months
    assert [u.split("/")[-1] for u in asked] == ["nvda-20261207.htm", "nvda-20261111.htm"], asked
    assert budget["k502pay"] == 0 and budget["k502"] == 5
    assert doc["k502"] == k502_before                          # a re-read is for pay only: the events stay as they were
    assert set(doc["k502PaySeen"]) == {"0001045810-26-000100", "0001045810-26-000082"}
    kinds = [(p["acc"], p["kind"]) for p in doc["k502Pay"]]
    assert kinds == [("0001045810-26-000100", k) for k in ("pay_cut", "forfeit", "retention", "conduct")], kinds
    assert all(p["eventDate"] == "2026-12-07" and p["filed"] == "2026-12-09" for p in doc["k502Pay"])
    n = len(asked)
    budget = {"f144": 0, "k502": 5, "periodic": 0, "k502pay": 5}
    fs.read_more("NVDA", 1045810, sub, doc, today, budget, fetch=fetch, company="NVIDIA")
    assert [u.split("/")[-1] for u in asked[n:]] == ["nvda-20261122.htm"] and budget["k502pay"] == 4   # the rest, once
    n = len(asked)
    fs.read_more("NVDA", 1045810, sub, doc, today, budget, fetch=fetch, company="NVIDIA")
    assert len(asked) == n                                     # each filing read for pay once
    # a new 5.02 is read once for both: its events and its pay sentences
    doc2 = {"ticker": "NVDA"}
    budget = {"f144": 0, "k502": 1, "periodic": 0, "k502pay": 0}
    fs.read_more("NVDA", 1045810, sub, doc2, today, budget, fetch=fetch, company="NVIDIA")
    assert list(doc2["k502Seen"]) == ["0001045810-26-000100"] and list(doc2["k502PaySeen"]) == ["0001045810-26-000100"]
    assert len(doc2["k502Pay"]) == 4 and doc2["k502"] == []


# ------------------------------------------------------------------------------------------------- z280
# z277's first live run (12-23 18:10 ET) kept these real 5.02 sentences (SEC filings, as kept in data/sec/<T>.json) as
# conduct, forfeitures or retention money; each is a term, a new officer's package or a cited agreement.
Z280_NOT = [
    ("SNOW", "In the event (i) it is determined by the Board that, either during a performance period or during the three (3) year period immediately preceding such performance period, Mr. Ramaswamy has engaged in Misconduct (as defined pursuant to the terms of the CEO Performance Award), or (ii) either during a"),
    ("AXS", "Mr. Kirk will also receive a buyout award of $1,060,000, payable within his first month of employment, which is subject to forfeiture if he voluntarily terminates his employment with the Company for any reason or he is involuntarily terminated for cause within his first year."),
    ("BILL", "Ms. Jain and Mr. Cieri each entered into a repayment agreement on December 18, 2026 and December 21, 2026, respectively (each, a “Repayment Agreement”), with the Company under which the executive officer will be required to repay the accelerated compensation if, before the earlier of the closing of"),
    ("BTBT", "The agreement is also terminable for Cause (as defined)."),
    ("CPRI", "Ms. McDonough will be obligated to repay to the Company the gross amount of the Retention Bonus if she terminates her employment (other than for good reason or due to death or disability) or the Company terminates her employment for cause prior to the date that is twelve (12) months following the da"),
    ("CPRI", "If on or before the first (1st) anniversary of the Commencement Date, Mr. Reddien resigns (other than for Good Reason (as defined in the Reddien Employment Agreement) or the Company terminates Mr. Reddien’s employment for Cause (as defined in the Reddien Employment Agreement), Mr. Reddien shall prom"),
    ("VRSN", "In addition, the Company will enter into an indemnity agreement with Mr. Desch pursuant to which the Company is required to indemnify him against certain liabilities that may arise by reason of his status or service as a director of the Company and to advance expenses to him arising from the investi"),
    ("HOOD", "If Mr. Tenev resigns other than for good reason or is terminated for cause, all unvested PSUs (including PSUs that have become eligible to vest based on achievement of applicable stock price and financial goals but have not yet time vested) will be immediately forfeited."),
    ("TMUS", "Under the Letter Agreement, upon Mr. Osvaldik’s termination due to a Non-Extension Termination or due to a qualifying termination at any time during the term of the Letter Agreement, Mr. Osvaldik will forfeit any outstanding and unvested LTI awards (after taking into account the accelerated vesting"),
    ("CRM", "In addition, to compensate Ms. Washington for unvested equity awards and other compensation that will be forfeited in connection with her appointment, she will receive a cash sign-on bonus of $8,500,000, to be paid soon after the Effective Date."),
    ("CRM", "Mr. Millham will not receive any remuneration for his services as an advisor other than continued vesting of his option and RSU awards in accordance with the Retention Agreement and the terms of those awards."),
    ("JACK", "Mr. Tucker will also receive a one-time grant consisting of restricted stock units (“RSUs”) equal to an LTI value of $500,000, with the number of shares determined by reference to the 20-day average closing stock price of the Company’s common stock as of the last business day preceding the grant dat"),
    ("COR", "He will also receive a one-time restricted stock unit award under the Company’s 2022 Omnibus Incentive Plan with a value of $6,000,000, subject to three-year ratable vesting, to be granted on the Effective Date."),
    ("TMUS", "In addition, in connection with Mr. Drobac’s commencement as Vice President and CAO of the Company, he will be granted a one-time award of time-based restricted stock units (the “RSUs”) on May 1, 2025 with an aggregate grant-date target value of $233,606."),
]
Z280_YES = [
    ("JACK", "retention", "On April 26, 2025, the Compensation Committee of the Board of Directors of Jack in the Box Inc. (the “Company”) approved the grant of stock retention awards (the “Retention Awards”) to the Company’s executive leadership team."),
    ("CDRE", "retention", "(ii) a one-time cash retention bonus of $100,000, payable on June 30, 2027, subject to Mr. Appleby’s continued employment with the Company through such date."),
    ("HTZ", "retention", "The Committee approved a program, pursuant to which cash retention bonuses (each, a “ Retention Bonus ”) will be awarded to members of the Company’s senior leadership team."),
    ("USBC", "forfeit", "All of Mr. Chapman’s unvested option awards as of December 31, 2025, his last day of employment with the Company, will be forfeited."),
]


def test_z280_terms_kept_as_events_by_z277():
    for t, s in Z280_NOT:
        assert _kinds(s) == [], (t, _kinds(s), s[:80])
    for t, k, s in Z280_YES:
        assert _kinds(s) == [k], (t, _kinds(s), s[:80])
    assert all(p["v"] == sm.PAY_V for p in sm.pay_502(sm.html_text(K1207_REAL)))     # NVIDIA's still read the same
    assert [p["kind"] for p in sm.pay_502(sm.html_text(K1207_REAL))] == ["pay_cut", "forfeit", "retention", "conduct"]


def test_z280_pay_entry_ok():
    snow = {"kind": "conduct", "sentence": Z280_NOT[0][1], "acc": "a"}
    assert not sm.pay_entry_ok(snow)                                   # kept by z277's reader: read again, no longer conduct
    assert sm.pay_entry_ok({"kind": "retention", "sentence": Z280_NOT[0][1], "acc": "a", "v": sm.PAY_V})   # kept by this one: as it is
    assert not sm.pay_entry_ok(dict(snow, v=sm.PAY_V))                 # z292: but a conduct sentence is always judged again
    assert sm.pay_entry_ok({"kind": "conduct", "sentence": "On May 3, 2026, the Board terminated Mr. Smith's employment for cause.", "v": sm.PAY_V})
    assert sm.pay_entry_ok({"kind": "retention", "sentence": Z280_YES[0][2], "acc": "b"})
    assert not sm.pay_entry_ok({"kind": "conduct", "sentence": ""}) and not sm.pay_entry_ok(None)


def test_z280_read_more_reads_old_entries_again():
    import fetch_sec as fs
    today = date(2026, 12, 23)
    sub = {"name": "SNOWFLAKE", "filings": {"recent": {"form": ["8-K"], "filingDate": ["2026-07-17"], "reportDate": ["2026-07-15"],
           "accessionNumber": ["0001628280-26-048373"], "primaryDocument": ["snow-20260715.htm"], "items": ["5.02"]}}}
    page = ("<div>Item 5.02. Departure of Directors or Certain Officers; Compensatory Arrangements of Certain Officers.</div><div>"
            + Z280_NOT[0][1] + " the award will be forfeited.</div><div>SIGNATURES</div>")
    asked = []

    def fetch(u):
        asked.append(u)
        return page.encode()
    doc = {"ticker": "SNOW", "k502Seen": {"0001628280-26-048373": "2026-07-17"}, "k502": [],
           "k502PaySeen": {"0001628280-26-048373": "2026-07-17"},
           "k502Pay": [{"kind": "conduct", "sentence": Z280_NOT[0][1], "acc": "0001628280-26-048373", "filed": "2026-07-17", "eventDate": "2026-07-15"}]}
    budget = {"f144": 0, "k502": 0, "periodic": 0, "k502pay": 5}
    assert fs.read_more("SNOW", 1640147, sub, doc, today, budget, fetch=fetch, company="Snowflake")
    assert len(asked) == 1 and budget["k502pay"] == 4                  # its filing read again, whole
    assert doc["k502Pay"] == [] and "0001628280-26-048373" in doc["k502PaySeen"]



# ---------------------------------------------------------------------------------------------- z285: the board (DEF 14A)
# Five real proxies, their text as sec_more.html_text extracts it (tests/fixtures/def14a, gzipped; copied from EDGAR
# filings 0001493152-25-023188 MDB Capital, 0001493152-22-010781 Immix, 0001193805-26-000547 Greenidge,
# 0001193125-22-105529 IO Biotech, 0001193125-23-073948 Berkshire), and single sentences quoted from others (Apple 2026
# 0001308179-26-000008, Amazon 2018, Apple 2006, NVIDIA 2006, Hawaiian Electric 2006, IsoPlexis 2022, Resolute,
# CompoSecure, Oil-Dri, ProFrac).
import gzip  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "def14a"


def _px(name):
    p = next(FIX.glob(name + "_*.txt.gz"))
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return f.read()


def test_z285_real_proxies():
    b = sm.proxy_board(_px("mdb-capital-2025"), company="MDB")
    i = b["independent"]
    assert b["controlled"] is True and "controlled company under the Nasdaq listing rules" in b["controlledText"], b
    assert (i["n"], i["of"], i["how"]) == (3, 7, "count") and "Three of our current directors are independent" in i["text"], i
    assert b["chair"] == "combined" and b["lead"] == "yes" and "Daniel Torpey" in b["leadText"], b
    b = sm.proxy_board(_px("immix-2022"), company="IMMIX")
    i = b["independent"]
    assert (i["n"], i["of"], i["share"]) == (4, 7, 0.571) and "seven directors of which four are independent" in i["text"], i
    assert b["chair"] == "combined" and "also serves as Chairman of the Board" in b["chairText"], b
    assert b["lead"] == "no" and "is not necessary at this time" in b["leadText"] and b["controlled"] is None, b
    b = sm.proxy_board(_px("greenidge-2026"), company="Greenidge")
    i = b["independent"]
    assert b["controlled"] is True, b         # '… at which we are no longer a "controlled company"' and 'anticipate losing' are the future
    assert (i["n"], i["of"]) == (4, 9) and "five of whom are not independent" in i["text"], i
    assert b["chair"] == "separate" and "are separated" in b["chairText"] and b["lead"] is None, b
    b = sm.proxy_board(_px("io-biotech-2022"), company="IO")
    i = b["independent"]
    assert (i["n"], i["of"], i["allBut"], i["how"]) == (9, 10, 1, "allbut") and "with the exception of Dr. Zocca" in i["text"], i
    assert b["chair"] == "independent" and "serves as our independent Chairman" in b["chairText"] and b["controlled"] is None, b
    b = sm.proxy_board(_px("berkshire-2023"), company="BERKSHIRE")
    i = b["independent"]
    assert (i["n"], i["of"], i["how"]) == (8, 15, "list") and "Wallace R. Weitz" in i["text"], i     # 8 named of a board of 15
    assert b["chair"] == "combined" and b["lead"] == "yes" and "Susan A. Decker" in b["leadText"], b
    assert all(sm.proxy_board(_px(n))["read"] and sm.proxy_board(_px(n))["ver"] == sm.PROXY_VER for n in ("immix-2022", "berkshire-2023"))


def test_z285_independence_sentences():
    def ind(txt):
        return sm.proxy_board(txt)["independent"] or {}
    i = ind("The Board has determined that all Board members, other than Mr. Cook, are independent. Apple's Corporate Governance "
            "Guidelines require a majority of Board members to be independent.")                                         # Apple 2026
    assert (i["allBut"], i["n"], i["share"]) == (1, None, None), i            # no size beside it: 'all but one', share not read
    i = ind("Our Board is comprised of eight directors. The Board has determined that all Board members, other than Mr. Cook, are independent.")
    assert (i["n"], i["of"], i["share"]) == (7, 8, 0.875), i
    i = ind("Independent Directors 11 of 12 of our director nominees (all except CEO) are independent, and only independent directors serve on committees.")
    assert (i["n"], i["of"]) == (11, 12), i
    i = ind("A majority (six (6) of ten (10) directors) are independent.")                                                    # Resolute
    assert (i["n"], i["of"]) == (6, 10), i
    i = ind("The Board has determined that, after considering all relevant facts and circumstances, that all of the Board members, other "
            "than Jen-Hsun Huang, our President and Chief Executive Officer, are \"independent\" as defined by the rules.")       # NVIDIA 2006
    assert i["allBut"] == 1, i
    i = ind("The Board has determined that all Board members, excluding Steve Jobs and Fred Anderson, are independent under the applicable "
            "National Association of Securities Dealers rules. Proposal No. 1 requests the election of seven directors to the Company's Board.")
    assert (i["allBut"], i["n"], i["of"]) == (2, 5, 7), i                                                                    # Apple 2006
    i = ind("In its annual review of director independence, the board affirmatively determined that all directors of the Company are independent "
            "with the exception of Robert F. Clarke, an employee director. The Board of Directors currently consists of 12 directors divided into three classes.")
    assert (i["allBut"], i["n"], i["of"]) == (1, 11, 12), i                                                                  # Hawaiian Electric 2006
    i = ind("Our Board has affirmatively determined that all our directors and nominees, with the exception of Sean Mackay, our Chief Executive "
            "Officer and President, are independent directors within the meaning of the applicable Nasdaq listing standards. Our Board is "
            "divided into three classes. To elect three directors.")                                                          # IsoPlexis 2022
    assert i["allBut"] == 1 and i["of"] is None, i           # a classified board: 'elect three' is one class, not the board's size
    i = ind("The Board has determined that the following directors are independent as defined by Nasdaq rules: Mr. Alberg, Mr. Brown, Ms. Gorelick, "
            "Mr. Huttenlocher, Ms. McGrath, Mr. Rubinstein, Mr. Ryder, Ms. Stonesifer, and Mr. Weeks. In accordance with our Bylaws, the Board has "
            "fixed the number of directors constituting the Board at nine, effective as of the Annual Meeting.")              # Amazon 2018
    assert (i["n"], i["of"], i["share"]) == (9, None, None), i   # 9 named against a size set for after the meeting: not a share
    assert not ind("Two of our seven directors are not independent under the Nasdaq rules.")   # a count of the others is no share
    i = ind("Our Board currently consists of nine directors, five of whom are not independent within the meaning of Nasdaq's rules.")
    assert (i["n"], i["of"]) == (4, 9), i
    # a committee's members are not the board
    assert not ind("In accordance with Rule 5605 of the Nasdaq rules, all such directors are independent.")
    assert not ind("Our Board of Directors has determined that Jane Buchan and Magda Marquet are independent directors under Nasdaq rules.")
    assert not ind("The Compensation Committee is currently comprised of three directors: Messrs. Egholm, Myers and Dr. Wieschhaus. Each of "
                   "Messrs. Egholm, Myers and Dr. Wieschhaus are independent.")


def test_z285_people_counted():
    assert sm._people("Mr. Cook") == 1 and sm._people("Steve Jobs and Fred Anderson") == 2
    assert sm._people("Messrs. Neuscheler, Rogers, Lowe and Zeynel") == 4 and sm._people("Messrs. Egholm, Myers and Dr. Wieschhaus") == 3
    assert sm._people("Sean Mackay, our Chief Executive Officer and President") == 1 and sm._people("Dr. Zocca, our Chief Executive Officer") == 1
    assert sm._people("our CEO") == 1 and sm._people("our Chairman and Chief Executive Officer") == 1
    assert sm._people("Stephen B. Burke; Kenneth I. Chenault; Thomas S. Murphy, Jr.; Meryl B. Witmer; and Wallace R. Weitz") == 5


def test_z285_controlled_company():
    def ctl(txt):
        return sm.proxy_board(txt)["controlled"]
    assert ctl('As a "controlled company" within the meaning of the Nasdaq listing rules, the Company qualifies for and relies on certain '
               'exemptions from the corporate governance requirements.') is True                                            # CompoSecure
    assert ctl("Our Board has determined that the Company is a \u201ccontrolled company\u201d within the meaning of the NYSE Corporate "
               "Governance Standards.") is True                                                                             # Oil-Dri
    assert ctl("As a result, we are a controlled company under the rules of Nasdaq.") is True                               # ProFrac
    assert ctl("Pursuant to this Power of Attorney and Proxy, the Co-Founders collectively hold more than 70% of the voting power of our common "
               "stock and therefore, we can be classified as a \u201ccontrolled company\u201d.") is True
    assert ctl('two members of our Board, each of whom, following the time at which we are no longer a "controlled company," shall qualify as '
               'independent.') is None                                                                                      # the future
    assert ctl("We ceased to be a \"controlled company\" in March 2025 and the phase-in periods apply.") is False
    assert ctl("The Board reviews the independence of each director annually.") is None


def test_z285_chair_and_lead():
    def ch(txt, co=None):
        b = sm.proxy_board(txt, company=co)
        return b["chair"], b["lead"]
    assert ch("The Board believes its current leadership structure, in which the roles of Chair and CEO are separated, is in the best interests "
              "of shareholders. Our CEO is focused on managing Apple and our independent Chair drives accountability at the Board level.")[0] in ("independent", "separate")
    assert ch("The Chair of the Board is selected by the Board and currently is the CEO, Jeff Bezos. In addition, the independent directors on "
              "the Board have appointed a lead director from the Board's independent directors, currently Jonathan J. Rubinstein.") == ("combined", "yes")
    assert ch("Warren E. Buffett is Berkshire's Chief Executive Officer and Chairman of the Board of Directors.", "BERKSHIRE")[0] == "combined"
    assert ch("Warren E. Buffett is Berkshire's Chief Executive Officer and Chairman of the Board of Directors.", "THE")[0] is None    # 'THE' is no name
    assert ch("By Order of the Board of Directors, /s/ John C. Loeffler, II John C. Loeffler, II Chairman and Chief Executive Officer")[0] == "combined"
    # another company's titles, a shareholder proposal, a policy: not this company's structure
    assert ch("Mr. Hsu is also the founder, chairman and Chief Executive Officer of Rayliant Global Advisors, an asset manager.") == (None, None)
    assert ch("Ms. McGrath served as Chair and Chief Executive Officer of MTV Networks Entertainment Group worldwide from July 2004 until May 2011.") == (None, None)
    assert ch("RESOLVED: Shareholders ask the Board of Directors to adopt a policy, and amend the bylaws as necessary, to require the Chair of the "
              "Board to be an independent director.") == (None, None)
    assert ch("Selection of the Chairman of the Board: The Board requires the separation of the offices of the Chairman of the Board and the "
              "Chief Executive Officer. Whenever possible, the Chairman of the Board shall be an Independent Director.") == (None, None)
    assert ch("Our Corporate Governance Guidelines provide that the roles may be separated or combined.") == (None, None)
    assert ch("Ms. Smith serves as lead independent director of Acme Corp. and as a trustee of the museum.") == (None, None)       # a biography
    assert ch("If the Chair is not independent, the independent directors will designate a lead independent director.") == (None, None)
    assert ch("We do not have a lead independent director.")[1] == "no"
    # both a combined and a separate structure described: mixed (a transition), never guessed
    assert ch("Mr. Lee, our Chairman and Chief Executive Officer, will retire at the meeting. Currently, the roles of Chief Executive Officer and "
              "Chairman of the Board are separated at our subsidiary.")[0] == "mixed"


def test_z285_proxy_list_and_read_more():
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "IMMIX BIOPHARMA, INC.", "filings": {"recent": {
        "form": ["8-K", "DEF 14A", "DEFA14A", "DEF 14A", "DEF 14A"],
        "filingDate": ["2026-11-01", "2026-04-20", "2026-04-20", "2025-07-01", "2025-04-18"],
        "accessionNumber": ["0001493152-26-000009", "0001493152-26-000005", "0001493152-26-000006", "0001493152-25-000004", "0001493152-24-000003"],
        "primaryDocument": ["form8-k.htm", "formdef14a.htm", "formdefa14a.htm", "formdef14a.htm", "formdef14a.htm"],
        "reportDate": [""] * 5, "items": [""] * 5}}}
    assert [a for _, a, _ in sm.proxy_list(sub, today)] == ["0001493152-26-000005", "0001493152-25-000004"]   # newest first; 2025-04-18 is past 18 months
    html = "<html><body>" + _px("immix-2022").replace("\n", "<br>") + "</body></html>"
    asked = []

    def fetch(u):
        asked.append(u)
        if u.endswith("000149315226000005/formdef14a.htm"):
            return html.encode()
        raise OSError("404 " + u)
    doc = {"ticker": "IMMX"}
    budget = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 2}
    assert fs.read_more("IMMX", 1873835, sub, doc, today, budget, fetch=fetch, company="IMMIX")
    px = doc["proxy"]
    assert px["acc"] == "0001493152-26-000005" and px["filed"] == "2026-04-20" and px["ver"] == sm.PROXY_VER and budget["proxy"] == 1
    assert (px["board"]["independent"]["n"], px["board"]["chair"], px["board"]["lead"]) == (4, "combined", "no"), px["board"]
    n = len(asked)
    fs.read_more("IMMX", 1873835, sub, doc, today, budget, fetch=fetch, company="IMMIX")
    assert len(asked) == n and budget["proxy"] == 1                       # read once
    doc["proxy"]["ver"] = sm.PROXY_VER - 1                                # an older reader: read again
    fs.read_more("IMMX", 1873835, sub, doc, today, budget, fetch=fetch, company="IMMIX")
    assert len(asked) == n + 1 and budget["proxy"] == 0 and doc["proxy"]["ver"] == sm.PROXY_VER
    doc2 = {"ticker": "IMMX"}                                             # an old-style budget (no "proxy"): nothing read, no error
    fs.read_more("IMMX", 1873835, sub, doc2, today, {"f144": 0, "k502": 0, "periodic": 0}, fetch=fetch, company="IMMIX")
    assert "proxy" not in doc2
    # a special meeting's proxy (newest) says nothing of the board: the annual one before it is read, the newest remembered
    sub["filings"]["recent"]["primaryDocument"][3] = "annual.htm"
    pages = {"000149315226000005/formdef14a.htm": b"<p>SPECIAL MEETING OF STOCKHOLDERS. To approve the reverse stock split.</p>" * 50,
             "000149315225000004/annual.htm": html.encode()}
    got = []

    def fetch2(u):
        got.append(u)
        return next(v for k, v in pages.items() if u.endswith(k))
    doc4 = {"ticker": "IMMX"}
    b4 = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 5}
    fs.read_more("IMMX", 1873835, sub, doc4, today, b4, fetch=fetch2, company="IMMIX")
    assert doc4["proxy"]["acc"] == "0001493152-25-000004" and doc4["proxyAcc"] == "0001493152-26-000005" and b4["proxy"] == 3, doc4["proxy"]
    assert doc4["proxy"]["board"]["independent"]["n"] == 4 and len(got) == 2
    fs.read_more("IMMX", 1873835, sub, doc4, today, b4, fetch=fetch2, company="IMMIX")
    assert len(got) == 2                                                  # not asked again
    sub["filings"]["recent"]["primaryDocument"][3] = "formdef14a.htm"
    sub["filings"]["recent"]["primaryDocument"][1] = "missing.htm"        # unreadable: kept with its error, not asked again
    doc3 = {"ticker": "IMMX"}
    b3 = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 1}
    fs.read_more("IMMX", 1873835, sub, doc3, today, b3, fetch=fetch, company="IMMIX")
    assert doc3["proxy"]["err"] == "OSError" and doc3["proxyAcc"] == "0001493152-26-000005" and "board" not in doc3["proxy"] and b3["proxy"] == 0


# ---- z288: the 10-K's customers and Item 1 ----------------------------------------------------------------------------
# Real text as sec_more.html_text extracts it, cut to the table of contents, Item 1's opening and the customer paragraphs
# (tests/fixtures/k10, gzipped): Clorox's 10-K for fiscal 2016 (EDGAR document clorox3118951_1-10k.htm) and Skyworks'
# for fiscal 2021 (swks-20211001.htm, CIK 4127). AbbVie's and Church & Dwight's sentences are quoted from their 2025
# 10-Ks; the rest are written in the filings' standard wording.
K10 = ROOT / "tests" / "fixtures" / "k10"


def _k10(name):
    with gzip.open(K10 / f"{name}.txt.gz", "rt", encoding="utf-8") as f:
        return f.read()


def _cust(text, company=None, names=None):
    r = sm.customers_10k(text, company, names)
    return [(c["name"], c["pct"], c.get("together"), c["atLeast"], c["all"], c["kind"]) for c in r["customers"]], \
           [(g["pct"], g["kind"], g["who"]) for g in r["groups"]]


def test_z288_real_10k_customers_and_profile():
    clx = _k10("clorox-2016-10k")
    r = sm.customers_10k(clx, "CLOROX", ["CLOROX CO /DE/", "Clorox Co", "CLX"])
    assert [(c["name"], c["pct"], c["of"], c["kind"], c["cue"]) for c in r["customers"]] == [("Walmart Stores, Inc.", 27.0, "net sales", "revenue", True)]
    assert "Walmart Stores, Inc. and its affiliates, were 27%" in r["customers"][0]["text"]
    assert [(g["pct"], g["who"]) for g in r["groups"]] == [(46.0, "the Company’s five largest customers")]
    p = sm.business_profile(clx, "CLOROX", ["CLOROX CO /DE/"])
    assert p.startswith("The Clorox Company is a leading multinational manufacturer and marketer of consumer and professional products"), p
    assert len(p) <= 521
    swk = _k10("skyworks-2021-10k")
    r = sm.customers_10k(swk, "SKYWORKS", ["SKYWORKS SOLUTIONS INC", "SWKS"])
    assert [(c["name"], c["pct"], c["of"], c["cue"]) for c in r["customers"]] == [("Apple", 59.0, "net revenue", True)]   # 59 % beats 'more than ten percent'
    assert [(g["pct"], g["kind"], g["who"]) for g in r["groups"]] == [(70.0, "receivables", "the Company’s three largest accounts receivable balances")]
    assert sm.business_profile(swk, "SKYWORKS", ["SKYWORKS SOLUTIONS INC"]).startswith(
        "Skyworks Solutions, Inc., together with its consolidated subsidiaries")
    assert sm.business_profile("ITEM 1. BUSINESS 3 ITEM 1A. RISK FACTORS 9 nothing else") is None          # the contents only


def test_z288_lists_groups_and_shares():
    abbv = ("In 2025, three wholesale distributors (McKesson Corporation, Cardinal Health, Inc. and Cencora, Inc.) accounted for "
            "substantially all of AbbVie's pharmaceutical product sales in the United States.")
    named, groups = _cust(abbv, "ABBVIE", ["AbbVie Inc."])
    assert named == [("McKesson Corporation", None, None, False, True, "revenue"), ("Cardinal Health, Inc.", None, None, False, True, "revenue"),
                     ("Cencora, Inc.", None, None, False, True, "revenue")] and groups == []
    assert sm.customers_10k(abbv)["customers"][0]["with"] == ["Cardinal Health, Inc.", "Cencora, Inc."]
    chd = ("A group of four customers accounted for approximately 44 % , 43 % and 44 % of consolidated net sales in 2025, 2024, and "
           "2023, respectively , of which a single customer ( Walmart Inc. and its affiliates ) accounted for approximately 23 % , 23 % "
           "and 23 % of consolidated net sales in 2025, 2024, and 2023, respectively .")
    assert _cust(chd) == ([("Walmart Inc.", 23.0, None, False, False, "revenue")], [(44.0, "revenue", "A group of four customers")])
    lst = "Sales to McKesson Corporation, Cencora, Inc. and Cardinal Health, Inc. accounted for 31%, 28% and 24%, respectively, of our total net revenues in 2025."
    assert [n[:2] for n in _cust(lst)[0]] == [("McKesson Corporation", 31.0), ("Cencora, Inc.", 28.0), ("Cardinal Health, Inc.", 24.0)]
    mck = ("During 2025, sales to our ten largest customers, including group purchasing organizations, accounted for approximately 73% of "
           "our total consolidated revenues. Sales to our largest customer, CVS Health Corporation, accounted for approximately 24% of our "
           "total consolidated revenues.")
    assert _cust(mck) == ([("CVS Health Corporation", 24.0, None, False, False, "revenue")], [(73.0, "revenue", "our ten largest customers")])
    two = "In fiscal 2024 our ten largest customers represented approximately 38% of consolidated revenue, and our largest customer represented approximately 9%."
    assert _cust(two) == ([], [(38.0, "revenue", "our ten largest customers"), (9.0, "revenue", "our largest customer")])
    anon = ("Customer A accounted for 15% and Customer B accounted for 12% of our revenue in fiscal 2026. One customer accounted for 22% "
            "of accounts receivable.")
    assert _cust(anon) == ([], [(15.0, "revenue", "Customer A"), (12.0, "revenue", "Customer B"), (22.0, "receivables", "One customer")])


def test_z288_supplier_government_and_cue():
    r = sm.customers_10k("Purchases from Taiwan Semiconductor Manufacturing Company Limited accounted for approximately 80% of our total "
                         "wafer purchases in fiscal 2025.")["customers"]
    assert [(c["name"], c["pct"], c["kind"], c["cue"]) for c in r] == [("Taiwan Semiconductor Manufacturing Company Limited", 80.0, "supplier", True)]
    r = sm.customers_10k("Sales to the U.S. government, including the Department of Defense, accounted for 72% of our net sales in 2025.")["customers"]
    assert [(c["name"], c["pct"], c["cue"]) for c in r] == [("U.S. government", 72.0, True)]
    wmt = "Walmart accounted for approximately 87% of our revenue for fiscal 2026. No other customer accounted for more than 10% of revenue."
    r = sm.customers_10k(wmt, known={"walmart"})["customers"]
    assert [(c["name"], c["pct"], c["cue"]) for c in r] == [("Walmart", 87.0, False)]          # no cue: a company the books know only
    assert sm.customers_10k(wmt)["customers"] == []                                            # z293: no cue, not known - not listed
    r = sm.customers_10k("Skyrizi and Rinvoq each represented greater than 10% of AbbVie's total net revenues.")["customers"]
    assert r == []                                                                             # z293: two drugs are no customers


def test_z288_not_customers():
    none = {"customers": [], "groups": []}
    for t in ("Sales of liquid bleach represented approximately 13% of the Company’s consolidated net sales.",          # a product
              "Three of the Company’s product lines, liquid bleach, trash bags and charcoal, each accounted for 10% or more of "
              "consolidated net sales.",                                                                                 # product lines
              "Customers in Taiwan accounted for 28% of our net revenue, and sales to customers outside the United States were 71% "
              "of net sales.",                                                                                           # geography
              "No single customer accounted for 10% or more of our net revenue in 2025.",
              "The Company paid $200 million to Goldman, Sachs & Co. and received an initial delivery of 852 shares, which were "
              "retired and represented 80% of the total shares the Company expected to receive.",                       # a buyback
              "Gross profit as a percentage of net sales increased 90 basis points to 37.4%."):
        assert sm.customers_10k(t) == none, (t, sm.customers_10k(t))
    gm = "Sales to General Motors Company accounted for 12% of revenues."
    assert [c["name"] for c in sm.customers_10k(gm, "GENERAL", ["GENERAL ELECTRIC CO", "GE"])["customers"]] == ["General Motors Company"]
    assert sm.customers_10k(gm, "GENERAL", ["GENERAL MOTORS CO", "GM"]) == none                                     # the filer itself


def test_z288_name_core():
    for a, b in (("Walmart Stores, Inc.", "walmartstores"), ("WAL MART STORES INC", "walmartstores"), ("CLOROX CO /DE/", "clorox"),
                 ("The Home Depot, Inc.", "homedepot"), ("AT&T Inc.", "atandt"), ("Amazon.com, Inc.", "amazon"),
                 ("Walmart Inc. and its affiliates", "walmart"), ("Cencora, Inc.", "cencora"), ("McKesson Corporation", "mckesson"),
                 ("Taiwan Semiconductor Manufacturing Company Limited", "taiwansemiconductormanufacturing"), ("", "")):
        assert sm.name_core(a) == b, (a, sm.name_core(a))


def test_z288_k10_list_and_read_more():
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "CLOROX CO /DE/", "filings": {"recent": {
        "form": ["10-Q", "10-K/A", "10-K", "10-K"],
        "filingDate": ["2026-11-01", "2026-09-01", "2026-08-10", "2025-08-11"],
        "accessionNumber": ["0000021076-26-000040", "0000021076-26-000030", "0000021076-26-000020", "0000021076-25-000010"],
        "primaryDocument": ["clx-20260930.htm", "clx-10ka.htm", "clx-20260630.htm", "clx-20250630.htm"],
        "reportDate": ["2026-09-30", "2026-06-30", "2026-06-30", "2025-06-30"], "items": [""] * 4}}}
    assert [a for _, a, _, _ in sm.k10_list(sub, today)] == ["0000021076-26-000020"]       # no 10-Q / 10-K/A; the 2025 one is past ~15 months
    assert [a for _, a, _, _ in sm.k10_list(sub, date(2026, 9, 1))] == ["0000021076-26-000020", "0000021076-25-000010"]   # newest first
    assert sm.k10_list(sub, date(2027, 11, 20)) == []
    html = "<html><body>" + _k10("clorox-2016-10k").replace("\n", "<br>") + "</body></html>"
    asked = []

    def fetch(u):
        asked.append(u)
        if u.endswith("000002107626000020/clx-20260630.htm"):
            return html.encode()
        raise OSError("404 " + u)
    ent = {"names": ["Clorox Co", "CLOROX CO /DE/", "CLX"], "former": []}
    doc = {"ticker": "CLX"}
    budget = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 0, "k10": 2}
    assert fs.read_more("CLX", 21076, sub, doc, today, budget, fetch=fetch, company="CLOROX", entity=ent)
    k = doc["k10"]
    assert (k["acc"], k["filed"], k["period"], k["ver"], budget["k10"], doc["k10Acc"]) == (
        "0000021076-26-000020", "2026-08-10", "2026-06-30", sm.K10_VER, 1, "0000021076-26-000020")
    assert [(c["name"], c["pct"]) for c in k["customers"]] == [("Walmart Stores, Inc.", 27.0)] and k["groups"][0]["pct"] == 46.0
    assert k["profile"].startswith("The Clorox Company is a leading") and k["url"].endswith("/21076/000002107626000020/clx-20260630.htm")
    n = len(asked)
    fs.read_more("CLX", 21076, sub, doc, today, budget, fetch=fetch, company="CLOROX", entity=ent)
    assert len(asked) == n and budget["k10"] == 1                        # read once
    doc["k10"]["ver"] = sm.K10_VER - 1                                    # an older reader: read again
    fs.read_more("CLX", 21076, sub, doc, today, budget, fetch=fetch, company="CLOROX", entity=ent)
    assert len(asked) == n + 1 and budget["k10"] == 0 and doc["k10"]["ver"] == sm.K10_VER
    doc2 = {"ticker": "CLX"}                                              # an old-style budget (no "k10"): nothing read, no error
    fs.read_more("CLX", 21076, sub, doc2, today, {"f144": 0, "k502": 0, "periodic": 0}, fetch=fetch, company="CLOROX")
    assert "k10" not in doc2
    sub["filings"]["recent"]["primaryDocument"][2] = "missing.htm"       # z354: not served - asked for three times, then kept with its error
    doc3 = {"ticker": "CLX"}
    b3 = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 0, "k10": 5}
    for left in (4, 3):
        fs.read_more("CLX", 21076, sub, doc3, today, b3, fetch=fetch, company="CLOROX", entity=ent)
        assert "k10" not in doc3 and "k10Acc" not in doc3 and b3["k10"] == left
    fs.read_more("CLX", 21076, sub, doc3, today, b3, fetch=fetch, company="CLOROX", entity=ent)
    assert doc3["k10"]["err"] == "OSError" and doc3["k10Acc"] == "0000021076-26-000020" and "customers" not in doc3["k10"] and b3["k10"] == 2
    fs.read_more("CLX", 21076, sub, doc3, today, b3, fetch=fetch, company="CLOROX", entity=ent)
    assert b3["k10"] == 2 and "secTries" not in doc3
    # an older read whose filing isn't served any more: made over from its own sentences, never lost
    doc4 = {"ticker": "CLX", "k10Acc": "0000021076-26-000020", "k10": {"acc": "0000021076-26-000020", "ver": 2, "customers": [
        {"name": "Walmart Stores, Inc", "pct": 27.0, "kind": "revenue", "cue": True, "text": "Net sales to the Company's largest customer, Walmart Stores, Inc. and its "
         "affiliates, were 27%, 26% and 27% of consolidated net sales for each of the fiscal years ended June 30, 2026, 2025 and 2024, respectively."}], "groups": []}}
    b4 = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 0, "k10": 5}
    for _ in range(3):
        fs.read_more("CLX", 21076, sub, doc4, today, b4, fetch=fetch, company="CLOROX", entity=ent)
    assert doc4["k10"]["ver"] == sm.K10_VER and [(c["name"], c["pct"], c["yr"]) for c in doc4["k10"]["customers"]] == [("Walmart Stores, Inc.", 27.0, 2026)]
    fs.read_more("CLX", 21076, sub, doc4, today, b4, fetch=fetch, company="CLOROX", entity=ent)
    assert b4["k10"] == 2


# ---- z289: segments - the two-dimension tagging, the filing's own labels, parts under their parent --------------------
# Real XBRL instances and label files (tests/fixtures/xbrl, gzipped): Apple's FY2026 10-K (aapl-20260926, accession
# 0000320193-26-000026) and FY2023 10-K (aapl-20230930), cut here to the cover facts, the revenue facts and their contexts
# and labels; NVIDIA's FY2026 10-K (nvda-20260125) and Q2 FY2027 10-Q (nvda-20260726), Uber's and Caterpillar's Q3 2026
# 10-Qs (uber-20260930, cat-20260930) as cut down in the public fundterm test suite (github.com/OleFabS/fundterm).
# Not re-checked against EDGAR from the sandbox (sec.gov isn't reachable here).
XB = ROOT / "tests" / "fixtures" / "xbrl"


def _xb(name):
    with gzip.open(XB / f"{name}.gz", "rb") as f:
        return f.read()


def _split(name, labels=True):
    lab = sm.lab_labels(_xb(name + "_lab.xml")) if labels else None
    return sm.parse_instance(_xb(name + "_htm.xml"), labels=lab)


def _rows(d, kind):
    return [(r["label"], round(r["value"] / 1e9, 2), r.get("in"), r.get("parts"), r.get("total")) for r in (d["split"].get(kind) or [])]


def test_z289_label_file():
    lab = sm.lab_labels(_xb("aapl-20260926_lab.xml"))
    assert (lab["IPhoneMember"], lab["WearablesHomeandAccessoriesMember"], lab["IPadMember"], lab["US"], lab["CN"]) == (
        "iPhone", "Wearables, Home and Accessories", "iPad", "U.S.", "China")
    assert lab["GreaterChinaSegmentMember"] == "Greater China" and lab["OperatingSegmentsMember"] == "Operating segments"
    assert sm.schema_ref(_xb("aapl-20260926_htm.xml")) == "aapl-20260926.xsd" and sm.lab_name("aapl-20260926.xsd") == "aapl-20260926_lab.xml"
    assert sm.lab_name("https://xbrl.fasb.org/us-gaap/2026/elts/us-gaap-2026.xsd") is None and sm.lab_name(None) is None


def test_z289_apple_two_dimension_segments_and_parts():
    d = _split("aapl-20260926")
    assert (d["form"], d["period"], d["quarter"]["revenue"], d["labels"], d["schema"]) == ("10-K", "2026-09-26", 478834000000.0, True, "aapl-20260926.xsd")
    # FY2026 tags its segments with two dimensions (ASU 2023-07): read now - before z289 Apple had no segment split
    assert _rows(d, "segment") == [("Americas", 198.08, None, None, None), ("Europe", 127.6, None, None, None),
                                   ("Greater China", 82.38, None, None, None), ("Rest of Asia Pacific", 39.86, None, None, None),
                                   ("Japan", 30.91, None, None, None)]          # 127.6 + 39.86 + 30.91 is within 0.15 % of Americas: no parts
    assert _rows(d, "product") == [("Products", 355.53, None, 4, None), ("iPhone", 254.1, "Products", None, None),
                                   ("Services", 123.3, None, None, None), ("Mac", 37.93, "Products", None, None),
                                   ("Wearables, Home and Accessories", 35.58, "Products", None, None), ("iPad", 27.93, "Products", None, None)]
    assert [r[0] for r in _rows(d, "region")] == ["Other countries", "U.S.", "China"]
    old = _split("aapl-20230930")                                              # FY2023: one dimension, as before
    assert [r[0] for r in _rows(old, "segment")] == ["Americas", "Europe", "Greater China", "Rest of Asia Pacific", "Japan"]
    bare = _split("aapl-20260926", labels=False)                               # no label file: member names, countries by name
    assert [r[0] for r in _rows(bare, "region")] == ["Other Countries", "United States", "China"]
    assert "I Phone" in [r[0] for r in _rows(bare, "product")] and bare["labels"] is False


def test_z289_nvidia_uber_caterpillar():
    nv = _split("nvda-20260125")
    assert _rows(nv, "segment") == [("Compute & Networking", 193.48, None, None, None), ("Graphics", 22.46, None, None, None)]
    assert _rows(nv, "product")[:3] == [("Data Center", 193.74, None, 2, None), ("Compute", 162.36, "Data Center", None, None),
                                        ("Networking", 31.38, "Data Center", None, None)]
    assert ("OEM and Other", 0.62, None, None, None) in _rows(nv, "product")   # not a part of Data Center (sums must match exactly)
    assert [r[0] for r in _rows(nv, "region")] == ["United States", "Taiwan", "China (including Hong Kong)", "Other"]   # 'UNITED STATES' as filed
    q = _split("nvda-20260726")                                                # no DocumentType in the cut: a quarter by its ~90-day context
    assert q["quarter"]["revenue"] == 96221000000.0 and _rows(q, "product")[0] == ("Data Center", 89.02, None, 2, None)
    ub = _split("uber-20260930")
    assert [r[:2] for r in _rows(ub, "segment")] == [("Mobility", 7.52), ("Delivery", 5.49), ("Freight", 1.76)]
    cat = _rows(_split("cat-20260930"), "segment")
    assert cat[0] == ("Total sales and revenues from reportable segments", 22.56, None, 4, True)
    assert [r[0] for r in cat if r[2]] == ["Power & Energy", "Construction Industries", "Resource Industries", "Financial Products Segment"]
    assert ("All Other Segment", 0.07, None, None, None) in cat


def test_z289_nest_exact_sums_only():
    rows = [{"label": "A", "value": 100e9}, {"label": "B", "value": 60e9}, {"label": "C", "value": 40e9}, {"label": "D", "value": 39.99e9}]
    out = sm._nest(rows)
    assert [(r["label"], r.get("in"), r.get("parts")) for r in out] == [("A", None, 2), ("B", "A", None), ("C", "A", None), ("D", None, None)]
    assert all("in" not in r for r in sm._nest([{"label": "A", "value": 100e9}, {"label": "B", "value": 60e9}, {"label": "C", "value": 39.9e9}]))   # 0.1 % off: no


def test_z289_read_more_labels_and_reread():
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "Apple Inc.", "filings": {"recent": {"form": ["10-K"], "filingDate": ["2026-10-31"],
           "accessionNumber": ["0000320193-26-000026"], "primaryDocument": ["aapl-20260926.htm"], "reportDate": ["2026-09-26"], "items": [""]}}}
    files = {"000032019326000026/aapl-20260926_htm.xml": _xb("aapl-20260926_htm.xml"),
             "000032019326000026/aapl-20260926_lab.xml": _xb("aapl-20260926_lab.xml")}
    asked = []

    def fetch(u):
        asked.append(u)
        for k, v in files.items():
            if u.endswith(k):
                return v
        raise OSError("404 " + u)
    doc = {"ticker": "AAPL"}
    budget = {"f144": 0, "k502": 0, "periodic": 2, "periodicRe": 2, "proxy": 0, "k10": 0}
    assert fs.read_more("AAPL", 320193, sub, doc, today, budget, fetch=fetch, company="Apple")
    p = doc["periodic"]
    assert (p["ver"], p["labels"], budget["periodic"], budget["periodicRe"], len(asked)) == (sm.PERIODIC_VER, True, 1, 2, 2)
    assert [r["label"] for r in p["split"]["segment"]][:3] == ["Americas", "Europe", "Greater China"] and p["split"]["product"][1]["label"] == "iPhone"
    fs.read_more("AAPL", 320193, sub, doc, today, budget, fetch=fetch, company="Apple")
    assert len(asked) == 2                                                     # read once
    # a split on file from the old reader (ver 1, member names): read again from its own budget
    doc2 = {"ticker": "AAPL", "periodicAcc": "0000320193-26-000026",
            "periodic": {"acc": "0000320193-26-000026", "form": "10-K", "split": {"product": [{"label": "I Phone", "value": 1.0}]}}}
    fs.read_more("AAPL", 320193, sub, doc2, today, budget, fetch=fetch, company="Apple")
    assert (doc2["periodic"]["ver"], doc2["periodic"]["split"]["product"][1]["label"], budget["periodicRe"], budget["periodic"]) == (
        sm.PERIODIC_VER, "iPhone", 1, 1)
    # no label file: read with the member names; a failed re-read keeps what was on file and isn't asked again
    del files["000032019326000026/aapl-20260926_lab.xml"]
    doc3 = {"ticker": "AAPL"}
    fs.read_more("AAPL", 320193, sub, doc3, today, budget, fetch=fetch, company="Apple")
    assert doc3["periodic"]["labels"] is False and doc3["periodic"]["split"]["region"][1]["label"] == "United States"
    files.clear()
    doc4 = {"ticker": "AAPL", "periodicAcc": "0000320193-26-000026", "periodic": {"acc": "0000320193-26-000026", "form": "10-K", "split": {"x": []}}}
    b4 = {"f144": 0, "k502": 0, "periodic": 0, "periodicRe": 1, "proxy": 0, "k10": 0}
    fs.read_more("AAPL", 320193, sub, doc4, today, b4, fetch=fetch, company="Apple")
    assert (doc4["periodic"]["ver"], doc4["periodic"]["reErr"], doc4["periodic"]["split"], b4["periodicRe"]) == (sm.PERIODIC_VER, "OSError", {"x": []}, 0)
    doc5 = {"ticker": "AAPL"}                                                  # an old-style budget (no "periodicRe"): no error
    fs.read_more("AAPL", 320193, sub, dict(doc4, periodic=dict(doc4["periodic"], ver=1)), today, {"f144": 0, "k502": 0, "periodic": 0}, fetch=fetch)
    assert doc5 == {"ticker": "AAPL"}


def test_z289_run_order_fair():
    import fetch_sec as fs
    tick = ["AAPL", "ABBV", "AMD", "MSFT", "NVDA", "ZTS", "COST"]
    cik = {t: i for i, t in enumerate(tick)}
    hot = {cik[t] for t in ("AAPL", "ABBV", "AMD", "NVDA", "ZTS")}
    old = {"AAPL": {"moreAt": "2026-12-23T12:00:00Z"}, "ABBV": {"moreAt": "2026-12-22T12:00:00Z"}, "AMD": {"moreAt": "2026-12-23T23:00:00Z"},
           "MSFT": {"secAt": "2026-12-20T00:00:00Z"}, "COST": {"secAt": "2026-12-19T00:00:00Z"}}
    first, rest = fs.run_order(tick, cik, hot, old, {"NVDA", "AMD"})
    assert first == ["NVDA", "AMD", "ZTS", "ABBV", "AAPL"]                     # the web's names, then never read, then the oldest
    assert rest == ["COST", "MSFT"]


# ---------------------------------------------------------------------------------------------- z292
# Live check #938 (12-24 07:05 ET run): five proxies against EDGAR (BLNK, CLW, VIRT, AJG, ANET) and the rest of the 373
# board reasons by their own quotes. The sentences below are the filings' own words (BLNK 2026-05-20, CLW 2026-03-27,
# VIRT 2026-04-29, AJG 2026-03-23 read on EDGAR 12-24; the others as the reader quoted them from their 2026 proxies).
def test_z292_independence_misreads():
    def ind(txt):
        return sm.proxy_board(txt)["independent"] or {}
    i = ind("Elect four directors to the Board for a one-year term. Michael C. Battaglia has been our President, Chief Executive Officer and a "
            "director since February 2025. We believe that having a Chief Executive Officer and an independent Chairman, each with distinct "
            "responsibilities, works well for us because all but one of our directors are independent, and our Chairman is independent.")
    assert (i["n"], i["of"], i["allBut"], i["share"]) == (3, 4, 1, 0.75), i                       # BLNK: was 1 of 4 (-4)
    i = ind("CORPORATE GOVERNANCE AND BOARD OF DIRECTORS GOVERNANCE HIGHLIGHTS 57% of our independent Board members are diverse. "
            "88% of our Board members are independent. As of the Annual Meeting the Board will have 8 members, 7 of whom are independent "
            "and 4 of whom reflect diversity in gender, ethnicity, or race.")
    assert (i["n"], i["of"], i["share"]) == (7, 8, 0.875), i                                     # CLW: was 57 % (-2)
    i = ind("CORPORATE GOVERNANCE HIGHLIGHTS 57% of our independent Board members are diverse. 88% of our Board members are independent.")
    assert (i["pct"], i["share"]) == (88, 0.88), i                                               # a share OF the independents is not the board's
    i = ind("7/9 of the directors are independent: We are committed to maintaining a substantial majority of directors who are independent "
            "of the Company and management. To elect nine directors.")
    assert (i["n"], i["of"]) == (7, 9), i                                                        # ANET: was 9 of 9
    i = ind("Elect each of the 9 nominees named in the accompanying Proxy Statement as directors. Pat Gallagher currently serves as Chairman "
            "of the Board and CEO. With the exception of Mr. Gallagher, all Board members are independent and actively oversee management.")
    assert (i["n"], i["of"], i["allBut"], i["how"]) == (8, 9, 1, "allbut"), i                   # AJG: was 'all directors independent'
    i = ind("To elect nine directors. The Board determined that each of our directors and director nominees is independent under applicable "
            "Nasdaq rules, except for John C. Rademacher, who is not considered independent due to his role as our President and Chief "
            "Executive Officer.")
    assert (i["n"], i["of"], i["allBut"]) == (8, 9, 1), i                                         # OPCH: was 9 of 9
    i = ind("To elect seven directors. The Board has determined, in its business judgment, that each of the director nominees is independent "
            "under the listing standards of the New York Stock Exchange (\"NYSE\") except for our Chief Executive Officer, Jean-Michel Ribieras.")
    assert (i["n"], i["of"], i["allBut"]) == (6, 7, 1), i                                         # SLVM: was 7 of 7
    i = ind("The Board consists of 11 directors. All of the director nominees are independent directors, except Ms. Collawn, our Executive "
            "Chairman, and Mr. Tarry, our President and Chief Executive Officer.")
    assert (i["n"], i["of"], i["allBut"]) == (9, 11, 2), i                                        # TXNM: was 'all directors independent'
    # unchanged: the z285 forms
    i = ind("Our Board is comprised of eight directors. The Board has determined that all Board members, other than Mr. Cook, are independent.")
    assert (i["n"], i["of"], i["share"]) == (7, 8, 0.875), i
    i = ind("Highlights of our directors include the following: 10 out of 11 Directors are independent 8.8 years Average Director Tenure")
    assert (i["n"], i["of"]) == (10, 11), i                                                      # AXS
    i = ind("All of our directors are independent. Our Board consists of seven directors.")
    assert (i["how"], i["n"], i["of"]) == ("all", 7, 7), i


def test_z292_chair_and_lead_past_and_lists():
    def ch(txt, co=None):
        b = sm.proxy_board(txt, company=co)
        return b["chair"], b["lead"]
    # a biography's past is not today's structure (VIRT -2 was an executive Chair from 2013-2017; today the roles are separate)
    assert ch("Mr. Viola is our founder and has served as a member and Chairman Emeritus of our board of directors since July 2017. From "
              "November 2013 until July 2017, Mr. Viola served as our Executive Chairman and Chairman of our board of directors. Board of "
              "Directors Leadership Structure We currently separate the roles of chairman of the board of directors and CEO. Mr. Michael T. "
              "Viola serves as Chairman of our board of directors.") == ("separate", None)
    assert ch("Mr. Haddad was our President and Chief Executive Officer and Chairman of our Board from May 2016 until October 2021.") == (None, None)
    assert ch("Richard B. Leeds joined the Company in 1982 and served as our Chairman and CEO from April 1995 until becoming our Executive "
              "Chairman in March 2016.")[0] is None                                                                          # GIC
    assert ch("Mr. Byrne, who served as our Chief Executive Officer through February 2026 and continues to serve as our Chairman, also serves "
              "as President of the Advisor.")[0] is None                                                                     # FBRT
    assert ch("Mr. Collis entered into the Collis Employment Agreement in March 2024 that provided for his continued service as Chairman and "
              "CEO until September 30, 2024 and his subsequent service as Executive Chairman through his retirement.")[0] is None     # COR
    assert ch("Prior to his current role as Chief Executive Officer, Aneel was our Executive Chair from February 2024 to February 2026.")[0] is None
    assert ch("Mr. Spence previously served as Zevia's Chief Executive Officer and Chair of the board of directors from March 2021 through "
              "July 2022.")[0] is None                                                                                       # ZVIA
    assert ch("Named executive officers consisting of (1) each individual who served as our Executive Chairman, CEO or CFO at any time during "
              "the previous fiscal year.")[0] is None                                                                        # TXNM
    assert ch("A lead independent director to be appointed in the event the roles of Chair and CEO are held by the same person.") == (None, None)
    # today's, said so
    assert ch("Hilton H. Howell, Jr. has served as our Executive Chairman and Chief Executive Officer since January 2, 2019.")[0] == "combined"
    assert ch("Joseph DeVivo has served as our Chief Executive Officer and Chairperson of our board of directors since April 2023.")[0] == "combined"
    assert ch("Pat Gallagher currently serves as Chairman of the Board and CEO.")[0] == "combined"                           # AJG
    assert ch("Mr. Lacerte is our Chairman and Chief Executive Officer and Ms. Kline is the Lead Independent Director of the Board.") == ("combined", "yes")
    # a former, a hypothetical, another company's or a listed lead director is not this board's
    for txt in ("John E. Rau served as a director of the Company since June 1994 and as Lead Independent Director since January 2016 until his "
                "passing in April 2025.",                                                                                    # FR
                "Ms. Reichelderfer previously served as Lead Independent Director and Chair of the Compensation and Benefits Committee until "
                "April 22, 2025.",                                                                                           # FSS
                "Mr. Aggarwal previously served as our Lead Independent Director from April 2023 to August 2025.",           # LYFT
                "Prior to his appointment as Chairman, Mr. Safenowitz served as the Company's Lead Independent Director.",     # GTY
                "In 2024, Mr. Landesberg served as executive chair of the Board and Mr. Replogle as lead independent director.",  # GROV
                "Mr. Logan brings more than 20 years of board experience, having served as Lead Director, Board Chair and Audit Committee "
                "Chair for public companies and nonprofit organizations.",                                                   # AGM
                "Board leadership As a Board chair, lead director or committee chair equips directors to lead our Board.",   # AVTR
                "In the event the Chairperson is not independent, the independent directors will designate one independent director to serve "
                "as the Lead Director until an independent Chairperson is appointed.",                                       # FCPT
                "The chairman or lead independent director of the Board (currently, Mr. van Montfrans) receives a supplemental fee."):  # BLNK
        assert ch(txt)[1] is None, txt
    assert ch("Since January 1, 2025, Ms. Wittman has served as the lead independent director.")[1] == "yes"                 # NTST
    assert ch("On May 5, 2026, the Board appointed Mr. Chen as the Lead Independent Director of the Company.")[1] == "yes"   # FFAI: 'May 5' is a date
    assert ch("The Board may appoint a lead independent director.")[1] is None
    assert ch("Ursula Capital Partners served as a financial advisor to Michael Walrath, our Chief Executive Officer and Chairman of our Board "
              "of Directors, in connection with his proposal.")[0] == "combined"                                          # YEXT: another's past
    assert ch("Prior to serving as the Non-Executive Chairman, Ms. Haussler was the Chief Executive Officer of Opus Capital Management LLC "
              "from 1996 until 2019.")[0] == "independent"                                                                  # VRT: today's role
    assert ch("Susan A. Decker is the Board's lead independent director.")[1] == "yes"
    assert sm.PROXY_VER == 2


def test_z292_conduct_definition_is_a_term():
    cpri = ("The Reddien Employment Agreement defines \u201cCause\u201d as the occurrence of any of the following events: (i) Mr. Reddien\u2019s gross "
            "negligence, willful misconduct or dishonesty in performing his duties under the Reddien Employment Agreement; (ii) Mr.")
    assert sm.conduct_hit(cpri) is None
    assert sm.pay_502("Item 5.02 Appointment of Chief Financial Officer. " + cpri + " conviction of a felony.", item=False) == []
    assert sm.pay_entry_ok({"kind": "conduct", "sentence": cpri, "v": 2}) is False                      # kept by z280's reader: judged again
    real = "On March 3, 2026, the Board terminated Mr. Smith's employment for cause following an investigation into violations of the Code."
    assert sm.conduct_hit(real) and sm.pay_entry_ok({"kind": "conduct", "sentence": real, "v": 2})
    long_one = "On March 3, 2026, the Board accepted the resignation of Mr. Smith " + "and approved the related agreements " * 9 + "for cause."
    assert sm.pay_entry_ok({"kind": "conduct", "sentence": long_one[:300], "v": 2})                  # the word past 300 chars: kept as read


def _embed_in_schema(lab_bytes):
    """A Donnelley-style schema: the label linkbase (and a presentation link beside it) inside the .xsd."""
    lab = lab_bytes.decode("utf-8")
    lab = lab[lab.index("<link:linkbase"):] if "<link:linkbase" in lab else lab[lab.index("?>") + 2:]
    pre = ('<link:presentationLink xlink:type="extended" xlink:role="http://www.apple.com/role/x">'
           '<link:loc xlink:type="locator" xlink:href="aapl-20260926.xsd#aapl_IPhoneMember" xlink:label="loc_0"/></link:presentationLink>')
    lab = lab.replace("</link:linkbase>", pre + "</link:linkbase>", 1)
    return ('<?xml version="1.0" encoding="utf-8"?><xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" '
            'targetNamespace="http://www.apple.com/20260926"><xs:annotation><xs:appinfo>' + lab +
            '</xs:appinfo></xs:annotation><xs:element name="IPhoneMember" id="aapl_IPhoneMember"/></xs:schema>').encode("utf-8")


def test_z292_labels_inside_the_schema():
    xsd = _embed_in_schema(_xb("aapl-20260926_lab.xml"))
    lab = sm.lab_labels(xsd)
    assert (lab["IPhoneMember"], lab["IPadMember"], lab["US"], lab["GreaterChinaSegmentMember"]) == ("iPhone", "iPad", "U.S.", "Greater China")
    assert lab == sm.lab_labels(_xb("aapl-20260926_lab.xml"))                       # the same labels as the separate file
    assert sm.lab_labels(b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:element name="x"/></xs:schema>') == {}
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "Apple Inc.", "filings": {"recent": {"form": ["10-K"], "filingDate": ["2026-10-31"],
           "accessionNumber": ["0000320193-26-000026"], "primaryDocument": ["aapl-20260926.htm"], "reportDate": ["2026-09-26"], "items": [""]}}}
    files = {"000032019326000026/aapl-20260926_htm.xml": _xb("aapl-20260926_htm.xml"), "000032019326000026/aapl-20260926.xsd": xsd}
    asked = []

    def fetch(u):
        asked.append(u.split("/")[-1])
        for k, v in files.items():
            if u.endswith(k):
                return v
        raise OSError("404 " + u)
    doc = {"ticker": "AAPL"}
    budget = {"f144": 0, "k502": 0, "periodic": 1, "periodicRe": 1, "proxy": 0, "k10": 0}
    fs.read_more("AAPL", 320193, sub, doc, today, budget, fetch=fetch, company="Apple")
    p = doc["periodic"]
    assert asked == ["aapl-20260926_htm.xml", "aapl-20260926_lab.xml", "aapl-20260926.xsd"], asked
    assert (p["labels"], p["labelsFrom"], p["labelsV"], p["split"]["product"][1]["label"]) == (True, "xsd", sm.LABELS_V, "iPhone"), p
    # read by z289 without labels (the 07:05 ET run's 25): read once more from the re-read budget, then not again
    doc2 = {"ticker": "AAPL", "periodicAcc": "0000320193-26-000026",
            "periodic": dict(p, labels=False, labelsFrom=None, labelsV=None, split={"product": [{"label": "I Phone", "value": 1.0}]})}
    b2 = {"f144": 0, "k502": 0, "periodic": 0, "periodicRe": 2, "proxy": 0, "k10": 0}
    fs.read_more("AAPL", 320193, sub, doc2, today, b2, fetch=fetch, company="Apple")
    assert (doc2["periodic"]["labels"], doc2["periodic"]["labelsFrom"], b2["periodicRe"]) == (True, "xsd", 1), doc2["periodic"]
    del files["000032019326000026/aapl-20260926.xsd"]                               # no labels anywhere: member names, asked once
    doc3 = {"ticker": "AAPL", "periodicAcc": "0000320193-26-000026", "periodic": dict(doc2["periodic"], labels=False, labelsV=None)}
    fs.read_more("AAPL", 320193, sub, doc3, today, b2, fetch=fetch, company="Apple")
    assert (doc3["periodic"]["labels"], doc3["periodic"]["labelsV"], b2["periodicRe"]) == (False, sm.LABELS_V, 0), doc3["periodic"]
    n = len(asked)
    fs.read_more("AAPL", 320193, sub, doc3, today, {"f144": 0, "k502": 0, "periodic": 0, "periodicRe": 5, "proxy": 0, "k10": 0}, fetch=fetch)
    assert len(asked) == n                                                          # not again


def test_z292_older_proxies_read_again_first():
    import fetch_sec as fs
    today = date(2026, 12, 17)
    sub = {"name": "IMMIX BIOPHARMA, INC.", "filings": {"recent": {
        "form": ["DEF 14A"], "filingDate": ["2026-04-20"], "accessionNumber": ["0001493152-26-000005"],
        "primaryDocument": ["formdef14a.htm"], "reportDate": [""], "items": [""]}}}
    html = ("<html><body>" + _px("immix-2022").replace("\n", "<br>") + "</body></html>").encode()

    def fetch(u):
        return html
    doc = {"ticker": "IMMX", "proxyAcc": "0001493152-26-000005",
           "proxy": {"acc": "0001493152-26-000005", "filed": "2026-04-20", "ver": 1, "board": {"ver": 1, "read": True}}}
    budget = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 0, "proxyRe": 1, "k10": 0}
    fs.read_more("IMMX", 1873835, sub, doc, today, budget, fetch=fetch, company="IMMIX")
    assert (doc["proxy"]["ver"], doc["proxy"]["board"]["ver"], budget["proxyRe"], budget["proxy"]) == (sm.PROXY_VER, sm.PROXY_VER, 0, 0), doc["proxy"]
    assert doc["proxy"]["board"]["independent"]["n"] == 4
    tick = ["AAA", "BBB", "CCC", "DDD"]
    cik = {t: i for i, t in enumerate(tick)}
    old = {"AAA": {"secAt": "2026-12-01T00:00:00Z"}, "BBB": {"secAt": "2026-12-20T00:00:00Z", "proxy": {"acc": "x", "ver": 1}},
           "CCC": {"secAt": "2026-12-10T00:00:00Z", "proxy": {"acc": "y", "ver": sm.PROXY_VER}}, "DDD": {"secAt": "2026-12-05T00:00:00Z"}}
    first, rest = fs.run_order(tick, cik, set(), old, set())
    assert first == [] and rest == ["BBB", "AAA", "DDD", "CCC"]                     # an older reader's proxy first, then the longest unvisited


# ---------------------------------------------------------------------------------------------- z293
# Live checks #944 / #945 (12-24): the 10-K customer names z288 kept - sentences from the filings' 10-Ks as the reader
# quoted them (KIM, CHD, MUX, EVC, MTZ, AIR, ASPN, AM 2025 10-Ks; AAPL's heading line shortened).
Z293_KIM = ("At December 31, 2025, the Company’s five largest tenants were The TJX Companies, Ross Stores, Burlington Stores, Inc., "
            "Amazon/Whole Foods Market, and Albertsons Companies, Inc., which represented 3.8%, 1.9%, 1.8%, 1.8% and 1.7%, respectively, "
            "of the Company’s annualized base rental revenues.")


def test_z293_customer_names_need_evidence():
    known = {"tjx", "rossstores", "amazon", "gm", "anteroresources", "walmart"}
    r = sm.customers_10k(Z293_KIM, "Kimco", ["Kimco Realty Corporation"], known=known, tickers={"TJX", "GM"})["customers"]
    assert [(c["name"], c["pct"], c.get("together")) for c in r] == [
        ("TJX", 3.8, None), ("Ross Stores", 1.9, None), ("Burlington Stores, Inc.", 1.8, None), ("Amazon/Whole Foods Market", 1.8, None),
        ("Albertsons Companies, Inc.", 1.7, None)], r                                 # one share each - not 3.8 % together
    r = sm.customers_10k(Z293_KIM, "Kimco", ["Kimco Realty Corporation"])["customers"]
    assert [(c["name"], c["pct"]) for c in r][:2] == [("Ross Stores", 1.9), ("Burlington Stores, Inc.", 1.8)]   # a dropped name moves no share
    chd = ("49 CHURCH & DWIGHT CO., INC AND SUBSIDIARIES (Dollars in millions, except share and per share data) OTHER ITEMS Market risk "
           "Concentration of Risk A group of four customers accounted for approximately 44%, 43% and 44% of consolidated net sales in 2025, "
           "2024, and 2023, respectively, of which a single customer (Walmart Inc. and its affiliates) accounted for approximately 23%, 23% "
           "and 23% of consolidated net sales in 2025, 2024, and 2023, respectively. The market risk of our concentration is managed.")
    r = sm.customers_10k(chd, "CHURCH", ["CHURCH & DWIGHT CO INC /DE/"])
    assert [(c["name"], c["pct"]) for c in r["customers"]] == [("Walmart Inc.", 23.0)] and [(g["pct"], g["who"]) for g in r["groups"]] == [
        (44.0, "A group of four customers")], r                                    # no 'INC AND SUBSIDIARIES Dollars', 'Concentration'
    mux = ("The mining operations sold to customers. During the year ended December 31, 2025, 55% of the total sales from the San José mine "
           "were made to three companies: Aurubis accounted for 21% of the total sales; LS Mining, a Korean Company accounted for 20% of the "
           "total sales and Trafigura, accounted for 14% of the total sales.")
    assert [(c["name"], c["pct"]) for c in sm.customers_10k(mux, "McEwen", ["McEwen Mining Inc."])["customers"]] == [("Aurubis", 21.0), ("Trafigura", 14.0)]
    none = {"customers": [], "groups": []}
    for t in ("Minimum base rental revenues, operating expense reimbursements, and percentage rents accounted for 98% of the Company's total revenues.",
              "Operating Expenses Operating expenses accounted for 32% of net sales in 2026 and 31% in 2025, and operating expenses rose.",
              "Of this amount, revenue generated by our media segment accounted for approximately 39%, and revenue generated by our ATS "
              "segment accounted for approximately 61% of total revenue.",
              "These acquisitions are included in the 2025 consolidated financial statements in this Form 10-K. Collectively, these four "
              "acquisitions’ total assets constituted approximately 2% of the Company’s total assets and less than 1% of the Company’s revenue.",
              "Management excluded the internal control activities of American Distributors Holding Co., LLC, HAECO Americas and Aerostrat "
              "Corp. which constituted approximately 7.6% of total sales and 11.8% of total assets."):
        assert sm.customers_10k(t, known=known | {"ats", "form"}, tickers={"ATS", "FORM"}) == none, (t, sm.customers_10k(t, known=known | {"ats"}))
    r = sm.customers_10k("In 2024, GM represented 64% of our total revenue and was our only customer representing 10% or more of our revenue.",
                         "Aspen", ["Aspen Aerogels Inc"], known=known, tickers={"GM"})["customers"]
    assert [(c["name"], c["pct"]) for c in r] == [("GM", 64.0)]
    am = ("Antero Resources is our most significant customer and has accounted for substantially all of our revenue since inception. "
          "Antero accounted for 99% of our revenue in 2025.")
    r = sm.customers_10k(am, "Antero", ["Antero Midstream Corporation"], known=known)["customers"]
    assert [(c["name"], c["all"]) for c in r] == [("Antero Resources", True)], r       # 'Antero' alone is the filer's own word
    r = sm.customers_10k("Gallagher Re accounted for 12% of brokerage revenues from customers.", "Arthur", ["Arthur J. Gallagher & Co."])
    assert r["customers"] == [], r                                                    # its own unit
    assert sm.customer_name_ok("Walgreens", lower={"stores"}) and not sm.customer_name_ok("Furthermore", lower=set())
    assert not sm.customer_name_ok("California", lower=set()) and not sm.customer_name_ok("Sterno’s", lower=set())
    assert not sm.customer_name_ok("NBC-affiliated", lower=set()) and not sm.customer_name_ok("AUM", tickers={"GM"}, lower=set())
    assert sm.customer_name_ok("McLane Company, Inc") and not sm.customer_name_ok("Korean Company")
    assert not sm.customer_name_ok("Form", known={"form"}) and sm.customer_name_ok("Walmart/Sam’s Club", known={"walmart"})


def _key10(refresh):
    """Score the reader against the answer key -> (right, not a customer, wrong share / year / unit, missed)."""
    with gzip.open(K10 / "customers-key.json.gz", "rt", encoding="utf-8") as f:
        key = json.load(f)
    known, tick = set(key["known"]), set(key["tickers"])
    voc = "ordinary words of a filing: " + " ".join(key["words"]) + "."
    plain = lambda s: re.sub(r"[^a-z0-9]", "", re.sub(r"s(?=companies|samclub|sportinggoods|$)", "", s))      # noqa: E731

    def val(c):
        return c["pct"] if c.get("pct") is not None else f"T{c['together']:g}" if c.get("together") is not None else "all" if c.get("all") else f">{c.get('min') or 10:g}" if c.get("atLeast") else None
    n, bad = {"right": 0, "no customer": 0, "wrong": 0, "missed": 0}, []
    for r in key["filings"]:
        if refresh:                                               # the stored sentences, made over offline (what the web shows at once)
            k = {"ver": 2, "groups": [], "customers": [{"name": a, "kind": b, "cue": c, "text": ""} for a, b, c in r["old"]] + [{"name": "", "text": s} for s in r["text"]]}
            got = sm.k10_refresh(k, known, tick, company=r["names"][0], names=r["names"])["customers"]
        else:
            got = sm.customers_10k(voc + " Text: " + ". Text: ".join(r["text"]), r["names"][0], r["names"], known=known, tickers=tick)["customers"]
        left = {(a, b): (c, d, e, f) for a, b, c, d, e, f in r["key"]}
        for c in got:
            a = plain(sm.name_core(c["name"]))
            hit = next((q for q in left if q[1] == c["kind"] and (plain(q[0]) == a or min(len(a), len(plain(q[0]))) >= 2 and (plain(q[0]).startswith(a) or a.startswith(plain(q[0]))))), None)
            if hit is None:
                n["no customer"] += 1
                bad.append((r["t"], c["name"], val(c)))
                continue
            v, yr, unit, _ = left.pop(hit)
            ok = val(c) == v and (not yr or c.get("yr") == int(yr[-4:])) and (bool(unit) == bool(c.get("base")))
            n["right" if ok else "wrong"] += 1
            if not ok:
                bad.append((r["t"], c["name"], val(c), c.get("yr"), c.get("base"), "key", v, yr, unit))
        miss = [q for q, w in left.items() if w[3] != "optional"]
        n["missed"] += len(miss)
        bad += [(r["t"], "missed", q) for q in miss]
    return n, bad


def test_z354_the_answer_key():
    """238 sentences of 171 10-Ks read by hand. The z293 reader: 138 right, 128 no customer, 53 another share, 36 missed."""
    for refresh in (True, False):
        n, bad = _key10(refresh)
        assert n["right"] >= 233 and n["no customer"] <= 3 and n["wrong"] <= 3 and n["missed"] <= 5, (refresh, n, bad)


def _c10(text, names=("Filer Industries, Inc.",), known=(), full="We sell to customers under contracts. "):
    r = sm.customers_10k(full + text, names[0], list(names), known=set(known), tickers=set())
    return r["customers"], r["groups"]


def _share10(c):
    return {k: c[k] for k in ("pct", "together", "min", "hi", "yr", "base", "all") if c.get(k)}


def test_z354_whose_share_and_whose_year():
    known = {"walmart", "target", "huawei", "apple", "ford", "generalmotors", "usfoods", "sysco", "kroger", "amazon", "homedepot", "lowe"}
    one = lambda t, **k: [(c["name"], _share10(c)) for c in _c10(t, known=known, **k)[0]]      # noqa: E731
    # the newest year's share, wherever it stands
    assert one("Huawei accounted for approximately 41% of our net sales during 2024 and 0.1% of our net sales during 2025.") == [("Huawei", {"pct": 0.1, "yr": 2025})]
    assert one("Walmart accounted for 11%, 12% and 15% of our net sales in fiscal 2024, 2025 and 2026, respectively.") == [("Walmart", {"pct": 15.0, "yr": 2026})]
    assert one("Our largest customer, Walmart, represented 16% in 2025 and 2024 and 15% in 2023 of our net sales.") == [("Walmart", {"pct": 16.0, "yr": 2025})]
    assert one("For the years ended December 31, 2024 and 2023, Amazon.com, Inc. accounted for 10% and 11%, respectively, of our net sales.") == [("Amazon.com, Inc.", {"pct": 10.0, "yr": 2024})]
    # one share each, one for all, one a year
    assert one("Walmart, Target and Kroger accounted for 31%, 28% and 24%, respectively, of our net sales in 2025.") == [
        ("Walmart", {"pct": 31.0, "yr": 2025}), ("Target", {"pct": 28.0, "yr": 2025}), ("Kroger", {"pct": 24.0, "yr": 2025})]
    assert one("During 2026, 2025 and 2024, revenues from Walmart, Target and Kroger collectively accounted for 60%, 51% and 45% of our total revenues, respectively.") == [
        (n, {"together": 60.0, "yr": 2026}) for n in ("Walmart", "Target", "Kroger")]
    assert [c for c, _ in one("Sales to The Home Depot and Lowe’s together made up 51% of our fiscal 2026 net sales and 20% of our accounts receivable.")] == ["Home Depot", "Lowe’s"] * 2
    # floors and ceilings
    assert one("Walmart and Target each accounted for more than 10% of our net sales.") == [("Walmart", {"min": 10.0}), ("Target", {"min": 10.0})]
    assert one("Purchases from two suppliers, Walmart and Target, represent over 25% of our total purchases.") == [("Walmart", {"min": 25.0}), ("Target", {"min": 25.0})]
    assert one("Sales to Walmart represented less than 5% of our net sales in 2026.") == []
    # a segment's, a unit's, a market's
    assert one("The largest customers of our Foodservice segment, Sysco and US Foods, accounted for 40.8% of the segment’s net sales in fiscal 2026.") == [
        ("Sysco", {"together": 40.8, "yr": 2026, "base": "Foodservice segment"}), ("US Foods", {"together": 40.8, "yr": 2026, "base": "Foodservice segment"})]
    assert one("Walmart accounted for approximately 37% of AEC’s Net revenues in 2025.") == [("Walmart", {"pct": 37.0, "yr": 2025, "base": "AEC"})]
    assert one("Walmart accounted for approximately 74% of our Crypto services revenue in 2025.") == [("Walmart", {"pct": 74.0, "yr": 2025, "base": "Crypto services"})]
    assert one("Walmart represented 30% of net sales from our Power Solutions business in 2025.") == [("Walmart", {"pct": 30.0, "yr": 2025, "base": "Power Solutions business"})]
    assert one("The three largest retailers, Walmart, Target and Kroger, accounted for 70% of global grocery sales in 2025.") == []
    assert one("Walmart represented 16% of our assets under management in 2025, and 4% of our employees.") == []


def test_z354_sentences_turned_round_and_tables():
    known = {"walmart", "target", "amazon", "bankofamerica", "cocacola"}
    r, g = _c10("In 2025, 68% of our consolidated revenue was from the U.S. government, 15% was from U.S. commercial customers, 8% was from non-U.S. "
                "government customers and the remaining 9% was from non-U.S. commercial customers.")
    assert [(c["name"], _share10(c)) for c in r] == [("U.S. government", {"pct": 68.0, "yr": 2025})]      # General Dynamics: it said 8 %
    r, g = _c10("The Company had one customer that represented 28% of total revenue for the year ended December 31, 2025 (i.e., Amazon, primarily for our affiliate "
                "transactions), one customer that represented 30% of total revenue for the year ended December 31, 2024.", known=known)
    assert [(c["name"], _share10(c)) for c in r] == [("Amazon", {"pct": 28.0, "yr": 2025})] and g == []       # the unnamed twin isn't listed again
    r, _ = _c10("As of December 31, 2025, only Bank of America (4.3%) and Asurion (3.5%) accounted for more than 3% of our annualized GAAP revenues.", known=known)
    assert [(c["name"], c["pct"]) for c in r] == [("Bank of America", 4.3), ("Asurion", 3.5)]
    r, g = _c10("The following customers individually accounted for greater than 10% of the Company’s net sales: Fiscal year ended March 31, 2026 2025 2024 Target 18 % 23 % 25 % "
                "Walmart 13 % 16 % 17 % Amazon * 12 % * Customer A 11 % * *.", known=known)
    assert [(c["name"], _share10(c)) for c in r] == [("Target", {"pct": 18.0, "yr": 2026}), ("Walmart", {"pct": 13.0, "yr": 2026}), ("Amazon", {"pct": 12.0, "yr": 2025})]
    assert [(x["who"], x["pct"], x["yr"]) for x in g] == [("Customer A", 11.0, 2026)]
    r, _ = _c10("The Company’s next largest customer, the Government of Puerto Rico, represented 5%, 5%, and 7% of total revenues in 2025, 2024 and 2023, respectively.")
    assert [(c["name"], c["pct"]) for c in r] == [("Government of Puerto Rico", 5.0)]
    r, _ = _c10("7-Eleven, Inc. accounted for approximately 13% of total revenues.")
    assert [(c["name"], c["pct"]) for c in r] == [("7-Eleven, Inc.", 13.0)]


def test_z354_words_that_are_no_customers():
    words = ("The Company sells activation and mountain resort services; concentration, dependence and topic are ordinary words. ")
    for t in ("Our operations are grouped into three reportable segments: Mountain, Lodging and Real Estate, which represented approximately 88%, 12% and 0%, respectively, of our net revenue.",
              "Activation accounted for approximately 19% of our revenue for the year ended December 31, 2025.",
              "Revenues from contracts with customers, within the scope of Topic 606, represent approximately 84% of consolidated revenues.",
              "Customer Dependence None of our tenants accounted for more than 10% of total rental revenues in 2025.",
              "Shell eggs accounted for approximately 95% of our net revenue in fiscal 2025.",
              "Sales to Israel, Ukraine, Venezuela, Russia, and Belarus represent less than 1% of total consolidated sales.",
              "Rental revenues from Hampton Roads properties represented 35% of the Company’s rental revenues in 2025.",
              "Company-operated Coffeehouses Revenue from company-operated coffeehouses accounted for 82% of total net revenues during fiscal 2026.",
              "GRE’s revenues represented approximately 95.3% of our consolidated revenues in 2025.",
              "Kronos’ largest ten customers accounted for approximately 35% of net sales in 2025."):
        r, _ = _c10(words + t, known={"shell"})
        assert r == [], (t, r)
    # nobody over 10 % is no customer of 10 %
    for t in ("No single customer accounted for more than 10% of our revenue in 2025.", "While no one client accounted for over 10% of our revenue for fiscal 2026, we face collection risk.",
              "We did not have any customers that accounted for 10% or more of our total revenue.", "None of the Company’s customers individually accounted for 10% or more of net sales."):
        assert _c10(t) == ([], []), (t, _c10(t))
    g = _c10("We have no material customer concentration, as our top 25 customers made up 10%, 8% and 7% of our revenue in 2025, 2024, and 2023, respectively.")[1]
    assert [(x["who"], x["pct"], x["yr"]) for x in g] == [("our top 25 customers", 10.0, 2025)]
    g = _c10("Two customers accounted for 20% and 10% of our accounts receivable as of December 31, 2025. Our top ten customers accounted for 17% of our Performance Coatings net sales in 2025.")[1]
    assert [(x["who"], x["pct"], x.get("each"), x.get("base")) for x in g] == [("Our top ten customers", 17.0, None, "Performance Coatings"), ("Two customers", 20.0, [20.0, 10.0], None)]


def test_z293_k10_made_over_and_profile():
    junk = {"acc": "x", "ver": 1, "profile": "AutoZone Websites 11 \u200b Information about our Executive Officers 11 Item 1A.",
            "customers": [{"name": "Operating Expenses Operating", "pct": 32.0, "kind": "revenue", "cue": True,
                           "text": "Operating Expenses Operating expenses accounted for 32% of net sales in 2026."},
                          {"name": "TJX", "pct": None, "together": 3.8, "kind": "revenue", "cue": True, "text": Z293_KIM},
                          {"name": "Ross Stores", "pct": None, "together": 3.8, "kind": "revenue", "cue": True, "text": Z293_KIM}]}
    r = sm.k10_refresh(junk, known={"tjx", "rossstores", "amazon"}, tickers={"TJX"}, company="Kimco", names=["Kimco Realty Corporation"])
    assert [(c["name"], c["pct"]) for c in r["customers"]] == [("TJX", 3.8), ("Ross Stores", 1.9), ("Burlington Stores, Inc.", 1.8),
                                                              ("Amazon/Whole Foods Market", 1.8), ("Albertsons Companies, Inc.", 1.7)], r
    assert r["profile"] is None and r["madeOver"] == sm.K10_VER and junk["customers"][0]["name"] == "Operating Expenses Operating"
    assert sm.k10_refresh(dict(junk, ver=sm.K10_VER)) == dict(junk, ver=sm.K10_VER)              # today's reader: as it is
    bhr = ("Our Company We are an externally-advised Maryland corporation formed in 2013 that invests primarily in high revenue per available "
           "room luxury hotels and resorts. High RevPAR, for purposes of our investment strategy, means RevPAR of at least twice the average.")
    assert sm.k10_refresh({"ver": 1, "profile": bhr})["profile"].endswith("luxury hotels and resorts.")
    for p in ("eBay” or the “Company” in this Annual Report on Form 10-K, we mean eBay Inc. and its consolidated subsidiaries.",
              "ARMOUR Residential REIT, Inc. (“ARMOUR”) and its subsidiaries.", "Amounts may not reconcile due to rounding differences.",
              "Millrose and any Lennar Related Ventures, as described in “Part I, Item 1. Business—Operational Agreements with Lennar.” "
              "Board means the Board of Directors."):
        assert not sm.profile_ok(p), p
    for p in ("The Company designs, manufactures and markets smartphones, personal computers, tablets, wearables and accessories.",
              "We have been building homes for nearly 70 years, with over 700,000 homes built since our founding in 1957.",
              "Clients We provide diversified investment management and related services through our three distribution channels."):
        assert sm.profile_ok(p), p
    assert sm.K10_VER == 3


def test_z293_read_order_and_k10_reread_budget():
    import fetch_sec as fs
    tick = ["AAA", "BBB", "CCC", "NVDA", "EEE"]
    cik = {t: i for i, t in enumerate(tick)}
    old = {"AAA": {"secAt": "2026-12-01T00:00:00Z", "periodicAcc": "p", "k10Acc": "k", "proxyAcc": "x"},
           "BBB": {"secAt": "2026-12-20T00:00:00Z", "k10": {"acc": "k", "ver": 1}},
           "CCC": {"secAt": "2026-12-10T00:00:00Z", "k10": {"acc": "k", "ver": sm.K10_VER}},
           "NVDA": {"secAt": "2026-12-23T00:00:00Z"}, "EEE": {"secAt": "2026-12-05T00:00:00Z"}}
    first, rest = fs.run_order(tick, cik, set(), old, {"NVDA", "AAA"})
    assert rest == ["BBB", "NVDA", "AAA", "EEE", "CCC"], rest        # an older 10-K read, then a web name never read, then the oldest visit
    today = date(2026, 12, 17)
    sub = {"name": "CLOROX CO /DE/", "filings": {"recent": {"form": ["10-K"], "filingDate": ["2026-08-10"],
           "accessionNumber": ["0000021076-26-000020"], "primaryDocument": ["clx-20260630.htm"], "reportDate": ["2026-06-30"], "items": [""]}}}
    html = ("<html><body>" + _k10("clorox-2016-10k").replace("\n", "<br>") + "</body></html>").encode()
    doc = {"ticker": "CLX", "k10Acc": "0000021076-26-000020", "k10": {"acc": "0000021076-26-000020", "ver": 1, "customers": []}}
    budget = {"f144": 0, "k502": 0, "periodic": 0, "proxy": 0, "k10": 0, "k10Re": 1}
    assert fs.read_more("CLX", 21076, sub, doc, today, budget, fetch=lambda u: html, company="CLOROX",
                        entity={"names": ["Clorox Co", "CLOROX CO /DE/"], "former": []}, known={"walmartstores"}, tickers={"WMT"})
    assert (doc["k10"]["ver"], budget["k10Re"], budget["k10"]) == (sm.K10_VER, 0, 0)
    assert [(c["name"], c["pct"]) for c in doc["k10"]["customers"]] == [("Walmart Stores, Inc.", 27.0)]

# z348 - sentences as filed: what the 5.02 reader made of them until 12-30 is in the comment
Z348_502 = [
    # a title broken across two lines (NVIDIA 11-11 and Rafael: no title; a second function named _sentences had replaced the reader's)
    ("NVDA", "On November 11, 2026, the Board of Directors, or the Board, of NVIDIA Corporation accepted the resignation of Jen-Hsun Huang, as NVIDIA’s President, Chief\n Executive "
             "Officer and member of the Board, effective immediately.", [("Jen-Hsun Huang", "resigned", ["President", "CEO", "Director"])]),
    ("Rafael Holdings, Inc.", "(b) On April 23, 2025, William Conkling resigned as Chief Executive\n Officer and President of Rafael Holdings, Inc. (the “Company”), effective May 31, 2025.",
     [("William Conkling", "resigned", ["CEO", "President"])]),
    # no title was found in any of these
    ("CARMAX INC", "On November 4, 2025, the Board of Directors of the Company (the “Board”) terminated the employment of William D. Nash, the Company’s President and Chief Executive Officer, "
                   "effective December 1, 2025, pursuant to his Severance Agreement.", [("William D. Nash", "terminated", ["President", "CEO"])]),
    ("Warner Music Group Corp.", "On July 31, 2026, Armin Zerza stepped down for personal reasons as Chief Financial Officer and Chief Operating Officer of Warner Music Group Corp. (the “Company”).",
     [("Armin Zerza", "resigned", ["CFO", "COO"])]),
    ("Cintas", "On March 31, 2025, J. Michael Hansen notified Cintas Corporation (the “Company”) of his intent to retire from his role as Executive Vice President & Chief Financial Officer (“CFO”).",
     [("J. Michael Hansen", "resigned", ["Executive Vice President", "CFO"])]),
    ("Fortive Corp", "In addition, on August 30, 2024, Charles E. McLaughlin notified the Company of his decision to retire as Senior Vice President and Chief Financial Officer of the Company by the end "
                     "of the first quarter of 2025.", [("Charles E. McLaughlin", "resigned", ["Senior Vice President", "CFO"])]),
    ("DT Midstream", "On May 8, 2026, Melissa Cox was terminated without cause from her position as Executive Vice President and Chief Administrative Officer effective immediately.",
     [("Melissa Cox", "terminated", ["Executive Vice President", "Chief Administrative Officer"])]),
    ("Zscaler, Inc.", "On June 23, 2025, Zscaler, Inc. (the “Company”) announced the departure of Syam Nair, the Chief Technology Officer of the Company, with such departure to be effective on July 4, 2025.",
     [("Syam Nair", "resigned", ["CTO"])]),
    ("Snowflake Inc.", "Effective February 27, 2024, Frank Slootman retired as Chief Executive Officer of Snowflake Inc. (the “Company”), and Sridhar Ramaswamy was appointed to succeed Mr. Slootman as the "
                       "Company’s new Chief Executive Officer.", [("Frank Slootman", "resigned", ["CEO"]), ("Sridhar Ramaswamy", "appointed", ["CEO"])]),
    ("Atmos Energy", "On November 3, 2026, Kim R. Cocklin notified Atmos Energy Corporation (the “Company”) of his decision to retire from the board of directors of the Company (the “Board”) and from the role "
                     "of Chairman of the Board, effective as of the date of the annual meeting.", [("Kim R. Cocklin", "resigned", ["Director", "Chair"])]),
    ("STEEL DYNAMICS INC", "On November 4, 2024, James Marcuccilli resigned from the Steel Dynamics, Inc. (the “Company”) Board of Directors (the “Board”) and from his positions as a member of the Audit Committee.",
     [("James Marcuccilli", "resigned", ["Director"])]),
    ("AEON", "Jost Fisher will step down as Interim President and Chief Executive Officer but will continue to serve as chairman of the Board, a member of the audit committee and chair of the compensation "
             "committee.", [("Jost Fisher", "resigned", ["Interim President", "Interim CEO"])]),
    # the title was messy: 'Company’s Executive Vice President', 'Position of Senior Vice President', 'To Act As The Company’S …'
    ("MARKETAXESS HOLDINGS INC", "On February 21, 2024, MarketAxess Holdings Inc. (the “Company”) appointed Ilene Fiszel Bieler as Chief Financial Officer of the Company and to act as the Company’s principal "
                                 "financial officer for purposes of the Company’s filings with the U.S. Securities and Exchange Commission.", [("Ilene Fiszel Bieler", "appointed", ["CFO"])]),
    ("ADVANCE AUTO PARTS INC", "On December 19, 2024, Advance Auto Parts, Inc. (the “Company”) appointed Michael Beland to the position of Senior Vice President, Controller and Chief Accounting Officer.",
     [("Michael Beland", "appointed", ["Senior Vice President", "Controller", "CAO"])]),
    # two people in one sentence: only the last was read
    ("BILL Holdings, Inc.", "In addition, on January 9, 2025, each of Peter Kight and Scott Wagner notified the Board of their intent to retire from the Board, effective January 15, 2025.",
     [("Peter Kight", "resigned", ["Director"]), ("Scott Wagner", "resigned", ["Director"])]),
    # not a change of office: a committee seat ('Chair' cost the score 3 points), a new director's past, a business unit's name
    ("Corebridge", "The Board also appointed Mr. Yao to the Compensation and Management Development Committee (the Committee), and Mr. Minoru Kimura has resigned from the Committee, effective immediately.", []),
    ("UNIVERSAL TECHNICAL INSTITUTE INC", "Following Mr. Blaszkiewicz’s resignation, the Board appointed Michael A. Slubowski as the Chairperson of the Compensation Committee, effective as of March 7, 2024.", []),
    ("Evercore Inc.", "Christine A. Varney retired from Cravath’s Litigation Department in December 2025, having served as Chair of the Antitrust Practice since 2011.", []),
    ("Labcorp Holdings Inc.", "On November 19, 2024, Labcorp Holdings Inc. (“Labcorp”) announced that on November 15, 2024, Glenn Eisenberg notified Labcorp of his intention to retire from Labcorp effective April 30, 2025.",
     [("Glenn Eisenberg", "resigned", [])]),
]


def test_z348_the_502_reader_on_filed_sentences():
    for co, text, want in Z348_502:
        ev, _ = sm.parse_502("Item 5.02 Departure of Directors or Certain Officers.\n" + text + "\nItem 9.01 Exhibits", filed="2026-12-01", event_date="2026-11-30", company=co, entity=[co])
        assert [(e["name"], e["action"], e["titles"]) for e in ev] == want, (co, [(e["name"], e["action"], e["titles"]) for e in ev])


H301 = "Item 3.01. Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing.\n"
Z348_301 = [   # the first four as filed (HLT 10-20, GM 10-26, ET 09-03, KHC 08-26-2026)
    ("moves", "Nasdaq Global Select Market", "On October 20, 2026, Hilton Worldwide Holdings Inc. (the “Company”), acting pursuant to authorization from its Board of Directors, notified the New York Stock Exchange "
     "(“NYSE”) of its intention to voluntarily withdraw the listing of its common stock from the NYSE and transfer the listing to the Nasdaq Global Select Market of The Nasdaq Stock Market LLC."),
    ("moves", "Nasdaq Global Select Market", "On October 26, 2026, the Board of Directors (the “Board”) of General Motors Company authorized the Company to voluntarily withdraw the listing of its common stock, par value "
     "$0.01 per share (the “Common Stock”), from the New York Stock Exchange (“NYSE”) and transfer the listing of the Common Stock to the Nasdaq Global Select Market."),
    ("moves", "Texas Stock Exchange", "On September 3, 2026, Energy Transfer LP approved the voluntary withdrawal of its common units from listing on the New York Stock Exchange (“NYSE”), and the transfer of those "
     "listings to the Texas Stock Exchange (“TXSE”)."),
    ("moves", "NYSE", "On August 26, 2026, The Kraft Heinz Company determined to voluntarily withdraw the listing of the Company’s common stock from The Nasdaq Global Select Market (“Nasdaq”) and transfer the listing "
     "to the New York Stock Exchange (the “NYSE”)."),
    ("missed", None, "On December 15, 2026, the Company received a written notice from The Nasdaq Stock Market LLC that, for the last 30 consecutive business days, the bid price for its Class A common stock had closed "
     "below the minimum $1.00 per share requirement for continued listing."),
    ("missed", None, "The Company was notified by the NYSE that it is not in compliance with Section 802.01B of the NYSE’s Listed Company Manual because its average market capitalization was less than $50 million."),
    ("missed", None, "The Company, which had not regained compliance with the Bid Price Rule, applied to transfer the listing of its common stock to the Nasdaq Capital Market."),
    ("cured", None, "On May 1, 2026 the Company received a notice that it was not in compliance with the bid price requirement. On December 1, 2026, Nasdaq informed it that the Company has regained compliance and that "
     "the matter is now closed."),
    ("merger", None, "In connection with the consummation of the Merger, the Company notified the NYSE that the Merger had been completed and requested that the NYSE suspend trading of the Common Stock and file a "
     "Form 25; each share was converted into the right to receive $30.00 in cash."),
    ("redeemed", None, "On October 15, 2026, the Company redeemed all of its outstanding 6.375% Series A Preferred Shares, and the depositary shares were removed from listing."),
]


def test_z348_what_a_listing_notice_says():
    for kind, to, text in Z348_301:
        r = sm.read_301("Cover page\n" + H301 + text + "\nItem 7.01 Regulation FD Disclosure. The Company transfers nothing.")
        assert r["kind"] == kind and r.get("to") == to and "Notice of Delisting" not in r["text"], (kind, r)
    assert sm.read_301("Item 8.01 Other events.") is None


def test_z348_a_move_is_no_red_flag():
    import fetch_sec as fs
    ev = lambda acc, items: {"date": "2026-12-01", "form": "8-K", "items": items, "labels": [fs.ITEMS[i] for i in items], "red": sorted(set(items) & fs.RED), "caution": [], "acc": acc, "doc": "x.htm"}   # noqa: E731
    docs = {"HLT": {"events": [ev("a-1", ["3.01", "7.01"])]}, "LOW": {"events": [ev("b-1", ["3.01", "4.01"])]}, "OUT": {"events": [ev("c-1", ["3.01"])]}}
    pages = {"/1/": H301 + Z348_301[0][2], "/2/": H301 + Z348_301[4][2]}
    asked, saved, fs.write = [], fs.write, lambda p, o: None

    def fetch(u):
        asked.append(u)
        for k, v in pages.items():
            if f"/data{k}" in u:
                return v.encode()
        raise OSError("503")
    try:
        assert fs.read_listing_notices(docs, {"HLT": 1, "LOW": 2, "OUT": 3}, 10, fetch) == 3
        h, low = docs["HLT"]["events"][0], docs["LOW"]["events"][0]
        assert h["red"] == [] and h["labels"][0] == "listing moves to Nasdaq Global Select Market" and h["listing"]["kind"] == "moves"
        assert low["red"] == ["3.01", "4.01"] and low["labels"][0] == "a listing rule not met"
        assert docs["OUT"]["events"][0]["red"] == ["3.01"], "not served: as filed, and asked for again"
        for _ in range(4):
            fs.read_listing_notices(docs, {"HLT": 1, "LOW": 2, "OUT": 3}, 10, fetch)
        assert sum("/data/3/" in u for u in asked) == 3 and len(asked) == 5, asked
    finally:
        fs.write = saved


def test_z348_one_name_one_function():
    """The 10-K reader's _sentences took the 5.02 reader's place for a week; a name defined twice in a module is an error here."""
    import ast
    import collections
    for f in sorted((ROOT / "pipeline").glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        n = collections.Counter(x.name for x in tree.body if isinstance(x, (ast.FunctionDef, ast.ClassDef)))
        assert not [k for k, v in n.items() if v > 1], (f.name, [k for k, v in n.items() if v > 1])


def test_z348_conduct_is_what_happened():
    """Of 24 findings scored on 12-29 at 20 points each, 4 were conduct."""
    yes = ["This termination is the result of findings from an independent review conducted by outside counsel that determined that Mr. Walsh violated certain Company policies by engaging in an undisclosed "
           "personal relationship with an employee.",
           "On June 15, 2025, the Board of Directors (the “Board”) of FrontView REIT, Inc. (the “Company”) terminated Randall Starr as Co-Chief Executive Officer, Co-President, Chief Financial Officer, Treasurer "
           "and Secretary of the Company for cause, effective immediately.",
           "The Notice stated, among other things, that the Board, in consultation with counsel, had determined that Mr. Ghassemieh (i) violated the Company’s Code of Business Conduct and Ethics.",
           "Mr. Luthar’s leave is pending an ongoing investigation being conducted by outside counsel for the Company and the Board’s Audit Committee."]
    no = ["Upon termination of employment by Alphabet for cause, all unvested equity will be forfeited.",
          "On February 20, 2025, Kashyap “Kash” Patel resigned from the Board, upon his confirmation by the U.S. Senate as Director of the Federal Bureau of Investigation.",
          "Mr. Gibson is expected to remain employed by the Company through March 31, 2027, or such earlier date on which his employment is terminated for cause (the “Transition Period”).",
          "Tirado served as Vice President and Head of Internal Audit at Oportun from 2019 to 2023, where she provided oversight of audit coverage across technology, legal, strategic, fraud, and credit risk areas.",
          "For purposes of the Employment Agreement, “cause” generally means (i) willful misconduct, dishonesty, fraud or breach of fiduciary duty to the Company by Mr. Roe;",
          "Any participant whose performance is found to be unsatisfactory or who has materially violated certain of the Company’s policies is ineligible for an award for the applicable plan year.",
          "Mr. Miller’s employment is terminated by the Company for cause or Mr. Miller terminates his employment without good reason, he shall not be entitled to receive the Miller Termination Benefit.",
          "agreement with the Company or its affiliates; material breach of applicable workplace laws or written policies or codes of conduct; fraud, theft, dishonesty, embezzlement by Mr. Roe;",
          "• adding a new cooperation provision requiring that Mr. Roe be reasonably available and cooperate with the Company in any internal or other investigation;",
          "Involuntary Termination for Cause or Voluntary Resignation before PCD"]
    for x in yes:
        assert sm.conduct_hit(x), x
    for x in no:
        assert sm.conduct_hit(x) is None, x
        assert not sm.pay_entry_ok({"kind": "conduct", "sentence": x, "v": sm.PAY_V}), x


def test_z348_stored_changes_are_repaired_and_their_filings_read_again():
    import fetch_sec as fs
    acc = "0000000009-25-00000"
    doc = {"ticker": "KMX", "cik": 9, "k502Seen": {acc + "1": "2026-11-06"}, "k502PaySeen": {acc + "1": "2026-11-06"}, "leadershipV": 3, "k502": [
        {"name": "William D.\n Nash", "key": "nash-william", "action": "terminated", "titles": [], "interim": False, "effective": "2026-12-01", "filed": "2026-11-06", "acc": acc + "1",
         "sentence": "On November 4, 2026, the Board terminated the employment of William D.\n Nash, the Company’s President and Chief Executive Officer, effective December 1, 2026, by agreement."},
        {"name": "Shira Goodman", "key": "goodman-shira", "action": "resigned", "titles": [], "interim": False, "effective": "2026-03-16", "filed": "2026-02-12", "acc": acc + "2",
         "sentence": "Effective March 16, 2026, Shira Goodman will step down from the Committee."},
        {"name": "Scott Wagner", "key": "scott-wagner", "action": "resigned", "titles": [], "interim": False, "effective": "2026-01-15", "filed": "2026-01-15", "acc": acc + "3",
         "sentence": "On January 9, 2026, each of Peter Kight and Scott Wagner notified the Board of their intent to retire from the Board, effective January 15, 2026."}]}
    assert fs.rebuild_leadership(doc, date(2026, 12, 30), entity=["CARMAX INC", "KMX"]) is True
    assert [(c["name"], c["titles"]) for c in doc["k502"]] == [("Scott Wagner", ["Director"]), ("Peter Kight", ["Director"]), ("William D. Nash", ["President", "CEO"])], doc["k502"]
    # and the filing itself is read again once, persons and pay
    text = ("<p>Item 5.02 Departure of Directors or Certain Officers.</p><p>On November 4, 2026, the Board terminated the employment of William D. Nash, the Company’s President and Chief Executive Officer, "
            "effective December 1, 2026. The Board appointed David W. McCreight as interim President and Chief Executive Officer.</p><p>Item 9.01 Exhibits</p>")
    sub = {"filings": {"recent": {"form": ["8-K"], "filingDate": ["2026-11-06"], "accessionNumber": [acc + "1"], "primaryDocument": ["x.htm"], "items": ["5.02"], "reportDate": ["2026-11-04"]}}}
    asked = []

    def fetch(u):
        asked.append(u)
        return text.encode()
    budget = {"f144": 0, "k502": 5, "k502old": 5, "k502pay": 5, "periodic": 0}
    for _ in range(2):
        fs.read_more("KMX", 9, sub, doc, date(2026, 12, 30), budget, fetch=fetch, company="CARMAX INC", entity=["CARMAX INC", "KMX"])
    assert len(asked) == 1 and doc["k502Ver"] == sm.K502_VER and acc + "1" in doc["k502PaySeen"], asked
    assert [(c["name"], c["action"], c["titles"]) for c in doc["k502"] if c["acc"] == acc + "1"] == [
        ("David W. McCreight", "appointed", ["Interim President", "Interim CEO"]), ("William D. Nash", "terminated", ["President", "CEO"])], doc["k502"]      # by effective day


def test_z348_new_leadership_filings_do_not_wait_behind_history():
    """193 of the 634 leadership 8-Ks filed since Oct 1 had been read on 12-29: one budget, company by company, went to three
    years of history first. New filings have their own budget now, and a filing that failed to load is asked for again."""
    import fetch_sec as fs
    today = date(2026, 12, 29)

    def sub(co, dates):
        return {"name": co, "filings": {"recent": {"form": ["8-K"] * len(dates), "filingDate": dates, "reportDate": dates,
                "accessionNumber": [f"000{co}-{d[2:4]}-{d[5:7]}{d[8:]}00" for d in dates], "primaryDocument": [f"{co}-{d}.htm" for d in dates], "items": ["5.02"] * len(dates)}}}
    asked, down = [], set()

    def fetch(u):
        f = u.split("/")[-1][:-4]
        if f in down:
            raise OSError("503")
        asked.append(f)
        return b"<html><body>Item 5.02 Departure of Directors. On the date above, Jane Roe resigned as Chief Financial Officer.</body></html>"
    budget = {"f144": 0, "k502": 3, "periodic": 0, "k502old": 2}
    a, b = {"ticker": "AAA"}, {"ticker": "BBB"}
    hist = ["2026-12-01", "2026-06-01", "2025-11-01", "2025-05-01", "2024-09-01"]
    fs.read_more("AAA", 1, sub("AAA", hist), a, today, budget, fetch=fetch, company="AAA")
    assert asked == ["AAA-2026-12-01", "AAA-2026-06-01", "AAA-2025-11-01"], asked       # its new one, then two of its history
    fs.read_more("BBB", 2, sub("BBB", ["2026-12-20", "2026-10-05", "2025-01-10"]), b, today, budget, fetch=fetch, company="BBB")
    assert asked[3:] == ["BBB-2026-12-20", "BBB-2026-10-05"] and budget["k502"] == 0 and budget["k502old"] == 0, asked
    # one that can't be fetched is asked for three times, then left
    c = {"ticker": "CCC"}
    down.add("CCC-2026-12-02")
    for n in (1, 2, 3, 4):
        bud = {"f144": 0, "k502": 5, "periodic": 0}
        fs.read_more("CCC", 3, sub("CCC", ["2026-12-02"]), c, today, bud, fetch=fetch, company="CCC")
        assert bud["k502"] == (4 if n <= 3 else 5), (n, bud, c.get("secTries"))
        assert len(c.get("k502Seen") or {}) == (0 if n < 3 else 1) and bool(c.get("secTries")) == (n < 3), (n, c)
    assert fs.K502_OLD_DOCS > 0 and fs.K502_NEW_DAYS == 120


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
