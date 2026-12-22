#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/stakes.py
#
#  z249 - EQUITY STAKES, BOTH WAYS (build order #6, TRAPP2-FIRM STATUS §1r entry 7). Owner 12-19 on Amazon's stake in
#  Anthropic: "this is something that needs to be picked up by the system and thrown into Amazons investing cash flow.
#  Also needs to be linked to Anthropic as it owns some of it". So every stake is one record seen from both sides - the
#  holder (what it owns, what that is worth) and the holding (who owns how much) - with three numbers kept apart
#  (entry 7's accounting note, standard GAAP):
#    cash      what the holder PAID for the stake - its investing cash flow, when paid (an outflow; a sale an inflow)
#    value     the stake at the holding's price (shares x price) - a balance-sheet item, re-marked every day
#    gain      value minus cost - non-cash: booked as non-operating (other) income, taken back out of operating cash
#              flow. The $300 billion of Amazon's Anthropic stake is NOT investing cash flow.
#
#  In (this repo, no network unless --verify):
#    config/stakes.json         the stakes no Schedule 13D / 13G shows (Anthropic's owners hold non-voting Class N stock,
#                               which needs none): share counts from Anthropic's final prospectus (424B4), the converted
#                               maximum, the cash paid as far as the sources itemise it, the Business Web edge each links to
#    data/web/money.json        the Business Web's filing-based 'owns' edges (13D / 13G, web_build.py) - shares from the
#                               holder's or the holding's data/sec/<T>.json row of the same accession
#    data/sec/shares.json       price, share count and market cap per ticker at the SEC run (shares.py, z202)
#  Out: data/derived/stakes.json - every stake with its shares, % of the holding, value and converted maximum at the
#    SEC run's prices, dollars per $1 of the holding's price, share of the holder's market cap, cost, gain on cost; byHolder
#    / byHolding indexes. The app re-marks the values to its own live prices (stakes.js); this file's values are "as of".
#  --verify (the SEC run, SEC_USER_AGENT): finds each holding's cited filing (its newest 424B4) on EDGAR and checks that
#    every 'verify' string - the share counts - appears in it, word for word; a stake is 'checked' only then. Done once per
#    filing (the result is kept); re-done when the config's strings change.
# ============================================================
import argparse
import html
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BUILD = "z249"
SCHEMA = "valuatio-stakes/v1"
ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "stakes.json"
MONEY = ROOT / "data" / "web" / "money.json"
SHARES = ROOT / "data" / "sec" / "shares.json"
SEC_DIR = ROOT / "data" / "sec"
OUT = ROOT / "data" / "derived" / "stakes.json"
UA = (os.environ.get("SEC_USER_AGENT") or "").strip()
ACCOUNTING = ("Cash paid for a stake is the holder's investing cash flow when it is paid. The stake's value (shares x price) "
              "is a balance-sheet item, re-marked every day. A gain on it is non-operating income - non-cash, taken back out "
              "of operating cash flow. The value is not cash flow.")


def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:                                   # noqa: BLE001
        return None


def _num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------------- the stakes ---
def curated(cfg):
    """config/stakes.json -> stake rows."""
    out = []
    for s in (cfg or {}).get("stakes") or []:
        if not (s.get("holder") and s.get("holding") and _num(s.get("shares"))):
            continue
        out.append({"id": s.get("id") or f"{s['holder']}>{s['holding']}", "holder": s["holder"], "holding": s["holding"],
                    "kind": "prospectus", "class": s.get("class"), "shares": int(s["shares"]),
                    "sharesMax": int(s["sharesMax"]) if _num(s.get("sharesMax")) else None, "maxWhy": s.get("maxWhy"),
                    "placementShares": int(s["placementShares"]) if _num(s.get("placementShares")) else None,
                    "holderEntity": s.get("holderEntity"), "cost": s.get("cost"), "web": s.get("web"),
                    "verify": list(s.get("verify") or []), "src": list(s.get("src") or [])})
    return out


def _sec_shares(ticker, acc, side, cache):
    """The share count a Schedule 13D / 13G of this accession reports, from data/sec/<ticker>.json (side 'stakes' for the
    holder, 'holders' for the holding)."""
    if not ticker or not acc:
        return None
    if ticker not in cache:
        cache[ticker] = _read(SEC_DIR / f"{ticker}.json") or {}
    for r in cache[ticker].get(side) or []:
        if r.get("acc") == acc and _num(r.get("shares")):
            return int(float(r["shares"]))
    return None


def filed(money, cur_pairs):
    """The Business Web's filing-based 'owns' edges (13D / 13G) that the curated file doesn't already cover."""
    out, cache = [], {}
    for e in (money or {}).get("edges") or []:
        if e.get("type") != "owns" or e.get("confidence") != "filing" or not str(e.get("id", "")).startswith("F"):
            continue
        h, t = e.get("from"), e.get("to")
        if not h or not t or (h, t) in cur_pairs:
            continue
        acc = next((ev.get("acc") for ev in reversed(e.get("events") or []) if ev.get("acc")), None)
        sh = _sec_shares(h, acc, "stakes", cache) or _sec_shares(t, acc, "holders", cache)
        ev = (e.get("events") or [{}])[-1]
        kind = "13F" if str(e["id"]).startswith("F13") else (e.get("kind13") or "13G")
        out.append({"id": e["id"], "holder": h, "holding": t, "kind": kind, "class": None,
                    "shares": sh, "pctFiled": _num(e.get("pct")), "filedDate": ev.get("date"), "acc": acc,
                    "holderEntity": e.get("holder"), "rule": e.get("rule"), "web": e["id"], "cost": None, "verify": [], "src": ["SEC"]})
    return out


def mark(rows, cfg, shares_doc):
    """Value, converted maximum, % of the holding, $ per $1 of its price, share of the holder's market cap, gain on cost -
    at the SEC run's prices (data/sec/shares.json)."""
    tick = (shares_doc or {}).get("tickers") or {}
    asof = (shares_doc or {}).get("asOf") or (shares_doc or {}).get("date")
    hold_cfg = (cfg or {}).get("holdings") or {}
    for r in rows:
        ht = tick.get(r["holding"]) or {}
        hd = tick.get(r["holder"]) or {}
        px = _num(ht.get("px"))
        so = _num(((hold_cfg.get(r["holding"]) or {}).get("sharesOutstanding") or {}).get("value")) or _num(ht.get("s"))
        sh = r.get("shares")
        r["price"] = px
        r["priceAsOf"] = asof
        r["holdingShares"] = int(so) if so else None
        # the prospectus counts against all of the holding's shares; a 13D / 13G / 13F keeps the percent of the class it filed
        r["pct"] = (round(sh / so * 100, 3) if (sh and so) else None) if r["kind"] == "prospectus" else r.get("pctFiled")
        if r.get("sharesMax") and so:
            extra = r["sharesMax"] - (sh or 0)
            r["pctMax"] = round(r["sharesMax"] / (so + extra) * 100, 3)
        r["value"] = round(sh * px, 2) if (sh and px) else None
        r["valueMax"] = round(r["sharesMax"] * px, 2) if (r.get("sharesMax") and px) else None
        r["perDollar"] = sh                               # dollars of value per $1 of the holding's price
        mc = _num(hd.get("mc"))
        r["holderMcap"] = mc
        r["shareOfHolderMcap"] = round(r["value"] / mc, 5) if (r.get("value") and mc) else None
        c = r.get("cost") or {}
        cu = _num(c.get("usd"))
        r["gain"] = round(r["value"] - cu, 2) if (r.get("value") is not None and cu is not None and not c.get("partial")) else None
        r["gainMultiple"] = round(r["value"] / cu, 2) if (r.get("value") and cu and not c.get("partial")) else None
    return rows


# ------------------------------------------------------------------------------------------------- the check ---
def _get(url, raw=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=90) as r:
        b = r.read()
    time.sleep(0.15)
    return b if raw else json.loads(b.decode())


INLINE = r"(?:b|i|u|em|strong|span|font|a|sup|sub|small|big|ins|del|ix:[a-z]+)"


def plain(doc_html):
    """A filing's HTML as plain text: scripts out, inline tags (b, span, font, ix: ...) removed so a number they split
    rejoins, block tags become a space, entities decoded, spaces collapsed."""
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", doc_html)
    t = re.sub(r"(?i)</?" + INLINE + r"(?:\s[^>]*)?/?>", "", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t)


def find_filing(sub, form):
    """The newest filing of this form in a company's submissions JSON -> (accession, primary document, date) or None."""
    rec = ((sub or {}).get("filings") or {}).get("recent") or {}
    forms = rec.get("form") or []
    for i, f in enumerate(forms):
        if f == form:
            return rec["accessionNumber"][i], rec["primaryDocument"][i], rec["filingDate"][i]
    return None


def check_strings(text, strings):
    found = [s for s in strings if s in text]
    return {"found": found, "missing": [s for s in strings if s not in text]}


def verify(cfg, rows, prev, fetch=None, now_iso=None):
    """{holding: {form, acc, url, filed, checkedAt, found, missing, ok}} - one fetch per holding's filing; a previous result
    for the same accession and strings is kept as it is."""
    fetch = fetch or _get
    out = {}
    for t, h in ((cfg or {}).get("holdings") or {}).items():
        want = sorted(set(sum((r.get("verify") or [] for r in rows if r["holding"] == t), [])
                          + list(((h.get("sharesOutstanding") or {}).get("verify")) or [])
                          + list(((h.get("placement") or {}).get("verify")) or [])))
        old = (prev or {}).get(t) or {}
        if old.get("ok") is not None and sorted(old.get("found", []) + old.get("missing", [])) == want and old.get("acc"):
            out[t] = old
            continue
        form, cik = (h.get("filing") or {}).get("form"), h.get("cik")
        if not (form and cik and want):
            continue
        try:
            sub = fetch(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", raw=False)
            hit = find_filing(sub, form)
            if not hit:
                out[t] = {"form": form, "ok": False, "why": f"no {form} in the submissions", "checkedAt": now_iso}
                continue
            acc, doc, date = hit
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
            text = plain(fetch(url).decode("utf-8", "replace"))
            res = check_strings(text, want)
            out[t] = {"form": form, "acc": acc, "url": url, "filed": date, "checkedAt": now_iso, **res, "ok": not res["missing"]}
        except Exception as e:                          # noqa: BLE001 - a failed check leaves the stakes unchecked
            out[t] = {"form": form, "ok": None, "why": f"{type(e).__name__}: {e}"[:200], "checkedAt": now_iso}
    return out


# ------------------------------------------------------------------------------------------------------- build ---
def build(cfg, money, shares_doc, prev_verified=None, verified=None, now=None):
    now_iso = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cur = curated(cfg)
    rows = cur + filed(money, {(r["holder"], r["holding"]) for r in cur})
    mark(rows, cfg, shares_doc)
    ver = verified if verified is not None else (prev_verified or {})
    for r in rows:
        if r["kind"] == "prospectus":
            v = ver.get(r["holding"]) or {}
            if v.get("ok") is None and not v.get("found"):
                r["checked"] = None
            else:
                r["checked"] = all(s in (v.get("found") or []) for s in r.get("verify") or []) if r.get("verify") else None
            r["checkedIn"] = {"form": v.get("form"), "acc": v.get("acc"), "url": v.get("url"), "filed": v.get("filed")} if v.get("acc") else None
        else:
            r["checked"] = True                         # read from the filing itself (13D / 13G XML)
    by_holder, by_holding = {}, {}
    for r in rows:
        by_holder.setdefault(r["holder"], []).append(r["id"])
        by_holding.setdefault(r["holding"], []).append(r["id"])
    totals = {}
    for h, ids in by_holder.items():
        vals = [r for r in rows if r["id"] in ids and r.get("value") is not None]
        mc = next((r.get("holderMcap") for r in rows if r["holder"] == h and r.get("holderMcap")), None)
        tv = round(sum(r["value"] for r in vals), 2) if vals else None
        totals[h] = {"stakes": len(ids), "valued": len(vals), "value": tv, "shareOfMcap": round(tv / mc, 5) if (tv and mc) else None}
    return {"schema": SCHEMA, "build": BUILD, "generatedAt": now_iso, "accounting": ACCOUNTING,
            "pricesAsOf": (shares_doc or {}).get("asOf") or (shares_doc or {}).get("date"),
            "holdings": (cfg or {}).get("holdings") or {}, "sources": (cfg or {}).get("sources") or {},
            "verified": ver, "stakes": rows, "byHolder": by_holder, "byHolding": by_holding, "holderTotals": totals}


def write_if_changed(path, doc, volatile=("generatedAt",)):
    old = _read(path)
    if isinstance(old, dict) and {k: v for k, v in old.items() if k not in volatile} == {k: v for k, v in doc.items() if k not in volatile}:
        return False
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="check the share counts against the filings on EDGAR (needs SEC_USER_AGENT)")
    a = ap.parse_args(argv)
    try:
        cfg, money, sh = _read(CONFIG), _read(MONEY), _read(SHARES)
        prev = (_read(OUT) or {}).get("verified") or {}
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ver = None
        if a.verify:
            if not UA:
                print("::warning::stakes: SEC_USER_AGENT not set - the share counts stay as last checked")
            else:
                ver = verify(cfg, curated(cfg), prev, now_iso=now_iso)
        doc = build(cfg, money, sh, prev_verified=prev, verified=ver)
        wrote = write_if_changed(OUT, doc)
        pro = [r for r in doc["stakes"] if r["kind"] == "prospectus"]
        print(f"[stakes {BUILD}] {len(doc['stakes'])} stakes ({len(pro)} from the prospectus, {len(doc['stakes']) - len(pro)} from "
              f"13D / 13G) · checked in the filing: {sum(1 for r in pro if r.get('checked'))} of {len(pro)} · "
              f"{'written' if wrote else 'unchanged'}")
        for t, v in (doc["verified"] or {}).items():
            if v.get("missing"):
                print(f"::warning::stakes: {t} {v.get('form')} {v.get('acc')} does not contain {', '.join(v['missing'])} - those stakes stay unchecked")
    except Exception as e:                              # noqa: BLE001 - never fails the job
        print(f"::warning::stakes failed: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
