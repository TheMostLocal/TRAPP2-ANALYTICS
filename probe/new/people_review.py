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
#  z276 - IS THIS 5 %+ HOLDER MANAGEMENT? The management score (management_score.py, ownership held) counts a 13D / 13G
#  stake only when the filer is one of the company's officers / directors on file; an individual it can't match (TSLA's
#  Elon R. Musk, DELL's Michael S. Dell - no Form 4 in the window the records keep) is asked in Review
#  (data/sec/holders/open.json -> the Market Wrap -> the hub). The answers ride in XTRAPP's reviewResolved the same way:
#      holder:<T>:<name key>        = decided (no answer = 'dismissed')
#      holder:<T>:<name key>#yes    = management - the stake counts as ownership held
#      holder:<T>:<name key>#no     = an outside holder - never counted
#  recorded here in data/sec/holders/decisions.json, which management_score.py reads. Neither is asked again.
#  z370 - THE ROLE (owner 12-30: "needs to allow me to add a role to this person and not just a yes or no. More info the
#  better, if not known Yes or No are to be accepted"). The holder card's optional details ride in XTRAPP's reviewHistory
#  (reviewlog.js, z369): {id: 'holder:<T>:<key>', at, a: 'yes' | 'no', more: {role, status: 'current' | 'former', from, to,
#  source: an https link, note}}. The answer's own record gives them; what is written to decisions.json as "role" is
#      {title, status, from, to, source, by: 'entered', at}
#  THIS REPOSITORY IS PUBLIC. Only the role, its dates, current / former and a public link go in (public_role); the note never
#  does, nor a role with a number, an address or a link in its words, nor a link to a private place (a document, a chat, a
#  mailbox); a link loses its query and its fragment, which can carry a session.
#  The app shows the role in the company's SEC leadership as entered by hand, beside what the filings say, never in place of
#  it. A role that is former, or that isn't an office (a founder's or a family's stake, a controlling holder), never makes a
#  'yes': the stake then stays out of the score, whatever was sent.
#  z385 - AN ANSWER CAN BE TAKEN BACK OR CHANGED (review_state.py). One that was put back in Review leaves decisions.json: the
#  next fetch_sec.py splits the two people again and asks the question again (also at the company's other tickers), and
#  management_score.py stops counting the stake and asks again. A later answer that differs replaces the recorded one, and a
#  role given later replaces the earlier role. "earlier" keeps one line per answer that no longer counts: which, from when
#  until when, 'put back' or 'changed'. The app forgetting an answer after 120 days is neither: the recorded one stays.
#  z394 - NAMES (person_names.py). Two more answers:
#      person:<T>:<key>+<key>#vague  = 'Not specific enough' - one of the two is only a last name; it stays with the one person who
#                                      has that last name at the company, marked as assumed, and isn't asked again
#      name:<T>:<name key>#last-<word> | #unsure = which word is the last name ('Chen Yu'), or it can't be told: as filed, not asked
#                                      again. Recorded in data/sec/names/decisions.json, read by fetch_sec.py for every spelling.
#  A question asked since z394 carries "v": 2, and so does its answer here. An older 'same' / 'different' whose card had a name the
#  wrong way round, or only a last name without saying so, is asked once more (sec_more.ask_again): it keeps counting until then, and
#  the same answer given again only adds the "v".
# ============================================================
import ipaddress
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import private_read  # noqa: E402
import review_state  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAME_DIR = ROOT / "data" / "sec" / "same_person"
DECIDED_FILE = SAME_DIR / "decisions.json"
ASK_FILE = SAME_DIR / "open.json"
XT_URL = "https://raw.githubusercontent.com/TheMostLocal/XTRAPP/main/data/xtrapp_data.json"
SCHEMA = "valuatio-same-person-decisions/v1"
ID = re.compile(r"^person:([A-Z0-9][A-Z0-9.\-]*):([a-z][a-z\-]*)\+([a-z][a-z\-]*)(?:#(same|different|vague))?$")
NAME_DIR = ROOT / "data" / "sec" / "names"                         # z394
NAME_DECIDED = NAME_DIR / "decisions.json"
NAME_ASK = NAME_DIR / "open.json"
NAME_SCHEMA = "valuatio-name-order-decisions/v1"
NAME_ID = re.compile(r"^name:([A-Z0-9][A-Z0-9.\-]*):([a-z][a-z\-]*)(?:#(last-[a-z][a-z\-]*|unsure))?$")
HOLD_DIR = ROOT / "data" / "sec" / "holders"                       # z276
HOLD_DECIDED = HOLD_DIR / "decisions.json"
HOLD_ASK = HOLD_DIR / "open.json"
HOLD_SCHEMA = "valuatio-holder-decisions/v1"
HOLD_ID = re.compile(r"^holder:([A-Z0-9][A-Z0-9.\-]*):([a-z][a-z\-]*)(?:#(yes|no))?$")


# z370: the card's list. True: an office - counts while current; False: a stake or a tie, never an office by itself.
# z397: the whole list of TRAPP2-Frontend datareview.js (ROLE_LIST): the board, the chief officers, the executives. A title that isn't here
# (his own words) counts with a Yes, so the offices added change no answer and no score.
OFFICES = ("Chairman", "Executive chairman", "Vice chairman", "Lead independent director", "Director",
           "CEO", "Co-CEO", "CFO", "COO", "CTO", "CIO", "Chief accounting officer", "Chief administrative officer", "Chief commercial officer",
           "Chief compliance officer", "Chief human resources officer", "Chief investment officer", "Chief legal officer",
           "Chief marketing officer", "Chief medical officer", "Chief product officer", "Chief revenue officer", "Chief risk officer",
           "Chief scientific officer", "Chief strategy officer",
           "President", "Executive vice president", "Senior vice president", "General counsel", "Treasurer", "Secretary", "Chief of staff",
           "Officer or director")
ROLES = {**{r: True for r in OFFICES}, "Founder": None, "Family member": False, "Controlling holder": False}      # None: the answer decides
PRIVATE_HOSTS = re.compile(r"(?:^|\.)(?:docs\.google\.com|drive\.google\.com|mail\.google\.com|sheets\.google\.com|calendar\.google\.com|"
                           r"photos\.google\.com|outlook\.[a-z.]+|sharepoint\.com|onedrive\.live\.com|1drv\.ms|dropbox\.com|box\.com|icloud\.com|"
                           r"notion\.(?:so|site)|slack\.com|discord\.(?:com|gg)|claude\.ai|chatgpt\.com|supabase\.(?:co|com)|"
                           r"local|localhost|internal|lan|home|corp|test|example|invalid)$", re.I)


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


def later(cur, r, answer=None):
    """z385: does this answer replace the recorded one? Any answer replaces a 'dismissed'; one that differs must be newer."""
    a = answer or r["answer"]
    return a != "dismissed" and a != cur.get("answer") and (cur.get("answer") == "dismissed" or str(r["at"]) > str(cur.get("answeredAt") or ""))


def put_back(dec, undone, key_of):
    """z385: the recorded answers that were taken back since leave the doc, in place. -> how many. key_of: item id -> (ticker, key)."""
    n = 0
    for i, at in sorted((undone or {}).items()):
        t, k = key_of(i) or (None, None)
        cur = (dec["decisions"].get(t) or {}).get(k)
        if cur and str(at) > str(cur.get("answeredAt") or ""):
            dec.setdefault("earlier", []).append(review_state.ended(cur, at, "put back", ticker=t, key=k))
            del dec["decisions"][t][k]
            n += 1
    return n


def pair_of(i):
    m = ID.match(str(i))
    return (m.group(1), "+".join(sorted(m.group(2, 3)))) if m and not m.group(4) else None


def name_of(i):
    m = NAME_ID.match(str(i))
    return m.group(1, 2) if m and not m.group(3) else None


def holder_of(i):
    m = HOLD_ID.match(str(i))
    return m.group(1, 2) if m and not m.group(3) else None


def record(dec, resolved, open_items=None, now=None, undone=None):
    """New answers -> the decisions doc. -> (doc, how many changed). A decision once recorded stays, until it is taken back
    (undone: review_state.taken_back) or a later answer differs (z385); 'same' / 'different' replaces a 'dismissed'."""
    dec = json.loads(json.dumps(dec or {}))
    dec.setdefault("decisions", {})
    asked = {it.get("id"): it for it in (open_items or []) if isinstance(it, dict)}
    n = put_back(dec, undone, pair_of)
    for (t, pid), r in sorted(answers(resolved).items()):
        cur = dec["decisions"].setdefault(t, {}).get(pid)
        q = asked.get(f"person:{t}:{pid}") or {}
        again = bool(cur and q.get("v") and not cur.get("v") and r["answer"] == cur.get("answer") != "dismissed"
                     and str(r["at"]) > str(cur.get("answeredAt") or ""))        # z394: the same answer, on the better card
        if cur and not later(cur, r) and not again:
            continue
        if cur and cur.get("answer") != "dismissed" and not again:
            dec.setdefault("earlier", []).append(review_state.ended(cur, r["at"], "changed", ticker=t, key=pid))
        row = {"answer": r["answer"], "answeredAt": r["at"], "recordedAt": now or now_iso()}
        if q.get("v"):
            row["v"] = q["v"]
        if isinstance(q.get("a"), dict) and isinstance(q.get("b"), dict):
            row["names"] = [q["a"].get("name"), q["b"].get("name")]       # the question as it was asked
        elif cur and cur.get("names"):
            row["names"] = cur["names"]
        dec["decisions"][t][pid] = row
        n += 1
    dec["decisions"] = {t: v for t, v in sorted(dec["decisions"].items()) if v}
    dec.update({"_schema": SCHEMA, "note": "Review's answers to 'one person or two?' for the SEC leadership (z265): "
                "'same' merges the two in data/sec/<T>.json's leadership, 'different' / 'dismissed' keep them apart, 'vague' (z394) leaves "
                "a last name alone with the one person who has it, as assumed. "
                "earlier: answers taken back or changed since (z385). "
                "Written by pipeline/people_review.py from XTRAPP reviewResolved; read by pipeline/fetch_sec.py."})
    return dec, n


def record_names(dec, resolved, open_items=None, now=None, undone=None):
    """z394: Review's answers on which word of a name is the last name -> data/sec/names/decisions.json's doc. -> (doc, how many changed)."""
    dec = json.loads(json.dumps(dec or {}))
    dec.setdefault("decisions", {})
    asked = {it.get("id"): it for it in (open_items or []) if isinstance(it, dict)}
    n = put_back(dec, undone, name_of)
    given = {}
    for k, at in (resolved or {}).items():
        m = NAME_ID.match(str(k))
        if m and m.group(3):
            given[m.group(1, 2)] = {"answer": m.group(3).removeprefix("last-"), "at": at}
    for (t, key), r in sorted(given.items()):
        cur = dec["decisions"].setdefault(t, {}).get(key)
        if cur and not later(cur, r):
            continue
        if cur:
            dec.setdefault("earlier", []).append(review_state.ended(cur, r["at"], "changed", ticker=t, key=key))
        q = asked.get(f"name:{t}:{key}") or cur or {}
        dec["decisions"][t][key] = {"answer": r["answer"], "answeredAt": r["at"], "recordedAt": now or now_iso(),
                                    **{k: q[k] for k in ("name", "cik") if q.get(k)}}
        n += 1
    dec["decisions"] = {t: v for t, v in sorted(dec["decisions"].items()) if v}
    dec.update({"_schema": NAME_SCHEMA, "note": "Review's answers to 'which word is the last name?' (z394), by the company the question was asked "
                "for; one with a cik holds for that SEC filer number everywhere. unsure: it can't be told, the name stays as filed. "
                "Written by pipeline/people_review.py from XTRAPP reviewResolved; read by pipeline/fetch_sec.py."})
    return dec, n


def public_day(v, today=None):
    """'1997' / '1997-03' / '1997-03-04' as it was typed when it is a real day of 1850 or later, not over 20 years ahead - or None."""
    s = str(v or "").strip()
    if not re.fullmatch(r"\d{4}(-\d{2}){0,2}", s):
        return None
    try:
        y = date(*[int(x) for x in (s + "-01-01")[:10].split("-")]).year
    except ValueError:
        return None
    return s if 1850 <= y <= (today or datetime.now(timezone.utc).date()).year + 20 else None


def public_link(v):
    """A source link fit for a public file: https on a public site, without its query and fragment - or None."""
    s = str(v or "").strip()
    if not s or len(s) > 300 or not re.fullmatch(r"https://[!-~]+", s) or re.search(r"[\"'<>\\`{}|^]", s):
        return None
    try:
        u = urllib.parse.urlsplit(s)
        host, port = (u.hostname or "").rstrip("."), u.port
    except ValueError:
        return None
    if u.username is not None or u.password is not None or port not in (None, 443) or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+", host):
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    return None if PRIVATE_HOSTS.search(host) else f"https://{host}{u.path or '/'}"


def public_role(more, today=None):
    """z370: the details of one answer -> what may be public: {title, status, from, to, source} (only what was given and fits),
    or None when no role was given. A title in his own words is kept when it reads as one: letters, up to 60 characters."""
    m = more if isinstance(more, dict) else {}
    title = re.sub(r"\s+", " ", str(m.get("role") or "")).strip()
    if title not in ROLES and not (len(title) <= 60 and re.fullmatch(r"[^\W\d_](?:[^\W\d_]|[ .,&'’()/-])*", title)
                                   and not re.search(r"(?:www\.|\.(?:com|org|net|io|gov)\b|/{2})", title, re.I)):
        return None
    out = {"title": title, "status": m.get("status") if m.get("status") in ("current", "former") else None,
           "from": public_day(m.get("from"), today), "to": public_day(m.get("to"), today), "source": public_link(m.get("source"))}
    if out["to"] and out["to"] + "-12-31"[len(out["to"]) - 4:] < (today or datetime.now(timezone.utc).date()).isoformat():
        out["status"] = "former"                                  # it ended: former, whatever was picked
    return {k: v for k, v in out.items() if v}


def counts_as(answer, role):
    """z370: the answer as the score may use it. A yes with a role that is former or isn't an office becomes a no."""
    if answer == "yes" and role and (role.get("status") == "former" or ROLES.get(role.get("title")) is False):
        return "no"
    return answer


def holder_details(history):
    """z370: XTRAPP reviewHistory -> {(ticker, name key): the newest record that answers it}."""
    out = {}
    for r in history if isinstance(history, list) else []:
        m = HOLD_ID.match(str(r.get("id"))) if isinstance(r, dict) else None
        if not m or m.group(3) or not str(r.get("at") or ""):
            continue
        k = (m.group(1), m.group(2))
        if k not in out or str(r["at"]) >= str(out[k]["at"]):
            out[k] = r
    return out


def holder_answers(resolved):
    """z276: XTRAPP reviewResolved -> {(ticker, name key): {"answer": 'yes' | 'no' | 'dismissed', "at": when}}."""
    out = {}
    for k, v in (resolved or {}).items():
        m = HOLD_ID.match(str(k))
        if not m:
            continue
        t, key, ans = m.groups()
        if ans:
            out[(t, key)] = {"answer": ans, "at": v}
        elif (t, key) not in out:
            out[(t, key)] = {"answer": "dismissed", "at": v}
    return out


def record_holders(dec, resolved, open_items=None, now=None, history=None, undone=None):
    """z276: new answers -> data/sec/holders/decisions.json's doc. -> (doc, how many recorded). Recorded stays; a later
    yes / no replaces a 'dismissed'. z370: + the role given with the answer (history: XTRAPP's reviewHistory); one that
    arrives after a plain answer was recorded is added to it, the answer itself stays. z385: taken back or changed since, as in
    record(); a newer role with the same answer replaces the role."""
    dec = json.loads(json.dumps(dec or {}))
    dec.setdefault("decisions", {})
    asked = {it.get("id"): it for it in (open_items or []) if isinstance(it, dict)}
    told = holder_details(history)
    n = put_back(dec, undone, holder_of)
    for (t, key), r in sorted(holder_answers(resolved).items()):
        cur = dec["decisions"].setdefault(t, {}).get(key)
        d = told.get((t, key)) or {}
        role = public_role(d.get("more")) if d.get("a") == r["answer"] else None
        if role:
            role.update(by="entered", at=d["at"])
        if cur and not later(cur, r, counts_as(r["answer"], role)):
            if role and cur.get("answer") == counts_as(r["answer"], role) and str(role["at"]) > str((cur.get("role") or {}).get("at") or ""):
                cur["role"] = role
                n += 1
            continue
        if cur and cur.get("answer") != "dismissed":
            dec.setdefault("earlier", []).append(review_state.ended(cur, r["at"], "changed", ticker=t, key=key))
        q = asked.get(f"holder:{t}:{key}") or {}
        row = {"answer": counts_as(r["answer"], role), "answeredAt": r["at"], "recordedAt": now or now_iso()}
        if role:
            row["role"] = role
        if q.get("name"):
            row["name"] = q["name"]                                  # the question as it was asked
        elif cur and cur.get("name"):
            row["name"] = cur["name"]
        dec["decisions"][t][key] = row
        n += 1
    dec["decisions"] = {t: v for t, v in sorted(dec["decisions"].items()) if v}
    dec.update({"_schema": HOLD_SCHEMA, "note": "Review's answers to 'what role does this 5 %+ holder have at the company?' (z276, z397): 'yes' counts "
                "the person's 13D / 13G stake in the management score's ownership held, 'no' / 'dismissed' keep it out. "
                "role (z370): entered by hand with the answer, not from a filing. earlier: answers taken back or changed since (z385). "
                "Written by pipeline/people_review.py from XTRAPP reviewResolved; read by pipeline/management_score.py."})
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


def main(opener=None, decided_file=None, ask_file=None, hold_decided=None, hold_ask=None, name_decided=None, name_ask=None):
    decided_file, ask_file = Path(decided_file or DECIDED_FILE), Path(ask_file or ASK_FILE)
    hold_decided, hold_ask = Path(hold_decided or HOLD_DECIDED), Path(hold_ask or HOLD_ASK)
    xt = read_xtrapp(opener)
    if not isinstance(xt, dict):
        log("::warning::XTRAPP unreadable - Review's same-person answers not recorded this run")
        return 0
    resolved, undone = review_state.live(xt), review_state.taken_back(xt.get("reviewHistory"))      # z385
    dec, n = record(read(decided_file, {}), resolved, (read(ask_file, {}) or {}).get("items"), undone=undone)
    if n:
        decided_file.parent.mkdir(parents=True, exist_ok=True)
        decided_file.write_text(json.dumps(dec, indent=1, sort_keys=True))
    total = sum(len(v) for v in dec["decisions"].values())
    log(f"z265: {n} same-person answer(s) recorded, changed or taken back in Review ({total} in all) -> {decided_file.relative_to(ROOT) if decided_file.is_relative_to(ROOT) else decided_file}")
    hd, hn = record_holders(read(hold_decided, {}), resolved, (read(hold_ask, {}) or {}).get("items"), history=xt.get("reviewHistory"), undone=undone)   # z276
    if hn or not hold_decided.exists():                          # z370: written from the first run on - the app's Leadership tool reads it
        hold_decided.parent.mkdir(parents=True, exist_ok=True)
        hold_decided.write_text(json.dumps(hd, indent=1, sort_keys=True))
    log(f"z276: {hn} 'what role does this holder have?' answer(s) recorded, changed or taken back ({sum(len(v) for v in hd['decisions'].values())} in all, "
        f"{sum(1 for v in hd['decisions'].values() for r in v.values() if r.get('role'))} with a role)")
    name_decided = Path(name_decided or (NAME_DECIDED if decided_file == DECIDED_FILE else decided_file.parent / "names.json"))      # z394
    nd, nn = record_names(read(name_decided, {}), resolved, (read(name_ask or NAME_ASK, {}) or {}).get("items"), undone=undone)
    if nn:
        name_decided.parent.mkdir(parents=True, exist_ok=True)
        name_decided.write_text(json.dumps(nd, indent=1, sort_keys=True))
    log(f"z394: {nn} answer(s) on which word is the last name recorded, changed or taken back ({sum(len(v) for v in nd['decisions'].values())} in all)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
