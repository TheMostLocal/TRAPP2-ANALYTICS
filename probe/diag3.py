import json, os, re, sys, time, urllib.request
sys.path.insert(0, "probe/new"); sys.path.insert(1, "probe")
import lib, sec_reports as rep, sec_bulk as sb
from datetime import date
S = lib.subs()["subs"]; CIK = {t: c for c, s in S.items() if s for t in s["tickers"]}
dd = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
lib.unpack()
rd = sb.Reader(os.environ["SEC_USER_AGENT"].strip(), 200)
F = lambda v: f"{v:,.2f}" if abs(v) < 1e4 else f"{v / 1e6:,.1f}M"
def table(t, per, pat, n=30, spans=("i", "q", "y")):
    cf, _ = lib.facts(CIK[t]); lib.add(cf, lib.plus(CIK[t])); out = {}
    for tax, cs in cf["facts"].items():
        for c, d in cs.items():
            if not re.search(pat, c): continue
            for u, rs in d["units"].items():
                for r in rs:
                    if not r.get("end") or dd(r["end"], per) > 8: continue
                    k = dd(r["start"], r["end"]) if r.get("start") else 0
                    sp = "i" if not k else "q" if 80 <= k <= 100 else "y" if 330 <= k <= 400 else f"{round(k / 30.4)}m"
                    p = out.get((c, sp, u))
                    if p is None or r["filed"] >= p[1]: out[(c, sp, u)] = (r["val"], r["filed"], r.get("form"))
    rows = sorted(((abs(v), c, sp, u, v, fd, fm) for (c, sp, u), (v, fd, fm) in out.items() if v and sp in spans), reverse=True)[:n]
    print(f"== {t} {per} /{pat}/ {len(out)}")
    for _, c, sp, u, v, fd, fm in rows: print(f"    {c} [{sp}] = {F(v)} {u if u != 'USD' else ''} {fm} {fd}")
def filing(t, per, pat, n=40, forms=("10-Q", "10-K", "20-F")):
    s = S[CIK[t]]; r = next((r for r in s["rows"] if r[4] == per and r[0].split("/")[0] in forms), None)
    print(f"== {t} {per} the filing itself:", r and r[:4])
    if not r: return
    try: rows, who = rep.numbers(rep.instance(f"https://www.sec.gov/Archives/edgar/data/{int(CIK[t])}/{r[2].replace('-', '')}", rd, r[3], r[0]))
    except Exception as e: print("   ", type(e).__name__, e); return
    got = sorted({(abs(v), x[:3], c, bool(s0), v, str([k[:28] + "=" + v for k, v in d.items()])) for x, c, u, s0, e, v, d in rows if e == per and v and len(d) <= 1 and re.search(pat, c)}, reverse=True)[:n]
    for _, x, c, s0, v, d in got: print(f"    {x}:{c} {'flow' if s0 else ''} {d if d != '[]' else ''} = {F(v)}")
import sec_statements as sst, fetch_sec as fs
def try_(t, at, ask=(), keys=("totalAssets", "totalLiabilities", "totalEquity", "totalStockholdersEquity", "temporaryEquity")):
    c = CIK[t]; cf, _ = lib.facts(c); lib.add(cf, lib.plus(c)); fr = lambda u: (print("     GET", u[-60:]), rd(u))[1]
    F = rep.Filings(cf, c, fr)
    try:
        d = sst.build(cf, fye=S[c]["fye"], ticker=t, facts_from=fs.facts_from, cik=c, fetch=fr, ask=ask)
    except Exception as e: print("  build", type(e).__name__, e); return
    print("== try", t, rep.reports_of(cf, at), "looked", d.get("looked"), "gross", d.get("gross"))
    for b in ("balanceQuarterly", "balance"):
        for r in d[b][:2]: print("    ", b, r["date"], {k: (r.get(k), str(r["_src"].get(k))[:80]) for k in keys if r.get(k) is not None})
try_("AIV", "2026-09-30"); try_("JACS", "2025-12-31", ("totalLiabilities",)); try_("BHR", "2025-12-31", ("totalLiabilities",)); try_("NGL", "2026-09-30", ("totalLiabilities",)); try_("RSG", "2025-12-31", ("revenue",)); try_("INR", "2026-09-30")
filing("BHR", "2025-12-31", r"Temporary|Redeem|^Liabilities|^StockholdersEquity|^Assets$|Convertible.*Pref|Minority", 24, ("10-Q", "10-K"))
filing("NPWR", "2026-09-30", r"^StockholdersEquity|Minority|Noncontrol|^Liabilities$|^Assets$", 24)
filing("WEC", "2026-09-30", r"^StockholdersEquity|Minority|Preferred|^Liabilities$|^Assets$", 24)
def row(t, per, pat, n=16): table(t, per, pat, n)
row("SKIL", "2026-01-31", "Cash"); row("CMS", "2026-09-30", "NetCashProvidedByUsedInOp|CashProvidedByUsedInOp|IncreaseDecrease.*Cash|PeriodIncrease"); row("DTE", "2026-09-30", "NetCashProvidedByUsedInOp|PeriodIncrease"); row("WS", "2026-08-31", "NetCashProvidedByUsedIn|CashProvidedByUsedIn|PeriodIncrease")
row("DD", "2025-12-31", "NetCashProvidedByUsedIn|CashProvidedByUsedIn|PeriodIncrease|EffectOf"); row("KBR", "2026-01-02", "NetCashProvidedByUsedIn|CashProvidedByUsedIn|PeriodIncrease|EffectOf"); row("AHRT", "2025-12-31", "NetCashProvidedByUsedIn|CashProvidedByUsedIn|PeriodIncrease|EffectOf"); row("NREF", "2025-12-31", "^NetIncome|ProfitLoss|PreferredStockDiv|IncomeLossAttr|IncomeLossFromCont")
print("files read", rd.read)
