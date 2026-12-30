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


# ---------------------------------------------------------------- z354: a new index member's season; the currency of the EPS
def _q(*eps, day="2026-11-04", est=True):
    return [{"date": f"20{25 + (k + 3) // 4}-{2 + 3 * ((k + 3) % 4):02d}-10", "epsActual": e, "epsEstimate": e if est else None} for k, e in enumerate(eps[:-1])] + [
        {"date": day, "epsActual": eps[-1], "epsEstimate": eps[-1] if est else None}]


def test_a_member_never_read_goes_first():
    now = datetime.now(timezone.utc)
    ago = lambda d: (now - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")        # noqa: E731
    # the calendar wrote LSCC's file this morning: a next date, no report - it was "fresh" for a week
    lscc = {"ticker": "LSCC", "history": [], "next": {"date": "2027-02-08"}, "finnhubAt": ago(0), "updatedAt": ago(0)}
    assert fe.never_read(lscc) and not fe.never_read(dict(lscc, yahooAt=ago(9))) and not fe.never_read(None)
    assert not fe.never_read(dict(lscc, yahooTriedAt=ago(1))) and fe.never_read(dict(lscc, yahooTriedAt=ago(3)))      # an empty read waits two days
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "LSCC.json"
        fe.write(p, lscc)
        assert fe.due(p, date.today(), finnhub=True)
        fe.write(p, dict(lscc, yahooAt=ago(0)))
        assert not fe.due(p, date.today(), finnhub=True)


def test_eps_currency():
    """The four quarters, the ADR's trailing EPS and the price as they stood on 2026-12-30."""
    import earnings_common as ec
    fx = {"CNY": 0.14986717, "BRL": 0.17604518, "CAD": 0.69522692, "DKK": 0.14262019, "KRW": 0.0007511625, "TWD": 0.03026634, "JPY": 0.00614277, "MXN": 0.05025855, "EUR": 1.17}
    c = lambda s, fin, ttm, price: ec.eps_ccy([{"epsActual": s / 4}] * 4, fin, ttm, price, fx.get(fin))      # noqa: E731
    for name, s, fin, ttm, price in (("PDD", 67.57, "CNY", 9.07, 88.15), ("BABA", 24.33, "CNY", 6.73, 81.68), ("NTES", 54.64, "CNY", 7.26, 110.09), ("LI", -4.06, "CNY", -0.65, 12.09),
                                     ("NVO", 24.64, "DKK", 3.96, 40.31), ("KB", 16366.0, "KRW", 11.85, 107.89), ("PAGS", 8.52, "BRL", 1.48, 7.71), ("GGB", 2.36, "BRL", 0.26, 4.49),
                                     ("BMA", 9088.88, "ARS", 6.17, 58.75), ("AKO-B", 1911.0, "CLP", 1.9, 27.72), ("ENB", 2.98, "CAD", 2.07, 49.64), ("BWMX", 34.14, "MXN", 2.02, 13.68)):
        assert c(s, fin, ttm, price) == fin, name
    for name, s, fin, ttm, price in (("TSM", 15.54, "TWD", 15.43, 342.59), ("TM", 21.93, "JPY", 21.93, 219.86), ("ITUB", 0.86, "BRL", 0.81, 6.93), ("VALE", 1.43, "BRL", 0.16, 9.64),
                                     ("BSBR", 0.74, "BRL", 0.31, 4.79), ("ASML", 33.89, "EUR", 40.64, 1375.28), ("FTS", 2.61, "CAD", 2.54, 59.23), ("PKX", 8.87, "KRW", 2.72, 52.4),
                                     ("AAPL", 8.9, "USD", 8.98, 343.4), ("JKS", -5.33, "CNY", -7.83, 7.28)):
        assert c(s, fin, ttm, price) is None, name
    assert ec.eps_ccy([{"epsActual": 21.04}], "CNY", 9.07, 88.15, 0.15) is None and ec.eps_ccy([], "CNY", None, None) is None      # one quarter tells nothing
    with tempfile.TemporaryDirectory() as tmp:
        keep, fe.TICK = fe.TICK, Path(tmp)
        try:
            fe.write(fe.TICK / "PDD.json", {"ticker": "PDD", "history": _q(18.0, 9.51, 19.33, 21.04)})
            fe.write(fe.TICK / "TSM.json", {"ticker": "TSM", "history": _q(3.0, 3.5, 4.4, 4.6), "ccy": "TWD"})
            fe.write(fe.TICK / "7203.T.json", {"ticker": "7203.T", "history": _q(80, 90, 100, 95), "ccy": "JPY"})
            rows = {"PDD": {"financialCurrency": "CNY", "eps": 9.07, "price": 88.15}, "TSM": {"financialCurrency": "TWD", "eps": 15.43, "price": 342.59, "currency": "USD"},
                    "7203.T": {"currency": "JPY", "financialCurrency": "JPY", "eps": 380, "price": 2900}}
            assert fe.tag_currency(["PDD", "TSM", "7203.T", "GONE"], rows, fx) == 1
            got = {t: fe.read(fe.TICK / f"{t}.json").get("ccy") for t in ("PDD", "TSM", "7203.T")}
            assert got == {"PDD": "CNY", "TSM": None, "7203.T": "JPY"}                       # a wrong tag comes off; a yen listing is not asked
        finally:
            fe.TICK = keep


def test_the_whole_run():
    """z359: main() itself, from the calendar to the currency tags. On its first run (12-30 0912 ET) z354's last step got a
    company's calendar rows instead of the books' and stopped the step after the reading was done; the tests called the
    functions one by one."""
    names = ("OUT", "TICK", "PAUSE", "NEW_MAX", "book_rows", "fx_usd", "finnhub_calendar", "refresh_next", "fetch_one", "today_ny")
    keep, asked = {k: getattr(fe, k) for k in names}, []
    with tempfile.TemporaryDirectory() as tmp:
        try:
            fe.OUT, fe.TICK, fe.PAUSE, fe.NEW_MAX = Path(tmp), Path(tmp) / "tickers", 0, 5
            fe.TICK.mkdir()
            fe.today_ny = lambda: date(2026, 12, 30)
            fe.write(fe.OUT / "universe.json", {"indices": {"QQQ": {"members": [{"ticker": "PDD"}, {"ticker": "AAPL"}, {"ticker": "NEWB"}]}}})
            fe.write(fe.TICK / "PDD.json", {"ticker": "PDD", "yahooAt": fe.now_iso(), "updatedAt": fe.now_iso(), "history": _q(18.0, 9.51, 19.33, 21.04), "next": None})
            fe.book_rows = lambda: {"PDD": {"financialCurrency": "CNY", "eps": 9.07, "price": 88.15, "currency": "USD"}, "AAPL": {"financialCurrency": "USD", "eps": 8.98, "price": 343.4}}
            fe.fx_usd = lambda path=None: {"CNY": 0.14986717}
            fe.finnhub_calendar = lambda a, b: {"AAPL": [{"symbol": "AAPL", "date": "2027-01-28", "hour": "amc", "epsEstimate": 2.96, "year": 2027, "quarter": 1}]}
            fe.refresh_next = lambda *a, **k: None
            fe.fetch_one = lambda t: asked.append(t) or {"ticker": t, "history": _q(1.0, 1.1, 1.2, 1.3), "next": None, "updatedAt": fe.now_iso()}
            assert fe.main() == 0
            doc = {t: fe.read(fe.TICK / f"{t}.json") for t in ("PDD", "AAPL", "NEWB")}
            assert doc["PDD"]["ccy"] == "CNY" and "ccy" not in doc["AAPL"] and "ccy" not in doc["NEWB"]
            assert asked[0] in ("AAPL", "NEWB") and "NEWB" in asked and "PDD" not in asked      # never read first; PDD was read today
            assert doc["AAPL"]["next"]["date"] == "2027-01-28" and len(doc["NEWB"]["history"]) == 4
        finally:
            for k, v in keep.items():
                setattr(fe, k, v)


def test_the_season_counts_and_weighs():
    """Reported without an estimate is reported; not read yet is not 'not reported'; PDD's yuan weigh as dollars."""
    q = bs.season_quarter(date(2026, 12, 30))
    uni = {"indices": {"QQQ": {"name": "Nasdaq-100", "source": "test", "members": [
        {"ticker": t, "sector": "Technology", "weight": w} for t, w in (("NVDA", 0.6), ("PDD", 0.1), ("L", 0.1), ("LSCC", 0.1), ("LATE", 0.1))]}}}
    docs = {"NVDA": {"yahooAt": "x", "history": [{"date": "2026-11-17", "epsActual": 2.68, "epsEstimate": 2.5252}]},
            "PDD": {"yahooAt": "x", "ccy": "CNY", "history": [{"date": "2026-11-19", "epsActual": 21.04, "epsEstimate": 19.213}]},
            "L": {"yahooAt": "x", "history": [{"date": "2026-11-02", "epsActual": 2.1, "epsEstimate": None}]},
            "LSCC": {"finnhubAt": "x", "history": [], "next": {"date": "2027-02-08", "epsEstimate": 0.86}},
            "LATE": {"yahooAt": "x", "history": [{"date": "2026-08-01", "epsActual": 1.0, "epsEstimate": 1.0}]}}
    keep = {k: getattr(bs, k) for k in ("OUT", "TICK", "closes", "book_prices", "fx_usd", "today_ny")}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            bs.OUT, bs.TICK = Path(tmp), Path(tmp) / "tickers"
            bs.TICK.mkdir()
            bs.write(bs.OUT / "universe.json", uni)
            for t, d in docs.items():
                bs.write(bs.TICK / f"{t}.json", dict(d, ticker=t))
            bs.today_ny = lambda: date(2026, 12, 30)
            bs.fx_usd = lambda path=None: {"CNY": 0.15}
            bs.closes = lambda s, start: {"^NDX": [("2026-09-30", 25000.0), ("2026-12-29", 27000.0)]}
            bs.book_prices = lambda get=None: ({"NVDA": (140.0, None), "PDD": (88.0, None), "L": (100.0, None), "LSCC": (60.0, None), "LATE": (50.0, None)}, [])
            assert bs.main() == 0
            ix = bs.read(bs.OUT / "season.json")["indices"]["QQQ"]
            cal = bs.read(bs.OUT / "calendar.json")["tickers"]
        finally:
            for k, v in keep.items():
                setattr(bs, k, v)
    tot = ix["total"]
    assert (q["label"], tot["members"], tot["reported"], tot["unread"], tot["pctReported"], tot["pctBeat"]) == ("3Q26", 5, 3, 1, 0.75, 1.0)
    n, p = 0.6 / 140, 0.1 / 88 * 0.15                                                          # weight / price, in dollars
    assert abs(tot["surprise"] - ((2.68 - 2.5252) * n + (21.04 - 19.213) * p) / (2.5252 * n + 19.213 * p)) < 1e-6
    eps = 27000.0 * (2.68 * n + 21.04 * p) / 0.7
    assert abs(ix["blendedEps"] - eps) < 1e-2 and [t for t, _ in ix["epsTop"]] == ["NVDA", "PDD"]
    assert [r.get("ccy") for r in ix["results"]] == ["CNY", None] and cal["PDD"]["c"] == "CNY" and "c" not in cal["NVDA"]
    old = {"weightCoverage": 0.95, "weightsAsOf": "2026-12-29T14:00:00Z", "blendedEps": 420.0, "epsTop": [["MU", 0.2]], "total": {}, "groups": {}, "sectors": {}}
    part = dict(ix, weightCoverage=0.1)
    assert bs.guard_weights(part, old, ["TRAPP2"], "2026-12-30T14:00:00Z") == "kept" and part["epsTop"] == [["MU", 0.2]] and part["blendedEps"] == 420.0


# z364 (SR-233): a surprise is measured on the estimate its row holds - WFC's Oct 13 report kept Yahoo's +0.8 % (on Yahoo's
# own estimate) beside Finnhub's estimate of 1.8724 and actual of 1.87, a miss.
WFC_YAHOO = {"date": "2026-10-13", "time": "BMO", "epsEstimate": 1.855, "epsActual": 1.87, "surprisePct": 0.8}
WFC_FINNHUB = [{"date": "2026-10-13", "hour": "bmo", "epsEstimate": 1.8724, "epsActual": 1.87, "revenueEstimate": 22533622230.0,
                "revenueActual": 21870000000.0, "year": 2026, "quarter": 3}]


def test_z364_finnhub_on_a_yahoo_row_takes_its_own_surprise():
    doc = fe.apply_finnhub({"ticker": "WFC", "history": [dict(WFC_YAHOO)], "next": None}, WFC_FINNHUB, "2026-12-30")
    h = doc["history"][-1]
    assert (h["epsEstimate"], h["epsActual"], h["source"]) == (1.8724, 1.87, "finnhub")
    assert h["surprisePct"] == -0.13                                    # was +0.8 beside a miss


def test_z364_a_stored_row_is_repaired_and_yahoo_rows_are_left_alone():
    with tempfile.TemporaryDirectory() as tmp:
        keep, fe.TICK = fe.TICK, Path(tmp)
        try:
            fe.write(fe.TICK / "WFC.json", {"ticker": "WFC", "history": [
                {"date": "2026-07-14", "epsEstimate": 1.72, "epsActual": 2.0, "surprisePct": 16.38},          # Yahoo's own: kept
                dict(WFC_YAHOO, epsEstimate=1.8724, source="finnhub")]})                                    # the file of Dec 30
            fe.write(fe.TICK / "AAA.json", {"ticker": "AAA", "history": [{"date": "2026-10-20", "epsEstimate": 1.0, "epsActual": 1.1, "surprisePct": 10.0, "source": "finnhub"}]})
            assert fe.repair_surprises() == 1
            h = fe.read(fe.TICK / "WFC.json")["history"]
            assert h[0]["surprisePct"] == 16.38 and h[1]["surprisePct"] == -0.13
            assert fe.repair_surprises() == 0                                 # once is enough
            # what the bot reads: calendar.json's average surprise of the last 8 - now from the repaired rows
            keep_b, bs.TICK = bs.TICK, fe.TICK
            try:
                out_dir = Path(tmp) / "out"
                out_dir.mkdir()
                keep_o, bs.OUT = bs.OUT, out_dir
                try:
                    bs.write_calendar()
                    cal = bs.read(out_dir / "calendar.json")["tickers"]["WFC"]
                    assert cal["avgSurprise"] == round((16.38 - 0.13) / 2, 2) and cal["beatRate"] == 0.5
                finally:
                    bs.OUT = keep_o
            finally:
                bs.TICK = keep_b
        finally:
            fe.TICK = keep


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
