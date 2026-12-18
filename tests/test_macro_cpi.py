# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_macro_cpi.py
#  z222 - CPI-U (not seasonally adjusted) for today's dollars (pipeline/macro_cpi.py): FRED CSV / API and BLS API
#  parsing ('.' / '-' = not published, M13 skipped), BLS wins a disagreement, the previous file is the floor (a short
#  BLS-only run never shortens the history), the October 2025 hole is filled with the geometric mean and labelled, a
#  two-month hole is log-linear, an unchanged run is detected, and the today's-dollars factor matches the BLS method.
#  Offline, < 1 s. Run: python tests/test_macro_cpi.py
# ============================================================
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import macro_cpi as mc  # noqa: E402

FRED_CSV = """observation_date,CPIAUCNS
2020-11-01,260.229
2020-12-01,260.474
2025-08-01,323.976
2025-09-01,324.800
2025-10-01,.
2025-11-01,324.122
2025-12-01,324.054
"""

BLS_JSON = {
    "status": "REQUEST_SUCCEEDED", "message": [],
    "Results": {"series": [{"seriesID": "CUUR0000SA0", "data": [
        {"year": "2026", "period": "M01", "periodName": "January", "value": "325.252", "footnotes": [{}]},
        {"year": "2025", "period": "M13", "periodName": "Annual", "value": "322.000", "footnotes": [{}]},
        {"year": "2025", "period": "M12", "periodName": "December", "value": "324.054", "footnotes": [{}]},
        {"year": "2025", "period": "M11", "periodName": "November", "value": "324.122", "footnotes": [{}]},
        {"year": "2025", "period": "M10", "periodName": "October", "value": "-", "footnotes": [{"text": "Data unavailable due to the 2025 lapse in appropriations."}]},
        {"year": "2025", "period": "M09", "periodName": "September", "value": "324.800", "footnotes": [{}]},
    ]}]},
}


def test_parse_fred_csv_skips_unpublished():
    f = mc.parse_fred_csv(FRED_CSV)
    assert "2025-10" not in f and f["2025-09"] == 324.8 and f["2020-12"] == 260.474 and len(f) == 6


def test_parse_fred_api():
    f = mc.parse_fred_api(json.dumps({"observations": [{"date": "2025-09-01", "value": "324.800"},
                                                       {"date": "2025-10-01", "value": "."}]}))
    assert f == {"2025-09": 324.8}


def test_parse_bls_skips_annual_and_dash():
    b = mc.parse_bls(json.dumps(BLS_JSON))
    assert b == {"2026-01": 325.252, "2025-12": 324.054, "2025-11": 324.122, "2025-09": 324.8}


def test_parse_bls_failure_raises():
    try:
        mc.parse_bls(json.dumps({"status": "REQUEST_NOT_PROCESSED", "message": ["daily threshold"]}))
    except ValueError as e:
        assert "threshold" in str(e)
    else:
        raise AssertionError("no error")


def test_merge_bls_wins_and_adds_new_month():
    fred = mc.parse_fred_csv(FRED_CSV)
    bls = mc.parse_bls(json.dumps(BLS_JSON))
    bls["2025-12"] = 324.06                                     # a (hypothetical) disagreement
    actual, dis = mc.merge({}, fred, bls)
    assert actual["2026-01"] == 325.252                         # FRED hadn't mirrored January yet
    assert actual["2025-12"] == 324.06 and dis == [{"month": "2025-12", "fred": 324.054, "bls": 324.06, "kept": "bls"}]


def test_october_2025_geometric_mean_labelled():
    doc = mc.build(None, mc.parse_fred_csv(FRED_CSV), mc.parse_bls(json.dumps(BLS_JSON)), {})
    est = {e["month"]: e for e in doc["estimated"]}
    assert "2025-10" in est
    gm = round(math.sqrt(324.8 * 324.122), 3)
    assert est["2025-10"]["value"] == gm and "lapse" in est["2025-10"]["why"]
    m = dict((k, v) for k, v in doc["obs"])
    assert m["2025-10"] == gm
    assert doc["latest"] == {"month": "2026-01", "value": 325.252}   # an estimate is never 'latest'
    # every month 2020-11 .. 2026-01 present (the 2021-2025 months come from the hole fill in this fixture)
    assert len(doc["obs"]) == (2026 - 2020) * 12 + 1 - 10


def test_two_month_hole_log_linear():
    obs, est = mc.fill_gaps({"2000-01": 100.0, "2000-04": 103.0})
    vals = dict((m, v) for m, v in obs)
    r = (103.0 / 100.0) ** (1 / 3)
    assert abs(vals["2000-02"] - round(100 * r, 3)) < 1e-9 and abs(vals["2000-03"] - round(100 * r * r, 3)) < 1e-9
    assert [e["month"] for e in est] == ["2000-02", "2000-03"] and all("Not published" in e["why"] for e in est)


def test_previous_file_is_the_floor():
    first = mc.build(None, mc.parse_fred_csv(FRED_CSV), {}, {})
    # next run: FRED down, BLS only (3 years) -> the 2020 months survive; the old estimate is recomputed, not kept as data
    second = mc.build(first, {}, mc.parse_bls(json.dumps(BLS_JSON)), {})
    m = dict((k, v) for k, v in second["obs"])
    assert m["2020-12"] == 260.474 and second["latest"]["month"] == "2026-01"
    assert [e["month"] for e in second["estimated"] if e["month"] == "2025-10"] == ["2025-10"]


def test_unchanged_run_detected():
    a = mc.build(None, mc.parse_fred_csv(FRED_CSV), mc.parse_bls(json.dumps(BLS_JSON)), {"x": 1})
    b = mc.build(a, mc.parse_fred_csv(FRED_CSV), mc.parse_bls(json.dumps(BLS_JSON)), {"x": 2})
    assert mc.same_data(a, b)


def test_todays_dollars_factor():
    # BLS calculator method: $1.00 in December 2020 = CPI(latest) / CPI(Dec 2020) dollars in the latest month
    doc = mc.build(None, mc.parse_fred_csv(FRED_CSV), {}, {})
    m = dict((k, v) for k, v in doc["obs"])
    f = m[doc["latest"]["month"]] / m["2020-12"]
    assert doc["latest"]["month"] == "2025-12" and abs(f - 324.054 / 260.474) < 1e-12
    assert round(f, 2) == 1.24 and round(1 / f, 2) == 0.8


def test_owner_example_dec2020_to_nov2026():
    # The owner's check (12-18): "$1.00 today has the purchasing power of roughly $0.78 from December 2020 ($1.00 in
    # December 2020 is equivalent to $1.29 today)". Official BLS CPI-U NSA levels: December 2020 = 260.474 (release of
    # 2021-01-13), November 2026 = 336.040 (release of 2026-12-10, the latest published month on 12-18).
    doc = mc.build(None, {"2020-12": 260.474, "2026-11": 336.040}, {}, {})
    m = dict((k, v) for k, v in doc["obs"])
    f = m["2026-11"] / m["2020-12"]
    assert doc["latest"] == {"month": "2026-11", "value": 336.04}
    assert round(f, 2) == 1.29 and round(1 / f, 2) == 0.78


def test_jump_flag():
    obs, _ = mc.fill_gaps({"1918-01": 10.0, "1918-02": 10.7})
    assert mc.jumps(obs) == [{"month": "1918-02", "change": 7.0}]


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
