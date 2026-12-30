#!/usr/bin/env python3
"""z348 (the review of 12-29): which companies a headline names - pipeline/news_names.py with the shipped config, on real headlines
of the news store. python3 tests/test_news_names.py"""
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.modules.setdefault("yfinance", types.ModuleType("yfinance"))
import news_enrich as ne  # noqa: E402
import news_names as nn  # noqa: E402
spec = importlib.util.spec_from_file_location("fetch_news", ROOT / "pipeline" / "fetch_news.py")
fn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fn)

fails = []


def check(ok, what):
    print("  ok  " if ok else "  FAIL", what)
    if not ok:
        fails.append(what)


B = """AAPL Apple Inc.|3e12;APLE Apple Hospitality REIT, Inc.|3e9;AMZN Amazon.com, Inc.|2e12;MAIN Main Street Capital Corporation|5e9
CNQ Canadian Natural Resources Limited|7e10;QBTS D-Wave Quantum Inc.|5e9;JEF Jefferies Financial Group Inc.|1e10;SPCX SpaceX|1.8e12
O Realty Income Corporation|5e10;ADC Agree Realty Corporation|8e9;TGT Target Corporation|5e10;CARR Carrier Global Corporation|5e10
GS The Goldman Sachs Group, Inc.|2e11;GSBD Goldman Sachs BDC, Inc.|1.5e9;UBS UBS Group AG|1e11;KO The Coca-Cola Company|3e11
KOF Coca-Cola FEMSA, S.A.B. de C.V.|2e10;GLW Corning Incorporated|6e10;OC Owens Corning|1.4e10;ADM Archer-Daniels-Midland Company|3e10
ACHR Archer Aviation Inc.|5e9;TSM Taiwan Semiconductor Manufacturing Company Limited|1e12;NVDA NVIDIA Corporation|4e12
BX Blackstone Inc.|2e11;BXMT Blackstone Mortgage Trust, Inc.|3e9;HRTG Heritage Insurance Holdings, Inc.|9e8;LUNR Intuitive Machines, Inc.|2e9
RBC RBC Bearings Incorporated|1e10;RY Royal Bank of Canada|2e11;CX CEMEX, S.A.B. de C.V.|1e10;LNG Cheniere Energy, Inc.|5e10
XOM Exxon Mobil Corporation|5e11;MS Morgan Stanley|2e11;MDA MDA Space Ltd.|4e9;WMT Walmart Inc.|7e11;ORCL Oracle Corporation|5e11
BAC Bank of America Corporation|3e11;COST Costco Wholesale Corporation|4e11;USB U.S. Bancorp|7e10;AP Ampco-Pittsburgh Corporation|1e8
TIMB TIM S.A.|8e9;PRU Prudential Financial, Inc.|4e10;PUK Prudential plc|3e10;BBY Best Buy Co., Inc.|1.5e10;STX Seagate Technology Holdings plc|5e10""".replace("\n", ";")
ROWS = []
for x in B.split(";"):
    n, cap = x.split("|")
    t, name = n.split(" ", 1)
    ROWS.append({"ticker": t, "name": name, "asset_class": "Equity", "marketcap": float(cap)})
ROWS += [{"ticker": "SNK", "name": "T-Rex 2X Inverse SpaceX Daily Target ETF", "asset_class": "ETF"}, {"ticker": "GLD", "name": "SPDR Gold Shares", "asset_class": "ETF"},
         {"ticker": "XLE", "name": "State Street Energy Select Sector SPDR ETF", "asset_class": "ETF"}, {"ticker": "XLV", "name": "State Street Health Care Select Sector SPDR ETF", "asset_class": "ETF"},
         {"ticker": "GC=F", "name": "Gold Feb 27", "asset_class": "Commodity"}, {"ticker": "^GSPC", "name": "S&P 500", "asset_class": "Index"},
         {"ticker": "HG=F", "name": "Copper Mar 27", "asset_class": "Commodity"}, {"ticker": "BTC-USD", "name": "Bitcoin USD", "asset_class": "Crypto"}]
ix = nn.NameIndex(ROWS)
UNI = set(ix.tickers)


def main_of(head, fetched, summ="", related=()):
    return ne.pick_primary(fetched, set(related), head, summ, UNI, {}, fn._symbol_hit, fn._name_hit, ix)


def test_one_word_is_not_a_company():
    for head, f in (("Wall Street Loves These 4 Stocks for Their 8% Yield", "MAIN"), ("Canadian stock movers to watch on Tuesday", "CNQ"),
                    ("Rigetti Rises on Deployment of India's Largest Working Quantum System", "QBTS"),
                    ("5 Monthly Dividend Stocks for Passive Income", "O"), ("Intuitive Surgical Is Choosing Volume Over Price", "LUNR"),
                    ("Analyst raises price target after strong quarter", "TGT")):
        check(main_of(head, f) == (f, False), f"not {f}: {head[:60]}")
    check("USB" not in ix.named("U.S. stock futures slide"), "'U.S.' is not U.S. Bancorp")
    check("TIMB" not in ix.named("Tim Cook steps down"), "'Tim' is not TIM S.A.")
    check("BBY" not in ix.named("5 Memory Stocks Are Down 39%. Which Is the Best Buy Now?"), "'the Best Buy Now' is not Best Buy")


def test_names_as_the_news_writes_them():
    for head, f, want in (("Can Realty Income's Net Lease Portfolio Support Durable Growth?", "ADC", "O"),
                          ("Oracle Will Be Hit By Tax Loss Selling", "WMT", "ORCL"),
                          ("TSMC Reportedly Eyes Up To 10% Hike In Advanced Chip Prices", "NVDA", "TSM"),
                          ("Carrier Stock Rises After Record Orders", "", "CARR"), ("Target upgraded, Best Buy downgraded: Wall Street's top analyst calls", "", "TGT"),
                          ("Corning's glass demand grows", "OC", "GLW"), ("Amazon Is Building Its Own Chips", "NVDA", "AMZN"),
                          ("Heritage: 3 Key Takeaways for Long-Term Investors", "HRTG", "HRTG")):
        check(main_of(head, f) == (want, True), f"{want}: {head[:60]} ({main_of(head, f)})")


def test_shared_words():
    check(main_of("Citi Raises Its Coca-Cola Target to $107", "KOF")[0] == "KO", "Coca-Cola is KO, not the bottler whose feed brought it")
    check(main_of("Coca-Cola FEMSA Q3 Earnings Miss", "KO")[0] == "KOF", "the longer name is the bottler's")
    check(main_of("Goldman Sachs BDC cuts its dividend", "GS")[0] == "GSBD", "'Goldman Sachs BDC' is not Goldman Sachs")
    check(main_of("Blackstone Seeks Foreclosure on Terminal Warehouse Loan", "BXMT")[0] == "BXMT", "the feed's own company keeps a word it shares")
    check(main_of("Blackstone raises $20 billion", "")[0] == "BX", "nobody's feed: the one that dwarfs the others")
    check(main_of("Prudential Taps PGIM Expertise", "PRU")[0] == "PRU", "Prudential in PRU's feed")
    check(main_of("Can Archer's ZEE AI Improve Air Traffic Management?", "ACHR")[0] == "ACHR", "Archer in ACHR's feed")


def test_the_bank_is_the_speaker():
    check(main_of("SpaceX Has Stalled Since June: Why Jefferies Sees 35% Upside", "JEF") == ("SPCX", True), "the story is SpaceX's")
    check(main_of("Costco sales growth accelerates as Bank of America raises earnings forecasts", "BAC")[0] == "COST", "Costco, not BofA")
    check(main_of("Space Sector Outlook Remains Attractive, Morgan Stanley Says", "MDA", "MDA Space and peers …")[0] == "MDA", "the summary's company over the bank")
    check(main_of("Goldman Sachs earnings beat on trading", "") == ("GS", True), "its own earnings: the bank's story")
    check(main_of("Cemex Seen Benefiting From Mexican Recovery, RBC Says", "CX")[0] == "CX", "RBC is Royal Bank here, not RBC Bearings")


def test_symbols_that_are_initials():
    check(main_of("Exxon Mobil Is Up 30% as LNG terminals fill", "LNG")[0] == "XOM", "LNG is the gas")
    check(main_of("BC-US-Foreign Exchange", "AP", "NEW YORK (AP) - Foreign Exchange, New York prices.") == ("AP", False), "(AP) is the Associated Press")
    check(main_of("Cheniere Energy (NYSE: LNG) signs a deal", "")[0] == "LNG", "an exchange prefix still counts")
    e = ne.tickers_about("XOM", True, set(), "liquefied natural gas (LNG) demand; Cheniere (NYSE: LNG)", UNI, ix)
    check(e == ["XOM", "LNG"] and ne.tickers_about("XOM", True, set(), "liquefied natural gas (LNG) demand", UNI, ix) == ["XOM"], f"'(LNG)' alone links nothing ({e})")


def test_markets_and_funds():
    check(main_of("Gold Prices Today: What Investors Need to Know", "GLD")[0] == "GC=F", "gold is gold, not a fund on it")
    check(main_of("SPDR Gold Shares (GLD) sees record inflows", "GC=F")[0] == "GLD", "the fund by its symbol")
    check(main_of("Kingston Copper Project gets its permit", "") [1] is False, "a copper project is not copper")
    check(main_of("Is Costco Stock Outperforming the S&P 500?", "")[0] == "COST" and "^GSPC" not in ix.named("Is Host Hotels Outperforming the S&P 500?"), "the yardstick is not the story")
    check(main_of("S&P 500 Sends 'Death Cross' Signal on AI Selloff", "")[0] == "^GSPC", "the index's own story")
    check(main_of("Sector Update: Healthcare Stocks Rise Late Afternoon", "")[0] == "XLV", "a sector update is the sector fund's")
    check(ix.one_company("SpaceX") == "SPCX", "a target on SpaceX is never filed under a fund on it")


def test_targets_and_store():
    row = {"id": "x", "ticker": "JEF", "tickers": ["JEF", "SNK"], "suggested": "JEF", "confident": True,
           "headline": "SpaceX Has Stalled Since June: Why Jefferies Sees 35% Upside", "summary": "", "targets": [{"on": "SpaceX", "ticker": "SNK", "value": 1200}]}
    fix = ne.rescore_row(row, UNI, {}, fn._symbol_hit, fn._name_hit, ix)
    check(fix and fix["ticker"] == "SPCX" and fix["targets"][0]["ticker"] == "SPCX" and "SNK" not in fix["tickers"], f"a stored row re-scored: {fix}")
    check(ne.rescore_row(dict(row, ticker="SPCX", tickers=["SPCX", "JEF"], suggested="SPCX", targets=[]), UNI, {}, fn._symbol_hit, fn._name_hit, ix) is None, "then nothing to change")


def test_config():
    c = json.loads((ROOT / "config" / "news_names.json").read_text(encoding="utf-8"))
    check(all(isinstance(c.get(k), (list, dict)) and c[k] for k in ("everyday", "generic", "pairs", "aliases", "override", "brokers", "others", "notSymbol")), "every part of the config is there")
    import re
    check(all(re.compile(p) for v in c["override"].values() for p in v), "the override patterns compile")
    check(nn.core_words("The Goldman Sachs Group, Inc.") == ["Goldman", "Sachs"] and nn.core_words("Archer-Daniels-Midland Company") == ["Archer", "Daniels", "Midland"], "core words")


if __name__ == "__main__":
    for f in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
        f()
    print(f"{len(fails)} FAILED" if fails else "all passed")
    sys.exit(1 if fails else 0)
