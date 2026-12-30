# SCRATCH (z389): every company's facts of the read, as the SEC's company facts list them (+ the reports they lack)
import gzip, json, tarfile
from pathlib import Path
GOT = Path("got")
K = ("start", "end", "val", "form", "fy", "fp", "filed", "accn")
SUBS = None
def subs():
    global SUBS
    if SUBS is None:
        SUBS = json.loads((GOT / "subs.json").read_text())
    return SUBS
def unpack():
    if not (GOT / "facts").exists():
        (GOT / "facts").mkdir()
        with tarfile.open(GOT / "facts.tar") as t: t.extractall(GOT / "facts", filter="data")
        (GOT / "plus").mkdir()
        with tarfile.open(GOT / "plus.tar") as t: t.extractall(GOT / "plus", filter="data")
def facts(cik):
    p = GOT / "facts" / f"{cik}.json.gz"
    d = json.loads(gzip.decompress(p.read_bytes())) if p.exists() else {"facts": {}}
    return {"facts": {tax: {c: {"units": {u: [{k: v for k, v in zip(K, r) if not (k == "start" and v is None)} for r in rs] for u, rs in us.items()}}
                            for c, us in cs.items()} for tax, cs in d["facts"].items() if tax != "_other"}}, d["facts"].get("_other")
def plus(cik):
    """the reports company facts lack: [(form, filed, acc, period, rows [tax, concept, unit, start, end, value, dims])]"""
    out = []
    for q in sorted((GOT / "plus" / str(cik)).glob("*.json.gz")):
        x = json.loads(gzip.decompress(q.read_bytes()))
        out.append((x["form"], x["filed"], x["acc"], x["period"], x["facts"]))
    return sorted(out, key=lambda x: x[1], reverse=True)
def add(cf, reports, forms=("10-Q", "10-K", "20-F", "40-F"), since="2025-11-01"):
    done = []
    for form, filed, acc, period, rows in reports:
        if form not in forms or filed < since: continue
        seen = set()
        for tax, c, u, s, e, v, dims in rows:
            if dims or tax not in ("us-gaap", "ifrs-full") or not e or (tax, c, u, s, e) in seen: continue
            seen.add((tax, c, u, s, e))
            r = {"end": e, "val": int(v) if float(v).is_integer() else v, "accn": acc, "fy": None, "fp": None, "form": form, "filed": filed}
            if s: r["start"] = s
            cf["facts"].setdefault(tax, {}).setdefault(c, {"units": {}})["units"].setdefault(u, []).append(r)
        if seen: done.append(acc)
    return done
