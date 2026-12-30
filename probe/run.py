import json, re, sys
from collections import Counter
sys.path.insert(0, "pipeline"); sys.path.insert(0, "probe")
import lib, fetch_sec as fs, sec_statements as sst
from multiprocessing import Pool
lib.unpack()
S = lib.subs()["subs"]; M = lib.subs()["missing"]
print("## missing reports by form", Counter(m[2] for m in M), "| with numbers", Counter(m[2] for m in M if m[8]), flush=True)
recent = [m for m in M if m[3] >= "2025-11-01" and not m[2].endswith("/A")]
print("## since 2025-11", Counter(m[2] for m in recent), "with numbers", Counter(m[2] for m in recent if m[8]), "companies", len({m[1] for m in recent}))
print("## recent without numbers:", [(m[0], m[2], m[3], m[5], m[6], m[7]) for m in recent if not m[8]][:60])
err = open("probe/tickers.txt").read().split()
cik = {t: c for c, s in S.items() if s for t in s["tickers"]}
G = r"^(Assets$|Liabilit|StockholdersEquity|Temporary|Redeemable|MinorityInterest$|Partners|Members|PreferredStock.*Value|CommonStockholders|Equity(Attrib|AndLiab)?|Noncontrolling|Trust|NetAssets|Proprietary|.*SharesSubject)"
F = r"^(Revenue|Sales|Interest(And|Income)|Noninterest|NetIncomeLoss|ProfitLoss|IncomeLossFromContinuingOperations$|IncomeLossIncl|OperatingIncomeLoss|CostOf|CostsAnd|GrossProfit|Royalt|Insurance|Premium|NetInvestment|Investment|Gross|Operating)"
for t in err:
    c = cik.get(t)
    if not c: print(f"@@ {t}: no CIK in the read"); continue
    cf, other = lib.facts(c); P = lib.plus(c); s = S[c]
    print(f"@@ {t} {c} {s['name']} sic {s['sic']} fye {s['fye']} other {other}")
    print("   filings:", " | ".join(f"{r[0]} {r[1]} p{r[4]}" for r in s["rows"] if not r[0].startswith("6-K"))[:420])
    print("   lacking:", " | ".join(f"{a} {b} p{d} {len(r)}" for a, b, _, d, r in P)[:300])
    added = lib.add(cf, P)
    for tax in ("us-gaap", "ifrs-full"):
        us = cf["facts"].get(tax) or {}
        if not us: continue
        A = [(r["end"], r["filed"]) for u in (us.get("Assets") or us.get("StockholdersEquity") or {"units": {}})["units"].values() for r in u]
        at = max((a for a, _ in A), default=None)
        L = {}
        for n, d in us.items():
            for u, rs in d["units"].items():
                for r in rs:
                    if r.get("start") is None and r["end"] == at and re.match(G, n): L[n] = (r["val"], u)
        print(f"   [{tax}] balance {at}:", "; ".join(f"{n}={v:,.0f}" for n, (v, u) in sorted(L.items(), key=lambda x: -abs(x[1][0])) if u != "shares" and "/" not in u)[:1500])
        for lo, hi, nm in ((80, 100, "quarter"), (340, 390, "year")):
            E = [r["end"] for n, d in us.items() if re.match(F, n) for rs in d["units"].values() for r in rs if r.get("start") and lo <= fs._days(r["start"], r["end"]) <= hi]
            if not E: continue
            e = max(E); L = {}
            for n, d in us.items():
                if not re.match(F, n) or re.search("PerShare|Percent|ProForma|Tax(?!es)|Lease|Unrecog|ObligationS", n): continue
                for u, rs in d["units"].items():
                    for r in rs:
                        if r.get("start") and r["end"] == e and lo <= fs._days(r["start"], r["end"]) <= hi and len(u) == 3: L[n] = r["val"]
            print(f"   [{tax}] {nm} {e}:", "; ".join(f"{n}={v:,.0f}" for n, v in sorted(L.items(), key=lambda x: -abs(x[1])))[:900])
    # what the filing itself shows at no axis under its own names, and temporary equity by class
    if P:
        r = P[0]
