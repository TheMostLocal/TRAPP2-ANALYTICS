# SCRATCH (z389): what changed, what got better or worse against Yahoo, which findings are gone, left or new
import json, sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
sys.path.insert(0, "probe/new"); import fin_audit as fa
o, n = json.load(open("a_old.json")), json.load(open("a_new.json"))
def flat(a):
    out = {}
    for x in a["items"]:
        if x["kind"] == "missing" and x.get("fields"):
            for f in x["fields"]: out[(x["ticker"], "missing", f["stmt"], f["period"], f["field"])] = (x["sev"], f.get("why") or "", x.get("mcap"))
        else: out[(x["ticker"], x["kind"], x.get("stmt") or "", x.get("period") or "", x.get("field") or x["id"].split(":")[2])] = (x["sev"], x["label"], x.get("mcap"))
    return out
A, B = flat(o), flat(n)
print("### findings before", Counter((k[1], v[0]) for k, v in A.items())); print("### findings after ", Counter((k[1], v[0]) for k, v in B.items()))
print("### gone", len(set(A) - set(B)), "new", len(set(B) - set(A)))
ERR = "ROST LNVGY BCH AEG CUBE CNM BMA BRC TKC THO BOH CDLR PBT ANRO SPH ODC UROY YEXT SGU NPWR USBC DLNG EARN RPT EVTL 003540.KS 024800.KQ 052330.KQ 079960.KQ LND TVC VOC BAM PKX QXO KRP INR EOSE KRSP RAC NREF NXDT QRED GLED BHR GHI AHT BLK MCK AES FUN CAPL TE OPTU".split()
rd = lambda d, t: json.loads(p.read_text()) if (p := Path(d) / f"{t}.json").exists() else {}
def newest(d, t):
    s = rd(d, t); out = {}
    for st in ("balanceQuarterly", "incomeQuarterly", "income"):
        r = (s.get(st) or [{}])[0]
        out[st] = (r.get("date"), {k: (r[k], (r.get("_src") or {}).get(k)) for k in ("totalAssets", "totalLiabilities", "totalStockholdersEquity", "totalEquity", "temporaryEquity", "cashAndCashEquivalents", "revenue", "netIncome", "epsdiluted") if r.get(k) is not None})
    return out
print("### THE LIST")
for t in ERR:
    ln = n["tickers"].get(t) or {}
    left = [f"{k[1]}:{k[2]}:{k[3]}:{k[4]}[{v[0]}]" for k, v in B.items() if k[0] == t]
    held = [h["wait"] for h in n["held"] if h["ticker"] == t]
    print(f"@{t} s={ln.get('s')} left={left} held={held} na={ln.get('naw')}")
    if t in ("BAM", "INR", "BOH", "TVC", "DLNG", "BMA", "BCH", "AEG", "LND", "EARN", "RPT", "NREF", "CAPL", "PBT", "EVTL", "SGU", "CUBE", "UROY", "ANRO", "JACS", "KRSP") or left:
        for st, (d, v) in newest("fin_new", t).items(): print("     ", st, d, {k: (f"{x[0] / 1e6:,.1f}M" if abs(x[0]) > 1e4 else x[0], x[1]) for k, x in v.items()})
print("### NEW FINDINGS"); [print("  ", k, B[k][:2]) for k in sorted(set(B) - set(A))[:140]]
# every figure that moved, against Yahoo's for the same period
def yh(t):
    for b in fa.BOOKS:
        p = Path("books") / b / "data/financials" / f"{t}.json"
        if p.exists(): return json.loads(p.read_text())
    return {}
num = lambda v: isinstance(v, (int, float)) and v == v
special = []
moved, verdict, worse, filled, lost, addp = Counter(), Counter(), [], Counter(), [], Counter()
S = sorted({p.stem for d in ("fin_old", "fin_new") for p in Path(d).glob("*.json") if not p.stem.startswith("_")})
for t in S:
    a, b, y = rd("fin_old", t), rd("fin_new", t), None
    if not a or not b: lost.append((t, "statements", bool(a), bool(b))); continue
    for st in ("income", "balance", "cashflow", "incomeQuarterly", "balanceQuarterly", "cashflowQuarterly"):
        ra, rb = {r["date"]: r for r in a.get(st) or []}, {r["date"]: r for r in b.get(st) or []}
        addp[st] += len(set(rb) - set(ra))
        for d in set(ra) & set(rb):
            for f in set(ra[d]) | set(rb[d]):
                if f.startswith("_") or f in ("date", "calendarYear", "period", "fillingDate"): continue
                u, v = ra[d].get(f), rb[d].get(f)
                if num(u) and not num(v): lost.append((t, st, d, f, u, (ra[d]["_src"] or {}).get(f))); continue
                if not num(v) or u == v: continue
                if not num(u):
                    filled[f] += 1
                    w = str((rb[d].get("_src") or {}).get(f))
                    if ("pre-tax income" in w or "own name" in w or "the filing: S" in w) and st in ("income", "balance", "incomeQuarterly") and d >= "2025-09":
                        if y is None: y = yh(t)
                        yr = next((r for r in y.get(st) or [] if num(r.get(f)) and abs((date.fromisoformat(r["date"]) - date.fromisoformat(d)).days) <= 20), None)
                        special.append((t, st, d, f, v, yr and yr[f], w[:60]))
                    continue
                if abs(u - v) <= 0.0005 * max(abs(u), abs(v)): continue
                moved[f] += 1
                if f not in fa.COMPARE and f not in ("operatingIncome", "costOfRevenue", "epsdiluted", "capitalExpenditure"): continue
                if y is None: y = yh(t)
                yr = next((r for r in y.get(st) or [] if num(r.get(f)) and abs((date.fromisoformat(r["date"]) - date.fromisoformat(d)).days) <= 20), None)
                if not yr or (y.get("financialCurrency") or "USD") != b.get("financialCurrency"): verdict[(f, "no Yahoo")] += 1; continue
                g = lambda x: abs(x - yr[f]) / max(abs(x), abs(yr[f]), 1)
                k = "now equal" if g(v) <= .01 < g(u) else "was equal" if g(u) <= .01 < g(v) else "closer" if g(v) < g(u) - .001 else "further" if g(v) > g(u) + .001 else "same"
                verdict[(f, k)] += 1
                if k in ("was equal", "further"): worse.append((t, st, d, f, u, v, yr[f], (ra[d].get("_src") or {}).get(f), (rb[d].get("_src") or {}).get(f)))
print("### periods added", dict(addp)); print("### lines filled", dict(filled)); print("### figures moved", dict(moved)); print("### against Yahoo"); [print("  ", k, v) for k, v in sorted(verdict.items())]
print("### LOST", len(lost), Counter(x[3] if len(x) > 4 else x[1] for x in lost)); [print("  ", x) for x in [q for q in lost if len(q) < 5 or q[4]][:90]]
print("### SPECIAL", len(special)); [print("  ", *x) for x in special[:150]]
ow = []
for t in S:
    b = rd("fin_new", t)
    for r in (b.get("balanceQuarterly") or [])[:1]:
        w = str((r.get("_src") or {}).get("totalStockholdersEquity"))
        if w.startswith("the filing"):
            y = yh(t); yr = next((q for q in y.get("balanceQuarterly") or [] if num(q.get("totalStockholdersEquity")) and abs((date.fromisoformat(q["date"]) - date.fromisoformat(r["date"])).days) <= 20), None)
            ow.append((t, r["date"], r.get("totalEquity"), r["totalStockholdersEquity"], yr and yr["totalStockholdersEquity"], w[:70]))
print("### OWNERS", len(ow)); [print("  ", *x) for x in ow]
print("### FURTHER FROM YAHOO", len(worse), len({w[0] for w in worse}))
byt = defaultdict(list); [byt[(w[0], w[3])].append(w) for w in worse]
for (t, f), w in sorted(byt.items(), key=lambda kv: -len(kv[1]))[:150]:
    x = w[0]; print(f"  {t} {f} x{len(w)} {x[1]} {x[2]}: {x[4]:,.0f} -> {x[5]:,.0f}, Yahoo {x[6]:,.0f} | {x[7]} -> {x[8]}")
print("### EXPLAINED", Counter(x["why"].split(" of ")[0][:40] + ".." + x["why"][-40:] for x in n["explained"]).most_common(12))
print("### ERRORS LEFT"); [print("  ", k, v[1][:170]) for k, v in sorted(B.items(), key=lambda kv: -(kv[1][2] or 0)) if v[0] == "error"]
print("### WATCH LEFT"); [print("  ", k[0], k[1], k[2], k[3], k[4], "|", (v[1] if k[1] != "disagree" else v[1][-110:])[:150]) for k, v in sorted(B.items(), key=lambda kv: -(kv[1][2] or 0)) if v[0] == "watch"]

fl, ex, newer = Counter(), defaultdict(list), Counter()
for t in S:
    a, b = rd("fin_old", t).get("_facts") or {}, rd("fin_new", t).get("_facts") or {}
    for k in set(a) | set(b):
        for bk in ("annual", "quarterly"):
            x, y = (a.get(k) or {}).get(bk) or {}, (b.get(k) or {}).get(bk) or {}
            if not x and not y: continue
            ea, eb = max(x or {""}), max(y or {""})
            if eb > ea: newer[k + " " + bk] += 1
            elif ea and eb and x[ea] != y[eb] and abs(x[ea] - y[eb]) > 0.005 * max(abs(x[ea]), abs(y[eb])): fl[k + " " + bk] += 1; ex[k].append(t)
            elif ea > eb: fl["LOST " + k + " " + bk] += 1; ex["LOST " + k].append(t)
print("### BOT FACTS newer period", dict(newer)); print("### BOT FACTS other figure", dict(fl)); [print("  ", k, sorted(set(v))[:60]) for k, v in ex.items()]
print("### ALL LEFT")
for x in n["items"]:
    if x["kind"] == "missing" and x.get("fields"):
        for f in x["fields"]: print("@@M", x["ticker"], x["sev"], f["stmt"], f["period"], f["field"], "|", x.get("name"), "|", f.get("why"), sep="\t")
    else:
        w = rd("fin_new", x["ticker"]); src = ""
        for st in (x.get("stmt") or "", (x.get("stmt") or "") + "Quarterly"):
            r = next((r for r in w.get(st) or [] if r["date"] == x.get("period")), None)
            if r: src = str((r.get("_src") or {}).get(x.get("field"))); break
        print("@@D", x["ticker"], x["kind"], x.get("stmt"), x.get("period"), x.get("field"), "|", x.get("name"), "|", x["label"], "|", src[:110], sep="\t")
for h in n["held"]: print("@@H", h["ticker"], h.get("name"), h["wait"], json.dumps(h.get("fields"))[:300], sep="\t")
for h in n["explained"]: print("@@E", h.get("ticker"), h.get("field"), h.get("why"), sep="\t")
