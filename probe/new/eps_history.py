#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/eps_history.py
#
#  z222 - THE P/E HISTORY. The Technical Analysis chart drew "P/E" as price / today's EPS, i.e. the price line rescaled
#  (owner 12-18: "very interface ugly ... we need this to be a clear comparison"). A real P/E history needs the trailing
#  twelve months' diluted EPS as it was known on each day - and on today's share basis, because the price history is
#  split-adjusted while every filing reports EPS on the share count of its own day (NVDA's FY2017 EPS is $2.57 in its
#  filings; on today's basis, after the 4:1 of 2021 and the 10:1 of 2024, it is $0.064).
#
#  From a companyfacts JSON (the same input as pipeline/sec_statements.py; domestic US-GAAP filers in USD - a 20-F/40-F
#  filer's EPS is per ordinary share in its own currency, not per US-listed share):
#   1. every diluted-EPS figure each 10-K / 10-Q reported (EarningsPerShareDiluted, else ...BasicAndDiluted, else basic),
#      and every weighted-average share count;
#   2. SPLITS from the filings themselves: when a later filing restates an earlier period's share count (or EPS) by a
#      clean factor (2, 3:2, 4, 10, 1:8 ...), a split happened between the two filings. The first filing that shows the
#      new basis dates it. Share counts are the evidence (exact integers); EPS ratios (rounded to the cent) only count
#      when they agree within their rounding and two periods say the same, or the move is large;
#   3. each period's EPS = the latest filing's figure, divided by every split that came after that filing -> today's
#      basis; known on the day the period was FIRST reported (the market knew it then; restated cents don't move a P/E);
#   4. fiscal Q4 = the year less its three quarters (10-Ks rarely report Q4 alone); TTM at each quarter end = the four
#      contiguous quarters, at a fiscal year end the year itself (exact).
#  Output (data/fin/<T>.json "eps"): {"v", "concept", "splits": [{"date", "factor", "evidence"}], "fy": [[end, known,
#  eps]], "q": [[end, known, eps, derived?]], "ttm": [[end, known, eps, how]]}. P/E on day d = close(d) / the TTM row
#  with the latest end among those known by d (losses: no P/E).
# ============================================================
from datetime import date

V = 1
EPS_CONCEPTS = ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic")
SHARE_CONCEPTS = ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
                  "WeightedAverageNumberOfSharesOutstandingBasic")
FORMS = ("10-K", "10-Q")                 # + amendments (startswith); 20-F / 40-F excluded on purpose (see header)
_F = (1.25, 4 / 3, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 16, 20, 25, 30, 32, 40, 50, 60, 75, 100)
NICE = tuple(sorted(set(_F) | {1 / f for f in _F}))
SHARE_TOL = 0.01                         # share counts: within 1% of a clean factor (rounding to thousands)


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _nice(r, tol):
    if not r or r <= 0:
        return None
    best = min(NICE, key=lambda f: abs(r / f - 1))
    return best if abs(r / best - 1) <= tol else None


def _facts(cf, concepts, unit):
    """[(rank, concept, start, end, val, form, filed)] - every duration fact of every concept in `concepts` from a 10-K /
    10-Q (or amendment); rank = the concept's priority (a company that switched concepts keeps one history)."""
    us = ((cf or {}).get("facts") or {}).get("us-gaap") or {}
    rows = []
    for rank, c in enumerate(concepts):
        for v in ((us.get(c) or {}).get("units") or {}).get(unit) or []:
            if v.get("start") and v.get("end") and v.get("val") is not None and v.get("filed") and \
                    str(v.get("form") or "").startswith(FORMS):
                rows.append((rank, c, v["start"], v["end"], v["val"], v.get("form") or "", v["filed"]))
    return rows


def _by_period(rows, best_only=True):
    """{(start, end): [(filed, val, form), ...] oldest first}. best_only: per period only the highest-priority concept
    that reported it (EPS); otherwise keyed by concept too (share counts: compare like with like)."""
    best = {}
    for rank, c, s, e, v, form, filed in rows:
        if best_only:
            best[(s, e)] = min(best.get((s, e), rank), rank)
    per = {}
    for rank, c, s, e, v, form, filed in rows:
        if best_only and rank != best[(s, e)]:
            continue
        per.setdefault((s, e) if best_only else (c, s, e), []).append((filed, float(v), form))
    for k in per:
        per[k].sort()
    return per


def _evidence(per, kind):
    """Clean-factor restatements: [(factor, old_filed, new_filed, text)]. kind 'shares' (new/old) or 'eps' (old/new)."""
    out = []
    for key, lst in per.items():
        s, e = key[-2], key[-1]
        for (f0, v0, _), (f1, v1, _) in zip(lst, lst[1:]):
            if f1 <= f0 or v0 == v1:
                continue
            if kind == "shares":
                if v0 <= 0 or v1 <= 0:
                    continue
                f = _nice(v1 / v0, SHARE_TOL)
                if f:
                    out.append((f, f0, f1, f"shares {v0:,.0f} -> {v1:,.0f} for {s}..{e}"))
            else:
                if v0 * v1 <= 0 or min(abs(v0), abs(v1)) < 0.05:
                    continue
                lo, hi = sorted((v0 / (v1 + 0.005 * (1 if v1 > 0 else -1)), v0 / (v1 - 0.005 * (1 if v1 > 0 else -1))))
                f = next((x for x in NICE if lo <= x <= hi and (x >= 1.5 or x <= 1 / 1.5)), None)
                if f:
                    out.append((f, f0, f1, f"EPS {v0} -> {v1} for {s}..{e}"))
    return out


def detect_splits(share_per, eps_per):
    """Splits, oldest first: [{"date": first filing on the new basis, "factor", "evidence"}]. Share evidence is enough;
    EPS-only evidence needs two periods agreeing, or a factor of 3+ / 1:3-."""
    ev = [(f, a, b, t, "shares") for f, a, b, t in _evidence(share_per, "shares")]
    ev += [(f, a, b, t, "eps") for f, a, b, t in _evidence(eps_per, "eps")]
    ev.sort(key=lambda x: (x[2], x[1]))
    clusters = []                                       # same factor; an old figure filed after a cluster's new basis
    for f, a, b, t, kind in ev:                         # appeared belongs to a later split
        for c in clusters:
            if abs(c["factor"] / f - 1) < 0.02 and a < c["date"] and b >= c["after"]:
                c["date"] = min(c["date"], b)
                c["after"] = max(c["after"], a)
                c["n"][kind] += 1
                if len(c["ev"]) < 2:
                    c["ev"].append(t)
                break
        else:
            clusters.append({"factor": f, "date": b, "after": a, "n": {"shares": kind == "shares", "eps": kind == "eps"}, "ev": [t]})
    out = []
    for c in clusters:
        n_sh, n_eps = int(c["n"]["shares"]), int(c["n"]["eps"])
        if n_sh >= 1 or n_eps >= 2 or (n_eps == 1 and (c["factor"] >= 3 or c["factor"] <= 1 / 3)):
            f = c["factor"]
            out.append({"date": c["date"], "after": c["after"], "factor": round(f, 6),
                        "evidence": "; ".join(c["ev"]) + f" ({n_sh} share, {n_eps} EPS restatement{'s' if n_sh + n_eps != 1 else ''})"})
    out.sort(key=lambda x: x["date"])
    return out


def _cum(splits, filed):
    k = 1.0
    for s in splits:
        if s["date"] > filed:
            k *= s["factor"]
    return k


def eps_history(cf, unit="USD"):
    if unit != "USD":
        return None
    rows = _facts(cf, EPS_CONCEPTS, "USD/shares")
    if not rows:
        return None
    concept = EPS_CONCEPTS[min(r[0] for r in rows)]
    eps_per = _by_period(rows)
    share_per = _by_period(_facts(cf, SHARE_CONCEPTS, "shares"), best_only=False)
    splits = detect_splits(share_per, eps_per)
    fy, q = {}, {}
    for (s, e), lst in eps_per.items():
        try:
            d = _days(s, e)
        except ValueError:
            continue
        first = lst[0][0]
        filed, val, form = lst[-1]                      # the latest filing's figure ...
        adj = round(val / _cum(splits, filed), 6)       # ... on today's share basis
        if 330 <= d <= 400 and form.startswith("10-K"):
            if e not in fy or first < fy[e][1]:
                fy[e] = (s, first, adj)
        elif 80 <= d <= 100:
            if e not in q or first < q[e][1]:
                q[e] = (s, first, adj, False)
    # fiscal Q4 = the year less its three quarters (all four on today's basis)
    for e, (s, known, v) in fy.items():
        if e in q:
            continue
        inside = sorted(x for x in q if s < x < e and _days(s, x) <= 290)
        if len(inside) == 3 and 80 <= _days(inside[-1], e) <= 100:
            q[e] = (inside[-1], known, round(v - sum(q[x][2] for x in inside), 6), True)
    ends = sorted(q)
    ttm = {}
    for i, e in enumerate(ends):
        if i >= 3:
            w = ends[i - 3:i + 1]
            if all(80 <= _days(a, b) <= 100 for a, b in zip(w, w[1:])):
                ttm[e] = [e, max(q[x][1] for x in w), round(sum(q[x][2] for x in w), 4), "4q"]
    for e, (s, known, v) in fy.items():
        ttm[e] = [e, known, round(v, 4), "fy"]            # a fiscal year end: the year itself (exact)
    if not ttm:
        return None
    return {
        "v": V, "concept": concept, "unit": "USD/share", "basis": "today's share count (split-adjusted)",
        "splits": [{"date": s["date"], "factor": s["factor"], "evidence": s["evidence"]} for s in splits],
        "fy": [[e, fy[e][1], round(fy[e][2], 4)] for e in sorted(fy)],
        "q": [[e, q[e][1], round(q[e][2], 4)] + ([1] if q[e][3] else []) for e in ends],
        "ttm": [ttm[e] for e in sorted(ttm)],
    }
