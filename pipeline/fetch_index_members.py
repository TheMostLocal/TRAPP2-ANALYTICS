#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/fetch_index_members.py
#
#  z136 - who is IN each index we report earnings for, with sector and weight.
#    SPY (S&P 500) and DIA (Dow 30): State Street's daily holdings file (ticker, weight, GICS sector).
#    QQQ (Nasdaq-100): Wikipedia's components table (ticker, GICS sector; weights from market cap
#    later); z348: that page has no table any more, so then the QQQ fund's own holdings as filed with the SEC (data/funds/
#    QQQ.json - a quarter's end, public 60 days later: `asOf` and the source say which). The S&P 500 falls back to
#    Wikipedia's list if State Street's file fails; the S&P 400 / 600 to State Street's other funds on them (SPMD, SPSM).
#  -> data/earnings/universe.json { updatedAt, indices: { SPY: { name, source, members: [
#       { ticker, name, sector, weight } ] }, QQQ: {...}, DIA: {...} } }
#  Mondays before noon, or any run while one of the five is missing (--if-due, z348: MDY and SLY waited a week). A fetch that fails keeps the previous members - never an empty index.
# ============================================================
import io
import re
import sys
import urllib.request

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from earnings_common import OUT, now_iso, read, sector_of, write, yahoo_symbol, num

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
SSGA = "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-{}.xlsx"
WIKI = {"SPY": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
        "QQQ": "https://en.wikipedia.org/wiki/Nasdaq-100",
        "DIA": "https://en.wikipedia.org/wiki/Dow_Jones_Industrial_Average"}
NAMES = {"SPY": "S&P 500", "QQQ": "Nasdaq-100", "DIA": "Dow Jones 30",
         "MDY": "S&P MidCap 400", "SLY": "S&P SmallCap 600"}      # z340 (Collin 12-29: 'more indexes'): State Street files too
# the fewest members a list may have before it is believed (a short read keeps the previous list)
MIN_MEMBERS = {"SPY": 90, "QQQ": 90, "DIA": 25, "MDY": 350, "SLY": 500}


ORDER = ("SPY", "DIA", "QQQ", "MDY", "SLY")
SSGA_ALSO = {"MDY": "SPMD", "SLY": "SPSM"}       # z348: State Street's other fund on the same index
FUNDS = OUT.parent / "funds"
MAPS = Path(__file__).resolve().parent.parent / "config" / "index_members.json"


def log(*a):
    print("[members]", *a, flush=True)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def from_ssga(etf):
    import pandas as pd
    raw = pd.read_excel(io.BytesIO(get(SSGA.format(etf.lower()))), header=None)
    hdr = next(i for i in range(min(15, len(raw))) if "Ticker" in [str(x).strip() for x in raw.iloc[i].tolist()])
    df = raw.iloc[hdr + 1:].copy()
    df.columns = [str(x).strip() for x in raw.iloc[hdr].tolist()]
    out = []
    scol = next((c for c in df.columns if "sector" in c.lower()), None)      # z140: "Sector" / "GICS Sector" / none
    for _, r in df.iterrows():
        t = yahoo_symbol(r.get("Ticker"))
        w = num(r.get("Weight"))
        if not t or t in ("-", "NAN", "CASH_USD") or w is None or w <= 0:
            continue
        out.append({"ticker": t, "name": str(r.get("Name") or "").strip(), "sector": sector_of(r.get(scol)) if scol else None, "weight": round(w / 100, 8)})
    return out


def from_wiki(etf):
    import pandas as pd
    tables = pd.read_html(io.BytesIO(get(WIKI[etf])))
    log(f"{etf}: Wikipedia tables {[(len(t), [str(c)[:14] for c in t.columns][:4]) for t in tables][:8]}")
    # z140: the components table = the one with a ticker column and the most rows
    tables = sorted(tables, key=lambda t: -len(t))
    for tb in tables:
        cols = {str(c).strip().lower(): c for c in tb.columns}
        tc = cols.get("symbol") or cols.get("ticker") or next((c for k, c in cols.items() if "ticker" in k or "symbol" in k), None)
        if tc is None or len(tb) < (25 if etf == "DIA" else 90):
            continue
        sc = cols.get("gics sector") or cols.get("sector") or cols.get("industry")
        nc = cols.get("security") or cols.get("company") or cols.get("name")
        out = [{"ticker": yahoo_symbol(r[tc]), "name": str(r[nc]).strip() if nc is not None else "",
                "sector": sector_of(r[sc]) if sc is not None else None, "weight": None} for _, r in tb.iterrows()]
        return [m for m in out if m["ticker"]]
    return []


def plain(name):
    """'HONEYWELL AEROSPACE INC' and 'Honeywell Aerospace Inc.' -> the same key."""
    n = re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower())
    return " ".join(w for w in n.split() if w not in ("inc", "corp", "co", "plc", "nv", "n", "v", "ltd", "the", "class", "a", "b", "c", "corporation", "company"))


def from_nport(etf, known=()):
    """z348: an index's members from the holdings its fund filed with the SEC (N-PORT, pipeline/fetch_nport.py): every
    common stock with its weight; a CUSIP without a ticker through config/index_members.json, else the name in another
    index's list (`known`). -> (members, as-of date, source text)"""
    d = read(FUNDS / f"{etf}.json", {}) or {}
    maps = read(MAPS, {}) or {}
    names = {}
    for m in known:
        names.setdefault(plain(m.get("name")), set()).add(m["ticker"])
    out, lost = [], []
    for r in d.get("rows") or []:
        if len(r) < 8 or r[7] != "EC" or not (num(r[3]) or 0) > 0:
            continue                                          # cash, futures, preferreds
        hit = names.get(plain(r[1])) or set()
        t = r[0] or (maps.get("byCusip") or {}).get(r[2]) or (next(iter(hit)) if len(hit) == 1 else None)
        if not t:
            lost.append(r[1])
            continue
        out.append({"ticker": yahoo_symbol(t), "name": str(r[1] or "").strip(), "sector": sector_of((maps.get("sectors") or {}).get(t)), "weight": round(num(r[3]) / 100, 8)})
    if lost:
        log(f"{etf}: {len(lost)} holdings of the filing have no ticker: {', '.join(lost[:8])}")
    return out, d.get("period"), f"{d.get('name') or etf}'s holdings of {d.get('period')} (SEC N-PORT, filed {d.get('filed')})"


def due(doc, now=None):
    """Read again? An index missing or short, or Monday before noon in New York and not read yet today."""
    now = (now or datetime.now(ZoneInfo("UTC"))).astimezone(ZoneInfo("America/New_York"))
    idx = (doc or {}).get("indices") or {}
    short = [e for e in ORDER if len((idx.get(e) or {}).get("members") or []) < MIN_MEMBERS[e]]
    if short:
        return f"no believable list yet for {', '.join(short)}"
    if now.weekday() == 0 and now.hour < 12:
        return "Monday's refresh"
    return None


def main(argv=None):
    old = read(OUT / "universe.json", {}) or {}
    if "--if-due" in (sys.argv[1:] if argv is None else argv):
        why = due(old)
        log(why or "kept (refreshed on Mondays, or while an index is missing)")
        if not why:
            return 0
    idx = dict(old.get("indices") or {})
    for etf in ORDER:
        members, source, as_of = [], None, None
        if etf in ("SPY", "DIA", "MDY", "SLY"):
            try:
                members, source = from_ssga(etf), "State Street daily holdings"
            except Exception as e:
                log(f"{etf}: State Street failed ({e}) - trying Wikipedia")
        if len(members) < MIN_MEMBERS[etf] and etf in SSGA_ALSO:
            try:
                members, source = from_ssga(SSGA_ALSO[etf]), f"State Street daily holdings ({SSGA_ALSO[etf]})"
            except Exception as e:
                log(f"{etf}: State Street's {SSGA_ALSO[etf]} failed ({e})")
        if len(members) < MIN_MEMBERS[etf] and etf in WIKI:
            try:
                members, source = from_wiki(etf), "Wikipedia components list"
            except Exception as e:
                log(f"{etf}: Wikipedia failed ({e})")
        if len(members) < MIN_MEMBERS[etf] and (FUNDS / f"{etf}.json").exists():
            members, as_of, source = from_nport(etf, [m for e in ("SPY", "DIA") for m in (idx.get(e) or {}).get("members") or []])
        # fill a missing sector from the S&P list (Dow / Nasdaq names are mostly S&P members)
        if members and len(members) < MIN_MEMBERS[etf]:
            log(f"{etf}: only {len(members)} members read (fewer than {MIN_MEMBERS[etf]}) - not believed")
            members = []
        if members:
            idx[etf] = {"name": NAMES[etf], "source": source, "updatedAt": now_iso(), "members": members}
            if as_of:
                idx[etf]["asOf"] = as_of                      # a filing's date, not today's list
            log(f"{etf}: {len(members)} members from {source}")
        else:
            log(f"{etf}: no members this run - keeping the previous list ({len((idx.get(etf) or {}).get('members') or [])})")
    # z140: State Street's file can come without sectors - take the GICS sector from Wikipedia's
    # S&P 500 list (the season table is by sector; without this every sector row read 0 / 0)
    spm = (idx.get("SPY") or {}).get("members") or []
    if spm and sum(1 for m in spm if m.get("sector")) < 0.9 * len(spm):
        try:
            wiki = {m["ticker"]: m.get("sector") for m in from_wiki("SPY") if m.get("sector")}
            n = 0
            for m in spm:
                if not m.get("sector") and wiki.get(m["ticker"]):
                    m["sector"] = wiki[m["ticker"]]
                    n += 1
            log(f"SPY: sectors filled from Wikipedia for {n} members ({sum(1 for m in spm if m.get('sector'))}/{len(spm)} now)")
        except Exception as e:
            log(f"SPY: sector fill failed ({e})")
    sp = {m["ticker"]: m.get("sector") for m in spm}
    for etf in ("DIA", "QQQ", "MDY", "SLY"):
        for m in (idx.get(etf) or {}).get("members") or []:
            if not m.get("sector"):
                m["sector"] = sp.get(m["ticker"])
    write(OUT / "universe.json", {"updatedAt": now_iso(), "indices": idx})
    return 0


if __name__ == "__main__":
    sys.exit(main())
