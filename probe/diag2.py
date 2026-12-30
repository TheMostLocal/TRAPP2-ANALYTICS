import json, os, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
sys.path.insert(0, "pipeline"); sys.path.insert(0, "probe")
import lib, sec_statements as sst
from datetime import date
from multiprocessing import Pool
S = lib.subs()["subs"]
CIK = {t: c for c, s in S.items() if s for t in s["tickers"]}
items = json.load(open("probe/items.json"))
dd = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
CAND = {"revenue": r"^(Revenue|Sales(?!.*Tax)|Interest(AndDividend)?Income|InterestAndDividend|NoninterestIncome|InsuranceRev|Premium|RealEstateRev|OperatingLeas.*Income|InvestmentIncome|Royalt|GrossProfit|TotalRev|OtherIncome|Income(Loss)?From)",
        "netIncome": r"^(NetIncomeLoss|ProfitLoss|IncomeLossFromCont|IncomeLossAttr|MinorityInterestInNet)", "costOfRevenue": r"^(Cost|Direct|LaborAnd|OperatingCost|Food|GrossProfit|OilAndGas.*(Expense|Cost)|Lease.*Expense|OperatingExpenses|ProductionTax)",
        "operatingIncome": r"^(OperatingIncome|OperatingExpenses|CostsAndExp|IncomeLossFromContinuingOperationsBefore|ProfitLossFromOp|ProfitLossBefore|OperatingCostsAndExpenses|Benefits|InterestExpense|Nonoperating|OtherNonop)",
        "capitalExpenditure": r"^(PaymentsTo(Acquire|Develop|Explore|Construct)|PaymentsForCapital|PaymentsForSoftware|Capital(Expend|izedComp)|PurchaseOf(Prop|Intang|Oil|Expl|Invest)|PaymentsForConstr)",
        "operatingCashFlow": r"^(NetCashProvidedByUsedInOp|CashFlowsFromUsedInOp|CashProvided)", "cashAndCashEquivalents": r"^(Cash|RestrictedCash|InterestBearingDepositsIn|DueFrom)",
        "epsdiluted": r"^(EarningsPerShare|IncomeLossFromCont.*PerShare|.*EarningsLossPerShare|NetIncomeLoss.*Per|DistributableIncome.*Per)",
        "totalStockholdersEquity": r"^(StockholdersEquity$|StockholdersEquityIncl|Partners|Members|CommonStockholders|Equity|Temporary|Redeemable|Preferred|Minority|TreasuryStockV)",
        "totalLiabilities": r"^(Liabilities|LiabilitiesAnd|Temporary|Redeemable|Minority|StockholdersEquityIncl)", "totalAssets": r"^(Assets$|LiabilitiesAndS|EquityAndL)",
        "totalCurrentAssets": r"^(AssetsCurrent|CurrentAssets|AssetsHeldForSale|DisposalGroup.*Current)", "totalCurrentLiabilities": r"^(LiabilitiesCurrent|CurrentLiab|Liabilities(Noncurrent)?$)"}


def rows(cf, stmt, per):
    out = {}
    for tax in ("us-gaap", "ifrs-full"):
        for n, d in (cf["facts"].get(tax) or {}).items():
            for u, rs in d["units"].items():
                for r in rs:
                    if not r["end"] or dd(r["end"], per) > 20: continue
                    s = r.get("start"); k = dd(s, r["end"]) if s else 0
                    if stmt == "balance":
                        if s: continue
                        span = "i"
                    else:
                        if not s: continue
                        span = "q" if 80 <= k <= 100 else "y" if 330 <= k <= 400 else f"{round(k / 30.4)}m"
                    p = out.get((n, u, span))
                    if p is None or r["filed"] >= p[1]: out[(n, u, span)] = (r["val"], r["filed"])
    return out


def one(x):
    k, t, stmt, per, f = x[:5]
    c = CIK.get(t)
    if not c: return f"{k} {t} {stmt} {per} {f}: no CIK"
    cf, _ = lib.facts(c); lib.add(cf, lib.plus(c))
    st = "balance" if stmt.startswith("balance") else stmt
    R = rows(cf, st, per)
    want = "y" if st != "balance" and not stmt.endswith("Quarterly") else "q" if st != "balance" else "i"
    F = lambda v: f"{v:,.2f}" if abs(v) < 1e4 else f"{v / 1e6:,.1f}M"
    ha = {}
    for (n, u, sp), (v, fd) in R.items():
        if re.search(CAND.get(f, "^$"), n) and not re.search(r"Policy|Table|Unrecog|Restructur|ProForma|Tax(?!es)|Percent", n): ha.setdefault(n, []).append(f"{F(v)}{'' if sp == want or sp == 'i' else sp}")
    cand = "; ".join(f"{n}={','.join(v[:2])}" for n, v in sorted(ha.items(), key=lambda kv: len(kv[0]))[:11])
    if k == "D":
        ours, y, src = x[5:8]
        eq = sorted({n for (n, u, sp), (v, _) in R.items() if y and abs(v - y) <= 0.005 * abs(y)}, key=len)[:4]
        return f"D {t} {stmt} {per} {f}: ours {F(ours)} [{src[:80]}] yahoo {F(y)} ={eq} | {cand}"
    return f"M {t} {stmt} {per} {f} {x[5]} [{S[c]['sic']}]: {'NO FACTS AT DATE' if not R else ''} {cand}"


def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": os.environ["SEC_USER_AGENT"].strip(), "Accept-Encoding": "identity"}), timeout=60) as r: b = r.read()
        time.sleep(0.15); return b
    except Exception as e: return None


ln = lambda t: t.split("}")[-1]
def facts(xml):
    root = ET.fromstring(xml); ctx, out = {}, []
    for c in root:
        if ln(c.tag) == "context":
            e, s, dims = None, None, []
            for x in c.iter():
                n = ln(x.tag)
                if n == "startDate": s = 1
                elif n in ("endDate", "instant"): e = (x.text or "").strip()[:10]
                elif n in ("explicitMember", "typedMember"): dims.append((x.get("dimension") or "").split(":")[-1].replace("Axis", "") + "=" + ("".join(x.itertext()).strip().split(":")[-1]).replace("Member", ""))
            ctx[c.get("id")] = (s, e, dims)
    for x in root:
        cr = x.get("contextRef")
        if cr not in ctx or not x.get("unitRef"): continue
        try: v = float((x.text or "").strip())
        except ValueError: continue
        ns = x.tag[1:].split("}")[0]
        out.append((("" if "/us-gaap/" in ns else "own:") + ln(x.tag), *ctx[cr], v))
    return out


if __name__ == "__main__":
    lib.unpack()
    with Pool(4) as p:
        for l in p.map(one, [x for x in items if x[0] in "DM"], chunksize=4): print(l[:900])
    for k, t, _, per, lab, sev in [x for x in items if x[0] == "I"]:
        s = S[CIK[t]]
        rep = [r for r in s["rows"] if r[4] == per and r[0].startswith(("10-Q", "10-K", "20-F")) and not r[0].endswith("/A")]
        print(f"I {t} {lab}")
        for r in rep[:1]:
            base = f"https://www.sec.gov/Archives/edgar/data/{CIK[t]}/{r[2].replace('-', '')}"
            x = get(f"{base}/{re.sub('[.]html?$', '', r[3].split('/')[-1])}_htm.xml")
            if not x: print("   no instance"); continue
            fx = [q for q in facts(x) if not q[1] and q[2] == per]
            A = max([q[4] for q in fx if q[0] == "Assets" and not q[3]] or [0])
            seen = set()
            for n, _, e, dims, v in fx:
                if abs(v) >= 0.002 * A and len(dims) <= 1 and re.search(r"Temporary|Redeem|Mezz|Mandator|PartnersCapital|MembersEq|^StockholdersEquity|^Liabilities(And|$)|^Assets$|own:.*(Equity|Preferred|Interest)|PreferredStockValue|MinorityInterest", n) and (n, str(dims), v) not in seen:
                    if re.search(r"^(StockholdersEquity|PartnersCapital|Assets|Liabilities)", n) and dims: continue
                    seen.add((n, str(dims), v))
            for n, d, v in sorted(seen)[:26]: print(f"     {n} {d if d != '[]' else ''} = {v / 1e6:,.3f}M")
