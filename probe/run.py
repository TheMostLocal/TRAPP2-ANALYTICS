# SCRATCH (z389): the new statements + audit against today's, every company. Prints only.
import json, os, subprocess, sys, time
from pathlib import Path
R = Path.cwd(); STAGE = sys.argv[1] if len(sys.argv) > 1 else "main"
if STAGE == "build":                                  # build <pipeline dir> <out dir> <new 0/1>
    pipe, out, new = sys.argv[2], Path(sys.argv[3]), sys.argv[4] == "1"
    sys.path.insert(0, pipe); sys.path.insert(1, str(R / "probe"))
    import lib, fetch_sec as fs, sec_statements as sst
    from multiprocessing import Pool
    if new: import sec_reports as rep, sec_bulk as sb
    ASK = json.loads((R / "probe/asks.json").read_text())
    S = lib.subs()["subs"]; out.mkdir(parents=True, exist_ok=True)
    PL = json.loads((R / "plus.json").read_text()) if new and (R / "plus.json").exists() else {}
    def one(c):
        s = S[c]
        if not s: return None
        cf, _ = lib.facts(c)
        if not cf["facts"]: return ("nofacts", s["tickers"][0])
        added = []
        if new:
            mine = {a for a, w in (PL.get(str(c)) or {}).items() if w == "ok"} if PL else None
            P = [r for r in lib.plus(c) if mine is None or r[2] in mine]
            added = lib.add(cf, P, since="2025-11-25")
        info = []
        f = None
        if new:
            rd = sb.Reader(os.environ["SEC_USER_AGENT"].strip(), 14, 0.5)
            f = lambda u: rd(u)
        for t in s["tickers"]:
            try:
                st = sst.build(cf, fye=s["fye"], ticker=t, facts_from=fs.facts_from, **({"cik": c, "fetch": f, "ask": ASK.get(s["tickers"][0]) or ()} if new else {}))
            except Exception as e:
                return ("fail", t, f"{type(e).__name__}: {e}")
            if st:
                try:
                    fx = fs.facts_from(rep.net_revenue(cf) if new and st.get("gross") else cf)
                    st["_facts"] = {k: {b: {r["end"]: r["val"] for r in (v.get(b) or [])[-5:]} for b in ("annual", "quarterly") if isinstance(v, dict)} for k, v in fx.items() if isinstance(v, dict)}
                except Exception as e: st["_facts"] = {"err": str(e)}
                st["cik"] = int(c)
                if added: st["plus"] = added
                (out / f"{t}.json").write_text(json.dumps(dict(st, updated="x")))
        return ("read", s["tickers"][0], rd.read) if new and rd.read else None
    with Pool(4) as p: res = [r for r in p.map(one, sorted(S, key=int), chunksize=8) if r]
    from collections import Counter
    print("  build", out.name, Counter(r[0] for r in res), [r for r in res if r[0] == "fail"][:10], "filings read for sheets:", [(r[1], r[2]) for r in res if r[0] == "read"])
    sys.exit()
if STAGE == "net":                                     # the real step over the network: index files + every left-out report
    sys.path.insert(0, sys.argv[2]); sys.path.insert(1, str(R / "probe"))
    import lib, sec_reports as rep, sec_bulk as sb
    from datetime import date
    S = lib.subs()["subs"]; f = sb.Reader(os.environ["SEC_USER_AGENT"].strip(), 1500); t0 = time.time()
    kn, q = rep.known({int(c) for c in S}, date(2026, 12, 30), f)
    print(f"index: {q} files, {sum(map(len, kn.values()))} reports, {len(kn)} companies, {time.time() - t0:.0f}s", flush=True)
    miss = [(c, s["tickers"][0]) for c, s in S.items() if s and {r[2] for r in s["rows"] if r[0] in rep.FORMS and r[1] >= "2025-11-25"} - {a for _, a, _, _ in kn.get(int(c), [])}]
    print("companies with a report the index lacks:", len(miss), miss[:12])
    out, why = {}, {}
    for c in sorted(kn):
        cf, _ = lib.facts(str(c)); n0 = {k: 0 for k in ()}
        a, l = rep.complete(cf, c, kn[c], f)
        if a or l: out[str(c)] = {**{k: "ok" for k in a}, **l}
        for k, w in l.items(): why[(S[str(c)] or {"tickers": ["?"]})["tickers"][0] + " " + k] = w
    (R / "plus.json").write_text(json.dumps(out))
    from collections import Counter
    print(f"added {sum(v == 'ok' for d in out.values() for v in d.values())} reports of {sum(any(v == 'ok' for v in d.values()) for d in out.values())} companies; {f.read} files read, {f.left} left; {time.time() - t0:.0f}s")
    print("not added:", Counter(w.split(' of ')[0] for w in why.values())); [print("   ", k, w) for k, w in list(why.items())[:60]]
    sys.exit()
if STAGE == "audit":
    pipe, fin, dst = sys.argv[2:5]; sys.path.insert(0, pipe)
    import fin_audit as fa
    fa.MAX_ITEMS = 10**6
    d = R / ("ad_" + Path(fin).name); d.mkdir(exist_ok=True)
    for n, tgt in (("fin", R / fin), ("sec", R / "data" / "sec")):
        if not (d / n).exists(): (d / n).symlink_to(Path(tgt).resolve())
    a = fa.run(str(R / "books"), d, {}, now="2026-12-30T21:00:00Z"); a.pop("_manual", None)
    Path(dst).write_text(json.dumps(a)); c = a["counts"]
    print("  audit", fin, {k: c.get(k) for k in ("equities", "withSec", "ok", "gaps", "stale", "check", "items", "heldBack", "headline", "explained", "notReported")}, a["byKind"])
    sys.exit()
env = dict(os.environ)
run = lambda *a: subprocess.run([sys.executable, "probe/run.py", *a], check=True, env=env)
sys.path.insert(0, "probe"); import lib; lib.unpack()
(R / "data/fin/_bulk.json").exists()
if os.environ.get("NET") == "1": run("net", "probe/new")
P = [subprocess.Popen([sys.executable, "probe/run.py", "build", *a], env=env) for a in (("pipeline", "fin_old", "0"), ("probe/new", "fin_new", "1"))]
[p.wait() for p in P]
for d in ("fin_old", "fin_new"): (R / d / "_bulk.json").write_text("{}")
P = [subprocess.Popen([sys.executable, "probe/run.py", "audit", *a], env=env) for a in (("pipeline", "fin_old", "a_old.json"), ("probe/new", "fin_new", "a_new.json"))]
[p.wait() for p in P]
subprocess.run([sys.executable, "probe/compare.py"], check=True)
if Path("probe/diag3.py").exists(): subprocess.run([sys.executable, "probe/diag3.py"], check=True)
