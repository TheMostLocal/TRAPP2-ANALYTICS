# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_spx_long.py
#  z235 - the long S&P history (pipeline/spx_long.py): Yahoo rows cleaned without inventing anything (0 open -> null,
#  high = low = close -> hl false), the checks (first real range, Saturdays, gaps, range errors, closes vs TRAPP2-1),
#  and the Wednesday-low to Friday-high scan on a synthetic history - each basis checked against a brute-force count.
#  Offline, < 2 s.   Run: python tests/test_spx_long.py   (or python -m pytest tests/test_spx_long.py -q)
# ============================================================
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import spx_long as sl  # noqa: E402


def synth(a="1946-01-07", b="1975-12-31", seed=11):
    """Mon-Fri sessions (plus Saturdays before 1952), closes a random walk; real highs/lows from 1962 only, the
    open 0 until 1970 - the shape Yahoo's ^GSPC has."""
    rnd, d, v, raw = random.Random(seed), date.fromisoformat(a), 15.0, []
    while d <= date.fromisoformat(b):
        if d.weekday() < 5 or (d.weekday() == 5 and d.year < 1952):
            v *= 1 + rnd.gauss(0.0003, 0.012)
            if d.year >= 1962:
                h, lo = v * (1 + abs(rnd.gauss(0, 0.006))), v * (1 - abs(rnd.gauss(0, 0.006)))
                o = 0.0 if d.year < 1970 else min(max(v * (1 + rnd.gauss(0, 0.003)), lo), h)
            else:
                o = h = lo = v
            raw.append((d.isoformat(), o, h, lo, v, 0.0 if d.year < 1950 else 1e6))
        d += timedelta(days=1)
    return raw


def brute(rows, basis, th):
    """Independent count: walk the calendar Monday by Monday."""
    idx = {r[0]: i for i, r in enumerate(rows)}
    n = 0
    d = date.fromisoformat(rows[0][0])
    d -= timedelta(days=d.weekday())
    end = date.fromisoformat(rows[-1][0])
    while d <= end:
        days = [d + timedelta(days=k) for k in range(7)]
        ses = [idx[x.isoformat()] for x in days if x.isoformat() in idx]
        if basis == "last2":
            if len(ses) >= 3 and rows[ses[-1]][4] / rows[ses[-3]][4] - 1 >= th:
                n += 1
        else:
            wed, fri = days[2].isoformat(), days[4].isoformat()
            if wed in idx and fri in idx and idx[fri] == ses[-1]:
                w, f = rows[idx[wed]], rows[idx[fri]]
                if basis == "intraday":
                    if w[6] and f[6] and f[2] / w[3] - 1 >= th:
                        n += 1
                elif f[4] / w[4] - 1 >= th:
                    n += 1
        d += timedelta(days=7)
    return n


def test_clean():
    rows = sl.clean([("1950-01-03", 0.0, 16.66, 16.66, 16.66, 1260000.0),
                     ("1962-01-02", 0.0, 71.96, 70.71, 70.96, 3120000.0),
                     ("1962-01-02", 0.0, 71.96, 70.71, 70.96, 3120000.0),
                     ("1962-01-03", None, None, None, 0.0, None),
                     ("1990-01-02", 353.4, 359.69, 351.98, 359.69, 162070000.0)])
    assert [r[0] for r in rows] == ["1950-01-03", "1962-01-02", "1990-01-02"]
    assert rows[0][1] is None and rows[0][6] is False and rows[0][2] == rows[0][3] == rows[0][4]
    assert rows[1][1] is None and rows[1][6] is True and rows[1][3] < rows[1][4] < rows[1][2]
    assert rows[2][1] == 353.4 and rows[2][6] is True and rows[2][5] == 162070000


def test_z354_a_session_on_file_stays_on_file():
    """The refresh of 2026-12-26 lost Jan 13-19, 1928: Yahoo's 'max' is the last 99 years."""
    old = [["1928-01-20", 17.48, 17.48, 17.48, 17.48, None, False], ["2026-12-18", 1.0, 2.0, 1.0, 1.5, 5, True]]
    new = [["1928-01-23", 17.64, 17.64, 17.64, 17.64, None, False], ["2026-12-18", 1.0, 2.0, 1.0, 1.6, 5, True], ["2026-12-24", 1.0, 2.0, 1.0, 1.7, 5, True]]
    rows, kept = sl.keep(new, sl.LOST_1226 + old)
    assert kept == ["1928-01-13", "1928-01-16", "1928-01-17", "1928-01-18", "1928-01-19", "1928-01-20"]
    assert [r[0] for r in rows] == kept + ["1928-01-23", "2026-12-18", "2026-12-24"] and rows[-2][4] == 1.6        # the new pull's own rows win
    again, kept = sl.keep(new, sl.LOST_1226 + rows)
    assert again == rows and len(kept) == 6                  # the next Saturday: once each
    rows, kept = sl.keep(new, [["2026-12-28", 1, 1, 1, 1, None, False], ["1927-12-30", 17.66, 17.66, 17.66, 17.66, None, False]])
    assert kept == [] and len(rows) == 3                    # nothing past the pull's last session, nothing before the first S&P session


def test_checks():
    rows = sl.clean(synth())
    t21 = {r[0]: r[4] for r in rows if r[0] >= "1970-01-01"}
    t21["1970-06-01"] *= 1.01                    # one close off by 1 %
    t21["1975-07-05"] = 90.0                      # a Saturday the long file lacks
    ck = sl.checks(rows, t21)
    assert ck["firstIntraday"] == "1962-01-01", ck["firstIntraday"]     # synth has no holidays
    assert ck["closeOnlyAfterFirstIntraday"] == 0
    assert ck["openMissingAfterFirstIntraday"]["last"] < "1970-01-01"
    assert ck["saturdays"]["last"] < "1952-01-01" and ck["saturdays"]["count"] > 200
    assert ck["rangeErrors"]["count"] == 0
    assert ck["openEqualsPrevClose"]["lastYearOverHalf"] is None      # synth opens are 0 (null) or near the close
    v = ck["vsTrapp2_1"]
    assert v["status"] == "differs" and v["differ"] == 1 and v["differences"][0]["date"] == "1970-06-01"
    assert v["onlyInTrapp2_1"] == ["1975-07-05"]
    gap = sl.clean([("1933-03-03", 0, 0, 0, 5.8, 0), ("1933-03-15", 0, 0, 0, 6.8, 0)])
    assert sl.checks(gap)["gaps6plus"] == [{"after": "1933-03-03", "next": "1933-03-15", "days": 12}]
    assert sl.checks(gap)["vsTrapp2_1"]["status"] == "unread"


def test_scan_matches_brute_force():
    rows = sl.clean(synth())
    for th in (0.02, 0.03, 0.04):
        for b in ("intraday", "close", "last2"):
            ev, n, base = sl.scan(rows, b, th)
            assert len(ev) == brute(rows, b, th), (b, th, len(ev), brute(rows, b, th))
            assert n == len(base) and n > 0
            for e in ev:
                assert e["movePct"] >= th * 100 - 1e-9
    ev, _, _ = sl.scan(rows, "intraday", 0.02)
    assert ev and min(e["weekEnd"] for e in ev) >= "1962-01-01"      # no intraday basis before real ranges
    ev, _, _ = sl.scan(rows, "close", 0.0)
    assert all(e["weekEnd"] >= "1952-01-01" for e in ev)             # a week ending Saturday has no Friday close basis
    ev, _, _ = sl.scan(rows, "last2", 0.0)
    assert any(date.fromisoformat(e["weekEnd"]).weekday() == 5 for e in ev)


def test_forward_returns():
    rows = sl.clean([((date(1980, 1, 7) + timedelta(days=k)).isoformat(), 0, 0, 0, 100.0 + k, 0) for k in range(400)])
    f = sl.fwd(rows, 0)
    assert f == {"1m": 21.0, "3m": 63.0, "12m": 252.0}
    assert sl.fwd(rows, len(rows) - 10)["1m"] is None
    s = sl.summarize([{"1m": 1.0, "3m": -2.0, "12m": None}, {"1m": 3.0, "3m": 2.0, "12m": None}])
    assert s["1m"] == {"n": 2, "medianPct": 2.0, "meanPct": 2.0, "positiveShare": 1.0} and s["12m"] == {"n": 0}


def test_report_shape():
    rows = sl.clean(synth())
    rep = sl.rally_report(rows, 0.03)
    for b in ("intraday", "close", "last2"):
        r = rep["bases"][b]
        assert r["events"] == len(r["list"]) == sum(r["byDecade"].values())
        assert set(r["after"]) == {"1m", "3m", "12m"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all ok")
