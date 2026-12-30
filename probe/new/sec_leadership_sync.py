#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/sec_leadership_sync.py
#  z219 - data/sec/<T>.json (pipeline/fetch_sec.py + sec_more.py) -> the Supabase leadership database
#  (supabase/leadership_schema.sql, project TRAPP2-PORT+ANALYTICS): leadership_people, leadership_roles (a company's
#  roles replaced as a set - a role the filings no longer support is removed), leadership_events (8-K 5.02),
#  leadership_review (5.02s nothing was recognised in), insider_sales_144, sec_filing_digest (the newest 10-Q / 10-K).
#  Only companies whose leadershipAt / filings changed since the last sync (data/sec/_sync.json); SEC_SYNC_ALL=1 sends
#  every company. Secrets: SUPABASE_URL + SUPABASE_SERVICE_ROLE (or SUPABASE_SERVICE_KEY). Without them: dry run.
#  Never fails the workflow (exit 0; problems are printed as ::warning::).
# ============================================================
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sec_more import name_key  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SEC = ROOT / "data" / "sec"
STATE = SEC / "_sync.json"
BATCH = 500


def _sb_auth(key):
    """z345 (STATUS ⏰ 168 (a)): Supabase's new keys (sb_secret_... / sb_publishable_...) are not JWTs and go on the `apikey`
    header only. A legacy JWT key also goes on `Authorization: Bearer`, exactly as before - today's requests don't change,
    and a new key works the day it is swapped into the secret."""
    h = {"apikey": key}
    if isinstance(key, str) and key.startswith("eyJ") and key.count(".") == 2:
        h["Authorization"] = f"Bearer {key}"
    return h


def log(*a):
    print("[leadership-sync]", *a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _d(v):
    v = str(v or "")[:10]
    return v if len(v) == 10 and v[4] == "-" else None


def rows_for(t, doc):
    """One company's doc -> {table: [rows]} (pure; tests call it)."""
    lead = doc.get("leadership") or {}
    people, roles, events = [], [], []
    for k, p in (lead.get("people") or {}).items():
        if not k:
            continue
        people.append({"person_key": k, "name": (p.get("name") or k)[:120], "cik": p.get("cik")})
        for r in p.get("roles") or []:
            rid = f"{t}|{k}|{r.get('title')}|{r.get('start') or '-'}"
            roles.append({"role_id": rid[:300], "ticker": t, "person_key": k, "title": (r.get("title") or "")[:80],
                          "kind": r.get("kind") or "officer", "status": r.get("status") or "reported",
                          "start_date": _d(r.get("start")), "end_date": _d(r.get("end")), "end_inferred": bool(r.get("endInferred")),
                          "end_note": (r.get("endNote") or None), "source": r.get("source") or "8-K",
                          "acc": r.get("acc") or r.get("endAcc"), "as_of": _d(r.get("asOf"))})
    names = {p["person_key"]: p["name"] for p in people}
    cik = doc.get("cik")
    for e in doc.get("k502") or []:
        k = e.get("key")
        if not k:
            continue
        if k not in names:
            people.append({"person_key": k, "name": e.get("name") or k, "cik": None})
            names[k] = e.get("name")
        acc = e.get("acc") or ""
        events.append({"event_id": f"{acc}|{k}|{e.get('action')}|{'/'.join(e.get('titles') or [])}"[:300], "ticker": t, "person_key": k,
                       "name": e.get("name") or names.get(k), "action": e.get("action"), "titles": e.get("titles") or [],
                       "interim": bool(e.get("interim")), "effective": _d(e.get("effective")), "filed": _d(e.get("filed")), "acc": acc,
                       "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/" if cik and acc else None,
                       "sentence": (e.get("sentence") or "")[:600]})
    review = [{"acc": x.get("acc"), "ticker": t, "filed": _d(x.get("filed")), "event_date": _d(x.get("eventDate")),
               "excerpt": (x.get("excerpt") or "")[:1200]} for x in doc.get("k502Review") or [] if x.get("acc")]
    f144 = []
    for x in doc.get("form144") or []:
        if not x.get("acc"):
            continue
        f144.append({"acc": x["acc"], "ticker": t, "person_key": name_key(x.get("seller")) or None, "seller": (x.get("seller") or "?")[:120],
                     "seller_cik": x.get("sellerCik"), "relationship": x.get("relationship") or [], "broker": x.get("broker") or None,
                     "shares": x.get("shares"), "value": x.get("value"), "price": x.get("price"), "pct_out": x.get("pctOut"),
                     "sale_date": _d(x.get("saleDate")), "filed": _d(x.get("filed")), "plan_date": _d(x.get("planDate")),
                     "acquired": x.get("acquired") or [], "past3m": x.get("past3m") or [], "remarks": x.get("remarks") or None})
    dig = []
    p = doc.get("periodic") or {}
    if p.get("acc") and p.get("period"):
        dig.append({"acc": p["acc"], "ticker": t, "form": p.get("formFiled") or p.get("form"), "period": _d(p.get("period")),
                    "filed": _d(p.get("filed")), "url": p.get("url"),
                    "digest": {k: p.get(k) for k in ("form", "fy", "fp", "shares", "quarter", "prior", "balance", "split", "concentration", "plans", "text")}})
    seen, ppl = set(), []
    for x in people:
        if x["person_key"] not in seen:
            seen.add(x["person_key"])
            ppl.append(x)
    return {"leadership_people": ppl, "leadership_roles": roles, "leadership_events": events, "leadership_review": review,
            "insider_sales_144": f144, "sec_filing_digest": dig}


class Supa:
    def __init__(self, url, key, opener=None):
        self.url, self.key = url.rstrip("/"), key
        self.open = opener or urllib.request.urlopen

    def _req(self, method, path, body=None, prefer="resolution=merge-duplicates,return=minimal"):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{self.url}/rest/v1/{path}", data=data, method=method,
                                     headers={**_sb_auth(self.key), "Content-Type": "application/json", "Prefer": prefer})
        with self.open(req, timeout=60) as r:
            return r.status

    def upsert(self, table, rows, key):
        for i in range(0, len(rows), BATCH):
            self._req("POST", f"{table}?on_conflict={key}", rows[i:i + BATCH])

    def delete(self, table, query):
        self._req("DELETE", f"{table}?{query}", prefer="return=minimal")

    def select(self, table, query):
        """z267: GET rows (the cleanup's read of what a company has)."""
        req = urllib.request.Request(f"{self.url}/rest/v1/{table}?{query}", method="GET",
                                     headers={**_sb_auth(self.key), "Accept": "application/json"})
        with self.open(req, timeout=60) as r:
            return json.loads(r.read().decode() or "[]")


def _pg(v):
    """z267: one PostgREST in.() value - quoted, then URL-encoded. Role / event ids hold spaces ('Senior Vice President'),
    commas ('CEO, BCA') and apostrophes: sent raw, every cleanup since z219 failed ('URL can't contain control characters' -
    650 roles + 80 events warnings in the 12-23 0705 ET run), so stale rows stayed in Supabase."""
    return urllib.parse.quote('"' + str(v).replace('"', '') + '"', safe="")


def _chunks(vals, limit=1800):
    """in.() lists that keep each request's URL short (a big company's ids would pass the gateway's URL limit)."""
    out, cur, n = [], [], 0
    for v in vals:
        e = _pg(v)
        if cur and n + len(e) + 1 > limit:
            out.append(cur)
            cur, n = [], 0
        cur.append(e)
        n += len(e) + 1
    if cur:
        out.append(cur)
    return out


def cleanup(db, table, key, ticker, keep, scope=None):
    """z267: delete this company's rows of `table` whose `key` isn't kept - read first (one GET), then the stale ids in
    short chunks. scope: only rows whose acc is in it (events: a filing no longer held stays). -> how many were stale."""
    tq = "ticker=eq." + urllib.parse.quote(ticker, safe="")
    rows = db.select(table, f"{tq}&select={key}" + (",acc" if scope is not None else "") + "&limit=10000") or []
    keep, scope = set(keep or []), (set(scope) if scope is not None else None)
    stale = sorted({r.get(key) for r in rows if isinstance(r, dict) and r.get(key) and r.get(key) not in keep
                    and (scope is None or r.get("acc") in scope)})
    for ch in _chunks(stale):
        db.delete(table, f"{tq}&{key}=in.({','.join(ch)})")
    return len(stale)


KEYS = {"leadership_people": "person_key", "leadership_roles": "role_id", "leadership_events": "event_id",
        "leadership_review": "acc", "insider_sales_144": "acc", "sec_filing_digest": "acc"}
ORDER = ["leadership_people", "leadership_roles", "leadership_events", "leadership_review", "insider_sales_144", "sec_filing_digest"]


CLEANUP_V = 1     # z267: the first run with the encoded cleanup syncs every company once (since z219 every cleanup had failed)


def changed(doc, since):
    stamps = [doc.get("leadershipAt"), doc.get("secAt") if doc.get("form144") or doc.get("periodic") else None]
    return not since or any(s and s > since for s in stamps)


def sync(docs, db, since=None, all_=False):
    """docs {ticker: doc}; db: Supa or None (dry run). -> {table: n} sent."""
    sent = {t: 0 for t in ORDER}
    tick = [t for t, d in sorted(docs.items()) if all_ or changed(d, since)]
    batch = {t: [] for t in ORDER}
    role_sets, event_sets = {}, {}
    for t in tick:
        rows = rows_for(t, docs[t])
        for k in ORDER:
            batch[k] += rows[k]
        role_sets[t] = [r["role_id"] for r in rows["leadership_roles"]]
        event_sets[t] = ([r["event_id"] for r in rows["leadership_events"]],
                         sorted({r["acc"] for r in rows["leadership_events"] if r.get("acc")}))
    pk = {}
    for x in batch["leadership_people"]:
        old = pk.get(x["person_key"])
        if not old or (x.get("cik") and not old.get("cik")) or len(x["name"]) > len(old["name"]):
            pk[x["person_key"]] = dict(x, cik=x.get("cik") or (old or {}).get("cik"))
    batch["leadership_people"] = list(pk.values())
    for k in ORDER:
        uniq = {}
        for r in batch[k]:
            uniq[r[KEYS[k]]] = r
        batch[k] = list(uniq.values())
    if db is None:
        return {k: len(v) for k, v in batch.items()}, tick
    gone = {"leadership_roles": 0, "leadership_events": 0}
    for k in ORDER:
        if k == "leadership_roles":                       # a company's roles are replaced as a set
            for t, ids in role_sets.items():
                try:
                    gone[k] += cleanup(db, k, "role_id", t, ids)
                except Exception as e:
                    log(f"::warning::roles cleanup {t}: {e}")
        if k == "leadership_events":                      # z264: an event read again with new titles has a new id - the
            for t, (ids, accs) in event_sets.items():     # old row of the same filing goes (filings no longer held stay)
                if not accs:
                    continue
                try:
                    gone[k] += cleanup(db, k, "event_id", t, ids, scope=accs)
                except Exception as e:
                    log(f"::warning::events cleanup {t}: {e}")
        if batch[k]:
            db.upsert(k, batch[k], KEYS[k])
            sent[k] = len(batch[k])
    if any(gone.values()):
        log(f"stale rows deleted: {gone['leadership_roles']} role(s), {gone['leadership_events']} event(s)")
    return sent, tick


def main():
    url = (os.environ.get("SUPABASE_URL") or "").strip()
    key = (os.environ.get("SUPABASE_SERVICE_ROLE") or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    st = {}
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        pass
    since = None if os.environ.get("SEC_SYNC_ALL") == "1" else st.get("at")
    if st.get("cleanupV") != CLEANUP_V:
        since = None                                     # z267: once, every company - the stale rows of every failed cleanup go
    docs = {}
    for p in SEC.glob("*.json"):
        if p.name.startswith("_") or p.name in ("index.json", "people.json", "cusips.json", "shares.json"):
            continue
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        if isinstance(d, dict) and d.get("ticker"):
            docs[d["ticker"]] = d
    start = now_iso()
    if not url or not key:
        n, tick = sync(docs, None, since)
        log(f"SUPABASE_URL / service key not set - dry run: {len(tick)} companies, rows {n}")
        return 0
    try:
        n, tick = sync(docs, Supa(url, key), since)
        STATE.write_text(json.dumps({"at": start, "companies": len(tick), "rows": n, "cleanupV": CLEANUP_V}))
        log(f"{len(tick)} companies (changed since {since or 'ever'}) -> " + ", ".join(f"{k} {v}" for k, v in n.items()))
    except Exception as e:
        log(f"::warning::leadership sync failed: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
