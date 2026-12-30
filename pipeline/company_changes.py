#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/company_changes.py
#
#  z372 - COMPANIES THAT ARE BOUGHT, MERGE, GO PRIVATE, GO BANKRUPT OR ARE DELISTED, CAUGHT DAILY AND KEPT. Collin 12-30:
#  "if a company is merged it is caught in the news or elsewhere to know what they merged into and keep this stored".
#  Until now the SEC's ticker map said that a ticker had left (OGN, 12-28), not why or into whom.
#
#  Runs in the SEC job (0705 / 1810 ET), after fetch_sec.py and before symbols.py. It reads
#    data/sec/<T>.json          the 8-Ks of every company in the books with their Items, and the deal forms (fetch_sec, z372):
#                               25 / 25-NSE (leaves its exchange), 15 (stops reporting), SC 13E3 (goes private), SC TO-T /
#                               SC 14D9 (tender offer), DEFM14A / PREM14A (merger vote)
#    the filings themselves     each once: the terms (cash a share, the buyer's shares a share), the buyer, the day
#    data/news/latest.json      headlines that say a listed company is bought, bankrupt or delisted: leads, never a fact
#    TRAPP2-BOT's open trades   a name a trader holds is read first, and every merger agreement of it
#  -> data/symbols/detected.json  append-only: what happened, dated, its source the filing, its terms as numbers (deal.basis
#                               'filing'). symbols.py puts it in the registry; TRAPP2-BOT settles open trades on it
#  -> data/symbols/deals.json   the deals announced and not closed, the news leads, and which filings were read
#
#  WHAT COUNTS (a guess is worse than a gap - open trades settle on this):
#    bought / merged   an 8-K with Item 2.01 and 3.01 (or a Form 25 for the common stock) that says each common share became
#                      the right to receive something. The day is the filing's own ("earliest event reported")
#    its terms         kept only when they read one way: one cash amount, one ratio, no election between them. Anything
#                      else is recorded without terms and says so (terms.unclear)
#    bankruptcy        Item 1.03, when the listed company itself filed (EchoStar's 08-03 was only its Hughes subsidiaries).
#                      The stock can go on trading, so it is a flag, not an end
#    delisted          Item 3.01 that says the day trading in the common stock is suspended, not one the company still
#                      fights; or a Form 25 for the common stock that the exchange filed for cause (Rule 12d2-2(b))
#    announced         Item 1.01 (or the first deal form) with a merger agreement in which THIS company is the one bought
#  A company that is not in the SEC's 8-K system (most foreign listings, funds) is not seen here; the news leads and the
#  SEC's ticker map still are. Stdlib only. Offline self-test: tests/test_company_changes.py.
# ============================================================
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import sec_more as sm  # noqa: E402

BUILD = "z372"
SEC = ROOT / "data" / "sec"
OUT = ROOT / "data" / "symbols"
DETECTED, DEALS = OUT / "detected.json", OUT / "deals.json"
NEWS = ROOT / "data" / "news" / "latest.json"
RAW = "https://raw.githubusercontent.com/" + (os.environ.get("VALUATIO_OWNER") or "TheMostLocal")
UA = (os.environ.get("SEC_USER_AGENT") or "").strip()
DOCS = int(os.environ.get("CHANGES_DOCS", "250"))            # filings read a run (about 600 the first time, then a few a day)
KEEP_DAYS = 200                                              # fetch_sec keeps 180 days of 8-Ks
DEAL_MAX_DAYS = 730                                          # an announced deal older than this is dropped
DEAL_FORMS = {"25": "leaves its exchange", "25-NSE": "leaves its exchange", "15-12B": "stops reporting", "15-12G": "stops reporting", "15-15D": "stops reporting",
              "SC 13E3": "goes private", "SC TO-T": "tender offer", "SC 14D9": "tender offer", "PREM14A": "merger vote", "DEFM14A": "merger vote"}
LOOK = {"completed-unsure": "a merger closed and its shares may have ended; the filing does not say so in one way",
        "bankruptcy-part": "a bankruptcy filing by companies it owns, not by itself", "delisting-notice": "its exchange has started to delist it"}
HINTS = {"SC 13E3", "SC TO-T", "SC 14D9", "PREM14A", "DEFM14A"}
NOT_COMMON = re.compile(r"\b(?:option|restricted|unit award|RSUs?|PSUs?|performance|phantom|deferred|warrant|preferred|preference|incentive|equity award|appreciation|notes?)s?\b", re.I)


def log(m):
    print(f"[changes] {m}", flush=True)


def read(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return default


def write(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def flat(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


# ------------------------------------------------------------------------------------------------- the terms ---
_GET = re.compile(r"(?:right\s+to\s+receive|became\s+entitled\s+to\s+receive|(?:was|were|be)\s+exchanged\s+for|(?:was|were|be)\s+converted\s+into)\b", re.I)
_CASH = re.compile(r"(?:US|U\.S\.\s?)?\$\s?(\d{1,5}(?:,\d{3})*(?:\.\d{1,4})?)(?!\s*(?:million|billion))", re.I)
_RATIO = re.compile(r"(?<![\d.$,])(\d{1,3}(?:\.\d{1,8})?)\s*(?:\((?:the\s+)?[“\"][^”\"]{3,40}[”\"]\)\s*)?(?:of\s+(?:a|one)\s+)?(?:(?:validly|duly|newly|fully|non-?assessable|issued|authorized|paid|and|,)\s*){0,8}"
                    r"(?:[A-Z][\w&.\-]*\s+){0,4}(?:ordinary\s+|common\s+|American\s+depositary\s+)?(?:[Ss]hares?|ADSs?)\b")
_ELECT = re.compile(r"\b(?:cash|stock|share|mixed)\s+election\b|\bat\s+the\s+(?:election|option)\s+of\s+the\s+holder|\belect(?:ed)?\s+to\s+receive\b", re.I)
_CVR = re.compile(r"contingent\s+value\s+right", re.I)


def terms(text):
    """What each common share became, from a merger 8-K's words -> {cash?, ratio?, cvr?, text} , {unclear: why, text} or None."""
    t, seen = flat(text), []
    for m in _GET.finditer(t):
        before, after = t[max(0, m.start() - 420):m.start()], t[m.end():m.end() + 520]
        share = [x for x in re.finditer(r"\b(?:each|every)\b[^.;]{0,160}?\b(?:shares?|units?)\b", before, re.I)]
        if not share:
            continue
        subject = before[share[-1].start():]
        if NOT_COMMON.search(subject[:200]) or re.search(r"\bMerger\s+Sub\b[^.]{0,40}\b(?:was|were|be)\b", subject):
            continue
        after = re.split(r"(?<=[A-Za-z)”\"])\.\s+(?=[A-Z])|;\s*provided", after)[0]          # an amount after 'cash in lieu of fractions' still counts
        cash = [float(x.group(1).replace(",", "")) for x in _CASH.finditer(after) if not re.search(r"par\s+value(?:\s+of)?\s*$", after[max(0, x.start() - 14):x.start()], re.I)]
        ratio = [float(x.group(1)) for x in _RATIO.finditer(after) if float(x.group(1)) > 0 and not (float(x.group(1)) == 1 and cash)]
        if not cash and not ratio:
            continue
        said = flat((subject + t[m.start():m.end()] + after)[:420])
        seen.append((tuple(sorted(set(cash))), tuple(sorted(set(ratio))), bool(_ELECT.search(after) or _ELECT.search(subject)), bool(_CVR.search(after)), said))
    if not seen:
        return None
    full = [s for s in seen if s[0] or s[1]]
    kinds = {(s[0], s[1]) for s in full}
    out = {"text": full[0][4]}
    if any(s[2] for s in full) or _ELECT.search(t):
        return dict(out, unclear="holders could choose between cash and shares")
    if len(kinds) > 1:
        return dict(out, unclear="the filing gives more than one set of terms")
    cash, ratio = next(iter(kinds))
    if len(cash) > 1 or len(ratio) > 1:
        return dict(out, unclear="the filing gives more than one amount a share")
    if cash:
        out["cash"] = cash[0]
    if ratio:
        out["ratio"] = ratio[0]
    if full[0][3]:
        out["cvr"] = True
    return out


_TAIL = re.compile(r",\s*(?:an?\s+(?:[\w\-]+\s+){0,6}?(?:corporation|company|limited|partnership|trust|bank|entity|REIT)\b[^“\"()]*|organi[sz]ed\s+under[^“\"()]*|incorporated\s+(?:in|under)[^“\"()]*)$", re.I)
_LEAD = re.compile(r"^.*(?:\bby\s+and\s+(?:among|between)\b|\bamong\b|\bbetween\b|\bwith\b|\bby\b|\bof\b(?=\s+[A-Z][\w.&\-]+\s+(?:Inc|Corp|Ltd|LLC|PLC|plc))|;|\(\s*(?:the\s+)?[“\"][^”\"]{2,40}[”\"]\s*\)\s*,?(?:\s*and)?|,\s+and\b)\s+", re.I | re.S)


def buyer(text, own=None):
    """The buyer's name: what the filing defines as Parent, Buyer, Acquiror ... -> str or None."""
    t = flat(text)[:14000]
    got = _GET.split((terms(t) or {}).get("text") or "", maxsplit=1)[-1]
    nm = r"([A-Z][\w&\-]*(?:\s[A-Z][\w&\-]*){0,2}?)"
    short = (re.search(rf"\bstock,?\s+(?:(?:[^.;“]|\.(?=\d)){{0,70}}?,?\s+)?of\s+(?:the\s+)?{nm}(?=\s+(?:and|for|plus|\()|[.,;]|$)", got)
             or re.search(rf"(?:\bof\s+|\bshares?\s+of\s+|\d\s+){nm}\s+(?:Class\s+[A-Z]\s+)?(?:[Cc]ommon\s+|[Oo]rdinary\s+)?(?:[Ss]tock|[Ss]hares)\b", got))
    alias = short.group(1) if short else None                                 # 0.14625 shares of K-C common stock
    for term in ([re.escape(alias)] if alias and not re.match(r"(?:Company|Common|Class|Exchange|Merger)\b", alias) else []) + ["Parent", "Buyer|Purchaser|Acquir[eo]r|Parent\\s+Entity|Bidder"]:
        for m in re.finditer(rf"\(\s*(?:collectively,?\s*)?(?:the\s+)?[“\"](?:{term})[”\"][^)]{{0,60}}\)", t):
            x = _TAIL.sub("", t[max(0, m.start() - 300):m.start()].strip()).strip(" ,")
            x = _LEAD.sub("", x).strip(" ,")
            x = re.sub(r"^.*\b(?:19|20)\d\d(?:\s*\([^)]*\))?\s*,\s+", "", x)                        # 'On July 6, 2026, Vertex ...'
            x = re.sub(r"^(?:(?:and|the|by|with|among)\s+)+", "", x)
            x = re.sub(r"^Company\s*(?:,\s*(?:and\s+)?|and\s+)", "", x)
            if own and x.lower().startswith(flat(own).lower().rstrip(".") ):
                x = re.sub(r"^(?:and|with)\s+", "", x[len(flat(own).rstrip(".")):].lstrip("., "))
            me = re.match(r"(?:the\s+)?([\w&\-]{3,})", flat(own), re.I) if own else None
            if me:
                x = re.sub(rf"^{re.escape(me.group(1))}\s*,\s*(?=[A-Z])(?!(?:Inc|Corp|Ltd|LLC|L\.P)\b)", "", x, flags=re.I)      # 'among Shoals, Array Technologies, Inc.'
            if 2 < len(x) <= 90 and x[0].isupper() and not sm_same(x, own):
                return x
    return None


def core(name):
    """A company's name without its legal words (sec_more.name_core), for matching a buyer to its ticker."""
    return sm.name_core(name) if name else ""


def sm_same(a, b):
    x, y = core(a), core(b)
    return bool(x and y and x == y)


def own_company(t, own=None):
    """Does the filing's 'the Company' mean the filer? A buyer's own 8-K can call its target 'the Company'."""
    first = re.match(r"(?:the\s+)?([\w&\-]{3,})", flat(own), re.I) if own else None
    d = [m for m in re.finditer(r"([^.;“”\"]{0,140}(?:[^;“”\"]{0,40}))\((?:[^()“”\"]{0,60}|[^()]{0,60},?\s+)?(?:the\s+|our\s+)?[“\"](?:the\s+)?Company[”\"]", t)]
    if not first or not d:
        return True
    return any(re.search(rf"\b{re.escape(first.group(1))}\b", m.group(0), re.I) or re.search(r"\bregistrant\b", m.group(0), re.I) for m in d[:3])


def is_target(text, own=None):
    """Is THIS company the one being bought? (a buyer's own 8-K describes the same merger)"""
    t = flat(text)
    if not own_company(t, own):
        t = re.sub(r"\bthe\s+Company\b", "the Other", t, flags=re.I)
    first = re.match(r"(?:the\s+)?([\w&\-]{3,})", flat(own), re.I) if own else None
    first = re.escape(first.group(1)) if first and core(own) else None
    name = r"(?:the\s+Company" + (rf"|(?:the\s+)?{first}[\w.,& ]{{0,40}}?" if first else "") + r")"
    return bool(re.search(rf"\bmerge[ds]?\s+with\s+and\s+into\s+{name}\b", t, re.I) or re.search(rf"\bmerger\s+of\s+(?:the\s+)?(?:Merger\s+Sub|Purchaser|Acquisition\s+Sub)[\w ]{{0,30}}\s+with\s+and\s+into\s+{name}\b", t, re.I)
                or re.search(rf"\b(?:acquire|purchase)\s+(?:all|any\s+and\s+all)\b[^.]{{0,80}}\bshares?\b[^.]{{0,80}}\bof\s+{name}\b", t, re.I)
                or re.search(rf"{name}\s+(?:will\s+(?:survive|continue|become)|surviving|survived|became|becoming|shall\s+(?:survive|become))\b[^.]{{0,120}}\b(?:wholly[\s\-]+owned|direct\s+or\s+indirect|indirect)\b", t, re.I))


def its_own_share(said, text, own=None):
    """Is the share that was turned into something THIS company's? A buyer can report the same closing in the same Items."""
    subject = _GET.split(said or "", maxsplit=1)[0]
    subject = re.sub(r"\(.*?\)|[“\"][^”\"]*[”\"]", " ", subject)
    who = {w for w in re.findall(r"\b[A-Z][\w&\-]+", re.sub(r"^\s*\w+", "", subject))
           if w not in ("Class", "Common", "Stock", "Share", "Shares", "Ordinary", "Company", "Effective", "Time", "Merger", "Agreement", "Dissenting", "Excluded", "Sub", "Closing", "Parent", "Series")}
    named = re.search(r"\bthe\s+Company\b|\bCompany\s+(?:Common|Ordinary|Share)", subject)
    if named and not own_company(flat(text), own):
        return False
    if named or not who:
        return True
    t, first = flat(text), re.match(r"(?:the\s+)?([\w&\-]{3,})", flat(own), re.I) if own else None
    mine = {first.group(1).lower()} if first else set()
    for m in re.finditer(rf"\b{re.escape(first.group(1))}\b[^()]{{0,90}}\(([^)]{{0,120}})\)", t, re.I) if first else ():
        mine |= {w.lower() for x in re.findall(r"[“\"]([^”\"]+)[”\"]", m.group(1)) for w in re.findall(r"[\w&\-]+", x)}
    return any(w.lower() in mine for w in who) or is_target(text, own)


def expected(text):
    m = re.search(r"\bexpected\s+to\s+(?:close|be\s+completed|be\s+consummated)\s+((?:in|by|during|before|on)\s+[^.;,()]{4,60})", flat(text), re.I)
    return m.group(1) if m else None


def filed_itself(t, own=None):
    """Did the listed company itself file for bankruptcy, or only companies it owns?"""
    m = re.search(r"\bfiled\s+(?:a\s+)?voluntary\s+petitions?|\bcommenced\s+(?:a\s+)?voluntary\s+(?:cases?|proceedings?)|\binvoluntary\s+petition\s+(?:was\s+filed\s+)?against", t, re.I)
    if not m:
        return False
    who = re.split(r"(?<=[a-z”\")])\.\s+(?=[A-Z])", t[max(0, m.start() - 700):m.start()])[-1] + (t[m.end():m.end() + 60] if "against" in m.group(0).lower() else "")
    first = re.match(r"(?:the\s+)?([\w&\-]{3,})", flat(own), re.I) if own else None
    name = r"(?:the\s+Company" + (rf"|{re.escape(first.group(1))}" if first else "") + r")"
    mine = [x for x in re.finditer(rf"\b{name}\b(?!['’]s?\b)", who, re.I)
            if not re.search(r"(?:subsidiar(?:y|ies)|affiliates?|parent|board|directors|shareholders?|stockholders?)\s+of\s+(?:the\s+)?$", who[:x.start()], re.I)]
    return bool(mine)


def item301(text):
    """The Item 3.01 section, without its title."""
    t = text or ""
    best = ""
    for m in re.finditer(r"Item\s*3\.01", t, re.I):
        tail = t[m.start():m.start() + 9000]
        end = re.search(r"\bItem\s*(?:[1245678]\.\d\d|9\.01)\b|\bSIGNATURES?\b", tail[10:])
        x = tail[:(end.start() + 10) if end else len(tail)]
        best = x if len(x) > len(best) else best
    return flat(re.sub(r"^Item\s*3\.01[\s\S]{0,40}?Notice\s+of\s+Delisting[\s\S]{0,140}?Standard\s*(?:[;,]?\s*Transfer\s+of\s+Listing)?\s*\.?", "", best, flags=re.I))


_MON = r"((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})"
_SUSP = re.compile(r"(?:trading\s+(?:in|of)\s+[^.;]{0,120}?\b(?:will\s+be|was|were|is|are|has\s+been|to\s+be)\s+(?:\w+\s+)?(?:suspended|halted)|\bsuspend(?:ed)?\s+trading\s+(?:in|of)\b|\bsuspension\s+of\s+trading\b)", re.I)


def suspended(text, day):
    """Item 3.01: trading in the common stock ends on a day, for good -> {date, exchange, otc} or None. A notice the company
    can still cure or appeal is not one."""
    sec = item301(text)
    if not sec or sm._MOVE301.search(sec) and not sm._MISSED301.search(sec):
        return None
    quits = re.search(r"(?:not|no\s+longer)\s+(?:to\s+)?(?:intend\w*\s+to\s+|plan\w*\s+to\s+)?(?:appeal|request\s+(?:an?\s+)?(?:appeal|hearing|review))|(?:decided|determined|elected|intends?)\s+not\s+to\s+(?:appeal|request|contest|seek)", sec, re.I)
    for x in re.split(r"(?<=[a-z”\")])\.\s+(?=[A-Z])", sec):
        m = _SUSP.search(x)
        if not m or NOT_COMMON.search(x) and not re.search(r"common\s+(?:stock|shares)|ordinary\s+shares|securities", x, re.I):
            continue
        if re.search(r"\bunless\b|\bif\b|\bmay\b|\bcould\b|\bwould\b|\bpending\b|\bstay", x, re.I) and not quits:
            continue
        on = [d for d in re.finditer(_MON, x)]
        near = min(on, key=lambda d: abs(d.start() - m.end()) if d.start() >= m.start() else 500 + m.start() - d.end()) if on else None
        when = sm._long_date(near.group(1)) if near else day if re.search(r"immediately", x, re.I) else None
        if not when:
            continue
        otc = re.search(r"(?:OTC|Pink|over[\s\-]the[\s\-]counter)[^.;]{0,220}?\b(?:symbol|ticker)s?\b[^.;“\"]{0,30}[“\"]([A-Z]{4,6})[”\"]", sec)
        return {"date": when, "exchange": exchange((re.search(rf"\b({sm._X301})\b", sec) or [None, None])[1] or ""), "otc": otc.group(1) if otc else None}
    return None


# ------------------------------------------------------------------------------------------------- one filing ---
def read_8k(text, items, own=None, filed=None):
    """An 8-K's words -> {"kind": completed | announced | ended | bankruptcy | none, ...}."""
    its, day = set(items or []), sm.report_date(text) or filed
    if filed and day and not (0 <= (date.fromisoformat(filed) - date.fromisoformat(day)).days <= 30):
        day = filed
    t = flat(text)
    if "1.03" in its:
        ch = re.search(r"\bchapter\s+(7|11|15)\b", t, re.I)
        return {"kind": "bankruptcy" if filed_itself(t, own) else "bankruptcy-part", "date": day, "chapter": ch.group(1) if ch else None}
    if "2.01" in its and "3.01" in its:
        x = terms(text)
        if x and re.search(r"wholly[\s\-]+owned|direct\s+or\s+indirect\s+subsidiary|surviving|Scheme|exchanged\s+for", t, re.I):
            if not its_own_share(x["text"], text, own):
                return {"kind": "completed-unsure", "date": day}
            return {"kind": "completed", "date": day, "by": buyer(text, own), "terms": x}
        return {"kind": "none"}
    if "3.01" in its:
        x = suspended(text, day)
        if x:
            return dict(x, kind="delisted", date=x["date"] or day)
        if re.search(r"(?:commence|initiat|begin|start)\w*\s+(?:the\s+)?proceedings\s+to\s+delist|determin\w+\s+to\s+delist|will\s+be\s+delisted|delisting\s+determination|suspend\w*\s+trading", item301(text), re.I):
            return {"kind": "delisting-notice", "date": day}
    if "1.02" in its and "2.01" not in its and re.search(r"terminat\w+[^.]{0,120}\bmerger\s+agreement\b|\bmerger\s+agreement\b[^.]{0,120}\bterminat", t, re.I) and "1.01" not in its:
        return {"kind": "ended", "date": day}
    if re.search(r"agreement\s+and\s+plan\s+of\s+merger|\bmerger\s+agreement\b|arrangement\s+agreement|scheme\s+of\s+arrangement|tender\s+offer", t, re.I) and is_target(text, own):
        x = terms(text)
        if x:
            return {"kind": "announced", "date": day, "by": buyer(text, own), "terms": x, "expected": expected(text)}
    return {"kind": "none"}


def read_25(xml):
    """A Form 25's own fields -> {class, rule, exchange}. Rule 12d2-2(a): redeemed, matured or exchanged in a merger;
    (b): struck by the exchange; (c): withdrawn by the company (a move, or going dark)."""
    s = xml.decode("utf-8", "replace") if isinstance(xml, (bytes, bytearray)) else str(xml or "")
    one = lambda tag: flat((re.search(rf"<(?:\w+:)?{tag}>([\s\S]*?)</", s) or [None, ""])[1])
    rule = re.search(r"12d2-2\s*\(([abc])\)", one("ruleProvision") or s)
    names = re.findall(r"<(?:\w+:)?entityName>([\s\S]*?)</", s)
    return {"class": one("descriptionClassSecurity") or None, "rule": rule.group(1) if rule else None, "exchange": exchange(names[0]) if names else None}


def exchange(name):
    n = str(name or "")
    return next((v for k, v in (("NASDAQ", "Nasdaq"), ("AMERICAN", "NYSE American"), ("ARCA", "NYSE Arca"), ("NEW YORK STOCK", "NYSE"), ("NYSE", "NYSE"), ("CBOE", "Cboe")) if k in n.upper()), flat(n) or None)


def common(desc):
    return bool(re.search(r"common|ordinary|class\s+[a-c]\b|shares\s+of\s+beneficial|depositary\s+(?:shares|receipts)", str(desc or ""), re.I)) and not NOT_COMMON.search(str(desc or ""))


# -------------------------------------------------------------------------------------------------- the run ---
def forms_from(sub, today, days=KEEP_DAYS):
    """The deal forms in a company's EDGAR submissions, newest first -> [{form, date, acc, doc}] (fetch_sec keeps them)."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    return [{"form": f, "date": fd, "acc": a, "doc": d} for f, fd, a, d in
            zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [], r.get("primaryDocument") or []) if f in DEAL_FORMS and fd >= cut][:12]


def queue(docs, seen, held):
    """The filings to read, the ones that matter most first: [(rank, date, ticker, event)]."""
    out = []
    for t, d in docs.items():
        hint = any(f.get("form") in HINTS for f in d.get("dealForms") or [])
        for e in d.get("events") or []:
            its = set(e.get("items") or [])
            if not e.get("acc") or not e.get("doc") or e["acc"] in seen:
                continue
            if {"2.01", "3.01"} <= its or "1.03" in its:
                rank = 1
            elif "3.01" in its:
                rank = 2
            elif t in held and "1.01" in its:
                rank = 2
            elif "1.01" in its and hint:
                rank = 3
            elif "1.02" in its and "2.01" not in its and "1.01" not in its:
                rank = 4
            elif "1.01" in its and not its & {"2.03", "2.04", "3.02"}:
                rank = 5 if its & {"7.01", "8.01"} else 6                     # where merger agreements are announced (ADT's 10-29 had neither)
            else:
                continue
            out.append((0 if t in held else rank, e.get("date") or "", t, e))
        for f in d.get("dealForms") or []:
            if f["form"] == "25-NSE" and f["acc"] not in seen:
                out.append((1, f["date"], t, dict(f, items=[])))
    return sorted(out, key=lambda x: (x[0], [-ord(c) for c in x[1]], x[2]))


def url_of(cik, e):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{e['acc'].replace('-', '')}/{str(e['doc']).split('/')[-1]}"


def tickers_of(name, names):
    """The buyer's share classes, when a listed company has exactly that name: ['ICE'], ['FOXA', 'FOX']; no preferred, warrant or unit."""
    got = names.get(core(name)) if name and core(name) else None
    got = [got] if isinstance(got, str) else list(got or [])
    plain = [t for t in got if "-" not in t] or got[:1]
    return [t for t in plain if not any(t != u and t.startswith(u) and t[len(u):] in ("W", "WS", "WW", "U", "R", "P", "L", "N", "M", "O") for u in plain)] or plain[:1]


def ticker_of(name, names):
    return (tickers_of(name, names) or [None])[0]


def event_of(t, d, r, src, names, today, size=None):
    """A read filing -> an event for detected.json (symbols.py's shape), or None."""
    base = {"symbol": t, "date": r["date"], "name": d.get("secName") or names.get("=" + t) or t, "cik": d.get("cik"), "detected": today, "source": src, "checked": None,
            **({"size": size} if size else {})}
    if r["kind"] == "bankruptcy":
        return dict(base, type="bankruptcy", **({"chapter": r["chapter"]} if r.get("chapter") else {}))
    if r["kind"] == "delisted":
        return {k: v for k, v in dict(base, type="delisted", exchange=r.get("exchange"), otc=r.get("otc"), note=r.get("note")).items() if v is not None or k == "checked"}
    x, by = r.get("terms") or {}, r.get("by")
    also = tickers_of(by, names)
    e = dict(base, type="acquired", by=by, byTicker=also[0] if also else None)
    if d.get("private"):
        e["private"] = True
    if x.get("unclear"):
        e["unclear"] = x["unclear"]
    elif x.get("cash") or x.get("ratio"):
        e["deal"] = {k: v for k, v in {"cash": x.get("cash"), "ratio": x.get("ratio"), "currency": "USD", "basis": "filing", "source": src, "toTicker": e["byTicker"] if x.get("ratio") and len(also) == 1 else None,
                                       "unclear": f"{by} has more than one share class ({', '.join(also)}) and which one the filing means is not settled" if x.get("ratio") and len(also) > 1 else None,
                                       "note": "plus a contingent value right, not counted" if x.get("cvr") else None}.items() if v is not None}
    e["said"] = (x.get("text") or "")[:300] or None
    return {k: v for k, v in e.items() if v is not None or k == "checked"}


def merge_events(have, new, days=45):
    """New events that aren't on file yet: one a symbol and kind within `days` (a filing amended, a second notice)."""
    out = []
    for e in new:
        same = next((h for h in have + out if h.get("symbol") == e["symbol"] and h.get("type") == e["type"]
                     and abs((date.fromisoformat(str(h["date"])[:10]) - date.fromisoformat(e["date"][:10])).days) <= days), None)
        if same is None:
            out.append(e)
        elif e.get("deal") and not same.get("deal") and same in out:
            same.update(deal=e["deal"])
    return out


def leads(items, tickers, known, today, days=10):
    """Headlines that say a listed company is bought, bankrupt or delisted -> [{ticker, kind, headline, url, source, at}]. A
    lead is something to look at: it dates nothing and settles nothing."""
    cut, out, seen = (date.fromisoformat(today) - timedelta(days=days)).isoformat(), [], set()
    kinds = (("bankrupt", r"\bfiles?\s+for\s+(?:chapter\s+(?:7|11)|bankruptcy)|\bfiled\s+for\s+(?:chapter|bankruptcy)|\benters?\s+(?:chapter\s+11|receivership|administration)"),
             ("delisted", r"\bto\s+be\s+delisted\b|\bdelisted\s+from\b|\bdelisting\s+(?:from|notice|determination)|\bwill\s+delist\b|\bto\s+suspend\s+trading\s+in\b|\b(?:commence|begin|start)\w*\s+delisting\s+proceedings"),
             ("bought", r"\bto\s+be\s+(?:acquired|bought|taken\s+private)\b|\bagrees?\s+to\s+be\s+(?:acquired|bought)|\bto\s+go\s+private\b|\btake[- ]private\s+deal|\b(?:completes?|closes?|completed)\b[^.]{0,60}\b(?:acquisition|buyout|merger|takeover)\b|"
                       r"\bto\s+(?:acquire|buy)\b[^.]{3,80}\b(?:in|for)\b[^.]{0,30}\$\s?[\d.]+\s*(?:billion|bn|b\b|million)"))
    guess = re.compile(r"\?|\bcould\b|\bmay\b|\bmight\b|\bif\b|\brumou?r|\bshould\b|\breject|\bstock\s+(?:is|was|may)\b|\bvaluation\b", re.I)
    for a in items or []:
        h, tk, at = str(a.get("headline") or ""), a.get("ticker"), str(a.get("datetime") or "")[:10]
        tk = str(tk[0] if isinstance(tk, list) and len(tk) == 1 else tk if isinstance(tk, str) else "").upper()
        if not tk or tk not in tickers or at < cut or guess.search(h) or a.get("_tickerConfident") is False:
            continue
        k = next((k for k, rx in kinds if re.search(rx, h, re.I)), None)
        if k and (tk, k) not in seen:
            seen.add((tk, k))
            out.append({"ticker": tk, "kind": k, "headline": h[:200], "url": a.get("url"), "source": a.get("source"), "at": a.get("datetime"), "onFile": tk in known})
    return out


def held_names(fetch):
    """The tickers with an open trade, in VAL's journal and the floor's other books -> (set, unread)."""
    out, bad = set(), []
    paths = ["data/bot_training_data.json"] + [f"data/floor/books/{t}.json" for t in ("VINCE", "VIRGIL", "VANCE", "VEX", "VIO", "VON", "VITO", "VIK", "VAN", "VERA")]
    for p in paths:
        try:
            doc = fetch(f"{RAW}/TRAPP2-BOT/main/{p}")
            out |= {str(t.get("ticker") or "").upper() for t in (doc or {}).get("trades") or [] if t.get("status") == "open"}
        except Exception as e:                                                # noqa: BLE001 - a trader who has no book yet: 404
            if p == paths[0]:
                bad.append(f"TRAPP2-BOT {p}: {type(e).__name__}")
    out.discard("")
    return out, bad


def late_docs(docs, listed, detected, today, fetch, limit=40):
    """A company whose ticker left the SEC's list is no longer read by fetch_sec, and its closing 8-K can come after that:
    its filings are read here, by its SEC number, until what happened is on file. -> the tickers read again."""
    done = {e["symbol"] for e in detected if e.get("type") in ("acquired", "merged", "delisted")}
    gone = [t for t, d in docs.items() if d.get("cik") and t not in listed and t not in done]
    out, d0 = [], date.fromisoformat(today)
    for t in sorted(gone)[:limit]:
        try:
            sub = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{int(docs[t]['cik']):010d}.json"))
        except Exception as e:                                                # noqa: BLE001
            log(f"{t}: submissions {type(e).__name__}")
            continue
        r = (sub.get("filings") or {}).get("recent") or {}
        cut = (d0 - timedelta(days=180)).isoformat()
        docs[t]["events"] = [{"date": fd, "form": f, "items": [i.strip() for i in str(its or "").split(",") if i.strip()], "acc": a, "doc": doc}
                             for f, fd, a, its, doc in zip(r.get("form") or [], r.get("filingDate") or [], r.get("accessionNumber") or [], r.get("items") or [], r.get("primaryDocument") or [])
                             if f in ("8-K", "8-K/A") and fd >= cut]
        docs[t]["dealForms"] = forms_from(sub, d0)
        docs[t].setdefault("secName", sub.get("name"))
        out.append(t)
    return out


def run(docs, state, detected, held, names, today, fetch, sizes=None, news=None, budget=DOCS):
    """docs {ticker: data/sec doc}; state: deals.json; detected: the events on file. fetch(url) -> bytes.
    -> (new events, the new deals.json, what was read)."""
    state, sizes = dict(state or {}), sizes or {}
    cut = (date.fromisoformat(today) - timedelta(days=KEEP_DAYS)).isoformat()
    seen = {k: v for k, v in (state.get("read") or {}).items() if str(v[0]) >= cut}
    tries, pending = dict(state.get("tries") or {}), {p["symbol"]: p for p in state.get("pending") or [] if p.get("symbol")}
    found, n, counts, by_acc = [], 0, {}, {}
    look = {x["url"]: x for x in state.get("look") or [] if x.get("url") and str(x.get("at"))[:10] >= cut}      # filings that say something short of an event
    for d in docs.values():
        d["private"] = any(f.get("form") == "SC 13E3" for f in d.get("dealForms") or [])
    left = queue(docs, seen, held)
    for _rank, day, t, e in left:
        acc, d = e["acc"], docs[t]
        if acc in by_acc:
            r = by_acc[acc]
        else:
            if n >= budget:
                break
            n += 1
            src = url_of(d.get("cik"), e)
            try:
                b = fetch(src)
                if e.get("form") == "25-NSE":
                    f = read_25(b)
                    r = {"kind": "none"}
                    if f["rule"] == "b" and common(f["class"]):
                        r = {"kind": "delisted", "date": day, "exchange": f["exchange"], "note": "struck from listing by the exchange (Form 25)"}
                else:
                    r = read_8k(sm.html_text(b), e.get("items"), d.get("secName") or names.get("=" + t), day)
            except Exception as x:                                            # noqa: BLE001 - asked for again, three times at most
                tries[acc] = tries.get(acc, 0) + 1
                log(f"{t}: {acc} {type(x).__name__}")
                if tries[acc] < 3:
                    by_acc[acc] = None
                    continue
                r = {"kind": "unread"}
            tries.pop(acc, None)
            r["src"] = src
            by_acc[acc] = r
        if r is None:
            continue
        seen[acc] = [day, r["kind"]]
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
        if r["kind"] in ("completed", "bankruptcy", "delisted"):
            ev = event_of(t, d, r, r["src"], names, today, sizes.get(t))
            if ev:
                found.append(ev)
        elif r["kind"] == "announced" and (t not in pending or r["date"] >= str(pending[t].get("announced"))):
            x = r["terms"]
            who = r.get("by")
            pays = " and ".join(p for p in (f"${x['cash']:g} in cash" if x.get("cash") else "", f"{x['ratio']:g} of its shares" if x.get("ratio") else "") if p)
            pending[t] = {k: v for k, v in {
                "symbol": t, "name": d.get("secName") or names.get("=" + t), "by": who, "byTicker": ticker_of(who, names), "cash": x.get("cash"), "ratio": x.get("ratio"),
                "unclear": x.get("unclear"), "announced": r["date"], "expected": r.get("expected"), "private": d.get("private") or None, "held": t in held or None,
                "text": f"{who or 'a buyer'} agreed to buy {d.get('secName') or t}" + (f" for {pays} a share" if pays else ""), "source": r["src"], "size": sizes.get(t)}.items() if v is not None}
        elif r["kind"] in LOOK:
            look[r["src"]] = {"ticker": t, "kind": r["kind"], "headline": f"{d.get('secName') or names.get('=' + t) or t}: {LOOK[r['kind']]}", "url": r["src"], "source": "SEC 8-K", "at": r["date"]}
        elif r["kind"] == "ended" and t in pending and r["date"] >= str(pending[t].get("announced")):
            pending.pop(t)
            log(f"{t}: its deal was called off")
    new = merge_events(detected, found)
    over = {e["symbol"]: str(e["date"])[:10] for e in list(detected) + new if e.get("type") in ("acquired", "merged", "delisted")}
    old_deal = (date.fromisoformat(today) - timedelta(days=DEAL_MAX_DAYS)).isoformat()
    pending = {t: dict(p, held=True) if t in held else {k: v for k, v in p.items() if k != "held"} for t, p in pending.items()
               if not (over.get(t) and over[t] >= str(p.get("announced"))) and str(p.get("announced") or "") >= old_deal}
    known = {e["symbol"] for e in list(detected) + new} | set(pending)
    out = {"schema": "valuatio-company-deals/v1", "build": BUILD, "asOf": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "note": "Deals announced and not closed (each from its filing), and headlines that still need one (leads). Events that happened are in detected.json.",
           "pending": sorted(pending.values(), key=lambda p: (not p.get("held"), -(p.get("size") or 0), p["symbol"])),
           "leads": leads((news or {}).get("items"), set(docs) | held | {k[1:] for k in names if k.startswith("=")}, known, today) if news else state.get("leads") or [],
           "look": sorted((x for x in look.values() if not any(e["symbol"] == x["ticker"] and e.get("type") == "delisted" and str(e["date"])[:10] >= str(x["at"])[:10] for e in list(detected) + new)),
                          key=lambda x: (x["ticker"] not in held, str(x["at"]), x["ticker"])),
           "held": sorted(held), "read": dict(sorted(seen.items())), **({"tries": tries} if tries else {})}
    return new, out, {"read": n, "left": max(0, len({x[3]['acc'] for x in left}) - len(by_acc)), "kinds": counts}


def main():
    if not UA or "@" not in UA:
        log("SEC_USER_AGENT not set - skipped")
        return 0

    def get(url):
        req = urllib.request.Request(url, headers={"User-Agent": UA if "sec.gov" in url else "valuatio-changes", "Accept-Encoding": "identity"})
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
        time.sleep(0.12)
        return b
    today = date.today().isoformat()
    docs = {p.stem: d for p in sorted(SEC.glob("*.json")) for d in [read(p)] if isinstance(d, dict) and isinstance(d.get("events"), list)}
    names = {}
    try:                                                                      # the SEC's own list: a name -> its ticker, a ticker -> its name
        for v in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values():
            t = str(v["ticker"]).upper().replace(".", "-")
            names.setdefault("=" + t, v.get("title"))
            c = core(v.get("title"))
            if c and t not in names.setdefault(c, []):
                names[c].append(t)
    except Exception as e:                                                    # noqa: BLE001
        log(f"the SEC's ticker list not read ({type(e).__name__}) - buyers without their tickers this run")
    if len(names) > 1000:                                                     # the list was read whole
        again = late_docs(docs, {k[1:] for k in names if k.startswith("=")}, [e for e in (read(DETECTED, {}) or {}).get("events") or [] if isinstance(e, dict)], today, get)
        if again:
            log(f"{len(again)} no longer on the SEC's list, read by their company number: {', '.join(again)[:300]}")
    held, bad = held_names(lambda u: json.loads(get(u)))
    for b in bad:
        log(b)
    sizes = {t: v.get("mc") for t, v in ((read(SEC / "shares.json") or {}).get("tickers") or {}).items() if isinstance(v, dict) and v.get("mc")}
    det = read(DETECTED, {}) or {}
    detected = [e for e in det.get("events") or [] if isinstance(e, dict)]
    new, deals, did = run(docs, read(DEALS, {}), detected, held, names, today, get, sizes, read(NEWS))
    if new:
        write(DETECTED, {"schema": "valuatio-symbols-detected/v1", "asOf": deals["asOf"],
                         "note": "Append-only: SEC ticker-map changes confirmed on two runs (symbols.sec_diff) and what the filings say (company_changes, z372).", "events": detected + new})
    write(DEALS, deals)
    for e in new:
        log(f"new: {e['symbol']} {e['type']} {e['date']}" + (f" by {e['by']}" if e.get("by") else "") + (f" - {json.dumps({k: e['deal'][k] for k in ('cash', 'ratio') if k in e['deal']})}" if e.get("deal") else "")
            + (f" - terms not taken: {e['unclear']}" if e.get("unclear") else ""))
    log(f"{BUILD}: {len(docs)} companies · {did['read']} filing(s) read ({', '.join(f'{k} {v}' for k, v in sorted(did['kinds'].items())) or 'none'}), {did['left']} left for the next runs · "
        f"{len(new)} new event(s) · {len(deals['pending'])} deal(s) announced, {sum(1 for p in deals['pending'] if p.get('held'))} on a held name · {len(deals['leads'])} headline(s) to look at · {len(held)} held names")
    return 0


if __name__ == "__main__":
    sys.exit(main())
