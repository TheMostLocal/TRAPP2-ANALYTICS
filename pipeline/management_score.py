#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/management_score.py
#  z228 - THE MANAGEMENT SCORE (owner 12-17 2247 ET: "Good management should be followed, bad management shown";
#  12-17 2307 ET: the score into WIP; 12-18 1542 ET: "Please start on the management scores now").
#  Per company, 0-100, from what the company and its people FILED - nothing inferred about people, nothing typed in:
#    turnover   8-K Item 5.02 read line by line (sec_more.parse_502 -> doc.k502 / doc.leadership): CEO / CFO / Chair
#               departures, interim appointments, reinstatements, a CEO or CFO who left with no successor named;
#               companies whose 5.02s aren't read yet: the count of Item 5.02 filings (a weak, labelled signal)
#    conduct    a 5.02 sentence that cites cause / misconduct / a violation / an investigation (the sentence kept);
#               8-K 4.02 non-reliance on past financials (a restatement); 4.01 auditor change; 5.05 code-of-ethics
#               waiver or amendment; 3.01 delisting notice; 1.03 bankruptcy
#    insiders   Form 4: a selling cluster (3+ officers / directors selling in the open market within 30 days), a sale
#               within 90 days of the seller's own Rule 10b5-1 adoption (10-Q / 10-K Item 5 table), open-market buys
#               by officers / directors (a positive; the CEO or CFO more so); Form 144 notices are counted with the sales
#    pay        a compensation-only 5.02 (5.02(e): retention / equity awards) within 180 days after a CEO / CFO
#               departure - retention money after turmoil
#    stability  median tenure of the current officers whose start the 8-Ks give (3+ needed)
#  Score = 60 (nothing adverse on file) + the points below, clamped 0-100. Labels: 75+ strong, 60-74 steady,
#  45-59 watch, 30-44 weak, < 30 poor. Every point carries its reason, its date and the filing's link.
#  'Not scored' when the filings read so far are too thin to say anything: no 8-K 5.02 read yet AND fewer than 5
#  Form 4 trades + Form 144 notices in the window - shown as such, never as a neutral 60.
#  A score summarises disclosed events; it does not judge people. Windows are what the SEC run keeps: 8-K events
#  ~180 days, Form 4 ~90 days (+ older rows kept), 8-K 5.02 ~3 years (read in batches - z219 budget), 10-Q plans
#  the latest periodic report. Each company's window is written next to its score.
#  -> data/sec/management/index.json (compact {T: [score, label, evidence]}: the bot's 'management' factor, QUANT's
#     recorded 'mgmt' tag), data/sec/management/<letter>.json (every reason with its filing: the app's CEO / Leadership
#     tool and the filings card) and Supabase public.management_scores (supabase/management_schema.sql).
# ============================================================
import json
import os
import re
import statistics
import sys
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEC_DIR = ROOT / "data" / "sec"
SHARDS = SEC_DIR / "management"                   # its own folder: nothing that reads data/sec/*.json mistakes it for a company
OUT = SHARDS / "index.json"                       # compact: {T: [score, label, evidence]} for the bot, QUANT, lists
VERSION = 1
BASE = 60
NOT_DOCS = {"_sync.json", "cusips.json", "index.json", "shares.json", "management.json"}


def shard_of(ticker):
    c = (str(ticker or "_")[:1] or "_").lower()
    return c if c.isalnum() else "_"

# points (negative = adverse); caps keep one kind of event from deciding the score alone
PTS = {
    "ceo_left": -8, "cfo_left": -6, "chair_left": -3, "ceo_interim": -6, "cfo_interim": -4,
    "ceo_revolving": -6,          # 2+ CEO departures in 24 months
    "no_successor": -5,           # a CEO / CFO left and no one was named to the title within 60 days
    "reinstated": -3,
    "conduct_502": -20, "restatement": -20, "auditor": -3, "ethics_waiver": -3, "delisting": -6, "bankruptcy": -15,
    "f502_many": -3,              # 4+ Item 5.02 filings in 180 days at a company whose 5.02s aren't read yet
    "sell_cluster": -6, "sell_cluster_plan": -2, "sale_after_plan": -4,
    "buyer": 4, "ceo_cfo_buy": 4,
    "retention_after_turmoil": -3,
    "tenure_long": 6, "tenure_mid": 3, "tenure_short": -4,
}
CAPS = {"conduct": -30, "turnover": -24, "sell_cluster": -6, "sale_after_plan": -8, "buyer": 12}   # one selling cluster counts
CONDUCT_RX = re.compile(r"\b(for cause|misconduct|violat\w*|investigation|investigat\w+ (?:by|into)|code of (?:business )?conduct|"
                        r"inappropriate|wrongdoing|fraud\w*|terminated (?:his|her|their) employment for)\b", re.I)


def label_of(score):
    if score is None:
        return "not scored"
    return "strong" if score >= 75 else "steady" if score >= 60 else "watch" if score >= 45 else "weak" if score >= 30 else "poor"


def _d(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def filing_url(cik, acc, doc=None):
    """The SEC's own page for a filing: the primary document when known, else the filing index."""
    if not cik or not acc:
        return None
    a = str(acc).replace("-", "")
    if doc:
        return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a}/{doc}"
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a}/{acc}-index.htm"


def _title_set(titles):
    # z264: a unit head ('CEO, BDS', 'President and CEO of Boeing Global Services') is not the company's CEO
    t = " ".join(x for x in (titles or []) if ", " not in re.sub(r"^(?:Interim|Acting)\s+", "", str(x))).upper()
    out = set()
    if re.search(r"\bCEO\b|CHIEF EXECUTIVE", t):
        out.add("CEO")
    if re.search(r"\bCFO\b|CHIEF FINANCIAL", t):
        out.add("CFO")
    if re.search(r"(?<!VICE )(?<!VICE-)\bCHAIR", t):                # z264: a Vice Chair is not the Chair
        out.add("Chair")
    return out


def _is_officer_role(role):
    r = (role or "").lower()
    return bool(r) and ("director" in r or "officer" in r or "chief" in r or "ceo" in r or "cfo" in r or "president" in r
                        or "vp" in r or "vice president" in r or "general counsel" in r or "treasurer" in r or "secretary" in r)


def _ceo_cfo(role, doc=None, owner=None):
    """The company's CEO or CFO by the Form 4 role filed with the trade (the role at the time). z264: a unit head
    ('EVP, Pres. & CEO, BDS', 'CEO - Moody's Ratings') is not; a unit-style title that the leadership file reads as the
    company's own ('director, CEO, UHG'; 'President & CEO, Caleres') is."""
    try:
        import sec_more as sm
        ts = [re.sub(r"^Interim\s+", "", t) for t in sm.canon_titles(role or "")]
        if any(t in ("CEO", "Co-CEO", "CFO") for t in ts):
            return True
        if doc and owner and any(t.startswith(("CEO, ", "Co-CEO, ", "CFO, ")) for t in ts):
            p = ((doc.get("leadership") or {}).get("people") or {}).get(sm.name_key(sm.flip_name(owner))) or {}
            return any(re.sub(r"^Interim\s+", "", r.get("title") or "") in ("CEO", "Co-CEO", "CFO") for r in p.get("roles") or [])
        return False
    except Exception:                                    # noqa: BLE001 - the old reading if sec_more can't load
        r = (role or "").lower()
        return bool(re.search(r"\bceo\b|chief executive|\bcfo\b|chief financial", r))


def score_company(doc, today=None):
    """-> {score, label, base, points, reasons[], evidence{}, window{}} or {score: None, label: 'not scored', why}."""
    today = today or datetime.now(timezone.utc).date()
    cik = doc.get("cik")
    reasons, n_evidence = [], 0
    caps_used = {}

    def add(kind, pts, text, day=None, acc=None, doc_=None, cap=None):
        if cap:
            used = caps_used.get(cap, 0)
            lim = CAPS[cap]
            if (lim < 0 and used + pts < lim) or (lim > 0 and used + pts > lim):
                pts = lim - used
            if pts == 0:
                return
            caps_used[cap] = used + pts
        reasons.append({"pts": pts, "kind": kind, "text": text, "date": day, "url": filing_url(cik, acc, doc_) if acc else None})

    c24 = (today - timedelta(days=730)).isoformat()
    c180 = (today - timedelta(days=180)).isoformat()
    t_iso = today.isoformat()

    # ---------------------------------------------------------------------- turnover (8-K 5.02, read line by line)
    read502 = "k502Seen" in doc or "leadership" in doc
    k502 = [c for c in (doc.get("k502") or []) if (c.get("effective") or c.get("filed") or "") >= c24]
    ceo_out = []
    for c in sorted(k502, key=lambda x: x.get("effective") or x.get("filed") or ""):
        n_evidence += 1
        ts, act = _title_set(c.get("titles")), c.get("action")
        when = c.get("effective") or c.get("filed")
        who = f"{c.get('name')} ({', '.join(c.get('titles') or []) or 'officer'})"
        if act in ("resigned", "terminated", "not standing"):
            if "CEO" in ts:
                ceo_out.append(c)
                add("turnover", PTS["ceo_left"], f"CEO left: {who} - {act}", when, c.get("acc"), cap="turnover")
            elif "CFO" in ts:
                add("turnover", PTS["cfo_left"], f"CFO left: {who} - {act}", when, c.get("acc"), cap="turnover")
            elif "Chair" in ts:
                add("turnover", PTS["chair_left"], f"Chair left: {who} - {act}", when, c.get("acc"), cap="turnover")
            if ("CEO" in ts or "CFO" in ts) and act != "not standing":
                role = "CEO" if "CEO" in ts else "CFO"
                d0 = _d(when)
                named = any(role in _title_set(o.get("titles")) and o.get("action") in ("appointed", "elected")
                            and d0 and _d(o.get("filed") or o.get("effective")) and
                            abs((_d(o.get("filed") or o.get("effective")) - d0).days) <= 60 for o in k502)
                if not named and d0 and (today - d0).days > 60:
                    add("turnover", PTS["no_successor"], f"no permanent {role} named within 60 days of {c.get('name')}'s departure (in the 8-Ks read)",
                        when, c.get("acc"), cap="turnover")
        if act in ("appointed", "elected") and c.get("interim"):
            if "CEO" in ts:
                add("turnover", PTS["ceo_interim"], f"interim CEO: {who}", when, c.get("acc"), cap="turnover")
            elif "CFO" in ts:
                add("turnover", PTS["cfo_interim"], f"interim CFO: {who}", when, c.get("acc"), cap="turnover")
        if act == "reinstated":
            add("turnover", PTS["reinstated"], f"reinstated: {who}", when, c.get("acc"), cap="turnover")
        if CONDUCT_RX.search(c.get("sentence") or ""):
            s = re.sub(r"\s+", " ", c.get("sentence") or "").strip()
            add("conduct", PTS["conduct_502"], f"the 8-K cites conduct: \u201c{s[:220]}{'…' if len(s) > 220 else ''}\u201d", when, c.get("acc"), cap="conduct")
    if len(ceo_out) >= 2:
        add("turnover", PTS["ceo_revolving"], f"{len(ceo_out)} CEO departures in 24 months", ceo_out[-1].get("effective") or ceo_out[-1].get("filed"),
            ceo_out[-1].get("acc"), cap="turnover")

    # ---------------------------------------------------------------------- 8-K items (the ~180-day window)
    events = [e for e in (doc.get("events") or []) if (e.get("date") or "") >= c180]
    n502 = 0
    ITEM_PTS = (("4.02", "restatement", "8-K 4.02: non-reliance on previously issued financial statements (a restatement)"),
                ("1.03", "bankruptcy", "8-K 1.03: bankruptcy or receivership"),
                ("3.01", "delisting", "8-K 3.01: a delisting notice / failure to meet a listing rule"),
                ("4.01", "auditor", "8-K 4.01: the auditor changed"),
                ("5.05", "ethics_waiver", "8-K 5.05: the code of ethics was amended or waived"))
    for e in events:
        n_evidence += 1
        if "5.02" in (e.get("items") or []):
            n502 += 1
    for item, key, text in ITEM_PTS:                       # each kind once: the newest filing, with the count
        hits = sorted((e for e in events if item in (e.get("items") or [])), key=lambda e: e.get("date") or "")
        if hits:
            e = hits[-1]
            add("conduct", PTS[key], text + (f" ({len(hits)} filings in 180 days)" if len(hits) > 1 else ""), e.get("date"),
                e.get("acc"), e.get("doc"), cap="conduct")
    if not read502 and n502 >= 4:
        last = max((e for e in events if "5.02" in (e.get("items") or [])), key=lambda e: e.get("date") or "")
        add("turnover", PTS["f502_many"], f"{n502} Item 5.02 filings (officer / director changes or pay) in 180 days - not read line by line yet",
            last.get("date"), last.get("acc"), last.get("doc"), cap="turnover")

    # ---------------------------------------------------------------------- pay: retention after turmoil (5.02(e))
    for r in doc.get("k502Review") or []:
        d0 = _d(r.get("eventDate") or r.get("filed"))
        if not d0:
            continue
        if any(_d(c.get("effective") or c.get("filed")) and 0 <= (d0 - _d(c.get("effective") or c.get("filed"))).days <= 180
               for c in ceo_out + [c for c in k502 if "CFO" in _title_set(c.get("titles")) and c.get("action") in ("resigned", "terminated")]):
            ex = re.sub(r"\s+", " ", r.get("excerpt") or "").strip()
            if re.search(r"retention|equity award|grant|base salary|compensat", ex, re.I):
                add("pay", PTS["retention_after_turmoil"], f"pay set within 180 days of a CEO / CFO departure (5.02(e)): \u201c{ex[:160]}\u201d",
                    r.get("eventDate") or r.get("filed"), r.get("acc"))

    # ---------------------------------------------------------------------- insiders (Form 4, Form 144, 10b5-1)
    tx = [t for t in (doc.get("insiderTx") or []) if t.get("date") and t["date"] <= t_iso]     # a typo'd future date is not a trade
    n_evidence += len(tx)
    sales = sorted([t for t in tx if t.get("code") == "S" and _is_officer_role(t.get("role"))], key=lambda t: t["date"])
    # who sells under a Rule 10b5-1 plan (pre-arranged): Form 144's plan adoption date, the 10-Q / 10-K Item 5 table
    planned = {_name_key(r.get("seller")) for r in (doc.get("form144") or []) if r.get("planDate")}
    planned |= {_name_key(p.get("name")) for p in ((doc.get("periodic") or {}).get("plans") or []) if p.get("action") == "adopted"}
    planned.discard(None)
    done_until = None
    for i, t in enumerate(sales):
        d0 = _d(t["date"])
        if done_until and d0 <= done_until:
            continue
        win = [s for s in sales[i:] if (_d(s["date"]) - d0).days <= 30]
        who = sorted({s.get("owner") for s in win if s.get("owner")})
        if len(who) >= 3:
            val = sum((s.get("shares") or 0) * (s.get("price") or 0) for s in win)
            n_plan = sum(1 for w in who if _name_key(w) in planned)
            mostly = n_plan * 2 >= len(who)
            add("insiders", PTS["sell_cluster_plan" if mostly else "sell_cluster"],
                f"{len(who)} officers / directors sold in the open market within 30 days (${val/1e6:,.1f}M): "
                + ", ".join(who[:4]) + ("…" if len(who) > 4 else "")
                + (f" - {n_plan} of them under Rule 10b5-1 plans (pre-arranged)" if n_plan else ""),
                win[-1]["date"], win[-1].get("acc"), cap="sell_cluster")
            done_until = d0 + timedelta(days=30)
    plans = [p for p in ((doc.get("periodic") or {}).get("plans") or []) if p.get("action") == "adopted" and p.get("adopted")]
    seen_pl = {(_name_key(p.get("name")), p.get("adopted")) for p in plans}
    for r in doc.get("form144") or []:                       # Form 144: 'date of adoption of the 10b5-1 plan'
        k = _name_key(r.get("seller"))
        if r.get("planDate") and k and (k, r["planDate"]) not in seen_pl:
            plans.append({"name": r.get("seller"), "key": k, "adopted": r["planDate"], "action": "adopted"})
            seen_pl.add((k, r["planDate"]))
    if plans:
        f144 = doc.get("form144") or []
        for p in plans:
            a0, k = _d(p["adopted"]), p.get("key")
            if not a0 or not k:
                continue
            first = None
            for s in sales:
                okey = _name_key(s.get("owner"))
                if okey and okey == _name_key(p.get("name") or k.replace("-", " ")) and 0 <= (_d(s["date"]) - a0).days <= 90:
                    first = s
                    break
            if first:
                add("insiders", PTS["sale_after_plan"], f"{p.get('name')} sold {int((_d(first['date']) - a0).days)} days after adopting a Rule 10b5-1 plan "
                    f"({p['adopted']}; officers' cooling-off is 90 days)", first["date"], first.get("acc"), cap="sale_after_plan")
        n_evidence += len(f144)
    buys = [t for t in tx if t.get("code") == "P" and _is_officer_role(t.get("role"))]
    buyers = sorted({t.get("owner") for t in buys if t.get("owner")})
    for b in buyers:
        last = max((t for t in buys if t.get("owner") == b), key=lambda t: t["date"])
        val = sum((t.get("shares") or 0) * (t.get("price") or 0) for t in buys if t.get("owner") == b)
        add("insiders", PTS["buyer"], f"open-market buy by {b} ({last.get('role') or 'insider'}, ${val:,.0f})", last["date"], last.get("acc"), cap="buyer")
    if any(_ceo_cfo(t.get("role"), doc, t.get("owner")) for t in buys):
        t = max((t for t in buys if _ceo_cfo(t.get("role"), doc, t.get("owner"))), key=lambda t: t["date"])
        add("insiders", PTS["ceo_cfo_buy"], f"the CEO / CFO bought shares in the open market ({t.get('owner')})", t["date"], t.get("acc"))

    # ---------------------------------------------------------------------- stability: tenure of current officers
    starts = []
    for pk, p in ((doc.get("leadership") or {}).get("people") or {}).items():
        for r in p.get("roles") or []:
            if r.get("kind") == "officer" and r.get("status") == "current" and _d(r.get("start")):
                starts.append((today - _d(r["start"])).days / 365.25)
    tenure = round(statistics.median(starts), 1) if len(starts) >= 3 else None
    if tenure is not None:
        if tenure >= 5:
            add("stability", PTS["tenure_long"], f"current officers' median tenure {tenure} years ({len(starts)} with a start date on file)")
        elif tenure >= 3:
            add("stability", PTS["tenure_mid"], f"current officers' median tenure {tenure} years ({len(starts)} with a start date on file)")
        elif tenure < 1.5:
            add("stability", PTS["tenure_short"], f"current officers' median tenure {tenure} years ({len(starts)} with a start date on file)")

    window = {"k502": bool(read502), "events": len(events), "form4": len(tx), "form144": len(doc.get("form144") or []),
              "plans": len((doc.get("periodic") or {}).get("plans") or []), "from": c180 if not read502 else c24, "to": t_iso}
    if not read502 and len(tx) + len(doc.get("form144") or []) < 5:
        return {"score": None, "label": "not scored", "why": "too few filings read yet (no 8-K 5.02 read line by line, fewer than 5 Form 4 trades / Form 144 notices)",
                "window": window, "reasons": [r for r in reasons if r["pts"]]}
    pts = sum(r["pts"] for r in reasons)
    score = int(round(max(0, min(100, BASE + pts))))
    reasons.sort(key=lambda r: (-abs(r["pts"]), r.get("date") or ""), reverse=False)
    return {"score": score, "label": label_of(score), "base": BASE, "points": pts, "reasons": reasons, "evidence": n_evidence,
            "window": window, "tenure": tenure}


def _name_key(name):
    """The same person across forms (sec_more.name_key: sorted word tokens, initials / suffixes dropped)."""
    if not name:
        return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from sec_more import name_key
        return name_key(name) or None
    except Exception:
        w = sorted({x for x in re.split(r"[^a-z]+", str(name).lower()) if len(x) > 1})
        return "-".join(w) if w else None


def build(today=None, sec_dir=SEC_DIR):
    today = today or datetime.now(timezone.utc).date()
    out, n = {}, 0
    for f in sorted(Path(sec_dir).glob("*.json")):
        if f.name in NOT_DOCS:
            continue
        try:
            doc = json.loads(f.read_text())
        except Exception:
            continue
        t = doc.get("ticker") or f.stem
        n += 1
        out[t] = score_company(doc, today)
    scored = [v["score"] for v in out.values() if v.get("score") is not None]
    by = {}
    for v in out.values():
        by[v["label"]] = by.get(v["label"], 0) + 1
    return {
        "asOf": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "version": VERSION, "build": "z228",
        "shards": "data/sec/management/<first letter of the ticker, lower case>.json",
        "method": ("60 = nothing adverse on file; points from 8-K 5.02 (turnover, interim, no successor, conduct sentences), "
                   "8-K 4.02 / 4.01 / 5.05 / 3.01 / 1.03, Form 4 (selling clusters, open-market buys, sales within 90 days of a "
                   "10b5-1 adoption), 5.02(e) pay after a CEO / CFO exit, officer tenure; clamped 0-100. Labels: 75+ strong, 60-74 "
                   "steady, 45-59 watch, 30-44 weak, < 30 poor. A summary of disclosed events - not a judgement of people."),
        "points": PTS, "caps": CAPS,
        "counts": {"companies": n, "scored": len(scored), "byLabel": by,
                   "median": statistics.median(scored) if scored else None},
        "scores": out,
    }


# ---------------------------------------------------------------------------------------------- Supabase mirror
def rows_for(doc):
    rows = []
    for t, v in (doc.get("scores") or {}).items():
        rows.append({"ticker": t, "score": v.get("score"), "label": v.get("label"), "points": v.get("points"),
                     "evidence": v.get("evidence"), "reasons": v.get("reasons") or [], "window": v.get("window") or {},
                     "why_not": v.get("why"), "version": doc.get("version"), "as_of": doc.get("asOf")})
    return rows


def sync(doc):
    url = (os.environ.get("SUPABASE_URL") or "").strip()
    key = (os.environ.get("SUPABASE_SERVICE_ROLE") or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    rows = rows_for(doc)
    if not url or not key:
        print(f"[management] SUPABASE_URL / service key not set - dry run: {len(rows)} rows")
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from sec_leadership_sync import Supa          # the same REST client as the leadership database
    db = Supa(url, key)
    for i in range(0, len(rows), 500):
        db.upsert("management_scores", rows[i:i + 500], "ticker")
    print(f"[management] Supabase management_scores: {len(rows)} rows upserted")
    return len(rows)


def write(doc, out=OUT, shards=SHARDS):
    """The compact file + the shards (only shards whose content changed are rewritten)."""
    compact = {k: v for k, v in doc.items() if k != "scores"}
    compact["scores"] = {t: [v.get("score"), v.get("label"), v.get("evidence")] for t, v in sorted(doc["scores"].items())}
    Path(shards).mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(compact, separators=(",", ":"), ensure_ascii=False))
    parts = {}
    for t, v in doc["scores"].items():
        parts.setdefault(shard_of(t), {})[t] = v
    for k, part in parts.items():
        f = Path(shards) / f"{k}.json"
        body = {"asOf": doc["asOf"], "version": doc["version"], "scores": dict(sorted(part.items()))}
        old = None
        try:
            old = json.loads(f.read_text())
        except Exception:
            pass
        if old and old.get("scores") == body["scores"]:
            continue                                   # unchanged: keep the file (no daily churn)
        f.write_text(json.dumps(body, separators=(",", ":"), ensure_ascii=False))
    return len(parts)


def main():
    doc = build()
    write(doc)
    c = doc["counts"]
    print(f"[management] {c['companies']} companies, {c['scored']} scored (median {c['median']}), by label {c['byLabel']} -> {OUT.relative_to(ROOT)}")
    if "--sync" in sys.argv:
        try:
            sync(doc)
        except Exception as e:
            print(f"::warning::management_scores sync failed: {e}")


if __name__ == "__main__":
    main()
