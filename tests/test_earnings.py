# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_earnings.py
#  z316 - the next report date (pipeline/fetch_earnings.py): a later date is accepted, a company-set date is told from a
#  guess, Finnhub never overwrites a date read from Yahoo, a failed read changes nothing. Numbers: Yahoo's and Finnhub's
#  own answers of 2026-12-26.   Run: python tests/test_earnings.py   (offline, < 1 s)
# ============================================================
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import build_earnings_season as bs  # noqa: E402
import fetch_earnings as fe  # noqa: E402

NOW = datetime(2026, 12, 26, 19, 0, tzinfo=timezone.utc)
UNH = {"earningsTimestampStart": 1800019800, "earningsTimestampEnd": 1800019800, "isEarningsDateEstimate": False, "earningsCallTimestampStart": 1800018000}
NFLX = {"earningsTimestampStart": 1800565200, "isEarningsDateEstimate": False, "earningsCallTimestampStart": 1800567900}


def ts(s):
    from zoneinfo import ZoneInfo
    return int(datetime.fromisoformat(s).replace(tzinfo=ZoneInfo("America/New_York")).timestamp())


def hist(times, src=None):
    return [{"date": f"202{4 + i // 4}-{1 + 3 * (i % 4):02d}-15", "time": t, "epsEstimate": 1.0, "epsActual": 1.1, **({"source": src} if src else {})}
            for i, t in enumerate(times)]


def test_company_set_dates():
    assert fe.yahoo_next(UNH, NOW) == {"date": "2027-01-15", "time": "BMO", "status": "confirmed", "call": "2027-01-15T08:00"}
    assert fe.yahoo_next(NFLX, NOW) == {"date": "2027-01-21", "time": "AMC", "status": "confirmed", "call": "2027-01-21T16:45"}
    # reports after the close, the call the next morning (STZ: Jan 6 / Jan 7 at 8)
    stz = {"earningsTimestampStart": ts("2027-01-06T16:00"), "isEarningsDateEstimate": False, "earningsCallTimestampStart": ts("2027-01-07T08:00")}
    assert fe.yahoo_next(stz, NOW)["status"] == "confirmed" and fe.yahoo_next(stz, NOW)["call"] == "2027-01-07T08:00"


def test_a_guess_is_an_estimate():
    aapl = {"earningsTimestampStart": ts("2027-01-28T16:00"), "isEarningsDateEstimate": True, "earningsCallTimestampStart": ts("2026-11-02T17:00")}
    y = fe.yahoo_next(aapl, NOW)
    assert y == {"date": "2027-01-28", "time": "AMC", "status": "estimated"}
    # 'not an estimate' but the only call on file is last quarter's (PGR), or on another day (CAT, GEV): not confirmed
    pgr = {"earningsTimestampStart": ts("2027-01-27T08:30"), "isEarningsDateEstimate": False, "earningsCallTimestampStart": ts("2026-11-03T09:30")}
    cat = {"earningsTimestampStart": ts("2027-02-02T08:30"), "isEarningsDateEstimate": False, "earningsCallTimestampStart": ts("2027-01-28T06:30")}
    assert fe.yahoo_next(pgr, NOW)["status"] == fe.yahoo_next(cat, NOW)["status"] == "estimated"
    assert fe.yahoo_next({"earningsTimestampStart": ts("2026-10-22T08:30")}, NOW) is None and fe.yahoo_next({}, NOW) is None
    assert fe.yahoo_next(None, NOW) is None


def test_finnhub_date_moves_both_ways():
    row = lambda d, h="amc": [{"date": d, "hour": h, "epsEstimate": 2.42, "epsActual": None, "year": 2026, "quarter": 4}]   # noqa: E731
    old = {"ticker": "PEP", "history": hist(["BMO"] * 8), "next": {"date": "2027-02-01", "time": "AMC", "epsEstimate": 2.2, "source": "finnhub"}}
    d = fe.apply_finnhub(old, row("2027-02-10"), "2026-12-26")
    assert d["next"]["date"] == "2027-02-10" and d["next"]["status"] == "estimated"             # later: was refused for good
    assert d["next"]["time"] == "BMO"                                                          # 8 of 8 reports before the open
    assert fe.apply_finnhub(d, row("2027-02-04"), "2026-12-26")["next"]["date"] == "2027-02-04"  # and earlier
    assert fe.apply_finnhub({"ticker": "X", "history": [], "next": None}, row("2027-02-04"), "2026-12-26")["next"]["time"] == "AMC"
    two = row("2027-04-20") + row("2027-01-20")                                                 # the nearest of several
    assert fe.apply_finnhub({"ticker": "X", "history": [], "next": None}, two, "2026-12-26")["next"]["date"] == "2027-01-20"


def test_finnhub_never_overwrites_a_date_read_from_yahoo():
    doc = fe.set_next({"ticker": "UNH", "history": [], "next": {"date": "2027-01-12", "time": "BMO", "epsEstimate": 2.26}}, fe.yahoo_next(UNH, NOW), "2026-12-26T19:00:00Z")
    assert doc["next"]["date"] == "2027-01-15" and doc["next"]["epsEstimate"] == 2.26 and doc["next"]["status"] == "confirmed"
    r = [{"date": "2027-01-25", "hour": "amc", "epsEstimate": 2.4207, "epsActual": None, "revenueEstimate": 1.1e11}]
    n = fe.apply_finnhub(doc, r, "2026-12-26")["next"]
    assert (n["date"], n["time"], n["status"], n["call"]) == ("2027-01-15", "BMO", "confirmed", "2027-01-15T08:00")
    assert n["epsEstimate"] == 2.4207 and n["revenueEstimate"] == 1.1e11
    # once that day has passed, the next quarter's row takes over; with none, there is no next date
    r2 = [{"date": "2027-04-20", "hour": "bmo", "epsEstimate": 6.9, "epsActual": None}]
    assert fe.apply_finnhub(json.loads(json.dumps(doc)), r2, "2027-03-01")["next"]["date"] == "2027-04-20"
    assert fe.apply_finnhub(json.loads(json.dumps(doc)), [], "2027-03-01")["next"] is None
    # another quarter's estimates never ride on this one
    assert fe.set_next({"next": {"date": "2026-10-13", "epsEstimate": 4.18}}, fe.yahoo_next(UNH, NOW), "x")["next"]["epsEstimate"] is None


def test_the_year_change():
    late = datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc)                       # 10 PM Dec 31 in New York
    y = {"earningsTimestampStart": ts("2026-12-31T16:00"), "isEarningsDateEstimate": True}
    assert fe.yahoo_next(y, late)["date"] == "2026-12-31"
    assert fe.yahoo_next(y, late + timedelta(hours=3)) is None                   # 1 AM Jan 1: it has passed


def test_queue_members_first_nearest_first():
    T = date(2026, 12, 26)
    n = lambda d, **k: {"next": dict({"date": d}, **k)}                          # noqa: E731
    docs = {"SMALL": n("2027-01-05"), "JPM": n("2027-01-14"), "AAPL": n("2027-01-28"), "FAR": n("2027-05-01"), "NONE": {"next": None},
            "PAST": n("2026-12-20"), "DONE": n("2027-01-15", status="confirmed", checkedAt="2026-12-24T01:00:00Z"),
            "OLD": n("2027-01-28", status="estimated", checkedAt="2026-12-22T01:00:00Z"),
            "SOON": n("2026-12-30", status="confirmed", checkedAt="2026-12-25T01:00:00Z")}
    assert fe.next_queue(docs, {"JPM", "AAPL", "OLD", "DONE", "SOON"}, T) == ["JPM", "AAPL", "SOON", "OLD", "PAST", "SMALL"]
    assert fe.next_queue(docs, {"JPM", "AAPL"}, T, cap=2) == ["JPM", "AAPL"]


def test_refresh_writes_and_survives_a_dead_source():
    with tempfile.TemporaryDirectory() as tmp:
        keep, fe.TICK, pause, fe.PAUSE = fe.TICK, Path(tmp), fe.PAUSE, 0
        try:
            soon = (date.today() + timedelta(days=20))
            fe.write(fe.TICK / "UNH.json", {"ticker": "UNH", "history": [], "next": {"date": (soon - timedelta(days=3)).isoformat(), "epsEstimate": 2.26}})
            fe.write(fe.TICK / "BAD.json", {"ticker": "BAD", "history": [], "next": {"date": soon.isoformat()}})
            info = {"earningsTimestampStart": ts(f"{soon}T08:30"), "isEarningsDateEstimate": False, "earningsCallTimestampStart": ts(f"{soon}T08:00")}

            def get(t):
                if t == "BAD":
                    raise OSError("429")
                return info
            assert fe.refresh_next(["UNH", "BAD", "MISSING"], {"UNH"}, date.today(), get=get) == 1
            assert fe.read(fe.TICK / "UNH.json")["next"]["date"] == soon.isoformat()
            assert fe.read(fe.TICK / "BAD.json")["next"] == {"date": soon.isoformat()}             # a missing source changes nothing
            fe.tried("BAD")
            assert fe.last_try("UNH") < fe.last_try("BAD") < fe.last_try("MISSING")                # back of the line
        finally:
            fe.TICK, fe.PAUSE = keep, pause


def test_calendar_row_carries_the_status():
    r = bs.next_row({"date": "2027-01-15", "time": "BMO", "epsEstimate": 2.42, "status": "confirmed", "call": "2027-01-15T08:00", "checkedAt": "2026-12-26T19:00:00Z"})
    assert r == {"date": "2027-01-15", "time": "BMO", "est": 2.42, "st": "c", "call": "2027-01-15T08:00", "at": "2026-12-26"}
    assert bs.next_row({"date": "2027-01-28", "time": ""}) == {"date": "2027-01-28", "time": "", "est": None, "st": "e"}   # old files: a guess
    assert bs.next_row({}) is None


# ---------------------------------------------------------------- z321: the surprise needs the books' share prices
def _season(cover, total, tech, eps):
    return {"source": "State Street daily holdings", "weightCoverage": cover, "blendedEps": eps, "weightsAsOf": "2026-12-26T19:56:24Z",
            "total": {"reported": 500, "surprise": total}, "groups": {"Cyclicals": {"surprise": total}}, "sectors": {"Technology": {"surprise": tech, "pctBeat": 0.84}}}


GOOD = dict(_season(0.96097977, 0.036942, 0.0392, 95.1948), weightsAsOf="2026-12-26T02:03:36Z")      # the file of Dec 25, 9:03 PM ET
NOW_S = "2026-12-26T19:56:24Z"


def test_a_lost_book_does_not_change_the_surprise():
    # 12-26, 2:56 PM ET: TRAPP2 and TRAPP2-4 answered 503; the prices left covered 8 % of the index and said 7.3 %
    bad = _season(0.07954333, 0.072621, 0.067, None)
    assert bs.guard_weights(bad, GOOD, ["TRAPP2", "TRAPP2-4"], NOW_S) == "kept"
    assert (bad["total"]["surprise"], bad["sectors"]["Technology"]["surprise"], bad["groups"]["Cyclicals"]["surprise"]) == (0.036942, 0.0392, 0.036942)
    assert (bad["blendedEps"], bad["weightCoverage"], bad["weightsAsOf"]) == (95.1948, 0.96097977, "2026-12-26T02:03:36Z")
    assert bad["source"] == "State Street daily holdings · surprise as of Dec 25"                    # New York's day
    assert bad["total"]["reported"] == 500 and bad["sectors"]["Technology"]["pctBeat"] == 0.84         # this run's own
    # one book short of the usual cover, still over half: the last file's too
    part = _season(0.71, 0.05, 0.05, 90.0)
    assert bs.guard_weights(part, GOOD, ["TRAPP2-4"], NOW_S) == "kept" and part["total"]["surprise"] == 0.036942
    # and the next bad run keeps the same day, not the bad run's
    again = _season(0.0, None, None, None)
    assert bs.guard_weights(again, bad, ["TRAPP2"], "2026-12-28T14:10:00Z") == "kept" and again["source"].endswith("surprise as of Dec 25")


def test_nothing_good_to_keep_leaves_the_surprise_out():
    for old in (None, {}, _season(0.0795, 0.0726, 0.067, None), dict(GOOD, weightsAsOf="2026-12-18T02:00:00Z"), dict(GOOD, weightsAsOf=None)):
        bad = _season(0.07954333, 0.072621, 0.067, None)
        assert bs.guard_weights(bad, old, ["TRAPP2"], NOW_S) == "none", old
        assert bad["total"]["surprise"] is None and bad["sectors"]["Technology"]["surprise"] is None and bad["blendedEps"] is None and bad["weightsAsOf"] is None
        assert bad["source"] == "State Street daily holdings" and bad["total"]["reported"] == 500


def test_a_good_run_stands():
    for missing, old in (([], GOOD), ([], None), (["TRAPP2-1"], GOOD), ([], _season(0.0795, 0.0726, 0.067, None))):
        ok = _season(0.955, 0.04, 0.041, 95.3)
        assert bs.guard_weights(ok, old, missing, NOW_S) == "own"
        assert ok["total"]["surprise"] == 0.04 and ok["blendedEps"] == 95.3 and ok["weightsAsOf"] == NOW_S


def test_book_prices_say_which_book_stayed_unread():
    def get(b):
        if b in ("TRAPP2", "TRAPP2-4"):
            raise OSError("HTTP Error 503: Backend.max_conn reached")
        return [{"ticker": "aapl", "price": 345.67, "marketcap": 5e12}, {"ticker": "7203.T", "price": 2900, "currency": "JPY"}, {"ticker": "BAD", "price": None}]
    assert bs.book_prices(get) == ({"AAPL": (345.67, 5e12)}, ["TRAPP2", "TRAPP2-4"])


def test_read_book_asks_again_after_a_503_but_not_after_a_404():
    import io
    import urllib.error
    import urllib.request
    import earnings_common as ec
    calls, keep = [], urllib.request.urlopen

    def answers(*codes):
        calls.clear()

        def fake(url, timeout=0):
            calls.append(url)
            c = codes[len(calls) - 1]
            if c != 200:
                raise urllib.error.HTTPError(url, c, "Backend.max_conn reached", {}, None)
            return io.BytesIO(b'{"rows": [{"ticker": "AAPL"}]}')
        urllib.request.urlopen = fake
    try:
        answers(503, 503, 200)
        assert ec.read_book("TRAPP2", waits=(0, 0, 0)) == [{"ticker": "AAPL"}] and len(calls) == 3
        for codes, n in (((503,) * 4, 4), ((404,), 1)):
            answers(*codes)
            try:
                ec.read_book("TRAPP2", waits=(0, 0, 0))
                raise AssertionError("should raise")
            except urllib.error.HTTPError:
                assert len(calls) == n
    finally:
        urllib.request.urlopen = keep


if __name__ == "__main__":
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
