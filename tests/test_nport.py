# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_nport.py
#  z287 - the ETF look-through from SEC Form N-PORT (pipeline/fetch_nport.py). Fixtures: three NPORT-P documents cut to
#  a few holdings each (tests/fixtures/nport, from published filings: Vanguard Total Stock Market Index Fund S000002848
#  as of 2026-06-30, Direxion Daily MSCI Brazil Bull 2X S000029346 2024-07-31 and Direxion Daily Dow Jones Internet Bull
#  3X S000066281 2023-04-30 - their genInfo / fundInfo whole); EDGAR's browse pages written in the shape read on
#  sec.gov 12-23 (SPY's NPORT-P atom feed, the Vanguard series' HTML table). Offline, < 1 s.
#  Run: python tests/test_nport.py
# ============================================================
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_nport as fn  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "nport"
VTI = (FIX / "vanguard-total-stock-S000002848-2026-06-30.xml").read_bytes()
BRZU = (FIX / "direxion-brazil-bull-2x-S000029346-2024-07-31.xml").read_bytes()
WEBL = (FIX / "direxion-internet-bull-3x-S000066281-2023-04-30.xml").read_bytes()
U = frozenset("VTI BRZU QQQ SPY GLD EWZ NVDA AAPL MSFT AMZN GOOGL GOOG AVGO MU META TSLA LLY AMD BRK-B".split())

ATOM = """<?xml version="1.0" encoding="ISO-8859-1" ?><feed xmlns="http://www.w3.org/2005/Atom"><company-info><cik>0000884394</cik>
<conformed-name>SPDR S&amp;P 500 ETF TRUST</conformed-name></company-info>
<entry><category label="form type" scheme="https://www.sec.gov/" term="NPORT-P"/><content type="text/xml">
<accession-number>0001410368-26-089410</accession-number><act>40</act><filing-date>2026-08-28</filing-date>
<filing-href>https://www.sec.gov/Archives/edgar/data/884394/000141036826089410/0001410368-26-089410-index.htm</filing-href>
<filing-type>NPORT-P</filing-type><size>1 MB</size></content></entry>
<entry><category label="form type" scheme="https://www.sec.gov/" term="NPORT-P"/><content type="text/xml">
<accession-number>0001410368-26-123764</accession-number><act>40</act><filing-date>2026-11-25</filing-date>
<filing-href>https://www.sec.gov/Archives/edgar/data/884394/000141036826123764/0001410368-26-123764-index.htm</filing-href>
<filing-type>NPORT-P</filing-type><size>456 KB</size></content></entry></feed>"""
HTML = """<table class="tableFile2" summary="Results"><tr><th>Filings</th><th>Format</th><th>Description</th><th>Filing Date</th></tr>
<tr><td nowrap="nowrap">NPORT-P</td><td nowrap="nowrap"><a href="/Archives/edgar/data/36405/000003640526000663/0000036405-26-000663-index.htm"
 id="documentsbutton">&nbsp;Documents</a></td><td class="small">Monthly Portfolio Investments Report on Form N-PORT (Public)<br />Acc-no:
 0000036405-26-000663&nbsp;(40 Act)&nbsp; Size: 12 MB</td><td>2026-11-27</td><td><a href="x">811-02652</a><br>261606969</td></tr>
<tr class="blueRow"><td nowrap="nowrap">NPORT-P</td><td nowrap="nowrap"><a href="/Archives/edgar/data/36405/000003640526000480/0000036405-26-000480-index.htm"
 id="documentsbutton">&nbsp;Documents</a></td><td class="small">Monthly Portfolio Investments Report</td><td>2026-08-28</td><td>x</td></tr></table>"""


def test_parse_holdings_and_mapping():
    p = fn.parse_nport(VTI, U)
    assert (p["reg"], p["series"], p["seriesName"], p["period"], p["fyEnd"]) == (
        "VANGUARD INDEX FUNDS", "S000002848", "VANGUARD TOTAL STOCK MARKET INDEX FUND", "2026-06-30", "2026-12-31")
    assert round(p["netAssets"]) == 2297839156548 and len(p["rows"]) == 12
    nv = p["rows"][0]
    assert (nv["name"], nv["cusip"], nv["isin"], nv["units"], nv["cat"], nv["cty"]) == ("NVIDIA Corp", "67066G104", "US67066G1040", "NS", "EC", "US")
    assert abs(nv["pct"] - 6.355382492074) < 1e-12 and nv["bal"] == 729853903.0
    cus = {"67066G104": "NVDA", "037833100": "AAPL", "02079K305": ["GOOGL", "GOOG"], "02079K107": "GOOG", "000000000": ["X", "Y"]}
    m = {r["name"] + "|" + r["cusip"]: fn.map_ticker(r, U, cus) for r in p["rows"]}
    assert m["NVIDIA Corp|67066G104"] == "NVDA" and m["Apple Inc|037833100"] == "AAPL"
    assert m["Alphabet Inc|02079K305"] is None and m["Alphabet Inc|02079K107"] == "GOOG"     # two classes on one CUSIP: not guessed
    assert m["Microsoft Corp|594918104"] is None                                             # not in the map: name kept, not matched by name
    assert fn.map_ticker({"sym": "BRK/B", "cusip": None}, U, {}) == "BRK-B" and fn.map_ticker({"sym": "AAPL UW"}, U, {}) == "AAPL"
    assert fn.map_ticker({"sym": "GOOGL", "cusip": "02079K305"}, U, cus) == "GOOGL"          # its own ticker picks the class
    assert fn.cusip_of("N/A", "US4642864007") == "464286400" and fn.cusip_of("000000000", None) is None


def test_leveraged_funds_swaps():
    p = fn.parse_nport(BRZU, U)
    ewz = p["rows"][0]
    assert (ewz["sym"], ewz["cusip"], fn.map_ticker(ewz, U, {})) == ("EWZ", "464286400", "EWZ")
    sw = [r["deriv"] for r in p["rows"] if r.get("deriv")]
    assert len(sw) == 4 and all(d["kind"] == "swapDeriv" and d["refT"] == "EWZ" and d["sign"] == 1 for d in sw)
    doc = fn.fund_doc("BRZU", ("2024-09-27", "0001424958-24-000001", "NPORT-P", 1424958), p, U, {}, "2026-12-24T00:00:00Z")
    d = doc["deriv"]
    assert d["n"] == 4 and d["refs"][0][:3] == ["EWZ", "EWZ", "swapDeriv"]
    assert abs(d["pctOfNet"] - 151.4) < 0.1 and abs(d["refs"][0][3] - 151.4) < 0.1      # 2x: 47.5 % in EWZ shares + 151 % in swaps
    assert doc["mappedPct"] == 47.49 and doc["nMapped"] == 1
    assert [m[0] for m in doc["mix"]][:2] == ["STIV", "EC"] and doc["mix"][0][1] == "cash / short-term vehicle"
    w = fn.parse_nport(WEBL, U)
    wd = [r["deriv"] for r in w["rows"] if r.get("deriv")]
    assert wd and all(x["ref"] == "BBG000PXQ572 Index" and x["refT"] is None and x["sign"] == 1 for x in wd)


def test_swap_direction():
    import xml.etree.ElementTree as ET
    short = ET.fromstring("""<invstOrSec xmlns="http://www.sec.gov/edgar/nport"><assetCat>DE</assetCat><derivativeInfo><swapDeriv derivCat="SWP">
      <descRefInstrmnt><indexBasketInfo><indexName>NASDAQ-100 Index</indexName><indexIdentifier>NDX</indexIdentifier></indexBasketInfo></descRefInstrmnt>
      <floatingRecDesc fixedOrFloating="Floating" floatingRtIndex="SOFR + spread"/><floatingPmntDesc fixedOrFloating="Floating"
      floatingRtIndex="Total Return of NASDAQ-100 Index"/><notionalAmt>300000000</notionalAmt></swapDeriv></derivativeInfo></invstOrSec>""")
    d = fn._deriv(short, U)
    assert (d["ref"], d["refT"], d["sign"], d["notional"]) == ("NDX", None, -1, 300000000.0)
    fut = ET.fromstring("""<invstOrSec xmlns="http://www.sec.gov/edgar/nport"><derivativeInfo><futrDeriv derivCat="FUT"><descRefInstrmnt>
      <indexBasketInfo><indexName>S&amp;P 500</indexName><indexIdentifier>SPX</indexIdentifier></indexBasketInfo></descRefInstrmnt>
      <payOffProf>Short</payOffProf><notionalAmt>-1500000</notionalAmt></futrDeriv></derivativeInfo></invstOrSec>""")
    assert fn._deriv(fut, U)["sign"] == -1
    single = ET.fromstring("""<invstOrSec xmlns="http://www.sec.gov/edgar/nport"><derivativeInfo><swapDeriv><descRefInstrmnt><otherRefInst>
      <issuerName>Tesla Inc</issuerName><issueTitle>TESLA INC</issueTitle><identifiers><ticker value="TSLA US"/></identifiers></otherRefInst>
      </descRefInstrmnt><floatingRecDesc floatingRtIndex="Tesla Inc total return"/><floatingPmntDesc floatingRtIndex="1 month SOFR"/>
      <notionalAmt>50000000</notionalAmt></swapDeriv></derivativeInfo></invstOrSec>""")
    assert (fn._deriv(single, U)["refT"], fn._deriv(single, U)["sign"]) == ("TSLA", 1)


def test_filing_lists():
    a = fn.list_filings(ATOM.encode())
    assert a == [("2026-11-25", "0001410368-26-123764", "NPORT-P", 884394), ("2026-08-28", "0001410368-26-089410", "NPORT-P", 884394)]
    h = fn.list_filings(HTML)
    assert h[0] == ("2026-11-27", "0000036405-26-000663", "NPORT-P", 36405) and len(h) == 2
    assert fn.list_filings("<feed></feed>") == []


def test_mf_map_and_names():
    m = fn.mf_map({"fields": ["cik", "seriesId", "classId", "symbol"], "data": [[36405, "S000002848", "C000007806", "VTI"],
                                                                              [1424958, "S000029346", "C000090476", "brzu"]]})
    assert m == {"VTI": (36405, "S000002848", "C000007806"), "BRZU": (1424958, "S000029346", "C000090476")}
    assert fn.mf_map({"data": []}) == {} and fn.mf_map(None) == {}
    assert fn.names_match("State Street(R) SPDR(R) S&P 500(R) ETF Trust", "State Street SPDR S&P 500 ETF Trust")
    assert fn.names_match("Invesco QQQ Trust, Series 1", "Invesco QQQ Trust")
    assert not fn.names_match("VANGUARD INDEX FUNDS", "State Street SPDR S&P 500 ETF Trust")


def test_learn_cusips_and_held_by():
    p = {"rows": [{"sym": "EWZ", "cusip": "464286400"}, {"sym": "AAPL", "cusip": "037833100"}, {"sym": "ZZZZ", "cusip": "111111111"},
                  {"sym": "NVDA", "cusip": "222222222"}, {"sym": "AMD", "cusip": "222222222"}]}
    assert fn.learn_cusips(p, U, {"037833100": "AAPL"}) == {"464286400": "EWZ"}                  # known kept, unknown ticker and a clash left out
    docs = {"VTI": {"period": "2026-06-30", "rows": [["NVDA", "NVIDIA Corp", "67066G104", 6.3554, 146036467451, 729853903, "NS", "EC", "US", None],
                                                     ["AAPL", "Apple Inc", "037833100", 5.8716, 134920536523, 466272244, "NS", "EC", "US", None],
                                                     ["AAPL", "Apple 2.4% 2030", "037833DX5", 0.01, 1000, 1000, "PA", "DBT", "US", None],
                                                     ["VTI", "itself", None, 0.1, 1, 1, "NS", "EC", "US", None]]},
            "QQQ": {"period": "2026-09-30", "rows": [["NVDA", "NVIDIA Corp", "67066G104", 9.1, 30000000000, 160000000, "NS", "EC", "US", None]]},
            "BRZU": {"period": "2024-07-31", "rows": [["EWZ", "iShares MSCI Brazil", "464286400", 47.49, 50016241, 1801089, "NS", "EC", "US", None]],
                     "deriv": {"refs": [["EWZ", "EWZ", "swapDeriv", 151.4, 0, 4]]}}}
    by = fn.held_by(docs, {"NVDA": 24.3e9, "EWZ": 300e6}, U)
    assert by["NVDA"]["funds"][0][:2] == ["QQQ", 9.1] and [f[0] for f in by["NVDA"]["funds"]] == ["QQQ", "VTI"]
    assert by["NVDA"]["sharesHeld"] == 889853903 and abs(by["NVDA"]["pctOfCompany"] - 3.662) < 0.001
    assert by["AAPL"]["funds"] == [["VTI", 5.8716, 134920536523, 466272244, "2026-06-30"]] and by["AAPL"]["pctOfCompany"] is None
    assert "VTI" not in by and by["EWZ"]["swaps"] == [["BRZU", 151.4, 0, "swapDeriv"]]
    assert fn.shard_of("NVDA") == "n" and fn.shard_of("^GSPC") == "_"


def _env(td):
    nodes = {"nodes": {t: {"name": n, "kind": "fund" if n else "public"} for t, n in {
        "VTI": "Vanguard Total Stock Market ETF", "BRZU": "Direxion Daily MSCI Brazil Bull 2X Shares", "QQQ": "Invesco QQQ Trust",
        "SPY": "State Street SPDR S&P 500 ETF Trust", "GLD": "SPDR Gold Trust", "EWZ": "iShares MSCI Brazil ETF"}.items()}}
    for t in "NVDA AAPL MSFT AMZN GOOGL GOOG AVGO MU META TSLA LLY AMD BRK-B".split():
        nodes["nodes"][t] = {"name": t, "kind": "public"}
    (td / "web").mkdir()
    (td / "web" / "nodes.json").write_text(json.dumps(nodes))
    sec = td / "sec"
    sec.mkdir()
    (sec / "cusips.json").write_text(json.dumps({"byCusip": {"67066G104": "NVDA", "037833100": "AAPL"}}))
    (sec / "shares.json").write_text(json.dumps({"tickers": {"NVDA": {"s": 24.3e9}}}))
    (sec / "QQQ.json").write_text(json.dumps({"cik": 1067839, "name": "INVESCO QQQ TRUST, SERIES 1"}))
    (sec / "SPY.json").write_text(json.dumps({"cik": 884394, "name": "SPDR S&P 500 ETF TRUST"}))
    (sec / "GLD.json").write_text(json.dumps({"cik": 1222333, "name": "SPDR GOLD TRUST"}))
    return td / "web" / "nodes.json", sec


def test_run_end_to_end():
    td = Path(tempfile.mkdtemp())
    nodes_path, sec = _env(td)
    out = td / "funds"
    mf = {"fields": ["cik", "seriesId", "classId", "symbol"], "data": [[36405, "S000002848", "C000007806", "VTI"],
                                                                     [1424958, "S000029346", "C000090476", "BRZU"]]}
    qqq_xml = VTI.replace(b"<regName>VANGUARD INDEX FUNDS</regName>", b"<regName>Invesco QQQ Trust, Series 1</regName>").replace(
        b"<seriesName>VANGUARD TOTAL STOCK MARKET INDEX FUND</seriesName>", b"").replace(b"<seriesId>S000002848</seriesId>", b"")
    qqq_atom = ATOM.replace("884394", "1067839").replace("0001410368-26-123764", "0001067839-26-000050")
    asked = []

    def get(u):
        asked.append(u)
        if u == fn.MF_URL:
            return json.dumps(mf).encode()
        if "CIK=S000002848" in u:
            return (b"<feed></feed>" if u.endswith("output=atom") else HTML.encode())        # the atom empty: the HTML table
        if "CIK=S000029346" in u:
            return ATOM.replace("884394", "1424958").replace("0001410368-26-123764", "0001424958-24-000077").encode()
        if "CIK=0001067839" in u:
            return qqq_atom.encode()
        if "CIK=0000884394" in u:
            return ATOM.encode()
        if "CIK=0001222333" in u:
            return b"<feed></feed>" if u.endswith("output=atom") else b"<html>No matching filings</html>"
        if u.endswith("/36405/000003640526000663/primary_doc.xml"):
            return VTI
        if u.endswith("/1424958/000142495824000077/primary_doc.xml"):
            return BRZU
        if u.endswith("/1067839/000106783926000050/primary_doc.xml"):
            return qqq_xml
        if u.endswith("/884394/000141036826123764/primary_doc.xml"):
            return VTI                                                   # the newest under SPY's CIK is another fund's: not used
        raise OSError("404 " + u)
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    c = fn.run(get_fn=get, now=now, out=out, nodes_path=nodes_path, sec_dir=sec, docs=2, lists=50)
    idx = json.loads((out / "index.json").read_text())
    assert c["docsRead"] == 2 and c["newFilings"] == 2 and set(idx["funds"]) == {"BRZU", "QQQ"}, (c, idx["funds"].keys())
    assert idx["none"]["GLD"].startswith("no N-PORT under its CIK") and "EWZ" in idx["none"]        # EWZ: no SEC record, no series here
    run1 = json.loads((out / "_run.json").read_text())
    assert "VTI" not in run1["checked"] and "SPY" not in run1["checked"] and "BRZU" in run1["checked"]   # the read budget ran out
    assert run1["counts"]["docsRead"] == 2 and "checked" not in idx
    q = json.loads((out / "QQQ.json").read_text())
    assert (q["acc"], q["filed"], q["period"], q["cik"]) == ("0001067839-26-000050", "2026-11-25", "2026-06-30", 1067839)
    assert q["url"] == "https://www.sec.gov/Archives/edgar/data/1067839/000106783926000050/primary_doc.xml"
    assert q["rows"][0][:4] == ["NVDA", "NVIDIA Corp", "67066G104", 6.3554] and q["nMapped"] == 2 and q["rows"][0][10] == "CORP"
    assert idx["funds"]["QQQ"]["top"][0] == ["NVDA", 6.3554, True] and idx["funds"]["QQQ"]["top"][2] == ["Microsoft Corp", 3.8283, False]
    held = json.loads((out / "held" / "n.json").read_text())
    assert held["by"]["NVDA"]["funds"][0][0] == "QQQ" and abs(held["by"]["NVDA"]["pctOfCompany"] - 3.0035) < 0.001
    assert json.loads((out / "held" / "e.json").read_text())["by"]["EWZ"]["swaps"][0][0] == "BRZU"
    # the next run: VTI and SPY read; SPY's newest filing is another fund's - not used, said why
    n_before = len(asked)
    c2 = fn.run(get_fn=get, now=now, out=out, nodes_path=nodes_path, sec_dir=sec, docs=5, lists=50)
    idx = json.loads((out / "index.json").read_text())
    assert c2["newFilings"] == 1 and "VTI" in idx["funds"] and idx["funds"]["VTI"]["filed"] == "2026-11-27"
    assert idx["none"]["SPY"].startswith("the newest N-PORT under its CIK is another fund's (VANGUARD TOTAL STOCK MARKET INDEX FUND)")
    assert not any("/1424958/" in u or "/1067839/" in u for u in asked[n_before:]), "read once: BRZU / QQQ not asked again"
    held = json.loads((out / "held" / "n.json").read_text())
    assert [f[0] for f in held["by"]["NVDA"]["funds"]] == ["QQQ", "VTI"] or [f[0] for f in held["by"]["NVDA"]["funds"]] == ["VTI", "QQQ"]
    assert abs(held["by"]["NVDA"]["pctOfCompany"] - 6.007) < 0.001                        # two funds' 729.9 M shares each / 24.3 B
    # a later run inside 20 hours asks nothing again; the SEC list unreadable: nothing asked, files kept
    n_before = len(asked)
    stamps = {f.name: f.stat().st_mtime_ns for f in out.rglob("*.json")}
    later = datetime(2026, 12, 24, 13, 0, tzinfo=timezone.utc)
    c3 = fn.run(get_fn=get, now=later, out=out, nodes_path=nodes_path, sec_dir=sec)
    assert c3["listsAsked"] == 0 and asked[n_before:] == [fn.MF_URL]
    changed = sorted(f.name for f in out.rglob("*.json") if f.stat().st_mtime_ns != stamps.get(f.name))
    assert changed == ["_run.json"], changed                                              # nothing new: only the run file is rewritten

    def down(u):
        raise OSError("offline")
    c4 = fn.run(get_fn=down, now=now, out=out, nodes_path=nodes_path, sec_dir=sec)
    assert c4["listsAsked"] == 0 and c4["read"] == 3 and json.loads((out / "VTI.json").read_text())["acc"] == "0000036405-26-000663"



# ---------------------------------------------------------------------------------------------- z293
# Live check #942 (12-24 07:05 ET): DIA refused as 'another fund's (N/A)' - a unit investment trust's series name is
# 'N/A'; IVV's Microsoft / Broadcom / Meta rows unmapped (no ticker on file, CUSIP unknown to the maps).
def test_z293_names_map_share_rows_only():
    nodes = {"nodes": {"MSFT": {"name": "Microsoft Corporation", "kind": "public"}, "GOOGL": {"name": "Alphabet Inc.", "kind": "public"},
                       "GOOG": {"name": "Alphabet Inc.", "kind": "public"}, "META": {"name": "Meta Platforms, Inc.", "kind": "public"},
                       "IVV": {"name": "iShares Core S&P 500 ETF", "kind": "fund"}, "TSM": {"name": "Taiwan Semiconductor Manufacturing "
                       "Company Limited", "kind": "public"}}}
    nm = fn.name_map(nodes)
    assert (nm["microsoft"], nm["alphabet"], nm["metaplatforms"]) == ("MSFT", None, "META") and "isharescoresand500etf" not in nm
    u = frozenset(nodes["nodes"])
    row = {"name": "Microsoft Corp.", "cusip": "594918104", "cat": "EC", "units": "NS"}
    assert fn.map_ticker(row, u, {}, nm) == "MSFT"
    assert fn.map_ticker(dict(row, name="Alphabet, Inc.", cusip="02079K305"), u, {}, nm) is None            # two listings: not guessed
    assert fn.map_ticker(dict(row, cat="DBT"), u, {}, nm) is None                                             # a bond is no stake
    assert fn.map_ticker(dict(row, units="PA"), u, {}, nm) is None
    assert fn.map_ticker({"name": "Taiwan Semiconductor Manufacturing Co. Ltd.", "cusip": None, "isin": "TW0002330008", "cur": "TWD",
                          "cat": "EC", "units": "NS"}, u, {}, nm) is None                    # a local share: not the ADR's ticker
    nm2 = dict(nm, linde="LIN")
    assert fn.map_ticker({"name": "Linde plc", "cusip": None, "isin": "IE000S9YS762", "cur": "USD", "cat": "EC", "units": "NS"},
                         u | {"LIN"}, {}, nm2) == "LIN"                                         # an Irish company held in US dollars
    v1 = {"rows": [[None, "Linde plc", "IE000S9YS762", 0.33, 1, 1, "NS", "EC", "IE", None, "CORP"]], "nMapped": 0, "mappedPct": 0}
    assert not fn.remap(v1, u | {"LIN"}, {}, nm2)                                              # a ver 1 row: no currency, waits
    v2 = {"rows": [[None, "Linde plc", "IE000S9YS762", 0.33, 1, 1, "NS", "EC", "IE", None, "CORP", "USD"],
                   [None, "Taiwan Semiconductor Manufacturing Co. Ltd.", "TW0002330008", 0.5, 1, 1, "NS", "EC", "TW", None, "CORP", "TWD"]],
          "nMapped": 0, "mappedPct": 0}
    assert fn.remap(v2, u | {"LIN", "TSM"}, {}, dict(nm2, taiwansemiconductormanufacturing="TSM"))
    assert [r[0] for r in v2["rows"]] == ["LIN", None] and v2["mappedPct"] == 0.33
    assert fn.map_ticker(row, u, {"594918104": "META"}, nm) == "META"                                        # a CUSIP map wins
    assert fn.map_ticker(row, u, {}, None) is None                                                           # z287's behaviour
    assert fn.learn_by_name([row, dict(row, name="Alphabet, Inc.", cusip="02079K305")], u, {}, nm) == {"594918104": "MSFT"}
    assert fn.learn_by_name([row], u, {"594918104": "MSFT"}, nm) == {}                                       # already known
    doc = {"rows": [["NVDA", "NVIDIA Corp", "67066G104", 8.0, 1, 1, "NS", "EC", "US", None, "CORP"],
                    [None, "Microsoft Corp.", "594918104", 5.0, 1, 1, "NS", "EC", "US", None, "CORP"],
                    [None, "Alphabet, Inc.", "02079K305", 3.0, 1, 1, "NS", "EC", "US", None, "CORP"],
                    [None, "S&P 500 E-mini", "ESZ6", 0.1, 1, 1, "NC", "DFE", "US", 1000, None]], "nMapped": 1, "mappedPct": 8.0}
    assert fn.remap(doc, u | {"NVDA"}, {}, nm) and (doc["rows"][1][0], doc["rows"][2][0], doc["nMapped"], doc["mappedPct"]) == ("MSFT", None, 2, 13.0)
    assert not fn.remap(doc, u | {"NVDA"}, {}, nm)                                                           # nothing more to map


def test_z293_unit_trust_read_under_its_registrant():
    td = Path(tempfile.mkdtemp())
    nodes_path, sec = _env(td)
    nodes = json.loads(nodes_path.read_text())
    nodes["nodes"]["MSFT"]["name"] = "Microsoft Corporation"
    nodes_path.write_text(json.dumps(nodes))
    out = td / "funds"
    out.mkdir()
    spy_xml = VTI.replace(b"<regName>VANGUARD INDEX FUNDS</regName>", b"<regName>SPDR S&amp;P 500 ETF TRUST</regName>").replace(
        b"<seriesName>VANGUARD TOTAL STOCK MARKET INDEX FUND</seriesName>", b"<seriesName>N/A</seriesName>").replace(
        b"<seriesId>S000002848</seriesId>", b"<seriesId>N/A</seriesId>")
    (out / "index.json").write_text(json.dumps({"funds": {}, "none": {"SPY": "the newest N-PORT under its CIK is another fund's (N/A) - not used"}}))
    (out / "_run.json").write_text(json.dumps({"checked": {"SPY": "2026-12-24T11:00:00Z"}}))       # asked an hour ago
    mf = {"fields": ["cik", "seriesId", "classId", "symbol"], "data": [[36405, "S000002848", "C000007806", "VTI"]]}   # SPY isn't in it

    def get(u):
        if u == fn.MF_URL:
            return json.dumps(mf).encode()
        if "CIK=0000884394" in u:
            return ATOM.encode()
        if u.endswith("/884394/000141036826123764/primary_doc.xml"):
            return spy_xml
        if "CIK=" in u:
            return b"<feed></feed>" if u.endswith("output=atom") else b"<html>No matching filings</html>"
        raise OSError("404 " + u)
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    c = fn.run(get_fn=get, now=now, out=out, nodes_path=nodes_path, sec_dir=sec, docs=5, lists=50)
    idx = json.loads((out / "index.json").read_text())
    assert "SPY" in idx["funds"] and "SPY" not in idx["none"], (c, idx["none"].get("SPY"))
    spy = json.loads((out / "SPY.json").read_text())
    assert spy["reg"] == "SPDR S&P 500 ETF TRUST" and spy["cik"] == 884394
    ms = [r for r in spy["rows"] if r[1].startswith("Microsoft")]
    assert ms and ms[0][0] == "MSFT", ms                                                  # mapped by the issuer's name
    assert json.loads((out / "cusips.json").read_text())["byName"].get(ms[0][2]) == "MSFT"
    assert c["cusipsByName"] >= 1


def test_z348_a_foreign_listing_is_not_the_us_company_with_its_ticker():
    """JETS: 'AIR' is Airbus, 'IAG' the airline group; CIBR: 'ATO' is Atos. 83 rows of 6,441 carried another company's ticker."""
    nodes = {"AIR": {"name": "AAR Corp."}, "IAG": {"name": "IAMGOLD Corporation"}, "GE": {"name": "GE Aerospace"}, "NVMI": {"name": "NVMI"},
             "LIN": {"name": "Linde plc"}, "INR": {"name": "Infinity Natural Resources, Inc."}, "MSTR": {"name": "Strategy Inc"}, "SHOP": {"name": "Shopify Inc."},
             "DUOL": {"name": "Duolingo, Inc."}, "BTI": {"name": "British American Tobacco p.l.c."}, "NVO": {"name": "Novo Nordisk A/S"}, "CSL": {"name": "CSL"}}
    uni = frozenset(nodes)
    m = lambda **h: fn.map_ticker(dict({"cat": "EC", "units": "NS", "cur": "USD"}, **h), uni, h.pop("cus", {}), fn.name_map({"nodes": nodes}), nodes,   # noqa: E731
                                  {"24823R105": "DUOL", "110448107": "BTI"})
    assert m(sym="AIR", name="Airbus SE", isin="NL0000235190", cur=None) is None and m(sym="IAG", name="International Consolidated Air", isin="ES0177542018") is None
    assert m(sym="LIN", name="Linde PLC", cusip="G54950103") == "LIN"                       # a foreign number, the names agree
    assert m(sym="GE", name="General Electric Co", cusip="369604301") == "GE"               # a US number: the fund's ticker stands
    assert m(sym="SHOP", name="Shopify, Inc.", isin="CA82509L1076", cur="CAD") == "SHOP"
    assert m(sym="NVMI", name="Nova Ltd", cusip="M7516K103") == "NVMI" and m(sym="NVMI", name="Nova Ltd", isin="IL0010845571", cur="ILS") is None   # no name in the books
    assert m(sym="INR", name="INR/USD FWD 20261216", cat="DFE") is None and m(sym="MSTR", name="RECV MSTU TRS MSTR US EQ", cat="DE", cusip="594972408") == "MSTR"
    # a doubtful CUSIP counts only when the issuer's name agrees; a contingent value right is not the buyer's share
    assert m(name="Denali Therapeutics Inc", cusip="24823R105") is None and m(name="British American Tobacco PLC", cusip="110448107") == "BTI"
    assert m(name="Novo Nordisk A/S", cusip="009CVR044", cty="DK") is None
    # the books' own name is only a ticker: 'CSL Ltd' of Australia isn't Carlisle
    assert "csl" not in fn.name_map({"nodes": nodes}) and m(name="CSL Ltd", cusip="Q3018U109") is None


def test_z348_rows_on_file_lose_a_ticker_the_rules_no_longer_give():
    nodes = {"AIR": {"name": "AAR Corp."}, "DUOL": {"name": "Duolingo, Inc."}, "PRSU": {"name": "Pursuit Attractions and Hospitality, Inc."}, "PEN": {"name": "Penumbra, Inc."}}
    row = lambda t, nm, i, cat="EC", pct=1.0: [t, nm, i, pct, 100, 5, "NS", cat, "US", None, "CORP", "USD"]           # noqa: E731
    doc = {"rows": [row("AIR", "Airbus SE", "NL0000235190"), row("DUOL", "Denali Therapeutics Inc", "24823R105"), row("DUOL", "Duolingo Inc", "26603R106", pct=2.0),
                    row("PRSU", "Viad Corp", "92552R406"), row("PEN", "PEN/USD FWD 20261104", None, "DFE")]}
    cus = {"26603R106": "DUOL", "92552R406": "PRSU"}
    assert fn.remap(doc, frozenset(nodes), cus, {}, nodes, {"24823R105": "DUOL"}) is True
    assert [r[0] for r in doc["rows"]] == [None, None, "DUOL", "PRSU", None] and doc["nMapped"] == 2 and doc["mappedPct"] == 3.0
    assert fn.remap(doc, frozenset(nodes), cus, {}, nodes, {"24823R105": "DUOL"}) is False


if __name__ == "__main__":
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except Exception as e:
            fails += 1
            import traceback
            print("FAIL", n, type(e).__name__, e)
            traceback.print_exc()
    print(f"{len(tests) - fails} passed, {fails} failed")
    sys.exit(1 if fails else 0)
