# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_context_facts.py
#  z223 - the context facts (pipeline/context_facts.py): the S&P 500 calendar-year rank on the real year-end table
#  (Collin's 12-18 example: 44th best of 70 since 1957), the verdict scale, the table's checks against the daily file
#  and Shiller, and the daily facts (drawdown, streak, big day, volatility) on a synthetic history - each checked
#  against a brute-force count. Offline, < 2 s.
#  Run: python tests/test_context_facts.py   (or python -m pytest tests/test_context_facts.py -q)
# ============================================================
import json
import math
import random
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import context_facts as cf  # noqa: E402
import ontime  # noqa: E402

D = date.fromisoformat
REF = cf.load_reference()
SPXM = json.loads((ROOT / "data/warning/series/SPXM.json").read_text())["obs"] \
    if (ROOT / "data/warning/series/SPXM.json").exists() else None


def sessions(a, b):
    out, d = [], D(a)
    while d <= D(b):
        if ontime.trading_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def synth(a="2006-09-29", b="2026-12-17", seed=7):
    """A random walk on NYSE sessions that lands on the real table's close at every year end (a Brownian bridge per
    year), so the table check stays ok and no day carries a jump."""
    rnd = random.Random(seed)
    days = sessions(a, b)
    out, v = {}, 1335.85
    years = sorted({d.year for d in days})
    for y in years:
        yd = [d for d in days if d.year == y]
        z = [rnd.gauss(0.0, 0.011) for _ in yd]
        m = statistics.mean(z)
        target = REF.get(y)
        drift = (math.log(target / v) / len(yd)) if target else 0.0003
        for d, e in zip(yd, z):
            v *= math.exp(drift + (e - m if target else e))
            out[d.isoformat()] = round(v, 2)
        if target:
            out[yd[-1].isoformat()], v = target, target
    return out


def facts(b):
    return {f["kind"]: f for f in b["facts"]}


def checks(b):
    return {c["id"]: c for c in b["checks"]}


# ------------------------------------------------------------------------------------------- the year rank ---
def test_table_shape():
    assert min(REF) == 1956 and max(REF) == 2025 and len(REF) == 70
    assert REF[2025] == 6845.50 and REF[1956] == 46.67 and REF[2008] == 903.25


def test_owner_example_44th_of_70():
    for S, lvl, prov in (("2026-12-18", 7291.3799, True), ("2026-12-17", 7196.6001, False)):
        b = cf.build(D(S), lvl, prov, {}, SPXM)
        f = facts(b)["yearRank"]
        v = f["values"]
        assert (v["rank"], v["of"]) == (44, 70), v
        assert v["verdict"] == "a little worse than an average year"
        assert "44th best of 70 calendar years since 1957" in f["text"]
        rets = [REF[y] / REF[y - 1] - 1 for y in range(1957, 2026)]
        assert abs(v["meanYear"] - statistics.mean(rets) * 100) < 1e-3
        assert abs(v["ytd"] - (lvl / REF[2025] - 1) * 100) < 1e-3
        assert ("provisional" in f["text"]) == prov


def test_rank_brute_force_and_ties():
    rets = {y: REF[y] / REF[y - 1] - 1 for y in range(1957, 2026)}
    for ytd in (-0.40, -0.10, 0.0, 0.05, 0.1231, 0.20, 0.39, rets[1995]):
        b = cf.build(D("2026-06-30"), REF[2025] * (1 + ytd), False, {}, SPXM)
        v = facts(b)["yearRank"]["values"]
        assert v["rank"] == 1 + sum(1 for r in rets.values() if r > ytd)
    b = cf.build(D("2026-06-30"), REF[2025] * 1.45, False, {}, SPXM)
    assert facts(b)["yearRank"]["values"]["verdict"] == "one of the best years"
    b = cf.build(D("2026-06-30"), REF[2025] * 0.55, False, {}, SPXM)
    assert facts(b)["yearRank"]["values"]["rank"] == 70


def test_verdict_scale():
    assert cf.verdict(1, 70)[0] == "one of the best years"
    assert cf.verdict(35, 70)[0] == "about an average year"
    assert cf.verdict(40, 70)[0] == "a little worse than an average year"
    assert cf.verdict(30, 70)[0] == "a little better than an average year"
    assert cf.verdict(70, 70)[0] == "one of the worst years"


def test_daily_year_end_overrides_and_checks():
    daily = synth()
    b = cf.build(D("2026-12-17"), 7196.6001, False, daily, SPXM)
    c = checks(b)
    assert c["context.yearend.daily"]["sev"] == "ok"
    assert "2006-2025" in c["context.yearend.daily"]["title"]
    assert facts(b)["yearRank"]["values"]["rank"] == 44
    bad = dict(daily)
    k = max(x for x in bad if x.startswith("2024-"))
    bad[k] = round(REF[2024] * 1.02, 2)              # the daily file disagrees by 2 %
    b = cf.build(D("2026-12-17"), 7196.6001, False, bad, SPXM)
    assert checks(b)["context.yearend.daily"]["sev"] == "error"
    assert "yearRank" not in facts(b)
    assert checks(b)["context.facts"]["sev"] == "error"


def test_shiller_cross_check_catches_a_bad_table_row():
    if not SPXM:
        return
    ref = dict(REF)
    ref[1970] = REF[1970] * 1.5
    b = cf.build(D("2026-12-17"), 7196.6001, False, {}, SPXM, ref=ref)
    assert checks(b)["context.yearend.shiller"]["sev"] == "error"
    assert "1970" in checks(b)["context.yearend.shiller"]["detail"]
    assert "yearRank" not in facts(b)


def test_missing_year_and_missing_level():
    ref = dict(REF)
    del ref[1980]
    b = cf.build(D("2026-12-17"), 7196.6001, False, {}, None, ref=ref)
    assert "yearRank" not in facts(b)
    assert any("1980" in s["why"] for s in b["skipped"])
    b = cf.build(D("2026-12-17"), None, False, {}, SPXM)
    assert b["facts"] == [] and checks(b)["context.facts"]["sev"] == "error"
    daily = synth()                                  # no card level -> the daily file's own close for the session
    b = cf.build(D("2026-12-17"), None, False, daily, SPXM)
    assert b["level"] == daily["2026-12-17"] and not b["provisional"]


def test_new_year_uses_the_daily_final_close():
    daily = synth(b="2027-01-05")
    b = cf.build(D("2027-01-05"), daily["2027-01-05"], False, daily, SPXM)
    v = facts(b)["yearRank"]["values"]
    last26 = max(k for k in daily if k.startswith("2026-"))
    assert v["priorClose"] == daily[last26] and v["of"] == 71


# ------------------------------------------------------------------------------------------ the daily facts ---
def _pts(daily):
    return sorted((D(k), v) for k, v in daily.items())


def test_drawdown_matches_brute_force():
    daily = synth()
    S = D("2026-12-18")
    hi = max(v for _, v in _pts(daily)[-251:])
    lvl = hi * 0.90
    b = cf.build(S, lvl, True, daily, SPXM)
    f = facts(b)["drawdown"]
    vals = [v for _, v in _pts(daily)] + [lvl]
    dds = [vals[i] / max(vals[i - 251:i + 1]) - 1 for i in range(251, len(vals))]
    share = sum(1 for x in dds[:-1] if x <= dds[-1]) / len(dds[:-1])
    assert abs(f["values"]["fromHigh"] + 10.0) < 1e-6
    assert abs(f["values"]["shareOfDays"] - share * 100) < 0.01
    assert "provisional" in f["text"]
    b = cf.build(S, hi * 0.98, False, daily, SPXM)    # 2 % off the high: not shown
    assert "drawdown" not in facts(b)
    b = cf.build(S, hi * 1.01, False, daily, SPXM)
    assert "52-week high" in facts(b)["drawdown"]["text"]


def test_streak_since_and_holes():
    daily = synth()
    days = sorted(daily)
    base = daily[days[-6]]
    daily[days[-7]] = round(base * 1.01, 2)          # a down day before it, so the run is exactly 5 (+ today = 6)
    for i, k in enumerate(days[-5:], 1):
        daily[k] = round(base * (1 + 0.001 * i), 2)
    S = D("2026-12-18")
    b = cf.build(S, daily[days[-1]] * 1.002, False, daily, SPXM)
    f = facts(b)["streak"]
    assert f["values"]["sessions"] == 6 and f["values"]["direction"] == "up"
    pts = _pts(daily) + [(S, daily[days[-1]] * 1.002)]
    ok = cf._joined(pts)
    runs = cf._runs(pts, ok)
    prev = [r for r in runs[:-1] if r[2] > 0 and r[1] >= 6]
    if prev:
        assert f["values"]["since"] == pts[prev[-1][0]][0].isoformat()
    holed = dict(daily)
    del holed[days[-3]]                              # a missing session inside the run breaks it
    b = cf.build(S, daily[days[-1]] * 1.002, False, holed, SPXM)
    s = facts(b).get("streak")
    assert s is None or s["values"]["sessions"] < 6


def test_big_day_and_volatility():
    daily = synth()
    days = sorted(daily)
    S = D("2026-12-18")
    lvl = daily[days[-1]] * 1.08                     # +8 %: larger than any day in a 1.1 %-sigma walk
    b = cf.build(S, lvl, True, daily, SPXM)
    f = facts(b)["bigDay"]
    assert abs(f["values"]["chg"] - 8.0) < 1e-6
    assert f["values"]["since"] is None and "in the daily history since Sep 2006" in f["text"]
    b = cf.build(S, daily[days[-1]] * 1.0001, False, daily, SPXM)
    assert "bigDay" not in facts(b)
    calm = dict(daily)                               # the last 21 sessions nearly still -> bottom of the range
    v = daily[days[-23]]
    for i, k in enumerate(days[-22:]):
        calm[k] = round(v * (1 + (0.0004 if i % 2 else -0.0004)), 2)
    b = cf.build(S, calm[days[-1]] * 1.0004, False, calm, SPXM)
    f = facts(b)["volatility"]
    assert f["values"]["percentile"] < 5 and "lower than" in f["text"]


def test_every_sentence_carries_its_numbers():
    daily = synth()
    b = cf.build(D("2026-12-18"), 7291.3799, True, daily, SPXM)
    for f in b["facts"]:
        assert f["text"] and f["values"] and f["basis"], f
    json.dumps(b)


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
