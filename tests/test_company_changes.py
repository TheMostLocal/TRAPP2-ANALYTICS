# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_company_changes.py
#  z372 - companies that are bought, merge, go bankrupt or are delisted (pipeline/company_changes.py). The sentences are the
#  ones in real 2026 filings (the ticker is named); a wrong reading would settle a trader's position wrongly. Offline, < 1 s.
#  sec.yml runs it before company_changes.py; a failure leaves data/symbols/ as it was.
# ============================================================
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import company_changes as cc  # noqa: E402

DAY = "2026-12-30"


def got(text):
    x = cc.terms(text) or {}
    return x.get("cash"), x.get("ratio"), bool(x.get("unclear"))


def test_terms_cash():
    assert got("each share of common stock, par value $0.01 per share, of the Company issued and outstanding immediately prior to the Effective Time was converted into the right to receive "
               "$14.00 in cash, without interest (the “Merger Consideration”).") == (14.0, None, False)                                                      # OGN
    assert got("each common share of beneficial interest of the Company was converted into the right to receive an amount in cash equal to $61.20 per share.") == (61.2, None, False)   # LXP
    assert got("each share of the common stock was converted into the right to receive $53.00 in cash. Each outstanding Company Option was converted into the right to receive "
               "the excess of $53.00 over its exercise price, or $9.10.") == (53.0, None, False), "an option's line is not the share's"


def test_terms_shares_and_both():
    assert got("each share of Kenvue common stock, par value $0.01 per share, issued and outstanding was converted into the right to receive (A) 0.14625 shares (the “Exchange Ratio”) of K-C "
               "common stock, par value $1.25 per share, and cash in lieu of fractional shares and (B) $3.50 in cash.") == (3.5, 0.14625, False)
    assert got("each share of Class A common stock of Roku was converted into the right to receive (i) 0.9799 (the “Exchange Ratio”) of a share of Class A common stock, par value $0.01 per "
               "share, of FOX and (ii) $95.30 in cash, without interest.") == (95.3, 0.9799, False)
    assert got("At the Effective Time, each Valaris Share was exchanged for 15.235 Transocean Shares.") == (None, 15.235, False)
    assert got("each share of common stock, par value $5.00 per share, of Comerica was converted into the right to receive 1.8663 shares of common stock, without par value, of Fifth Third.") == (None, 1.8663, False)
    assert got("each share of Qorvo common stock was converted into the right to receive (i) $32.50 in cash, without interest, and (ii) 0.960 of a share of Skyworks common stock.") == (32.5, 0.96, False)


def test_terms_that_do_not_read_one_way():
    assert got("each share of common stock was converted into the right to receive 0.3063 shares of MITT common stock, $0.41 in cash from MITT and $0.52 in cash from the MITT Manager.") == (None, None, True)   # CHMI
    assert got("each share of common stock was converted into the right to receive, at the election of the holder, $50.00 in cash or 0.75 shares of Parent common stock.") == (None, None, True)
    assert got("Each share was converted into the right to receive $10.00 in cash. each share of Class B common stock was converted into the right to receive $11.00 in cash.") == (None, None, True)
    assert cc.terms("The Company paid $120 million in cash for the plant.") is None
    assert cc.terms("each share of Merger Sub common stock was converted into one share of common stock of the surviving corporation") is None


def test_buyer():
    b = lambda t, own="Organon & Co.": cc.buyer(t, own)
    assert b("Agreement and Plan of Merger, dated as of April 26, 2026, by and among the Company, Sun Pharmaceutical Industries Limited, a company organized under the laws of India (“Parent”), and Merger Sub") == "Sun Pharmaceutical Industries Limited"
    assert b("by and among the Company, Armstrong Parent, Inc., a Delaware corporation (“Parent”), and Armstrong Merger Sub, Inc. (“Merger Sub”)") == "Armstrong Parent, Inc."
    assert b("by and among American Family Mutual Insurance Company, S.I., a Wisconsin mutual insurance company (“Parent”)") == "American Family Mutual Insurance Company, S.I."
    assert b("by and among Organon & Co. (the “Company”), Intercontinental Exchange, Inc., a Delaware corporation (“Parent”)") == "Intercontinental Exchange, Inc."
    assert b("with Merck KGaA, Darmstadt, Germany, a German corporation with general partners (“Parent”)") == "Merck KGaA, Darmstadt, Germany"
    assert b("(the “Merger Agreement”), with Neptune BidCo US Inc. (“Parent”) and") == "Neptune BidCo US Inc."
    assert b("by and between Valaris Limited and Transocean Ltd., a Swiss corporation (“Transocean”). At the Effective Time, each Valaris Share was exchanged for 15.235 Transocean Shares.", "Valaris Ltd") in ("Transocean Ltd.", "Valaris Limited and Transocean Ltd.")
    assert b("by and between Valaris Limited and Transocean Ltd., a Swiss corporation (“Transocean”). At the Effective Time, each Valaris Share was exchanged for 15.235 Transocean Shares.", "Valaris Limited") == "Transocean Ltd."
    assert b("Kimberly-Clark Corporation, a Delaware corporation (“K-C”). each share of common stock was converted into the right to receive 0.14625 shares of K-C common stock.", "Kenvue Inc.") == "Kimberly-Clark Corporation"
    assert b("Nothing is defined here.") is None


def test_whose_share_it_was():
    f = lambda said, own, text="": cc.its_own_share(said, text or said, own)
    get = " issued and outstanding was converted into the right to receive $5.00 in cash"
    assert f("each share of Kenvue common stock, par value $0.01 per share," + get, "Kenvue Inc.") and f("each common share of beneficial interest of the Company" + get, "LXP Industrial Trust")
    assert f("each Valaris Share was exchanged for 15.235 Transocean Shares", "Valaris Ltd") and f("each share of common stock, par value $5.00 per share, of Comerica" + get, "COMERICA INC /NEW/")
    assert f("each share of common stock" + get, "Whoever Inc")
    assert f("each share of CHMI Common Stock" + get, "Cherry Hill Mortgage Investment Corp", "Cherry Hill Mortgage Investment Corporation, a Maryland corporation (“CHMI” or the “Company”) each share of CHMI Common Stock" + get)
    assert not f("each share of Comerica common stock" + get, "Fifth Third Bancorp"), "the buyer's own 8-K on the same closing"
    t = HEAD.format("February 2, 2026") + "Fifth Third Bancorp completed its merger; Comerica is now a wholly owned subsidiary. each share of Comerica common stock was converted into the right to receive 1.8663 shares of Fifth Third common stock."
    assert cc.read_8k(t, ["2.01", "3.01"], "Fifth Third Bancorp", "2026-02-02")["kind"] == "completed-unsure"


def test_the_company_can_be_the_other_one():
    """A buyer's 8-K that calls its target 'the Company' must not say that the buyer is being bought."""
    t = ("On December 19, 2026, Amgen Inc. (“Amgen”) entered into an Agreement and Plan of Merger with Target Bio, Inc., a Delaware corporation (the “Company”), and Merger Sub. Merger Sub will merge with and into the Company, with the Company "
         "surviving as a wholly owned subsidiary of Amgen. each share of common stock of the Company will be converted into the right to receive $30.00 in cash.")
    assert not cc.is_target(t, "AMGEN INC") and cc.read_8k(HEAD.format("December 19, 2026") + t, ["1.01"], "AMGEN INC", "2026-12-21")["kind"] == "none"
    assert not cc.its_own_share("each share of common stock of the Company was converted into the right to receive", t, "AMGEN INC")
    own = t.replace("Amgen Inc. (“Amgen”)", "Target Bio, Inc. (the “Company”)").replace("Target Bio, Inc., a Delaware corporation (the “Company”), and", "Amgen Inc., a Delaware corporation (“Parent”), and")
    r = cc.read_8k(HEAD.format("December 19, 2026") + own, ["1.01"], "Target Bio, Inc.", "2026-12-21")
    assert (r["kind"], r.get("by")) == ("announced", "Amgen Inc."), r


def test_real_announcements_of_2026():
    adt = ("On October 28, 2026, ADT Inc. (the “Company”) entered into an Agreement and Plan of Merger (the “Merger Agreement”) with Abode Parent, LLC, a Delaware limited liability company (“Parent”), and Abode Merger Sub, Inc., a Delaware corporation and wholly owned "
           "subsidiary of Parent (“Merger Sub”). Merger Sub will merge with and into the Company with the Company continuing as the surviving corporation. each share of common stock, par value $0.01 per share, of the Company will be converted automatically into the right to receive an "
           "amount in cash equal to $10.00 per share, without interest.")
    r = cc.read_8k(HEAD.format("October 28, 2026") + adt, ["1.01", "5.02"], "ADT Inc.", "2026-10-29")
    assert (r["kind"], r["date"], r["by"], r["terms"].get("cash")) == ("announced", "2026-10-28", "Abode Parent, LLC", 10.0), r
    shls = ("On November 4, 2026, Shoals Technologies Group, Inc. (“Shoals”) entered into an Agreement and Plan of Merger by and among Shoals, Array Technologies, Inc., a Delaware corporation (“Array”), and Pensacola Merger Sub, Inc. Merger Sub will merge with and into Shoals (the “Merger”), with "
            "Shoals surviving as a wholly owned subsidiary of Array. each share of Class A common stock of Shoals will be converted into the right to receive 1.6931 shares of Array common stock and, if applicable, cash in lieu of fractional shares.")
    r = cc.read_8k(HEAD.format("November 4, 2026") + shls, ["1.01", "7.01"], "Shoals Technologies Group, Inc.", "2026-11-04")
    assert (r["kind"], r["by"], r["terms"].get("ratio"), r["terms"].get("cash")) == ("announced", "Array Technologies, Inc.", 1.6931, None), r
    vrtx = ("On July 6, 2026, Vertex Pharmaceuticals Incorporated, a Massachusetts corporation (“Parent”), Clark Merger Sub, Inc., a Delaware corporation and a wholly owned subsidiary of Parent (“Merger Sub”), and Crinetics Pharmaceuticals, Inc., a Delaware corporation (the “Company”), entered into "
            "an Agreement and Plan of Merger. Merger Sub will be merged with and into the Company (the “Merger”), with the Company surviving as a wholly owned subsidiary of Parent. each share of common stock of the Company will be canceled and automatically converted into the right to receive $85.00 per share in cash.")
    assert cc.read_8k(HEAD.format("July 6, 2026") + vrtx, ["1.01", "7.01"], "VERTEX PHARMACEUTICALS INC / MA", "2026-07-07")["kind"] == "none", "Vertex is the buyer"
    r = cc.read_8k(HEAD.format("July 6, 2026") + vrtx, ["1.01", "7.01"], "Crinetics Pharmaceuticals, Inc.", "2026-07-07")
    assert (r["kind"], r["by"], r["terms"].get("cash")) == ("announced", "Vertex Pharmaceuticals Incorporated", 85.0), r


def test_a_buyers_share_classes():
    names = {"fox": ["FOXA", "FOX"], "intercontinentalexchange": ["ICE"], "transocean": ["RIG"], "agmortgage": ["MITT", "MITT-PA", "MITTW"]}
    assert cc.tickers_of("Intercontinental Exchange, Inc.", names) == ["ICE"] and cc.tickers_of("AG Mortgage Inc", names) == ["MITT"]
    assert cc.tickers_of("Fox Corporation", names) == ["FOXA", "FOX"] and cc.ticker_of("Nobody LLC", names) is None
    d = {"cik": 1, "secName": "Roku, Inc."}
    r = {"kind": "completed", "date": "2026-11-06", "by": "Fox Corporation", "terms": {"cash": 95.3, "ratio": 0.9799, "text": "x"}}
    e = cc.event_of("ROKU", d, r, "https://sec/x", names, DAY)
    assert "more than one share class (FOXA, FOX)" in e["deal"]["unclear"] and "toTicker" not in e["deal"], e
    r = {"kind": "completed", "date": "2026-12-01", "by": "Transocean Ltd.", "terms": {"ratio": 15.235, "text": "x"}}
    e = cc.event_of("VAL", d, r, "https://sec/x", names, DAY)
    assert e["deal"] == {"ratio": 15.235, "currency": "USD", "basis": "filing", "source": "https://sec/x", "toTicker": "RIG"} and e["byTicker"] == "RIG" and e["checked"] is None


HEAD = "Date of Report (Date of earliest event reported): {} \n"
BANK = ("Item 1.03 Bankruptcy or Receivership. On {}, {} filed voluntary petitions under chapter 11 of title 11 of the United States Code in the United States Bankruptcy Court. ")


def test_bankruptcy_only_when_the_company_itself_filed():
    r = cc.read_8k(HEAD.format("November 8, 2026") + BANK.format("November 8, 2026 (the “Petition Date”)", "the Company and certain of its subsidiaries (collectively, the “Debtors”)"), ["1.03"], "Childrens Place, Inc.", "2026-11-09")
    assert (r["kind"], r["date"], r["chapter"]) == ("bankruptcy", "2026-11-08", "11"), r
    r = cc.read_8k(HEAD.format("December 9, 2026") + BANK.format("December 9, 2026", "LiveWire Group, Inc. (the “Company”) and its subsidiaries LiveWire EV, LLC, LiveWire Labs, LLC, and StaCyc, LLC"), ["1.03"], "LiveWire Group, Inc.", "2026-12-10")
    assert r["kind"] == "bankruptcy"
    r = cc.read_8k(HEAD.format("December 16, 2026") + BANK.format("December 16, 2026 (the “Petition Date”)", "Optimum, Cablevision, CSC Holdings and the subsidiaries of CSC Holdings that guarantee its indebtedness (such Company Parties, collectively, the “Debtors”)"),
                   ["1.03"], "Optimum Communications, Inc.", "2026-12-17")
    assert r["kind"] == "bankruptcy"
    r = cc.read_8k(HEAD.format("July 28, 2026") + BANK.format("August 2, 2026 (the “Petition Date”)", "Hughes Satellite Systems Corporation (“HSSC”), a wholly owned subsidiary of the Company, and certain of its wholly-owned subsidiaries"), ["1.03"], "EchoStar CORP", "2026-08-03")
    assert r["kind"] == "bankruptcy-part", "EchoStar did not file: Hughes did"


D301 = "Item 3.01 Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing. {} Item 9.01 Exhibits"


def test_delisted_only_when_it_is_settled():
    plce = ("On November 9, 2026, the Company received a written notice from the staff of The Nasdaq Stock Market LLC (“Nasdaq”) that, as a result of the chapter 11 filing, the securities will be delisted. The Company has decided not to "
            "appeal the determination. Accordingly, trading in the Company’s common stock will be suspended at the opening of business on November 16, 2026. The stock is expected to trade on the OTC Pink market under the symbol “PLCEQ”.")
    r = cc.read_8k(HEAD.format("November 9, 2026") + D301.format(plce), ["3.01"], "Childrens Place, Inc.", "2026-11-16")
    assert (r["kind"], r["date"], r["exchange"], r["otc"]) == ("delisted", "2026-11-16", "Nasdaq", "PLCEQ"), r
    maybe = "Unless the Company requests a hearing by October 1, 2026, trading of the Company’s common stock will be suspended at the opening of business on October 5, 2026. The Company intends to request a hearing."
    r = cc.read_8k(HEAD.format("September 25, 2026") + D301.format(maybe), ["3.01"], "Some Co", "2026-09-28")
    assert r["kind"] != "delisted", r
    r = cc.read_8k(HEAD.format("December 10, 2026") + D301.format("On December 10, 2026, the Company was notified by the staff of NYSE Regulation, Inc. that it had determined to commence proceedings to delist the Company’s common stock from the "
                   "New York Stock Exchange (“NYSE”). The Company has a right to a review."), ["1.01", "3.01"], "LiveWire Group, Inc.", "2026-12-16")
    assert r["kind"] == "delisting-notice", r
    nyse = "On December 10, 2026, NYSE Regulation notified the Company that it had suspended trading in the Company’s common stock immediately and will commence proceedings to delist it."
    r = cc.read_8k(HEAD.format("December 10, 2026") + D301.format(nyse), ["3.01"], "Some Co", "2026-12-11")
    assert (r["kind"], r["date"], r["exchange"]) == ("delisted", "2026-12-10", "NYSE"), r
    for text in ("the Company received a notice that it is not in compliance with the $1.00 minimum bid price and has 180 days to regain compliance.",
                 "the Company will voluntarily transfer its listing of common stock from the New York Stock Exchange to The Nasdaq Global Select Market. Trading on the NYSE will end December 12, 2026.",
                 "in connection with the redemption of its 6.0% notes the Company asked that trading in the notes be suspended on November 3, 2026."):
        assert cc.read_8k(HEAD.format("December 10, 2026") + D301.format(text), ["3.01"], "Some Co", "2026-12-11")["kind"] == "none", text


def test_form_25():
    x = "<x><entityName>NASDAQ STOCK MARKET LLC</entityName><descriptionClassSecurity>Common Stock, par value $0.10</descriptionClassSecurity><ruleProvision>17 CFR 240.12d2-2(b)</ruleProvision></x>"
    assert cc.read_25(x) == {"class": "Common Stock, par value $0.10", "rule": "b", "exchange": "Nasdaq"}
    assert cc.common("Common Stock, par value $0.10") and not cc.common("6.50% Series A Preferred Stock") and not cc.common("Warrants to purchase common stock")


MERGER = ("On April 26, 2026, the Company entered into an Agreement and Plan of Merger (the “Merger Agreement”) by and among the Company, Buyer Pharma Limited, a company organized under the laws of India (“Parent”), and Merger Sub. "
          "Merger Sub will merge with and into the Company, with the Company surviving as a wholly owned subsidiary of Parent. {}each share of common stock of the Company will be converted into the right to receive $14.00 in cash. ")


def docs():
    ev = lambda d, items, acc: {"date": d, "form": "8-K", "items": items, "acc": acc, "doc": "a.htm"}
    return {"TGT1": {"cik": 11, "secName": "Target One, Inc.", "events": [ev("2026-12-11", ["2.01", "3.01", "5.01"], "0-1-1"), ev("2026-09-01", ["1.01", "8.01"], "0-1-0")]},
            "HELD": {"cik": 12, "secName": "Held Corp", "events": [ev("2026-12-28", ["1.01"], "0-2-1")]},
            "BUYR": {"cik": 13, "secName": "Buyer Pharma Limited", "events": [ev("2026-12-28", ["1.01", "8.01"], "0-3-1")]},
            "SUBS": {"cik": 14, "secName": "Sub Owner Inc", "events": [ev("2026-12-20", ["1.03"], "0-4-1")]}}


TEXTS = {"/11/": HEAD.format("December 11, 2026") + MERGER.format("On December 11, 2026 the merger was completed and the Company survived as a wholly owned subsidiary of Parent. At the Effective Time ").replace("will be converted", "was converted"),
         "/12/": HEAD.format("December 28, 2026") + MERGER.format("At the Effective Time ") + " The merger is expected to close in the first half of 2027.",
         "/13/": HEAD.format("December 28, 2026") + "On December 28, 2026, the Company entered into an Agreement and Plan of Merger with Held Corp. Merger Sub will merge with and into Held Corp, with Held Corp surviving as a wholly owned subsidiary "
                 "of the Company. each share of common stock of Held Corp will be converted into the right to receive $14.00 in cash.",
         "/14/": HEAD.format("December 19, 2026") + BANK.format("December 19, 2026", "Small Unit LLC, a subsidiary of the Company")}
NAMES = {"buyerpharma": ["BUYR"], "=TGT1": "Target One, Inc."}


def fetch(calls, broken=()):
    def f(url):
        calls.append(url)
        k = next(k for k in TEXTS if k in url)
        if k in broken:
            raise OSError("timed out")
        return ("<html><body>" + TEXTS[k] + "</body></html>").encode()
    return f


def test_a_run():
    calls = []
    new, state, did = cc.run(docs(), {}, [], {"HELD"}, NAMES, DAY, fetch(calls), {"HELD": 5e9, "TGT1": 3e9})
    assert [(e["symbol"], e["type"], e["date"]) for e in new] == [("TGT1", "acquired", "2026-12-11")], new
    e = new[0]
    assert e["by"] == "Buyer Pharma Limited" and e["byTicker"] == "BUYR" and e["deal"]["cash"] == 14.0 and e["deal"]["basis"] == "filing" and e["deal"]["source"] == e["source"] and e["size"] == 3e9
    assert calls[0].endswith("/12/021/a.htm"), "a name a trader holds is read first"
    p = state["pending"]
    assert [x["symbol"] for x in p] == ["HELD"] and p[0]["held"] and p[0]["cash"] == 14.0 and p[0]["byTicker"] == "BUYR" and p[0]["expected"] == "in the first half of 2027", p
    assert "Buyer Pharma Limited agreed to buy Held Corp for $14 in cash a share" == p[0]["text"], p[0]["text"]
    assert [x["ticker"] for x in state["look"]] == ["SUBS"] and "not by itself" in state["look"][0]["headline"]
    calls2 = []
    new2, state2, _ = cc.run(docs(), state, new, {"HELD"}, NAMES, DAY, fetch(calls2))
    assert new2 == [] and calls2 == [] and state2["pending"] == p, "each filing is read once, and nothing is said twice"
    held_done = dict(new[0], symbol="HELD", date="2026-12-30")
    assert cc.run(docs(), state, [held_done], {"HELD"}, NAMES, DAY, fetch([]))[1]["pending"] == [], "a closed deal is not pending"


def test_a_filing_that_does_not_load_is_asked_for_again():
    state, det = {}, []
    for i in range(3):
        new, state, _ = cc.run({"TGT1": docs()["TGT1"]}, state, det, set(), NAMES, DAY, fetch([], broken=("/11/",)))
        assert new == []
    assert {v[1] for v in state["read"].values()} == {"unread"} and not state.get("tries"), state


def test_one_event_once():
    a = {"symbol": "X", "type": "acquired", "date": "2026-12-11"}
    assert cc.merge_events([a], [dict(a, date="2026-12-14")]) == [] and len(cc.merge_events([a], [dict(a, date="2027-03-14")])) == 1
    assert len(cc.merge_events([], [a, dict(a, date="2026-12-12")])) == 1


def test_leads_from_the_news():
    n = lambda h, t="AAA", **k: dict({"headline": h, "ticker": t, "datetime": "2026-12-29T14:00:00Z", "url": "https://n/" + h[:9], "source": "Wire"}, **k)
    L = cc.leads([n("Alpha to be acquired by Beta for $4.2 billion"), n("Alpha to be acquired by Beta, sources"), n("Could Alpha be bought?"), n("Gamma files for Chapter 11 bankruptcy", "GGG"), n("Alpha may be delisted from Nasdaq"),
                  n("Delta to be delisted from the NYSE", "DDD"), n("Old: to be acquired by X", "OOO", datetime="2026-11-01T00:00:00Z"), n("Unlisted to be acquired", "ZZZ"),
                  n("NYSE to Suspend Trading in LiveWire Group, Inc. (LVWR)", "LVWR")], {"AAA", "GGG", "DDD", "OOO", "LVWR"}, {"GGG"}, DAY)
    assert [(x["ticker"], x["kind"], x["onFile"]) for x in L] == [("AAA", "bought", False), ("GGG", "bankrupt", True), ("DDD", "delisted", False), ("LVWR", "delisted", False)], L


def test_deal_forms_kept_by_the_sec_job():
    from datetime import date
    sub = {"filings": {"recent": {"form": ["8-K", "25-NSE", "SC 13E3", "DEFM14A", "DEFM14A"], "filingDate": ["2026-12-20", "2026-12-21", "2026-12-01", "2026-11-01", "2025-01-01"],
                                  "accessionNumber": ["a", "b", "c", "d", "e"], "primaryDocument": ["1", "2", "3", "4", "5"]}}}
    assert [x["acc"] for x in cc.forms_from(sub, date(2026, 12, 30))] == ["b", "c", "d"]


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {str(ex)[:600]}")
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
