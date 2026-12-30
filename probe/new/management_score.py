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
#               waiver or amendment; 3.01 delisting notice; 1.03 bankruptcy. z277: a 3.01 filed with 2.01 / 5.01 (the
#               acquisition completed, control changed) is the listing ending with a takeover - shown, not scored
#    insiders   Form 4: a selling cluster (3+ officers / directors selling in the open market within 30 days), a sale
#               within 90 days of the seller's own Rule 10b5-1 adoption (10-Q / 10-K Item 5 table), open-market buys
#               by officers / directors (a positive; the CEO or CFO more so); Form 144 notices are counted with the sales
#    pay        z277 (replaces z228's rule, which read only unrecognised 5.02s for any pay word - its one hit, ACHR
#               2025-07-21, was a new officer's pay package): the 5.02's pay sentences (sec_more.pay_502 -> doc.k502Pay,
#               one per kind per filing, terms like 'if' / 'in the event of' / 'subject to' never kept): retention money
#               (a retention / stay / special award) within 180 days after a CEO / CFO departure; a recovery the board
#               chose not to make ('impracticable', not sought, waived) or a forfeiture it waived after conduct
#    conduct    + z277: the conduct a 5.02's text gives even when it changes no one (NVIDIA's 12-09-2026 5.02(e):
#               'resigned … due to his violations of the Company's Code of Conduct'); a conduct word under a negation
#               ('not the result of any violation', 'other than for cause') or in a term ('if terminated for cause') is
#               not conduct (sec_more.conduct_hit); one reason per filing. z280: a term anywhere earlier in the sentence
#               ('In the event (i) it is determined …', 'terminable for Cause', an indemnity, an obligation to repay) - z277's
#               first run scored 8 such terms as conduct (AXS, BILL, BTBT, CPRI, SNOW, VRSN); sentences kept by that
#               reader are checked again here (sec_more.pay_entry_ok) and their filings read again
#    accountability  z277: after conduct or a restatement on file (within 24 months before), pay clawed back, the
#               board cutting the officer's pay, or the officer giving pay up: +3 once. A clawback with nothing adverse
#               on file is shown, not scored (it says pay was wrongly awarded, not why); awards forfeited on leaving are
#               shown beside conduct, not scored (the plans' own rule)
#    board      z285: the newest proxy (DEF 14A, within ~18 months; sec_more.proxy_board), capped -6: a 'controlled
#               company' (it says it relies on, or qualifies for, the exchange's governance exemptions - one holder or group
#               controls the vote) -3; otherwise directors the board calls independent under half -4, under two thirds -2
#               (the exchanges require a majority; two thirds is the investor-council standard). A controlled company's
#               share is shown, not scored again - the control is the reason. The CEO also Chair (or an executive chairing
#               the board) with no lead independent director in the proxy -2. The rest is shown at 0: the count and its
#               sentence, the Chair / CEO structure, the lead independent director. Wording the reader doesn't recognise is
#               shown as not read, never scored. z292: a proxy read by an older board reader (ver < sec_more.PROXY_VER - z285's
#               misread 'all but one', '57% of our independent … are diverse', a 2013-2017 biography …) keeps only its
#               'controlled company' finding (that reader is unchanged) until it is read again; its count, Chair / CEO and
#               lead director aren't shown meanwhile - one line says so.
#    stability  median tenure of the current officers whose start the 8-Ks give (3+ needed)
#    owners     z275 ownership held, z370: a 13D / 13G stake is the filing's own % where its share count doesn't fit ours (an ADS
#               of several shares, a split, convertibles - TV's 22.3 % read as 15,099.6 %), never over 100 %; a Form 4 holding,
#               which states no %, isn't counted where the filings around it show other units. Review's answer to 'what
#               role does this holder have?' may carry a role: a former role never counts (holder_decisions)
#  Score = 60 (nothing adverse on file) + the points below, clamped 0-100. Labels: 75+ strong, 60-74 steady,
#  45-59 watch, 30-44 weak, < 30 poor. Every point carries its reason, its date and the filing's link.
#  'Not scored' when the filings read so far are too thin to say anything: no 8-K 5.02 read yet AND fewer than 5
#  Form 4 trades + Form 144 notices in the window - shown as such, never as a neutral 60.
#  z401: ownership held leaves out a stake of someone who left the board or their office by the filings (gone()) - shown at 0.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sec_more as sm                             # z277: the guarded conduct check (conduct_hit) and the 5.02 pay reader

ROOT = Path(__file__).resolve().parent.parent
SEC_DIR = ROOT / "data" / "sec"
SHARDS = SEC_DIR / "management"                   # its own folder: nothing that reads data/sec/*.json mistakes it for a company
OUT = SHARDS / "index.json"                       # compact: {T: [score, label, evidence]} for the bot, QUANT, lists
VERSION = 3                                       # z275: + ownership held (Form 4 post-transaction holdings); z285: + the board (DEF 14A)
SHARES = SEC_DIR / "shares.json"                  # z275: the SEC share count per ticker (pipeline/shares.py, "tickers" -> {"s": …})
HOLDERS = SEC_DIR / "holders"                     # z276: Review's 'what role does this 5 %+ holder have?' - asked (open.json) and answered
HOLD_ASK_SCHEMA = "valuatio-holder-questions/v1"  #       (decisions.json, written by people_review.py)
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
    "clawback_waived": -4,        # z277: the board chose not to recover pay its clawback policy covers (impracticable / waived)
    "forfeit_waived": -4,         # z277: a forfeiture waived after conduct / a restatement on file
    "accountability": 3,          # z277: after conduct / a restatement: pay clawed back, cut by the board, or given up
    "tenure_long": 6, "tenure_mid": 3, "tenure_short": -4,
    "owners_some": 3, "owners_strong": 6,   # z275: officers + directors still hold >= 1 % / >= 5 % of the shares (Form 4)
    "controlled": -3,             # z285: a 'controlled company' (the proxy) - minority holders can't change the board
    "indep_under_half": -4, "indep_under_two_thirds": -2,   # z285: directors the board calls independent (not controlled)
    "no_independent_leader": -2,  # z285: the CEO also Chair / an executive Chair, and no lead independent director
}
CAPS = {"conduct": -30, "turnover": -24, "sell_cluster": -6, "sale_after_plan": -8, "buyer": 12,   # one selling cluster counts
        "ownership": 6, "pay": -6, "accountability": 3,                                     # z277: pay, accountability
        "board": -6}                                                                        # z285: the board (DEF 14A)
PROXY_DAYS = sm.PROXY_DAYS          # z285: a proxy older than this (~18 months) isn't read into the score
OWN_MAX_AGE_DAYS = 3 * 365          # z275: a holder's latest Form 4 holding older than this isn't counted (left, or never trades)
OWN_SOME, OWN_STRONG = 0.01, 0.05   # z275: share of the SEC share count held by officers and directors
UNIT_GAP = 1.25                     # z370: shares / our count more than this times the filing's own % - other units (an ADS of
#                                     several shares, a reverse split since, convertibles): the filing's % is the stake
UNIT_GAP_F4, UNIT_DAYS = 1.5, 200   # z370: a Form 4 gives no %: what the 13D / 13G filings nearest in time say about the units
CONDUCT_RX = sm.CONDUCT_RX                 # z277: one pattern (sec_more), read through sm.conduct_hit (negations, terms)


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


def _titles_502(c, doc):
    """z348: (the titles of a 5.02 line, from the person's Form 4s?) - a departure that names none ('Julia Brau Donnelly will
    depart from the Company': Pinterest's CFO) takes the title the person's own Form 4s give."""
    ts = c.get("titles") or []
    if ts or c.get("action") not in ("resigned", "terminated"):
        return ts, False
    p = ((doc.get("leadership") or {}).get("people") or {}).get(c.get("key")) or {}
    f4 = [t for t in (p.get("form4") or {}).get("titles") or [] if t]
    return f4, bool(f4)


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


ENTITY_RX = re.compile(r"(?:\bL\.?\s?P\.?$|\bLLC\b|\bL\.L\.C\b|\bInc\b|\bCorp\b|\bCorporation\b|\bFund\b|\bPartners\b|"
                       r"\bHoldings?\b|\bGroup\b|\bTrust\b|\bCapital\b|\bManagement\b|\bLtd\b|\bLimited\b|\bFoundation\b|"
                       r"\bInvestments?\b|\bAdvisors?\b|\bN\.A\.|\bAG\b|\bS\.A\.|\bPLC\b|\bCompany\b|\bCo\.)", re.I)


def _shown(doc, name):
    """z394: a name in this company's file, first name first (person_names.py); as filed when that isn't settled."""
    return ((doc.get("names") or {}).get("shown") or {}).get(str(name), name)


def _person(name):
    """z275: a person, not a fund / company that reports as a director (a sponsor's seat) - only people count as management."""
    return bool(name) and not ENTITY_RX.search(str(name))


# z401 (SR-254): what a filing calls someone who holds no office there now - one who left ('Former Director', 'Retired CFO') or
# one who never held one ('10% Stockholder', 'Stakeholder', 'Affiliate', 'Spouse Of Officer'). Read part by part between commas:
# 'director, 10% owner' is a director
LEFT_RX = re.compile(r"\b(?:former(?:ly)?|retired|no longer)\b|\bex-(?!officio)", re.I)
HOLDER_RX = re.compile(r"\b(?:stock|share|stake|unit)\s?holder\b(?!\s+(?:relations|services|officer|engagement|affairs))|\bholder of\b|(?:\b10|\bten)\s?(?:%|percent\b)|"
                       r"^(?:other\W+)?affiliates?\b|\baffiliate of\b|\bto affiliate\b|\bspouse\b|\bimmediate family\b", re.I)
OFFICE_RX = re.compile(r"\b(?:director|chair\w*|officer|president|c[eoft]o|general counsel|secretary|treasurer)\b", re.I)
STAYS_RX = re.compile(r"\b(?:continu|remain|transition)\w*\b.{0,120}?\b(?:director|board|chair\w*|officer|president)\b", re.I | re.S)


def _office_now(title):
    """z401: does this title name an office held now?"""
    parts = [x.strip() for x in str(title or "").split(",") if x.strip()]
    left = any(LEFT_RX.search(x) for x in parts)                  # 'Retired CEO, Consumer Banking': the rest is the old title
    return any(not LEFT_RX.search(x) and not HOLDER_RX.search(x) and (not left or OFFICE_RX.search(x)) for x in parts)


def _insider_role(role):
    """z275: an officer or a director - not a holder that is only a '10% owner' (a fund, a parent company), and z401 not one
    whose role says it is over."""
    return _office_now(role)


def gone(doc, today):
    """z401 (SR-254): who left, by the company's own filings -> {name key: (day, where it says so, filing, as what)}.
    BlackBerry's V. Prem Watsa resigned from the board on 2024-02-15 (8-K 5.02) and still files a 13D: his 4.50 % read as
    held by its officers and directors. Two ways to know, both need every office on record to be over:
      - an 8-K 5.02 that says the person resigned, was removed or wasn't put up again, on a day that has come. A successor's
        name alone is no proof (endInferred), nor is an officer's exit whose sentence keeps them on the board or in another office;
      - a Form 144 that calls the seller a former director / officer, with nothing newer that gives them an office.
    A Form 4 filed as an officer or director more than 30 days after the day says they are back (or never left): not gone."""
    out, t_iso = {}, today.isoformat()
    for p in ((doc.get("leadership") or {}).get("people") or {}).values():
        roles = [r for r in p.get("roles") or [] if r.get("kind") in ("officer", "director")]
        ended = [r for r in roles if r.get("status") == "former" and not r.get("endInferred") and r.get("end") and r["end"] <= t_iso]
        said = [r for r in roles if r.get("status") != "former" and LEFT_RX.search(str(r.get("title") or "")) and not _office_now(r.get("title"))]
        live = [r for r in roles if r.get("status") != "former" and _office_now(r.get("title"))]
        nk, hit = _name_key(p.get("name")), None
        if not nk or any(r.get("status") == "former" and (r.get("end") or t_iso) > t_iso for r in roles):
            continue                                             # leaves on a day still to come
        if ended and not live:
            last = max(ended, key=lambda r: r["end"])
            accs = {r.get(k) for r in ended for k in ("acc", "endAcc")} - {None}
            stays = not any(r["title"] in ("Director", "Chair") for r in ended) and any(
                STAYS_RX.search(str(k.get("sentence") or "")) for k in doc.get("k502") or []
                if k.get("acc") in accs and _name_key(k.get("name")) == nk)
            if not stays:
                hit = (last["end"], "8-K", last.get("endAcc") or last.get("acc"), last.get("title"))
        elif said:
            day = max(str(r.get("asOf") or "") for r in said)
            if day and not any(r.get("source") != "Form 144" and str(r.get("start") or r.get("asOf") or "") > day for r in live):
                hit = (day, "Form 144", None, None)
        if not hit:
            continue
        back = (_d(hit[0]) + timedelta(days=30)).isoformat() if _d(hit[0]) else t_iso
        if any(str(t.get("date") or "") > back and _insider_role(t.get("role")) and _name_key(t.get("owner")) == nk
               for t in doc.get("insiderTx") or []):
            continue
        out.update({k: hit for k in _keys(p)})
    return out


def _keys(p):
    """z401: a person's name key, and those of the other spellings merged into them (z394's 'aka', two words or more)."""
    return {k for k in [_name_key(p.get("name"))] + [_name_key(n) for n in p.get("aka") or [] if "-" in str(_name_key(n) or "")] if k}


def no_office(doc):
    """z401: name keys of people on file whose every title is a holder's or a relative's word, never an office: a Form 144 whose
    seller is a 'Stakeholder' (EVC's Alexandra Seros, 8.95 %) or a '10% Stockholder' (DFH's Lovett) counted as an officer."""
    out, f4 = set(), {_name_key(v.get("name")) for v in (doc.get("f4People") or {}).values() if isinstance(v, dict) and _insider_role(v.get("role"))}
    f4 |= {_name_key(t.get("owner")) for t in doc.get("insiderTx") or [] if _insider_role(t.get("role"))}
    for p in ((doc.get("leadership") or {}).get("people") or {}).values():
        roles = [r for r in p.get("roles") or [] if r.get("title")]
        if roles and not any(_office_now(r["title"]) for r in roles) and not _keys(p) & f4:
            out |= _keys(p)
    return out


def _mgmt_names(doc):
    """z275: name keys of the company's officers and directors on file - the leadership record, the Form 4 people and
    the Form 4 lines themselves (a role other than '10% owner'). z401: ownership() takes out who left and who never held an office."""
    out = set()
    for p in ((doc.get("leadership") or {}).get("people") or {}).values():
        if any(r.get("kind") in ("officer", "director") for r in (p.get("roles") or [])):
            out.add(_name_key(p.get("name")))
            out |= {_name_key(n) for n in p.get("aka") or [] if len(str(_name_key(n) or "").split("-")) > 1}     # z394: + the spellings Review
            #                                merged into one person (PL's 13G says 'William Marshall', the Form 4 'William Spencer Marshall')
    for v in (doc.get("f4People") or {}).values():
        if isinstance(v, dict) and _insider_role(v.get("role")):
            out.add(_name_key(v.get("name")))
    for t in doc.get("insiderTx") or []:
        if _insider_role(t.get("role")):
            out.add(_name_key(t.get("owner")))
    out.discard(None)
    return out


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def stake_of(shares, filed_pct, shares_out):
    """z370: one 13D / 13G stake -> (% or None, 'shares' | 'filing' | None), never over 100 %.
    Shares over our share count, unless the two count different things: Televisa's filings count its Series A, B, D and L
    shares (79.0 bn), our count its ADSs (523 M), so 22.3 % read as 15,099.6 %. Then the % the filing itself states is the
    stake. A filing's % that is far ABOVE ours is of one class of shares (LEVI's Class A), so ours stays - the part of the
    whole company. Neither usable: not known."""
    n, filed = _num(shares), _num(filed_pct)
    filed = filed if filed is not None and 0 < filed <= 100 else None
    calc = 100 * n / shares_out if n is not None and n >= 0 and shares_out and shares_out > 0 else None
    if calc is not None and calc <= 100 and (filed is None or calc <= UNIT_GAP * filed):
        return calc, "shares"
    if filed is not None:
        return filed, "filing"
    return None, None


def units_differ(doc, shares_out, day):
    """z370: do the company's filings count its shares in other units than our count, around this day? A Form 4 states no %,
    so its holding is checked against the two 13D / 13G filings nearest in time that do: both must say so (a reverse split
    changes the units from one filing to the next: NRDY's 18.6 on 06-11, 1.1 on 08-19)."""
    d0, near = _d(day), []
    for f in doc.get("s13") or []:
        n, p, d = (_num(f.get("shares")), _num(f.get("pct")), _d(f.get("event"))) if isinstance(f, dict) else (None, None, None)
        if d0 and d and n and p and 1 <= p <= 100 and abs((d - d0).days) <= UNIT_DAYS:
            near.append((abs((d - d0).days), 100 * n / shares_out / p))
    near = [r for _g, r in sorted(near)[:2]]
    return bool(near) and min(near) >= UNIT_GAP_F4


def ownership(doc, shares_out, today, decided=None):
    """z275 (#20 v2, 'ownership held'): what officers and directors still own, two sources per person:
      - Form 4: the newest non-derivative line with a post-transaction holding ('after'), direct and indirect counted
        separately (a trust, a spouse, an LLC);
      - Schedule 13D / 13G: the newest filing by a person whose name is one of the company's officers / directors on file
        (a founder who rarely trades: TSLA's Elon R. Musk, DELL's Michael S. Dell) - the larger of the two counts.
    Each at most OWN_MAX_AGE_DAYS old; summed over people, divided by the SEC share count. Individuals with a 13D / 13G
    stake who can't be matched to management are listed ('individuals'), never scored - a family heir or an activist is
    not management. z276: decided = {name key: 'yes' | 'no' | 'dismissed'} from Review - a 'yes' is management (the stake
    counts), any answer takes the person off the list of questions ('individuals' keeps only the undecided).
    z370: a stake's % is stake_of()'s (the filing's own where the units differ), a Form 4 holding whose units differ
    (units_differ) or that alone is over 100 % isn't turned into a % at all ('unknown' names them), and people whose stakes
    add up to over 100 % report the same shares (a family's trust): only the largest is counted ('joint').
    z401: someone who left (gone()) isn't counted and isn't asked about: 'left' names them, with the stake and the day. Review's
    'yes' wins over the record.
    -> {'pct', 'shares', 'holders': [{name, role, shares, pct, basis, date, acc, src}], 'asOf', 'individuals', 'unknown'?,
    'joint'?, 'left'?} or None (no share count, nothing held)."""
    if not shares_out or shares_out <= 0:
        return None
    decided = decided or {}
    out_of_it = {k: v for k, v in gone(doc, today).items() if decided.get(k) != "yes"}
    was = {}                                                    # z401: name key -> the stake that no longer counts
    cut = (today - timedelta(days=OWN_MAX_AGE_DAYS)).isoformat()
    t_iso = today.isoformat()
    latest = {}
    for t in doc.get("insiderTx") or []:
        if t.get("deriv") or t.get("after") is None or not t.get("date") or not (cut <= t["date"] <= t_iso):
            continue
        if not _insider_role(t.get("role")) or not _person(t.get("owner")):
            continue
        who = t.get("ownerCik") or _name_key(t.get("owner"))
        if not who or _name_key(t.get("owner")) in out_of_it:
            continue
        k = (who, bool(t.get("indirect")))
        if k not in latest or t["date"] >= latest[k]["date"]:
            latest[k] = t
    per, alias = {}, {}
    for (who, _ind), t in latest.items():
        n = _num(t["after"])
        if n is None or n <= 0:
            continue
        e = per.setdefault(who, {"name": _shown(doc, t.get("owner")), "role": t.get("role"), "shares": 0.0, "date": t["date"], "acc": t.get("acc"),
                                 "src": "Form 4", "basis": "shares"})
        e["shares"] += n
        if t["date"] > e["date"]:
            e.update(date=t["date"], acc=t.get("acc"), role=t.get("role") or e["role"])
        nk = _name_key(t.get("owner"))
        if nk:
            alias[nk] = who
    gap = {}                                                    # z370: one answer per day, not one per person
    for e in per.values():
        pct = 100 * e["shares"] / shares_out
        if pct >= 0.05 and e["date"] not in gap:                # a holding too small to matter needs no check
            gap[e["date"]] = units_differ(doc, shares_out, e["date"])
        e["pct"] = None if pct > 100 or (pct >= 0.05 and gap[e["date"]]) else pct
    mgmt, newest, individuals = (_mgmt_names(doc) - set(out_of_it) - no_office(doc)) | {k for k, a in decided.items() if a == "yes"}, {}, {}
    for f in doc.get("s13") or []:                              # z275: 13D / 13G stakes of management
        if not isinstance(f, dict) or f.get("kind") not in ("13D", "13G") or not f.get("event"):
            continue
        if not (cut <= str(f["event"])[:10] <= t_iso):
            continue
        n = _num(f.get("shares") or 0)
        nk = _name_key(f.get("name"))
        k = f.get("cik") or f.get("filerCik") or nk
        if not k or n is None or n < 0:
            continue
        pct, basis = stake_of(n, f.get("pct"), shares_out) if n > 0 else (0.0, "shares")
        if nk in out_of_it and _person(f.get("name")):
            if nk not in was or str(f["event"]) >= was[nk]["event"]:
                day, how, acc, title = out_of_it[nk]
                was[nk] = {"name": sm.display_name(f.get("name")), "pct": None if pct is None else round(pct, 3), "event": str(f["event"])[:10],
                           "src": f"{f.get('kind')} {str(f['event'])[:10]}", "day": day, "how": how, "acc": acc or f.get("acc"), "title": title}
        elif nk in mgmt and _person(f.get("name")) and f.get("type") in (None, "", "IN"):
            if k not in newest or str(f["event"]) >= str(newest[k]["event"]):
                newest[k] = dict(f, _nk=nk, _n=n, _pct=pct, _basis=basis)
        elif f.get("type") == "IN" and n > 0 and _person(f.get("name")) and nk and nk not in decided:
            if k not in individuals or str(f["event"]) >= individuals[k]["date"]:
                individuals[k] = {"name": _shown(doc, f.get("name")), "asFiled": f.get("name"), "key": nk, "pct": None if pct is None else round(pct, 3),
                                  "date": str(f["event"])[:10], "kind": f.get("kind"), "acc": f.get("acc"),
                                  "basis": basis, "filed": f.get("pct"), "shares": round(n), "count": round(shares_out),
                                  "cls": re.sub(r"\s+", " ", str(f.get("cls") or "")).strip()[:80] or None}
    twin = {}
    for k, f in newest.items():
        who = k if k in per else alias.get(f["_nk"], k)
        gen = re.search(r"\b(jr|sr|ii|iii|iv)\b", str(f.get("name") or "").lower())
        who = twin.setdefault((f["_nk"], gen and gen.group(1)), who)      # z370: one name under two filer numbers (JBS's Batista,
        #                                                                  SB's Hajioannou) is one person; CVNA's Garcia II and III are not
        lab = f"{f.get('kind')} {str(f['event'])[:10]}"
        if who in per:
            if f["_pct"] is not None and f["_pct"] > (per[who]["pct"] or 0):
                per[who].update(shares=f["_n"], src=lab, acc=f.get("acc"), pct=f["_pct"], basis=f["_basis"])
        elif f["_n"] > 0:
            per[who] = {"name": _shown(doc, f.get("name")), "role": "5 %+ holder on file", "shares": f["_n"], "date": str(f["event"])[:10],
                        "acc": f.get("acc"), "src": lab, "pct": f["_pct"], "basis": f["_basis"]}
    asked = sorted(individuals.values(), key=lambda x: (x["pct"] is not None, -(x["pct"] or 0)))[:5]
    unknown = sorted(e["name"] or "" for e in per.values() if e["pct"] is None)
    holders = sorted((e for e in per.values() if e["pct"] is not None), key=lambda e: -e["pct"])
    more = {"unknown": unknown} if unknown else {}
    if was:
        more["left"] = sorted(({k: v for k, v in x.items() if k != "event"} for x in was.values() if x["pct"] != 0), key=lambda x: -(x["pct"] or 0))
        if not more["left"]:
            del more["left"]
    if not holders:
        return dict({"pct": 0.0, "shares": 0, "holders": [], "asOf": None, "individuals": asked}, **more) if asked or "left" in more else None
    total = sum(e["pct"] for e in holders)
    if total > 100:
        total, more["joint"] = holders[0]["pct"], len(holders)
    for e in holders:
        e["pct"] = round(e["pct"], 3)
        e["shares"] = round(e["shares"])
    counted = holders[:1] if "joint" in more else holders
    return dict({"pct": round(total, 3), "shares": sum(e["shares"] for e in counted), "holders": holders,
                 "asOf": max(e["date"] for e in counted), "individuals": asked}, **more)


def score_company(doc, today=None, shares_out=None, decided=None):
    """-> {score, label, base, points, reasons[], evidence{}, window{}} or {score: None, label: 'not scored', why}.
    z275: shares_out (the SEC share count) adds the ownership-held reason; without it the score is as before."""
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
    conduct_accs, bad_days = set(), []        # z277: filings already counted as conduct; days of conduct / a restatement
    k502 = [c for c in (doc.get("k502") or []) if (c.get("effective") or c.get("filed") or "") >= c24]
    ceo_out, left = [], {}
    for c in sorted(k502, key=lambda x: x.get("effective") or x.get("filed") or ""):
        n_evidence += 1
        tl, from_f4 = _titles_502(c, doc)
        act = c.get("action")
        if act in ("resigned", "terminated", "not standing"):      # z348: an interim CEO making way for the permanent one is no departure
            tl = [x for x in tl if not str(x).startswith(("Interim", "Acting"))]
        ts = _title_set(tl)
        when = c.get("effective") or c.get("filed")
        who = f"{c.get('name')} ({', '.join(tl) or 'officer'}{' on their Form 4' if from_f4 else ''})"
        # z348: one departure told in two filings is one departure (Ameresco's CFO: the notice of 08-19 and the 09-10 filing on
        # his successor, both 'effective 09-25', took 12 points)
        role0, who_k, d_k = next((x for x in ("CEO", "CFO", "Chair") if x in ts), None), _name_key(c.get("name")), _d(when)
        told = act in ("resigned", "terminated", "not standing") and role0 and who_k and d_k
        again = bool(told) and any(abs((d_k - d).days) <= 120 for d in left.get((who_k, role0), ()))
        if told:
            left.setdefault((who_k, role0), []).append(d_k)
        if act in ("resigned", "terminated", "not standing") and not again:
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
                # z348: a successor counts from 90 days before the departure was filed (most are named with it, months ahead of the
                # day) to 60 days after it takes effect; an interim is not the permanent one
                f0 = _d(c.get("filed")) or d0
                lo, hi = (min(d0, f0) - timedelta(days=90), max(d0, f0) + timedelta(days=60)) if d0 else (None, None)
                named = bool(d0) and any(
                    o.get("action") in ("appointed", "elected", "reinstated") and
                    role in _title_set([x for x in o.get("titles") or [] if not str(x).startswith(("Interim", "Acting"))]) and
                    any(x and lo <= x <= hi for x in (_d(o.get("filed")), _d(o.get("effective")))) for o in k502)
                # z348: said only once the filing itself was read by today's 5.02 reader - an older one missed appointments
                read_now = "k502PaySeen" not in doc or ((doc.get("k502Ver") or 1) >= sm.K502_VER and c.get("acc") in doc["k502PaySeen"])
                if not named and read_now and d0 and (today - d0).days > 60:
                    add("turnover", PTS["no_successor"], f"no permanent {role} named within 60 days of {c.get('name')}'s departure (in the 8-Ks read)",
                        when, c.get("acc"), cap="turnover")
        if act in ("appointed", "elected") and c.get("interim"):
            if "CEO" in ts:
                add("turnover", PTS["ceo_interim"], f"interim CEO: {who}", when, c.get("acc"), cap="turnover")
            elif "CFO" in ts:
                add("turnover", PTS["cfo_interim"], f"interim CFO: {who}", when, c.get("acc"), cap="turnover")
        if act == "reinstated":
            add("turnover", PTS["reinstated"], f"reinstated: {who}", when, c.get("acc"), cap="turnover")
        if sm.conduct_hit(c.get("sentence")) and c.get("acc") not in conduct_accs:     # z277: not negated, not a term
            s = re.sub(r"\s+", " ", c.get("sentence") or "").strip()
            conduct_accs.add(c.get("acc"))
            bad_days.append(when)
            add("conduct", PTS["conduct_502"], f"the 8-K cites conduct: \u201c{s[:220]}{'…' if len(s) > 220 else ''}\u201d", when, c.get("acc"), cap="conduct")
    if len(ceo_out) >= 2:
        add("turnover", PTS["ceo_revolving"], f"{len(ceo_out)} CEO departures in 24 months", ceo_out[-1].get("effective") or ceo_out[-1].get("filed"),
            ceo_out[-1].get("acc"), cap="turnover")

    # ---------------------------------------------------------------------- 8-K items (the ~180-day window)
    events = [e for e in (doc.get("events") or []) if (e.get("date") or "") >= c180]
    n502 = 0
    ITEM_PTS = (("4.02", "restatement", "8-K 4.02: non-reliance on previously issued financial statements (a restatement)"),
                ("1.03", "bankruptcy", "8-K 1.03: bankruptcy or receivership"),
                ("3.01", "delisting", "8-K 3.01: a listing rule not met, or a delisting"),
                ("4.01", "auditor", "8-K 4.01: the auditor changed"),
                ("5.05", "ethics_waiver", "8-K 5.05: the code of ethics was amended or waived"))
    for e in events:
        n_evidence += 1
        if "5.02" in (e.get("items") or []):
            n502 += 1
    def takeover(e):                                       # z277: 3.01 filed with 2.01 / 5.01 - the acquisition closed
        return bool({"2.01", "5.01"} & set(e.get("items") or []))

    def listing(e):                                        # z348: what the 3.01 says (fetch_sec.read_listing_notices), None: not read
        return (e.get("listing") or {}).get("kind")
    for item, key, text in ITEM_PTS:                       # each kind once: the newest filing, with the count
        hits = sorted((e for e in events if item in (e.get("items") or []) and not (item == "3.01" and (takeover(e) or listing(e) != "missed"))),
                      key=lambda e: e.get("date") or "")
        if key == "restatement":
            bad_days += [e.get("date") for e in hits]
        if hits:
            e = hits[-1]
            said = f": \u201c{e['listing']['text'][:220]}\u201d" if item == "3.01" and (e.get("listing") or {}).get("text") else ""
            add("conduct", PTS[key], text + (f" ({len(hits)} filings in 180 days)" if len(hits) > 1 else "") + said, e.get("date"),
                e.get("acc"), e.get("doc"), cap="conduct")
    notes = {"moves": "the company moves its listing{to} - its own choice", "cured": "back in compliance with a listing rule",
             "redeemed": "a class of its securities leaves the exchange (redeemed or matured)", "merger": "the listing ends with a completed deal"}
    lk = sorted((e for e in events if "3.01" in (e.get("items") or []) and not takeover(e) and listing(e) != "missed"), key=lambda e: e.get("date") or "")
    if lk:                                                 # z348: Hilton, GM and Kraft Heinz changing exchange lost 6 points as 'a failure to meet a listing rule'
        e = lk[-1]
        what = notes.get(listing(e), "a notice on its listing - what it says wasn't read").format(to=f" to {e['listing']['to']}" if (e.get("listing") or {}).get("to") else "")
        add("listing", 0, f"8-K 3.01: {what} - not scored", e.get("date"), e.get("acc"), e.get("doc"))
    tk = sorted((e for e in events if "3.01" in (e.get("items") or []) and takeover(e)), key=lambda e: e.get("date") or "")
    if tk:
        e = tk[-1]
        add("listing", 0, "8-K 3.01 with 2.01 / 5.01: the listing ends with a completed acquisition (a change of control) - "
            "not a failure to meet a listing rule, not scored", e.get("date"), e.get("acc"), e.get("doc"))
    if not read502 and n502 >= 4:
        last = max((e for e in events if "5.02" in (e.get("items") or [])), key=lambda e: e.get("date") or "")
        add("turnover", PTS["f502_many"], f"{n502} Item 5.02 filings (officer / director changes or pay) in 180 days - not read line by line yet",
            last.get("date"), last.get("acc"), last.get("doc"), cap="turnover")

    # ---------------------------------------------------------------------- pay + accountability (8-K 5.02 text, z277)
    def p_day(p):
        return p.get("eventDate") or p.get("filed")

    def quote(p, n=200):
        x = re.sub(r"\s+", " ", p.get("sentence") or "").strip()
        return f"\u201c{x[:n]}{'…' if len(x) > n else ''}\u201d"
    pay = [p for p in (doc.get("k502Pay") or []) if (p_day(p) or "") >= c24 and sm.pay_entry_ok(p)]   # z280: older reads checked again
    pay_seen = doc.get("k502PaySeen") or {}
    pay_have = {p.get("acc") for p in doc.get("k502Pay") or []}
    for r in doc.get("k502Review") or []:              # a 5.02 not re-read for pay yet: its excerpt, read the same way
        if r.get("acc") in pay_seen or r.get("acc") in pay_have or (r.get("eventDate") or r.get("filed") or "") < c24:
            continue
        pay += [dict(x, acc=r.get("acc"), filed=r.get("filed"), eventDate=r.get("eventDate"))
                for x in sm.pay_502(r.get("excerpt") or "", item=False)]
    pay.sort(key=lambda p: (p_day(p) or "", p.get("acc") or ""))
    n_evidence += len({p.get("acc") for p in pay} - {c.get("acc") for c in k502})     # the 5.02s that changed no one
    for p in pay:                                      # the conduct a 5.02's text gives (a 5.02(e) changes no one)
        if p.get("kind") == "conduct" and p.get("acc") not in conduct_accs:
            conduct_accs.add(p.get("acc"))
            bad_days.append(p_day(p))
            add("conduct", PTS["conduct_502"], f"the 8-K cites conduct: {quote(p, 220)}", p_day(p), p.get("acc"), cap="conduct")

    def after_bad(day):                                # conduct / a restatement on file 0-24 months before (or 30 days after)
        d0 = _d(day)
        return bool(d0) and any(_d(b) and -30 <= (d0 - _d(b)).days <= 730 for b in bad_days if b)
    ACT = {"clawback": "pay clawed back", "pay_cut": "the board cut the officer's pay", "forfeit_voluntary": "the officer gave pay up"}
    acts = sorted((p for p in pay if p.get("kind") in ACT and after_bad(p_day(p))),
                  key=lambda p: (list(ACT).index(p["kind"]), p_day(p) or ""))
    if acts:
        p = acts[0]
        add("accountability", PTS["accountability"], f"{ACT[p['kind']]} after the conduct / restatement on file (8-K 5.02): {quote(p)}",
            p_day(p), p.get("acc"), cap="accountability")
    for p in [p for p in pay if p.get("kind") == "clawback" and not after_bad(p_day(p))][-1:]:
        add("pay", 0, f"pay clawed back (8-K 5.02): {quote(p)} - shown, not scored: no conduct or restatement on file to weigh it against",
            p_day(p), p.get("acc"))
    for p in [p for p in pay if p.get("kind") == "forfeit" and after_bad(p_day(p))][-1:]:
        add("pay", 0, f"awards forfeited (8-K 5.02): {quote(p)} - shown beside the conduct on file, not scored "
            "(forfeiting unvested awards on leaving is the plans' own rule)", p_day(p), p.get("acc"))
    for p in pay:
        if p.get("kind") == "clawback_waived":
            add("pay", PTS["clawback_waived"], f"the board chose not to recover pay (8-K 5.02): {quote(p)}", p_day(p), p.get("acc"), cap="pay")
        elif p.get("kind") == "forfeit_waived" and after_bad(p_day(p)):
            add("pay", PTS["forfeit_waived"], f"a forfeiture waived after the conduct / restatement on file (8-K 5.02): {quote(p)}",
                p_day(p), p.get("acc"), cap="pay")
    # retention money after turmoil: a retention / stay / special award within 180 days after a CEO / CFO departure
    outs = ceo_out + [c for c in k502 if "CFO" in _title_set(_titles_502(c, doc)[0]) and c.get("action") in ("resigned", "terminated")]
    for p in pay:
        if p.get("kind") != "retention":
            continue
        d0 = _d(p_day(p))
        hit = [c for c in outs if d0 and _d(c.get("effective") or c.get("filed")) and
               0 <= (d0 - _d(c.get("effective") or c.get("filed"))).days <= 180]
        if hit:
            c = hit[-1]
            add("pay", PTS["retention_after_turmoil"], f"retention money within 180 days of {c.get('name')}'s departure "
                f"({', '.join(c.get('titles') or []) or 'officer'}, {c.get('effective') or c.get('filed')}) (8-K 5.02): {quote(p, 160)}",
                p_day(p), p.get("acc"), cap="pay")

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
                + ", ".join(_shown(doc, w) for w in who[:4]) + ("…" if len(who) > 4 else "")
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
                add("insiders", PTS["sale_after_plan"], f"{_shown(doc, p.get('name'))} sold {int((_d(first['date']) - a0).days)} days after adopting a Rule 10b5-1 plan "
                    f"({p['adopted']}; officers' cooling-off is 90 days)", first["date"], first.get("acc"), cap="sale_after_plan")
        n_evidence += len(f144)
    buys = [t for t in tx if t.get("code") == "P" and _is_officer_role(t.get("role"))]
    buyers = sorted({t.get("owner") for t in buys if t.get("owner")})
    for b in buyers:
        last = max((t for t in buys if t.get("owner") == b), key=lambda t: t["date"])
        val = sum((t.get("shares") or 0) * (t.get("price") or 0) for t in buys if t.get("owner") == b)
        add("insiders", PTS["buyer"], f"open-market buy by {_shown(doc, b)} ({last.get('role') or 'insider'}, ${val:,.0f})", last["date"], last.get("acc"), cap="buyer")
    if any(_ceo_cfo(t.get("role"), doc, t.get("owner")) for t in buys):
        t = max((t for t in buys if _ceo_cfo(t.get("role"), doc, t.get("owner"))), key=lambda t: t["date"])
        add("insiders", PTS["ceo_cfo_buy"], f"the CEO / CFO bought shares in the open market ({_shown(doc, t.get('owner'))})", t["date"], t.get("acc"))

    # ---------------------------------------------------------------------- z275: ownership held (Form 4 holdings)
    own = ownership(doc, shares_out, today, decided)
    if own and own["pct"] >= 100 * OWN_SOME:
        counted = own["holders"][:1] if own.get("joint") else own["holders"]
        top = "; ".join(f"{h['name']} ({h.get('role') or 'insider'}; {h.get('src') or 'Form 4'}) {h['pct']:.2f}%" for h in counted[:3])
        more = len(counted) - 3
        filed = [h for h in counted if h.get("basis") == "filing"]            # z370: their share count and ours don't fit
        said = (f" - the % is the filing's own for {'these stakes' if len(filed) > 1 else 'this stake' if len(counted) == 1 else filed[0]['name']}, "
                "whose share count doesn't fit ours (another kind of share, a split, or a later count)" if filed else "")
        if own.get("joint"):
            said += f" - {own['joint']} people's stakes add up to over 100%, so they report some of the same shares: only the largest counts"
        strong = own["pct"] >= 100 * OWN_STRONG
        add("ownership", PTS["owners_strong" if strong else "owners_some"],
            f"officers and directors hold at least {own['pct']:.2f}% of the shares ("
            + ("" if filed else f"{own['shares']:,} of {round(shares_out):,}; ")
            + f"each one's newest Form 4 holding, direct and indirect, or 13D / 13G stake): {top}" + (f" and {more} more" if more > 0 else "") + said,
            own["asOf"], own["holders"][0].get("acc"), cap="ownership")
    for x in (own or {}).get("left") or []:                                       # z401: shown, never scored
        what = f"{x['pct']:.2f}% stake" if x.get("pct") is not None else "stake"
        add("ownership", 0, f"{x['name']}'s {what} ({x['src']}) isn't counted as held by officers and directors: "
            + (f"left {'as ' + x['title'] if x.get('title') else 'the company'} on {x['day']} (8-K 5.02)" if x["how"] == "8-K"
               else f"a Form 144 of {x['day']} calls the seller a former officer or director"),
            x["day"], x.get("acc"))

    # ---------------------------------------------------------------------- z285: the board (the newest DEF 14A)
    px = doc.get("proxy") or {}
    bd = px.get("board") or {}
    board_read = None
    if bd and (px.get("filed") or "") >= (today - timedelta(days=PROXY_DAYS)).isoformat():
        n_evidence += 1
        fd, pacc, pdoc = px.get("filed"), px.get("acc"), px.get("doc")
        board_read = {"filed": fd, "acc": pacc, "read": bool(bd.get("read"))}

        def q(s, n=240):
            s = str(s or "").strip()
            return "\u201c" + (s[:n] + "…" if len(s) > n else s) + "\u201d"
        ctl = bd.get("controlled")
        if ctl:
            add("board", PTS["controlled"], f"a controlled company (proxy {fd}): {q(bd.get('controlledText'))}", fd, pacc, pdoc, cap="board")
        old_reader = ((px.get("ver") or bd.get("ver") or 0) < sm.PROXY_VER)            # z292
        if old_reader:
            add("board", 0, f"the proxy ({fd}) is being read again by the z292 board reader - its independence count, Chair / CEO and lead "
                f"director wait for it{' (the controlled-company finding above stands)' if ctl else ''}", fd, pacc, pdoc)
            bd = {"read": True}                               # nothing more from the older read
        ind = bd.get("independent") or {}
        sh = ind.get("share")
        if ind:
            what = (f"{ind['n']} of {ind['of']} directors independent" if ind.get("n") is not None and ind.get("of")
                    else f"{ind['pct']}% of directors independent" if ind.get("pct")
                    else f"all directors but {ind['allBut']} independent" if ind.get("allBut")
                    else f"{ind['n']} directors named independent (the board's size not stated beside it)" if ind.get("n")
                    else "all directors independent")
            if ctl:
                add("board", 0, f"{what} (proxy {fd}) - shown, not scored again: the exchange exempts a controlled company "
                    f"from the majority rule: {q(ind.get('text'))}", fd, pacc, pdoc)
            elif sh is not None and sh < 0.5:
                add("board", PTS["indep_under_half"], f"{what} - under half (proxy {fd}): {q(ind.get('text'))}", fd, pacc, pdoc, cap="board")
            elif sh is not None and sh < 2 / 3 - 1e-9:
                add("board", PTS["indep_under_two_thirds"], f"{what} - under two thirds (proxy {fd}): {q(ind.get('text'))}", fd, pacc, pdoc, cap="board")
            else:
                add("board", 0, f"{what} (proxy {fd}){'' if sh is not None or ind.get('allBut') == 1 else ' - the share not read, not scored'}: "
                    f"{q(ind.get('text'))}", fd, pacc, pdoc)
        ch, ld = bd.get("chair"), bd.get("lead")
        lead_txt = {"yes": "a lead independent director", "no": "no lead independent director (the proxy says so)",
                    None: "no lead independent director in the proxy"}[ld]
        if ch in ("combined", "executive") and ld != "yes" and (bd.get("chars") or 0) >= 20000:
            who = "the CEO is also Chair" if ch == "combined" else "an executive chairs the board"
            add("board", PTS["no_independent_leader"], f"{who}, and {lead_txt} (proxy {fd}): {q(bd.get('chairText'))}"
                + (f" / {q(bd.get('leadText'), 160)}" if ld == "no" else ""), fd, pacc, pdoc, cap="board")
        elif ch:
            txt = {"combined": f"the CEO is also Chair, with {lead_txt}", "executive": f"an executive chairs the board, with {lead_txt}",
                   "independent": "an independent Chair", "separate": "the Chair and CEO roles are separate",
                   "mixed": "the Chair / CEO structure reads both combined and separate (a transition?) - not scored"}[ch]
            add("board", 0, f"{txt} (proxy {fd}): {q(bd.get('chairText'))}", fd, pacc, pdoc)
        elif ld == "yes":
            add("board", 0, f"a lead independent director (proxy {fd}): {q(bd.get('leadText'))}", fd, pacc, pdoc)
        if not bd.get("read"):
            add("board", 0, f"the proxy ({fd}) was read; its board wording wasn't recognised - not scored", fd, pacc, pdoc)
    elif px.get("err") and (px.get("filed") or "") >= (today - timedelta(days=PROXY_DAYS)).isoformat():
        board_read = {"filed": px.get("filed"), "acc": px.get("acc"), "read": False, "err": px.get("err")}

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
              "proxy": board_read,                                                                    # z285
              "plans": len((doc.get("periodic") or {}).get("plans") or []), "from": c180 if not read502 else c24, "to": t_iso}
    if not read502 and len(tx) + len(doc.get("form144") or []) < 5:
        return {"score": None, "label": "not scored", "why": "too few filings read yet (no 8-K 5.02 read line by line, fewer than 5 Form 4 trades / Form 144 notices)",
                "window": window, "reasons": [r for r in reasons if r["pts"]]}
    pts = sum(r["pts"] for r in reasons)
    score = int(round(max(0, min(100, BASE + pts))))
    reasons.sort(key=lambda r: (-abs(r["pts"]), r.get("date") or ""), reverse=False)
    return {"score": score, "label": label_of(score), "base": BASE, "points": pts, "reasons": reasons, "evidence": n_evidence,
            "window": window, "tenure": tenure,
            "ownership": ({k: own[k] for k in ("pct", "shares", "asOf", "individuals")} | {"holders": len(own["holders"])}) if own else None}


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


def share_counts(path=None):
    """z275: {ticker: shares} from data/sec/shares.json ({} when it can't be read - the ownership reason is then left out)."""
    try:
        doc = json.loads(Path(path or SHARES).read_text())
    except Exception:
        return {}
    out = {}
    for t, rec in ((doc or {}).get("tickers") or {}).items():
        try:
            s_ = float((rec or {}).get("s") or 0)
        except (TypeError, ValueError):
            continue
        if s_ > 0:
            out[str(t).upper()] = s_
    return out


def _over(end, today):
    """z370: has a role that ends '2018', '2018-01' or '2018-01-31' ended by today? The end of the year / month counts."""
    e = str(end or "")
    return bool(e) and e + "-12-31"[len(e) - 4:] < today.isoformat() if re.fullmatch(r"\d{4}(-\d\d){0,2}", e) else False


def holder_decisions(path=None, today=None):
    """z276: {ticker: {name key: answer}} from data/sec/holders/decisions.json ({} when there is none yet).
    z370: a yes given with a role that is former, or whose end has passed since, no longer counts."""
    today = today or datetime.now(timezone.utc).date()
    try:
        doc = json.loads(Path(path or HOLDERS / "decisions.json").read_text())
    except Exception:
        return {}

    def ans(v):
        r = (v or {}).get("role") or {}
        a = (v or {}).get("answer")
        return "no" if a == "yes" and (r.get("status") == "former" or _over(r.get("to"), today)) else a
    return {t: {k: ans(v) for k, v in (d or {}).items()} for t, d in ((doc or {}).get("decisions") or {}).items()}


def holder_help(doc, asked):
    """z370: what the records already hold that helps to answer 'what role does this holder have?' ->
    {"officers": [[name, title, source, date]] (who runs the company, by its own filings), "same": the same for people with
    the holder's surname, per name key, "fits": those of them whose whole name fits (z394: likely the same person), "others": [[name, %, 13D | 13G, date, key]] (the other people with a stake)}."""
    rank = ("CEO", "Co-CEO", "Interim CEO", "Chair", "President", "CFO")
    run, kin, fits, unsure = [], {}, {}, (doc.get("names") or {}).get("unsure") or {}
    for p in ((doc.get("leadership") or {}).get("people") or {}).values():
        live = [r for r in p.get("roles") or [] if r.get("status") != "former" and r.get("title")]
        if not live or not p.get("name"):
            continue
        live.sort(key=lambda r: rank.index(r["title"]) if r["title"] in rank else 9)
        row = [p["name"], " / ".join(dict.fromkeys(r["title"] for r in live[:2])), live[0].get("source"), live[0].get("asOf") or live[0].get("start")]
        if live[0]["title"] in rank:
            run.append((rank.index(live[0]["title"]), row))
        last = str(p.get("last") or "").split()[-1:] or [w for w in re.sub(r"[^a-z ]", " ", str(p["name"]).lower()).split() if len(w) > 2 and w not in sm.SUFFIX][-1:]
        for x in asked:
            if last and last[0] in str(x.get("key") or "").split("-"):
                kin.setdefault(x["key"], []).append(row)
                why = sm.same_person_hint(x.get("name"), p["name"], "unsure" if x.get("key") in unsure else None, p.get("order"))
                if why:                                          # z394: 'Daniel Peed' (13G) and 'R. Daniel Peed', director (Form 4)
                    fits.setdefault(x["key"], []).append(row[:4] + [why])
    others = {}
    for f in doc.get("s13") or []:
        nk = _name_key(f.get("name")) if isinstance(f, dict) and f.get("type") == "IN" and _person(f.get("name")) else None
        if nk and _num(f.get("shares")) and str(f.get("event") or "") >= (others.get(nk) or ["", None, None, ""])[3]:
            others[nk] = [_shown(doc, f["name"]), _num(f.get("pct")), f.get("kind"), str(f.get("event"))[:10], nk]
    return {"officers": [r for _k, r in sorted(run, key=lambda x: x[0])[:4]], "same": {k: v[:3] for k, v in kin.items()},
            "fits": {k: v[:2] for k, v in fits.items()}, "unsure": sorted(unsure),
            "others": sorted(others.values(), key=lambda o: -(o[1] or 0))[:6]}


def holder_questions(scores, today=None, helps=None):
    """z276: one Review question per undecided individual 13D / 13G holder at >= OWN_SOME of a company's shares - the
    stake would count as ownership held if they are management. -> the open.json doc.
    z370: + the filing's own % ('filed') and how the stake was read ('basis'; pct None: not known), the company's
    filer number (with acc: the filing's address), the insider stake counted today ('counted') and what the records hold
    that helps to answer (holder_help)."""
    items = {}
    for t, v in sorted(scores.items()):
        own = v.get("ownership") or {}
        h = (helps or {}).get(t) or {}
        for x in own.get("individuals") or []:
            if not x.get("key") or not (x.get("pct") is None or x["pct"] >= 100 * OWN_SOME):
                continue
            it = {"id": f"holder:{t}:{x['key']}", "ticker": t, "name": x.get("name"), "key": x["key"],
                  "pct": x.get("pct"), "date": x.get("date"), "kind": x.get("kind"), "acc": x.get("acc"),
                  "basis": x.get("basis"), "filed": x.get("filed"), "shares": x.get("shares"), "count": x.get("count"), "cls": x.get("cls"),
                  "counted": own.get("pct"), "cik": h.get("cik"),
                  "officers": h.get("officers"), "same": (h.get("same") or {}).get(x["key"]),
                  "fits": (h.get("fits") or {}).get(x["key"]), "order": "unsure" if x["key"] in (h.get("unsure") or []) else None,
                  "asFiled": x.get("asFiled") if x.get("asFiled") != x.get("name") else None,
                  "others": [o[:4] for o in h.get("others") or [] if o[4] != x["key"]][:5]}
            if it["id"] in items and str(items[it["id"]]["date"]) >= str(it["date"]):
                continue                                     # one person under two filer numbers: one question
            items[it["id"]] = {k: v2 for k, v2 in it.items() if v2 not in (None, [], "") or k == "pct"}
    return {"_schema": HOLD_ASK_SCHEMA, "asOf": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": ("Review's question 'does this 5 %+ holder have a role at the company, and what is it?' (z276, z397, management_score.py): an individual's 13D / 13G "
                     "stake that can't be matched to the company's officers / directors on file. An office held now -> the stake counts as "
                     "ownership held; no role, or a former one -> never counted. Answers: data/sec/holders/decisions.json (people_review.py). z370: pct is "
                     "the stake as counted ('basis' shares: over our share count; filing: the filing's own %, where the counts "
                     "don't fit; none: not known), filed the filing's own %."),
            "items": list(items.values())}


def build(today=None, sec_dir=SEC_DIR, shares=None, decisions=None):
    today = today or datetime.now(timezone.utc).date()
    out, helps, n = {}, {}, 0
    counts = share_counts(Path(sec_dir) / "shares.json") if shares is None else shares
    decs = holder_decisions(Path(sec_dir) / "holders" / "decisions.json", today) if decisions is None else decisions
    for f in sorted(Path(sec_dir).glob("*.json")):
        if f.name in NOT_DOCS:
            continue
        try:
            doc = json.loads(f.read_text())
        except Exception:
            continue
        t = doc.get("ticker") or f.stem
        n += 1
        out[t] = score_company(doc, today, counts.get(str(t).upper()), decs.get(t) or decs.get(str(t).upper()))
        asked = (out[t].get("ownership") or {}).get("individuals")
        if asked:
            helps[t] = dict(holder_help(doc, asked), cik=doc.get("cik"))                 # z370: for Review's card, not for the score files
    scored = [v["score"] for v in out.values() if v.get("score") is not None]
    by = {}
    for v in out.values():
        by[v["label"]] = by.get(v["label"], 0) + 1
    return {
        "asOf": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "version": VERSION, "build": "z401",
        "shards": "data/sec/management/<first letter of the ticker, lower case>.json",
        "method": ("60 = nothing adverse on file; points from 8-K 5.02 (turnover, interim, no successor, conduct sentences), "
                   "8-K 4.02 / 4.01 / 5.05 / 3.01 / 1.03, Form 4 (selling clusters, open-market buys, sales within 90 days of a "
                   "10b5-1 adoption), the 5.02's pay sentences (z277: retention money after a CEO / CFO exit, a recovery not made, "
                   "accountability after conduct - a clawback, a pay cut, pay given up), officer tenure, ownership held by officers and directors "
                   "(z275: newest Form 4 holdings ÷ the SEC share count, or the 13D / 13G's own % where its share count doesn't fit ours, >= 1 % +3, >= 5 % +6), the board from the newest proxy (z285: a "
                   "controlled company -3, directors independent under half -4 / under two thirds -2, the CEO also Chair or an executive "
                   "Chair with no lead independent director -2; capped -6); clamped 0-100. Labels: 75+ strong, 60-74 "
                   "steady, 45-59 watch, 30-44 weak, < 30 poor. A summary of disclosed events - not a judgement of people."),
        "points": PTS, "caps": CAPS,
        "counts": {"companies": n, "scored": len(scored), "byLabel": by,
                   "median": statistics.median(scored) if scored else None},
        "scores": out, "helps": helps,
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
    compact = {k: v for k, v in doc.items() if k not in ("scores", "helps")}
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


def write_questions(doc, path=None):
    """z276: data/sec/holders/open.json - rewritten only when the questions changed."""
    p = Path(path or HOLDERS / "open.json")
    q = holder_questions(doc["scores"], helps=doc.get("helps"))
    try:
        old = json.loads(p.read_text())
    except Exception:
        old = None
    if old and old.get("items") == q["items"]:
        return len(q["items"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(q, indent=1, ensure_ascii=False))
    return len(q["items"])


def main():
    doc = build()
    write(doc)
    nq = write_questions(doc)
    print(f"[management] z276: {nq} 'what role does this 5 %+ holder have?' question(s) open -> {(HOLDERS / 'open.json').relative_to(ROOT)}")
    c = doc["counts"]
    print(f"[management] {c['companies']} companies, {c['scored']} scored (median {c['median']}), by label {c['byLabel']} -> {OUT.relative_to(ROOT)}")
    if "--sync" in sys.argv:
        try:
            sync(doc)
        except Exception as e:
            print(f"::warning::management_scores sync failed: {e}")


if __name__ == "__main__":
    main()
