#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_transitions.py
#
#  z245 - pipeline/transitions.py (stdlib only, offline):  python tests/test_transitions.py
#  The real regime read (147 snapshots 2026-05-24 .. 12-22, tests/fixtures/regime_history_2026.json) and a synthetic
#  official quad: the counts, the step breaks, the walk-forward test never looking ahead, and the prediction table -
#  append-only, one row per id, resolved once, voided across a gap, scored against persistence and the base rates.
# ============================================================
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
os.environ["TRANSITIONS_OFFLINE"] = "1"
import transitions as tr                                            # noqa: E402

REGIME = json.loads((ROOT / "tests" / "fixtures" / "regime_history_2026.json").read_text())["rows"]


def quad_history(skip=("2015-07",)):
    """2006-01 .. 2026-11, quads in a slow cycle (each held 4-9 months), one month missing (2015-07)."""
    rows, q, y, m, hold, n = [], 1, 2006, 1, 0, 0
    lengths = [5, 7, 4, 9, 6, 8, 5, 6]
    while (y, m) <= (2026, 11):
        if f"{y:04d}-{m:02d}" not in skip:
            rows.append({"date": f"{y:04d}-{m:02d}-01", "quad": q})
        hold += 1
        if hold >= lengths[n % len(lengths)]:
            q, hold, n = q % 4 + 1, 0, n + 1
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return {"knownLagMonths": 3, "rows": rows}


def T(y, mo, d, h=14):
    return datetime(y, mo, d, h, tzinfo=timezone.utc)


class Matrices(unittest.TestCase):
    def setUp(self):
        self.seq = tr.regime_sequence(REGIME)

    def test_sequence_and_breaks(self):
        self.assertEqual(len(self.seq), 147)
        self.assertEqual(self.seq[0], ("2026-05-24", "risk_on_melt_up"))
        segs = tr.segments(self.seq, "regime")
        # gaps over 4 days: 06-07 -> 06-16, 11-24 -> 11-30, 11-30 -> 12-08, 12-11 -> 12-17
        self.assertEqual(len(segs), 5)
        self.assertEqual([s[0][0] for s in segs], ["2026-05-24", "2026-06-16", "2026-11-30", "2026-12-08", "2026-12-17"])

    def test_counts_shares_intervals(self):
        states = tr.states_for(self.seq, tr.REGIME_ORDER)
        segs = tr.segments(self.seq, "regime")
        c = tr.count_pairs(segs, 1, states)
        self.assertEqual(sum(map(sum, c)), sum(len(s) - 1 for s in segs))
        for row in tr.row_shares(c, 1.0):
            self.assertAlmostEqual(sum(row), 1.0, places=3)
        lo, hi = tr.wilson(30, 40)
        self.assertTrue(0 <= lo < 0.75 < hi <= 1)
        self.assertEqual(tr.wilson(0, 0), [None, None])
        st = tr.stationary(tr.row_shares(c, 1.0))
        self.assertAlmostEqual(sum(st), 1.0, places=3)

    def test_family_block_reads_today(self):
        b = tr.family_block("regime", self.seq)
        self.assertEqual(b["current"]["state"], "neutral")
        self.assertEqual(b["current"]["since"], "2026-12-19")     # 12-19, 12-21, 12-22
        self.assertEqual(b["current"]["steps"], 3)
        h1 = b["horizons"]["1"]
        self.assertEqual(h1["fromHere"]["state"], "neutral")
        self.assertAlmostEqual(sum(h1["fromHere"]["dist"].values()), 1.0, places=3)
        self.assertEqual(h1["fromHere"]["top"], "neutral")          # neutral mostly stays neutral the next session
        self.assertIn("walkForward", h1)
        wf = h1["walkForward"]
        self.assertGreater(wf["tested"], 100)
        self.assertEqual(set(wf), {"tested", "warmup", "model", "persistence", "baseRates", "beatsPersistence", "beatsBaseRates"})
        self.assertIn("5", b["horizons"])

    def test_walk_forward_never_looks_ahead(self):
        """A step's forecast depends only on the past: cutting the history after a step leaves every earlier step's
        forecast exactly as it was - for 1 and 5 steps ahead."""
        states = tr.states_for(self.seq, tr.REGIME_ORDER)
        for k in (1, 5):
            full = tr.walk_forward_steps(tr.segments(self.seq, "regime"), states, k, 12)
            cut = tr.walk_forward_steps(tr.segments(self.seq[:100], "regime"), states, k, 12)
            self.assertTrue(cut)
            self.assertEqual(full[:len(cut)], cut, f"k={k}")

    def test_run_lengths(self):
        segs = tr.segments([("2026-01-0%d" % d, s) for d, s in zip(range(1, 10), "aabbbcaab")], "regime")
        runs, cur = tr.run_lengths(segs, ["a", "b", "c"])
        # 'aa' at the start is cut by the data (not complete); 'bbb' 3, 'c' 1, 'aa' 2 complete; the last 'b' is ongoing
        self.assertEqual((runs["b"]["runs"], runs["b"]["mean"]), (1, 3.0))
        self.assertEqual((runs["a"]["runs"], runs["a"]["mean"], runs["c"]["mean"]), (1, 2.0, 1.0))
        self.assertEqual(cur, {"state": "b", "steps": 1, "since": "2026-01-09", "complete": True})

    def test_quad_months_and_a_missing_month(self):
        seq = tr.quad_sequence(quad_history())
        self.assertEqual(seq[0], ("2006-01", "1"))
        segs = tr.segments(seq, "quad.official")
        self.assertEqual(len(segs), 2)                               # 2015-07 missing
        b = tr.family_block("quad.official", seq)
        self.assertEqual(list(b["horizons"]), ["1"])
        self.assertEqual(b["horizons"]["1"]["pairs"], len(seq) - 2)  # one pair lost at the gap


class PredictionTable(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.paths = dict(out=self.dir / "transitions.json", log=self.dir / "log.jsonl",
                          outcomes=self.dir / "outcomes.jsonl", card_path=self.dir / "scorecard.json")

    def run_at(self, regime, quad, now):
        return tr.run(regime, quad, now=now, **self.paths)

    def test_one_row_per_id_and_append_only(self):
        r1 = self.run_at(REGIME, quad_history(), T(2026, 12, 22))
        self.assertEqual(sorted(r1["predicted"]), ["quad.official:1:2026-11", "regime:1:2026-12-22", "regime:5:2026-12-22"])
        log1 = self.paths["log"].read_bytes()
        r2 = self.run_at(REGIME, quad_history(), T(2026, 12, 22, 15))
        self.assertEqual(r2["predicted"], [])                        # same state, same ids: nothing twice
        self.assertEqual(self.paths["log"].read_bytes(), log1)
        self.assertFalse(r2["transitionsWritten"])                   # only the clock changed: not rewritten
        rows = tr.load_jsonl(self.paths["log"])
        q = next(p for p in rows if p["subject"] == "quad.official")
        self.assertEqual((q["asOf"], q["target"]), ("2026-11", "2026-12"))   # the month after the newest known one
        self.assertAlmostEqual(sum(q["dist"].values()), 1.0, places=3)
        self.assertIn("baseRates", q)

    def test_resolved_once_scored_against_naive_forecasts(self):
        self.run_at(REGIME, quad_history(), T(2026, 12, 22))
        before = self.paths["log"].read_bytes()
        later = REGIME + [{"date": d, "regime": r} for d, r in
                          [("2026-12-23", "neutral"), ("2026-12-24", "risk_off"), ("2026-12-26", "risk_off"),
                           ("2026-12-28", "neutral"), ("2026-12-29", "neutral")]]
        r = self.run_at(later, quad_history(), T(2026, 12, 29, 22))
        self.assertEqual(sorted(r["resolved"]), ["regime:1:2026-12-22", "regime:5:2026-12-22"])
        self.assertTrue(self.paths["log"].read_bytes().startswith(before))      # earlier lines untouched
        out = {o["id"]: o for o in tr.load_jsonl(self.paths["outcomes"])}
        o1, o5 = out["regime:1:2026-12-22"], out["regime:5:2026-12-22"]
        self.assertEqual((o1["actual"], o1["persistence"]["hit"]), ("neutral", True))
        self.assertEqual((o5["actual"], o5["persistence"]["brier"]), ("neutral", 0.0))
        self.assertTrue(0 <= o1["brier"] <= 2 and o1["logLoss"] >= 0)
        # a new prediction from the new state, and nothing resolved twice on the next run
        self.assertIn("regime:1:2026-12-29", r["predicted"])
        r3 = self.run_at(later, quad_history(), T(2026, 12, 30))
        self.assertEqual(r3["resolved"], [])
        card = json.loads(self.paths["card_path"].read_text())["subjects"]["regime"]
        self.assertEqual((card["made"], card["resolved"]), (4, 2))
        self.assertEqual(card["persistenceHitRate"], 1.0)
        self.assertEqual(card["brierPersistence"], 0.0)
        self.assertIsNone(card["skillVsPersistence"])                # persistence was perfect: skill against it is undefined
        self.assertIsNotNone(card["skillVsBaseRates"])

    def test_a_gap_voids_instead_of_scoring(self):
        self.run_at(REGIME, quad_history(), T(2026, 12, 22))
        later = REGIME + [{"date": "2026-12-31", "regime": "expansion"}]          # 9 days later: not one step
        r = self.run_at(later, quad_history(), T(2026, 12, 31, 22))
        out = {o["id"]: o for o in tr.load_jsonl(self.paths["outcomes"])}
        self.assertIn("void", out["regime:1:2026-12-22"])
        self.assertNotIn("brier", out["regime:1:2026-12-22"])
        self.assertIn("regime:1:2026-12-22", r["resolved"])

    def test_quad_resolves_when_its_month_appears(self):
        q = quad_history()
        self.run_at(REGIME, q, T(2026, 12, 22))
        q2 = {"knownLagMonths": 3, "rows": q["rows"] + [{"date": "2026-12-01", "quad": 3}]}
        r = self.run_at(REGIME, q2, T(2027, 3, 20))
        self.assertIn("quad.official:1:2026-11", r["resolved"])
        o = next(x for x in tr.load_jsonl(self.paths["outcomes"]) if x["id"] == "quad.official:1:2026-11")
        self.assertEqual(o["actual"], "3")
        self.assertIn("quad.official:1:2026-12", r["predicted"])        # and the next month is predicted

    def test_missing_inputs_are_reported_not_fatal(self):
        r = self.run_at([], None, T(2026, 12, 22))
        self.assertEqual((r["families"], sorted(r["missing"])), ([], ["credit.hy", "quad.official", "regime"]))
        self.assertEqual(r["predicted"], [])


class CreditBand(unittest.TestCase):
    """z247: the high-yield band in the prediction table (build order #7)."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.paths = dict(out=self.dir / "transitions.json", log=self.dir / "log.jsonl",
                          outcomes=self.dir / "outcomes.jsonl", card_path=self.dir / "scorecard.json")
        self.hy = json.loads((Path(__file__).resolve().parent / "fixtures" / "hy_oas_2023_2026.json").read_text(encoding="utf-8"))

    def test_bands_from_the_real_series(self):
        seq = tr.credit_sequence(self.hy)
        self.assertEqual(seq[-1], ("2026-12-18", "normal"))                  # 3.65 %
        self.assertEqual(dict(seq)["2025-04-07"], "wide")                    # 4.61 %: April 2025's peak
        self.assertEqual({b for _, b in seq}, {"tight", "normal", "wide"})
        blk = tr.family_block("credit.hy", seq)
        self.assertEqual(blk["states"][:5], tr.HY_ORDER)
        self.assertEqual(blk["current"]["state"], "normal")
        self.assertEqual(sorted(blk["horizons"]), ["21", "5"])
        self.assertIn("fromHere", blk["horizons"]["5"])

    def test_predicted_and_resolved_like_the_regime(self):
        r = tr.run([], None, now=T(2026, 12, 22), hy_doc=self.hy, **self.paths)
        self.assertEqual(r["families"], ["credit.hy"])
        self.assertEqual(sorted(r["predicted"]), ["credit.hy:21:2026-12-18", "credit.hy:5:2026-12-18"])
        row = next(p for p in tr.load_jsonl(self.paths["log"]) if p["id"] == "credit.hy:5:2026-12-18")
        self.assertEqual((row["state"], row["step"], row["target"]), ("normal", "session", "the session 5 step(s) after 2026-12-18"))
        later = dict(self.hy, obs=self.hy["obs"] + [[d, 3.2] for d in ("2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28")])
        r2 = tr.run([], None, now=T(2026, 12, 28, 22), hy_doc=later, **self.paths)
        self.assertIn("credit.hy:5:2026-12-18", r2["resolved"])           # 5 sessions on (the 4-day Christmas gap is one step)
        o = next(x for x in tr.load_jsonl(self.paths["outcomes"]) if x["id"] == "credit.hy:5:2026-12-18")
        self.assertEqual((o["actual"], o["persistence"]["hit"]), ("normal", True))


if __name__ == "__main__":
    unittest.main(verbosity=1)
