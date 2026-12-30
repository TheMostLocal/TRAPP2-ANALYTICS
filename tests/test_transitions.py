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
        self.assertEqual(set(wf), {"tested", "warmup", "model", "persistence", "baseRates", "beatsPersistence", "beatsBaseRates", "independent", "thin"})   # z299: + independent outcomes, thin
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
        self.assertEqual(list(b["horizons"]), ["1", "3"])                     # z299: + a quarter (3 months)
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
        self.assertEqual(sorted(r1["predicted"]), ["quad.official:1:2026-11", "quad.official:3:2026-11", "regime:1:2026-12-22",
                                              "regime:21:2026-12-22", "regime:5:2026-12-22", "regime:63:2026-12-22"])   # z299: 1 / 5 / 21 / 63, quad 1 / 3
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
        self.assertEqual((card["made"], card["resolved"]), (8, 2))          # z299: four horizons x two days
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
        self.assertEqual((r["families"], sorted(r["missing"])), ([], ["credit.baa", "credit.hy", "quad.official", "rates.10y", "rates.curve", "regime"]
                                                                  + sorted(f"sector.{t}" for t in tr.SECTORS)))   # z306: + the sectors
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
        self.assertEqual(sorted(blk["horizons"]), ["1", "21", "5", "63"])      # z299
        self.assertIn("fromHere", blk["horizons"]["5"])

    def test_predicted_and_resolved_like_the_regime(self):
        r = tr.run([], None, now=T(2026, 12, 22), hy_doc=self.hy, **self.paths)
        self.assertEqual(r["families"], ["credit.hy"])
        self.assertEqual(sorted(r["predicted"]), ["credit.hy:1:2026-12-18", "credit.hy:21:2026-12-18", "credit.hy:5:2026-12-18", "credit.hy:63:2026-12-18"])
        row = next(p for p in tr.load_jsonl(self.paths["log"]) if p["id"] == "credit.hy:5:2026-12-18")
        self.assertEqual((row["state"], row["step"], row["target"]), ("normal", "session", "the session 5 step(s) after 2026-12-18"))
        later = dict(self.hy, obs=self.hy["obs"] + [[d, 3.2] for d in ("2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28")])
        r2 = tr.run([], None, now=T(2026, 12, 28, 22), hy_doc=later, **self.paths)
        self.assertIn("credit.hy:5:2026-12-18", r2["resolved"])           # 5 sessions on (the 4-day Christmas gap is one step)
        o = next(x for x in tr.load_jsonl(self.paths["outcomes"]) if x["id"] == "credit.hy:5:2026-12-18")
        self.assertEqual((o["actual"], o["persistence"]["hit"]), ("normal", True))


class RicherTables(unittest.TestCase):
    """z299 (Claude Duet, 12-25 - STATUS §1r entry 81): more horizons, more families (Baa spread, the curve, the 10-year's
    move), what drove each call on its row, the scorecard by horizon with an interval, and a month-by-month history."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.paths = dict(out=self.dir / "transitions.json", log=self.dir / "log.jsonl",
                          outcomes=self.dir / "outcomes.jsonl", card_path=self.dir / "scorecard.json")

    @staticmethod
    def weekdays(start, n):
        from datetime import date, timedelta
        d, out = date.fromisoformat(start), []
        while len(out) < n:
            if d.weekday() < 5:
                out.append(d.isoformat())
            d += timedelta(days=1)
        return out

    def series(self, n=600):
        import math
        days = self.weekdays("2023-01-02", n)
        baa = [[d, round(2.1 + 1.0 * math.sin(i / 40.0), 3)] for i, d in enumerate(days)]          # tight .. wide
        curve = [[d, round(0.8 + 1.6 * math.sin(i / 55.0), 3)] for i, d in enumerate(days)]        # inverted .. normal
        ten = [[d, round(4.0 + 0.9 * math.sin(i / 30.0), 3)] for i, d in enumerate(days)]
        return {"BAA10Y": {"obs": baa}, "T10Y3M": {"obs": curve}, "DGS10": {"obs": ten}}

    def test_bands_written_once(self):
        self.assertEqual([tr.baa_band(v) for v in (1.5, 1.75, 2.49, 3.0, 3.5)], ["tight", "normal", "normal", "wide", "stressed"])
        self.assertEqual([tr.curve_band(v) for v in (-0.1, 0.0, 0.99, 2.0, 2.5)], ["inverted", "flat", "flat", "normal", "steep"])
        obs = {"obs": [[d, 4.0 + 0.01 * i] for i, d in enumerate(self.weekdays("2026-01-05", 30))]}
        seq = tr.ten_year_sequence(obs)
        self.assertEqual(len(seq), 30 - 21)                       # the first 21 days have nothing to compare with
        self.assertEqual({b for _, b in seq}, {"steady"})                     # +0.21 pt over 21 sessions
        obs2 = {"obs": [[d, 4.0 + 0.02 * i] for i, d in enumerate(self.weekdays("2026-01-05", 30))]}
        self.assertEqual(tr.ten_year_sequence(obs2)[-1][1], "rising")                         # +0.42 pt

    def test_overlapping_predictions_are_one_test(self):
        """z348: 40 daily predictions a quarter ahead are not 40 tests of the forecast."""
        from datetime import date, timedelta
        day = lambda i: (date(2026, 9, 1) + timedelta(days=i)).isoformat()      # noqa: E731
        o = {"hit": True, "brier": 0.1, "persistence": {"hit": True, "brier": 0.2}, "baseRates": {"brier": 0.3}}
        far = [({"subject": "credit.hy", "horizon": 63, "step": "session", "asOf": day(i)}, o) for i in range(40)]
        near = [({"subject": "credit.hy", "horizon": 1, "step": "session", "asOf": day(i)}, o) for i in range(40)]
        ten = [({"subject": "rates.10y", "horizon": 1, "step": "session", "asOf": day(i)}, o) for i in range(62)]
        self.assertEqual((tr.separate(far), tr.separate(near), tr.separate(ten)), (1, 40, 3))
        a, b = tr._hit_stats(far)["hitRate95"], tr._hit_stats(near)["hitRate95"]
        self.assertLess(a[0], 0.25)                                # one test: nearly nothing is known
        self.assertGreater(b[0], 0.9)
        self.assertEqual((tr.apart("rates.10y", 1), tr.apart("rates.10y", 63), tr.apart("sector.XLE", 5), tr.apart("credit.hy", 5)), (21, 63, 21, 5))

    def test_new_families_horizons_and_independent_outcomes(self):
        r = tr.run([], None, now=T(2026, 12, 22), series=self.series(), **self.paths)
        self.assertEqual(r["families"], ["credit.baa", "rates.10y", "rates.curve"])
        doc = json.loads(self.paths["out"].read_text())
        for name in ("credit.baa", "rates.curve", "rates.10y"):
            hs = doc["families"][name]["horizons"]
            self.assertEqual(sorted(hs, key=int), ["1", "5", "21", "63"])
            for k, h in hs.items():
                wf = h["walkForward"]
                # every k-th overlapping window is independent, and a short test says so
                # z348: a state read over a window (the 10-year's move over 21 sessions) needs that many sessions between tests
                self.assertEqual(wf["independent"], len(range(0, wf["tested"], tr.apart(name, k))))
                self.assertEqual(wf["thin"], wf["independent"] < tr.THIN_INDEPENDENT)
        self.assertTrue(doc["families"]["credit.baa"]["horizons"]["63"]["walkForward"]["thin"])   # ~540 sessions / 63
        self.assertFalse(doc["families"]["credit.baa"]["horizons"]["1"]["walkForward"]["thin"])

    def test_each_row_keeps_what_drove_it_and_the_card_splits_by_horizon(self):
        sr = self.series()
        tr.run([], None, now=T(2026, 12, 22), series=sr, **self.paths)
        rows = tr.load_jsonl(self.paths["log"])
        self.assertEqual(len(rows), 12)                             # three families x four horizons
        row = next(p for p in rows if p["id"].startswith("credit.baa:21:"))
        dr = row["drivers"]
        self.assertEqual(set(dr), {"heldSteps", "rowCount", "interval95", "window", "walkForward"})
        self.assertEqual(dr["rowCount"], row["n"])
        self.assertEqual(set(dr["interval95"]), set(row["dist"]))
        # 70 more sessions: the 1-, 5-, 21- and 63-session calls all resolve; the card splits them by horizon
        from datetime import date, timedelta
        nxt = (date.fromisoformat(sr["BAA10Y"]["obs"][-1][0]) + timedelta(days=1)).isoformat()
        ext = self.weekdays(nxt, 70)                                 # the sessions straight after, no gap
        more = {k: {"obs": v["obs"] + [[d, v["obs"][-1][1]] for d in ext]} for k, v in sr.items()}
        last = more["BAA10Y"]["obs"][-1][0]
        r2 = tr.run([], None, now=T(int(last[:4]), int(last[5:7]), int(last[8:10]), 22), series=more, **self.paths)
        self.assertTrue(any(i.startswith("credit.baa:63:") for i in r2["resolved"]))
        card = json.loads(self.paths["card_path"].read_text())["subjects"]["credit.baa"]
        self.assertEqual(sorted(card["byHorizon"], key=int), ["1", "5", "21", "63"])
        h63 = card["byHorizon"]["63"]
        self.assertGreaterEqual(h63["made"], 1)
        self.assertEqual(h63["resolved"], 1)
        lo, hi = h63["hitRate95"]
        self.assertTrue(0.0 <= lo <= h63["hitRate"] <= hi <= 1.0)
        self.assertTrue(card["history"] and card["history"][-1]["resolved"] >= 4)
        # append-only still: re-running adds nothing
        n_log = len(tr.load_jsonl(self.paths["log"]))
        tr.run([], None, now=T(int(last[:4]), int(last[5:7]), int(last[8:10]), 23), series=more, **self.paths)
        self.assertEqual(len(tr.load_jsonl(self.paths["log"])), n_log)


class SectorTables(unittest.TestCase):
    """z306 (Claude Duet, 12-25 - Collin's 1236 ET pick "Sector predictions"): each sector ETF against SPY over the last 21
    sessions - lagging / inline / leading - from the books' daily closes, as its own family with 5 / 21 / 63 sessions."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.paths = dict(out=self.dir / "transitions.json", log=self.dir / "log.jsonl",
                          outcomes=self.dir / "outcomes.jsonl", card_path=self.dir / "scorecard.json")

    def rows(self, n, f):
        days = RicherTables.weekdays("2024-01-02", n)
        return [{"date": d, "close": round(f(i), 4)} for i, d in enumerate(days)]

    def test_relative_return_and_bands(self):
        spy = self.rows(30, lambda i: 100.0)
        xlk = self.rows(30, lambda i: 100.0 * (1.001 ** i))          # +2.12 % over 21 sessions against a flat SPY
        rel = tr.sector_relative(xlk, spy)
        self.assertEqual(len(rel), 30 - 21)
        self.assertAlmostEqual(rel[0][1], 1.001 ** 21 - 1, places=5)   # closes kept to 4 decimals
        self.assertEqual(rel[0][0], spy[21]["date"])                 # known that day: today's close vs 21 sessions back
        self.assertEqual([tr.sector_band(v) for v in (-0.05, -0.02, -0.0199, 0.0, 0.0199, 0.02, 0.07)],
                         ["lagging", "lagging", "inline", "inline", "inline", "leading", "leading"])
        # only days with both prices are sessions; a day missing from SPY is skipped, not misread
        gap = [r for k, r in enumerate(spy) if k != 25]
        self.assertEqual(len(tr.sector_relative(xlk, gap)), 29 - 21)
        self.assertEqual(tr.sector_relative([], spy), [])

    def test_families_in_the_table_with_the_figure_behind_today(self):
        import math
        spy = self.rows(400, lambda i: 100.0 * (1.0004 ** i))
        xlk = self.rows(400, lambda i: 100.0 * (1.0004 ** i) * (1 + 0.06 * math.sin(i / 25.0)))   # swings lead / lag
        xle = self.rows(400, lambda i: 50.0 * (1.0004 ** i))                                       # always inline
        r = tr.run([], None, sectors={"XLK": xlk, "XLE": xle, "SPY": spy}, **self.paths)
        self.assertIn("sector.XLK", r["families"]); self.assertIn("sector.XLE", r["families"])
        self.assertIn("sector.XLF", r["missing"])                    # no file: listed, not fatal
        doc = json.loads(self.paths["out"].read_text(encoding="utf-8"))
        blk = doc["families"]["sector.XLK"]
        self.assertEqual(blk["states"], ["lagging", "inline", "leading"])
        self.assertEqual(sorted(blk["horizons"]), ["21", "5", "63"])
        self.assertEqual((blk["ticker"], blk["sector"], blk["lookback"], blk["band"]), ("XLK", "Technology", 21, 0.02))
        self.assertEqual(blk["relativeAsOf"], spy[-1]["date"])
        expect = (xlk[-1]["close"] / xlk[-22]["close"]) / (spy[-1]["close"] / spy[-22]["close"]) - 1
        self.assertAlmostEqual(blk["relative21"], round(expect, 5), places=5)
        self.assertEqual(blk["current"]["state"], tr.sector_band(expect))
        self.assertEqual(set(doc["families"]["sector.XLE"]["baseRates"]), {"lagging", "inline", "leading"})
        self.assertEqual(doc["families"]["sector.XLE"]["baseRates"]["inline"], 1.0)
        # the prediction table gets one row per sector and horizon, as for every family
        log = tr.load_jsonl(self.paths["log"])
        self.assertEqual(sorted({(p["subject"], p["horizon"]) for p in log if p["subject"].startswith("sector.")}),
                         sorted((f"sector.{t}", k) for t in ("XLE", "XLK") for k in (5, 21, 63)))


if __name__ == "__main__":
    unittest.main(verbosity=1)
