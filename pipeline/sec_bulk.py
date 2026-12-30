#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/sec_bulk.py
#  z221 - EVERY COMPANY'S STATEMENTS IN ONE RUN (owner 12-18 0028 ET: "Can we find a more accurate balance sheet to read
#  from the net. I really need more data filled in here for more companies than just Nvidia"). The most accurate
#  balance sheet on the net is the filing itself: the SEC's XBRL company facts, as filed. pipeline/fetch_sec.py reads
#  them one company at a time (~400 a run, every US filer in ~6 runs); the SEC also republishes ALL of them every night
#  (~03:00 ET) as one file, companyfacts.zip (www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip, ~1.3 GB,
#  one CIK##########.json per filer). This reads that file once and builds every company's statements at the same time
#  - US filers in US GAAP, foreign private issuers in IFRS or US GAAP in the currency they report in
#  (pipeline/sec_statements.py, detect_basis) -> data/fin/<T>.json for every ticker in data/sec (cik + fiscal year end).
#  Skips the whole run when the SEC hasn't republished since the last one (Last-Modified). Keeps a data/fin file that
#  holds a NEWER filing than the bulk (fetch_sec read a filing after the SEC compiled the zip). Never fails the job.
#  z389 (Collin's 3:56 PM ET report, 12-30: 32 companies missing a core figure): the zip leaves out whole reports - 215 of
#  2,111 companies lacked one filed since November 2025, and this nightly build put the older statements back over what
#  fetch_sec.py had read from the filing. Now every report of the last 400 days the zip doesn't name (the SEC's quarterly form
#  index says which exist) is read from its own XBRL (sec_reports.py), 10-Q, 10-K, 20-F and 40-F alike, and a report that can't
#  be read tonight never costs the statements on file (sec_statements.lost). A balance sheet that doesn't add up is looked up
#  in its own filing for the redeemable shares it gives by class.
#  Env: SEC_USER_AGENT (required by the SEC: "Name email"), SEC_BULK_ZIP (a local copy - tests, or a re-run),
#       SEC_BULK_FORCE=1 (build even if the SEC hasn't republished), SEC_PLUS_PER_RUN (files read a night, 1500).
#  Run: python pipeline/sec_bulk.py   (.github/workflows/sec-bulk.yml, nightly after the SEC's rebuild)
# ============================================================
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_sec as fs  # noqa: E402 - facts_from (the one reader of company facts)
import sec_reports as rep  # noqa: E402 - z389: the reports the zip leaves out
import sec_statements as sst  # noqa: E402

BUILD = "z389"
PLUS_PER_RUN = int(os.environ.get("SEC_PLUS_PER_RUN") or 1500)        # files read a night: about 1,000 the first time, then only new reports
ROOT = Path(__file__).resolve().parent.parent
SEC_DIR = ROOT / "data" / "sec"
FIN_DIR = ROOT / "data" / "fin"
URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
NOT_COMPANIES = {"index.json", "shares.json", "cusips.json", "people.json"}


def log(*a):
    print(*a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _read(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def universe(sec_dir=SEC_DIR):
    """{cik: [(ticker, fiscalYearEnd)]} from fetch_sec's per-company docs (GOOG and GOOGL share one CIK)."""
    out = {}
    for p in sorted(Path(sec_dir).glob("*.json")):
        if p.name in NOT_COMPANIES or p.name.startswith("_"):
            continue
        d = _read(p)
        if not isinstance(d, dict) or not d.get("cik"):
            continue
        try:
            c = int(d["cik"])
        except (TypeError, ValueError):
            continue
        out.setdefault(c, []).append((d.get("ticker") or p.stem, (d.get("profile") or {}).get("fiscalYearEnd")))
    return out


def write_fin(fin_dir, t, st, named=()):
    """data/fin/<T>.json when its content changed (the stamp alone doesn't count) and it isn't holding a newer filing
    than this build. -> 'written' | 'same' | 'newer' | 'kept' (z389: it holds a report this build lacks)."""
    p = Path(fin_dir) / f"{t}.json"
    old = _read(p) or {}
    if old and sst.lost(old, st, named):
        return "kept"
    if ((old.get("latest") or {}).get("filed") or "") > ((st.get("latest") or {}).get("filed") or ""):
        return "newer"                                   # fetch_sec read a filing the zip doesn't have yet
    body = {k: v for k, v in st.items() if k not in ("updated", "via")}
    if old and {k: v for k, v in old.items() if k not in ("updated", "via")} == json.loads(json.dumps(body)):
        return "same"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(st, updated=now_iso()), separators=(",", ":")))
    tmp.replace(p)
    return "written"


class Reader:
    """sec.gov, at most `budget` filings a run and never more than ~8 a second (the SEC allows 10)."""

    def __init__(self, ua, budget=PLUS_PER_RUN, pause=0.12):
        self.ua, self.left, self.pause, self.read = ua, budget, pause, 0

    def __call__(self, url):
        if self.left <= 0:
            raise RuntimeError("tonight's reads are used up")
        self.left -= 1
        for k in range(2):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept-Encoding": "identity"}), timeout=60) as r:
                    b = r.read()
                time.sleep(self.pause)
                self.read += 1
                return b
            except urllib.error.HTTPError as e:
                if e.code == 404 or k:
                    raise
            except OSError:
                if k:
                    raise
            time.sleep(2)


def asked(audit):
    """z389: {ticker: the lines the last audit found more than 5 % from Yahoo's}: their filing is looked into for a cause the
    filing itself proves (sec_statements.from_filings, sec_reports.gross_revenue); with none, nothing changes."""
    out = {}
    for x in (audit or {}).get("items") or []:
        if x.get("kind") == "disagree" and x.get("ticker") and x.get("field"):
            out.setdefault(x["ticker"], set()).add(x["field"])
    return out


def build_all(zip_path, uni, fin_dir=FIN_DIR, fetch=None, reports=None, held=None):
    """Every company of `uni` found in the zip -> its statements, written. -> counts.
    z389: reports = {cik: [(filed, accession, form, document)]} filed in the last year (sec_reports.known), fetch = bytes of a
    sec.gov address; held = accession numbers known to be a parent's combined report (added to)."""
    c = Counter()
    c["universe"] = len(uni)
    asks = asked(_read(Path(fin_dir) / "audit.json"))
    basis = Counter()
    reports, held, unread = reports or {}, held if held is not None else {}, {}
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        for cik in sorted(uni):
            name = f"CIK{cik:010d}.json"
            if name not in names:
                c["notInZip"] += 1                       # no XBRL facts (a fund, a trust, an older filer)
                continue
            try:
                cf = json.loads(z.read(name))
            except Exception:
                c["unreadable"] += 1
                continue
            tickers = uni[cik]
            in_zip, added = rep.named(cf), {}
            if fetch and reports.get(cik):               # z389: the reports the zip leaves out
                added, left = rep.complete(cf, cik, reports[cik], fetch, held=held)
                c["plusCompanies"] += bool(added)
                c["plusReports"] += len(added)
                for acc, why in left.items():
                    if why.startswith("a combined report"):
                        held[acc] = why
                    else:
                        unread[f"{tickers[0][0]} {acc}"] = why
            try:
                st = sst.build(cf, fye=tickers[0][1], ticker=tickers[0][0], facts_from=fs.facts_from, cik=cik, fetch=fetch,
                               old=_read(Path(fin_dir) / f"{tickers[0][0]}.json"), ask=asks.get(tickers[0][0]) or ())
            except Exception as e:                       # noqa: BLE001 - one company never stops the run
                c["failed"] += 1
                log(f"{tickers[0][0]}: statements {type(e).__name__}: {e}")
                continue
            if st and added:
                st["plus"] = sorted(added)
            if not st:
                c["noStatements"] += 1                   # no revenue / assets / net income in a 10-K, 10-Q, 20-F or 40-F
                continue
            c["companies"] += 1
            basis[f"{st.get('taxonomy')} {st.get('currency')}"] += 1
            rt = st.get("readThrough") or {}
            try:                                         # z229: the facts hold a filing 30+ days newer than the one read
                behind = bool(rt) and (sst._d(rt["newestFiled"]) - sst._d(rt.get("read") or "1900-01-01")).days > 30
            except Exception:                            # noqa: BLE001
                behind = False
            if behind:
                c["readBehind"] += 1
                ex = c.setdefault("readBehindExamples", {})
                if isinstance(ex, dict) and len(ex) < 40:
                    ex[tickers[0][0]] = rt
            for i, (t, fye) in enumerate(tickers):
                doc = st if i == 0 or fye == tickers[0][1] else dict(sst.build(cf, fye=fye, ticker=t, facts_from=fs.facts_from, cik=cik, old=st),
                                                                     **({"plus": st["plus"]} if st.get("plus") else {}))
                doc = dict(doc, ticker=t, cik=cik, via="sec-bulk")
                c[write_fin(fin_dir, t, doc, in_zip)] += 1
    c["basis"] = dict(basis)
    if unread:
        c["plusUnread"] = dict(list(unread.items())[:200])
    return c


def download(url, dest, ua, since=None, tries=3):
    """The zip -> dest. -> ('new', last_modified) | ('unchanged', last_modified)."""
    hdr = {"User-Agent": ua, "Accept-Encoding": "identity"}
    if since:
        hdr["If-Modified-Since"] = since
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=hdr)
            with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
                lm = r.headers.get("Last-Modified")
                shutil.copyfileobj(r, f, length=1 << 20)
            return "new", lm
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return "unchanged", since
            err = e
        except Exception as e:                           # noqa: BLE001
            err = e
        time.sleep(10 * (k + 1))
    raise RuntimeError(f"companyfacts.zip not downloaded: {type(err).__name__}: {err}")


def run(zip_path=None, sec_dir=SEC_DIR, fin_dir=FIN_DIR, ua=None, force=False):
    t0 = time.time()
    state_p = Path(fin_dir) / "_bulk.json"
    state = _read(state_p) or {}
    uni = universe(sec_dir)
    if not uni:
        log("::warning::no companies in data/sec - nothing to build")
        return {"universe": 0}
    tmp = None
    if zip_path is None:
        if not ua:
            log("::warning::SEC_USER_AGENT is not set - the SEC refuses requests without one; bulk statements not built")
            return {"universe": len(uni)}
        tmp = Path(tempfile.mkdtemp()) / "companyfacts.zip"
        got, lm = download(URL, tmp, ua, None if force else state.get("lastModified"))
        if got == "unchanged":
            log(f"companyfacts.zip unchanged since {lm} - nothing to rebuild")
            return {"universe": len(uni), "unchanged": True}
        zip_path, mb = tmp, tmp.stat().st_size / 1e6
        log(f"companyfacts.zip {mb:,.0f} MB (Last-Modified {lm}) in {time.time() - t0:.0f}s")
    else:
        lm = state.get("lastModified")
    held = dict(state.get("combined") or {})             # z389: reports that turned out to be a parent's: not asked for again
    fetch, reports, quarters = None, {}, 0
    if ua:
        fetch = Reader(ua)
        reports, quarters = rep.known(set(uni), date.today(), fetch)
        log(f"z389: {sum(map(len, reports.values())):,} periodic reports of {len(reports):,} companies in the last {rep.DAYS} days ({quarters} index files)")
    try:
        c = build_all(zip_path, uni, fin_dir, fetch, reports, held)
    finally:
        if tmp:
            shutil.rmtree(tmp.parent, ignore_errors=True)
    c = dict(c, seconds=round(time.time() - t0, 1))
    if c.get("companies"):
        Path(fin_dir).mkdir(parents=True, exist_ok=True)
        state_p.write_text(json.dumps({"build": BUILD, "lastModified": lm, "at": now_iso(), "counts": c, "combined": held}, separators=(",", ":")))
    log(f"sec bulk {BUILD}: {c.get('companies', 0)} of {c.get('universe', 0)} companies' statements · written {c.get('written', 0)} · "
        f"unchanged {c.get('same', 0)} · kept newer {c.get('newer', 0)} · kept with a report not read tonight {c.get('kept', 0)} · not in the zip {c.get('notInZip', 0)} · no statements "
        f"{c.get('noStatements', 0)} · failed {c.get('failed', 0)} · {c.get('basis')} · {c['seconds']}s")
    if fetch:
        log(f"z389: reports the SEC's file leaves out, read from their own XBRL: {c.get('plusReports', 0)} of {c.get('plusCompanies', 0)} companies; "
            f"not read {len(c.get('plusUnread') or {})}; a parent's combined report {len(held)}; {fetch.read} filings read")
        for k, why in list((c.get("plusUnread") or {}).items())[:15]:
            log(f"  not read: {k}: {why}")
        if fetch.left <= 0:
            log(f"::warning::the night's {PLUS_PER_RUN} filing reads were used up - the rest are read on the next run (SEC_PLUS_PER_RUN)")
    if c.get("readBehind"):                             # z229: a newer annual / quarterly report in the facts that isn't read
        ex = c.get("readBehindExamples") or {}
        log(f"::warning::{c['readBehind']} companies' facts hold a periodic filing 30+ days newer than the one read: "
            + "; ".join(f"{t} {v.get('form')} filed {v.get('newestFiled')} ({v.get('taxonomy')} {v.get('unit')}; read {v.get('read')})"
                        for t, v in list(ex.items())[:12]))
    return c


def main():
    try:
        run(os.environ.get("SEC_BULK_ZIP") or None, ua=(os.environ.get("SEC_USER_AGENT") or "").strip() or None,
            force=os.environ.get("SEC_BULK_FORCE") == "1")
    except Exception as e:                               # noqa: BLE001 - never fails the job
        import traceback
        traceback.print_exc()
        log(f"::warning::bulk statements not built: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
