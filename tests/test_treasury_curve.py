# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_treasury_curve.py
#  z319 (Claude Duet) - the Treasury's own par yield curve (pipeline/treasury_curve.py): the Atom feed as published (the
#  rows below are the Treasury's December 2026 table, read 12-26), a holiday or half-empty day skipped, a future date
#  refused, the file never loses a day or blanks a value, a revision is kept, the check against FRED's copies finds a
#  difference and nothing else, an unchanged run isn't rewritten, and which months a run reads.
#  Offline, < 1 s. Run: python tests/test_treasury_curve.py
# ============================================================
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import treasury_curve as tc  # noqa: E402

# date -> 1, 1.5, 2, 3, 4, 6 months, 1, 2, 3, 5, 7, 10, 20, 30 years (home.treasury.gov, December 2026)
DEC = {
    "2026-12-21": [4.31, 4.38, 4.45, 4.45, 4.54, 4.65, 4.76, 4.86, 4.86, 4.86, 4.93, 5.02, 5.44, 5.41],
    "2026-12-22": [4.34, 4.41, 4.45, 4.45, 4.55, 4.65, 4.74, 4.85, 4.85, 4.86, 4.92, 5.02, 5.44, 5.41],
    "2026-12-23": [4.35, 4.42, 4.46, 4.46, 4.57, 4.66, 4.75, 4.86, 4.86, 4.87, 4.93, 5.03, 5.45, 5.42],
    "2026-12-24": [4.35, 4.44, 4.48, 4.46, 4.57, 4.66, 4.77, 4.85, 4.85, 4.86, 4.93, 5.04, 5.46, 5.43],
}


def entry(d, row):
    cells = "".join(f'<d:{f} m:type="Edm.Double">{v:.2f}</d:{f}>' if v is not None else f'<d:{f} m:type="Edm.Double" m:null="true" />'
                    for (f, _, _), v in zip(tc.FIELDS, row))
    return (f'<entry><id>x</id><title type="text"/><updated>{d}T20:44:54Z</updated><author><name/></author><content type="application/xml">'
            f'<m:properties><d:Id m:type="Edm.Int32">368</d:Id><d:NEW_DATE m:type="Edm.DateTime">{d}T00:00:00</d:NEW_DATE>{cells}'
            f'<d:BC_30YEARDISPLAY m:type="Edm.Double">5.41</d:BC_30YEARDISPLAY></m:properties></content></entry>')


def feed(days):
    return ('<?xml version="1.0" encoding="utf-8" standalone="yes" ?>\n<feed xml:base="http://data.treasury.gov/Feed.svc/" '
            'xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" '
            'xmlns="http://www.w3.org/2005/Atom"><title type="text">DailyTreasuryYieldCurveRateData</title>'
            + "".join(entry(d, r) for d, r in days.items()) + "</feed>")


def test_the_feed_as_published():
    got = tc.parse_feed(feed(DEC), "2026-12-26")
    assert got == DEC, got
    assert got["2026-12-22"][tc.TENORS.index("2mo")] == 4.45      # not 4.39, the app's halfway point


def test_a_blank_day_a_future_day_and_a_bad_value_are_not_read():
    days = dict(DEC)
    days["2026-12-25"] = [None] * 14                               # a holiday row
    days["2026-12-28"] = DEC["2026-12-24"]                         # after today
    odd = list(DEC["2026-12-23"])
    odd[0] = 435.0                                                 # a slipped decimal
    days["2026-12-23"] = odd
    got = tc.parse_feed(feed(days), "2026-12-26")
    assert sorted(got) == sorted(DEC) and got["2026-12-23"][0] is None and got["2026-12-23"][1] == 4.42


def test_a_web_page_instead_of_the_feed_is_an_error():
    for bad in ("<html><body>Access denied</body></html>", "not xml at all"):
        try:
            tc.parse_feed(bad, "2026-12-26")
        except Exception:
            continue
        raise AssertionError("accepted " + bad)


def test_the_file_never_loses_a_day_or_a_value_and_a_revision_is_kept():
    prev = [[d] + r for d, r in DEC.items()]
    short = {"2026-12-24": [4.35, None, 4.48, 4.46, 4.57, 4.66, 4.77, 4.86, 4.85, 4.86, 4.93, 5.04, 5.46, 5.43]}
    rows, revised = tc.merge(prev, short, "2025-01-01")
    assert [r[0] for r in rows] == sorted(DEC)
    last = rows[-1]
    assert last[1 + tc.TENORS.index("1.5mo")] == 4.44              # a blank doesn't erase
    assert last[1 + tc.TENORS.index("2yr")] == 4.86
    assert revised == [{"date": "2026-12-24", "tenor": "2yr", "was": 4.85, "now": 4.86}]
    assert prev[-1][1 + tc.TENORS.index("2yr")] == 4.85            # the caller's rows are not touched


def test_the_check_with_fred_finds_a_difference_and_nothing_else():
    rows = [[d] + r for d, r in DEC.items()]
    copies = {"DGS10": {"2026-12-21": 5.02, "2026-12-22": 5.02}, "DGS2": {"2026-12-22": 4.85}}
    c = tc.check_fred(rows, copies)
    assert c["points"] == 3 and c["through"] == "2026-12-22" and c["off"] == []
    copies["DGS2"]["2026-12-22"] = 4.58
    assert tc.check_fred(rows, copies)["off"] == [{"date": "2026-12-22", "series": "DGS2", "treasury": 4.85, "fred": 4.58}]
    assert tc.check_fred(rows, {}) is None


def test_build_write_and_an_unchanged_run():
    now = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)
    doc = tc.build(None, DEC, {}, "2026-12-26", now)
    assert doc["latest"] == "2026-12-24" and doc["tenors"][0] == "1mo" and len(doc["tenors"]) == 14
    back = json.loads(tc.dumps(doc))
    assert back == doc
    again = tc.build(back, {"2026-12-24": DEC["2026-12-24"]}, {}, "2026-12-26", now)
    assert tc.same_data(back, again) and len(again["rows"]) == 4
    assert tc.build(None, {}, {}, "2026-12-26", now) is None


def test_which_periods_a_run_reads():
    assert tc.periods_to_read([], "2026-12-26") == ["2025", "2026"]
    full = [[f"2025-01-{2 + k % 20:02d}"] for k in range(300)]
    assert tc.periods_to_read(full, "2026-12-26") == ["202611", "202612"]
    full = [[f"2026-01-{2 + k % 20:02d}"] for k in range(300)]
    assert tc.periods_to_read(full, "2027-01-04") == ["202612", "202701"]
    assert tc.feed_url("2026").endswith("data=daily_treasury_yield_curve&field_tdr_date_value=2026")
    assert tc.feed_url("202612").endswith("&field_tdr_date_value_month=202612")


def main():
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    bad = 0
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except Exception as e:
            bad += 1
            print("FAIL", n, "-", type(e).__name__, e)
    print(f"{len(tests) - bad} passed, {bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
