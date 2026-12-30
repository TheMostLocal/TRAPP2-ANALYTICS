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
    got = sorted({(abs(v), x[:3], c, bool(s0), v, str(list(d.values()))) for x, c, u, s0, e, v, d in rows if e == per and v and len(d) <= 1 and re.search(pat, c)}, reverse=True)[:n]
    for _, x, c, s0, v, d in got: print(f"    {x}:{c} {'flow' if s0 else ''} {d if d != '[]' else ''} = {F(v)}")
R1 = r"^(Revenue|Sales|Interest|Noninterest|Royalt|Operating|Costs|Gain|Income|Voyage|TimeCharter|Other.*Income|Net)"
filing("BSM", "2026-09-30", r"Preferred|Temporary|Mezz|Redeem|PartnersCapital|^Liabilities|Equity")
filing("NGL", "2026-09-30", r"Preferred|Temporary|Mezz|Redeem|PartnersCapital|^Liabilities|Equity")
filing("SO", "2026-09-30", r"Noncontrolling|Minority|^StockholdersEquity", 25)
filing("AIV", "2026-09-30", r".", 40)
filing("FMX", "2025-12-31", r"^ProfitLoss|Noncontrolling|^Income", 30)
filing("BAM", "2026-09-30", r"Equity|Noncontrolling|Interest|Preferred|Temporary", 30)
filing("DEO", "2026-06-30", r"Revenue|Excise|Sales", 20)
filing("EC", "2025-12-31", r"Cash(?!Flow)", 20)
filing("VIST", "2025-12-31", r"Cash(?!Flow)", 20)
filing("HAFN", "2025-12-31", r"Cash(?!Flow)", 20)
filing("BMA", "2025-12-31", r"Revenue|Interest|Income|Fee|Commission", 40)
filing("DLNG", "2025-12-31", r"Revenue|Voyage|Charter|Payments|Purchase|Income|Sales", 30)
filing("AVAL", "2025-12-31", r"Revenue|InterestIncome|^ProfitLoss", 15)
table("AOMN", "2026-09-30", R1, 24); table("AOMN", "2025-12-31", R1, 24)
table("RPT", "2026-09-30", R1, 24); table("RPT", "2025-12-31", R1, 24)
table("EARN", "2026-03-31", ".", 40); table("EARN", "2025-03-31", R1, 30); table("EARN", "2024-12-31", R1, 30)
table("EVTL", "2025-12-31", r"Revenue|Income|Grant|ProfitLoss|Expense", 30)
table("TVC", "2026-09-30", r"Liabilit|Equity|Proprietary|Capital(?!i)|Retained|Assets$|Debt", 45, ("i",))
filing("TVC", "2026-09-30", r"Liabilit|Equity|Proprietary|Retained|^Assets", 45)
table("DLR", "2025-06-30", r"OperatingIncome|OperatingExpen|Revenues", 10); table("SR", "2025-09-30", r"OperatingIncome", 10); table("SXI", "2025-12-31", r"^Assets$|Liabilities|Equity", 14)
table("THO", "2026-10-31", r"OperatingIncome|GrossProfit|SellingGen|IncomeLossFromCont|AmortizationOf|OtherNon|InterestExp", 14)
table("PBT", "2026-09-30", ".", 14); table("NMM", "2025-12-31", r"Equity|Capital|^Liab|^Assets", 14); table("SMFG", "2026-03-31", r"^Equity|^Liab|^Assets$|ProfitLoss", 14)
print("files read", rd.read)
