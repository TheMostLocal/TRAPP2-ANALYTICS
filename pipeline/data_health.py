#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/data_health.py
#
#  z157 - DATA HEALTH. Every input the app and the bot depend on, across all the repos, checked for
#  freshness every 30 minutes against what its schedule promises (market-hours aware, Eastern time):
#  intraday quotes and tapes, FX, crypto, the bot journal and equity tape, option chains, regime, quad,
#  Fed, earnings, headcount, credit, research, news. A failing workflow used to show up as a quietly
#  old number (FX six hours stale, a journal that stopped, an earnings table with empty sectors); now
#  it shows up here, on the app's Home page and in the bot's log.
#    -> data/health.json { asOf, summary: {ok, stale, missing, notDue}, checks: [...] }
#  z189: a book whose quotes are stale while the other books are live gets a note saying what to do (its loop isn't running).
#  z203: + data/derived/market.json (market statistics from the books' own histories), weekly.
#  z204: + data/derived/fundamentals.json (fundamentals as filed, checked against Yahoo), weekly; it feeds the bot.
#  z211: TRAPP2-1 runs on the owner's computer (the local runner) and is read from its mirror. Its inputs are dated by
#  the runner's manifest (one small file: when the runner last changed each file) instead of downloading ten files every
#  half hour (the mirror's egress is metered); a "Local runner" row says whether the computer is running at all.
#  z212: the credit index gets its own rule. TRAPP2-CREDIT runs Tue-Sat (each run files the previous trading day) on
#  GitHub's schedule alone, and GitHub starts this account's 0730 ET job hours late (commits 0619-1757 ET in Nov-Dec;
#  one Tuesday, 12-01, none). Under "daily" (30 h on Tuesdays) it read stale every Tuesday until that run landed -
#  12-08 1519 ET "1 input behind", 71 h after Saturday's run. Now 80 h Sunday-Tuesday (back to Saturday's run), 40 h
#  Wednesday-Saturday (a late start after an early one), and a stale row says what to look at.
#  z286: + "Management score (SEC)" (data/sec/management/index.json) and "Supabase management scores" - the table the app
#         reads first keeps up with the SEC run (its newest as_of within an hour of the score file's asOf).
#  z241: + "Supabase integrity" - the PORT + ANALYTICS project's own self-check (supabase/keep_forever.sql): no browser
#  write grants or policies beyond the app's own rows, the keep-forever triggers on, kept_rows append-only. ok / missing
#  (a protection is gone - the Market Wrap makes it an error) / unknown (the self-check isn't in the database yet).
#  z259 (#23 item 4): a book unreadable AS A WHOLE - every file the loop reads from it answers 'not found' - is one alert,
#  not n rows: a '<book> - the whole book' row first in checks (the Home card lists it first; the Market Wrap folds the
#  book's file rows into one error card), booksDown in the file (since, passes in a row, why - from the GitHub API), and
#  after two passes in a row (30 min apart) pipeline/health_alert.py opens an issue the owner gets from GitHub. A repo
#  with only one or two files checked is confirmed by a file it always has (one deleted file stays that file's row), a
#  timeout or a 5xx never counts (the network, not the book), and every repo dark at once is GitHub or this runner's
#  network - one 'GitHub (raw)' row, no book alerts.
# ============================================================
try:                                   # z211: TRAPP2-1 (disabled on GitHub since 11-24) from the local runner's mirror
    import t21_mirror as _t21          # - every urlopen of a TRAPP2-1 raw URL in this process tries it first (t21_mirror.py)
    _t21.install()
except Exception:                      # the module not committed yet: GitHub only, as before
    _t21 = None
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent.parent / "data" / "health.json"
RAW = "https://raw.githubusercontent.com/TheMostLocal"
ET = ZoneInfo("America/New_York")
BOOKS = ("TRAPP2", "TRAPP2-1", "TRAPP2-2", "TRAPP2-3", "TRAPP2-4", "TRAPP2-5", "TRAPP2-6")   # z178: + TRAPP2-4
# z377: TRAPP2-4 split over three repos. A new book is left out of every check until its session loop has written its first
# record (data/intraday/feeds.json) - an empty or half-filled repo is not an outage. Once seen it stays on the card
# (health.json "booksOn"), so a book that vanishes later is an alert like any other.
NEW_BOOKS = ("TRAPP2-5", "TRAPP2-6")


def _sb_auth(key):
    """z345 (STATUS ⏰ 168 (a)): Supabase's new keys (sb_secret_... / sb_publishable_...) are not JWTs and go on the `apikey`
    header only. A legacy JWT key also goes on `Authorization: Bearer`, exactly as before - today's requests don't change,
    and a new key works the day it is swapped into the secret."""
    h = {"apikey": key}
    if isinstance(key, str) and key.startswith("eyJ") and key.count(".") == 2:
        h["Authorization"] = f"Bearer {key}"
    return h


def fetch(repo, path):
    req = urllib.request.Request(f"{RAW}/{repo}/main/{path}?_={int(datetime.now().timestamp() // 60)}", headers={"User-Agent": "valuatio-health"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read().decode())


def parse(ts):
    if not ts:
        return None
    s = str(ts).strip()
    try:
        if s.isdigit() and len(s) >= 10:
            return datetime.fromtimestamp(int(s[:10]), tz=timezone.utc)
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def stamp_of(doc, kind):
    """The freshest timestamp a file states about itself."""
    if kind == "rows":                                           # master.json: newest row fetch
        rows = doc if isinstance(doc, list) else doc.get("rows") or []
        ts = [parse(r.get("fetched_at")) for r in rows if isinstance(r, dict)]
        ts = [t for t in ts if t]
        return max(ts) if ts else None
    if kind == "equity":                                         # bot equity tape: last point
        # z182: the bot stamps its tape in EASTERN wall-clock time tagged +00:00 (bot_equity_snapshot.py bucket_iso -
        # the app and the bot_equity table read it that way). Read as real UTC it looked 5 h old in winter (4 h in
        # summer) and was flagged STALE all session while it was current.
        rows = doc if isinstance(doc, list) else doc.get("points") or []
        ts = parse(rows[-1].get("t")) if rows else None
        return ts.replace(tzinfo=None).replace(tzinfo=ET).astimezone(timezone.utc) if ts else None
    if isinstance(doc, dict):
        for k in ("updatedAt", "generatedAt", "asOf", "generated_at", "fetched_at", "fetchedAt", "lastUpdated", "at", "computedAt"):
            if doc.get(k):
                return parse(doc[k])
        cur = doc.get("current")
        if isinstance(cur, dict):
            for k in ("asOf", "date", "computedAt"):
                if cur.get(k):
                    return parse(cur[k])
    return None


def session(now_et):
    """'regular' 0930-1600, 'extended' 0400-2000, else 'closed' (weekends closed; holidays read as closed by staleness only)."""
    if now_et.weekday() >= 5:
        return "closed"
    m = now_et.hour * 60 + now_et.minute
    return "regular" if 570 <= m < 960 else "extended" if 240 <= m < 1200 else "closed"


def fx_open(now_et):
    """FX trades Sunday 1700 ET → Friday 1700 ET."""
    wd, m = now_et.weekday(), now_et.hour * 60 + now_et.minute
    return not (wd == 5 or (wd == 6 and m < 1020) or (wd == 4 and m >= 1020))


# name, repo, path, kind, rule, feeds the bot
CHECKS = []
for b in BOOKS:
    CHECKS += [(f"{b} quotes", b, "data/master.json", "rows", "intraday", True),
               (f"{b} 15-min tape", b, "data/intraday/latest.json", "doc", "intraday", False)]
CHECKS += [
    ("FX rates", "TRAPP2-1", "data/fx/rates.json", "doc", "fx", True),
    ("Crypto prices", "TRAPP2-1", "data/crypto/prices.json", "doc", "24h", False),
    ("Regime certainty", "TRAPP2-1", "data/regime_certainty.json", "doc", "daily", True),
    ("Macro quad", "TRAPP2-1", "data/macro/quad.json", "doc", "daily", True),
    ("Fed monitor", "TRAPP2-1", "data/fed/monitor.json", "doc", "daily", True),
    ("Bot journal", "TRAPP2-BOT", "data/bot_training_data.json", "doc", "session", True),
    ("Bot equity tape", "TRAPP2-BOT", "data/bot_equity_history.json", "equity", "session", False),
    ("Option chains", "TRAPP2-OPTIONS", "data/options/summary.json", "doc", "session", True),
    ("Earnings season", "TRAPP2-ANALYTICS", "data/earnings/season.json", "doc", "daily", False),
    ("Earnings calendar", "TRAPP2-ANALYTICS", "data/earnings/calendar.json", "doc", "daily", True),
    ("Headcount", "TRAPP2-ANALYTICS", "data/headcount/summary.json", "doc", "weekly", True),
    ("Research grades", "TRAPP2-ANALYTICS", "data/research_grades.json", "doc", "daily", True),
    # z203: market statistics from the books' histories - rewritten only when a close changed, so a holiday leaves it
    # a day older: checked weekly (a run that stopped shows within the week, a holiday never reads as stale)
    ("Market statistics (from our closes)", "TRAPP2-ANALYTICS", "data/derived/market.json", "doc", "weekly", False),
    # z206: the factor monitor (who was forced to trade) - the trends read prices its baskets live and the bot reads the
    # crowded shorts; rewritten each session, checked weekly like market statistics
    ("Factor monitor (positioning)", "TRAPP2-ANALYTICS", "data/derived/factors.json", "doc", "weekly", True),
    # z204: fundamentals as filed (SEC) checked against Yahoo - the bot's valuation step reads it (an old file is not used)
    ("Fundamentals as filed (SEC)", "TRAPP2-ANALYTICS", "data/derived/fundamentals.json", "doc", "weekly", True),
    ("News", "TRAPP2-ANALYTICS", "data/news/latest.json", "doc", "daily", False),
    ("Credit index (bonds / CDS)", "TRAPP2-CREDIT", "data/credit_index.json", "doc", "tue-sat", False),   # z212
    # z158: the new official sources
    ("SEC filings (8-K / Form 4)", "TRAPP2-ANALYTICS", "data/sec/index.json", "doc", "daily", True),
    # z286: the management score (rewritten by every SEC run; the bot reads it, and the app's fallback after Supabase)
    ("Management score (SEC)", "TRAPP2-ANALYTICS", "data/sec/management/index.json", "doc", "daily", True),
    # z287: the ETF look-through (SEC Form N-PORT) - its run file is rewritten every SEC run
    ("ETF look-through (SEC N-PORT)", "TRAPP2-ANALYTICS", "data/funds/_run.json", "doc", "daily", False),
    ("FINRA short selling", "TRAPP2-ANALYTICS", "data/short/index.json", "doc", "daily", True),
    ("CBOE volatility", "TRAPP2-1", "data/extras/vol.json", "doc", "daily", True),
    ("Treasury auctions", "TRAPP2-1", "data/extras/treasury.json", "doc", "daily", False),
    ("FX / crypto cross-checks", "TRAPP2-1", "data/extras/checks.json", "doc", "daily", False),
    # z211: the computer that runs TRAPP2-1 - its status file is rewritten after every job (FX every 15 min, all week)
    ("Local runner (TRAPP2-1 on your computer)", "TRAPP2-1", "data/_runner/status.json", "doc", "fx", False),
    # z222: CPI-U for the TA chart's I/A (today's dollars) - rewritten only when BLS publishes a month (mid-month)
    ("CPI for today's dollars (I/A)", "TRAPP2-ANALYTICS", "data/macro/cpi.json", "doc", "monthly", False),
]
RUNNER_NOTE = ("TRAPP2-1 runs on your computer (the local runner) - is it on, awake and online? Terminal: valuatio status "
               "(after a restart open Terminal once); its jobs' logs: ~/valuatio/state/logs")


def runner_times():
    """z211: {path: when the local runner last changed it} from its manifest on the mirror, or None (not readable)."""
    if _t21 is None:
        return None
    try:
        return _t21.manifest_times(timeout=45)
    except Exception:
        return None


# z259 (#23 item 4): a whole book missing. GONE: the host answered "not here" (404 / 403 / 410 / 451) - a timeout, a
# 5xx or a reset is the network and never makes a book dark. PROBES: a file each repo always has, read when only one or
# two of its files are checked (a single deleted file stays that file's row, not the whole book). BOOK_NOTE: what stops
# with the book and where to look.
GONE = (403, 404, 410, 451)
BOOK_ALERT_PASSES = 2                     # passes in a row (30 min apart) before the owner is told (pipeline/health_alert.py)
PROBES = {"TRAPP2": "README.md", "TRAPP2-2": "README.md", "TRAPP2-3": "README.md", "TRAPP2-4": "README.md",
          "TRAPP2-5": "README.md", "TRAPP2-6": "README.md",
          "TRAPP2-OPTIONS": "README.md", "TRAPP2-CREDIT": "README.md", "TRAPP2-BOT": "data/ledger_audit.json",
          "TRAPP2-ANALYTICS": "data/wrap/latest.json", "TRAPP2-1": "data/fx/rates.json"}
_BOOK_QUOTES = ("its tickers' quotes and 15-min tape stop on the app, and the bot can't price or open its names - "
                "GitHub → TheMostLocal/{repo}: is it there, public, and on main?")
BOOK_NOTE = {
    "TRAPP2": _BOOK_QUOTES, "TRAPP2-2": _BOOK_QUOTES, "TRAPP2-3": _BOOK_QUOTES, "TRAPP2-4": _BOOK_QUOTES,
    "TRAPP2-5": _BOOK_QUOTES, "TRAPP2-6": _BOOK_QUOTES,
    "TRAPP2-1": ("TRAPP2-1 is read from its mirror (the local runner's uploads to the Analytics project's storage) since GitHub "
                 "disabled the repo on 11-24, so neither answers: is the runner on (valuatio status) and is the Analytics "
                 "project up? FX, the quad, regime certainty and the Fed monitor stop with it (the bot's FX falls back to the "
                 "ECB fixing)."),
    "TRAPP2-BOT": ("the Bets tab, the bot's journal and its equity tape stop - GitHub → TheMostLocal/TRAPP2-BOT: is it there, "
                   "public, and on main?"),
    "TRAPP2-OPTIONS": "the option chains stop (the bot prices its options from them) - GitHub → TheMostLocal/TRAPP2-OPTIONS.",
    "TRAPP2-ANALYTICS": ("this loop's own repo reads nothing over raw (renamed, made private, or main moved?) - the app's trends, "
                         "wrap, SEC and research files go with it."),
    "TRAPP2-CREDIT": "the credit index (bonds / CDS) stops - GitHub → TheMostLocal/TRAPP2-CREDIT.",
}
GITHUB_API = "https://api.github.com/repos/TheMostLocal"


def readable(repo, path):
    """z259: True when the file reads (any content - README.md isn't JSON), False when the host says it isn't there
    (GONE), None when unknown (a timeout, a 5xx: not proof of anything)."""
    req = urllib.request.Request(f"{RAW}/{repo}/main/{path}?_={int(datetime.now().timestamp() // 60)}",
                                 headers={"User-Agent": "valuatio-health"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            r.read(64)
        return True
    except urllib.error.HTTPError as e:
        return False if e.code in GONE else None
    except Exception:                                    # noqa: BLE001 - the network: unknown
        return None


def off_books(prev=None, probe=None):
    """z377: the new books not switched on yet. prev = the last health.json (its booksOn); probe(repo, path) -> True when
    the file reads (readable) - without one, only what prev already knows."""
    on = set((prev or {}).get("booksOn") or [])
    return {b for b in NEW_BOOKS if b not in on and not (probe and probe(b, FEED_PATH) is True)}


def repo_state(repo):
    """z259: why a book reads nothing, from the GitHub API (GH_TOKEN when the workflow gives one) - a short reason, or
    None when the API can't be read. Never raises."""
    import os
    hdr = {"User-Agent": "valuatio-health", "Accept": "application/vnd.github+json"}
    tok = (os.environ.get("GH_TOKEN") or "").strip()
    if tok:
        hdr["Authorization"] = f"Bearer {tok}"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{GITHUB_API}/{repo}", headers=hdr), timeout=30) as r:
            d = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {404: "GitHub says not found (deleted, renamed, or private - this loop reads public files only)",
                451: "GitHub blocks it (HTTP 451)",
                403: "GitHub refused (HTTP 403 - disabled, blocked, or the API's rate limit)"}.get(e.code, f"GitHub API HTTP {e.code}")
    except Exception:                                    # noqa: BLE001
        return None
    if not isinstance(d, dict):
        return None
    if d.get("disabled"):
        return "GitHub has disabled the repo (its Settings and GitHub's email say why)"
    if d.get("private"):
        return "the repo is private - this loop reads public files only"
    if d.get("default_branch") and d.get("default_branch") != "main":
        return f"its default branch is '{d['default_branch']}' - everything reads main"
    if d.get("archived"):
        return "the repo is archived - its files should still read, so main itself may be gone"
    return "the repo answers on GitHub's API but none of its files read on main (emptied, or main moved?)"


def dark_books(out, prev=None, now=None, probe=None, why=None):
    """z259: the repos whose every checked file answered 'not found' this pass -> ([{repo, files, since, passes, why,
    feedsBot}], github_down). A repo with fewer than three files checked needs its PROBES file gone too (else only those
    files are gone and their rows say so). Every repo dark at once -> ([], True): GitHub's raw host or this runner's
    network, not the books (TRAPP2-1 comes from its mirror, so it can still read then). `prev` is the last health.json (since /
    passes carry over while a book stays dark)."""
    probe = probe or readable
    why = why or repo_state
    now = now or datetime.now(timezone.utc)
    repos, off = [], off_books(prev)
    for _, repo, *_ in CHECKS:
        if repo not in repos and repo not in off:                          # z377: a new book not switched on yet
            repos.append(repo)
    cand = {}
    for repo in repos:
        rows = [r for r in out if r.get("repo") == repo and not r.get("provenance")]   # z273: not the feeds row
        if rows and all(r.get("status") == "missing" and r.get("http") in GONE for r in rows):
            cand[repo] = rows
    if not cand:
        return [], False
    if all(r in cand for r in repos if r != "TRAPP2-1"):  # every GitHub repo at once (TRAPP2-1 reads from its mirror)
        return [], True
    was = {b.get("repo"): b for b in ((prev or {}).get("booksDown") or []) if isinstance(b, dict)}
    down = []
    for repo, rows in cand.items():
        if len(rows) < 3:
            p = PROBES.get(repo)
            if not p or probe(repo, p) is not False:      # it reads, or unknown: not the whole book (yet)
                continue
        w = was.get(repo) or {}
        down.append({"repo": repo, "files": len(rows), "since": w.get("since") or now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "passes": int(w.get("passes") or 0) + 1, "why": why(repo),
                     "feedsBot": any(bool(r.get("feedsBot")) for r in rows)})
    return down, False


def et_hm(ts):
    t = parse(ts)
    return t.astimezone(ET).strftime("%m-%d %H:%M ET") if t else str(ts)


def book_rows(out, down, github_down):
    """z259: the whole-book rows (first in checks) and the book's file rows tagged - in place; returns out."""
    lead = []
    for b in down:
        repo = b["repo"]
        probe = f", and {PROBES[repo]}" if b["files"] < 3 and PROBES.get(repo) else ""
        lead.append({"name": f"{repo} - the whole book", "repo": repo, "path": "*", "feedsBot": b["feedsBot"], "rule": "book",
                     "maxMinutes": None, "status": "missing", "files": b["files"], "since": b["since"], "passes": b["passes"],
                     "why": b["why"],
                     "note": (f"every file this loop reads from {repo} answers 'not found' ({b['files']} of {b['files']}{probe}) "
                              f"since {et_hm(b['since'])}, {b['passes']} check(s) in a row"
                              + (f" - {b['why']}" if b.get("why") else "") + ". "
                              + BOOK_NOTE.get(repo, "").format(repo=repo)
                              + (" The owner gets a GitHub issue after the second check in a row."
                                 if b["passes"] < BOOK_ALERT_PASSES else
                                 f" The owner's alert: the issue 'Data health: {repo} is unreadable' in TRAPP2-ANALYTICS "
                                 "(opened once, closed when the book reads again).")).strip()})
        for r in out:
            if r.get("repo") == repo:
                r["book"] = "dark"
                r["note"] = (r.get("note") or "") + f" · part of {repo}'s whole-book row"
    if github_down:
        lead.append({"name": "GitHub (raw) from this loop", "repo": "GitHub", "path": "*", "feedsBot": True, "rule": "book",
                     "maxMinutes": None, "status": "missing",
                     "note": ("every GitHub repo's files answered 'not found' at once - GitHub's raw host, the network of the "
                              "runner doing this check, or the TheMostLocal account itself, not one book; the next check (30 min) "
                              "reads again. No book alert is raised.")})
        for r in out:
            if r.get("http") in GONE:
                r["book"] = "github"
    out[:0] = lead
    return out


def supabase_live_check(now, now_et, off=()):
    """z159: the newest live quote in the Analytics Supabase project (the books push after every pass)."""
    import os
    url = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/").replace("/rest/v1", "")
    key = (os.environ.get("SUPABASE_SERVICE_ROLE") or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    if not (url and key):
        return None
    lim = limit_minutes("intraday", now_et)
    row = {"name": "Supabase live quotes", "repo": "Supabase (Analytics)", "path": "live_quotes", "feedsBot": False, "rule": "intraday", "maxMinutes": lim}
    try:
        req = urllib.request.Request(f"{url}/rest/v1/live_quotes?select=fetched_at&order=fetched_at.desc&limit=1",
                                     headers={**_sb_auth(key), "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.loads(r.read().decode())
        ts = parse(rows[0]["fetched_at"]) if rows else None
        if ts is None:
            row.update(status="missing", note="table empty - books not pushing yet (SUPABASE_LIVE_* secrets?)")
        else:
            age = (now - ts).total_seconds() / 60
            row.update(updated=ts.strftime("%Y-%m-%dT%H:%M:%SZ"), ageMinutes=round(age), status="notDue" if lim is None else ("ok" if age <= lim else "stale"))
            # z161.2: per book - one book pushing looks fine by "newest row" alone (10-26: 246 rows, TRAPP2-1 only)
            cut = (now - timedelta(minutes=lim or 60)).strftime("%Y-%m-%dT%H:%M:%SZ")
            counts = {}
            for b in BOOKS:
                if b in off:                                    # z377: not switched on yet
                    continue
                rq = urllib.request.Request(f"{url}/rest/v1/live_quotes?select=ticker&book=eq.{b}&fetched_at=gte.{cut}",
                                            headers={**_sb_auth(key), "Prefer": "count=exact", "Range": "0-0"})
                with urllib.request.urlopen(rq, timeout=30) as r2:
                    cr = r2.headers.get("Content-Range") or ""
                counts[b] = int(cr.split("/")[-1]) if cr.split("/")[-1].isdigit() else 0
            row["perBook"] = counts
            quiet = [b for b, n in counts.items() if n == 0]
            row["note"] = "fresh rows per book: " + " · ".join(f"{b} {n}" for b, n in counts.items())
            if lim is not None and quiet:
                row["status"] = "stale"
                row["note"] += f" - not pushing: {', '.join(quiet)}"
    except Exception as e:
        row.update(status="missing", note=f"{str(e)[:100]} - run supabase/live_schema.sql?")
    return row


INTEGRITY_FIX = "re-run supabase/keep_forever.sql (TRAPP2-ANALYTICS) in the Supabase SQL editor"


def supabase_integrity_check(now):
    """z241: public.integrity_selfcheck() in the PORT + ANALYTICS project (service key only). It lists anything that
    undoes the write lock or the keep-forever net: a table without RLS, a browser write grant or write policy beyond
    the app's own analytics_kv rows and the owner's portfolio, a SECURITY DEFINER function the browser can call, a
    keep-forever trigger off. None when the job has no Supabase secrets (the row is simply left out)."""
    import os
    url = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/").replace("/rest/v1", "")
    key = (os.environ.get("SUPABASE_SERVICE_ROLE") or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    if not (url and key):
        return None
    row = {"name": "Supabase integrity", "repo": "Supabase (Analytics)", "path": "rpc/integrity_selfcheck",
           "feedsBot": False, "rule": "integrity", "maxMinutes": None,
           "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ")}     # no ageMinutes: it is checked live, not a file's age
    try:
        req = urllib.request.Request(f"{url}/rest/v1/rpc/integrity_selfcheck", data=b"{}", method="POST",
                                     headers={**_sb_auth(key), "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            doc = json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        if e.code == 404 or "PGRST202" in body:
            row.update(status="unknown", note="the self-check isn't in the database yet - apply supabase/keep_forever.sql (z241)")
        else:
            row.update(status="unknown", note=f"self-check HTTP {e.code}: {body[:80]}")
        return row
    except Exception as e:
        row.update(status="unknown", note=f"self-check unreachable: {str(e)[:100]}")
        return row
    if not isinstance(doc, dict):
        row.update(status="unknown", note="self-check reply unreadable")
        return row
    probs = [str(p) for p in (doc.get("problems") or [])]
    row["kept"] = doc.get("kept")
    if doc.get("keptLast"):
        row["keptLast"] = doc.get("keptLast")
    if doc.get("ok") is True and not probs:
        row.update(status="ok", note=f"browser writes limited to the app's own rows · keep-forever on · {doc.get('kept') or 0} row(s) kept")
    else:
        more = f" (+{len(probs) - 6} more)" if len(probs) > 6 else ""
        row.update(status="missing", note="protection missing: " + "; ".join(probs[:6] or ["self-check not ok"]) + more
                   + " - " + INTEGRITY_FIX)
    return row

SCORES_FIX = ("the SEC run's 'Management score' step syncs it - its log says why ('::warning::management_scores sync "
              "failed'); the app reads the GitHub shard instead once a row is 4 days old")


def supabase_scores_check(now, fetch_fn=None):
    """z286: public.management_scores keeps up with the SEC run - the app reads a ticker's score there first. The table's
    newest as_of against the score file's asOf (data/sec/management/index.json, rewritten by every SEC run, same step):
    more than an hour behind = stale. None when the job has no Supabase secrets (the row is simply left out)."""
    import os
    url = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/").replace("/rest/v1", "")
    key = (os.environ.get("SUPABASE_SERVICE_ROLE") or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    if not (url and key):
        return None
    row = {"name": "Supabase management scores", "repo": "Supabase (Analytics)", "path": "management_scores",
           "feedsBot": False, "rule": "same-run", "maxMinutes": None}
    try:
        req = urllib.request.Request(f"{url}/rest/v1/management_scores?select=as_of&order=as_of.desc.nullslast&limit=1",
                                     headers={**_sb_auth(key), "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.loads(r.read().decode() or "[]")
    except Exception as e:
        row.update(status="unknown", note=f"management_scores unreadable: {str(e)[:100]}")
        return row
    tab = parse(rows[0].get("as_of")) if rows and isinstance(rows[0], dict) else None
    try:
        doc = (fetch_fn or fetch)("TRAPP2-ANALYTICS", "data/sec/management/index.json")
        idx = parse(doc.get("asOf")) if isinstance(doc, dict) else None
    except Exception:
        idx = None
    if tab is None:
        row.update(status="missing", note="the table has no rows - " + SCORES_FIX)
        return row
    row.update(updated=tab.strftime("%Y-%m-%dT%H:%M:%SZ"), ageMinutes=round((now - tab).total_seconds() / 60))
    if idx is None:
        row.update(status="unknown", note=f"rows as of {et_hm(row['updated'])}; the score file's date couldn't be read to compare")
    elif (idx - tab).total_seconds() > 3600:
        row.update(status="stale", note=f"behind the SEC run: rows as of {et_hm(row['updated'])}, the score file "
                                        f"{et_hm(idx.strftime('%Y-%m-%dT%H:%M:%SZ'))} - " + SCORES_FIX)
    else:
        row.update(status="ok", note=f"rows from the same SEC run as the score file ({et_hm(row['updated'])})")
    return row


CREDIT_NOTE = ("GitHub starts this 0730 ET job hours late (it usually commits by ~1800 ET) - TRAPP2-CREDIT → Actions → "
               "Credit (bonds + CDS): running = wait · red = open the failed step · none today = Run workflow")


FEED_PATH = "data/intraday/feeds.json"      # z273: TRAPP2-CORE feeds.py - what served each pass's quotes / 5-minute bars


def _plan_text(a):
    if not isinstance(a, dict) or not a.get("plan"):
        return ""
    if a.get("sipDelayMin") == 0 and a.get("latest") == "sip":
        return f"Alpaca {a['plan']}: SIP real time"
    return f"Alpaca {a['plan']}: SIP to {a.get('sipDelayMin')} min ago + {str(a.get('latest') or 'iex').upper()} since"


def feed_rows(now, now_et, fetch_fn=None, off=()):
    """z273 (#23 adapters): one row per book - which sources priced its last pass (quotes, 5-minute bars), the Alpaca
    plan, and whether the fallback carried it. Fresh by the newest input's 'at' on the intraday rule. A fresh record whose
    first source served none of the names it could (Alpaca down -> Yahoo for every US name) or answered with an error is
    flagged 'watch' (the Market Wrap shows it); an old fallback is just a stale row. No record yet (a book before its
    first pass with TRAPP2-CORE z273) is notDue, not missing."""
    fetch_fn = fetch_fn or fetch
    lim = limit_minutes("intraday", now_et)
    rows = []
    for b in BOOKS:
        if b in off:                                            # z377: not switched on yet
            continue
        row = {"name": f"{b} quote sources", "repo": b, "path": FEED_PATH, "feedsBot": False, "rule": "intraday",
               "maxMinutes": lim, "provenance": True}          # a record about the book, not one of its inputs
        try:
            doc = fetch_fn(b, FEED_PATH)
        except Exception as e:                           # noqa: BLE001
            if isinstance(e, urllib.error.HTTPError):
                row["http"] = e.code
            if getattr(e, "code", None) == 404:
                row.update(status="notDue", note="no record yet - every pass writes it from TRAPP2-CORE z273 on")
            else:
                row.update(status="unknown", note=str(e)[:120])
            rows.append(row)
            continue
        ins = (doc or {}).get("inputs") if isinstance(doc, dict) else None
        ins = ins if isinstance(ins, dict) else {}
        stamps = [parse(v.get("at")) for v in ins.values() if isinstance(v, dict)]
        stamps = [t for t in stamps if t]
        if not stamps:
            row.update(status="unknown", note="no inputs recorded")
            rows.append(row)
            continue
        ts = max(stamps)
        age = (now - ts).total_seconds() / 60
        row.update(updated=ts.strftime("%Y-%m-%dT%H:%M:%SZ"), ageMinutes=round(age))
        row["status"] = "notDue" if lim is None else ("ok" if age <= lim else "stale")
        parts, watch = [], []
        for kind in ("quotes", "bars"):
            v = ins.get(kind)
            if not isinstance(v, dict):
                continue
            served = " · ".join(f"{k} {n}" for k, n in (v.get("served") or {}).items()) or "none"
            plan = _plan_text((v.get("providers") or {}).get("alpaca"))
            note = (v.get("notes") or {}).get("alpaca")
            parts.append(f"{kind}: {served}" + (f" ({plan})" if plan and not note else f" (Alpaca: {note})" if note else "")
                         + (f", {v['missing']} not priced" if v.get("missing") else ""))
            order = v.get("order") or []
            errs = v.get("errors") or {}
            if v.get("fellBack") and order:
                watch.append(f"{kind}: {order[0]} served none of the {v.get('eligibleFirst')} names it could - "
                             + " / ".join(order[1:]) + " carried the pass" + (f" ({errs.get(order[0])})" if errs.get(order[0]) else ""))
            elif errs:
                watch.append(f"{kind}: " + "; ".join(f"{k} answered {e}" for k, e in errs.items()))
        row["note"] = "; ".join(parts)
        if watch and row["status"] == "ok":
            row.update(watch=True, watchWhy="; ".join(watch))
        rows.append(row)
    return rows


def limit_minutes(rule, now_et):
    """How old a file may be right now, or None when it isn't due (market closed)."""
    sess = session(now_et)
    if rule == "intraday":
        return 35 if sess == "regular" else 50 if sess == "extended" else None
    if rule == "session":
        return 50 if sess == "regular" else None
    if rule == "fx":
        return 45 if fx_open(now_et) else None
    if rule == "24h":
        return 45
    if rule == "daily":
        return 60 * (78 if now_et.weekday() in (5, 6, 0) else 30)   # weekday jobs: Saturday → Monday morning reach back to Friday
    if rule == "tue-sat":                                            # z212: CREDIT - Tue-Sat runs that GitHub starts hours late
        return 60 * (80 if now_et.weekday() in (6, 0, 1) else 40)   # Sunday → Tuesday reach back to Saturday's run
    if rule == "weekly":
        return 60 * 24 * 5
    if rule == "monthly":                                            # z222: a monthly release (CPI) - 50 days
        return 60 * 24 * 50
    return None


def main():
    now = datetime.now(timezone.utc)
    now_et = now.astimezone(ET)
    out = []
    t21 = runner_times()
    try:
        prev = json.loads(OUT.read_text()) if OUT.exists() else None
    except Exception:                                    # noqa: BLE001
        prev = None
    off = off_books(prev, readable)                      # z377: the new books not switched on yet
    prev = dict(prev or {}, booksOn=[b for b in NEW_BOOKS if b not in off])
    for name, repo, path, kind, rule, bot in CHECKS:
        if repo in off:
            continue
        lim = limit_minutes(rule, now_et)
        row = {"name": name, "repo": repo, "path": path, "feedsBot": bot, "rule": rule, "maxMinutes": lim}
        try:
            if repo == "TRAPP2-1" and t21 and t21.get(path) and not path.startswith("data/_runner/"):
                ts = parse(t21[path])                                     # z211: the runner's last change to it
                row["source"] = "local runner (mirror)"
            else:
                doc = fetch(repo, path)
                ts = stamp_of(doc, kind)
            if ts is None:
                row.update(status="unknown", note="no timestamp in the file")
            else:
                age = (now - ts).total_seconds() / 60
                row.update(updated=ts.strftime("%Y-%m-%dT%H:%M:%SZ"), ageMinutes=round(age))
                row["status"] = "notDue" if lim is None else ("ok" if age <= lim else "stale")
        except Exception as e:
            row.update(status="missing", note=str(e)[:120])
            if isinstance(e, urllib.error.HTTPError):
                row["http"] = e.code                      # z259: 404 / 403 / 451 = not there; else the network
        out.append(row)
    out += feed_rows(now, now_et, off=off)                        # z273: which source priced each book's last pass
    sb = supabase_live_check(now, now_et, off)
    if sb:
        out.append(sb)
    ig = supabase_integrity_check(now)                   # z241: the write lock + keep-forever net
    if ig:
        out.append(ig)
    ms = supabase_scores_check(now)                      # z286: the management scores the app reads first
    if ms:
        out.append(ms)
    # z211: a TRAPP2-1 input behind -> say where TRAPP2-1 runs now (the computer off, or that one job failing)
    runner = next((r for r in out if r["path"] == "data/_runner/status.json"), None)
    quiet = runner is not None and runner["status"] in ("stale", "missing", "unknown")
    if quiet:
        runner["note"] = RUNNER_NOTE + (f" ({runner['note']})" if runner.get("note") else "")
    for r in out:
        if r["repo"] == "TRAPP2-1" and r is not runner and r["status"] in ("stale", "missing"):
            r["note"] = ("the local runner is quiet (see its row)" if quiet else
                         "the local runner is running but hasn't refreshed this - valuatio status, and the job's log in "
                         "~/valuatio/state/logs") + (f" · {r['note']}" if r.get("note") else "")
    # z212: CREDIT has no loop or runner to blame - GitHub's own (late) schedule; say where to look
    for r in out:
        if r["repo"] == "TRAPP2-CREDIT" and r["status"] in ("stale", "missing"):
            r["note"] = CREDIT_NOTE + (f" · {r['note']}" if r.get("note") else "")
    # z189: one book dark while the others are live is its session loop not running (11-16: TRAPP2-4 had no pass by the
    # open - the heartbeat's Monday kick didn't include it). Say what to do on the card instead of just "stale".
    quotes = [r for r in out if r["repo"] in BOOKS and r["name"] == f"{r['repo']} quotes"]
    live = [r["repo"] for r in quotes if r["status"] == "ok"]
    for r in quotes:
        if r["repo"] == "TRAPP2-1":            # z211: no Actions loop for it any more - the runner's note below
            continue
        if r["status"] == "stale" and len(live) >= 2:
            r["note"] = (f"{r['repo']}'s session loop isn't running while {len(live)} other books are live - Actions → {r['repo']} → "
                         "Intraday Quotes + 15-min Tape → Run workflow; weekday 0807 UTC starts come from the Supabase heartbeat "
                         "(is this repo in valuatio-intraday? re-run supabase/heartbeat.sql)")
    # z259 (#23 item 4): a book unreadable as a whole - one row first, its files' rows tagged, booksDown for the alert
    down, github_down = dark_books(out, prev, now)
    book_rows(out, down, github_down)
    summ = {k: sum(1 for r in out if r["status"] == k) for k in ("ok", "stale", "missing", "notDue", "unknown")}
    bad_bot = [r["name"] for r in out if r["feedsBot"] and r["status"] in ("stale", "missing")]
    doc = {"asOf": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": session(now_et), "summary": summ,
           "botInputsDown": bad_bot, "booksDown": down, "githubDown": github_down, "alertPasses": BOOK_ALERT_PASSES,
           "booksOn": prev["booksOn"],                    # z377
           "checks": out}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=1))
    print(f"[health] {now_et:%a %H:%M} ET · {session(now_et)} · ok {summ['ok']} · stale {summ['stale']} · missing {summ['missing']} · not due {summ['notDue']}"
          + (f" · BOT INPUTS DOWN: {', '.join(bad_bot)}" if bad_bot else ""))
    for b in down:                                       # z259: on the run's page, not only in the file
        print(f"::error title=Data health - {b['repo']} unreadable::every file this loop reads from {b['repo']} is missing "
              f"({b['files']}) since {et_hm(b['since'])}, check {b['passes']} in a row" + (f" - {b['why']}" if b.get("why") else ""))
    if github_down:
        print("::warning title=Data health::every repo answered 'not found' at once - GitHub (raw) or this runner's network")
    for r in out:
        if r["status"] in ("stale", "missing", "unknown"):
            print(f"  {r['status'].upper():8} {r['name']:28} {r.get('ageMinutes', '—')} min (limit {r['maxMinutes']}) · {r['repo']}/{r['path']} {r.get('note', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
