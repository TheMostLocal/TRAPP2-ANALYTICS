# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/review_state.py
#  z385 (Claude Duet) - AN ANSWER IN REVIEW CAN BE TAKEN BACK (owner 12-30: "Last thing for the answered page on review allow
#  a reverse or edit function. For instance I already see one I accidentally accepted that isn't right"; "I want to make sure
#  this can be reversed in the company/persons profile as well"). The app's half is z384 (TRAPP2-Frontend reviewundo.js).
#  Two parts of XTRAPP say what was decided:
#    reviewResolved   {id: when it was decided} + {id#answer: when} for the questions with an answer (person, holder, newticker)
#    reviewHistory    every answer's record, for good. One that was taken back stays, and a record of its own says so:
#                     {id, at, a: 'undo', of: the time of the answer} - for a whole bulk press {items: [{id, of}], at, a: 'undo'}
#  An answer counts only when it is newer than its item's newest undo: an older device or an older copy of the file can hold an
#  answer that was taken back since. Of two answers to one question the later stands, and the history's is asked too: a page
#  from before z384 that saves drops the answers it doesn't know from reviewResolved, never from the history.
#  Read by people_review.py, news_tickers.py, market_wrap.py and fin_audit.py. No network, no files.
# ============================================================
import re

# z394: + 'vague' (a last name alone: not specific enough) and a name's order (name:...#last-chen | #unsure)
ANSWER = re.compile(r"^((?:person|holder|newticker|name):.+)#(same|different|vague|yes|no|unsure|last-[a-z-]+)$")


def _items(r):
    return [x for x in (r["items"] if isinstance(r.get("items"), list) else [r]) if isinstance(x, dict) and x.get("id")]


def taken_back(history):
    """reviewHistory -> {item id: when its answer was last taken back}."""
    out = {}
    for r in history if isinstance(history, list) else []:
        if not isinstance(r, dict) or r.get("a") != "undo" or not r.get("at"):
            continue
        for x in _items(r):
            if str(r["at"]) > out.get(str(x["id"]), ""):
                out[str(x["id"])] = str(r["at"])
    return out


def live(xt):
    """XTRAPP -> its reviewResolved as it stands: without what was taken back, and with the later of two answers only."""
    res = xt.get("reviewResolved") if isinstance(xt, dict) else None
    if not isinstance(res, dict):
        return {}
    hist = xt.get("reviewHistory") if isinstance(xt.get("reviewHistory"), list) else []
    undone, out, last = taken_back(hist), {}, {}
    known = [(f"{x['id']}#{r.get('a')}", str(r["at"])) for r in hist if isinstance(r, dict) and r.get("at") and not r.get("left") for x in _items(r)]
    for k, at in list(res.items()) + [(k, at) for k, at in known if ANSWER.match(k)]:
        m = ANSWER.match(str(k))
        i = m.group(1) if m else str(k)
        if str(at) <= undone.get(i, ""):
            continue
        if m:
            cur = last.get(i)
            if cur and str(out[cur]) >= str(at):
                continue
            if cur:
                del out[cur]
            last[i] = k
            if str(out.get(i, "")) < str(at):
                out[i] = at
        out[k] = at
    return out


def ended(row, until, why, **more):
    """One line on an answer that no longer counts, for the decisions file's 'earlier' list."""
    return {**more, "answer": row.get("answer"), "answeredAt": row.get("answeredAt") or row.get("at"), "until": until, "why": why}
