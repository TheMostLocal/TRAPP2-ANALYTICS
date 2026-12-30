# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_macro_calendar.py
#  z315 - the year-ahead calendar (pipeline/macro_calendar.py) against trimmed copies of the real pages read 2026-12-26
#  (tests/fixtures/macro_calendar): the hand-read config says exactly what the Fed's and the BEA's pages say; the NYSE
#  list is the exchange calendar the pipelines compute; a page that is down or changed keeps the last good dates; the
#  year turns on January 1.   Run: python tests/test_macro_calendar.py
# ============================================================
import copy
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import macro_calendar as mc  # noqa: E402
import ontime  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "macro_calendar"
FOMC = (FX / "fomccalendars_2026-12-26.html").read_text(encoding="utf-8")
SEP = (FX / "fomcprojtabl20261209.html").read_text(encoding="utf-8")
BEA = (FX / "bea_release_dates.json").read_text()
CFG = json.loads((ROOT / "config" / "macro_calendar.json").read_text())
SEP_URL = mc.FED + "fomcprojtabl20261209.htm"
PAGES = {mc.FOMC_URL: FOMC, SEP_URL: SEP, mc.BEA_URL: BEA}
NOW = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)


def pages(**swap):
    def get(url):
        v = swap.get({mc.FOMC_URL: "fomc", SEP_URL: "sep", mc.BEA_URL: "bea"}.get(url, "x"), PAGES.get(url))
        if v is None or isinstance(v, Exception):
            raise v or OSError("404 " + url)
        return v
    return get


def m27(doc):
    return [m for m in doc["fed"]["meetings"] if m["date"] >= "2027"]


def test_config_is_what_the_agencies_publish():
    d = mc.build(get=pages(), now=NOW)
    assert m27(d) == CFG["fed"]["meetings"]                       # hand-read = machine-read, every date and flag
    assert d["fed"]["projections"] == CFG["fed"]["projections"]   # all 5 rows x 6 columns x 5 horizons, and the dots
    assert d["releases"] == CFG["releases"] and d["notes"] == []
    assert all(d["sources"][k]["ok"] for k in ("fomc", "sep", "bea"))
    assert d["sources"]["fomc"]["updated"] == "2026-12-09" and d["sources"]["bls"]["byHand"] and "ok" not in d["sources"]["bls"]


def test_2027_fed_meetings():
    ms = [m for m in CFG["fed"]["meetings"] if m["date"][:4] == "2027"]
    assert len(ms) == 8 and [m["date"][5:] for m in ms if m["sep"]] == ["03-17", "06-09", "09-15", "11-17"]
    assert [m["date"] for m in ms if m.get("decision") is False] == ["2027-10-27"]
    for m in ms:                                                   # two days, Tuesday-Wednesday
        a, b = date.fromisoformat(m["start"]), date.fromisoformat(m["date"])
        assert (a.weekday(), (b - a).days) == (1, 1), m


def test_dots_give_the_medians():
    p = CFG["fed"]["projections"]
    for i, y in enumerate(p["years"]):
        v = sorted(l for l, n in p["dots"][y] for _ in range(n))
        assert len(v) == (17 if y in ("2028", "2029") else 18)     # one official gave no 2028-29 numbers
        mid = (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2
        assert abs(mid - p["rows"]["fedFunds"]["median"][i]) <= 0.0501, (y, mid)


def test_holidays_are_the_exchange_calendar_the_pipelines_use():
    got = [h["date"] for h in CFG["holidays"]]
    d, want = date(2027, 1, 1), []
    while d.year == 2027:
        if d.weekday() < 5 and not ontime.trading_day(d):
            want.append(d.isoformat())
        d += timedelta(days=1)
    assert got == want and len(got) == 10
    assert CFG["earlyCloses"] == [{"date": "2027-11-26", "time": "13:00", "name": "Day after Thanksgiving"}]


def test_releases_are_complete_and_on_working_days():
    hol = {h["date"] for h in CFG["holidays"]} - {"2027-03-26"}     # Good Friday isn't a federal holiday
    n = {}
    for r in CFG["releases"]:
        if r["date"] >= "2027":
            n[r["kind"]] = n.get(r["kind"], 0) + 1
        d = date.fromisoformat(r["date"])
        assert d.weekday() < 5 and r["date"] not in hol and r["country"] == "US" and r["time"] in ("08:30", "10:00"), r
    assert n == {"jobs": 12, "cpi": 12, "ppi": 12, "jolts": 12, "eci": 4, "pce": 12, "gdp": 12}
    jan = {r["kind"]: r["date"] for r in CFG["releases"] if "2027" <= r["date"] < "2027-02"}
    assert jan == {"jolts": "2027-01-05", "jobs": "2027-01-08", "cpi": "2027-01-13", "ppi": "2027-01-14", "pce": "2027-01-28",
                   "gdp": "2027-01-28", "eci": "2027-01-29"}
    dec = {r["kind"]: r["date"] for r in CFG["releases"] if r["date"] < "2027"}        # z348: the rest of this year (bls.gov, bea.gov)
    assert dec == {"jolts": "2026-12-01", "jobs": "2026-12-04", "cpi": "2026-12-10", "ppi": "2026-12-15", "gdp": "2026-12-23", "pce": "2026-12-23"}


def test_a_page_down_keeps_the_last_good_dates_and_says_so():
    first = mc.build(get=pages(), now=NOW)
    d = mc.build(get=pages(fomc=OSError("HTTP 503"), bea=OSError("HTTP 500")), prev=first, now=NOW + timedelta(days=1))
    assert m27(d) == m27(first) and d["fed"]["projections"] == first["fed"]["projections"] and d["releases"] == first["releases"]
    s = d["sources"]
    assert s["fomc"]["ok"] is False and "503" in s["fomc"]["error"] and s["fomc"]["readAt"] == "2026-12-26"
    assert s["bea"]["ok"] is False and s["sep"]["ok"] is False
    d = mc.build(get=pages(sep="<html>moved</html>"), prev=first, now=NOW)       # the page answers, the table is gone
    assert d["fed"]["projections"]["rows"] == first["fed"]["projections"]["rows"] and d["sources"]["sep"]["ok"] is False
    d = mc.build(get=pages(fomc="<html>maintenance</html>"), now=NOW)            # nothing on file yet: the config
    assert m27(d) == CFG["fed"]["meetings"] and d["sources"]["fomc"]["ok"] is False


def test_the_bea_moves_a_release():
    b = json.loads(BEA)
    k = "Gross Domestic Product"
    b[k]["release_dates"] = [x.replace("2027-01-28", "2027-02-03") for x in b[k]["release_dates"]]
    d = mc.build(get=pages(bea=json.dumps(b)), now=NOW)
    g = [r for r in d["releases"] if r["kind"] == "gdp" and r["period"].startswith("Q4 2026, first")]
    assert g[0]["date"] == "2027-02-03" and any("gdp" in n for n in d["notes"])
    b[k]["release_dates"] = b[k]["release_dates"][:-1]                            # one fewer: no guess about which
    d = mc.build(get=pages(bea=json.dumps(b)), now=NOW)
    assert [r for r in d["releases"] if r["kind"] == "gdp"] == [r for r in CFG["releases"] if r["kind"] == "gdp"]
    assert d["sources"]["bea"]["ok"] is False


def test_new_projections_replace_the_old_and_remember_them():
    page = FOMC.replace("fomcprojtabl20261209", "fomcprojtabl20270317")
    get = lambda u: {mc.FOMC_URL: page, mc.FED + "fomcprojtabl20270317.htm": SEP, mc.BEA_URL: BEA}[u]      # noqa: E731
    p = mc.build(get=get, now=datetime(2027, 3, 18, 14, tzinfo=timezone.utc))["fed"]["projections"]
    assert p["meeting"] == "2027-03-17" and p["prevMeeting"] == "2026-12-09" and p["released"].endswith("-04:00")
    d = mc.build(get=lambda u: (_ for _ in ()).throw(OSError("down")), now=NOW, prev={"fed": {"projections": p}})
    assert d["fed"]["projections"]["meeting"] == "2027-03-17"                     # a config that lags never wins


def test_the_year_turns_on_january_1_new_york():
    d = mc.build(get=pages(), now=datetime(2027, 1, 1, 2, tzinfo=timezone.utc))     # 9 PM ET on Dec 31
    assert d["fed"]["meetings"][0]["date"] == "2026-01-28"
    d = mc.build(get=pages(), now=datetime(2027, 1, 1, 15, tzinfo=timezone.utc))
    assert d["fed"]["meetings"][0]["date"] == "2027-01-27" and d["fed"]["meetings"][-1]["date"] == "2028-01-26"


def test_a_part_of_a_year_is_not_a_mismatch():
    d = mc.build(get=pages(), now=NOW)                                            # one GDP and one PCE date of 2026 listed, the BEA has the year's
    b = json.loads(BEA)
    b["Gross Domestic Product"]["release_dates"] += ["2026-03-26T12:30:00Z", "2026-12-23T13:30:00Z"]
    rel, moved, short = mc.apply_bea(CFG["releases"], b, date(2026, 12, 29))
    assert not moved and not [x for x in short if x.startswith("gdp 2026")], (moved, short)
    assert d["releases"][0]["date"] == "2026-12-01"


def test_writes_only_on_a_change_or_daily():
    a = mc.build(get=pages(), now=NOW)
    assert not mc.due(mc.build(get=pages(), prev=a, now=NOW + timedelta(hours=9)), a, NOW + timedelta(hours=9))
    assert mc.due(mc.build(get=pages(), prev=a, now=NOW + timedelta(days=1)), a, NOW + timedelta(days=1))
    b = copy.deepcopy(a)
    b["releases"][0]["date"] = "2027-01-06"
    assert mc.due(b, a, NOW + timedelta(days=1)) and mc.due(a, None, NOW)


if __name__ == "__main__":
    os.environ["MACROCAL_OFFLINE"] = "1"
    ok = bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try:
                f()
                ok += 1
            except Exception as e:  # noqa: BLE001
                bad += 1
                print("FAIL", n, type(e).__name__, e)
    print(f"{ok} passed, {bad} failed")
    sys.exit(1 if bad else 0)
