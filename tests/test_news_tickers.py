# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_news_tickers.py
#  z376 - tickers the news names that no book has (pipeline/news_tickers.py): what a story's text gives, one headline counted
#  once, which symbols are asked about and why the others are not, Review's cards, the answers kept. The stories and the SEC
#  rows are real ones (the news store on 12-30, the SEC's ticker map of 12-20). Offline, < 1 s; news.yml runs it first.
# ============================================================
import json
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import news_tickers as nt  # noqa: E402
import symbols  # noqa: E402

SEC = symbols.sec_index({"fields": ["cik", "name", "ticker", "exchange"], "data": [
    [8670, "AUTOMATIC DATA PROCESSING INC", "ADP", "Nasdaq"], [723254, "CINTAS CORP", "CTAS", "Nasdaq"], [1067983, "BERKSHIRE HATHAWAY INC", "BRK-B", "NYSE"],
    [813672, "CADENCE DESIGN SYSTEMS INC", "CDNS", "Nasdaq"], [769397, "Autodesk, Inc.", "ADSK", "Nasdaq"], [1883685, "DraftKings Inc.", "DKNG", "Nasdaq"],
    [1571123, "Science Applications International Corp", "SAIC", "Nasdaq"], [711404, "COOPER COMPANIES, INC.", "COO", "Nasdaq"], [2120882, "SK hynix Inc.", "SKHY", "Nasdaq"],
    [1617640, "ZILLOW GROUP, INC.", "ZG", "Nasdaq"], [1617640, "ZILLOW GROUP, INC.", "Z", "Nasdaq"], [90896, "Champion Homes, Inc.", "SKY", "NYSE"],
    [47710, "HITACHI LTD", "HTHIY", "OTC"], [2041610, "Skydance Corp", "SKYD", "NYSE"], [1402436, "SS&C Technologies Holdings Inc", "SSNC", "Nasdaq"],
    [1856437, "Victoria's Secret & Co.", "VSXY", "NYSE"], [811589, "FIRST BANCORP /NC/", "FBNC", "Nasdaq"], [2156068, "InoBat B.V.", "INBT", None],
    [1516912, "Origin Bancorp, Inc.", "OBK", "TXSE"], [1712184, "Liberty Latin America Ltd.", "LILA", "Nasdaq"], [1712184, "Liberty Latin America Ltd.", "LILAK", "Nasdaq"],
    [73124, "NORTHERN TRUST CORP", "NTRS", "Nasdaq"], [1100663, "iShares Trust", "IWM", "NYSE"], [1100663, "iShares Trust", "IJH", "NYSE"],
    [2020455, "Grayscale Ethereum Mini Trust ETF", "ETH", "NYSE"], [2045872, "Bitwise XRP ETF", "XRP", "NYSE"]]})
CONF = {"book": "TRAPP2-3", "atOnce": 60, "otcMinCap": 1e9, "ignore": []}
NOW = "2026-12-30T20:00:00Z"


def story(h, s="", outside=(), at="2026-12-30T12:00:00Z", src="Investing.com"):
    return {"headline": h, "summary": s, "url": "https://example.com/" + nt.story_key(h), "source": src, "datetime": at, "outside": list(outside)}


def how(h, s=""):
    return {k: v["how"] for k, v in nt.mentions(h, s, SEC).items()}


def run(items, universe=("NVDA", "BRK-B", "Z", "IWM"), prev=None, listed=None, reg=None, resolved=None, dec=None, lookup=None, conf=CONF, now=NOW, stored=None, undone=None):
    return nt.run({"items": items, "universe": list(universe)}, sec=SEC, reg=reg or {}, listed=listed or {}, resolved=resolved or {}, prev=prev or {},
                  dec=dec or {}, conf=conf, stored=stored, lookup=lookup, now=now, undone=undone)


def test_what_a_text_gives():
    assert how("Cintas lifts outlook", "Investing.com -- Cintas (NASDAQGS:CTAS) shares rose 2%") == {"CTAS": "tag"}
    assert how("DraftKings (DKNG) Is Spending Big. What Worries Wells Fargo?") == {"DKNG": "named"}
    assert how("SAIC (SAIC) wins an Army contract") == {"SAIC": "named"}                       # its own initials as its name
    assert how("SS&C Technologies Holdings Inc (NASDAQ: SSNC) and Victoria’s Secret (NYSE:VSXY)") == {"SSNC": "tag", "VSXY": "tag"}
    assert how("First Bancorp (FBNC) and Berkshire (BRK.B)") == {"FBNC": "named", "BRK-B": "named"}
    assert how("Zillow Group (ZG)", "Lending (NASDAQ: $ZG)") == {"ZG": "tag"}
    # initials that are somebody else's symbol; a coin with a listed company's symbol; a foreign exchange's symbol
    assert how("Bank names chief operating officer (COO)", "The Discounted Cash Flow (DCF) and adjusted funds (AFFO)") == {}
    assert how("Galaxy leads a purchase", "buying 3.2 billion SKY (CRYPTO: $SKY) tokens as $SKY climbs") == {}
    assert how("Champion Homes jumps", "$SKY is up 4% after Champion Homes raised its outlook") == {"SKY": "cash"}
    assert how("Alkane targets growth", "(ASX:ALK, TSX: ALK, LSE:BA.) and Baytex (BTE.TO), (TSX-V: CTAS)") == {}
    assert how("NASDAQ: Stocks rise", "NYSE Composite today: A mixed day") == {}
    # the tag is right but the text never says the company: kept, and marked
    assert nt.mentions("Uniform maker jumps", "(NASDAQ: CTAS)", SEC)["CTAS"] == {"how": "tag", "odd": True}


def test_company_names():
    n = nt.names_it
    assert n("COOPER COMPANIES, INC.", "COO", "Cooper Companies") and not n("COOPER COMPANIES, INC.", "COO", "chief operating officer ")
    assert n("Skydance Corp", "SKYD", "while Skydance ", close=True) and n("MARA Holdings, Inc.", "MARA", "miner MARA Holdings ", close=True)
    assert not n("SK hynix Inc.", "SKHY", "") and not n("", "X", "anything")


def test_one_headline_is_one_story():
    a = story("Cintas (CTAS) beats estimates")
    doc, _, _ = run([a, dict(a, url="https://other.example/x", headline="Cintas (CTAS) Beats Estimates!")])
    c = doc["items"]["CTAS"]
    assert c["n"] == 1 and c["named"] == 1 and len(c["stories"]) == 1
    doc, _, _ = run([a, story("Is Cintas (CTAS) a buy?", at="2026-12-30T15:00:00Z")], prev=doc)      # the next run brings the first one again
    c = doc["items"]["CTAS"]
    assert c["n"] == 2 and c["stories"][0]["h"] == "Is Cintas (CTAS) a buy?" and c["last"].startswith("2026-12-30T15") and c["state"] == "ask"


def test_who_is_asked_about():
    y = {"IVVX": {"name": "iShares Core S&P 500 X ETF", "type": "ETF", "ex": "PCX", "cap": 5e9}, "VTSAX": {"name": "Vanguard Total", "type": "MUTUALFUND", "ex": "NAS", "cap": None},
         "HTHIY": {"name": "Hitachi, Ltd.", "type": "EQUITY", "ex": "PNK", "cap": 1.4e11}, "AEUSF": {"name": "Active Energy", "type": "EQUITY", "ex": "PNK", "cap": 2e6},
         "IJH": {"name": "iShares Core S&P Mid-Cap ETF", "type": "ETF", "ex": "PCX", "cap": 1e11}, "NTRS": {"name": "Northern Trust Corporation", "type": "EQUITY", "ex": "NMS", "cap": 3e10}}
    asked = []

    def lookup(s):
        asked.append(s)
        return y.get(s) or {}
    items = [story("Autodesk (ADSK) CEO on AI"), story("Origin Bancorp (OBK) moves"), story("Northern Trust (NTRS) hires"),
             story("Hitachi (HTHIY) wins rail deal"), story("Tiny miner", "AIM:AEG, OTC:AEUSF"), story("InoBat (INBT) files to list"),
             story("Old name", "International Money Express (NASDAQ: IMXI)"), story("Zillow Group (ZG) rallies"),
             story("iShares Core S&P 500 X ETF (IVVX) hits a high"), story("Is iShares Core S&P 500 X ETF (IVVX) a buy?"), story("iShares Core S&P Mid-Cap ETF (IJH) lags"),
             story("Chips rally", outside=["CDNS", "0700.HK", "ES=F", "BTC-USD"]), story("AI spending", outside=["CDNS", "VTSAX"]), story("Payrolls", outside=["ADP", "VTSAX"]),
             story("Berkshire (BRK.B) and Nvidia (NASDAQ: NVDA)")]
    doc, _, line = run(items, lookup=lookup)
    st = {s: c["state"] for s, c in doc["items"].items()}
    assert st == {"ADSK": "ask", "OBK": "ask", "NTRS": "ask", "HTHIY": "ask", "AEUSF": "otc", "INBT": "unlisted", "IMXI": "unlisted", "ZG": "class",
                  "IVVX": "ask", "IJH": "once", "CDNS": "ask", "ADP": "once", "VTSAX": "not-stock"}, st
    I = doc["items"]
    assert I["OBK"]["exchange"] == "TXSE" and I["NTRS"]["type"] == "Stock" and I["IVVX"]["type"] == "ETF" and I["IVVX"]["exchange"] == "NYSE Arca"
    assert I["HTHIY"]["exchange"] == "OTC" and "Z" in I["ZG"]["why"] and "$2M" in I["AEUSF"]["why"] and I["CDNS"]["stories"][0]["how"] == "linked"
    assert "ADP" not in asked and "ZG" not in asked and "15 stories read" in line                  # one link is not worth a look-up
    asked.clear()
    run([], prev=doc, lookup=lookup, now="2027-01-02T20:00:00Z")
    assert asked == []                                                                             # answered, or empty and not a week old
    run([], prev=doc, lookup=lookup, now="2027-01-09T20:00:00Z")
    assert set(asked) == {"INBT", "IMXI", "ADSK", "OBK", "CDNS"}, asked


def test_a_coin_is_not_the_fund_under_its_letters():
    """z383: the first live run asked about Grayscale's ETH, Bitwise's XRP and Grayscale's BTC because of stories on the coins."""
    coins = [story("Is Bitmine Done Buying Ethereum (ETH)?", outside=["ETH", "XRP"]), story("XRP slides again", outside=["XRP", "ZEC"]),
             story("Ethereum (ETH) falls", outside=["ETH"])]
    before, _, _ = run(coins)                                         # no book has the coin and config doesn't know it: asked, as on 12-30
    assert before["items"]["ETH"]["state"] == "ask" and before["items"]["XRP"]["state"] == "ask"
    uni = ("NVDA", "ETH-USD", "XRP-USD")
    after, _, _ = run([story("Autodesk (ADSK) CEO on AI")], universe=uni, prev=before, conf=dict(CONF, coins=["ZEC"]))
    assert set(after["items"]) == {"ADSK"}, after["items"].keys()     # the ones already in the file go too
    again, _, _ = run(coins + [story("Grayscale cuts the fee of its fund (NYSE Arca: ETH)"), story("Grayscale Ethereum Mini Trust ETF (NYSE: ETH) grows")], universe=uni)
    assert again["items"]["ETH"]["n"] == 2 and again["items"]["ETH"]["state"] == "ask" and "XRP" not in again["items"]
    assert nt.config()["coins"] and not {"SUI", "LTC", "SKY"} & set(nt.config()["coins"])       # companies in the books, or ones the news also means


def test_two_classes_of_a_new_company_are_one_question():
    doc, _, _ = run([story("Liberty Latin America (LILAK) insiders buy"), story("Liberty Latin America (LILA) grows"), story("Liberty Latin America (NASDAQ: LILAK) again")])
    assert doc["items"]["LILAK"]["state"] == "ask" and doc["items"]["LILA"]["state"] == "class" and "LILAK" in doc["items"]["LILA"]["why"]


def test_the_registry_has_the_last_word():
    reg = {"SKYD": {"formerly": [{"symbol": "PSKY", "on": "2026-10-06"}]}, "CTAS": {"gone": True, "now": "Cintas was acquired on 2027-01-04"}}
    items = [story("Skydance (SKYD) opens a studio"), story("Cintas (CTAS) deal closes")]
    doc, _, _ = run(items, reg=reg, listed={"PSKY": "TRAPP2-2"})
    assert doc["items"]["SKYD"]["state"] == "old-symbol" and "PSKY" in doc["items"]["SKYD"]["why"] and doc["items"]["CTAS"]["state"] == "gone"
    assert nt.cards(doc, CONF) == []
    doc, _, _ = run(items, reg=reg)                                                                # nobody lists the old one: a new name like any other
    assert doc["items"]["SKYD"]["state"] == "ask"


def test_yahoo_down_stops_nothing():
    calls = []

    def down(s):
        calls.append(s)
        raise OSError("429")
    items = [story("Autodesk (ADSK) one")] + [story(f"Maker {k}", f"(NASDAQ: QQ{k})") for k in "ABCDEFGH"]
    doc, _, _ = run(items, lookup=down)
    assert len(calls) == 5 and doc["items"]["ADSK"]["state"] == "ask" and doc["items"]["QQA"]["state"] == "wait"
    assert not any(c.get("tried") for c in doc["items"].values())                                  # asked again on the next run


def test_cards_and_the_review_feed():
    import market_wrap as mw
    items = [story("Autodesk (ADSK) CEO on AI"), story("Cintas (CTAS) beats"), story("Cintas (CTAS) raises"), story("Uniform maker", "(NASDAQ: DKNG)"),
             story("Chips rally", outside=["CDNS"]), story("AI spending", outside=["CDNS"])]
    doc, _, _ = run(items, lookup=lambda s: {"ADSK": {"name": "Autodesk, Inc.", "type": "EQUITY", "ex": "NMS", "cap": 6.42e10}}.get(s))
    cs = nt.cards(doc, CONF)
    assert [c["ticker"] for c in cs] == ["CDNS", "CTAS", "ADSK", "DKNG"], [c["ticker"] for c in cs]
    by = {c["ticker"]: c for c in cs}
    c = by["ADSK"]
    assert c["id"] == "newticker:ADSK" and c["kind"] == "newticker" and c["book"] == "TRAPP2-3" and c["mcap"] == 6.42e10 and c["n"] == 1
    assert c["detail"] == 'Nasdaq stock, $64.2B. Named in one story: "Autodesk (ADSK) CEO on AI" (Investing.com)', c["detail"]
    # z387: a story that only Yahoo links is not one that names it (the page reads n: 'Named in n separate stories')
    more, _, _ = run([story("Cintas (CTAS) beats"), story("Cintas (CTAS) raises"), story("Uniform demand", outside=["CTAS"]), story("Staffing", outside=["CTAS"])])
    c = nt.cards(more, CONF)[0]
    assert "Named in 2 separate stories, and Yahoo links it to 2 more:" in c["detail"] and c["n"] == 2 and more["items"]["CTAS"]["n"] == 4, c["detail"]
    assert by["CDNS"]["n"] == 2
    assert "Yahoo links it to 2 stories" in by["CDNS"]["detail"] and "check that it means this one" in by["DKNG"]["detail"]
    assert len(nt.cards(doc, dict(CONF, atOnce=2))) == 2 and nt.cards(None) == [] and nt.cards({"schema": "x", "items": {}}) == []
    # the feed's own cap (400) is full of people questions: these come on top, and an answered one stays away
    people = [{"id": f"person:T{i}:a+b", "sev": "watch", "area": "Leadership", "kind": "person"} for i in range(mw.REVIEW_MAX + 5)]
    now = datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc)
    feed = mw.review_feed([], {}, date(2026, 12, 30), {"newticker:CTAS": NOW, "newticker:CTAS#no": NOW}, now, people=people, news=cs)
    assert feed["counts"]["open"] == mw.REVIEW_MAX + 3 and feed["counts"]["byArea"]["News"] == 3 and feed["counts"]["reviewed"] == 1
    assert [x["ticker"] for x in feed["items"][-3:]] == ["CDNS", "ADSK", "DKNG"]


def test_answers_are_kept_and_not_asked_again():
    items = [story("Autodesk (ADSK) CEO on AI"), story("Cintas (CTAS) beats"), story("DraftKings (DKNG) spends"), story("SAIC (SAIC) wins")]
    doc, dec, _ = run(items)
    res = {"newticker:ADSK": "2026-12-30T21:00:00Z", "newticker:ADSK#yes": "2026-12-30T21:00:00Z", "newticker:CTAS#no": "2026-12-30T21:01:00Z",
           "newticker:CTAS": "2026-12-30T21:01:00Z", "newticker:DKNG": "2026-12-30T21:02:00Z", "holder:TSLA:elon-musk#yes": "2026-12-23T00:00:00Z"}
    doc, dec, line = run(items, prev=doc, dec=dec, resolved=res)
    D = dec["decisions"]
    assert sorted(doc["items"]) == ["SAIC"] and list(D) == ["ADSK", "CTAS", "DKNG"] and "3 answer(s) recorded" in line
    assert (D["ADSK"]["answer"], D["ADSK"]["book"], D["ADSK"]["name"], D["ADSK"]["stories"]) == ("accepted", "TRAPP2-3", "Autodesk, Inc.", 1)
    assert D["CTAS"]["answer"] == "declined" and "book" not in D["CTAS"] and D["DKNG"]["answer"] == "dismissed"
    # 120 days on XTRAPP has forgotten them: the file hasn't, and the news naming one again asks nothing
    doc, dec, line = run(items + [story("Cintas (CTAS) again")], prev=doc, dec=dec, resolved={})
    assert sorted(doc["items"]) == ["SAIC"] and dec["decisions"]["CTAS"]["answer"] == "declined" and "0 answer(s)" in line
    # accepted, then on the book's list; a later yes takes over a no, an older one doesn't
    _, dec, _ = run([], prev=doc, dec=dec, listed={"ADSK": "TRAPP2-3"}, resolved={"newticker:CTAS#yes": "2027-01-05T10:00:00Z", "newticker:CTAS#no": "2026-12-30T21:01:00Z",
                                                                                  "newticker:ADSK#no": "2026-12-01T00:00:00Z"}, now="2027-01-05T12:00:00Z")
    D = dec["decisions"]
    assert D["ADSK"]["addedTo"] == "TRAPP2-3" and D["ADSK"]["addedOn"] == "2027-01-05" and D["ADSK"]["answer"] == "accepted" and D["CTAS"]["answer"] == "accepted"
    assert D["CTAS"]["name"] == "CINTAS CORP"                                                       # what was known when it was asked


def test_z385_an_answer_taken_back_is_asked_again():
    a, b, c = "2026-12-30T21:00:00.000Z", "2026-12-30T22:00:00.000Z", "2026-12-30T23:00:00.000Z"
    items = [story("Autodesk (ADSK) CEO on AI"), story("Cintas (CTAS) beats")]
    doc, dec, _ = run(items)
    doc, dec, _ = run([], prev=doc, dec=dec, resolved={"newticker:ADSK": a, "newticker:ADSK#yes": a, "newticker:CTAS": a, "newticker:CTAS#no": a})
    assert not doc["items"] and list(dec["decisions"]) == ["ADSK", "CTAS"]
    # both put back in one press; an older device's copy still holds the answers
    xt = {"reviewResolved": {"newticker:ADSK": a, "newticker:ADSK#yes": a, "newticker:CTAS": a, "newticker:CTAS#no": a},
          "reviewHistory": [{"id": "undo:newticker:ADSK", "a": "undo", "at": b, "items": [{"id": "newticker:ADSK", "of": a}, {"id": "newticker:CTAS", "of": a}]}]}
    import review_state as rs
    back = {"resolved": rs.live(xt), "undone": rs.taken_back(xt["reviewHistory"])}
    doc, dec, line = run([], prev=doc, dec=dec, **back)
    assert dec["decisions"] == {} and [(x["symbol"], x["answer"], x["why"]) for x in dec["earlier"]] == [("ADSK", "accepted", "put back"), ("CTAS", "declined", "put back")] and "2 answer(s)" in line
    assert {s: x["state"] for s, x in doc["items"].items()} == {"ADSK": "ask", "CTAS": "ask"}          # no new story needed
    ask = nt.cards(doc, nt.config())
    assert sorted(x["ticker"] for x in ask) == ["ADSK", "CTAS"] and "Autodesk (ADSK) CEO on AI" in next(x for x in ask if x["ticker"] == "ADSK")["detail"]
    doc2, dec2, line = run([], prev=doc, dec=dec, **back)
    assert dec2 == dec and doc2["items"] == doc["items"] and "0 answer(s)" in line                     # once
    # answered again, then changed without an undo
    xt["reviewResolved"].update({"newticker:ADSK": c, "newticker:ADSK#no": c})
    doc, dec, _ = run([], prev=doc, dec=dec, resolved=rs.live(xt), undone=rs.taken_back(xt["reviewHistory"]))
    assert dec["decisions"]["ADSK"]["answer"] == "declined" and list(doc["items"]) == ["CTAS"]
    _, dec, _ = run([], prev=doc, dec=dec, resolved={"newticker:ADSK#yes": "2026-12-31T01:00:00.000Z"}, undone=rs.taken_back(xt["reviewHistory"]))
    assert dec["decisions"]["ADSK"]["answer"] == "accepted" and dec["earlier"][-1]["why"] == "changed"


def test_a_book_that_gets_it_ends_the_question_and_old_ones_leave():
    doc, _, _ = run([story("Autodesk (ADSK) CEO on AI"), story("Cintas (CTAS) beats"), story("Payrolls", outside=["ADP"])])
    doc, _, _ = run([], prev=doc, listed={"ADSK": "TRAPP2-3"})
    assert sorted(doc["items"]) == ["ADP", "CTAS"]
    doc, _, _ = run([], prev=doc, now="2027-02-20T00:00:00Z")
    assert sorted(doc["items"]) == ["CTAS"]
    doc, _, _ = run([], prev=doc, now="2027-07-20T00:00:00Z")
    assert doc["items"] == {}


def test_the_first_run_reads_the_store_once():
    old = [story("Lumen (CTAS) no"), story("Cintas (CTAS) old story", at="2026-12-29T08:00:00+00:00")]
    doc, _, line = run([story("Cintas (CTAS) beats")], stored=old)
    assert doc["filled"] is True and doc["items"]["CTAS"]["n"] == 2 and "3 stories read" in line
    doc2, _, line = run([], prev=doc, stored=old)
    assert "0 stories read" in line and doc2["items"] == doc["items"]


def test_main_changes_nothing_when_a_book_is_unread():
    """main() from end to end, no network: every book read -> two files; one missing -> untouched."""
    import people_review
    keep = (symbols.get, symbols.UA, people_review.read_xtrapp, nt.CANDIDATES, nt.DECISIONS, nt.yahoo, nt.stored_stories, nt.time.sleep, symbols.REGISTRY, symbols.BOOKS)
    fields = {"fields": ["cik", "name", "ticker", "exchange"], "data": [[c, n, t, x] for t, (c, n, x) in SEC.items()]}
    down = set()

    def get(url, timeout=60, headers=None, text=False):
        if "sec.gov" in url:
            return fields
        if any(f"/{b}/" in url for b in down):
            raise OSError("404")
        return "# a comment\nNVDA\nBRK.B\n" if text else {}
    try:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            symbols.get, symbols.UA, symbols.REGISTRY = get, "Valuatio test@example.com", td / "none.json"
            people_review.read_xtrapp = lambda *a, **k: {"reviewResolved": {"newticker:ADP#no": NOW}}
            nt.CANDIDATES, nt.DECISIONS = td / "c" / "news_candidates.json", td / "c" / "decisions.json"
            nt.yahoo, nt.stored_stories, nt.time.sleep = lambda s: {}, lambda: [story("ADP (ADP) report")], lambda s: None
            dump = td / "run.json"
            five = ["TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4"]
            d = {"booksRead": five[:4], "universe": ["NVDA"], "items": [story("Autodesk (ADSK) CEO on AI"), story("Berkshire (BRK.B) buys")]}
            dump.write_text(json.dumps(d))
            assert nt.main(["--dump", str(dump)]) == 0 and not nt.CANDIDATES.exists()                # a price file is missing
            dump.write_text(json.dumps(dict(d, booksRead=five)))
            down.add("TRAPP2-1")
            assert nt.main(["--dump", str(dump)]) == 0 and not nt.CANDIDATES.exists()                # a list is missing
            down.clear()
            assert nt.main(["--dump", str(dump)]) == 0
            c, dec = json.loads(nt.CANDIDATES.read_text()), json.loads(nt.DECISIONS.read_text())
            assert list(c["items"]) == ["ADSK"] and c["filled"] and dec["decisions"]["ADP"]["answer"] == "declined"
            was = nt.CANDIDATES.read_text()
            assert nt.main(["--dump", str(dump)]) == 0 and nt.CANDIDATES.read_text() == was           # nothing new: nothing to commit
            # a book that doesn't exist yet stops nothing; once it has answered it is needed like the others
            symbols.BOOKS = tuple(five) + ("TRAPP2-5",)
            down.add("TRAPP2-5")
            dump.write_text(json.dumps(dict(d, booksRead=five, items=[story("Cintas (CTAS) beats")])))
            assert nt.main(["--dump", str(dump)]) == 0 and "CTAS" in json.loads(nt.CANDIDATES.read_text())["items"]
            down.clear()
            dump.write_text(json.dumps(dict(d, booksRead=five + ["TRAPP2-5"])))
            assert nt.main(["--dump", str(dump)]) == 0 and "TRAPP2-5" in json.loads(nt.CANDIDATES.read_text())["books"]
            was = nt.CANDIDATES.read_text()
            down.add("TRAPP2-5")
            dump.write_text(json.dumps(dict(d, booksRead=five, items=[story("DraftKings (DKNG) spends")])))
            assert nt.main(["--dump", str(dump)]) == 0 and nt.CANDIDATES.read_text() == was
    finally:
        (symbols.get, symbols.UA, people_review.read_xtrapp, nt.CANDIDATES, nt.DECISIONS, nt.yahoo, nt.stored_stories, nt.time.sleep, symbols.REGISTRY, symbols.BOOKS) = keep


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {ex}")
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
