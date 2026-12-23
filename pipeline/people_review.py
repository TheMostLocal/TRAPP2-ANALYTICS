# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/people_review.py
#  z265 - ONE PERSON, TWO SPELLINGS: REVIEW'S ANSWERS. The SEC leadership asks when two of a company's people could be
#  one person ('J. E. Davis' / 'James E. Davis' at DGX; sec_more.same_person_questions -> data/sec/same_person/open.json
#  -> the Market Wrap's Review feed -> the app's Review hub). The hub writes the answer into XTRAPP's reviewResolved:
#      person:<T>:<key>+<key>        = when it was decided (every decision, as for any Review card)
#      person:<T>:<key>+<key>#same   = when - 'Same person'
#      person:<T>:<key>+<key>#different = when - 'Different people'
#  This step (sec.yml, before fetch_sec.py) reads them and records each in data/sec/same_person/decisions.json, which
#  fetch_sec.py reads: 'same' merges the two in the leadership (one row, every spelling in 'aka'), 'different' keeps
#  them apart. A card marked reviewed with no answer is 'dismissed' - kept apart, not asked again. A recorded decision
#  stays (the app forgets its decisions after 120 days); a later answer replaces a 'dismissed'.
#  XTRAPP is key-only: read through private_read (PRIVATE_READ_TOKEN once the repo is private, the raw file until then).
# ============================================================
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import private_read  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAME_DIR = ROOT / "data" / "sec" / "same_person"
DECIDED_FILE = SAME_DIR / "decisions.json"
ASK_FILE = SAME_DIR / "open.json"
XT_URL = "https://raw.githubusercontent.com/TheMostLocal/XTRAPP/main/data/xtrapp_data.json"
SCHEMA = "valuatio-same-person-decisions/v1"
ID = re.compile(r"^person:([A-Z0-9][A-Z0-9.\-]*):([a-z][a-z\-]*)\+([a-z][a-z\-]*)(?:#(same|different))?$")


def log(*a):
    print("[people]", *a, flush=True)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def answers(resolved):
    """XTRAPP reviewResolved -> {(ticker, 'keyA+keyB'): {"answer": 'same' | 'different' | 'dismissed', "at": when}}.
    An explicit answer wins over the bare 'decided' entry every Review decision also writes."""
    out = {}
    for k, v in (resolved or {}).items():
        m = ID.match(str(k))
        if not m:
            continue
        t, a, b, ans = m.groups()
        pid = "+".join(sorted((a, b)))
        if ans:
            out[(t, pid)] = {"answer": ans, "at": v}
        elif (t, pid) not in out:
            out[(t, pid)] = {"answer": "dismissed", "at": v}
    return out


def record(dec, resolved, open_items=None, now=None):
    """New answers -> the decisions doc. -> (doc, how many were recorded). A decision once recorded stays; a later
    'same' / 'different' replaces a 'dismissed'."""
    dec = json.loads(json.dumps(dec or {}))
    dec.setdefault("decisions", {})
    asked = {it.get("id"): it for it in (open_items or []) if isinstance(it, dict)}
    n = 0
    for (t, pid), r in sorted(answers(resolved).items()):
        cur = dec["decisions"].setdefault(t, {}).get(pid)
        if cur and not (cur.get("answer") == "dismissed" and r["answer"] != "dismissed"):
            continue
        q = asked.get(f"person:{t}:{pid}") or {}
        row = {"answer": r["answer"], "answeredAt": r["at"], "recordedAt": now or now_iso()}
        if isinstance(q.get("a"), dict) and isinstance(q.get("b"), dict):
            row["names"] = [q["a"].get("name"), q["b"].get("name")]       # the question as it was asked
        dec["decisions"][t][pid] = row
        n += 1
    dec["decisions"] = {t: v for t, v in sorted(dec["decisions"].items()) if v}
    dec.update({"_schema": SCHEMA, "note": "Review's answers to 'one person or two?' for the SEC leadership (z265): "
                "'same' merges the two in data/sec/<T>.json's leadership, 'different' / 'dismissed' keep them apart. "
                "Written by pipeline/people_review.py from XTRAPP reviewResolved; read by pipeline/fetch_sec.py."})
    return dec, n


def read_xtrapp(opener=None, timeout=30):
    """XTRAPP's data file, or None when it can't be read (the token / the raw file - private_read decides)."""
    opener = opener or urllib.request.urlopen
    try:
        req = private_read.request(XT_URL, {"User-Agent": "valuatio-people-review", "Cache-Control": "no-cache"})
        with opener(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:                                   # noqa: BLE001 - never stops the SEC run
        log(f"XTRAPP not read: {type(e).__name__}: {str(e)[:120]}")
        return None


def main(opener=None, decided_file=None, ask_file=None):
    decided_file, ask_file = Path(decided_file or DECIDED_FILE), Path(ask_file or ASK_FILE)
    xt = read_xtrapp(opener)
    if not isinstance(xt, dict):
        log("::warning::XTRAPP unreadable - Review's same-person answers not recorded this run")
        return 0
    resolved = xt.get("reviewResolved") if isinstance(xt.get("reviewResolved"), dict) else {}
    dec, n = record(read(decided_file, {}), resolved, (read(ask_file, {}) or {}).get("items"))
    if n:
        decided_file.parent.mkdir(parents=True, exist_ok=True)
        decided_file.write_text(json.dumps(dec, indent=1, sort_keys=True))
    total = sum(len(v) for v in dec["decisions"].values())
    log(f"z265: {n} new same-person answer(s) recorded from Review ({total} in all) -> {decided_file.relative_to(ROOT) if decided_file.is_relative_to(ROOT) else decided_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
