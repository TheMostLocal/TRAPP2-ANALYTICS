# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_stakes.py
#  z249 - equity stakes both ways (pipeline/stakes.py, config/stakes.json): the registry's own arithmetic (the placement
#  adds up to its 313,253,007 shares and $26.0 billion, each placement cost is shares x $83.00, Amazon's maximum is its
#  shares + the 1,547,676,309 still issuable), every stake tied to its Business Web edge, the marks (value, converted
#  maximum and its percent, $ per $1, share of the holder's market cap, a gain only on a fully itemised cost), the
#  13D / 13G edges with their shares from the same accession, and the EDGAR check (strings found word for word in the
#  filing's text even when tags split them; a missing one leaves the stake unchecked; a kept result isn't re-fetched).
#  Offline, < 1 s. Run: python tests/test_stakes.py
# ============================================================
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import stakes as st  # noqa: E402

CFG = json.loads((ROOT / "config" / "stakes.json").read_text(encoding="utf-8"))


def shares_doc():
    return {"asOf": "2026-12-22T12:17:23Z", "tickers": {
        "ANT": {"s": 13366643445, "px": 148.5, "mc": 1984946551605},
        "AMZN": {"s": 10813138306, "px": 269.62, "mc": 2915438350064},
        "GOOGL": {"s": 12293999584, "px": 290.16, "mc": 3567226919260},
        "NVDA": {"s": 24000000000, "px": 141.44, "mc": 3394560000000},
        "BETA": {"s": 235000000, "px": 16.1, "mc": 3783500000}}}


def test_registry_adds_up():
    ant = CFG["holdings"]["ANT"]
    pl = [s for s in CFG["stakes"] if s.get("placementShares")]
    assert sum(s["placementShares"] for s in pl) == ant["placement"]["shares"] == 313253007
    assert abs(sum(s["placementShares"] for s in pl) * 83.0 - ant["placement"]["totalUsd"]) < 0.01 * ant["placement"]["totalUsd"]
    for s in pl:
        if s["shares"] == s["placementShares"]:
            assert s["cost"]["usd"] == s["placementShares"] * 83, s["id"]        # bought in the placement at $83.00
    amzn = next(s for s in CFG["stakes"] if s["id"] == "AMZN>ANT")
    assert amzn["sharesMax"] == amzn["shares"] + 1547676309
    for s in CFG["stakes"]:
        assert all(v.replace(",", "").isdigit() for v in s["verify"]), s["id"]
        assert f"{s['shares']:,}" in s["verify"], s["id"]                       # its own share count is checked in the filing
        for k in s["src"]:
            assert k in CFG["sources"], (s["id"], k)
        assert s["cost"]["src"] in CFG["sources"], s["id"]


def test_every_stake_is_its_business_web_edge():
    web = json.loads((ROOT / "config" / "web_relationships.json").read_text(encoding="utf-8"))
    edges = {e["id"]: e for e in web["edges"] if e.get("id")}
    for s in CFG["stakes"]:
        e = edges.get(s["web"])
        assert e and e["type"] == "owns" and (e["from"], e["to"]) == (s["holder"], s["holding"]), s["id"]


def test_marks_value_max_and_gain():
    rows = st.mark(st.curated(CFG), CFG, shares_doc())
    a = next(r for r in rows if r["id"] == "AMZN>ANT")
    assert a["value"] == round(1936452353 * 148.5, 2) and a["valueMax"] == round(3484128662 * 148.5, 2)
    assert a["pct"] == round(1936452353 / 13366642276 * 100, 3)                # the post-option share count from the config
    assert a["pctMax"] == round(3484128662 / (13366642276 + 1547676309) * 100, 3)
    assert a["perDollar"] == 1936452353 and a["shareOfHolderMcap"] == round(a["value"] / 2915438350064, 5)
    assert a["gain"] == round(a["value"] - 18e9, 2) and a["gainMultiple"] == round(a["value"] / 18e9, 2)
    g = next(r for r in rows if r["id"] == "GOOGL>ANT")
    assert g["gain"] is None and g["gainMultiple"] is None                     # earlier payments not itemised: no gain shown
    m = next(r for r in rows if r["id"] == "MU>ANT")
    assert m["shareOfHolderMcap"] is None and m["value"] is not None            # no market cap for MU in this run: value only


def test_filed_13g_edges_take_their_shares_from_the_same_filing(tmp=None):
    import tempfile
    d = Path(tempfile.mkdtemp())
    (d / "AMZN.json").write_text(json.dumps({"stakes": [{"acc": "0001-26-1", "shares": 11753896}]}))
    st.SEC_DIR = d
    money = {"edges": [
        {"id": "F-AMZN-BETA", "type": "owns", "from": "AMZN", "to": "BETA", "pct": 5.3, "confidence": "filing", "kind13": "13G",
         "events": [{"date": "2025-12-31", "acc": "0001-26-1"}], "holder": "Amazon.com, Inc.", "rule": "13d-1(d)"},
        {"id": "F13-AMZN-MRVL", "type": "owns", "from": "AMZN", "to": "MRVL", "pct": 0.04, "confidence": "filing", "events": []},
        {"id": "R003", "type": "owns", "from": "AMZN", "to": "ANT", "confidence": "filing"},       # curated: not doubled
        {"id": "F-AMZN-ANT", "type": "owns", "from": "AMZN", "to": "ANT", "confidence": "filing", "events": []}]}
    doc = st.build(CFG, money, shares_doc())
    by = {r["id"]: r for r in doc["stakes"]}
    assert "F-AMZN-ANT" not in by and "R003" not in by and "AMZN>ANT" in by
    b = by["F-AMZN-BETA"]
    assert (b["kind"], b["shares"], b["pct"], b["checked"]) == ("13G", 11753896, 5.3, True)       # the filed class percent
    assert b["value"] == round(11753896 * 16.1, 2)
    assert by["F13-AMZN-MRVL"]["kind"] == "13F" and by["F13-AMZN-MRVL"]["value"] is None
    assert doc["byHolder"]["AMZN"] == ["AMZN>ANT", "F-AMZN-BETA", "F13-AMZN-MRVL"] and len(doc["byHolding"]["ANT"]) == 8
    t = doc["holderTotals"]["AMZN"]
    assert t["stakes"] == 3 and t["valued"] == 2 and t["value"] == round(by["AMZN>ANT"]["value"] + b["value"], 2)
    assert "not cash flow" in doc["accounting"]
    st.SEC_DIR = ROOT / "data" / "sec"


def _fake_edgar(text, calls):
    sub = {"filings": {"recent": {"form": ["8-K", "424B4", "S-1/A"], "accessionNumber": ["0001-26-9", "0001193125-26-555", "0001-26-1"],
                                   "primaryDocument": ["a.htm", "d424b4.htm", "s1a.htm"], "filingDate": ["2026-11-25", "2026-11-18", "2026-11-17"]}}}

    def fetch(url, raw=True):
        calls.append(url)
        if "submissions" in url:
            return sub
        return text.encode()
    return fetch


def test_verify_against_the_filing():
    want = sorted(set(sum((s["verify"] for s in CFG["stakes"]), []) + ["13,219,642,276", "313,253,007"]))
    # every count present, some split by tags and entities the way EDGAR's HTML does
    body = "<html><body><table>" + "".join(f"<td>{v}</td>" for v in want) + "</table>"
    body = body.replace("1,936,452,353", "1,936,<b>452</b>,353").replace("12,048,192", '<font size="2">12,048,192</font>&#160;')
    calls = []
    v = st.verify(CFG, st.curated(CFG), {}, fetch=_fake_edgar(body, calls), now_iso="2026-12-22T23:30:00Z")["ANT"]
    assert v["ok"] is True and v["missing"] == [] and v["acc"] == "0001193125-26-555" and v["filed"] == "2026-11-18", v
    assert v["url"] == "https://www.sec.gov/Archives/edgar/data/2130357/000119312526555/d424b4.htm"
    assert calls[0] == "https://data.sec.gov/submissions/CIK0002130357.json" and len(calls) == 2
    doc = st.build(CFG, {"edges": []}, shares_doc(), verified={"ANT": v})
    assert all(r["checked"] for r in doc["stakes"]) and doc["stakes"][0]["checkedIn"]["form"] == "424B4"
    # kept: the same filing and strings are not fetched again
    calls2 = []
    again = st.verify(CFG, st.curated(CFG), {"ANT": v}, fetch=_fake_edgar(body, calls2))
    assert again["ANT"] == v and calls2 == []
    # a count the filing doesn't have: that stake stays unchecked, the others are checked
    bad = body.replace("6,024,096", "6,024,069")
    vb = st.verify(CFG, st.curated(CFG), {}, fetch=_fake_edgar(bad, []), now_iso="x")["ANT"]
    assert vb["ok"] is False and vb["missing"] == ["6,024,096"]
    d2 = st.build(CFG, {"edges": []}, shares_doc(), verified={"ANT": vb})
    chk = {r["id"]: r["checked"] for r in d2["stakes"]}
    assert chk["TSM>ANT"] is False and chk["AMZN>ANT"] is True
    # never checked yet: None (not "no"); a failed fetch leaves it None
    assert all(r["checked"] is None for r in st.build(CFG, {"edges": []}, shares_doc())["stakes"])

    def boom(url, raw=True):
        raise OSError("blocked")
    assert st.verify(CFG, st.curated(CFG), {}, fetch=boom)["ANT"]["ok"] is None


def test_plain_text_joins_what_tags_split():
    t = st.plain("<p>Amazon will hold&#160;1,936,<b>452</b>,353</p><script>var x='1,111';</script><p><span>shares</span></p>"
                 '<td><ix:nonFraction name="x">120,481,927</ix:nonFraction></td><td>13.4%</td>')
    assert "1,111" not in t and "Amazon will hold 1,936,452,353 shares" in t and "120,481,927 13.4%" in t, t


def test_sec_workflow_runs_it_after_the_share_counts_and_commits_it():
    wf = (ROOT / ".github" / "workflows" / "sec.yml").read_text(encoding="utf-8")
    assert wf.index("python pipeline/shares.py") < wf.index("python pipeline/stakes.py --verify")
    assert "python tests/test_stakes.py" in wf and "data/derived/stakes.json" in wf


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            import traceback
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {ex}")
            traceback.print_exc(limit=3)
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
