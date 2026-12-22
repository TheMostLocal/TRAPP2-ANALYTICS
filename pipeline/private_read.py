# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/private_read.py
#  z239 - SR-TOP (site review 12-21, addendum 11): the KEY-ONLY repos. XTRAPP (the owner's corrections, Review
#  decisions, theses, a copy of the portfolio) and TRAPP2-PORT (the portfolio) are key-only (§1r entry 22) and go
#  private. Every pipeline that reads them builds its request here:
#    * PRIVATE_READ_TOKEN set (an Actions secret: a fine-grained token with Contents: Read on XTRAPP and TRAPP2-PORT)
#      -> the file comes through the GitHub API with that token, so the read keeps working once the repo is private;
#    * not set -> the public raw file, as before (works only while the repo is still public).
#  The token goes to api.github.com only, and only for those two repos - never to raw.githubusercontent.com, never
#  for another repo, never into a log line. TRAPP2-BOT is NOT in the list: Bets (the general bot trader) is public.
#  probe_public() is the done test and the guard (Market Wrap check privacy.public): it asks for each key-only file
#  the way anyone with the link would - no token, no cookie - and reports the HTTP status (200 = still public).
# ============================================================
import os
import re
import urllib.error
import urllib.request

PRIVATE_REPOS = ("XTRAPP", "TRAPP2-PORT")
# the files the site review found public (addendum 11) - what the guard asks for with no key
PRIVATE_PATHS = (("TRAPP2-PORT", "data/portfolio_data.json"), ("XTRAPP", "data/xtrapp_data.json"))
TOKEN_ENV = "PRIVATE_READ_TOKEN"
API = "https://api.github.com/repos"
_RAW = re.compile(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(?:refs/heads/)?main/([^?#]+)")


def private_repo(url):
    """The key-only repo a raw URL points into, else None."""
    m = _RAW.match(str(url or ""))
    return m.group(2) if m and m.group(2) in PRIVATE_REPOS else None


def token(env=None):
    return ((os.environ if env is None else env).get(TOKEN_ENV) or "").strip()


def request(url, headers=None, env=None):
    """urllib Request for url. A raw URL into a key-only repo, with the token set, becomes the same file through the
    GitHub API (raw media type, so the body is the file itself); everything else is left exactly as asked."""
    h = dict(headers or {})
    tok = token(env)
    m = _RAW.match(str(url or ""))
    if tok and m and m.group(2) in PRIVATE_REPOS:
        h.update({"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github.raw",
                  "X-GitHub-Api-Version": "2022-11-28"})
        h.setdefault("User-Agent", "valuatio-private-read")
        return urllib.request.Request(f"{API}/{m.group(1)}/{m.group(2)}/contents/{m.group(3)}?ref=main", headers=h)
    return urllib.request.Request(url, headers=h)


def probe_public(owner, repo, path, opener=None, timeout=20):
    """HTTP status a request with NO credentials gets for the raw file (200 = anyone with the link can read it;
    404 = private or gone). None when there was no answer. A HEAD request: nothing of the file is read."""
    opener = opener or urllib.request.urlopen
    url = f"https://raw.githubusercontent.com/{owner}/{repo}/main/{path}"
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "valuatio-privacy-check", "Cache-Control": "no-cache"})
    try:
        with opener(req, timeout=timeout) as r:
            return int(getattr(r, "status", None) or r.getcode())
    except urllib.error.HTTPError as e:
        return int(e.code)
    except Exception:                             # noqa: BLE001 - no answer is "unknown", never "private"
        return None
