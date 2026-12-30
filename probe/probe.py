#!/usr/bin/env python3
# SCRATCH (z389, Claude Duet) - reads the SEC once so that a fix can be tested on every company before it is proposed.
# Read only: writes nothing to this repo; the result is a 3-day artifact. Lives on a scratch branch, never on main.
import gzip, io, json, os, re, sys, tarfile, time, urllib.request, zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, "pipeline")
import sec_bulk as sb                                    # noqa: E402
UA = os.environ["SEC_USER_AGENT"].strip()
OUT = Path("out"); OUT.mkdir(exist_ok=True)
SINCE, NEW = "2021-01-01", (date.today() - timedelta(days=760)).isoformat()
FORMS = ("10-K", "10-Q", "20-F", "40-F")
ERR = {t for t in (Path("probe/tickers.txt").read_text().split())}
n_req = 0


def get(url, tries=3):
    global n_req
    for k in range(tries):
        try:
            n_req += 1
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=60) as r:
                b = r.read()
            time.sleep(0.11)
            return b
        except Exception as e:                           # noqa: BLE001
            if getattr(e, "code", None) == 404:
                return None
            time.sleep(1.5 * (k + 1))
    return None


ln = lambda t: t.split("}")[-1]
def facts(xml):
    """every number of an instance: [taxonomy, concept, unit, start, end, value, dims]"""
    root = ET.fromstring(xml)
    ctx, unit, out = {}, {}, []
    for c in root:
        if ln(c.tag) == "context":
            s = e = None; dims = []
            for x in c.iter():
                n = ln(x.tag)
                if n == "startDate": s = (x.text or "").strip()[:10]
                elif n in ("endDate", "instant"): e = (x.text or "").strip()[:10]
                elif n in ("explicitMember", "typedMember"): dims.append((x.get("dimension") or "").split(":")[-1] + "=" + ("".join(x.itertext()).strip().split(":")[-1]))
            ctx[c.get("id")] = (s, e, ";".join(dims))
        elif ln(c.tag) == "unit":
            m = [(x.text or "").strip().split(":")[-1] for x in c.iter() if ln(x.tag) == "measure"]
            div = any(ln(x.tag) == "divide" for x in c.iter())
            unit[c.get("id")] = "/".join(m) if div else "*".join(m)
    for x in root:
        cr, u = x.get("contextRef"), x.get("unitRef")
        if cr not in ctx or not u:
            continue
        ns = x.tag[1:].split("}")[0]
        tax = "us-gaap" if "/us-gaap/" in ns else "ifrs-full" if "ifrs" in ns else "dei" if "/dei/" in ns else "own"
        try:
            v = float((x.text or "").strip())
        except ValueError:
            continue
        out.append([tax, ln(x.tag), unit.get(u), ctx[cr][0], ctx[cr][1], v, ctx[cr][2]])
    return out


def main():
    t0 = time.time()
    uni = sb.universe()
    zp = Path("companyfacts.zip")
    sb.download(sb.URL, zp, UA)
    print("zip", zp.stat().st_size, time.time() - t0, flush=True)
    tf = tarfile.open(OUT / "facts.tar", "w")
    def add(tar, name, obj):
        b = gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), 9)
        ti = tarfile.TarInfo(name); ti.size = len(b); tar.addfile(ti, io.BytesIO(b))
    named = {}
    with zipfile.ZipFile(zp) as z:
        names = set(z.namelist())
        for cik in sorted(uni):
            nm = f"CIK{cik:010d}.json"
            if nm not in names:
                continue
            cf = json.loads(z.read(nm))
            acc, t = set(), {}
            for tax in ("us-gaap", "ifrs-full"):
                for c, d in ((cf.get("facts") or {}).get(tax) or {}).items():
                    for u, rows in (d.get("units") or {}).items():
                        keep = []
                        for r in rows:
                            if not str(r.get("form") or "").startswith(FORMS):
                                continue
                            acc.add(r.get("accn"))
                            if (r.get("end") or "") >= SINCE:
                                keep.append([r.get("start"), r["end"], r.get("val"), r.get("form"), r.get("fy"), r.get("fp"), r.get("filed"), r.get("accn")])
                        if keep:
                            t.setdefault(tax, {}).setdefault(c, {})[u] = keep
            for tax, cs in (cf.get("facts") or {}).items():          # which other taxonomies it files in
                if tax not in ("us-gaap", "ifrs-full", "dei", "srt", "ecd", "cyd", "ffd", "invest"):
                    t.setdefault("_other", []).append(tax)
            named[cik] = acc
            add(tf, f"{cik}.json.gz", {"name": cf.get("entityName"), "facts": t})
    tf.close()
    zp.unlink()
    print("facts", (OUT / "facts.tar").stat().st_size, time.time() - t0, flush=True)
    tf = tarfile.open(OUT / "plus.tar", "w")
    subs, miss = {}, []
    for cik in sorted(uni):
        b = get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        if not b:
            subs[cik] = None
            continue
        s = json.loads(b)
        r = (s.get("filings") or {}).get("recent") or {}
        rows = [x for x in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [], r.get("primaryDocument") or [],
                               r.get("reportDate") or [], r.get("isXBRL") or [0] * len(r.get("form") or [])) if x[0].startswith(FORMS + ("6-K", "N-CSR", "15", "25")) and x[1] >= NEW]
        rows = [x for x in rows if not x[0].startswith("6-K")] + [x for x in rows if x[0].startswith("6-K")][:12]
        subs[cik] = {"tickers": [t for t, _ in uni[cik]], "name": s.get("name"), "sic": s.get("sic"), "sicd": s.get("sicDescription"), "fye": s.get("fiscalYearEnd"), "rows": rows}
        got = 0
        for form, fd, acc, doc, rd, xb in rows:
            if form.startswith(FORMS) and acc not in named.get(cik, set()) and got < 8:
                got += 1
                base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
                d = doc.split("/")[-1]
                name, x = re.sub(r"\.html?$", "", d) + "_htm.xml", None
                if xb:
                    x = get(f"{base}/{name}")
                    if x is None:                                    # an exhibit carries the statements (40-F), or a plain .xml instance
                        idx = json.loads(get(f"{base}/index.json") or b"{}")
                        fs = [i["name"] for i in ((idx.get("directory") or {}).get("item") or [])]
                        c = [f for f in fs if f.endswith("_htm.xml")] or [f for f in fs if re.search(r"-\d{8}\.xml$", f)]
                        name = c[0] if c else None
                        x = get(f"{base}/{name}") if name else None
                try:
                    f = facts(x) if x else None
                except Exception as e:                               # noqa: BLE001
                    f, name = None, f"{name}: {type(e).__name__}: {e}"
                miss.append([subs[cik]["tickers"][0], cik, form, fd, acc, rd, xb, name, len(f) if f else 0])
                if f:
                    add(tf, f"{cik}/{acc}.json.gz", {"form": form, "filed": fd, "acc": acc, "doc": doc, "period": rd, "inst": name, "facts": f})
        if set(subs[cik]["tickers"]) & ERR:                          # the statements as the filing prints them, for the eye
            per = [x for x in rows if x[0].startswith(FORMS)]
            pick = [x for x in per if x[0].startswith(("10-K", "20-F", "40-F"))][:1] + [x for x in per if x[0].startswith("10-Q")][:1]
            for form, fd, acc, doc, rd, xb in pick:
                base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
                for k in range(2, 10):
                    h = get(f"{base}/R{k}.htm")
                    if h:
                        h = re.sub(rb"<script.*?</script>|<style.*?</style>", b"", h, flags=re.S)[:400000]
                        g = gzip.compress(h, 9); ti = tarfile.TarInfo(f"R/{subs[cik]['tickers'][0]}/{form.replace('/', '_')}_{rd}_{acc}/R{k}.htm.gz"); ti.size = len(g); tf.addfile(ti, io.BytesIO(g))
    tf.close()
    (OUT / "subs.json").write_text(json.dumps({"subs": subs, "missing": miss}, separators=(",", ":")))
    print("done", {p.name: p.stat().st_size for p in OUT.iterdir()}, "requests", n_req, "missing reports", len(miss), round(time.time() - t0), "s", flush=True)


main()
