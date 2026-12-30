# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_web.py
#  z197 - the Business Web build (pipeline/web_build.py) and the SEC facts queue (pipeline/fetch_sec.py).
#  z199 - ownership from the filings: filing_edges (corporate 5 %+ stakes in, institutions' client money out, curated
#         edges confirmed, one ticker per CIK), sec_owners, nodes' own / sic / formerNames.
#  z288 - who buys from whom, named in the 10-Ks: name_index (exact names only, never guessed), customer_edges, the build.
#  z289 - where the revenue comes from: geo_key, geo_of, nodes' geo / geoOf / segN / prodN.
#  z290 - the books' ETFs in the web (funds_view, etf_of, holds_of) and data/web/context.json for the bot (web_context).
#  Offline: python -m pytest tests/test_web.py -q
# ============================================================
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
os.environ["WEB_OFFLINE"] = "1"

import web_build as wb  # noqa: E402
import fetch_sec as fs  # noqa: E402

TODAY = date(2026, 11, 19)


def E(i, typ, a, b, **kw):
    return dict({"id": i, "type": typ, "from": a, "to": b}, **kw)


# ---- edges, flows, loops --------------------------------------------------------------------------------------------
def test_flow_directions():
    assert wb.flow(E("1", "owns", "GOOGL", "ANT")) == ("GOOGL", "ANT")
    assert wb.flow(E("2", "owns", "OPENAI", "AMD", instrument="warrant")) == ("AMD", "OPENAI")   # equity handed to the holder
    assert wb.flow(E("3", "commits", "ANT", "GOOGL")) == ("ANT", "GOOGL")
    assert wb.flow(E("4", "supplies", "CRWV", "MSFT")) == ("MSFT", "CRWV")                     # the customer pays the supplier
    assert wb.flow(E("5", "underwrites", "MS", "ANT")) == ("ANT", "MS")                        # the issuer pays the fees


def test_two_cycle_found_once():
    edges = [E("a", "owns", "GOOGL", "ANT"), E("b", "commits", "ANT", "GOOGL")]
    loops = wb.find_loops(edges)
    assert len(loops) == 1
    assert loops[0]["path"][0] == loops[0]["path"][-1]
    assert sorted(loops[0]["edges"]) == ["a", "b"]


def test_parallel_edges_are_separate_loops_not_duplicates():
    # owns AND funds back to the same buyer: two distinct money paths, each listed once
    edges = [E("a", "owns", "GOOGL", "ANT"), E("f", "funds", "GOOGL", "ANT"), E("b", "commits", "ANT", "GOOGL")]
    loops = wb.find_loops(edges)
    assert len(loops) == 2
    assert len({tuple(sorted(L["edges"])) for L in loops}) == 2


def test_four_cycle_and_length_cap():
    edges = [E("1", "commits", "ANT", "MSFT"), E("2", "owns", "MSFT", "OPENAI"), E("3", "owns", "NVDA", "OPENAI"),
             E("4", "commits", "OPENAI", "NVDA"), E("5", "owns", "NVDA", "ANT"), E("6", "commits", "OPENAI", "MSFT")]
    loops = wb.find_loops(edges, max_len=4)
    paths = [tuple(L["path"]) for L in loops]
    assert any(len(p) == 5 for p in paths)                     # A -> B -> C -> D -> A
    assert all(len(p) <= 5 for p in paths)
    assert not wb.find_loops(edges, max_len=2) or all(len(L["path"]) == 3 for L in wb.find_loops(edges, max_len=2))


def test_no_loop_without_return_flow():
    assert wb.find_loops([E("a", "owns", "GOOGL", "ANT"), E("b", "commits", "ANT", "AMZN")]) == []


# ---- circularity ----------------------------------------------------------------------------------------------------
def test_circularity_counts_commitments_once_per_pair():
    edges = [E("a", "owns", "GOOGL", "ANT", amountUSD=20e9), E("f", "funds", "GOOGL", "ANT", amountUSD=20e9),
             E("b", "commits", "ANT", "GOOGL", amountUSD=200e9, gw=5)]
    facts = {"GOOGL": {"rev": 400e9}}
    c = wb.circularity(edges, wb.find_loops(edges), facts)["GOOGL"]
    assert c["investedUSD"] == 40e9
    assert c["committedBackUSD"] == 200e9                      # not 400 (z197 dry-run double count)
    assert c["committedBackGW"] == 5
    assert c["committedBackToRevenue"] == 0.5
    assert len(c["fundedBuyers"]) == 1 and c["fundedBuyers"][0]["how"] == "funds + owns"


def test_circularity_warrant_to_customer():
    edges = [E("w", "owns", "OPENAI", "AMD", instrument="warrant", pct=10), E("c", "commits", "OPENAI", "AMD", gw=6)]
    c = wb.circularity(edges, wb.find_loops(edges), {})
    assert "AMD" in c and c["AMD"]["committedBackGW"] == 6
    assert c["AMD"]["fundedBuyers"][0]["how"].startswith("warrant")
    assert "OPENAI" not in c                                   # the holder doesn't fund the issuer


def test_circularity_ratio_blank_without_current_revenue():
    edges = [E("a", "owns", "MSFT", "OPENAI"), E("b", "commits", "OPENAI", "MSFT", amountUSD=250e9)]
    c = wb.circularity(edges, wb.find_loops(edges), {"MSFT": {"cash": 1}})["MSFT"]
    assert c["committedBackUSD"] == 250e9 and c["committedBackToRevenue"] is None and c["revenueUSD"] is None


# ---- SEC facts -------------------------------------------------------------------------------------------------------
def test_facts_record_drops_stale_line_items_individually():
    doc = {"ticker": "MSFT", "facts": {
        "revenue": {"annual": [{"end": "2010-06-30", "val": 62.5e9}]},                       # pre-z187 'Revenues' series
        "cash": {"latest": {"end": "2026-09-30", "val": 30e9}, "annual": [{"end": "2026-06-30", "val": 28e9}]}}}
    r = wb.facts_record(doc, TODAY)
    assert "rev" not in r and r["cash"] == 30e9
    assert r["staleKeys"] == ["rev"] and r["stale"] is True and r["v"] == 1 and r["fy"] == "2026-09-30"


def test_facts_record_prefers_ttm():
    doc = {"factsV": 2, "facts": {"revenue": {"ttm": {"end": "2026-09-30", "val": 450e9},
                                              "annual": [{"end": "2025-12-31", "val": 402.8e9}]}}}
    r = wb.facts_record(doc, TODAY)
    assert r["rev"] == 450e9 and r["v"] == 2 and "stale" not in r


def test_sec_facts_reads_a_directory():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "NVDA.json").write_text(json.dumps({"ticker": "NVDA", "facts": {"revenue": {"annual": [{"end": "2026-01-25", "val": 215.9e9}]}}}))
        Path(d, "index.json").write_text("{}")
        Path(d, "BAD.json").write_text("{not json")
        f = wb.sec_facts(d, TODAY)
    assert list(f) == ["NVDA"] and f["NVDA"]["rev"] == 215.9e9


def test_isetf_string_false_is_not_a_fund():
    b = wb.books_from({"TRAPP2": [{"ticker": "NVDA", "isetf": "false"}, {"ticker": "SPY", "isetf": "true"}],
                       "TRAPP2-1": [{"ticker": "NVDA", "isetf": "true"}, {"ticker": "TLT", "isetf": True}]})
    assert b["NVDA"]["isEtf"] is False and b["NVDA"]["book"] == "TRAPP2"   # first book wins
    assert b["SPY"]["isEtf"] is True and b["TLT"]["isEtf"] is True


# ---- IPO calendar ---------------------------------------------------------------------------------------------------
def test_ipo_events_window_and_order():
    cfg = {"ipos": {"ANT": {"name": "Anthropic", "events": [
        {"date": "2027-02-03", "kind": "lock-up", "major": True}, {"date": "2026-11-29", "kind": "quiet-period"},
        {"date": "2026-11-01", "kind": "old"}, {"date": "2028-06-01", "kind": "too far"}, {"rule": "Q3 results", "kind": "lock-up"}]}}}
    ev = wb.ipo_events(cfg, TODAY)
    kinds = [e["kind"] for e in ev]
    assert kinds[:2] == ["quiet-period", "lock-up"] and "old" not in kinds and "too far" not in kinds
    assert ev[0]["daysAway"] == 10 and ev[-1]["daysAway"] is None and ev[-1]["ticker"] == "ANT"


# ---- chains + the shipped configs -----------------------------------------------------------------------------------
def test_chain_index_and_shipped_configs():
    chains = json.loads((ROOT / "config" / "supply_chains.json").read_text())["chains"]
    ids = [c["id"] for c in chains]
    assert len(ids) == len(set(ids)) and len(chains) >= 40
    assert sum(1 for c in chains if c.get("level") == "subsector") >= 16
    for c in chains:
        for key, _ in wb.STAGES:
            for m in c.get(key) or []:
                assert (m.get("ticker") or m.get("name")) and m.get("confidence") in ("filing", "disclosed", "reported", "inferred"), (c["id"], m)
    idx = wb.chain_index(chains)
    assert "NVDA" in idx and any(r[1] == "mid" or r[1] == "down" for r in idx["NVDA"])
    rel = json.loads((ROOT / "config" / "web_relationships.json").read_text())
    src = rel["sources"]
    seen = set()
    for e in rel["edges"]:
        assert e["id"] not in seen
        seen.add(e["id"])
        assert e["type"] in rel["types"], e
        assert e.get("confidence") in ("filing", "disclosed", "reported", "inferred"), e
        for ev in e.get("events") or []:
            assert not ev.get("src") or ev["src"] in src, (e["id"], ev.get("src"))
    ipo = json.loads((ROOT / "config" / "ipo_watch.json").read_text())
    for t, v in ipo["ipos"].items():
        for ev in v.get("events") or []:
            assert ev.get("date") or ev.get("rule"), (t, ev)


def test_build_offline_end_to_end():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "GOOGL.json").write_text(json.dumps({"ticker": "GOOGL", "factsV": 2, "facts": {"revenue": {"ttm": {"end": "2026-09-30", "val": 450e9}}}}))
        books = wb.books_from({"TRAPP2": [{"ticker": "GOOGL", "name": "Alphabet", "isetf": "false", "marketcap": "3.5e12"},
                                          {"ticker": "SPY", "isetf": "true"}]})
        out = wb.build(TODAY, books, d, {"indices": {"SPY": {"members": [{"ticker": "GOOGL", "weight": 0.04}]}}}, None)
    n = out["nodes"]["nodes"]
    assert n["GOOGL"]["kind"] == "public" and n["SPY"]["kind"] == "fund" and n["GOOGL"]["idx"]["SPY"] == 4.0
    assert n["GOOGL"]["facts"]["rev"] == 450e9
    assert n["GOOGL"]["circularity"]["committedBackUSD"] and n["GOOGL"]["circularity"]["loops"] >= 1
    assert n["ANT"]["kind"] in ("public", "outside the books", "private") or n["ANT"]["name"]
    assert out["money"]["loops"] and out["stats"]["moneyEdges"] == len(out["money"]["edges"])
    assert all(len(json.dumps(out[k], separators=(",", ":"), default=str)) < 2_000_000 for k in ("money", "chains", "ipo"))


# ---- fetch_sec facts queue ------------------------------------------------------------------------------------------
def test_facts_queue_web_names_first_then_oldest_and_failures_rotate():
    old = {"AAA": {"factsAt": "2026-11-01T00:00:00Z"},                 # v1, old
           "MSFT": {"factsAt": "2026-11-05T00:00:00Z"},                # v1, web name
           "SPY": {},                                                  # never read (an ETF that 404s)
           "ZZZ": {"factsV": fs.FACTS_VERSION, "factsAt": "2026-10-01T00:00:00Z"},    # already current - after every older doc
           "NEW": {"factsV": fs.FACTS_VERSION, "factsAt": "2026-11-18T00:00:00Z", "factsErr": "HTTPError: 404"}}
    q = sorted(fs.facts_queue(list(old), old, {"MSFT"}, 1))
    assert q == ["MSFT"]
    q3 = fs.facts_queue(list(old), old, {"MSFT"}, 3)
    assert q3 == {"MSFT", "SPY", "AAA"}
    q4 = fs.facts_queue(list(old), old, set(), 4)
    assert "ZZZ" in q4 and "NEW" not in q4                    # a stamped failure waits its turn


def test_facts_from_money_structure_items():
    """z198: RPO, purchase obligations and equity stakes come through as instants with a 'latest', a year of trend."""
    def pt(end, val, form="10-Q"):
        return {"end": end, "val": val, "form": form, "filed": end, "fy": int(end[:4]), "fp": "Q3"}
    us = {"RevenueRemainingPerformanceObligation": {"units": {"USD": [pt(f"20{y}-{m:02d}-30", 100e9 + y * 1e9 + m) for y in range(20, 27) for m in (3, 6, 9)]
                                                               + [pt("2025-12-31", 400e9, "10-K")]}},
          "EquitySecuritiesWithoutReadilyDeterminableFairValueAmount": {"units": {"USD": [pt("2026-09-30", 37e9), pt("2025-12-31", 20e9, "10-K")]}},
          "PurchaseObligation": {"units": {"USD": [pt("2026-09-30", 50e9)]}}}
    f = fs.facts_from({"facts": {"us-gaap": us}})
    assert f["rpo"]["latest"]["end"] == "2026-09-30" and len(f["rpo"]["quarterly"]) == 4 and len(f["rpo"]["annual"]) <= 4
    assert f["equityPrivate"]["latest"]["val"] == 37e9 and f["purchaseObligations"]["latest"]["val"] == 50e9
    assert fs.FACTS_VERSION >= 3 and "rpo" in fs.INSTANT


def test_backlog_view_tracked_commitments_vs_rpo():
    edges = [E("o", "commits", "OPENAI", "ORCL", amountUSD=300e9, gw=4.5), E("m", "commits", "META", "ORCL", amountUSD=20e9),
             E("x", "owns", "NVDA", "OPENAI", amountUSD=30e9)]
    b = wb.backlog_view(edges, {"ORCL": {"rpo": 455e9, "rev": 60e9}})
    assert b["ORCL"]["commitIn"] == 320e9 and b["ORCL"]["shareOfRpo"] == round(320 / 455, 3) and b["ORCL"]["yearsOfRevenue"] == round(320 / 60, 2)
    assert {x["buyer"] for x in b["ORCL"]["from"]} == {"OPENAI", "META"} and "NVDA" not in b
    nb = wb.backlog_view(edges, {})
    assert nb["ORCL"]["shareOfRpo"] is None and nb["ORCL"]["rpo"] is None      # no RPO on file: the $ stand alone


# ---- z199: ownership from the filings (Schedule 13D / 13G) ------------------------------------------------------------
def H(name, pct, cik, kind="13G", typ="CO", **kw):
    return dict({"name": name, "pct": pct, "cik": cik, "kind": kind, "type": typ, "filed": "2026-10-01", "event": "2026-09-30",
                 "acc": f"acc-{name}-{pct}"}, **kw)


BOOKS199 = {"NVDA": {"industry": "Semiconductors"}, "BLK": {"industry": "Asset Management"}, "KKR": {"industry": "Asset Management"},
            "BRK-B": {"industry": "Insurance - Diversified"}, "CRWV": {"industry": "Software - Infrastructure"},
            "GOOG": {"industry": "Internet Content & Information"}, "GOOGL": {"industry": "Internet Content & Information"},
            "XYZ": {"industry": "Specialty Retail"}, "JPM": {"industry": "Banks - Diversified"}}
CIKS199 = {"NVDA": 1045810, "BLK": 1364742, "KKR": 1404912, "BRK-B": 1067983, "CRWV": 1769628, "GOOG": 1652044, "GOOGL": 1652044,
           "XYZ": 777, "JPM": 19617}


def test_pick_by_cik_prefers_curated_then_books():
    m = wb._pick_by_cik({"GOOG": 1, "GOOGL": 1, "BRK-A": 2, "BRK-B": 2, "ZZ": 3}, curated={"GOOGL"}, books={"BRK-B", "GOOG", "GOOGL"})
    assert m == {1: "GOOGL", 2: "BRK-B", 3: "ZZ"}
    assert wb._pick_by_cik({"GOOG": 1, "GOOGL": 1})[1] == "GOOG"                    # nothing to prefer: the first


def test_filing_edges_corporate_kept_institutions_out_curated_confirmed():
    holders = {"CRWV": [H("NVIDIA CORPORATION", 6.6, 1045810),                                   # confirms the curated edge
                        H("BLACKROCK, INC.", 7.0, 1364742, typ="HC", rule="13d-1(b)"),            # client money: out
                        H("KKR GROUP PARTNERSHIP L.P.", 12.0, 1404912, typ="PN", rule="13d-1(d)"),  # a sponsor's pre-IPO stake: in
                        H("VANGUARD GROUP INC", 9.0, 102909, typ="IA"),                           # not a company we list: no edge
                        H("JPMORGAN CHASE & CO", 5.2, 19617, typ="HC/BK")],                       # a bank's client holdings: out
               "GOOG": [H("BERKSHIRE HATHAWAY INC", 5.5, 1067983, typ="HC/CO")],
               "GOOGL": [H("BERKSHIRE HATHAWAY INC", 5.5, 1067983, typ="HC/CO")],                 # same company: one edge
               "XYZ": [H("BLACKROCK, INC.", 10.0, 1364742, kind="13D", typ="HC", purpose="seek board seats"),   # 13D: in
                       H("NVIDIA CORPORATION", 4.1, 1045810)],                                    # below 5 %: no edge
               "NVDA": [H("NVIDIA CORPORATION", 9.0, 1045810)]}                                   # itself (a plan / treasury): no
    curated = [E("c1", "owns", "NVDA", "CRWV", confidence="disclosed", events=[]), E("c2", "owns", "GOOGL", "ANT")]
    new, confirmed = wb.filing_edges(holders, CIKS199, curated, BOOKS199, {"NVDA", "CRWV", "GOOGL", "ANT"})
    got = {(e["from"], e["to"]): e for e in new}
    assert set(got) == {("KKR", "CRWV"), ("BRK-B", "GOOGL"), ("BLK", "XYZ")}, got.keys()
    assert confirmed == 1 and curated[0]["pctFiled"] == 6.6 and curated[0]["events"][-1]["acc"] == "acc-NVIDIA CORPORATION-6.6"
    assert curated[0]["holder"] == "NVIDIA CORPORATION" and curated[0]["confidence"] == "disclosed"     # curated stays curated
    k = got[("KKR", "CRWV")]
    assert k["confidence"] == "filing" and k["pct"] == 12.0 and k["id"] == "F-KKR-CRWV" and k["kind13"] == "13G"
    assert got[("BLK", "XYZ")]["purpose"] == "seek board seats" and got[("BLK", "XYZ")]["holder"] == "BLACKROCK, INC."
    # run twice on the same curated list: the confirmation is not appended again
    wb.filing_edges(holders, CIKS199, curated, BOOKS199, {"NVDA", "CRWV", "GOOGL", "ANT"})
    assert len(curated[0]["events"]) == 1


def test_passive_rule_beats_type_codes():
    assert wb._passive({"rule": "13d-1(b)", "type": "CO"}) is True              # a qualified institution, whatever the code
    assert wb._passive({"rule": "13d-1(d)", "type": "HC"}) is False             # an exempt (pre-IPO) holder holds its own
    assert wb._passive({"type": "IA"}) is True and wb._passive({"type": "PN"}) is False and wb._passive({}) is True


def test_filing_edges_from_the_owners_side_and_latest_wins():
    """The stake read from the owner's own filing list (NVIDIA's doc) makes the edge before CoreWeave's doc is read; when
    both sides are on file the latest filing wins; a curated edge records an exit below 5 % rather than dropping it."""
    stakes = {"NVDA": [dict(H("NVIDIA Corporation", 7.0, None, filed="2025-05-15"), issuerCik=1769628)]}
    new, _ = wb.filing_edges({}, CIKS199, [], BOOKS199, set(), stakes)
    assert [(e["from"], e["to"], e["pct"]) for e in new] == [("NVDA", "CRWV", 7.0)]
    holders = {"CRWV": [H("NVIDIA Corporation", 6.6, 1045810, filed="2026-10-02")]}
    new, _ = wb.filing_edges(holders, CIKS199, [], BOOKS199, set(), stakes)
    assert [(e["from"], e["to"], e["pct"]) for e in new] == [("NVDA", "CRWV", 6.6)]          # one edge, the latest filing
    curated = [E("c1", "owns", "NVDA", "CRWV", events=[])]
    exit_ = {"CRWV": [H("NVIDIA Corporation", 3.9, 1045810, filed="2026-11-14")]}
    new, conf = wb.filing_edges(exit_, CIKS199, curated, BOOKS199, {"NVDA", "CRWV"}, stakes)
    assert new == [] and conf == 1 and curated[0]["pctFiled"] == 3.9


def test_filing_edges_feed_loops():
    """A filed stake closes a loop with a curated commitment back - the circular-financing check sees filed ownership."""
    holders = {"CRWV": [H("NVIDIA CORPORATION", 6.6, 1045810)]}
    edges = [E("k", "commits", "CRWV", "NVDA", amountUSD=6.3e9)]
    new, _ = wb.filing_edges(holders, CIKS199, edges, BOOKS199, set())
    loops = wb.find_loops(edges + new)
    assert len(loops) == 1 and set(loops[0]["edges"]) == {"k", "F-NVDA-CRWV"}


def test_sec_owners_reads_holders_profiles_and_ciks():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "CRWV.json").write_text(json.dumps({"ticker": "CRWV", "cik": 1769628, "holders": [H("NVIDIA CORPORATION", 6.6, 1045810)],
                                                    "profile": {"sic": "7374", "sicDescription": "Services-Computer Processing"}}))
        Path(d, "NOCIK.json").write_text(json.dumps({"ticker": "NOCIK", "cik": "n/a"}))
        Path(d, "index.json").write_text("{}")
        Path(d, "BAD.json").write_text("{not json")
        Path(d, "NVDA.json").write_text(json.dumps({"ticker": "NVDA", "cik": 1045810,
                                                    "stakes": [dict(H("NVIDIA Corporation", 6.6, None), issuerCik=1769628, issuer="CoreWeave, Inc.")]}))
        Path(d, "cusips.json").write_text(json.dumps({"byCusip": {"21873S108": "CRWV"}}))
        so = wb.sec_owners(d, TODAY)
    holders, stakes, profiles, ciks = so["holders"], so["stakes"], so["profiles"], so["ciks"]
    assert list(holders) == ["CRWV"] and profiles["CRWV"]["sic"] == "7374" and ciks == {"CRWV": 1769628, "NVDA": 1045810}
    assert stakes["NVDA"][0]["issuerCik"] == 1769628
    assert wb.sec_owners("/no/such/dir") == {"holders": {}, "stakes": {}, "f13": {}, "profiles": {}, "ciks": {}, "shares": {},
                                             "k10": {}, "secNames": {}, "split": {}}   # z288: + the 10-K's customers, the SEC name; z289: splits


def test_build_carries_filed_ownership_into_nodes_and_money():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "CRWV.json").write_text(json.dumps({"ticker": "CRWV", "cik": 1769628, "profile": {"sic": "7374", "sicDescription": "Services-Computer Processing",
                                                    "formerNames": [{"name": "Atlantic Crypto Corp", "to": "2019-04-01"}]},
                                                    "holders": [H("KKR GROUP PARTNERSHIP L.P.", 12.0, 1404912, typ="PN"), H("VANGUARD GROUP INC", 4.0, 102909, typ="IA")]}))
        Path(d, "KKR.json").write_text(json.dumps({"ticker": "KKR", "cik": 1404912}))
        books = wb.books_from({"TRAPP2": [{"ticker": "CRWV", "name": "CoreWeave", "isetf": "false"},
                                          {"ticker": "KKR", "name": "KKR & Co", "isetf": "false", "industry": "Asset Management"}]})
        out = wb.build(TODAY, books, d, None, None)
    n = out["nodes"]["nodes"]
    assert n["CRWV"]["own"] == {"n5": 1, "sum5": 12.0, "top": ["KKR GROUP PARTNERSHIP L.P.", 12.0]}
    assert n["CRWV"]["sic"] == ["7374", "Services-Computer Processing"] and n["CRWV"]["formerNames"] == ["Atlantic Crypto Corp"]
    assert any(e["id"] == "F-KKR-CRWV" for e in out["money"]["edges"]) and out["stats"]["filingEdges"] == 1
    assert out["stats"]["withHolders"] == 1 and n["KKR"]["money"]["owns"] >= 1


def test_node_own_sums_within_one_class():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "GOOGL.json").write_text(json.dumps({"ticker": "GOOGL", "cik": 1652044, "holders": [
            H("VANGUARD GROUP INC", 7.6, 102909, typ="IA", cusip="02079K305"), H("BLACKROCK, INC.", 6.4, 1364742, typ="HC", cusip="02079K305"),
            H("VANGUARD GROUP INC", 7.1, 102909, typ="IA", cusip="02079K107")]}))
        out = wb.build(TODAY, wb.books_from({"TRAPP2": [{"ticker": "GOOGL", "name": "Alphabet", "isetf": "false"}]}), d, None, None)
    own = out["nodes"]["nodes"]["GOOGL"]["own"]
    assert own["n5"] == 3 and own["sum5"] == 14.0                    # class A's two holders, not 21.1 across both classes


def test_f13_edges_corporate_holdings_mapped_and_attached():
    books = dict(BOOKS199, **{"BRK-B": {"industry": "Insurance - Diversified", "sector": "Financial Services", "name": "Berkshire Hathaway"},
                              "AAPL": {"name": "Apple"}, "TINY": {"name": "Tiny Co"}, "ARM": {"name": "Arm Holdings"},
                              "NVDA": {"industry": "Semiconductors", "name": "NVIDIA"}})
    ciks = dict(CIKS199, AAPL=320193, TINY=5, ARM=1973239)
    cus = {"21873S108": "CRWV", "042068205": "ARM", "037833100": "AAPL", "888888888": "TINY", "02079K305": ["GOOG", "GOOGL"], "N97284108": "NBIS"}
    shares = {"CRWV": 480e6, "AAPL": 15.0e9, "TINY": 1e6, "GOOGL": 12.1e9}
    f13 = {"NVDA": {"period": "2026-09-30", "acc": "a-nv", "holdings": [
               {"cusip": "21873S108", "value": 3.6e9, "shares": 24182460},                  # also a 13G edge: attached
               {"cusip": "042068205", "value": 1.5e8, "shares": 1.1e6},                     # Arm: no share count on file -> no %
               {"cusip": "N97284108", "value": 2e7, "shares": 2e5, "putCall": "CALL"},      # an option: out
               {"cusip": "999999999", "value": 5e6, "shares": 1e5}]},                       # not mapped: out
           "BRK-B": {"period": "2026-09-30", "acc": "a-brk", "holdings": [
               {"cusip": "037833100", "value": 60e9, "shares": 300e6},                      # 2 %: in
               {"cusip": "888888888", "value": 5e6, "shares": 5000},                        # 0.5 %, $5M: a float position - out
               {"cusip": "02079K305", "value": 2e9, "shares": 10e6}]},                      # two classes -> one ticker (GOOGL, curated)
           "BLK": {"period": "2026-09-30", "acc": "a-blk", "holdings": [{"cusip": "037833100", "value": 1e11, "shares": 1e9}]}}   # institution: out
    edges = [E("F-NVDA-CRWV", "owns", "NVDA", "CRWV", pct=6.6, confidence="filing", kind13="13G")]
    new, att = wb.f13_edges(f13, cus, ciks, books, edges, {"GOOGL"}, shares)
    got = {(e["from"], e["to"]): e for e in new}
    assert set(got) == {("NVDA", "ARM"), ("BRK-B", "AAPL"), ("BRK-B", "GOOGL")}, got.keys()
    assert att == 1 and edges[0]["f13"]["valueUSD"] == 3.6e9 and edges[0]["f13"]["pctApprox"] == round(100 * 24182460 / 480e6, 2)
    a = got[("BRK-B", "AAPL")]
    assert a["pct"] == 2.0 and a["pctApprox"] is True and a["kind13"] == "13F" and a["valueUSD"] == 60e9 and a["id"] == "F13-BRK-B-AAPL"
    assert a["label"] == "Berkshire Hathaway: $60.0bn of Apple (13F, 2026-09-30)" and a["events"][0]["acc"] == "a-brk"
    assert got[("NVDA", "ARM")]["pct"] is None and got[("NVDA", "ARM")]["pctApprox"] is False


def test_z348_a_doubtful_cusip_needs_the_name():
    """24823R105 is Denali Therapeutics', given once on a 13G about Duolingo; 110448107 is BTI's own ADS, given by one filer."""
    books = {"NVDA": {"industry": "Semiconductors", "name": "NVIDIA"}, "DUOL": {"name": "Duolingo, Inc."}, "BTI": {"name": "British American Tobacco p.l.c."}}
    f13 = {"NVDA": {"period": "2026-09-30", "acc": "a", "holdings": [{"cusip": "24823R105", "name": "DENALI THERAPEUTICS INC", "value": 1e8, "shares": 1e6},
                                                                    {"cusip": "110448107", "name": "BRITISH AMERN TOB PLC", "value": 1e8, "shares": 1e6}]}}
    new, _ = wb.f13_edges(f13, {}, {}, books, [], doubt={"24823R105": "DUOL", "110448107": "BTI"})
    assert [(e["from"], e["to"]) for e in new] == [("NVDA", "BTI")]
    # a company the books don't carry is shown by its SEC name, not by its ticker
    assert wb._sm.company_display("HUNTINGTON BANCSHARES INC /MD/") == "Huntington Bancshares Inc" and wb._sm.company_display("AT&T INC.") == "AT&T Inc."
    assert wb._sm.company_display("FLEX LTD.") == "Flex Ltd." and wb._sm.company_display("CDW Corp") == "CDW Corp" and wb._sm.company_display("") is None


def test_build_maps_13f_with_the_cusip_file():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "NVDA.json").write_text(json.dumps({"ticker": "NVDA", "cik": 1045810, "f13": {"period": "2026-09-30", "acc": "a", "n": 1, "total": 1.5e8,
                                                    "holdings": [{"cusip": "042068205", "value": 1.5e8, "shares": 1.1e6}]}}))
        Path(d, "ARM.json").write_text(json.dumps({"ticker": "ARM", "cik": 1973239,
                                                   "facts": {"dilutedShares": {"quarterly": [{"end": "2026-09-30", "val": 1.06e9}]}}}))
        Path(d, "cusips.json").write_text(json.dumps({"byCusip": {"042068205": "ARM"}}))
        books = wb.books_from({"TRAPP2": [{"ticker": "NVDA", "name": "NVIDIA", "isetf": "false"}, {"ticker": "ARM", "name": "Arm", "isetf": "false"}]})
        out = wb.build(TODAY, books, d, None, None)
    e = next(x for x in out["money"]["edges"] if x["id"] == "F13-NVDA-ARM")
    assert e["pct"] == round(100 * 1.1e6 / 1.06e9, 2) and out["stats"]["f13Edges"] == 1 and out["stats"]["cusipsMapped"] == 1
    assert out["nodes"]["nodes"]["NVDA"]["f13"] == {"period": "2026-09-30", "n": 1, "total": 1.5e8}


def test_node_own_once_per_company_across_share_classes():
    with tempfile.TemporaryDirectory() as d:
        for t in ("GOOG", "GOOGL"):
            Path(d, f"{t}.json").write_text(json.dumps({"ticker": t, "cik": 1652044, "holders": [H("VANGUARD GROUP INC", 7.6, 102909, typ="IA")]}))
        books = wb.books_from({"TRAPP2": [{"ticker": "GOOG", "name": "Alphabet C", "isetf": "false"}, {"ticker": "GOOGL", "name": "Alphabet A", "isetf": "false"}]})
        out = wb.build(TODAY, books, d, None, None)
    n = out["nodes"]["nodes"]
    assert "own" in n["GOOGL"] and "own" not in n["GOOG"]           # the curated web uses GOOGL


def test_chain_audit_z200_no_dead_tickers_new_subsectors():
    chains = json.loads((ROOT / "config" / "supply_chains.json").read_text())["chains"]
    ids = {c["id"] for c in chains}
    dead = {"PXD", "HES", "LTHM", "X", "CTLT", "WBA", "CNHI", "K", "HAYN", "L3HRS", "SQ", "JNPR", "DISH", "NOVA", "RDFN", "PARA", "IPG",
            "SPLK", "PFPT", "KNBE", "GPS", "AIR.PA", "Rolls-Royce", "WFRBF"}
    left = [(c["id"], m.get("ticker")) for c in chains for k, _ in wb.STAGES for m in c.get(k) or [] if m.get("ticker") in dead]
    assert not left, left
    new = {"aero_engines", "aero_structures", "aero_systems", "aero_aftermarket", "defense_munitions", "nuclear_fuel", "glp1_obesity", "payments_rails"}
    assert new <= ids and sum(1 for c in chains if c.get("level") == "subsector") >= 24
    for c in chains:
        if c.get("level") == "subsector":
            assert c.get("parent") in ids and c.get("citations"), c["id"]
        for k, _ in wb.STAGES:
            for m in c.get(k) or []:
                assert not (m.get("ticker") and " " in m["ticker"]), (c["id"], m)          # a name in the ticker field
    revised = [c for c in chains if c.get("rev")]
    assert len(revised) >= 16 and all(any("z200 audit" in x for x in c.get("citations") or []) for c in revised)   # each says what changed


def test_web_priority_reads_configs():
    p = fs.web_priority(ROOT)
    assert {"NVDA", "GOOGL", "MSFT", "ANT", "AMD"} <= p and "" not in p



# ---- z288: customers named in the 10-Ks -----------------------------------------------------------------------------
def C(name, pct=None, kind="revenue", of="net sales", cue=True, **kw):
    return dict({"name": name, "pct": pct, "atLeast": False, "all": False, "of": of, "kind": kind, "cue": cue,
                 "text": f"Net sales to {name} were {pct}% of consolidated net sales."}, **kw)


BOOKS288 = {"CLX": {"name": "The Clorox Company"}, "WMT": {"name": "Walmart Inc."}, "SWKS": {"name": "Skyworks Solutions, Inc."},
            "AAPL": {"name": "Apple Inc."}, "APLE": {"name": "Apple Hospitality REIT, Inc."}, "NVDA": {"name": "NVIDIA Corporation"},
            "TSM": {"name": "Taiwan Semiconductor Manufacturing Company Limited"}, "ABBV": {"name": "AbbVie Inc."},
            "MCK": {"name": "McKesson Corporation"}, "CAH": {"name": "Cardinal Health, Inc."}, "COR": {"name": "Cencora, Inc."},
            "GOOGL": {"name": "Alphabet Inc."}, "GOOG": {"name": "Alphabet Inc."}, "SPY": {"name": "Walmart Index ETF", "isEtf": True},
            "AAA": {"name": "Twin Holdings Corp"}, "BBB": {"name": "Twin Holdings Inc."},
            "TM": {"name": "Toyota Motor Corporation", "book": "TRAPP2-2"}, "7203.T": {"name": "Toyota Motor Corporation", "book": "TRAPP2-1"}}
K10S = {"CLX": {"acc": "0000021076-26-000020", "filed": "2026-08-10", "period": "2026-06-30", "url": "https://www.sec.gov/x/clx.htm",
                "customers": [C("Walmart Stores, Inc", 27.0)], "profile": "The Clorox Company is a leading multinational manufacturer.",
                "groups": [{"pct": 46.0, "of": "sales", "kind": "revenue", "who": "the Company’s five largest customers", "text": "…"}]},
        "SWKS": {"acc": "0000004127-25-000040", "filed": "2025-11-12", "customers": [C("Apple", 59.0, of="revenue")]},
        "ABBV": {"acc": "0001551152-26-000007", "filed": "2026-02-20",
                 "customers": [C("McKesson Corporation", all=True, **{"with": ["Cardinal Health, Inc", "Cencora, Inc"]}),
                               C("Cardinal Health, Inc", all=True), C("Cencora, Inc", all=True), C("Skyrizi", cue=False, together=10.0)]},
        "NVDA": {"acc": "0001045810-26-000020", "filed": "2026-02-25",
                 "customers": [C("Taiwan Semiconductor Manufacturing Company Limited", 80.0, kind="supplier", of="purchases"),
                               C("Alphabet Inc.", 11.0, of="revenue"), C("Twin Holdings", 12.0, of="revenue"), C("NVIDIA Corp", 5.0)]}}


def test_z288_name_index_exact_names_only():
    profiles = {"WMT": {"formerNames": [{"name": "WAL MART STORES INC"}]}}
    pick = lambda t: "GOOGL" if t == "GOOG" else t                          # noqa: E731 - one ticker per CIK
    idx = wb.name_index(BOOKS288, {"ANT": {"name": "Anthropic"}}, profiles, {"CLX": "CLOROX CO /DE/"},
                        {"TSMC": "TSM", "Samsung": None, "Gone Co": "ZZZZ"}, pick)
    assert idx["walmartstores"] == "WMT" and idx["walmart"] == "WMT" and idx["apple"] == "AAPL" and idx["applehospitalityreit"] == "APLE"
    assert idx["clorox"] == "CLX" and idx["tsmc"] == "TSM" and idx["anthropic"] == "ANT" and idx["alphabet"] == "GOOGL"
    assert idx["twin"] is None                                              # two companies answer to it (Twin Holdings Corp / Inc.): never guessed
    assert idx["toyotamotor"] == "7203.T"                                    # one company, two listings: the default prefer (A-Z)
    idx2 = wb.name_index(BOOKS288, {}, {}, {}, {}, pick, prefer=lambda ts: "TM" if "TM" in ts else sorted(ts)[0])
    assert idx2["toyotamotor"] == "TM" and idx2["twin"] is None
    b3 = {"AA": {"name": "Alcoa Corporation"}, "HWM": {"name": "Howmet Aerospace Inc."}}
    idx3 = wb.name_index(b3, {}, {"HWM": {"formerNames": [{"name": "ALCOA INC"}]}}, {}, {})
    assert idx3["alcoa"] == "AA" and idx3["howmetaerospace"] == "HWM"            # a name today beats another's former name
    assert "samsung" in idx and idx["samsung"] is None and "gone" in idx and idx["gone"] is None      # known, never linked; z354: nor one outside the books
    assert "walmartindexetf" not in idx                                      # funds are no one's customer


def test_z288_customer_edges():
    pick = lambda t: "GOOGL" if t == "GOOG" else t                          # noqa: E731
    idx = wb.name_index(BOOKS288, {}, {"WMT": {"formerNames": [{"name": "WAL MART STORES INC"}]}}, {}, {}, pick)
    curated = [E("R050", "supplies", "SWKS", "AAPL", label="Skyworks RF front-end modules in the iPhone")]
    edges = list(curated)
    new, conf, lists = wb.customer_edges(K10S, idx, BOOKS288, edges, {"CLX": {"rev": 7.1e9}}, pick)
    by = {e["id"]: e for e in new}
    assert sorted(by) == ["K10-ABBV-CAH", "K10-ABBV-COR", "K10-ABBV-MCK", "K10-CLX-WMT", "K10-NVDA-GOOGL", "K10-TSM-NVDA"]
    w = by["K10-CLX-WMT"]
    assert (w["type"], w["from"], w["to"], w["confidence"], w["pctOfRevenue"], w["amountUSD"]) == ("supplies", "CLX", "WMT", "filing", 27.0, 1917000000)
    assert w["label"] == "The Clorox Company sells to Walmart Inc.: 27 % of The Clorox Company's net sales (10-K)"
    assert w["events"][0]["acc"] == "0000021076-26-000020" and w["events"][0]["text"].startswith("10-K (2026-06-30): Net sales to Walmart")
    assert wb.flow(w) == ("WMT", "CLX")                                      # the customer pays the supplier
    assert conf == 1 and len(edges[0]["events"]) == 1 and edges[0]["pctOfRevenue"] == 59.0   # curated SWKS -> AAPL confirmed, not doubled
    assert "pctOfRevenue" not in by["K10-ABBV-MCK"] and "substantially all of AbbVie Inc.'s net sales (with Cardinal Health, Inc, Cencora, Inc)" in by["K10-ABBV-MCK"]["label"]
    t = by["K10-TSM-NVDA"]                                                   # a share of purchases: the supplier -> the filer
    assert (t["from"], t["to"], t["kind10k"], t["pctOf"]) == ("TSM", "NVDA", "supplier", [80.0, "purchases"]) and "amountUSD" not in t
    assert t["label"] == "Taiwan Semiconductor Manufacturing Company Limited supplies NVIDIA Corporation: 80 % of NVIDIA Corporation's purchases (10-K)"
    assert by["K10-NVDA-GOOGL"]["to"] == "GOOGL"                              # GOOG / GOOGL: one ticker
    abbv = {c["name"]: c for c in lists["ABBV"]["customers"]}
    assert abbv["Skyrizi"] == {"name": "Skyrizi", "together": 10.0, "of": "net sales", "kind": "revenue"}       # listed, not linked
    nv = {c["name"]: c.get("t") for c in lists["NVDA"]["customers"]}
    assert nv == {"Alphabet Inc.": "GOOGL", "Twin Holdings": None, "NVIDIA Corp": None}                    # ambiguous; itself
    assert lists["NVDA"]["suppliers"][0]["t"] == "TSM" and lists["TSM"]["supplierOf"] == [{"t": "NVDA", "pct": 80.0, "of": "purchases", "filed": "2026-02-25"}]
    assert lists["WMT"]["customerOf"] == [{"t": "CLX", "pct": 27.0, "of": "net sales", "filed": "2026-08-10"}]
    assert lists["CLX"]["customerGroups"][0]["who"] == "the Company’s five largest customers" and lists["CLX"]["profile10k"].startswith("The Clorox")
    assert lists["CLX"]["k10"] == {"acc": "0000021076-26-000020", "filed": "2026-08-10", "period": "2026-06-30", "url": "https://www.sec.gov/x/clx.htm"}
    again, conf2, _ = wb.customer_edges(K10S, idx, BOOKS288, edges + new, {"CLX": {"rev": 7.1e9}}, pick)
    assert again == [] and conf2 == 7                                         # every pair now linked: confirmations, no duplicates


def test_z354_segment_year_and_floor():
    """A segment's share is no share of the company, an older year is said, a floor is a floor - and none of them makes a dollar figure."""
    books = {"POST": {"name": "Post Holdings, Inc."}, "SYY": {"name": "Sysco Corporation"}, "USFD": {"name": "US Foods Holding Corp."}, "WMT": {"name": "Walmart Inc."},
             "INGM": {"name": "Ingram Micro Holding Corporation"}, "HPQ": {"name": "HP Inc."}}
    k10 = {"POST": {"acc": "a", "filed": "2026-11-20", "period": "2026-09-30", "customers": [
        {"name": "Walmart", "pct": 17.7, "of": "net sales", "kind": "revenue", "cue": True, "yr": 2026, "text": "t"},
        {"name": "Sysco", "pct": None, "together": 40.8, "with": ["US Foods"], "base": "Foodservice segment", "of": "net sales", "kind": "revenue", "cue": True, "yr": 2026, "text": "t"}],
        "groups": [{"pct": 20.0, "each": [20.0, 10.0], "of": "accounts receivable", "kind": "receivables", "who": "Two customers", "yr": 2026, "text": "t"},
                   {"pct": None, "atLeast": True, "min": 10.0, "of": "revenue", "kind": "revenue", "who": "one customer", "yr": 2024, "text": "t"}]},
        "HPQ": {"acc": "b", "filed": "2026-12-10", "period": "2026-10-31", "customers": [
            {"name": "Ingram Micro", "pct": 12.0, "of": "net revenue", "kind": "revenue", "cue": True, "yr": 2025, "text": "t"},
            {"name": "Walmart", "pct": None, "atLeast": True, "min": 25.0, "of": "purchases", "kind": "supplier", "cue": True, "with": ["Target"], "text": "t"}]}}
    idx = wb.name_index(books, {}, {}, {}, {"Walmart": "WMT", "Sysco": "SYY", "Ingram Micro": "INGM"})
    new, _, L = wb.customer_edges(k10, idx, books, [], {"POST": {"rev": 8e9}, "HPQ": {"rev": 55e9}})
    by = {e["id"]: e for e in new}
    assert by["K10-POST-WMT"]["pctOfRevenue"] == 17.7 and by["K10-POST-WMT"]["amountUSD"] == round(0.177 * 8e9)
    s = by["K10-POST-SYY"]
    assert "pctOfRevenue" not in s and "amountUSD" not in s and s["label"].endswith("40.8 % of the net sales of Post Holdings, Inc.'s Foodservice segment together (with US Foods) (10-K)")
    h = by["K10-HPQ-INGM"]                                                   # last year's share: said, never multiplied by this year's revenue
    assert "pctOfRevenue" not in h and "amountUSD" not in h and h["label"].endswith("12 % of HP Inc.'s net revenue (2025) (10-K)") and h["pctOf"] == [12.0, "net revenue (2025)"]
    assert by["K10-WMT-HPQ"]["label"].endswith("more than 25 % of HP Inc.'s purchases (with Target) (10-K)")
    cu = {c["name"]: c for c in L["POST"]["customers"]}
    assert "yr" not in cu["Walmart"] and cu["Sysco"]["base"] == "Foodservice segment" and L["HPQ"]["customers"][0]["yr"] == 2025
    assert L["POST"]["customerGroups"] == [{"pct": 20.0, "who": "Two customers", "each": [20.0, 10.0], "of": "accounts receivable", "kind": "receivables"},
                                           {"pct": None, "who": "one customer", "min": 10.0, "of": "revenue", "kind": "revenue", "atLeast": True, "yr": 2024}]
    assert L["SYY"]["customerOf"] == [{"t": "POST", "together": 40.8, "base": "Foodservice segment", "of": "net sales", "filed": "2026-11-20"}]
    nodes = {t: dict({"kind": "public"}, **{k: L[t][k] for k in ("customers",) if L.get(t, {}).get(k)}) for t in books}
    ctx = wb.web_context(nodes, {}, TODAY)
    assert ctx["POST"]["cust"] == ["Walmart", "WMT", 17.7] and "cust" not in ctx.get("HPQ", {})      # the bot's record: the whole company, this year
    # a fiscal year named for its start is this year's ('fiscal 2025' to January 2026)
    k = {"HPQ": {"acc": "c", "filed": "2026-03-20", "period": "2026-01-31", "customers": [{"name": "Ingram Micro", "pct": 12.0, "of": "net revenue", "kind": "revenue", "cue": True, "yr": 2025, "text": "t"}]}}
    assert wb.customer_edges(k, idx, books, [], {})[2]["HPQ"]["customers"][0].get("yr") is None


def test_z288_build_carries_customers():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "CLX.json").write_text(json.dumps({"ticker": "CLX", "cik": 21076, "secName": "CLOROX CO /DE/", "k10": K10S["CLX"]}))
        Path(d, "WMT.json").write_text(json.dumps({"ticker": "WMT", "cik": 104169, "profile": {"formerNames": [{"name": "WAL MART STORES INC"}]}}))
        books = wb.books_from({"TRAPP2": [{"ticker": "CLX", "name": "The Clorox Company", "isetf": "false"},
                                          {"ticker": "WMT", "name": "Walmart Inc.", "isetf": "false"}]})
        out = wb.build(TODAY, books, d, None, None)
    n = out["nodes"]["nodes"]
    assert n["CLX"]["customers"] == [{"name": "Walmart Stores, Inc", "t": "WMT", "pct": 27.0, "of": "net sales", "kind": "revenue"}]
    assert n["WMT"]["customerOf"][0]["t"] == "CLX" and n["CLX"]["profile10k"].startswith("The Clorox Company")
    assert any(e["id"] == "K10-CLX-WMT" for e in out["money"]["edges"]) and n["WMT"]["money"]["edges"] == ["K10-CLX-WMT"]
    st = out["stats"]
    assert (st["k10Read"], st["k10NamingCustomers"], st["customerNames"], st["customerNamesMapped"], st["customerEdges"]) == (1, 1, 1, 1, 1)
    assert int(out["nodes"]["build"][1:]) >= 288                                  # z289 bumped it
    assert out["about"] == {"c": {"CLX": {"p": "The Clorox Company is a leading multinational manufacturer.", "f": "2026-08-10",
                                          "per": "2026-06-30", "u": "https://www.sec.gov/x/clx.htm"}}}
    with tempfile.TemporaryDirectory() as d:
        assert wb.write_about(out["about"], "2026-12-23T00:00:00Z", d) == 1
        assert json.loads(Path(d, "about", "c.json").read_text())["about"]["CLX"]["f"] == "2026-08-10"
        assert wb.write_about(out["about"], "2026-12-24T00:00:00Z", d) == 0          # unchanged: not rewritten
    assert (wb.shard_of("AAPL"), wb.shard_of("7203.T"), wb.shard_of("^GSPC"), wb.shard_of("")) == ("a", "7", "_", "_")



# ---- z289: revenue by place ------------------------------------------------------------------------------------------
def R(label, share, **kw):
    return dict({"label": label, "value": share * 1e9, "share": share}, **kw)


def test_z289_geo_key_and_geo_of():
    for a, b in (("U.S.", "us"), ("United States", "us"), ("UNITED STATES", "us"), ("United States and Canada (\"US&CAN\")", "us"),
                 ("China", "china"), ("Greater China", "china"), ("China (including Hong Kong)", "china"), ("Taiwan", "taiwan"),
                 ("Japan", "japan"), ("Rest of Asia Pacific", "other"), ("Other countries", "other"), ("EMEA", "europe"),
                 ("Europe, Middle East and Africa (\"EMEA\")", "europe"), ("United Kingdom", "uk"), ("", "other"),
                 ("CN", "china"), ("TW", "taiwan"), ("US", "us"), ("ZZ", "other")):             # the old reader's country codes
        assert wb.geo_key(a) == b, (a, wb.geo_key(a))
    # NVIDIA's FY2026 10-K: the region split (real labels and shares)
    nv = {"region": [R("United States", 69.29), R("Taiwan", 19.61), R("China (including Hong Kong)", 9.11), R("Other", 1.99)],
          "segment": [R("Compute & Networking", 89.6), R("Graphics", 10.4)]}
    assert wb.geo_of(nv) == ({"us": 69.3, "taiwan": 19.6, "china": 9.1, "other": 2.0}, "region")
    # Apple FY2023: geographic segments when there is no region split; Apple FY2026: the region split wins
    ap = {"segment": [R("Americas", 42.41), R("Europe", 24.6), R("Greater China", 18.93), R("Rest of Asia Pacific", 7.73), R("Japan", 6.33)]}
    assert wb.geo_of(ap) == ({"other": 50.1, "europe": 24.6, "china": 18.9, "japan": 6.3}, "segment")
    ap["region"] = [R("Other countries", 47.76), R("U.S.", 35.03), R("China", 17.2)]
    assert wb.geo_of(ap) == ({"other": 47.8, "us": 35.0, "china": 17.2}, "region")
    # business segments are not places; parts and totals left out
    assert wb.geo_of({"segment": [R("Mobility", 50.93), R("Delivery", 37.17), R("Freight", 11.91)]}) == (None, None)
    cat = {"region": [R("Total sales", 100.0, total=True), R("North America", 60.0), R("U.S.", 50.0, **{"in": "North America"}), R("EAME", 40.0)]}
    assert wb.geo_of(cat) == ({"other": 100.0}, "region")
    assert wb.geo_of({}) == (None, None) and wb.geo_of(None) == (None, None)
    pre = {"region": [R("Americas", 60.0), R("US", 50.0), R("CN", 25.0), R("Other", 15.0)]}       # a pre-z289 read: 150 %
    assert wb.geo_of(pre) == (None, None)


def test_z289_build_carries_geo():
    with tempfile.TemporaryDirectory() as d:
        Path(d, "NVDA.json").write_text(json.dumps({"ticker": "NVDA", "cik": 1045810, "periodic": {"form": "10-K", "period": "2026-01-25",
            "split": {"region": [R("United States", 69.29), R("Taiwan", 19.61), R("China (including Hong Kong)", 9.11), R("Other", 1.99)],
                      "segment": [R("Compute & Networking", 89.6), R("Graphics", 10.4)],
                      "product": [R("Data Center", 89.72, parts=2), R("Compute", 75.19, **{"in": "Data Center"}),
                                  R("Networking", 14.53, **{"in": "Data Center"}), R("Gaming", 7.43)]}}}))
        books = wb.books_from({"TRAPP2": [{"ticker": "NVDA", "name": "NVIDIA Corporation", "isetf": "false"}]})
        out = wb.build(TODAY, books, d, None, None)
    n = out["nodes"]["nodes"]["NVDA"]
    assert n["geo"] == {"us": 69.3, "taiwan": 19.6, "china": 9.1, "other": 2.0} and n["geoOf"] == ["10-K", "2026-01-25", "region"]
    assert (n["segN"], n["prodN"]) == (2, 2)                                   # Data Center + Gaming: the parts are inside
    st = out["stats"]
    assert (st["withSplits"], st["withGeo"], st["withChinaRevenue"]) == (1, 1, 1)
    assert out["geo"]["us"] == {"NVDA": [69.3, "10-K", "2026-01-25"]}          # z348: the small file the valuation page reads


# ---- z290: the books' ETFs in the web; the web for the bot -----------------------------------------------------------
def _funds_dir(d):
    """z287's output, the shapes fetch_nport.run writes: held/<letter>.json and index.json."""
    Path(d, "held").mkdir(parents=True)
    Path(d, "held", "n.json").write_text(json.dumps({"asOf": "2026-12-24T12:00:00Z", "build": "z287", "by": {
        "NVDA": {"funds": [["QQQ", 9.1, 38.2e9, 212e6, "2026-09-30"], ["SPY", 7.6, 52.1e9, 288e6, "2026-09-30"],
                           ["SMH", 19.8, 6.0e9, 33e6, "2026-09-30"], ["XLK", 14.2, 11.4e9, 63e6, "2026-08-31"]],
                 "sharesHeld": 596e6, "pctOfCompany": 2.449, "swaps": [["NVDL", 197.0, None, "SWP"]]}}}))
    Path(d, "held", "c.json").write_text(json.dumps({"by": {"CLX": {"funds": [["XLP", 1.2, 0.2e9, 1.4e6, "2026-09-30"]], "sharesHeld": 1.4e6,
                                                                     "pctOfCompany": 1.13}}}))
    Path(d, "index.json").write_text(json.dumps({"asOf": "2026-12-24T12:00:00Z", "funds": {
        "SMH": {"name": "VanEck Semiconductor ETF", "n": 26, "period": "2026-09-30", "filed": "2026-11-25", "netAssets": 30.1e9,
                "mappedPct": 99.6, "derivPct": None, "top": [["NVDA", 19.8, True], ["TSM", 11.0, True], ["AVGO", 8.4, True], ["AMD", 5.1, True],
                                                              ["ASML", 4.9, True], ["QCOM", 4.6, True], ["MU", 4.5, True], ["INTC", 4.4, True],
                                                              ["TXN", 4.3, True], ["LRCX", 4.2, True]]}},
        "none": {"GLD": "commodity pool"}}))


def test_z290_funds_view_etf_and_holds():
    with tempfile.TemporaryDirectory() as d:
        _funds_dir(d)
        held, idx = wb.funds_view(d)
    assert sorted(held) == ["CLX", "NVDA"] and sorted(idx) == ["SMH"]
    assert wb.funds_view(None) == ({}, {}) and wb.funds_view("/no/such/dir") == ({}, {})
    e = wb.etf_of(held["NVDA"])
    assert e == {"n": 4, "pct": 2.449, "usd": 107700000000, "top": [["SMH", 19.8], ["XLK", 14.2], ["QQQ", 9.1]], "swaps": 1}
    assert wb.etf_of({"funds": []}) is None and wb.etf_of(None) is None
    h = wb.holds_of(idx["SMH"])
    assert (h["n"], h["top10"], h["top"][:2], h["period"], h["filed"], h["mappedPct"]) == (26, 71.2, [["NVDA", 19.8], ["TSM", 11.0]], "2026-09-30", "2026-11-25", 99.6)
    assert "derivPct" not in h and wb.holds_of(None) is None


def test_z290_web_context():
    nodes = {"NVDA": {"money": {"edges": ["R1", "R2", "K10-NVDA-GOOGL"]}, "circularity": {"loops": 3, "committedBackToRevenue": 0.42},
                      "own": {"n5": 2, "sum5": 14.1, "top": ["Vanguard", 8.9]}, "chains": [["ai-chips", "mid"], ["neoclouds", "up"]],
                      "customers": [{"name": "Customer A", "pct": 12.0, "kind": "revenue"}, {"name": "Alphabet Inc.", "t": "GOOGL", "pct": 11.0, "kind": "revenue"},
                                    {"name": "TSMC", "t": "TSM", "pct": 80.0, "kind": "supplier"}],
                      "geo": {"us": 69.3, "taiwan": 19.6, "china": 9.1}, "etf": {"n": 4, "pct": 2.449}},
             "WMT": {"customerOf": [{"t": "CLX", "pct": 27.0}, {"t": "CHD", "pct": 23.0}]},
             "ANT": {"kind": "private", "money": {"edges": ["R9"]}}, "XYZ": {}}
    holders = {"NVDA": [{"kind": "13G", "name": "BlackRock", "filed": "2026-12-20", "pct": 7.4},
                        {"kind": "13D", "name": "Old Activist LP", "filed": "2026-01-05", "pct": 5.2}],
               "WMT": [{"kind": "13D", "name": "New Activist LP", "filed": "2026-12-10", "pct": 6.1}]}
    ctx = wb.web_context(nodes, holders, date(2026, 12, 24))
    assert ctx["NVDA"] == {"links": 3, "loops": 3, "backToRev": 0.42, "n5": 2, "sum5": 14.1, "d13": 1, "cust": ["Customer A", None, 12.0],
                           "china": 9.1, "taiwan": 19.6, "etfPct": 2.449, "chains": 2}   # the old 13D isn't fresh; a supplier is no customer
    assert ctx["WMT"] == {"d13": 1, "d13new": ["New Activist LP", "2026-12-10", 6.1], "namedBy": 2}
    assert "ANT" not in ctx and "XYZ" not in ctx                         # private companies and empty rows left out


def test_z290_build_carries_funds_and_context():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as fd:
        Path(d, "NVDA.json").write_text(json.dumps({"ticker": "NVDA", "cik": 1045810, "holders": [
            {"kind": "13D", "name": "New Activist LP", "filed": "2026-12-20", "pct": 6.0, "cusip": "67066G104"}]}))
        _funds_dir(fd)
        books = wb.books_from({"TRAPP2": [{"ticker": "NVDA", "name": "NVIDIA Corporation", "isetf": "false"},
                                          {"ticker": "SMH", "name": "VanEck Semiconductor ETF", "isetf": "true"}]})
        out = wb.build(TODAY, books, d, None, None, funds_dir=fd)
        out0 = wb.build(TODAY, books, d, None, None)                       # no funds_dir: as before z290
    n = out["nodes"]["nodes"]
    assert n["NVDA"]["etf"]["pct"] == 2.449 and n["SMH"]["holds"]["top10"] == 71.2
    assert "etf" not in out0["nodes"]["nodes"]["NVDA"] and "holds" not in out0["nodes"]["nodes"]["SMH"]
    c = out["context"]
    assert c["build"] == out["nodes"]["build"] and c["ctx"]["NVDA"]["etfPct"] == 2.449 and c["ctx"]["NVDA"]["n5"] == 1
    assert c["ctx"]["NVDA"]["d13new"][0] == "New Activist LP" and "no decision reads it" in c["note"]
    st = out["stats"]
    assert (st["etfHeld"], st["fundsRead"], st["contextRows"]) == (1, 1, len(c["ctx"]))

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
