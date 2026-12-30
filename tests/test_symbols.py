# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_symbols.py
#  z268 - the dated symbol registry (pipeline/symbols.py): curated events, the SEC's ticker map run to run, every book's
#  tickers.txt against what the books price. Offline, < 1 s. sec.yml runs it before symbols.py; a failure leaves
#  data/symbols/ as it was.
# ============================================================
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import symbols as sy  # noqa: E402

TODAY = "2026-12-23"


def ev(**k):
    e = dict(k)
    e.setdefault("source", "https://example.test/" + e["symbol"])
    e.setdefault("checked", TODAY)
    return e


EVENTS = [
    ev(symbol="PARA", type="merged", date="2025-08-07", lastTrade="2025-08-06", name="Paramount Global", to="PSKY", toName="Paramount, a Skydance Corporation"),
    ev(symbol="PARA", type="reassigned", date="2026-08-07", name="Banzai International, Inc.", was="BNZI"),
    ev(symbol="PARA", type="company-renamed", date="2026-10-27", name="Parabolic Technologies, Inc.", was="Banzai International, Inc."),
    ev(symbol="PSKY", type="renamed", date="2026-10-06", name="Paramount Skydance Corporation", to="SKYD", toName="Skydance Corporation"),
    ev(symbol="GOLD", type="renamed", date="2025-05-09", name="Barrick Gold Corporation", to="B", toName="Barrick Mining Corporation"),
    ev(symbol="GOLD", type="reassigned", date="2025-12-02", name="Gold.com, Inc.", was="AMRK"),
    ev(symbol="AMRK", type="renamed", date="2025-12-02", name="A-Mark Precious Metals, Inc.", to="GOLD"),
    ev(symbol="LAZR", type="delisted", date="2025-12-24", name="Luminar Technologies, Inc.", exchange="Nasdaq", otc="LAZRQ", removed="2026-02-02"),
    ev(symbol="LAZR", type="reassigned", date="2026-06-30", name="Tema Photonics & Optical ETF", kind="ETF"),
    ev(symbol="BK", type="renamed", date="2026-05-21", name="The Bank of New York Mellon Corporation (BNY)", to="BNY"),
    ev(symbol="ROKU", type="acquired", date="2026-11-06", name="Roku, Inc.", by="Fox Corporation", byTicker="FOXA"),
    ev(symbol="CFLT", type="acquired", date="2026-03-17", name="Confluent, Inc.", by="IBM", byTicker="IBM"),
    ev(symbol="HES", type="acquired", date="2025-07-18", name="Hess Corporation", by="Chevron", byTicker="CVX", source=None, checked=None),
    ev(symbol="ZYXI", type="delisted", date="2025-12-24", name="Zynex, Inc.", exchange="Nasdaq", otc="ZYXIQ"),
    ev(symbol="UMG", type="not-listed", date="2026-03-05", name="Universal Music Group N.V.", to="UMG.AS"),
    ev(symbol="FUTURE", type="renamed", date="2027-01-05", name="Not yet", to="LATER"),
]


def master(*tickers):
    return {"rows": [{"ticker": t, "price": 10.0, "name": t} for t in tickers]}


def hist():
    evs, bad = sy.load_events({"events": EVENTS})
    assert not bad
    return sy.by_symbol(evs)


def test_norm_forms_and_lists():
    assert sy.norm(" brk.b ") == "BRK-B" and sy.norm("ABR$D") == "ABR-PD" and sy.norm("XYZ.U") == "XYZ-UN" and sy.norm("NC.PA") == "NC.PA"
    assert {"BF-B", "BF.B"} <= sy.forms("BF.B") and sy.forms("AAPL") == {"AAPL"}
    lst = sy.parse_list("# header\nAAPL\n\nPSKY       # z187: Paramount Skydance\n  bf.b  \n#MSFT\n")
    assert lst == [(2, "AAPL", "AAPL"), (4, "PSKY", "PSKY"), (5, "bf.b", "BF-B")], lst
    assert sy.priced_rows({"rows": [{"ticker": "A", "price": 1}, {"ticker": "B", "price": ""}, {"ticker": "C", "price": 0}, {"ticker": "D"}]}) == {"A": {"name": None, "exchange": None}}


def test_config_file_is_valid():
    doc = json.loads((ROOT / "config" / "symbol_events.json").read_text())
    evs, bad = sy.load_events(doc)
    assert not bad, bad
    assert len(evs) >= 60
    keys = [(e["symbol"], e["type"], e["date"]) for e in evs]
    assert len(keys) == len(set(keys)), "a duplicate event"
    for e in evs:
        assert e.get("checked") in (None, "2026-12-23") or len(str(e.get("checked"))) == 10, e
        if e["type"] != "form" and e.get("checked"):
            assert str(e.get("source") or "").startswith("https://"), f"checked without a source: {e['symbol']}"
        if e.get("source") is None and e["type"] != "form":
            assert e.get("checked") is None, f"no source but marked checked: {e['symbol']}"
    by = {(e["symbol"], e["type"]): e for e in evs}
    assert by[("BK", "renamed")]["to"] == "BNY" and by[("BK", "renamed")]["date"] == "2026-05-21"
    assert by[("LAZR", "delisted")]["removed"] == "2026-02-02", "Nasdaq's Form 25-NSE, not 01-23"
    assert by[("GOLD", "reassigned")]["date"] == "2025-12-02" and by[("PARA", "reassigned")]["date"] == "2026-08-07"


def test_renamed_acquired_delisted_elsewhere():
    h = hist()
    r = sy.classify("BK", {}, h, {}, TODAY, {})
    assert r["status"] == "renamed" and r["suggest"] == "change the line to BNY" and "since 2026-05-21" in r["why"] and r["checked"] == TODAY
    r = sy.classify("BK", sy.priced_rows(master("BNY")), h, {}, TODAY, {"BNY": "TRAPP2-4"})
    assert r["suggest"] == "change the line to BNY (BNY is already in TRAPP2-4 - or remove the line)"
    r = sy.classify("ROKU", {}, h, {}, TODAY, {})
    assert r["status"] == "acquired" and r["suggest"] == "remove the line (Fox Corporation trades as FOXA)" and "on 2026-11-06" in r["why"]
    r = sy.classify("CFLT", sy.priced_rows(master("IBM")), h, {}, TODAY, {"IBM": "TRAPP2"})
    assert r["suggest"] == "remove the line (IBM, already in TRAPP2)", r["suggest"]
    r = sy.classify("HES", {}, h, {}, TODAY, {})
    assert r["why"].endswith("(general knowledge - not checked on the web)") and r["checked"] is None and r["source"] is None
    r = sy.classify("ZYXI", {}, h, {}, TODAY, {})
    assert r["status"] == "delisted" and "ZYXIQ" in r["suggest"] and "over the counter as ZYXIQ" in r["why"]
    r = sy.classify("UMG", {}, h, {}, TODAY, {})
    assert r["status"] == "elsewhere" and r["suggest"] == "change the line to UMG.AS"
    assert sy.classify("FUTURE", {}, h, {}, TODAY, {})["status"] == "unknown", "an event dated after today doesn't apply yet"


def test_reassigned_symbols():
    h = hist()
    priced = sy.priced_rows(master("GOLD", "B", "LAZR"))
    r = sy.classify("GOLD", priced, h, {}, TODAY, {"B": "TRAPP2-3", "GOLD": "TRAPP2-3"})
    assert r["status"] == "reassigned" and r["why"].startswith("GOLD is Gold.com, Inc. since 2025-12-02 (it was AMRK). Before that: Barrick Gold")
    assert r["suggest"] == "keep GOLD only if you mean Gold.com, Inc.; Barrick Mining Corporation trades as B (already in TRAPP2-3)"
    r = sy.classify("LAZR", priced, h, {}, TODAY, {})
    assert r["status"] == "reassigned" and "Tema Photonics & Optical ETF (ETF) since 2026-06-30" in r["why"] and "LAZRQ" in r["why"]
    assert r["suggest"] == "keep LAZR only if you mean Tema Photonics & Optical ETF; Luminar Technologies, Inc. no longer trades under LAZR"
    r = sy.classify("PARA", {}, h, {}, TODAY, {})
    assert r["status"] == "reassigned" and "no book prices it today" in r["suggest"] and "renamed itself Parabolic Technologies" in r["why"]
    assert sy.classify("B", priced, h, {}, TODAY, {}) is None, "a priced symbol without a reassignment is fine"


def test_z348_a_symbol_that_moved_twice():
    """LTHM -> ALTM -> bought by Rio Tinto: the card said 'nothing to change the line to' and 'change the line to ALTM'."""
    h = sy.by_symbol(sy.load_events(json.loads((ROOT / "config" / "symbol_events.json").read_text()))[0])
    r = sy.classify("LTHM", {}, h, {}, TODAY, {})
    assert r["suggest"] == "remove the line" and "acquired by Rio Tinto (RIO) on 2025-03-06 - $5.85 in cash a share" in r["why"], r
    ev = [{"symbol": "AA1", "type": "renamed", "date": "2024-01-01", "to": "BB1", "name": "A"}, {"symbol": "BB1", "type": "renamed", "date": "2025-01-01", "to": "CC1", "name": "B"}]
    r = sy.classify("AA1", {}, sy.by_symbol(ev), {}, TODAY, {"CC1": "TRAPP2-4"})
    assert r["suggest"] == "change the line to CC1 (CC1 is already in TRAPP2-4 - or remove the line)", r
    assert sy.follow({"to": "BB1", "date": "2024-01-01"}, sy.by_symbol(ev), "2024-06-01") == ("BB1", []), "a later change isn't there yet"


def test_forms_expired_options_and_unknowns():
    h = hist()
    priced = sy.priced_rows(master("^GSPC", "LEN-B", "CL=F"))
    r = sy.classify("SPX", priced, h, {}, TODAY, {})
    assert r["status"] == "form" and r["suggest"] == "change the line to ^GSPC (it is already priced - or remove the line)"
    assert sy.classify("BTC", priced, h, {}, TODAY, {})["suggest"] == "change the line to BTC-USD"
    assert sy.classify("CL1!", priced, h, {}, TODAY, {})["suggest"].startswith("change the line to CL=F (it is already priced")
    r = sy.classify("SPY261204C00800000", priced, h, {}, TODAY, {})
    assert r["status"] == "expired" and "expired 2026-12-04" in r["why"]
    assert sy.classify("LENB", priced, h, {}, TODAY, {})["suggest"].startswith("change the line to LEN-B")
    assert sy.classify("ANTH.PVT", priced, h, {}, TODAY, {}) is None, "a private company has no price by design"
    sec = {"WFRBF": (1234, "Some Bank Corp", "OTC")}
    r = sy.classify("WFRBF", priced, h, sec, TODAY, {})
    assert r["status"] == "data-miss" and "over the counter" in r["why"] and "company 1234" in r["why"]
    r = sy.classify("GDXG", priced, h, sec, TODAY, {})
    assert r["status"] == "unknown" and "the SEC's ticker list doesn't have it" in r["why"]
    assert "wasn't read this run" in sy.classify("GDXG", priced, h, {}, TODAY, {})["why"]
    assert sy.classify("GDXG", priced, h, sec, TODAY, {}, partial=True) is None, "a book unread: no dead call without a reason"
    assert sy.classify("BK", priced, h, sec, TODAY, {}, partial=True)["status"] == "renamed", "a curated reason still shows"


def test_sec_map_run_to_run():
    doc = {"fields": ["cik", "name", "ticker", "exchange"],
           "data": [[1591588, "Gold.com, Inc.", "GOLD", "NYSE"], [1390777, "Bank of New York Mellon Corp", "BNY", "NYSE"],
                    [222, "X Co", "OTCX", "OTC"], [5, "Berkshire", "BRK.B", "NYSE"], [6, "Keep", "KEEP", "Nasdaq"]]}
    cur = sy.sec_index(doc)
    assert cur["BRK-B"] == (5, "Berkshire", "NYSE") and cur["GOLD"][0] == 1591588
    prev = {"tickers": {"GOLD": [756894, "NYSE", "Barrick Gold Corp"], "BK": [1390777, "NYSE", "Bank of New York Mellon Corp"],
                        "OLD": [111, "Nasdaq", "Old Co"], "OTCX": [222, "Nasdaq", "X Co"], "KEEP": [6, "Nasdaq", "Keep"]}}
    s1, e1 = sy.sec_diff(prev, cur, {"KEEP", "BRK-B"}, "2026-12-23")
    assert e1 == [] and set(s1["pending"]) == {"GOLD", "BK", "OLD", "OTCX"}
    assert s1["tickers"]["GOLD"][0] == 756894, "a pending change keeps the old row"
    assert s1["tickers"]["BRK-B"] == [5, "NYSE", "Berkshire"] and "BNY" not in s1["tickers"], "only watched symbols join"
    s2, e2 = sy.sec_diff(s1, cur, {"KEEP", "BRK-B"}, "2026-12-24")
    got = {e["symbol"]: e for e in e2}
    assert got["GOLD"]["type"] == "reassigned" and got["GOLD"]["name"] == "Gold.com, Inc." and got["GOLD"]["was"] == "Barrick Gold Corp"
    assert got["BK"]["type"] == "renamed" and got["BK"]["to"] == "BNY"
    assert got["OLD"]["type"] == "dropped" and got["OTCX"]["type"] == "otc"
    assert all(e["date"] == "2026-12-23" and e["detected"] == "2026-12-24" for e in e2), "dated the day first seen"
    assert s2["pending"] == {} and s2["tickers"]["GOLD"][0] == 1591588 and "BK" not in s2["tickers"] and "OLD" not in s2["tickers"]
    s3, e3 = sy.sec_diff(s1, sy.sec_index({"fields": doc["fields"], "data": [[756894, "Barrick Gold Corp", "GOLD", "NYSE"],
                                                                         [1390777, "Bank of New York Mellon Corp", "BK", "NYSE"],
                                                                         [111, "Old Co", "OLD", "Nasdaq"], [222, "X Co", "OTCX", "Nasdaq"],
                                                                         [6, "Keep", "KEEP", "Nasdaq"], [5, "Berkshire", "BRK.B", "NYSE"]]}),
                         {"KEEP"}, "2026-12-24")
    assert e3 == [] and s3["pending"] == {}, "a one-run hiccup never becomes an event"
    d = sy.describe(dict(got["OLD"]))
    assert "left the SEC's ticker list on or before 2026-12-23" in d and "not checked" not in d


def test_build_registry():
    evs, _ = sy.load_events({"events": EVENTS})
    lists = {"TRAPP2": "AAPL\nBK\nSPX\n", "TRAPP2-1": None, "TRAPP2-2": "PSKY\nROKU\n", "TRAPP2-3": "GOLD\nB\nLAZR\nGDXG\n", "TRAPP2-4": "BNY\n"}
    masters = {"TRAPP2": master("AAPL", "^GSPC"), "TRAPP2-1": master("^VIX"), "TRAPP2-2": master(), "TRAPP2-3": master("GOLD", "B", "LAZR"),
               "TRAPP2-4": master("BNY")}
    reg = sy.build(lists, masters, evs, [], {}, TODAY, "2026-12-23T16:00:00Z")
    assert reg["schema"] == "valuatio-symbols/v1" and reg["build"] == sy.BUILD and reg["partial"] == []
    L = reg["lists"]
    assert L["TRAPP2-1"] == {"error": "tickers.txt not read this run"}
    assert [(x["line"], x["symbol"], x["status"]) for x in L["TRAPP2"]["lines"]] == [(2, "BK", "renamed"), (3, "SPX", "form")]
    assert L["TRAPP2"]["lines"][0]["suggest"] == "change the line to BNY (BNY is already in TRAPP2-4 - or remove the line)"
    assert [x["status"] for x in L["TRAPP2-2"]["lines"]] == ["renamed", "acquired"] and L["TRAPP2-4"]["flagged"] == 0
    assert [(x["symbol"], x["status"]) for x in L["TRAPP2-3"]["lines"]] == [("GOLD", "reassigned"), ("LAZR", "reassigned"), ("GDXG", "unknown")]
    S = reg["symbols"]
    assert S["PARA"]["sameCompanySince"] == "2026-08-07" and S["PARA"]["nowType"] == "company-renamed" and not S["PARA"].get("gone")
    assert S["GOLD"]["sameCompanySince"] == "2025-12-02" and S["GOLD"]["formerly"][0]["symbol"] == "AMRK"
    assert S["BNY"]["formerly"] == [{"symbol": "BK", "on": "2026-05-21", "name": "The Bank of New York Mellon Corporation (BNY)", "type": "renamed",
                                     "source": "https://example.test/BK", "checked": TODAY,
                                     "text": "BNY was BK until 2026-05-21 (The Bank of New York Mellon Corporation (BNY))"}]
    assert S["LAZR"]["events"][1]["text"] == "LAZR is Tema Photonics & Optical ETF (ETF) since 2026-06-30"
    assert S["PSKY"]["formerly"][0]["symbol"] == "PARA" and S["SKYD"]["formerly"][0]["symbol"] == "PSKY" and S["PSKY"]["gone"] is True
    assert S["B"]["formerly"][0]["symbol"] == "GOLD" and "FUTURE" not in S and "LATER" not in S
    assert reg["counts"]["flagged"] == 7 and reg["counts"]["byStatus"]["reassigned"] == 2
    part = sy.build(lists, dict(masters, **{"TRAPP2-1": None}), evs, [], {}, TODAY, "x")
    assert part["partial"] == ["TRAPP2-1"] and [x["symbol"] for x in part["lists"]["TRAPP2-3"]["lines"]] == ["GOLD", "LAZR"]
    det = [{"symbol": "KEEP", "type": "dropped", "date": "2026-12-20", "name": "Keep Inc", "cik": 6, "detected": "2026-12-21",
            "source": "the SEC's ticker map", "checked": None}]
    reg2 = sy.build(dict(lists, **{"TRAPP2-4": "BNY\nKEEP\n"}), masters, evs, det, {}, TODAY, "x")
    k = reg2["lists"]["TRAPP2-4"]["lines"][0]
    assert k["symbol"] == "KEEP" and k["status"] == "delisted" and k["detected"] == "2026-12-21" and "not checked" not in k["why"]


def det(symbol, kind, day, **k):
    return dict({"symbol": symbol, "type": kind, "date": day, "name": f"{symbol} Corp", "cik": 1, "detected": day, "source": "https://www.sec.gov/x", "checked": None}, **k)


def reg_of(curated=(), detected=(), today="2026-12-30", masters=None, **k):
    evs, bad = sy.load_events({"events": list(curated)})
    assert not bad, bad
    return sy.build({b: "" for b in sy.BOOKS}, masters or {b: master() for b in sy.BOOKS}, evs, list(detected), {}, today, "x", **k)


def test_z372_one_story_per_symbol():
    """OGN: bought 12-11 (its filing), gone from the SEC's list 12-28."""
    deal = {"cash": 14.0, "currency": "USD", "basis": "filing", "source": "https://www.sec.gov/x"}
    r = reg_of(detected=[det("OGN", "acquired", "2026-12-11", by="Sun Pharmaceutical Industries Limited", deal=deal, size=3.6e9), det("OGN", "dropped", "2026-12-28")])["symbols"]["OGN"]
    assert [e["type"] for e in r["events"]] == ["acquired"] and r["gone"]
    x = r["expired"]
    assert (x["on"], x["word"], x["terms"], x["size"]) == ("2026-12-11", "BOUGHT", "$14.00 in cash a share", 3.6e9)
    assert x["headline"] == "It was bought by Sun Pharmaceutical Industries Limited. Each share became $14.00 in cash.", x["headline"]
    assert "successor" not in x and x["sure"] and r["events"][0]["deal"]["cash"] == 14.0
    # a curated line and the filing about one deal are one event: the curated words, the filing's terms
    c = ev(symbol="ROKU", type="acquired", date="2026-11-06", name="Roku, Inc.", by="Fox Corporation", byTicker="FOXA")
    d = det("ROKU", "acquired", "2026-11-06", by="Fox Corp", deal={"cash": 95.3, "ratio": 0.9799, "toTicker": "FOXA", "currency": "USD", "basis": "filing", "source": "https://www.sec.gov/r"})
    r = reg_of([c], [d])["symbols"]["ROKU"]
    assert len(r["events"]) == 1 and r["events"][0]["by"] == "Fox Corporation" and r["events"][0]["deal"]["ratio"] == 0.9799 and "detected" not in r["events"][0]
    assert r["expired"]["successor"] == {"symbol": "FOXA", "name": "Fox Corporation", "book": None} and r["expired"]["terms"] == "0.9799 FOXA shares and $95.30 in cash a share"


def test_z372_not_another_company_and_back_again():
    r = reg_of(detected=[det("BEP", "reassigned", "2026-12-28", name="Brookfield Renewable Partners Inc.", was="Brookfield Renewable Partners L.P.")], masters=dict({b: master() for b in sy.BOOKS}, TRAPP2=master("BEP")))
    s = r["symbols"]["BEP"]
    assert s["nowType"] == "company-renamed" and not s.get("gone") and "expired" not in s and "sameCompanySince" not in s
    h = {"BEP": sy.settle([det("BEP", "reassigned", "2026-12-28", name="Brookfield Renewable Partners Inc.", was="Brookfield Renewable Partners L.P.")])}
    assert sy.classify("BEP", sy.priced_rows(master("BEP")), h, {}, "2026-12-30", {}) is None, "a line that is fine is not flagged"
    r = reg_of(detected=[det("BACK", "dropped", "2026-12-01"), det("BACK", "returned", "2026-12-05")])["symbols"]["BACK"]
    assert not r.get("gone") and "expired" not in r and [e["type"] for e in r["events"]] == ["returned"]
    gone = [("BACK", 1)]
    cur = {"BACK": (1, "Back Corp", "NYSE")}
    s1, e1 = sy.sec_diff({"tickers": {}}, cur, set(), "2026-12-04", gone)
    s2, e2 = sy.sec_diff(s1, cur, set(), "2026-12-05", gone)
    assert e1 == [] and [(e["symbol"], e["type"], e["date"]) for e in e2] == [("BACK", "returned", "2026-12-04")]
    assert sy.sec_diff(s1, {"BACK": (2, "Other", "NYSE")}, set(), "2026-12-05", gone)[1] == [], "another company with that ticker is not its return"


def test_z372_bankrupt_delisted_and_reassigned_pages():
    r = reg_of(detected=[det("PLCE", "bankruptcy", "2026-11-08", chapter="11")])["symbols"]["PLCE"]
    assert r["bankrupt"] == {"date": "2026-11-08", "chapter": "11", "source": "https://www.sec.gov/x"} and "expired" not in r and not r.get("gone")
    r = reg_of(detected=[det("PLCE", "bankruptcy", "2026-11-08", chapter="11"), det("PLCE", "delisted", "2026-11-16", exchange="Nasdaq")])["symbols"]["PLCE"]
    assert r["expired"]["word"] == "DELISTED" and r["expired"]["headline"] == "Nasdaq stopped trading it. It had filed for bankruptcy on 2026-11-08.", r["expired"]
    evs = [e for e in EVENTS if e["symbol"] in ("GOLD", "AMRK", "LAZR", "PARA", "PSKY")]
    S = reg_of(evs)["symbols"]
    assert "expired" not in S["GOLD"] and [(w["name"], w["word"], w["successor"]["symbol"]) for w in S["GOLD"]["was"]] == [("Barrick Gold Corporation", "NEW TICKER", "B")]
    assert S["LAZR"]["was"][0]["headline"] == "Nasdaq stopped trading it. It went on over the counter as LAZRQ."
    assert S["PARA"]["was"][0]["successor"]["symbol"] == "SKYD", "followed to today's ticker (PARA -> PSKY -> SKYD)"
    assert S["PSKY"]["expired"]["headline"] == "Skydance Corporation trades as SKYD now." and S["AMRK"]["expired"]["successor"]["symbol"] == "GOLD"


def test_z372_funds_private_deals_pending_and_looked_for():
    fund = ev(symbol="PBRG", type="delisted", date="2026-10-19", name="Leverage Shares 2X Long PBR ETF", fund=True, lastTrade="2026-10-19", paid="2026-10-22")
    prv = ev(symbol="EA", type="acquired", date="2026-08-04", name="Electronic Arts Inc.", by="PIF, Silver Lake and Affinity Partners", private=True, terms="$210 in cash per share")
    deals = {"pending": [{"symbol": "HELD", "by": "Buyer"}], "look": [{"ticker": "SUBS", "kind": "bankruptcy-part"}], "leads": [{"ticker": "AAA", "kind": "bought"}]}
    r = reg_of([fund, prv], deals=deals, sizes={"EA": 5.2e10})
    assert r["symbols"]["PBRG"]["expired"]["word"] == "FUND CLOSED" and "paid out" in r["symbols"]["PBRG"]["expired"]["headline"]
    x = r["symbols"]["EA"]["expired"]
    assert x["word"] == "WENT PRIVATE" and x["headline"] == "It was taken private by PIF, Silver Lake and Affinity Partners. Terms: $210 in cash per share." and x["size"] == 5.2e10
    assert r["pending"] == deals["pending"] and [x["ticker"] for x in r["leads"]] == ["SUBS", "AAA"]
    r = sy.classify("AACTLT", {}, sy.by_symbol([ev(symbol="AACTLT", type="form", date="2026-12-01", name="Catalent", to="CTLT", guess=True, checked=None), ev(symbol="CTLT", type="acquired", date="2024-12-18", name="Catalent, Inc.", by="Novo Holdings")]), {}, TODAY, {})
    assert r["suggest"] == "remove the line" and "probably meant to be CTLT (Catalent)" in r["why"] and "acquired by Novo Holdings on 2024-12-18" in r["why"], r
    k = sy.classify("GDXG", {}, {}, {}, TODAY, {}, looked={"GDXG": {"on": "2026-12-30", "where": "the SEC's list and Nasdaq's directory"}})
    assert k["status"] == "unknown" and "looked in the SEC's list and Nasdaq's directory on 2026-12-30" in k["why"] and k["checked"] == "2026-12-30"


def test_z372_a_stock_that_left_its_exchange_and_still_trades():
    """WM Technology left Nasdaq by choice in April 2026 and goes on as MAPS over the counter: said as that, no other ticker, still priced."""
    evs, bad = sy.load_events(json.loads((ROOT / "config" / "symbol_events.json").read_text()))
    e = [x for x in evs if x["symbol"] == "MAPS"]
    assert not bad and len(e) == 1 and e[0]["type"] == "otc" and "None" not in sy.describe(e[0])
    assert sy.describe(e[0]).startswith("WM Technology, Inc. left Nasdaq for the over-the-counter market on or before 2026-04-24")
    x = sy.ending(e, 0, {"MAPS": e}, "2026-12-30", {})
    assert x["type"] == "otc" and x["headline"] == "It left Nasdaq for the over-the-counter market." and "successor" not in x


def test_z386_a_company_that_ended_is_listed_though_a_book_still_shows_its_last_price():
    """AES was bought on 12-02 and stood in TRAPP2-2 at $15.04 on 12-30: 'a book prices it' hid its line."""
    H = {k: sy.settle(v) for k, v in sy.by_symbol([
        {"symbol": "AES", "type": "acquired", "date": "2026-12-02", "name": "The AES Corporation", "by": "A Buyer", "deal": {"cash": 15.0, "currency": "USD"}, "source": "https://x.test", "checked": "2026-12-30"},
        {"symbol": "OTCX", "type": "otc", "date": "2026-04-24", "name": "Over Inc", "source": "https://x.test", "checked": "2026-12-30"},
        {"symbol": "DRPD", "type": "dropped", "date": "2026-12-28", "name": "Dropped Inc", "cik": 9, "detected": "2026-12-28"},
        {"symbol": "KEPT", "type": "company-renamed", "date": "2026-12-01", "name": "New Name", "was": "Old Name", "source": "https://x.test", "checked": "2026-12-30"}]).items()}
    priced = {t: {} for t in ("AES", "OTCX", "DRPD", "KEPT", "FINE")}
    r = sy.classify("AES", priced, H, {}, "2026-12-30", {t: "TRAPP2-2" for t in priced})
    assert r["status"] == "acquired" and r["suggest"] == "remove the line" and "The book still shows its last price" in r["why"], r
    for t in ("OTCX", "DRPD", "KEPT", "FINE"):
        assert sy.classify(t, priced, H, {}, "2026-12-30", {}) is None, t
    gone = sy.classify("AES", {}, H, {}, "2026-12-30", {})
    assert gone["status"] == "acquired" and "still shows" not in gone["why"]


def test_z373_which_books_keep_a_dropped_tickers_files():
    """Taking a line out is safe only in a book whose archive is there (its z373 pull request is merged); the laptop's book takes
    the change from TRAPP2-CORE."""
    import urllib.error
    asked = []

    def fetch(url, text=False):
        asked.append(url)
        if "/TRAPP2-3/" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        if "/TRAPP2-4/" in url:
            raise OSError("no answer")
        return "# data/archive"
    assert [sy.keeps_files(b, fetch) for b in ("TRAPP2", "TRAPP2-1", "TRAPP2-3", "TRAPP2-4")] == [True, True, False, None]
    assert asked[0].endswith("/TRAPP2/main/data/archive/README.md") and asked[1].endswith("/TRAPP2-CORE/main/pipeline/archive_gone.py")


def test_write_if_changed_and_watch_set():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x" / "r.json"
        assert sy.write_if_changed(p, {"asOf": "1", "a": 1}) is True
        assert sy.write_if_changed(p, {"asOf": "2", "a": 1}) is False, "only the time changed"
        assert sy.write_if_changed(p, {"asOf": "3", "a": 2}) is True
    evs, _ = sy.load_events({"events": EVENTS})
    w = sy.watch_set({"TRAPP2": "AAPL\n^GSPC\nbf.b\n"}, {"TRAPP2": master("MSFT")}, evs)
    assert {"AAPL", "BF-B", "MSFT", "BK", "BNY", "PARA", "PSKY", "SKYD"} <= w and "^GSPC" not in w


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
