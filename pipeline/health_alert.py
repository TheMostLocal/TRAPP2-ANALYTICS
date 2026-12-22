#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/health_alert.py
#
#  z259 (#23 item 4) - THE OWNER TOLD WHEN A WHOLE BOOK IS MISSING. data/health.json's booksDown (pipeline/data_health.py:
#  every file the loop reads from a repo answered 'not found') -> one issue per book in this repo, "Data health: <book> is
#  unreadable", opened once the book has been dark for BOOK_ALERT_PASSES checks in a row (30 min apart), never twice,
#  and closed with a comment when the book reads again. GitHub sends a new issue to the repo's watchers - the owner,
#  unless he unwatched TRAPP2-ANALYTICS. Before z259 a dark book was n quiet MISSING rows on the Home card.
#  Every GitHub repo dark at once (githubDown) opens nothing: that is GitHub or the network, not a book.
#  Stdlib only. Never fails the loop. HEALTH_ALERT=off turns it off; GH_TOKEN (the workflow's token, issues: write) and
#  GITHUB_REPOSITORY come from Actions.
#    python pipeline/health_alert.py            (after pipeline/data_health.py, in pipeline/health_loop.sh)
# ============================================================
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HEALTH = Path(__file__).resolve().parent.parent / "data" / "health.json"
API = "https://api.github.com"
ET = ZoneInfo("America/New_York")
PREFIX, SUFFIX = "Data health: ", " is unreadable"
PASSES = 2                                # the same as data_health.BOOK_ALERT_PASSES (the file says which it used)


def title(book):
    return f"{PREFIX}{book}{SUFFIX}"


def book_of(t):
    t = str(t or "")
    return t[len(PREFIX):-len(SUFFIX)] if t.startswith(PREFIX) and t.endswith(SUFFIX) else None


def et_label(ts):
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(ET).strftime("%a %m-%d %H:%M ET")
    except (TypeError, ValueError):
        return str(ts)


def api(method, path, token, body=None, opener=None):
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(f"{API}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"User-Agent": "valuatio-health", "Accept": "application/vnd.github+json",
                                          "Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                          "X-GitHub-Api-Version": "2022-11-28"})
    with opener(req, timeout=30) as r:
        raw = r.read().decode() or "null"
    return json.loads(raw)


def open_alerts(repo, token, opener=None):
    """{book: issue number} for this loop's open alert issues (pull requests left out)."""
    got = api("GET", f"/repos/{repo}/issues?state=open&per_page=100", token, opener=opener) or []
    out = {}
    for i in got if isinstance(got, list) else []:
        if isinstance(i, dict) and "pull_request" not in i:
            b = book_of(i.get("title"))
            if b:
                out[b] = i.get("number")
    return out


def body_for(b, health, now):
    note = next((c.get("note") for c in health.get("checks") or []
                 if isinstance(c, dict) and c.get("repo") == b["repo"] and c.get("rule") == "book"), "") or ""
    return "\n".join([
        f"**{b['repo']} reads nothing.** Every file the Data health loop reads from it ({b.get('files')} file(s)) has "
        f"answered 'not found' since {et_label(b.get('since'))} - {b.get('passes')} checks in a row, 30 minutes apart.",
        "",
        f"- **Why (GitHub):** {b.get('why') or 'the API could not say'}",
        f"- **Feeds the bot:** {'yes' if b.get('feedsBot') else 'no'}",
        f"- **The loop's note:** {note}",
        "- The app's Home → Data health card lists it first; the Market Wrap carries one error card for it.",
        "",
        f"This issue closes itself when {b['repo']} reads again. Opened by the Data health loop "
        f"(pipeline/health_alert.py, z259) at {et_label(now)}; health.json as of {et_label(health.get('asOf'))}.",
    ])


def run(health, token, repo, now=None, opener=None, passes=None, log=print):
    """Open / close the alert issues for one health.json -> [(action, book, number)]."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    need = int(passes or health.get("alertPasses") or PASSES)
    down = {b["repo"]: b for b in health.get("booksDown") or [] if isinstance(b, dict) and b.get("repo")}
    have = open_alerts(repo, token, opener)
    done = []
    for book, b in down.items():
        if book in have or int(b.get("passes") or 0) < need:
            continue
        i = api("POST", f"/repos/{repo}/issues", token, {"title": title(book), "body": body_for(b, health, now)}, opener) or {}
        done.append(("open", book, i.get("number")))
        log(f"[health-alert] opened #{i.get('number')} - {title(book)}")
    if health.get("githubDown"):
        return done                                      # GitHub or the network: nothing closes on a pass that read nothing
    for book, n in have.items():
        if book in down:
            continue
        api("POST", f"/repos/{repo}/issues/{n}/comments", token,
            {"body": f"{book} reads again ({et_label(health.get('asOf') or now)}) - every file the loop checks answered. Closing."},
            opener)
        api("PATCH", f"/repos/{repo}/issues/{n}", token, {"state": "closed", "state_reason": "completed"}, opener)
        done.append(("close", book, n))
        log(f"[health-alert] closed #{n} - {book} reads again")
    return done


def main():
    if (os.environ.get("HEALTH_ALERT") or "on").strip().lower() in ("off", "0", "false", "no"):
        print("[health-alert] off (HEALTH_ALERT)")
        return 0
    token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    repo = (os.environ.get("GITHUB_REPOSITORY") or "TheMostLocal/TRAPP2-ANALYTICS").strip()
    try:
        health = json.loads(HEALTH.read_text(encoding="utf-8"))
    except Exception as e:                               # noqa: BLE001
        print(f"::warning::[health-alert] data/health.json not read ({type(e).__name__}) - no alert this pass")
        return 0
    if not (health.get("booksDown") or token):
        return 0
    if not token:
        print("::warning::[health-alert] a book is dark but there is no GH_TOKEN - no issue opened (the Home card and the "
              "Market Wrap still show it)")
        return 0
    try:
        done = run(health, token, repo)
        if not done and health.get("booksDown"):
            print("[health-alert] " + ", ".join(f"{b['repo']} dark ({b.get('passes')} check(s))" for b in health["booksDown"])
                  + " - issue already open, or not yet two checks in a row")
    except urllib.error.HTTPError as e:
        print(f"::warning::[health-alert] GitHub API HTTP {e.code} - no alert change this pass "
              "(does health.yml grant issues: write? are issues on for TRAPP2-ANALYTICS?)")
    except Exception as e:                               # noqa: BLE001
        print(f"::warning::[health-alert] {type(e).__name__}: {str(e)[:160]} - no alert change this pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
