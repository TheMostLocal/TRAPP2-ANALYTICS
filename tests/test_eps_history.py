# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_eps_history.py
#  z222 - split-adjusted, point-in-time EPS for the P/E history (pipeline/eps_history.py). An NVDA-shaped company facts
#  fixture with the real figures as filed: the 4:1 split of 2021 and the 10:1 of 2024 found from the restated share
#  counts and EPS, every figure moved onto today's basis, known on the day it was first reported, fiscal Q4 derived,
#  TTM from four quarters or the year; a reverse split; a lone small EPS restatement is not a split; 20-F and non-USD
#  are left out. Offline, < 1 s. Run: python tests/test_eps_history.py
# ============================================================
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import eps_history as eh  # noqa: E402


def f(start, end, val, form, filed):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed}


FY20, FY21, FY22, FY23, FY24, FY25 = (("2019-01-28", "2020-01-26"), ("2020-01-27", "2021-01-31"), ("2021-02-01", "2022-01-30"),
                                      ("2022-01-31", "2023-01-29"), ("2023-01-30", "2024-01-28"), ("2024-01-29", "2025-01-26"))
Q1_24, Q2_24, Q3_24 = ("2023-01-30", "2023-04-30"), ("2023-05-01", "2023-07-30"), ("2023-07-31", "2023-10-29")
Q1_25, Q2_25, Q3_25 = ("2024-01-29", "2024-04-28"), ("2024-04-29", "2024-07-28"), ("2024-07-29", "2024-10-27")

EPS = [
    f(*FY20, 4.52, "10-K", "2020-02-20"), f(*FY20, 4.52, "10-K", "2021-02-26"), f(*FY20, 1.13, "10-K", "2022-03-18"),
    f(*FY21, 6.90, "10-K", "2021-02-26"), f(*FY21, 1.73, "10-K", "2022-03-18"), f(*FY21, 1.73, "10-K", "2023-02-24"),
    f(*FY22, 3.85, "10-K", "2022-03-18"), f(*FY22, 3.85, "10-K", "2023-02-24"), f(*FY22, 3.85, "10-K", "2024-02-21"),
    f(*FY23, 1.74, "10-K", "2023-02-24"), f(*FY23, 1.74, "10-K", "2024-02-21"), f(*FY23, 0.17, "10-K", "2025-02-26"),
    f(*FY24, 11.93, "10-K", "2024-02-21"), f(*FY24, 1.19, "10-K", "2025-02-26"),
    f(*FY25, 2.94, "10-K", "2025-02-26"),
    f(*Q1_24, 0.82, "10-Q", "2023-05-26"), f(*Q1_24, 0.82, "10-Q", "2024-05-29"),
    f(*Q2_24, 2.48, "10-Q", "2023-08-28"), f(*Q2_24, 0.25, "10-Q", "2024-08-28"),
    f(*Q3_24, 3.71, "10-Q", "2023-11-21"), f(*Q3_24, 0.37, "10-Q", "2024-11-20"),
    f(*Q1_25, 5.98, "10-Q", "2024-05-29"), f(*Q1_25, 0.60, "10-Q", "2025-05-28"),
    f(*Q2_25, 0.67, "10-Q", "2024-08-28"), f(*Q3_25, 0.78, "10-Q", "2024-11-20"),
    f("2023-07-31", "2024-01-28", 15.0, "20-F", "2024-03-01"),            # a foreign form: ignored
]
SHARES = [
    f(*FY21, 2510000000, "10-K", "2021-02-26"), f(*FY21, 10040000000, "10-K", "2022-03-18"),
    f(*Q2_24, 2499000000, "10-Q", "2023-08-28"), f(*Q2_24, 24990000000, "10-Q", "2024-08-28"),
]


def cf(eps=EPS, shares=SHARES, eps_unit="USD/shares"):
    return {"facts": {"us-gaap": {
        "EarningsPerShareDiluted": {"units": {eps_unit: eps}},
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": shares}},
    }}}


def test_two_splits_found_and_dated():
    h = eh.eps_history(cf())
    sp = [(s["date"], s["factor"]) for s in h["splits"]]
    assert sp == [("2022-03-18", 4.0), ("2024-08-28", 10.0)], sp
    assert "shares" in h["splits"][0]["evidence"]


def test_years_on_todays_basis_known_when_first_filed():
    h = eh.eps_history(cf())
    fy = {e: (k, v) for e, k, v in h["fy"]}
    assert fy["2020-01-26"] == ("2020-02-20", 0.113)            # 1.13 (post 4:1) / 10
    assert fy["2021-01-31"] == ("2021-02-26", 0.173)            # 1.73 / 10
    assert fy["2022-01-30"] == ("2022-03-18", 0.385)            # 3.85 / 10
    assert fy["2023-01-29"] == ("2023-02-24", 0.17)             # restated after the 10:1 - no change
    assert fy["2024-01-28"] == ("2024-02-21", 1.19) and fy["2025-01-26"] == ("2025-02-26", 2.94)


def test_quarters_and_derived_q4():
    h = eh.eps_history(cf())
    q = {r[0]: r for r in h["q"]}
    assert q["2023-04-30"][2] == 0.082                          # 0.82 last reported pre-split -> / 10
    assert q["2024-01-28"][2] == round(1.19 - (0.082 + 0.25 + 0.37), 4) and q["2024-01-28"][3:] == [1]
    assert q["2025-01-26"][2] == round(2.94 - (0.60 + 0.67 + 0.78), 4)


def test_ttm_rows():
    h = eh.eps_history(cf())
    t = {r[0]: r for r in h["ttm"]}
    assert t["2025-01-26"] == ["2025-01-26", "2025-02-26", 2.94, "fy"]
    r = t["2024-10-27"]
    assert r[3] == "4q" and r[1] == "2024-11-20" and abs(r[2] - round(0.488 + 0.60 + 0.67 + 0.78, 4)) < 1e-9
    assert [x[0] for x in h["ttm"]] == sorted(x[0] for x in h["ttm"])


def test_reverse_split_from_shares():
    eps = [f(*FY24, -2.40, "10-K", "2024-02-21"), f(*FY25, -9.0, "10-K", "2025-02-26"), f(*FY24, -19.2, "10-K", "2025-02-26")]
    shares = [f(*FY24, 800000000, "10-K", "2024-02-21"), f(*FY24, 100000000, "10-K", "2025-02-26")]
    h = eh.eps_history(cf(eps, shares))
    assert [(s["date"], s["factor"]) for s in h["splits"]] == [("2025-02-26", 0.125)]
    fy = {e: v for e, k, v in h["fy"]}
    assert fy["2024-01-28"] == -19.2 and fy["2025-01-26"] == -9.0


def test_small_restatement_is_not_a_split():
    eps = [f(*FY24, 1.00, "10-K", "2024-02-21"), f(*FY24, 0.98, "10-K", "2025-02-26"), f(*FY25, 1.2, "10-K", "2025-02-26")]
    h = eh.eps_history(cf(eps, []))
    assert h["splits"] == [] and {e: v for e, k, v in h["fy"]}["2024-01-28"] == 0.98


def test_lone_eps_only_2_for_1_needs_a_second_period():
    eps = [f(*FY24, 2.00, "10-K", "2024-02-21"), f(*FY24, 1.00, "10-K", "2025-02-26"), f(*FY25, 1.5, "10-K", "2025-02-26")]
    assert eh.eps_history(cf(eps, []))["splits"] == []
    eps += [f(*FY23, 1.60, "10-K", "2024-02-21"), f(*FY23, 0.80, "10-K", "2025-02-26")]
    sp = eh.eps_history(cf(eps, []))["splits"]
    assert [(s["date"], s["factor"]) for s in sp] == [("2025-02-26", 2.0)]


def test_non_usd_and_empty():
    assert eh.eps_history(cf(), unit="TWD") is None
    assert eh.eps_history({"facts": {}}) is None
    assert eh.eps_history(cf(eps_unit="TWD/shares")) is None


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
