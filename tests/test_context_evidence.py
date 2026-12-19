# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_context_evidence.py
#  z232: the bot's trades by market context (pipeline/context_evidence.py). Plain runner: python tests/test_context_evidence.py
# ============================================================
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import context_evidence as ce  # noqa: E402

TESTS = []


def test(f):
    TESTS.append(f)
    return f


def trade(day, ret, move="bull flattener", s2s10=30, corr=0.3, trend="mixed", hy=340, mode="risk-off", quad=4, inst="shares", status="closed"):
    return {"ticker": f"T{day}{ret}", "status": status, "instrument": inst, "entryDate": f"2026-11-{day:02d}", "returnPct": ret,
            "won": ret > 0, "regimeContext": {"curve": {"s2s10": s2s10, "move1m": {"label": move}},
                                               "bondTrend": {"trend": trend, "stockBondCorr60": corr}, "credit": {"hyOas": hy},
                                               "botMode": mode, "quad": quad, "regime": "neutral"}}


@test
def statistics_match_known_values():
    assert abs(ce.t_sf2(2.0, 10) - 0.0734) < 1e-4 and abs(ce.t_sf2(1.5, 30) - 0.1441) < 1e-4
    assert abs(ce.t_quant(0.95, 10) - 1.812) < 1e-3 and abs(ce.t_quant(0.95, 1000) - 1.646) < 1e-3
    q = ce.bh([0.01, 0.04, None, 0.03, 0.5])
    assert q[2] is None and abs(q[0] - 0.04) < 1e-9 and abs(q[1] - 0.16 / 3) < 1e-9 and q[4] == 0.5
    d, ci, p = ce.welch([1, 2, 3, 4, 5], [2, 3, 4, 5, 6, 7])
    assert d == -1.5 and ci[0] < d < ci[1] and 0.1 < p < 0.3


@test
def options_open_trades_and_no_context_are_left_out():
    j = {"trades": [trade(1, 5.0), trade(2, -3.0, inst="option"), trade(3, 2.0, status="open"),
                    {"status": "closed", "returnPct": 1.0, "entryDate": "2026-11-04"}]}
    rows, opts = ce.trades_of(j)
    assert len(rows) == 1 and opts == 1


@test
def buckets_clustered_by_session_and_the_bar():
    # 'bull flattener': 24 trades over 12 sessions, all losing; 'bear flattener': 12 trades over 12 sessions, all winning
    ts = []
    for d in range(1, 13):
        ts += [trade(d, -4.0 - d * 0.1), trade(d, -3.5)]
    for d in range(13, 25):
        ts.append(trade(d, 3.0 + d * 0.05, move="bear flattener"))
    doc = ce.build({"trades": ts})
    mv = next(c for c in doc["contexts"] if c["key"] == "curve.move")
    bf = next(b for b in mv["buckets"] if b["value"] == "bull flattener")
    assert bf["n"] == 24 and bf["sessions"] == 12 and bf["wins"] == 0 and bf["verdict"] == "worse" and bf["delta"] < 0
    assert bf["ci90"][1] < 0 and bf["q"] <= 0.10
    br = next(b for b in mv["buckets"] if b["value"] == "bear flattener")
    assert br["verdict"].startswith("leans better") and br["n"] == 12              # significant, under the 20-trade bar
    assert doc["promoted"] == [{"context": "curve.move", "value": "bull flattener", "n": 24, "delta": bf["delta"], "q": bf["q"]}]
    shape = next(c for c in doc["contexts"] if c["key"] == "curve.shape")
    assert [b["value"] for b in shape["buckets"]] == ["flat (0-50 bp)"] and shape["buckets"][0]["verdict"] == "too few"   # nothing to compare with


@test
def few_sessions_are_too_few_however_many_trades():
    ts = [trade(1, -5.0, mode="risk-on") for _ in range(19)] + [trade(d, 1.0) for d in range(2, 12)]
    doc = ce.build({"trades": ts})
    mode = next(c for c in doc["contexts"] if c["key"] == "mode")
    ro = next(b for b in mode["buckets"] if b["value"] == "risk-on")
    assert ro["n"] == 19 and ro["sessions"] == 1 and ro["verdict"] == "too few" and "p" not in ro


@test
def buckets_read_the_recorded_context():
    rc = trade(1, 1.0, s2s10=-12, corr=-0.4, hy=420, quad=2)["regimeContext"]
    assert ce._shape(rc) == "inverted (2s10s < 0)" and ce._corr(rc) == "bonds hedge (corr < -0.1)" and ce._hy(rc) == "wide (400 bp +)"
    assert ce._quad(rc).startswith("Q2") and ce._shape({}) is None and ce._label("botMode")({"botMode": " "}) is None


if __name__ == "__main__":
    ok = 0
    for f in TESTS:
        try:
            f()
            ok += 1
            print("PASS", f.__name__)
        except Exception as e:  # noqa: BLE001
            print("FAIL", f.__name__, type(e).__name__, e)
    print(f"{ok} passed, {len(TESTS) - ok} failed")
    sys.exit(0 if ok == len(TESTS) else 1)
