# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_credit_context.py
#  z247 - credit spreads as context (pipeline/credit_context.py): the episode rule (on at +W over the rolling low, off
#  under +W/2, re-triggers within 30 days), "the widest since", the S&P 500 after each episode against every day, the
#  recession and 20 % fall counts, the banks + Fed read, the Market Wrap's sentence (only while an episode is on or the
#  spread is at a 1-year low; banks confirming or not) - on synthetic series checked by hand, and on the real high-yield
#  series (tests/fixtures/hy_oas_2023_2026.json, FRED fetched 2026-12-21): the episode that began 2026-11-20 and its
#  3.91 % peak on 12-15, the widest since 2025-04-30 (STATUS §1r entry 8's FRED check). Offline, < 2 s.
#  z248: + the Fed-weakness signs (fast cuts, a bull-steepening un-inversion, emergency lending; out of room = context),
#  the one-month publication lag, the evidence against NBER recessions - on synthetic data and on the real monthly
#  series 1954-2026 (tests/fixtures/fed_history_2026.json) - and the banks + Fed sentence.
#  Run: python tests/test_credit_context.py   (or python -m pytest tests/test_credit_context.py -q)
# ============================================================
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import credit_context as cc  # noqa: E402

D = date.fromisoformat


def days(start, n, f, weekdays=True):
    """n observations from start: [[iso, f(k)], ...] on weekdays (or every day)."""
    out, d, k = [], D(start), 0
    while k < n:
        if not weekdays or d.weekday() < 5:
            out.append([d.isoformat(), round(f(k), 4)])
            k += 1
        d += timedelta(days=1)
    return out


def months(start_year, n, f):
    out = []
    y, m = start_year, 1
    for k in range(n):
        out.append([f"{y:04d}-{m:02d}-01", f(k)])
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def spx_doc(rows):
    return {"cols": ["date", "open", "high", "low", "close", "volume", "hl"],
            "rows": [[d, c, c, c, c, None, False] for d, c in rows]}


# a spread: flat 2.0 for 200 sessions, up to 3.2 by session 230, back to 2.3 by 260, flat, then up again to 3.1 at 275
def shape(k):
    if k < 200:
        return 2.0
    if k < 230:
        return 2.0 + (k - 199) * 0.04          # +1.20 over 30 sessions; the gap reaches 1.00 at k = 224
    if k < 260:
        return 3.2 - (k - 229) * 0.03          # back to 2.30
    if k < 265:
        return 2.3
    if k < 275:
        return 2.3 + (k - 264) * 0.08          # 3.10 at k = 274: a new episode soon after the last ended
    return 3.1


def test_episode_rule_start_end_retrigger():
    obs = [(d, v) for d, v in days("2025-01-01", 300, shape)]
    eps = cc.episodes(obs, 126, 1.00)
    assert len(eps) == 2, eps
    e1, e2 = eps
    assert e1["start"] == obs[224][0] and e1["low"]["value"] == 2.0 and e1["peak"]["value"] == 3.2
    end_k = next(k for k in range(230, 300) if obs[k][1] - 2.0 < 0.5 - 1e-9)           # brute force: gap under W/2
    assert e1["end"] == obs[end_k][0], (e1["end"], obs[end_k])
    assert e2["retrigger"] is True and e2["end"] is None, e2                            # within 30 days, still on
    assert (D(e2["start"]) - D(e1["end"])).days <= 30
    assert not e1["retrigger"]


def test_a_level_that_stays_high_ends_when_the_window_rolls():
    obs = [(d, v) for d, v in days("2020-01-01", 500, lambda k: 2.0 if k < 150 else 3.5)]
    eps = cc.episodes(obs, 126, 1.00)
    assert len(eps) == 1 and eps[0]["start"] == obs[150][0]
    assert eps[0]["end"] == obs[150 + 125][0], eps[0]          # the last 2.0 (index 149) leaves the 126-session window: gap 0


def test_widest_and_tightest_since_and_changes():
    obs = [("2026-01-01", 3.0), ("2026-02-01", 4.0), ("2026-03-01", 2.5), ("2026-04-01", 3.5), ("2026-05-01", 3.6)]
    assert cc.widest_since(obs, 4) == {"date": "2026-02-01", "value": 4.0}
    assert cc.widest_since(obs, 1) is None                       # the widest so far
    assert cc.tightest_since(obs, 2) is None and cc.tightest_since(obs, 3) == {"date": "2026-03-01", "value": 2.5}
    assert cc.change_back(obs, 30) == round(3.6 - 3.5, 4)
    assert cc.hy_band(2.99) == "tight" and cc.hy_band(3.0) == "normal" and cc.hy_band(4.5) == "wide" and cc.hy_band(9.0) == "distressed"


def test_what_followed_against_every_day():
    # the S&P up 0.05 % a session for 10 years, with a 30 % hole after the 2nd episode's start
    n = 2600
    closes = days("2010-01-01", n, lambda k: 100 * (1.0005 ** k))
    hole = {k for k in range(1000, 1100)}
    closes = [[d, round(c * (0.7 if k in hole else 1.0), 4)] for k, (d, c) in enumerate(closes)]
    spx = cc.Spx(cc.spx_closes(spx_doc(closes)))
    eps = [{"start": closes[200][0], "low": {}, "peak": {}, "end": closes[260][0], "retrigger": False},
           {"start": closes[990][0], "low": {}, "peak": {}, "end": closes[1010][0], "retrigger": False}]
    usrec = [(f"{y:04d}-{m:02d}-01", 1.0 if (y, m) in {(2013, 12), (2014, 1), (2014, 2)} else 0.0)
             for y in range(2009, 2021) for m in range(1, 13)]
    f = cc.followed(eps, spx, closes[0][0], usrec)
    h3 = f["horizons"]["3m"]
    assert h3["after"]["n"] == 2 and h3["after"]["up"] == 1, h3          # the 2nd start falls into the hole
    assert h3["all"]["n"] > 2000 and 0.9 < h3["all"]["upShare"] < 1.0
    assert f["fall20"]["n"] == 2 and f["fall20"]["hits"] == 1
    r = cc.recession_flags(closes[990][0], usrec)                       # 2013-10: a recession month 2 months later
    assert r == (False, True), (closes[990][0], r)
    assert cc.recession_flags("2020-06-15", usrec) is None               # USREC ends 2020-12: not 12 months past
    assert f["recession"]["newWithin12m"] == 1 and f["recession"]["atStart"] == 0


def test_banks_and_fed_read():
    sig = {"date": "2026-12-22", "pillars": {"lenders": {"label": "Lenders", "score": 80.0}, "loss": {"label": "Loss data", "score": 40.0}}}
    ff = [(f"2025-{m:02d}-01", 4.5) for m in range(1, 13)] + [(f"2026-{m:02d}-01", 4.0) for m in range(1, 12)]
    b = cc.banks_fed(sig, ff, [("2026-12-21", 0.57)], [("2026-10-01", 1.7)], [("2026-10-01", 5.1)], [("2026-07-01", 1.39)])
    assert b["banksWeak"] is True and b["lenders"]["elevated"] and not b["loss"]["elevated"]
    assert b["fedFunds"]["value"] == 4.0 and b["fedFunds"]["chg12m"] == -0.5 and b["fedWeak"] is None
    assert cc.banks_fed({}, [], [], [], [], [])["banksWeak"] is None


def _docs(hy_fn, n_hy=300, baa_fn=lambda k: 1.6, lenders=56.1):
    hy = days("2025-06-02", n_hy, hy_fn)
    baa = days("1990-01-01", 9300, baa_fn)
    return {"hy": {"obs": hy}, "baa": {"obs": baa}, "baaM": {"obs": months(1953, 880, lambda k: 1.0)},
            "usrec": {"obs": months(1950, 12 * 80, lambda k: 0.0)}, "fedfunds": {"obs": months(2020, 83, lambda k: 3.88)},
            "curve": {"obs": [["2026-12-21", 0.57]]}, "sloos": {"obs": [["2026-10-01", 1.7]]}, "sloosSmall": {"obs": [["2026-10-01", 5.1]]},
            "dq": {"obs": [["2026-07-01", 1.39]]},
            "spx": spx_doc(days("1985-01-01", 11000, lambda k: 100 * (1.0003 ** k))),
            "signals": {"date": "2026-12-22", "pillars": {"lenders": {"label": "Lenders", "score": lenders}, "loss": {"label": "Loss data", "score": 49.6}}}}


def test_wrap_sentence_only_while_an_episode_is_on_and_banks_named():
    # Baa: one widening of 0.6 pt in 2000 (so 'what followed' has a row); high yield: an episode on now
    baa = lambda k: 1.6 + (0.6 if 2600 <= k < 2650 else 0.0)
    doc = cc.build(_docs(shape, baa_fn=baa))
    f, why = cc.wrap_fact(doc)
    assert f and f["kind"] == "credit" and f["id"] == "credit.spread", why
    t = f["text"]
    assert "High-yield credit spreads" in t and "above their 6-month low" in t, t
    assert "In the 1 times since 1990 that the Baa spread widened half a point" in t and "higher a year later in 1 of them" in t, t
    assert ("Neither banks nor the Fed show weakness (net 1.7% of loan officers tightening business loans, Oct 2026 survey; "
            "no fast cuts or curve un-inversion): context, not a signal.") in t, t                     # z248
    assert doc["now"]["episodeOn"] == ["hy"] and doc["now"]["confirmedByBanks"] is False
    doc_b = cc.build(_docs(shape, baa_fn=baa, lenders=80))
    assert "Banks are tightening (net 1.7% of loan officers tightening business loans, Oct 2026 survey) but the Fed shows no sign of weakness: context." in cc.wrap_fact(doc_b)[0]["text"]
    assert doc_b["now"]["confirmedByBanks"] is True
    # no episode and no 1-year low: no sentence, a reason
    calm = cc.build(_docs(lambda k: 3.0 + 0.2 * ((k // 40) % 2)))
    f2, why2 = cc.wrap_fact(calm)
    assert f2 is None and why2.startswith("no credit-stress episode on"), why2
    # the tightest in a year: a calm extreme is context too
    low = cc.build(_docs(lambda k: 3.5 - k * 0.004))
    f3, _ = cc.wrap_fact(low)
    assert f3 and "the tightest since FRED's series starts" in f3["text"], f3


def test_missing_inputs_never_raise():
    doc = cc.build({})
    assert set(doc["missing"]) >= {"hy", "baa", "baaM", "spx"} and doc["fact"] is None and doc["factSkipped"]
    assert cc.wrap_fact({})[0] is None


def test_real_high_yield_series_2026_12():
    hy = json.loads((ROOT / "tests" / "fixtures" / "hy_oas_2023_2026.json").read_text(encoding="utf-8"))
    obs = cc.load_obs(hy)
    read, eps = cc.series_read(obs, cc.RULES["hy"])
    assert read["date"] == "2026-12-18" and read["value"] == 3.65
    assert read["low"] == {"date": "2026-08-28", "value": 2.6} and round(read["gap"], 2) == 1.05
    assert read["episode"]["start"] == "2026-11-20", read["episode"]
    assert read["recentPeak"]["date"] == "2026-12-15" and read["recentPeak"]["value"] == 3.91
    assert read["recentPeak"]["widestSince"] == {"date": "2025-04-30", "value": 3.94}       # entry 8's FRED check
    assert [e["start"] for e in eps] == ["2025-04-03", "2026-11-20"] and eps[0]["peak"] == {"date": "2025-04-07", "value": 4.61}
    assert cc.hy_band(read["value"]) == "normal"


# ------------------------------------------------------------------------------------------------------ z248 ---
def _m(y, m):
    return f"{y:04d}-{m:02d}-01"


def test_fed_signs_live():
    ff = [(_m(2025, k), 4.5) for k in range(1, 13)] + [(_m(2026, k), 4.5 - 0.25 * k) for k in range(1, 6)]   # 4.25 .. 3.25
    curve = days("2025-06-02", 260, lambda k: -0.3 if k < 150 else 0.2)                              # inverted, then not
    bill = days("2025-06-02", 260, lambda k: 4.5 if k < 230 else 3.8)                                 # the last 6 weeks
    lend = [("2026-05-06", 8000.0), ("2026-05-13", 30000.0)]
    f = cc.fed_signs(ff, [(d, v) for d, v in curve], [(d, v) for d, v in bill], lend)
    sg = f["signs"]
    assert sg["fastCuts"]["on"] and sg["fastCuts"]["chg6m"] == -1.25, sg["fastCuts"]
    assert sg["bullUninversion"]["on"] and sg["bullUninversion"]["invertedWithin12m"] and sg["bullUninversion"]["billChg3m"] == -0.7, sg["bullUninversion"]
    assert sg["emergencyLending"]["on"] and sg["emergencyLending"]["valueM"] == 30000.0
    assert f["weak"] is True and sg["outOfRoom"]["on"] is False and sg["outOfRoom"]["counts"] is False
    calm = cc.fed_signs([(_m(2026, k), 0.1) for k in range(1, 12)], [("2026-11-30", 1.0)], [("2026-11-30", 0.1)], [])
    assert calm["signs"]["outOfRoom"]["on"] and calm["weak"] is False, calm          # near zero alone: context, not weakness
    assert calm["signs"]["emergencyLending"]["on"] is None                           # not fetched: not counted, not "no"
    assert cc.fed_signs([], [], [], [])["weak"] is None


def test_monthly_signals_use_what_was_published():
    ff = [(_m(2001, k), 6.0) for k in range(1, 7)] + [(_m(2001, 7), 4.5)]           # a 1.5 pt cut shows in July's average
    gs = [(_m(2001, k), 5.0) for k in range(1, 9)]
    tb = [(_m(2001, k), 4.0) for k in range(1, 9)]
    sig = cc.monthly_signals(ff, gs, tb, [("2001-04-01", 25.0)])
    assert sig["2001-07"]["cut"] is False and sig["2001-08"]["cut"] is True        # known the month after
    assert sig["2001-05"]["bank"] is True and sig["2001-04"].get("bank") is None and sig["2001-08"].get("bank") is None


def test_evidence_counts_flags_leads_and_false_alarms():
    months = [f"{y:04d}-{m:02d}" for y in range(1990, 2001) for m in range(1, 13)]
    usrec = [(m + "-01", 1.0 if "1995-01" <= m <= "1995-08" else 0.0) for m in months]
    sig = {m: {"fed": m in ("1994-07", "1994-08", "1992-03"), "bank": None, "both": None, "cut": False, "bull": False, "zlb": False}
           for m in months}
    ev = cc.evidence(sig, usrec)
    row = next(r for r in ev["rows"] if r["key"] == "fed")
    assert row["recessions"] == 1 and row["flagged"] == 1 and row["byRecession"][0]["leadMonths"] == 6, row
    assert row["episodes"] == 2 and row["falseAlarms"] == 1 and row["falseAlarmList"] == [{"from": "1992-03", "to": "1992-03"}]
    assert row["recessionSoon"] == round(2 / 3, 4) and 0 < row["base"] < 0.2


def test_real_history_1954_2026():
    fx = json.loads((ROOT / "tests" / "fixtures" / "fed_history_2026.json").read_text(encoding="utf-8"))
    o = {k: cc.load_obs(v) for k, v in fx.items()}
    ev = cc.evidence(cc.monthly_signals(o["FEDFUNDS"], o["GS10"], o["TB3MS"], o["DRTSCILM"]), o["USREC"])
    rows = {r["key"]: r for r in ev["rows"]}
    fed, bank, both, zlb = rows["fed"], rows["bank"], rows["both"], rows["zlb"]
    assert (fed["from"], fed["recessions"], fed["flagged"]) == ("1955-01", 10, 7), fed
    assert fed["recessionSoon"] > 1.8 * fed["base"]                                # 51 % vs 26 %
    assert (bank["recessions"], bank["flagged"]) == (4, 4) and bank["recessionSoon"] > 2 * bank["base"]
    assert (both["recessions"], both["flagged"]) == (4, 3) and both["recessionSoon"] > 3 * both["base"]
    assert [x["leadMonths"] for x in both["byRecession"]] == [None, 2, -1, -2]   # 1990 missed; 2001 2 months early; 2008, 2020 at the start
    assert zlb["recessionSoon"] < zlb["base"]                                       # near zero alone isn't a recession signal
    sig = cc.monthly_signals(o["FEDFUNDS"], o["GS10"], o["TB3MS"], o["DRTSCILM"])
    assert sig["2008-02"]["fed"] and sig["2001-03"]["both"] and not sig["2026-11"]["fed"]


def test_together_sentence_four_ways():
    base = cc.build(_docs(shape))
    doc = json.loads(json.dumps(base))
    assert cc.together_sentence(doc).startswith("Neither banks nor the Fed show weakness")
    doc["banksFed"]["banksWeak"], doc["fed"]["weak"] = True, True
    doc["fed"]["signs"]["fastCuts"]["on"] = True
    doc["evidence"] = {"rows": [{"key": "both", "from": "1990-05", "recessionSoon": 0.641, "base": 0.1756}]}
    t = cc.together_sentence(doc)
    assert t.startswith("Banks and the Fed are weakening together (net 1.7% of loan officers") and "the Fed: fast cuts" in t, t
    assert "in 64% of those months (every month: 18%), usually as it began." in t, t
    doc["banksFed"]["banksWeak"] = False
    assert cc.together_sentence(doc).startswith("The Fed shows weakness (fast cuts) but banks aren't tightening")
    assert cc.build(_docs(shape))["together"] == {"banksWeak": False, "fedWeak": False, "both": False}


def test_trends_workflow_runs_it_before_the_wrap_and_commits_it():
    wf = (ROOT / ".github" / "workflows" / "trends.yml").read_text(encoding="utf-8")
    i_cc, i_wrap = wf.index("python pipeline/credit_context.py"), wf.index("python pipeline/market_wrap.py")
    assert i_cc < i_wrap
    assert "python tests/test_credit_context.py" in wf and "git add data/derived/credit_context.json" in wf



def test_z250_recession_clause_reads_its_own_share():
    """The 12-22 1020 ET wrap read 'after 1 of them (10% of all days)', as if the 10% were the 1 - now the episodes' own
    share beside the base rate."""
    r = {"n": 25, "atStart": 1, "newWithin12m": 1, "allDays": {"n": 9000, "newWithin12mShare": 0.1012}}
    assert cc.recession_clause(r, 25) == "; a new recession began within a year after 1 of them (4%), against 10% of all days"
    assert cc.recession_clause({**r, "n": 24}, 25) == ("; a new recession began within a year after 1 of the 24 with a year of "
                                                       "history after them (4%), against 10% of all days")
    assert cc.recession_clause({**r, "allDays": {}}, 25).endswith("after 1 of them (4%)")
    assert cc.recession_clause({"n": 0}, 25) == ""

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
