#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/sec_more.py
#  z219 - READ MORE THAN THE 10-K (owner 12-17: "read form 144s, form 4s, 10-Qs … who sold shares … make sure they
#  are in the database for Leadership … 8-Ks should be the main source for changes … Good management should be
#  followed, bad management shown"). Pure readers + the leadership timeline; pipeline/fetch_sec.py fetches and calls
#  them, pipeline/sec_leadership_sync.py puts the result in Supabase.
#
#    Form 144  - notice of a PLANNED sale by an insider (filed the day of / before the sale): seller, relationship,
#                broker, shares, market value, date, how the shares were acquired, the seller's sales in the past 3
#                months, the Rule 10b5-1 plan's adoption date. parse_form144()
#    Form 4    - the trade itself (z158 read it; z219 adds the owner's CIK, the shares held after, the 10b5-1 box,
#                derivative rows - option exercises, RSU settlements). parse_form4 in fetch_sec.py
#    8-K 5.02  - THE source for leadership changes: who left, who was appointed / elected / reinstated, as what,
#                effective when, interim or not. item502_text() + parse_502() - regular 8-K wording, sentence by
#                sentence; a 5.02 with nothing recognised is kept for review (never guessed)
#    10-Q/10-K - the filing's own XBRL instance (<doc>_htm.xml): the quarter's headline, revenue by segment /
#                product / region (the dimensions the company-facts API drops), customer concentration, buybacks
#                and the authorisation left, dividends, the officers' and directors' 10b5-1 plans (Item 5, tagged
#                since 2023), and the subsequent-events / legal notes as short excerpts. parse_instance()
#    Leadership - one timeline per company from the 8-Ks (primary), Form 4 titles, Form 144 relationships and
#                the 10-Q's plan table: leadership_timeline(); a person is the same person across forms by the
#                name key (Form 4 'Kress Colette' = 8-K 'Colette M. Kress' = colette-kress) and the CIK where a
#                form gives one.
# ============================================================
import html as _html
import json
import re
import xml.etree.ElementTree as ET
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import person_names  # noqa: E402 - z394: which word is the last name

# --------------------------------------------------------------------------------------------------- small helpers
def _ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _kids(el, name):
    return [c for c in el if _ln(c.tag) == name]


def _find(el, *path):
    """First descendant following local names (namespaces ignored)."""
    cur = [el]
    for p in path:
        nxt = []
        for c in cur:
            nxt += [d for d in c.iter() if _ln(d.tag) == p and d is not c]
        if not nxt:
            return None
        cur = nxt[:1]
    return cur[0]


def _all(el, name):
    return [d for d in el.iter() if _ln(d.tag) == name]


def _txt(el, *path):
    e = _find(el, *path) if path else el
    return (e.text or "").strip() if e is not None and e.text else ""


def _num(v):
    try:
        x = float(str(v).replace(",", "").replace("$", "").strip())
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _mdy(v):
    """'12/14/2026' or '2026-12-14' -> ISO, else None."""
    v = (v or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", v)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", v)
    return m.group(0) if m else None


MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def _long_date(s):
    """'November 11, 2026' -> '2026-11-11'."""
    m = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})", s or "", re.I)
    if not m:
        return None
    try:
        return date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2))).isoformat()
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------- people + titles
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "md", "phd", "cpa", "esq", "ttee", "trustee", "mr", "ms", "mrs", "dr"}


def name_key(name):
    """The same person across forms: lower-case word tokens, initials and suffixes dropped, sorted.
    'Kress Colette' / 'Colette M. Kress' -> 'colette-kress'; 'Huang Jen Hsun' / 'Jen-Hsun Huang' -> 'hsun-huang-jen'."""
    t = re.sub(r"[^a-z\s\-']", " ", str(name or "").lower()).replace("-", " ").replace("'", "")
    toks = [w for w in t.split() if len(w) > 1 and w not in SUFFIX]
    return "-".join(sorted(set(toks)))


def flip_name(name):
    """Form 4 order 'LAST FIRST M.' -> 'First M. Last' (the 8-K's order); one-word names and entities kept. For a key only:
    z394 shows names through person_names.py, which knows that a Form 144 comes in either order."""
    n = display_name(name)
    toks = n.split()
    if len(toks) < 2 or re.search(r"\b(LLC|L\.?P|Inc|Corp|Trust|Fund|Partners|Holdings|Ltd|Co)\b\.?", n, re.I):
        return n
    return " ".join(toks[1:] + toks[:1])


def display_name(name):
    """Form 4 / 144 write 'LAST FIRST M.'; 8-Ks write 'First M. Last'. Title-case when all upper."""
    n = re.sub(r"\s+", " ", str(name or "")).strip().strip(",")
    return n.title() if n.isupper() else n


TITLE_MAP = [  # (regex, canonical) - first match wins per fragment
    (r"\bco-?chief executive officer\b|\bco-?ceo\b", "Co-CEO"),
    (r"\bchief executive officer\b|\bceo\b", "CEO"),
    (r"\bchief financial officer\b|\bcfo\b", "CFO"),
    (r"\bchief operating officer\b|\bcoo\b", "COO"),
    (r"\bchief accounting officer\b|\bprincipal accounting officer\b|\bcao\b", "CAO"),
    (r"\bchief technology officer\b|\bcto\b", "CTO"),
    (r"\bchief legal officer\b|\bgeneral counsel\b|\bclo\b", "General Counsel"),
    (r"\bchief commercial officer\b", "Chief Commercial Officer"),
    (r"\bchief compliance officer\b", "Chief Compliance Officer"),
    (r"\bchief (?:information|digital) officer\b|\bcio\b", "CIO"),
    (r"\bchief human resources officer\b|\bchief people officer\b", "CHRO"),
    (r"\bvice[\s-]*chair(?:man|woman|person)?\b|\bv\.?\s*chair(?:man|woman|person)?\b", "Vice Chair"),   # z264: not the Chair
    (r"\b(?:executive\s+)?chair(?:man|woman|person)?(?:\s+of\s+the\s+board)?\b", "Chair"),
    (r"\blead independent director\b", "Lead Independent Director"),
    (r"\bmember of the (?:company's\s+)?boards?\b|\bdirectors?\b|\bboard of directors\b|\bboards?\b|\btrustees?\b", "Director"),   # z348: + a REIT's trustee
    (r"\bpres(?:ident)?\b", "President"),                         # z264: + 'Pres.' (Form 4: 'EVP, Pres. & CEO, BDS')
    (r"\bchief of staff\b|^cos\.?$", "Chief of Staff"),             # z264: 'SVP, COS to the Chairman & CEO' (MSI)
    (r"\btreasurer\b", "Treasurer"),
    (r"\bsecretary\b", "Secretary"),
]
UNIQUE = {"CEO", "CFO", "COO", "CAO", "CTO", "General Counsel", "Chair", "President", "Chief Commercial Officer",
          "Chief Compliance Officer", "CIO", "CHRO", "Treasurer", "Lead Independent Director"}


# z264: A UNIT'S HEAD IS NOT THE COMPANY'S. Form 4 titles name the business unit a CEO / President runs - 'EVP, Pres. &
# CEO, BDS' (Boeing's defense unit), 'Chief Executive Officer, Optum', 'CEO-Americas', 'CEO of Business Group', 'Hilltop
# Securities CEO' - and the parser kept only 'CEO': on 12-22, 62 companies' leadership showed two or more current CEOs
# (BA four), and the management score read a unit head's purchase as 'the CEO / CFO bought shares' and an 8-K naming one
# leaving as a CEO departure. Such a title is now 'CEO, BDS' (not one of UNIQUE: no succession inferred from it, not the
# CEO in the score). Not units: the company itself ('of the Company', 'the Corporation and the Bank', its name, ticker,
# acronym, or a former name with its leading word - 'Tempur Sealy' at Somnigroup; 'Reinsurance' alone at Everest is a
# unit), filing words ('10% owner', '(PAO)'), titles ('GM', 'Co-Founder') and qualifiers ('Designate', 'Contracted').
# Also: a staff role 'to' the CEO ('COS to the Chairman & CEO', 'Exec. Advisor to CEO') is that staff role; 'Vice Chair'
# is not the Chair; 'Pres.' is President; a title runs past 'U.S.' and stops at a second appointee ('... and Sandeep
# Bharathi to President, Data Center Group') and at 'upon'. leadership_timeline names the one director among unit heads
# the CEO when no one holds the plain title ('director, CEO, UHG' - UnitedHealth Group itself).
_UNITABLE = {"CEO", "Co-CEO", "President", "COO", "CFO"}
_SHARE = {"CEO", "Co-CEO", "President", "COO", "Chair"}  # 'President and CEO - PAM': the pair shares the unit; a CFO doesn't
                                                          # ('Co-Chair and COO of Warner Chappell Music': the unit's chair)
_VP = r"vice[\s-]+pres(?:ident)?\b|\b[esa]?vp\b|\bsevp\b|\b[es]\.\s*v\.\s*p\b|\bv\.\s*p\b"
_VP_NOT = r"chief|officer|counsel|\b(?:ceo|cfo|coo|cao|cto|cio|clo|cso|cmo|chro)\b"
_NOT_UNIT = re.compile(r"^(?:\d+\s*%\s*owner|owner|director|officer|other|see remarks|remarks?|peo|pfo|pao|"
                       r"principal (?:executive|financial|accounting) officer|n/?a|none)$", re.I)
_SELF_W = r"(?:company|corporation|registrant|bank|firm|partnership|trust|fund|board(?:\s+of\s+directors)?|issuer|parent|" \
          r"holding\s+company|operating\s+partnership|general\s+partner|gp)"     # an MLP's general partner's officers are its own
_SELF = re.compile(rf"^(?:(?:the|its|our)\s+)?{_SELF_W}(?:\s*(?:,|and|&)\s*(?:(?:the|its|our)\s+)?{_SELF_W})*$", re.I)
_STAFF_TO = re.compile(r"\b(chief of staff|cos|(?:special |executive )?assistant|advis[eo]r|counselor)\s+(?:to|for)\s+"
                       r"(?:the\s+)?(?=chair|ceo|chief|president|pres\b|board|company|founder)\S.*$", re.I)
_TITLE_WORD = re.compile(r"^(?:chief|head|vice|exec(?:utive)?|senior|sr|snr|[esa]?vp|sevp|gm|general\s+manager|treasurer|"
                         r"secretary|controller|contr|director|member|co-?founder|founder|designate|elect|nominee|c[a-z]{1,3}o|"
                         r"pao|peo|pfo|pres(?:ident)?|chair\w*|officer|trustee|advis[eo]r|counsel|in\s+each|respectively|"
                         r"each|both|a|an|as|and|s?md|managing\s+director|senior\s+managing)\b", re.I)
_QUAL = {"group", "global", "corporate", "executive", "exec", "senior", "sr", "snr", "jr", "deputy", "principal", "chief",
         "interim", "acting", "co", "joint", "the", "our", "its", "company", "worldwide", "vice", "and", "former", "founding",
         "founder", "managing", "sole", "president", "pres", "chair", "chairman", "chairwoman", "chairperson", "board", "of",
         "evp", "svp", "sevp", "vp", "avp", "gvp", "v", "p", "e", "s", "contracted", "contract", "designate", "designated",
         "elect", "incoming", "outgoing", "retiring", "emeritus", "honorary", "lead", "non", "independent", "operating",
         "financial", "a", "an", "as", "new", "permanent", "temporary", "named", "officer"}
_CORP_WORDS = {"inc", "incorporated", "corp", "corporation", "co", "company", "companies", "cos", "ltd", "limited", "plc",
               "llc", "lp", "sa", "ag", "nv", "se", "the", "of", "and", "holdings", "holding", "group", "trust", "de", "bank",
               "bancorp", "bancorporation", "bancshares", "bankshares", "financial", "na", "national", "association"}


_LEGAL = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "llc", "lp", "sa", "ag",
          "nv", "se", "de", "the", "of", "and"}


def _core_words(s):
    return {w for w in re.findall(r"[a-z0-9]+", str(s or "").lower().replace("&", " and ")) if w not in _CORP_WORDS}


def _entity(entity):
    """-> ([current names], [former names]) from a name, a list of names, or {"names": [...], "former": [...]}."""
    if isinstance(entity, dict):
        return [n for n in entity.get("names") or [] if n], [n for n in entity.get("former") or [] if n]
    return ([entity] if isinstance(entity, str) and entity else [n for n in (entity or []) if n]), []


def _is_own_name(q, names):
    """z264: q names the company itself - its words are all in one of its names and include that name's first word
    ('Tempur Sealy' at SOMNIGROUP, formerly TEMPUR SEALY INTERNATIONAL); 'Reinsurance' alone does not name EVEREST
    REINSURANCE GROUP (Everest's former name) - it names a unit."""
    cq = _core_words(q)
    for n in names:
        cn = [w for w in re.findall(r"[a-z0-9]+", str(n or "").lower().replace("&", " and ")) if w not in _CORP_WORDS]
        if cq and cn and cq <= set(cn) and cn[0] in cq:
            return True
    return False


def _initials(name):
    """'UnitedHealth Group Inc' -> {'UHGI', 'UHG', 'UH'} - the company's own acronyms ('CEO, UHG' is not a unit)."""
    ws = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", re.sub(r"[^A-Za-z0-9 ]", " ", str(name or "")))
    out = set()
    for drop in (set(), _LEGAL, _LEGAL | {"group", "holdings", "holding"}):
        k = "".join(w[0].upper() for w in ws if w.lower() not in drop)
        if len(k) >= 2:
            out.add(k)
    return out


def _unit_label(q, entity=None, cased=True):
    """z264: the business unit `q` names beside a CEO / President / COO / CFO title, cleaned - or None when it is the
    company itself (or its ticker / former name), a filing word ('10% owner'), another title, a qualifier ('Designate',
    'Contracted') or nothing. `entity`: the company's names; cased: the title had capitals (then a unit starts with one)."""
    q = re.sub(r"\([^)]*\)?", " ", str(q or ""))                  # '(PAO)', '(the "Company")'
    q = re.sub(r"\s+", " ", q).strip()
    q = re.sub(r"^[\s,.\-\u2013\u2014:]+", "", q)
    if re.match(r"^(?:&|and\b)", q, re.I):
        return None                                               # '& Co-RMD': another title, not a unit
    q = re.sub(r"^(?:gm|general\s+manager)\b\s*(?:,|&|and|of|-)?\s*", "", q, flags=re.I)   # 'Pres GM Networking'
    q = re.split(r"\s+(?:and\s+)?(?:as|to\s+serve|to\s+be|effective|with\s+effect|who|which|where|while|until|following|"
                 r"in\s+(?:each|connection|addition))\b", q, 1, flags=re.I)[0]     # 'of the Bank and as a member of ...'
    q = re.sub(r"^(?:of|for|at|in)\s+", "", q, flags=re.I)
    q = re.sub(r"^(?:the\s+)?(?:company|corporation|registrant)(?:'s|\u2019s)\s+", "", q, flags=re.I)
    if not _SELF.match(q):
        q = re.sub(r"^(?:its|our|the)\s+(?=\S)", "", q, flags=re.I)
    q = q.strip(" ,.;:-*")
    if not q or len(q) > 80 or _NOT_UNIT.match(q) or _SELF.match(q) or _TITLE_WORD.match(q):
        return None
    if cased and not re.match(r"[A-Z0-9]", q):
        return None                                               # 'in each case effective', 'contingent'
    cur, former = _entity(entity)
    tail = re.match(r"(.+?)\s+(?:of|at)\s+(.+)$", q)
    if tail and (_SELF.match(tail.group(2)) or _is_own_name(tail.group(2), cur + former)):
        q = tail.group(1).strip(" ,.;:-")                         # 'Product and Technology of Workday' -> the unit alone
    words = set(re.findall(r"[a-z0-9]+", q.lower()))
    if not words or words <= _QUAL:
        return None
    if _is_own_name(q, cur + former):
        return None                                               # the company's own name, ticker or former name
    if cur and re.fullmatch(r"[A-Z]{2,6}", q) and q in set().union(*[_initials(n) for n in cur]):
        return None                                               # its acronym ('UHG' at UnitedHealth Group); not a former
                                                                  # name's ('UHC' was UNITED HEALTHCARE CORP - now a unit)
    return q if _core_words(q) else None


def _frag_title(raw):
    """(title, match) for one fragment of a title string - the z219 rules; (None, None) when it names no title."""
    raw = re.sub(r"^(?:designated\s+(?:him|her)\s+)?(?:as\s+)?(?:(?:the\s+)?company['’]s\s+|the\s+|its\s+|our\s+|an?\s+)?(?:new\s+)?(?=\S)", "", raw, flags=re.I)      # z348
    raw = re.sub(r"\s+on\s+an?\s+(?:interim|acting|permanent)\s+basis\b.*$", "", raw, flags=re.I)
    raw = re.sub(r"^successor\s+to\s+assume\s+(?:the\s+)?(.+?)\s+role$", r"\1", raw, flags=re.I)
    f = raw.lower()
    if re.fullmatch(r"(?:named\s+)?executive\s+officer(?:\s+of\s+.*)?", f):
        return None, None                                          # z348: a status, not an office
    if re.search(_VP, f) and not re.search(_VP_NOT, f):
        got = re.sub(r"^(?:as|the|its|our)\s+", "", raw.strip("."), flags=re.I)
        got = got[:1].upper() + got[1:]
        return got.replace("evp", "EVP").replace("svp", "SVP").replace("Evp", "EVP").replace("Svp", "SVP"), None
    for rx, c in TITLE_MAP:
        m = re.search(rx, f)
        if m:
            if c == "Director" and re.search(r"\b(?:non-)?executive vice president|" + _VP, f):
                break
            return c, m
    if len(raw) <= 70 and re.search(r"vice president|\bevp\b|\bsvp\b|officer|head of|controller|comptroller", f):       # z348: longer is a run-on
        return re.sub(r"['’]S\b", "’s", raw.strip(".").title()).replace(" + ", " and ").replace(" Of ", " of ").replace(" And ", " and ").replace("Evp", "EVP").replace("Svp", "SVP"), None
    return None, None


def canon_titles(title, entity=None):
    """'President, Chief Executive Officer and a member of the Board' -> ['President', 'CEO', 'Director'];
    'Interim Chief Executive Officer' -> ['Interim CEO']. Unknown text -> itself (trimmed) so nothing is lost.
    z264: a unit head keeps the unit - 'EVP, Pres. & CEO, BDS' -> ['EVP', 'President, BDS', 'CEO, BDS']."""
    t = re.sub(r"\s+", " ", str(title or "")).strip(" ,.;")
    if not t:
        return []
    t = _STAFF_TO.sub(lambda m: m.group(1), t).strip(" ,.;")      # z264: 'COS to the Chairman & CEO' -> 'COS'
    t = re.sub(r"\s+of\s+(?:the|our)\s+(?:Company|Corporation|Registrant)\b(?!['’])", "", t, flags=re.I)       # z348
    cased = t != t.lower()
    t = re.sub(r"\b(Chief\s+[A-Z][a-z]+)\s+(?:and|&)\s+((?:[A-Z][a-z]+\s+){1,2}Officer)\b", r"\1 + \2", t)    # z348: 'Chief Legal and Policy Officer'
    out, pending = [], []          # pending: the previous group's unit-qualifiable titles without a unit (indices in out)
    for grp in re.split(r"[,;]", t):
        parts = re.split(r"(\band\b|&|/)", grp, flags=re.I)
        frags, seps = parts[0::2], parts[1::2]
        info = [_frag_title(fr.strip()) if fr.strip() and fr.strip().lower() not in ("a", "the", "its") else (None, None)
                for fr in frags]
        added, n_titles, consumed, shared = [], 0, False, None
        for k, fr in enumerate(frags):
            raw = fr.strip()
            got, m = info[k]
            if got is None:
                f = raw.lower()
                if raw and out and re.search(r"(?:^|\s)(?:EVP|SVP|Vice President)$", out[-1]) and \
                        re.match(r"^[a-z][a-z &\-]{2,40}$", f) and f not in ("sec", "secretary"):
                    out[-1] = out[-1] + ", " + raw.title()                # 'EVP, Operations'
                    consumed = True
                continue
            interim = "interim" in raw.lower() or "acting" in raw.lower()
            unit = None
            if got in _UNITABLE and m is not None:
                after = raw[m.end():] + fr[len(fr.rstrip()):]
                for kk in range(k + 1, len(frags)):              # the rest of the group, up to the next title
                    if info[kk][0] is not None:
                        break
                    after += seps[kk - 1] + frags[kk]
                if re.sub(r"[\s\-\u2013\u2014:.,]", "", after):
                    unit = _unit_label(after, entity, cased)
                before = raw[:m.start()]
                bw = set(re.findall(r"[a-z]+", before.lower()))
                if not unit and bw and got == "President" and "group" in bw and bw <= _QUAL:
                    unit = "Group"                                # 'Group President' heads a business group
                elif not unit and bw - _QUAL and not re.search(r"\b(?:to|as|of|for|and|the|a|an|is|was|be|named|appointed|"
                                                              r"promoted|elected|serve|serving)\s*$", before, re.I):
                    unit = _unit_label(before, entity, cased)    # 'Hilltop Securities CEO', 'PrimeLending President'
                if unit and unit != "Group" and got in _SHARE:
                    shared = shared or unit
            if m is None:                                         # z348: 'Chief Sales Officer of Equinix' at Equinix
                of = re.match(r"(.+?)\s+(?:of|at)\s+(.+)$", got, re.I)
                if of and (_SELF.match(of.group(2)) or _is_own_name(of.group(2), sum(_entity(entity), []))):
                    got = of.group(1)
            got = ("Interim " + got) if interim and not got.startswith("Interim") else got
            if unit:
                got = f"{got}, {unit}"
            if got not in out:
                out.append(got)
                added.append(len(out) - 1)
            n_titles += 1
        if n_titles == 0 and not consumed and grp.strip():
            if re.fullmatch(r"\s*(?:gm|general\s+manager)\.?\s*", grp, re.I):
                continue                           # 'EVP, Pres, GM, Server': the unit comes after the GM
            u = _unit_label(grp, entity, cased)    # a group with no title: the unit of the titles just before it
            if u and pending:
                for ix in pending:
                    out[ix] = f"{re.sub(r', Group$', '', out[ix])}, {u}"   # 'Group President, Americas'
            pending = []
        else:
            if shared:                                            # 'President and CEO - PAM', 'Pres/CEO Prov Protection Plus'
                for ix in added:
                    if re.sub(r", Group$", "", base_title(out[ix])) in _SHARE:
                        out[ix] = f"{re.sub(r', Group$', '', out[ix])}, {shared}"
            pending = [ix for ix in added if re.sub(r", Group$", "", base_title(out[ix])) in _UNITABLE | {"Chair"}]
    if re.search(r"\b(?:interim|acting)\s+(?:president|ceo|chief\s+executive\s+officer)\s*(?:,|and|&)\s*(?:president|ceo|chief\s+executive\s+officer)\b", t, re.I):
        out = ["Interim " + x if x in ("President", "CEO") else x for x in out]      # z348: 'Interim President and Chief Executive Officer'
    return out


def base_title(t):
    return re.sub(r"^Interim\s+", "", t or "")


def kind_of(t):
    return "director" if base_title(t) in ("Director", "Chair", "Lead Independent Director") else "officer"


# ---------------------------------------------------------------------------------------------------- Form 144
def form144_list(sub, today, days=365):
    """[(filed, acc, doc)] Form 144 notices about this company (newest first)."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    rows = [(fd, acc, doc) for form, fd, acc, doc in zip(r.get("form") or [], r.get("filingDate") or [],
                                                         r.get("accessionNumber") or [], r.get("primaryDocument") or [])
            if form in ("144", "144/A") and fd >= cut]
    return sorted(rows, reverse=True)


def parse_form144(xml_bytes):
    """A Form 144 notice -> {seller, sellerCik, relationship[], broker, shares, value, outstanding, saleDate, exchange,
    cls, acquired[{date, nature, from, shares, payment}], past3m[{seller, date, shares, proceeds}], planDate, noticeDate,
    remarks, gift}. Element names as the SEC's form144 schema (namespace ignored)."""
    root = ET.fromstring(xml_bytes)
    si = _find(root, "securitiesInformation")
    rel = [(_txt(e) or "") for e in _all(root, "relationshipToIssuer") if (e.text or "").strip()]
    acq = []
    for e in _all(root, "securitiesToBeSold"):
        acq.append({"date": _mdy(_txt(e, "acquiredDate")), "nature": _txt(e, "natureOfAcquisitionTransaction")[:80],
                    "from": _txt(e, "nameOfPersonfromWhomAcquired")[:80], "shares": _num(_txt(e, "amountOfSecuritiesAcquired")),
                    "payment": _txt(e, "natureOfPayment")[:60], "gift": _txt(e, "isGiftTransaction").upper() in ("Y", "TRUE", "1")})
    past = []
    for e in _all(root, "securitiesSoldInPast3Months"):
        past.append({"seller": display_name(_txt(e, "sellerDetails", "name") or _txt(e, "name"))[:80],
                     "date": _mdy(_txt(e, "saleDate")), "shares": _num(_txt(e, "amountOfSecuritiesSold")),
                     "proceeds": _num(_txt(e, "grossProceeds"))})
    plans = [_mdy(_txt(e)) for e in _all(root, "planAdoptionDate") if _mdy(_txt(e))]
    seller = display_name(_txt(root, "nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold"))
    cik = _txt(root, "filerInfo", "filer", "filerCredentials", "cik") or _txt(root, "filerCredentials", "cik")
    out = {"seller": seller, "sellerCik": int(cik) if cik.isdigit() else None, "relationship": rel,
           "issuer": _txt(root, "issuerName"), "issuerCik": int(_txt(root, "issuerCik")) if _txt(root, "issuerCik").isdigit() else None,
           "broker": (_txt(si, "brokerOrMarketmakerDetails", "name") if si is not None else "")[:80],
           "cls": (_txt(si, "securitiesClassTitle") if si is not None else "")[:40],
           "shares": _num(_txt(si, "noOfUnitsSold")) if si is not None else None,
           "value": _num(_txt(si, "aggregateMarketValue")) if si is not None else None,
           "outstanding": _num(_txt(si, "noOfUnitsOutstanding")) if si is not None else None,
           "saleDate": _mdy(_txt(si, "approxSaleDate")) if si is not None else None,
           "exchange": (_txt(si, "securitiesExchangeName") if si is not None else "")[:20],
           "acquired": acq[:12], "past3m": past[:12], "planDate": min(plans) if plans else None,
           "noticeDate": _mdy(_txt(root, "noticeDate")), "remarks": _txt(root, "remarks")[:300]}
    out["price"] = round(out["value"] / out["shares"], 4) if out["value"] and out["shares"] else None
    out["pctOut"] = round(out["shares"] / out["outstanding"] * 100, 5) if out["shares"] and out["outstanding"] else None
    return out


# ---------------------------------------------------------------------------------------------- 8-K Item 5.02
def html_text(b):
    """HTML bytes/str -> plain text (tags out, entities decoded, whitespace collapsed)."""
    s = b.decode("utf-8", "replace") if isinstance(b, (bytes, bytearray)) else str(b or "")
    s = re.sub(r"(?is)<(script|style|ix:header)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|td)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def report_date(text):
    m = re.search(r"Date of (?:Report|report)[^:]{0,80}:?\s*\(?[^)]*\)?\s*:?\s*([A-Z][a-z]+\s+\d{1,2},?\s+\d{4})", text or "")
    return _long_date(m.group(1)) if m else None


def item502_text(text):
    """The Item 5.02 section of an 8-K's text (to the next item or the signatures), '' if none."""
    hits = [m.start() for m in re.finditer(r"Item\s*5\.02", text or "", re.I)]
    for st in hits:
        tail = text[st:st + 12000]
        if re.match(r"Item\s*5\.02\.?\s*[\-–—:]?\s*(?:\n|\s)*(?:Departure|Election|Appointment|Compensatory)", tail, re.I) or len(hits) == 1:
            end = re.search(r"\n\s*Item\s*\d\.\d\d|\bItem\s*9\.01\b|\bSIGNATURES?\b", tail[10:])
            return tail[: (end.start() + 10) if end else len(tail)].strip()
    return ""


# z348: a particle is a whole word - 'Her decision not to stand' was filed as a director named 'Her de' (54 of 1,389 rows)
_NM = r"(?:(?:Mr|Ms|Mrs|Dr)\.?\s+)?((?:[A-Z][a-zA-Z'’\-]+|[A-Z]\.)(?:\s+(?:[A-Z]\.|[A-Z][a-zA-Z'’\-]+|(?:de|van|von|der|den|da|del|la|du|di|dos|ter|ten)\b)){1,4}(?:,?\s+(?:Jr|Sr|II|III|IV)\.?)?)"
_AGE = r"(?:,\s*(?:age\s*)?\d{2}(?:\s*years old)?,?)?"
_OF = (r"(?:as\s+|to\s+serve\s+as\s+(?!the\s+successor)|to\s+the\s+(?:newly[\s-]+created\s+)?(?:position|role|office)s?\s+of\s+|to\s+be\s+(?:the\s+)?|"
       r"to\s+(?!the\s+Board)(?=[A-Z]|the\s+|its\s+|interim|acting))")
# z348: 'the Company’s new Chief Executive Officer', 'Cintas’ …': whose title it is, and 'new' / 'current' before it
_POSS = (r"(?:(?:the\s+)?[A-Z][A-Za-z&.\-]*(?:\s+[A-Z][A-Za-z&.\-]*){0,4}(?:'s|’s|s’)\s+|its\s+|our\s+|the\s+|an?\s+)?"
         r"(?:(?:new|next|current|first|permanent)\s+)?")
_TITLE = (r"((?:interim\s+|acting\s+)?[A-Za-z][A-Za-z0-9 ,&'’.\-–—]{2,160}?)(?=,?\s+(?:effective|upon|with\s+(?:effect|expanded|such|the\s|a\s)|as\s+of|following|while|until|"
          r"subject|pending|replacing|succeeding|to\s+succeed|which|who|in\s+(?:connection|addition|the|order|early|late|mid|[A-Z][a-z]+)|"
          r"on\s+(?:or|the|[A-Z][a-z]+)|from\s+which|but|no\s+later|by\s+the|at\s+(?:the|its)|prior\s+to|after|during|due\s+to|pursuant|for\s+personal|"
          r"to\s+(?:be|pursue|become|take|focus|join|devote|spend|fill|hold|serve|replace|assume|lead)|and\s+(?:will|has|he|she|his|her|to|transition\w*|that|from|continue\w*)|"
          r"beginning|immediately|without|reporting|(?:has|have)\s+|notified|informed)\b|"
          r",?\s+(?:and\s+)?(?:(?:Mr|Ms|Mrs|Dr)\.\s+)?[A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][\w’'\-]+\s+(?:resigned|retired|was|were|will|has|stepped|departed)\b|"
          r"(?<!\b[A-Z])(?<!\bInc)(?<!\bCorp)(?<!\bCo)(?<!\bLtd)(?<!\bNo)\.|[;:(“]|$)")
_NEXT_PERSON = re.compile(r"\s+and\s+(?:(?:Mr|Ms|Mrs|Dr)\.\s+)?(?!(?:Chief|Executive|Senior|Vice|President|Chair|Director|"
                          r"Interim|Acting|General|Principal|Co-|Group|Global|Head|Treasurer|Secretary)\b)[A-Z][a-zA-Z'’\-]+"
                          r"(?:\s+(?:[A-Z]\.|[A-Z][a-zA-Z'’\-]+)){0,3}\s+(?:to|as)\s+.*$")    # z264: a second appointee's clause
NOT_NAME = re.compile(r"\b(Board|Company|Corporation|Inc|Committee|Chief|Officers?|President|Director|Directors|Executive|Vice|Item|Form|Exhibit|Section|Plan|Agreement|Report|Securities|Exchange|Compensation|Nominating|Governance|Audit|Annual|Meeting|Shareholders|Stockholders|The|On|In|As|Effective|Pursuant|Following|"
                      r"Services|Solutions|Division|Department|Operations|Holdings|Business|Engineering|Certain|Consulting|LLC|Bank|Trust|Partners|Capital|"
                      r"University|Insurance|Technologies|Systems|Pharmaceuticals|Association|Group|Foundation)\b")   # z348: 'Data Center Solutions Business Group'
WORDS = r"(?:the\s+)?(?:resignation|retirement|departure|notice\s+of\s+(?:resignation|retirement))"
# z348: what a filing puts between 'resigned' and the title - when, why, 'from his current role as' - and the ways it ends:
# as a TITLE, from the Board, ', a member of the Board,'
_WHEN = (r"(?:,?\s+(?:voluntarily|effective\s+(?:immediately|(?:as\s+of\s+)?(?:[A-Z][a-z]+\s+\d{1,2},?\s+\d{4}|the\s+[^,;]{3,60}))|for\s+personal\s+reasons|"
         r"with(?:out)?\s+cause|for\s+cause|from\s+the\s+Company|immediately),?)*")
_ROLE = (r"(?:(?:from\s+)?(?:his|her|their|the)\s+(?:(?:current|previous|full-time|executive|officer|respective)\s+)*"
         r"(?:positions?|roles?|offices?|duties|service|employment)\s+(?:(?:with|at)\s+[^,.;]{2,40}?\s+)?(?:as|of)\s+|"
         r"from\s+service\s+(?:as|on)\s+|from\s+that\s+(?:position|role)\s+and\s+as\s+)")
_BOARD = r"((?:[Tt]he\s+|[Ii]ts\s+|[Oo]ur\s+)?(?:[A-Z][\w’'&.,]*\s+(?:\([^)]{1,30}\)\s+)?){0,6}[Bb]oard(?:\s+of\s+[Dd]irectors|\s+of\s+[Tt]rustees)?)"
_FROM_TO = rf"{_WHEN},?\s+(?:from\s+{_BOARD}\b|(?:{_ROLE}|as\s+){_POSS}{_TITLE})"
# ', a member of the Board,', ', the Company’s President and Chief Executive Officer, effective …', ', Chief Revenue Officer, effective …'
_MEMBER = (r",\s+((?:a\s+member\s+of\s+(?:the|its|our)\s+Board(?:\s+of\s+Directors)?|a\s+director|(?:(?:the\s+)?[A-Z][\w&.]*['’]s\s+|the\s+|our\s+|its\s+)?[A-Z][A-Za-z ,&\-–—]{3,130}?))"
           r"(?=,?\s+(?:effective|to\s+be|with\s+such|who|which|each)\b|,\s+(?:(?:Mr|Ms|Mrs|Dr)\.|and\s+[A-Z][a-z]+\s+[A-Z])|\s*[(.;]|$)")
_LEAVE = r"(?:resign|retire|step\s+down|depart|leave)(?:\s+(?:and|or)\s+(?:resign|retire|step\s+down|depart|leave))?"
_SAID = rf"(?:informed|notified|advised)\s+[^.]{{0,170}}?(?:decision|intention|intent|plans?)\s+to\s+{_LEAVE}"
K502_VER = 2           # z348: the 5.02 reader's version - fetch_sec reads the filings an older one read once more (persons and pay)
PATTERNS = [   # (regex, action) - checked on each sentence; the name group 1, the title group 2 when present
    (rf"(?:accepted|received|announced)\s+{WORDS}\s+of\s+{_NM}{_AGE}(?:{_MEMBER}|{_FROM_TO})?", "resigned"),
    (rf"{_NM}{_AGE}\s+{_SAID}(?:{_FROM_TO})?", "resigned"),
    (rf"{_NM}{_AGE}\s+(?:each\s+)?(?:has\s+|have\s+|had\s+)?(?:resigned|retired|stepped\s+down|departed|will\s+(?:resign|retire|step\s+down|depart))(?:{_FROM_TO})?", "resigned"),
    (rf"{_NM}{_AGE},\s+{_POSS}((?:[A-Z]|interim|acting)[A-Za-z ,&'’.\-–—]{{4,140}}?),?\s+(?:has\s+|have\s+)?(?:resigned|retired|stepped\s+down|departed|will\s+(?:resign|retire|step\s+down|depart)|{_SAID})\b", "resigned"),
    (rf"(?:terminated\s+the\s+employment\s+of|removed)\s+{_NM}{_AGE}(?:{_MEMBER}|{_FROM_TO})?", "terminated"),
    (rf"terminated\s+(?!the\b|his\b|her\b|their\b){_NM}{_AGE}\s+as\s+{_POSS}{_TITLE}", "terminated"),
    (rf"{_NM}{_AGE}\s+(?:was|were|has\s+been|have\s+been)\s+(?:terminated|removed)(?:{_FROM_TO})?", "terminated"),
    (rf"(?:not\s+to\s+stand|will\s+not\s+stand|did\s+not\s+stand)\s+for\s+re-?election[^.]{{0,60}}", "not standing"),
    (rf"reinstated\s+{_NM}{_AGE}\s+(?:as|to)\s+{_POSS}{_TITLE}", "reinstated"),
    (rf"(?:appointed|named|promoted|hired|designated)\s+{_NM}{_AGE}\s*(?:to\s+(?:serve\s+as\s+the\s+successor\s+to|succeed)\s+(?:Mr|Ms|Mrs|Dr)\.\s+[\w’'\-]+\s+)?{_OF}{_POSS}{_TITLE}", "appointed"),
    (rf"{_NM}{_AGE}\s+(?:was|were|has\s+been|have\s+been|will\s+be|is|had\s+been)\s+(?:each\s+)?(?:appointed|named|promoted|hired|designated)\s+(?:by\s+the\s+(?:Company|Board)\s+)?"
     rf"(?:to\s+(?:serve\s+as\s+the\s+successor\s+to|succeed)\s+(?:Mr|Ms|Mrs|Dr)\.\s+[\w’'\-]+\s+)?(?:{_OF})?{_POSS}{_TITLE}", "appointed"),
    (rf"(?:appointed|named)\s+{_NM}{_AGE}\s+to\s+(?:serve\s+on\s+)?{_BOARD}(?!\w)", "elected"),
    (rf"{_NM}{_AGE}\s+(?:was|were|has\s+been|have\s+been|will\s+be)\s+(?:each\s+)?(?:appointed|named)\s+to\s+(?:serve\s+on\s+)?{_BOARD}(?!\w)", "elected"),
    (rf"elected\s+{_NM}{_AGE}\s+(?:as\s+a\s+(?:member|director)\s+of\s+|to\s+(?:serve\s+on\s+)?)(?:the\s+|its\s+)?(Board(?:\s+of\s+Directors)?)", "elected"),
    (rf"{_NM}{_AGE}\s+(?:was|were|has\s+been|have\s+been|will\s+be)\s+(?:each\s+)?elected\s+(?:as\s+a\s+(?:member|director)\s+of\s+|to\s+(?:serve\s+on\s+)?)(?:the\s+|its\s+)?(Board(?:\s+of\s+Directors)?)", "elected"),
    (rf"elected\s+{_NM}{_AGE}\s+(?:as|to\s+serve\s+as)\s+{_POSS}{_TITLE}", "elected"),
]
_NAMES = re.compile(rf"{_NM}{_AGE}(?:,\s+{_NM}{_AGE})*,?\s+and\s+{_NM}{_AGE}(?=[\s,.;])".replace("(" + _NM.split("?((", 1)[1][:0], "("))
_ALSO_ROLE = re.compile(rf"(?:\s+of\s+[^,;(]{{2,60}}?)?(?:\s*\([^)]*\))?\s+and\s+(?:from\s+)?(?:(?:his|her|the)\s+)?(?:roles?|positions?)\s+(?:of|as)\s+{_POSS}{_TITLE}")
_ALSO_BOARD = re.compile(r"[^.;]{0,170}?\band\s+(?:as|from)\s+(?:a\s+|the\s+|its\s+|our\s+)?(?:[A-Z]\S*\s+){0,4}?(?:director|member\s+of\s+(?:the|its|our)\s+[Bb]oard|[Bb]oard)\b(?!\s+[Cc]ommittee)")
_FROM_BOARD = re.compile(r"\b(?:resign|retire|step\s+down)\w*\s+from\s+(?:the|its|our)\s+(?:[\w’'&.]+\s+){0,4}?[Bb]oard\b(?!\s+[Cc]ommittee)")
_COMMITTEE = re.compile(r"\bcommittees?\b", re.I)
_A_POST = re.compile(r"\b(?:board|directors?|trustees?|officers?|president|chair\w*|secretary|treasurer|controller|comptroller|counsel|head|manager|partner|"
                     r"economist|founder|C[A-Z]{1,3}O|[ESA]?VP)\b", re.I)


def _sentences(t):
    t = re.sub(r"\s+", " ", t or "")
    # don't split after initials / Mr. / Inc. / Jr.
    t = re.sub(r"\b(Mr|Ms|Mrs|Dr|Inc|Corp|Co|Jr|Sr|No|St|Ltd)\.", r"\1<dot>", t)
    t = re.sub(r"\b([A-Z])\.", r"\1<dot>", t)
    parts = re.split(r"(?<=[.;])\s+(?=[A-Z(])", t)
    return [p.replace("<dot>", ".").strip() for p in parts if p.strip()]


def _clean_name(n):
    n = re.sub(r"^(?:Mr|Ms|Mrs|Dr)\.?\s+", "", (n or "").strip(" ,"))
    return re.sub(r"['’]s?$", "", n)                          # 'Jane Roe’s decision'


# z348: a sentence's own opening words are not a first name ('Neither Mr', 'His de', 'Ms Gray')
NOT_FIRST = re.compile(r"^(?:Mr|Ms|Mrs|Dr|His|Her|Their|Its|Our|He|She|They|It|Neither|None|Each|Both|Either|All|Any|No|Such|The|This|That|These|"
                       r"Those|There|Effective|Upon|Following|Pursuant|Also|In|On|As|At|By|For|From|To|With|After|Before|Since|Until|While|When|"
                       r"If|Although)\b", re.I)


def _ok_name(n):
    if not n or NOT_NAME.search(n):
        return False
    toks = [w for w in re.split(r"\s+", n) if w]
    if NOT_FIRST.match(n) or toks[-1] in ("de", "van", "von", "der", "den", "da", "del", "la", "du", "di", "dos", "ter", "ten"):
        return False
    return 2 <= len(toks) <= 6 and sum(1 for w in toks if len(w.strip(".")) > 1) >= 2


def _no_committee(title):
    """A title without its committee seats: 'the Board and its Compensation Committee' -> 'the Board and its'."""
    x = re.sub(r"(?:\b(?:[Aa]\s+)?(?:[Mm]ember|[Cc]hair\w*)\s+of\s+)?(?:the\s+|its\s+)?(?:[A-Z][\w&’'\-]*,?\s+|and\s+|,\s*)*\b[Cc]ommittees?\b"
               r"(?:\s+of\s+(?:the|its|our)\s+Board(?:\s+of\s+Directors)?)?", " ", title)
    return re.sub(r"(?:[\s,]+(?:and|&|its|the|a|as))+\s*$", "", x).strip()


def _one_by_one(s):
    """z348: 'each of Peter Kight and Scott Wagner notified the Board …' -> the sentence once per person; only the last of
    them was read. A list of anything but people leaves the sentence as it is."""
    for m in _NAMES.finditer(s):
        ppl = [x for x in re.split(r",?\s+and\s+|,\s+(?=(?:(?:Mr|Ms|Mrs|Dr)\.\s+)?[A-Z][a-z])", m.group(0)) if x]
        if 2 <= len(ppl) <= 8 and all(_ok_name(_clean_name(re.sub(_AGE + "$", "", x))) for x in ppl):
            return [s[:m.start()] + x + s[m.end():] for x in ppl]
    return [s]


def _elsewhere(tail, names, sec):
    """z348: 'retired from Cravath’s Litigation Department' - a new director's past, not a change here. tail: the text after
    the verb; the company's own names, and the short name the filing defines for it (“Farmer Mac”), are here."""
    m = re.match(r"\s+from\s+(?!the\b|his\b|her\b|their\b|its\b|our\b|such\b|that\b|each\b|all\b|employment\b|service\b|active\b)((?:[A-Z][\w&.\-]*\s*){1,4})", tail)
    if not m:
        return False
    x = re.sub(r"['’]s?$", "", m.group(1).strip(" .,"))
    return not (_is_own_name(x, names) or re.search(r"[“\"]\s*(?:the\s+)?" + re.escape(x.split()[0]), sec))


def parse_502(text, filed=None, acc=None, event_date=None, company=None, entity=None):
    """The changes an Item 5.02 announces -> ([{name, key, action, titles[], interim, effective, sentence}], recognised?).
    action: appointed / elected / reinstated / resigned / terminated / not standing. Compensation-only 5.02 (5.02(e))
    -> no changes and recognised True (nothing to change in the leadership table, the text is kept by the caller).
    z348: a seat on a committee alone is not a change of office, and a new director's past jobs aren't changes here."""
    out = []
    sec = item502_text(text) or text or ""
    cur, former = _entity(entity)
    names = cur + former + ([company] if company else [])
    for s in _sentences(sec):
        if re.match(r"Item\s*5\.02", s, re.I) and len(s) < 200:
            continue
        eff = None
        if re.search(r"effective\s+immediately|immediately\s+effective", s, re.I):
            eff = event_date or filed
        d = _long_date(re.search(r"effective\s+(?:as\s+of\s+)?((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})", s, re.I).group(1)) \
            if re.search(r"effective\s+(?:as\s+of\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d", s, re.I) else None
        eff = d or eff or event_date or filed
        for rx, action, s1 in ((rx, a, x) for x in _one_by_one(s) for rx, a in PATTERNS):
            for m in re.finditer(rx, s1, re.I if action == "not standing" else 0):
                if action == "not standing":
                    nms = [_clean_name(x.group(1)) for x in re.finditer(_NM, s1[:m.start()][-160:])]
                    nm, title = next((x for x in nms if _ok_name(x)), None), "Director"      # z348: 'On March 3, 2026, Jane Roe …'
                    if not nm:
                        continue
                else:
                    nm = _clean_name(m.group(1))
                    title = next((g for g in m.groups()[1:] if g), "").strip(" ,")
                if company and nm and nm.lower().startswith(company.lower()[:6]):
                    continue
                if not _ok_name(nm):
                    continue
                tail = s1[m.end():]
                title = _NEXT_PERSON.split(title, 1)[0]            # z264: '... and Sandeep Bharathi to President, Data Center Group'
                if _COMMITTEE.search(title) or (not title and re.match(r"\s+(?:therefrom|(?:from|to|as)\s+(?:(?!\b[Bb]oard\b)[^.,;]){0,70}?\b[Cc]ommittees?)\b", tail)):
                    title = _no_committee(title)
                    if not _A_POST.search(title):
                        if action != "resigned" or not _ALSO_BOARD.match(tail):
                            continue                               # z348: 'has resigned from the Committee'
                        title = "Director"                         # 'as Chair of the Audit Committee …, and as a Class II director'
                if title and not _A_POST.search(title) and rx.endswith(")?"):
                    title = ""                                     # ', a global reinsurer': an apposition that names no office
                if not title and action == "resigned" and _FROM_BOARD.search(tail[:200]):
                    title = "Director"                             # 'accepted the resignation of X who notified it that she will resign from the Board'
                if not title and _elsewhere(tail, names, sec):
                    continue
                titles = canon_titles(title, entity)              # z264: a unit head keeps the unit
                if titles and action == "resigned" and "Director" not in titles and _ALSO_BOARD.match(tail[:120]):
                    titles.append("Director")                      # 'as CEO of the Company and from the Company's board of directors'
                more = _ALSO_ROLE.match(tail) if titles == ["Director"] else None
                for x in canon_titles(more.group(1), entity) if more else []:         # 'from the Board and from the role of Chairman'
                    titles += [x] if x not in titles else []
                if action == "elected":
                    titles = titles or ["Director"]
                if m.re.groups >= 2 and rx.startswith(f"{_NM}{_AGE},") and not titles:
                    continue                                       # an apposition that names no office
                old = next((o for o in out if o["key"] == name_key(nm) and o["action"] == action and (not o["titles"] or not titles or o["sentence"] == s[:400])), None)
                if old:                                            # one change, told twice: its titles together
                    old["titles"] += [x for x in titles if x not in old["titles"]]
                    old["interim"] = any(x.startswith("Interim") for x in old["titles"])
                    if titles and old["effective"] in (event_date, filed) and eff:
                        old["effective"] = eff
                    continue
                if any(o["key"] == name_key(nm) and o["action"] == action and o["titles"] == titles for o in out):
                    continue
                out.append({"name": nm, "key": name_key(nm), "action": action, "titles": titles,
                            "interim": any(x.startswith("Interim") for x in titles), "effective": eff,
                            "sentence": s[:400]})
    titled = {(o["key"], o["sentence"]) for o in out if o["titles"]}      # 'was appointed to the SoFi Technologies board': read once
    out = [o for o in out if o["titles"] or (o["key"], o["sentence"]) not in titled]
    # a name both resigning and being appointed in one sentence keeps both (CFO -> CEO moves are two events)
    comp_only = bool(re.search(r"5\.02\s*\(e\)|compensatory arrangement|retention (?:award|grant|rsu)|base salary|equity award", sec, re.I))
    return out, bool(out) or comp_only


# --------------------------------------------------------------------------------------- z277: a 5.02's pay sentences
# A 5.02 is also where a company says what it did about pay - a clawback (pay recovered), a recovery it chose not to
# make, an officer's pay cut or awards given up, retention money - and, in a compensation-only 5.02(e), sometimes why
# (NVIDIA's 12-09-2026 8-K: 'resigned on November 11, 2026 due to his violations of the Company's Code of Conduct').
# Before z277 a 5.02(e) was recognised and its text dropped, so none of it reached the management score. pay_502()
# keeps what HAPPENED, one sentence per kind per filing: a sentence about what a plan or an agreement WOULD do ('if',
# 'in the event of', 'upon a termination', 'may', 'subject to') is a term, not an event, and is not kept; a conduct word
# under a negation ('not the result of any violation', 'other than for cause') is not conduct.
CONDUCT_RX = re.compile(r"\b(for cause|misconduct|violat\w*|investigation|investigat\w+ (?:by|into)|code of (?:business )?conduct|"
                        r"inappropriate|wrongdoing|fraud\w*|terminated (?:his|her|their) employment for)\b", re.I)   # z228's, moved here
_GAP = r"(?:[^.;]|\.(?=\d)|(?<=\bMr)\.|(?<=\bMs)\.|(?<=\bMrs)\.|(?<=\bDr)\.|(?<=\bNo)\.|(?<=\b[A-Z])\.)"   # ok across 'Mr.', 'S.', '$2.4'
_NEG_RX = re.compile(r"\b(?:not|no|without|other\s+than|unrelated|neither|nor|never|absence\s+of)\b(?![^,;]*\bbut\b)[^;:]{0,70}$", re.I)
_EXONERATE_RX = re.compile(r"\b(?:no|not|without|nor|did\s+not\s+(?:find|identify|reveal|uncover))\b" + _GAP + r"{0,50}?\b(?:wrongdoing|misconduct|"
                           r"violations?|fraud|impropriety|improper)", re.I)
_COND_RX = re.compile(r"\b(?:if|unless|should|would|could|might|whether|may(?!\s+\d{1,2}\b)|in\s+the\s+event|in\s+(?:the\s+)?case\s+of|"
                      r"upon\s+(?:a|an|any|such|the\s+(?:executive|officer|participant|holder|employee|grantee)(?:[’']s)?)\b|"
                      r"provided\s+that|to\s+the\s+extent|subject\s+to|in\s+accordance\s+with\s+the\s+terms|"
                      r"had\s+(?:[A-Z][\w.’']*\s+){0,3}been)", re.I)
# z280: a term anywhere before the word, not just in the last ~90 chars - legal sentences put the 'if' far ahead ('In the
# event (i) it is determined by the Board that, either during a performance period or during the three (3) year period
# immediately preceding …, Mr. Ramaswamy has engaged in Misconduct' - SNOW 2026-07-15) - and the agreement words that only
# terms use: 'terminable for Cause', an indemnity, an obligation to repay, a qualifying termination, good reason
_TERM_RX = re.compile(r"\b(?:if|unless|should|would|could|might|whether|may(?!\s+\d{1,2}\b)|in\s+the\s+event|in\s+(?:the\s+)?case\s+of|"
                      r"upon\s+(?:a|an|any|such|the\s+(?:executive|officer|participant|holder|employee|grantee)(?:[’']s)?)\b|"
                      r"provided\s+that|to\s+the\s+extent|subject\s+to|in\s+accordance\s+with\s+the\s+terms|"
                      r"had\s+(?:[A-Z][\w.’']*\s+){0,3}been|terminable|indemni\w*|(?:obligated|required)\s+to\s+(?:re)?pay|"
                      r"repayment\s+agreement|qualifying\s+(?:termination|retirement)|non-extension|good\s+reason|"
                      r"change\s+(?:in|of)\s+control|under\s+the\s+(?:[\w-]+\s+){0,3}(?:agreement|plan|letter|policy)|"
                      r"defin(?:es|ed|ing|itions?)|[“\"](?:Cause|Good\s+Reason|Misconduct|Detrimental\s+Conduct)[”\"]|"
                      r"the\s+occurrence\s+of\s+any\s+of\s+the\s+following)", re.I)   # z292: 'The … Agreement defines “Cause” as …' (CPRI)
PAY_V = 2     # z280: the classifier's version - an entry kept by an older one is checked again (pay_entry_ok)
_PAY_NOUN = (r"(?:compensation|bonus(?:es)?|incentive|awards?|equity|RSUs?|PSUs?|restricted\s+stock|stock\s+units?|options?|"
             r"salary|severance|payments?|payouts?|shares|stipend)")
_PERSON_RX = re.compile(r"\b(?:Mr|Ms|Mrs|Dr)\.\s+[A-Z]|\b(?:he|she|his|her|him)\b|\b[A-Z][a-z]+(?:-[A-Z][a-z]+)?\s+(?:[A-Z]\.\s+)?[A-Z][a-z]+(?:-[A-Z][a-z]+)?[’']s\b")
PAY_RX = {
    # recovery of pay already paid or awarded: the company recovered / is seeking it, or the officer repaid / agreed to repay
    "clawback": re.compile(
        r"\b(?:recovered|recouped|clawed\s+back|(?:has|have|had)\s+repaid|repaid|(?:has|have|had)\s+reimbursed|"
        r"agreed\s+to\s+(?:repay|reimburse|the\s+(?:repayment|recovery|recoupment)\s+of)|"
        r"(?:determined|decided|resolved|voted|elected|approved)\s+to\s+(?:seek\s+(?:the\s+)?(?:recovery|recoupment|repayment|reimbursement)|"
        r"seek\s+to\s+(?:recover|recoup)|recover|recoup|claw\s+back|demand\s+(?:the\s+)?repayment)|"
        r"(?:demanded|sought|is\s+seeking|are\s+seeking|has\s+sought|will\s+seek|intends\s+to\s+seek)\s+(?:the\s+)?(?:repayment|recovery|recoupment|reimbursement|to\s+recover|to\s+recoup)|"
        r"exercised\s+(?:its|their)\s+(?:right|rights|discretion|authority)\s+(?:under\s+" + _GAP + r"{0,80}?)?to\s+(?:recover|recoup|claw\s+back|cancel|reduce))"
        rf"{_GAP}{{0,120}}?\b{_PAY_NOUN}", re.I),
    # a recovery the company chose not to make, or a forfeiture it waived
    "clawback_waived": re.compile(
        r"(?:recovery|recoupment|repayment|to\s+recover|to\s+recoup)" + _GAP + r"{0,80}?\b(?:would\s+be|is|was|were|to\s+be|as)\s+impracticable|"
        r"\bimpracticab\w+\s+(?:to\s+(?:recover|recoup|seek)|exception)|"
        r"\b(?:determined|decided|elected|agreed)\s+not\s+to\s+(?:seek|pursue|require|demand|enforce|exercise)" + _GAP + r"{0,60}?\b(?:recovery|recoupment|repayment|recover|recoup|clawback|claw\s*back)|"
        r"\b(?:will|shall|did)\s+not\s+(?:seek|pursue|require|demand|enforce)" + _GAP + r"{0,60}?\b(?:recovery|recoupment|repayment|to\s+recover|to\s+recoup|clawback|claw\s*back)|"
        r"\bwaived\s+(?:its|the|any|all)\s+(?:right|rights|claims?)" + _GAP + r"{0,60}?\b(?:recover\w*|recoup\w*|repayment|clawback|claw\s*back)|"
        r"\bwaived\s+(?:the\s+)?(?:application|operation|enforcement)\s+of\s+(?:the|its|our)\s+" + _GAP + r"{0,40}?(?:clawback|recoupment|recovery)\s+polic", re.I),
    "forfeit_waived": re.compile(r"\bwaived?\s+(?:the\s+)?forfeiture\s+of\b|\b(?:will|shall)\s+not\s+be\s+forfeited\b", re.I),
    # the board cut a named officer's pay, or the officer will not get an incentive / new equity
    "pay_cut": re.compile(
        r"\b(?:reduc\w+|lower\w*|cut)\s+(?:his|her|their|[A-Z][\w.\-]+(?:\s+[A-Z][\w.\-]+)?[’']s)\s+(?:annual\s+)?(?:base\s+salary|salary|target\s+bonus|"
        r"bonus|annual\s+incentive|cash\s+incentive|incentive\s+(?:compensation|award|opportunity))|"
        r"\b(?:base\s+)?salary\s+(?:of|to|at)\s+\$1(?:\.00)?(?![\d,])|"
        r"\bwill\s+not\s+(?:participate\s+in|receive|be\s+(?:eligible|granted)\s+(?:for\s+|to\s+receive\s+)?)\s*(?:any\s+|a\s+)?(?:new\s+)?"
        r"(?:cash\s+incentive|annual\s+(?:cash\s+)?(?:bonus|incentive)|bonus|equity\s+awards?|long-term\s+incentive)|"
        r"\b(?:cancel(?:l)?ed|rescinded)\s+(?:his|her|their)\s+(?:[\w\-]+\s+){0,3}(?:bonus|incentive|award|grant|payout)", re.I),
    # the officer gave pay up of their own accord
    "forfeit_voluntary": re.compile(
        r"\bvoluntar\w+\s+(?:\w+\s+){0,3}(?:forfeit\w*|waive[ds]?|waiving|declin\w+|relinquish\w*|surrender\w*|forg[oe]\w*|forwent|repa\w+|reduc\w+)|"
        rf"\b(?:requested|asked|offered|volunteered)\s+(?:that\s+)?(?:the\s+(?:Board|Committee|Company)\s+)?(?:to\s+)?(?:forfeit|forgo|forego|waive|decline|relinquish|reduce){_GAP}{{0,80}}?\b{_PAY_NOUN}", re.I),
    # awards given up (on leaving, mostly - routine; the score shows it only beside a conduct event)
    "forfeit": re.compile(r"\b(?:forfeited|forfeits|will\s+forfeit|agreed\s+to\s+forfeit|(?:was|were|has\s+been|have\s+been|will\s+be)\s+forfeited|"
                          r"the\s+forfeiture\s+of\s+(?:his|her|their|all\s+of\s+(?:his|her|their)|[A-Z][\w.\-]+[’']s))\b", re.I),
    # retention money: a retention / stay award, named so (z280: a 'one-time' or 'special' grant alone is mostly a new
    # officer's - JACK 2025-02-20, COR, CHD, CABO - so the word itself is needed)
    "retention": re.compile(r"\b(?:retention|stay)\s+(?:\w+\s+){0,3}?(?:awards?|grants?|bonus(?:es)?|RSUs?|PSUs?|payments?|agreements?|program|"
                            r"equity|cash|restricted\s+stock|stock\s+units?|options?)\b", re.I),
}
PAY_ORDER = ("clawback_waived", "clawback", "forfeit_waived", "pay_cut", "forfeit_voluntary", "forfeit", "retention")
_GRANT_VERB_RX = re.compile(r"\b(?:approv\w+|grant(?:ed|ing)?|award(?:ed|ing)|entered\s+into|receiv\w+|provid\w+|payable|paid|"
                            r"eligible|made|issu\w+|vest\w*)\b", re.I)   # retention: a heading or a table header is not a grant
_ROUTINE_CUT_RX = re.compile(r"\b(?:retir\w+|transition\w*|consult\w*|advis[oe]r\w*|separation|severance|part-time|reduced\s+schedule)\b", re.I)
_NEW_HIRE_RX = re.compile(r"\b(?:sign-?on|signing|inducement|make-?whole|new\s+hire|to\s+compensate|replacement\s+(?:award|equity)|"
                          r"(?:prior|former)\s+employer|in\s+connection\s+with\s+(?:his|her|their|[A-Z][\w.’']*(?:\s+[A-Z][\w.’']*)?[’']s)\s+"
                          r"(?:appointment|hiring|hire|joining|commencement|promotion))\b", re.I)   # z280: + Mr. Eck's appointment, a make-whole
_CITED_RX = re.compile(r"(?:in\s+accordance\s+with|under|pursuant\s+to|per)\s+(?:the|his|her|its|their)\s*$", re.I)    # an existing agreement named


def _clause_before(s, start, n=160):
    """The words before position start in its clause: back to the previous ';' / ':' or the sentence start, <= n chars."""
    return re.split(r"[;:]", s[max(0, start - n):start])[-1]


def _pay_units(sec):
    """The 5.02 text's sentences with its headings apart ('Other Executive Officer Retention Awards' is not part of the
    next sentence): a short line (< 120 chars) or one that ends a sentence closes a unit; a long unpunctuated line is a
    wrapped paragraph and joins the next."""
    out, buf = [], ""
    for line in (sec or "").split("\n"):
        line = line.strip()
        if not line:
            continue
        buf = f"{buf} {line}" if buf else line
        if len(line) < 120 or re.search(r"[.;:][”\"’)]?\s*$", line):
            out.extend(_sentences(buf))
            buf = ""
    if buf:
        out.extend(_sentences(buf))
    return out


# z348: WHAT HAPPENED, not what could. The guard above took a conduct word that wasn't negated or under an 'if' for an event;
# of the 24 findings it scored on 12-29 (-20 each), 4 were: Accenture, Braemar, NVIDIA, FrontView. The rest were terms ('Upon
# termination of employment by Alphabet for cause, all unvested equity will be forfeited'), an agreement's definitions,
# a plan's eligibility rule, a new director's audit background - and Mr. Patel leaving Trump Media's board for the
# Federal Bureau of Investigation. A finding now needs a person and one of these said as done.
_LET_GO = (r"(?:(?:was|were|has\s+been|have\s+been|had\s+been)\s+(?:terminated|dismissed|discharged|removed)|"
           r"(?<!is\s)(?<!be\s)(?<!are\s)\b(?:terminated|dismissed|discharged|removed)\s+(?:the\s+employment\s+of\s+|(?:Mr|Ms|Mrs|Dr)\.\s|[A-Z][\w’'\-]+\s+[A-Z]))")
CONDUCT_FACT = [re.compile(x) for x in (
    rf"{_LET_GO}{_GAP}{{0,260}}?\bfor\s+[“\"]?[Cc]ause\b",                                        # let go for cause
    rf"\b(?:due\s+to|because\s+of|(?:as\s+a|is\s+the|was\s+the)\s+result\s+of|resulting\s+from|[Ff]ollowing|in\s+light\s+of|for|after)\s+{_GAP}{{0,110}}?"
    r"\b(?:violat(?:ion|ions|ing)\b|misconduct\b|inappropriate\b|wrongdoing\b|harassment\b|fraudulent\b)",
    rf"\b(?:determined|found|concluded|revealed|confirmed|substantiated|established|identified|acknowledged|admitted)\b{_GAP}{{0,220}}?"
    r"\b(?:violated\b|violations?\s+of\b|misconduct\b|inappropriate\b|wrongdoing\b|harassment\b|fraud(?:ulent)?\b|undisclosed\s+(?:personal\s+)?relationship)",
    rf"\b(?:Mr|Ms|Mrs|Dr)\.\s+[A-Z][\w’'\-]+\s+(?:has\s+|had\s+)?(?:violated|engaged\s+in\s+{_GAP}{{0,60}}?(?:misconduct|inappropriate|violation))\b",
    rf"\b(?:pending|[Ff]ollowing|after|(?:results?|findings|conclusion|outcome)\s+of|based\s+on|in\s+light\s+of|subject\s+of)\s+{_GAP}{{0,90}}?\binvestigation\b",
    r"\binvestigation\s+(?:found|determined|concluded|revealed|identified|being\s+conducted|is\s+ongoing|remains\s+ongoing)\b",
)]
_NOT_DONE = re.compile(r"\b(?:means?|meaning|shall|eligib\w+|ineligib\w+|entitled|cooperat\w+|covenants?|participants?|at\s+any\s+time|earlier\s+(?:date|of)|"
                       r"will\s+(?:be|receive|forfeit)|includ(?:es|ing)\s+(?:termination|a\s+termination))\b", re.I)


def conduct_hit(s):
    """z277: the first conduct word in sentence s that is said, not denied or supposed -> the match, else None.
    'not the result of any violation' (negated), 'if terminated for cause' (a term) and 'an investigation, which found
    no wrongdoing' (exonerated) are not conduct. z348: and only when it is said of a person, as something that happened
    (CONDUCT_FACT); a piece of a list ('… ; fraud, theft, dishonesty') says nothing of anyone."""
    s = re.sub(r"\s+", " ", s or "").replace("Bureau of Investigation", "").strip()
    if not _PERSON_RX.search(s) and not re.search(rf"{_LET_GO}", s):
        return None
    if re.match(r"[•\-–a-z]", s) and not re.match(r"(?:following|after|as|in|on)\b", s):
        return None
    exonerated = bool(_EXONERATE_RX.search(s))
    for rx in CONDUCT_FACT:
        for f in rx.finditer(s):
            word = next((m for m in CONDUCT_RX.finditer(s) if f.start() <= m.start() < f.end() or f.start() <= m.end() - 1 < f.end()), None) or f
            if _NEG_RX.search(_clause_before(s, word.start(), 90)) or (
                    _NEG_RX.search(_clause_before(s, f.start(), 60)) and not re.search(r"\bbut\b", s[f.start():word.start()])):
                continue
            if _TERM_RX.search(s[:word.start()]) or _NOT_DONE.search(s[:f.end()]):              # z280: a term anywhere before it
                continue
            if exonerated and "investigation" in f.group(0).lower():
                continue
            return word
    return None


def pay_502(text, item=True):
    """z277: the pay sentences of an 8-K's Item 5.02 -> [{kind, sentence}], at most one per kind (the first), in the
    order PAY_ORDER then 'conduct'. kind: clawback / clawback_waived / forfeit_waived / pay_cut / forfeit_voluntary /
    forfeit / retention, and conduct (a sentence citing cause / misconduct / a violation / an investigation that is
    not a negation or a term). item=False: text is already the 5.02 section (or an excerpt of it)."""
    sec = (item502_text(text) or text or "") if item else (text or "")
    routine = bool(_ROUTINE_CUT_RX.search(sec))                   # a retirement / transition / separation 5.02: its pay terms
    found = {}
    for s in _pay_units(sec):
        if re.match(r"Item\s*5\.02", s, re.I) and len(s) < 260:
            continue
        flat = re.sub(r"\s+", " ", s)
        if len(flat.split()) < 6:                                 # a heading, a table cell
            continue
        if "conduct" not in found and conduct_hit(flat):
            found["conduct"] = flat[:300]
        for kind in PAY_ORDER:
            if kind in found:
                continue
            m = PAY_RX[kind].search(flat)
            if not m or _TERM_RX.search(flat[:m.start()]):              # z280: a term anywhere before it (HOOD 'If Mr. Tenev resigns …')
                continue
            if kind in ("forfeit", "forfeit_waived", "pay_cut", "forfeit_voluntary") and not _PERSON_RX.search(flat):
                continue                                          # a plan's own wording names no one
            if kind in ("forfeit", "forfeit_voluntary", "pay_cut", "retention", "forfeit_waived") and \
                    not re.search(_PAY_NOUN, flat, re.I):
                continue
            if kind == "retention" and (_NEW_HIRE_RX.search(flat) or not _GRANT_VERB_RX.search(flat) or _CITED_RX.search(flat[:m.start()])):
                continue                                          # z280: 'in accordance with the Retention Agreement' grants nothing
            if kind in ("forfeit", "forfeit_voluntary", "forfeit_waived") and _NEW_HIRE_RX.search(flat):
                continue                                          # z280: awards a new officer leaves at the last employer
            if kind == "pay_cut" and routine:
                continue                                          # a retiring / transitioning officer's terms, not a cut
            if kind == "forfeit" and re.search(r"\bsubject\s+to\s+forfeiture\b", flat, re.I):
                continue
            found[kind] = flat[:300]
            break                                                 # one kind per sentence: the most specific
    return [{"kind": k, "sentence": found[k], "v": PAY_V} for k in PAY_ORDER + ("conduct",) if k in found]


def pay_entry_ok(p):
    """z280: is a kept pay sentence ({kind, sentence, v}) still what this reader says it is? An entry kept by an older
    classifier (no v, or v < PAY_V) is read again from its own sentence - z277's first run kept terms as conduct (SNOW,
    CPRI, AXS …) - so nothing has to be fetched again to correct it. (A pay cut's whole-filing check can't be redone
    from one sentence; it is kept as read.) z292: a conduct sentence is judged again by today's conduct_hit whatever
    reader kept it (CPRI's 2026-02-24 8-K: 'The Reddien Employment Agreement defines “Cause” as …') - nothing fetched."""
    if not isinstance(p, dict) or not p.get("sentence") or not p.get("kind"):
        return False
    if p["kind"] == "conduct" and CONDUCT_RX.search(p["sentence"]) and not conduct_hit(p["sentence"]):
        return False                    # z292: judged again from its own sentence - 'defines “Cause” as … misconduct' is a term
    if (p.get("v") or 1) >= PAY_V:
        return True
    return p["kind"] in {x["kind"] for x in pay_502(p["sentence"], item=False)}


# --------------------------------------------------------------------------------------- z348: what an 8-K 3.01 says
# Item 3.01 is one box for three things: 'Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard;
# Transfer of Listing'. Every one was read as the first - a red flag, -6 in the management score and no new long for 30
# days in the bot - so Hilton and GM moving to Nasdaq, Kraft Heinz to the NYSE and Energy Transfer to the Texas Stock
# Exchange were 'a failure to meet a listing rule' (12-30: 14 of the 65 companies charged with it are worth over $900m).
_X301 = r"(?:NYSE\s+Texas|NYSE\s+American|NYSE\s+Arca|Texas\s+Stock\s+Exchange|TXSE|New\s+York\s+Stock\s+Exchange|NYSE|(?:The\s+)?Nasdaq(?:\s+(?:Global\s+Select|Global|Capital|Stock)\s+Market)?|Cboe|OTC\w*)"
_MISSED301 = re.compile(r"\b(?:not|no\s+longer|fail\w*\s+to\s+be)\s+in\s+compliance|non-?compliance|\bfail(?:s|ed|ure)?\s+to\s+(?:comply|satisfy|meet|maintain|timely|regain|file|hold)|"
                        r"did\s+not\s+(?:comply|satisfy|meet)|(?:below|less\s+than)\s+(?:the\s+)?(?:minimum\s+)?\$?1\.00|deficien\w+|Bid\s+Price\s+(?:Rule|Requirement)|"
                        r"802\.01[A-F]?|Rule\s+5(?:450|550|605|620|250|810)|delisting\s+(?:determination|proceedings)|proceedings\s+to\s+delist|suspend(?:ed)?\s+trading", re.I)
_MOVE301 = re.compile(rf"(?:voluntar\w+\s+(?:withdraw\w*|delist\w*|transfer\w*)|(?:withdraw\w*|transfer\w*|mov\w+|switch\w*)\s+(?:of\s+)?(?:the\s+|its\s+|those\s+)?(?:\w+\s+){{0,3}}?listings?)"
                      rf"[\s\S]{{0,900}}?\b(?:transfer|move|list|listing|trade|trading)\w*[\s\S]{{0,160}}?\b(?:to|on|with)\s+(?:the\s+)?({_X301})", re.I)
_TO301 = re.compile(rf"\b(?:transfer|mov(?:e|ing)|relocat\w+)\w*[\s\S]{{0,170}}?\bto\s+(?:the\s+|The\s+)?({_X301})", re.I)
_CURED301 = re.compile(r"regain(?:ed|s)?\s+compliance|(?:is|are|now)\s+(?:back\s+)?in\s+compliance|matter\s+is\s+now\s+closed", re.I)
_GONE301 = re.compile(r"\b(?:redemption|redeem\w*|matur\w+|exchange\s+offer|separat\w+\s+of\s+the\s+units)\b[\s\S]{0,400}?\b(?:notes|preferred|depositary|units|warrants|debentures|securities)\b", re.I)
_CLOSED301 = re.compile(r"\b(?:consummation|completion|closing|effective\s+time)\b[\s\S]{0,120}?\b(?:merger|acquisition|arrangement|transaction)", re.I)


def read_301(text):
    """z348: what an 8-K's Item 3.01 says -> {"kind", "to"?, "text"}. kind: 'missed' (a listing rule not met, a delisting -
    adverse), 'moves' (the company takes its listing to another exchange), 'cured' (back in compliance), 'redeemed' (a class
    of securities leaves), 'merger' (the listing ends with a completed deal), 'other' (none of these said: shown, not charged).
    A missed rule wins over a move: a company under $1.00 that goes to a lower market is still under $1.00."""
    hits = [m.start() for m in re.finditer(r"Item\s*3\.01", text or "", re.I)]
    sec = ""
    for st in hits:
        tail = text[st:st + 9000]
        end = re.search(r"\n\s*Item\s*\d\.\d\d|\bItem\s*(?:5\.0\d|7\.01|8\.01|9\.01)\b|\bSIGNATURES?\b", tail[10:])
        s = tail[: (end.start() + 10) if end else len(tail)]
        s = re.sub(r"^\s*Item\s*3\.01[\s\S]{0,40}?Notice\s+of\s+Delisting[\s\S]{0,140}?Standard\s*(?:[;,]?\s*Transfer\s+of\s+Listing)?\s*\.?", "", s, flags=re.I)
        if len(s) > len(sec):
            sec = s
    sec = re.sub(r"\s+", " ", sec).strip()
    if len(sec) < 40:
        return None

    def out(kind, m=None, **kw):
        at = m.start() if m else 0
        snt = next((x for x in _sentences(sec) if x and sec.find(x[:60]) <= at < sec.find(x[:60]) + len(x)), sec)
        return dict({"kind": kind, "text": snt[:300]}, **kw)
    miss, cured, move = _MISSED301.search(sec), _CURED301.search(sec), _MOVE301.search(sec)
    if cured and (not miss or re.search(r"has\s+regained|have\s+regained|had\s+regained|matter\s+is\s+now\s+closed", sec, re.I)):
        return out("cured", cured)
    if miss and not (_CLOSED301.search(sec) and re.search(r"right\s+to\s+receive|Form\s+25", sec)):
        return out("missed", miss)
    if move:
        x = re.sub(r"\s+", " ", (_TO301.search(sec) or move).group(1)).strip()
        return out("moves", move, to={"TXSE": "Texas Stock Exchange", "NEW YORK STOCK EXCHANGE": "NYSE"}.get(x.upper(), re.sub(r"^The\s+", "", x)))
    if _CLOSED301.search(sec):
        return out("merger", _CLOSED301.search(sec))
    if _GONE301.search(sec):
        return out("redeemed", _GONE301.search(sec))
    return out("other")


# --------------------------------------------------------------------------------------- 10-Q / 10-K XBRL instance
def periodic_list(sub, today, days=400):
    """[(filed, acc, doc, form, report)] the 10-Q / 10-K filings, newest first."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    rows = [(fd, acc, doc, form, rd) for form, fd, acc, doc, rd in zip(r.get("form") or [], r.get("filingDate") or [],
                                                                       r.get("accessionNumber") or [], r.get("primaryDocument") or [],
                                                                       r.get("reportDate") or [""] * len(r.get("form") or []))
            if form in ("10-Q", "10-K") and fd >= cut]
    return sorted(rows, reverse=True)


def instance_name(doc):
    """'nvda-20261025.htm' -> 'nvda-20261025_htm.xml' (EDGAR's extracted instance of an inline-XBRL filing)."""
    d = str(doc or "").split("/")[-1]
    return re.sub(r"\.html?$", "", d, flags=re.I) + "_htm.xml" if re.search(r"\.html?$", d, re.I) else None


HEAD = {"Revenues": "revenue", "RevenueFromContractWithCustomerExcludingAssessedTax": "revenue",
        "RevenueFromContractWithCustomerIncludingAssessedTax": "revenue", "GrossProfit": "grossProfit",
        "OperatingIncomeLoss": "operatingIncome", "NetIncomeLoss": "netIncome", "EarningsPerShareDiluted": "epsDiluted",
        "ResearchAndDevelopmentExpense": "rnd", "NetCashProvidedByUsedInOperatingActivities": "operatingCashFlowYtd",
        "PaymentsForRepurchaseOfCommonStock": "buybackCashYtd", "StockRepurchasedDuringPeriodShares": "buybackShares",
        "StockRepurchasedDuringPeriodValue": "buybackValue", "CommonStockDividendsPerShareDeclared": "dps",
        "ShareBasedCompensation": "sbcYtd", "IncomeTaxExpenseBenefit": "tax"}
INST = {"CashAndCashEquivalentsAtCarryingValue": "cash", "LongTermDebtNoncurrent": "longTermDebt", "LongTermDebt": "longTermDebtTotal",
        "StockholdersEquity": "equity", "InventoryNet": "inventory", "AccountsReceivableNetCurrent": "receivables",
        "StockRepurchaseProgramRemainingAuthorizedRepurchaseAmount1": "buybackLeft",
        "RevenueRemainingPerformanceObligation": "rpo", "PurchaseObligation": "purchaseObligations",
        "UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount": "purchaseObligations"}
REV = set(k for k, v in HEAD.items() if v == "revenue")
SPLIT_AXES = {"ProductOrServiceAxis": "product", "StatementBusinessSegmentsAxis": "segment", "StatementGeographicalAxis": "region"}
TEXT = {"SubsequentEventsTextBlock": "subsequentEvents", "CommitmentsAndContingenciesDisclosureTextBlock": "contingencies",
        "LegalMattersAndContingenciesTextBlock": "legal", "ConcentrationRiskDisclosureTextBlock": "concentrationNote"}
ARR = {"TrdArrIndName": "name", "TrdArrIndTitle": "title", "TrdArrAdoptionDate": "adopted", "TrdArrTerminationDate": "terminated",
       "TrdArrExpirationDate": "expires", "TrdArrSecuritiesAggAvailAmt": "shares", "TrdArrDuration": "days",
       "Rule10b51ArrAdoptedFlag": "rule10b5Adopted", "Rule10b51ArrTrmntdFlag": "rule10b5Terminated",
       "NonRule10b51ArrAdoptedFlag": "nonRuleAdopted", "NonRule10b51ArrTrmntdFlag": "nonRuleTerminated"}


# z289 (#21 Business Web continued: segments): since the 2024 segment rule (ASU 2023-07) segment revenue is tagged with
# two dimensions - the segment and ConsolidationItemsAxis = 'operating segments' (Apple FY2026, NVIDIA, Uber, Caterpillar)
# - which the reader skipped (Apple's FY2026 split had no segments); labels came from member names ('I Phone',
# 'Wearables Homeand Accessories', 'CN') - now from the filing's own label file (<base>_lab.xml), country codes by name;
# parts sit under their parent (NVIDIA's Compute + Networking = Data Center; Apple's iPhone + Mac + iPad + Wearables =
# Product) instead of beside it. PERIODIC_VER 2: the splits on file are read again (fetch_sec, a budget of their own).
PERIODIC_VER = 2
LABELS_V = 2          # z292: a report read without labels (no _lab.xml - Donnelley's carry them inside the .xsd) is read once more
SEG_CONSOLIDATION = {"OperatingSegmentsMember", "ReportableSegmentAggregationBeforeOtherOperatingSegmentMember"}
COUNTRY = {"US": "United States", "CN": "China", "TW": "Taiwan", "JP": "Japan", "KR": "South Korea", "IN": "India",
           "DE": "Germany", "GB": "United Kingdom", "FR": "France", "CA": "Canada", "MX": "Mexico", "BR": "Brazil", "IE": "Ireland",
           "NL": "Netherlands", "CH": "Switzerland", "SG": "Singapore", "HK": "Hong Kong", "AU": "Australia", "IT": "Italy",
           "ES": "Spain", "SE": "Sweden", "IL": "Israel", "MY": "Malaysia", "VN": "Vietnam", "TH": "Thailand", "PH": "Philippines",
           "ID": "Indonesia", "BE": "Belgium", "DK": "Denmark", "NO": "Norway", "FI": "Finland", "AT": "Austria", "PL": "Poland",
           "TR": "Turkey", "SA": "Saudi Arabia", "AE": "United Arab Emirates", "ZA": "South Africa", "AR": "Argentina", "CL": "Chile",
           "CO": "Colombia", "PE": "Peru", "NZ": "New Zealand", "LU": "Luxembourg", "PR": "Puerto Rico", "RU": "Russia", "BM": "Bermuda",
           "KY": "Cayman Islands", "QA": "Qatar", "KW": "Kuwait", "EG": "Egypt", "NG": "Nigeria", "PT": "Portugal", "GR": "Greece",
           "CZ": "Czech Republic", "HU": "Hungary", "RO": "Romania"}


def lab_labels(xml_bytes):
    """A filing's label file (<base>_lab.xml) -> {element local name: label}: the terse label first, then the standard
    one, then the verbose one; ' [Member]' / ' [Axis]' / ' [Domain]' dropped ('aapl_IPhoneMember' -> 'iPhone',
    'country_US' -> 'U.S.'). z292: also a schema (<base>.xsd) that carries its linkbases inside it - the label link is
    read, the presentation / calculation / definition links beside it are not (each link's xlink labels are its own)."""
    root = ET.fromstring(xml_bytes)
    xl = "{http://www.w3.org/1999/xlink}"
    links = [el for el in root.iter() if _ln(el.tag) == "labelLink"] or [root]

    def rank(role):
        return 0 if role.endswith("/terseLabel") else 1 if role.endswith("/role/label") else 2 if role.endswith("/verboseLabel") else 9
    best = {}
    for link in links:
        locs, labs, arcs = {}, {}, []
        for el in link.iter():
            ln = _ln(el.tag)
            if ln == "loc":
                frag = (el.get(xl + "href") or "").split("#")[-1]
                locs[el.get(xl + "label")] = frag.split("_", 1)[1] if "_" in frag else frag
            elif ln == "label":
                labs.setdefault(el.get(xl + "label"), []).append((el.get(xl + "role") or "", "".join(el.itertext()).strip()))
            elif ln == "labelArc":
                arcs.append((el.get(xl + "from"), el.get(xl + "to")))
        for fr, to in arcs:
            name = locs.get(fr)
            for role, text in labs.get(to, []) if name else []:
                r = rank(role)
                if r < 9 and text and (name not in best or r < best[name][0]):
                    best[name] = (r, text)
    return {k: re.sub(r"\s*\[(?:Member|Axis|Domain|Line Items|Table|Abstract)\]\s*$", "", v[1]).strip() for k, v in best.items()}


def schema_ref(xml_bytes):
    """The instance's schemaRef ('nvda-20261026.xsd') - the label file is '<base>_lab.xml' next to it."""
    m = re.search(rb'schemaRef[^>]*?href="([^"]+)"', xml_bytes[:20000] if isinstance(xml_bytes, (bytes, bytearray)) else str(xml_bytes)[:20000].encode())
    return m.group(1).decode("utf-8", "replace") if m else None


def lab_name(schema):
    """'aapl-20260926.xsd' -> 'aapl-20260926_lab.xml' (None for a schema on another host)."""
    s = str(schema or "")
    if not s or "/" in s or not s.lower().endswith(".xsd"):
        return None
    return s[:-4] + "_lab.xml"


def _member_label(m, labels=None):
    full = m or ""
    m = full.split(":")[-1]
    if labels and labels.get(m):
        x = labels[m]
        return x.title() if x.isupper() and len(x) > 4 else x      # 'UNITED STATES' -> 'United States'; 'U.S.' stays
    if full.startswith("country:") and m in COUNTRY:
        return COUNTRY[m]
    m = re.sub(r"Member$", "", m)
    m = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", m)
    return m.strip()


def _nest(rows, tol=0.0001):
    """Parts under their parent: a row whose value is the sum of two or more smaller rows is their parent - the parts get
    'in' (the parent's label), the parent 'parts' (how many); the largest set of parts wins. The sum must match to 0.01 %
    (a filing's parts add up exactly; Apple's Europe + Japan + Rest of Asia Pacific come within 0.15 % of Americas by
    chance). A 'Total …' row is marked total."""
    from itertools import combinations
    rows = sorted(rows, key=lambda r: -(r.get("value") or 0))
    for i, a in enumerate(rows):
        va = a.get("value") or 0
        if va <= 0 or a.get("in"):
            continue
        cand = [r for r in rows[i + 1:] if not r.get("in") and not r.get("parts") and 0 < (r.get("value") or 0) < va]
        found = None
        for k in range(min(len(cand), 10), 1, -1):
            for combo in combinations(cand, k):
                if abs(sum(r["value"] for r in combo) - va) <= max(tol * va, 1.0):     # exact to the filing's rounding
                    found = combo
                    break
            if found:
                break
        if found:
            a["parts"] = len(found)
            for r in found:
                r["in"] = a["label"]
    for r in rows:
        if re.match(r"total\b", str(r.get("label") or ""), re.I):
            r["total"] = True
    return rows


def _days_between(a, b):
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return None


def instance_facts(xml_bytes):
    """z354: the plain numbers of a 10-Q / 10-K's own XBRL - us-gaap, no axis (the whole registrant, not a segment, a class or
    a subsidiary) - the way the SEC's company facts list them: [(concept, unit, start or None, end, value)]."""
    root = ET.fromstring(xml_bytes)
    ctx, unit = {}, {}
    for c in root:
        ln = _ln(c.tag)
        if ln == "context":
            if _all(c, "explicitMember") or _all(c, "typedMember"):
                continue
            end = _txt(c, "endDate") or _txt(c, "instant")
            if end:
                ctx[c.get("id")] = ((_txt(c, "startDate") or "")[:10] or None, end[:10])
        elif ln == "unit":
            over = _all(c, "unitDenominator")
            top = [m for m in _all(c, "measure") if not over or m not in _all(over[0], "measure")]
            name = lambda ms: "*".join((m.text or "").strip().split(":")[-1] for m in ms)      # noqa: E731
            unit[c.get("id")] = name(top) + ("/" + name(_all(over[0], "measure")) if over else "")
    out, seen = [], set()
    for x in root:
        if "/us-gaap/" not in x.tag or x.get("contextRef") not in ctx or not x.get("unitRef"):
            continue
        v = _num((x.text or "").strip())
        key = (_ln(x.tag), unit.get(x.get("unitRef")), *ctx[x.get("contextRef")])
        if v is not None and key[1] and key not in seen:
            seen.add(key)
            out.append((*key, v))
    return out


def parse_instance(xml_bytes, excerpt=700, labels=None):
    """An XBRL instance (10-Q / 10-K) -> the digest the app and the bot read:
    {form, period, fy, fp, shares, quarter{...}, prior{...} (same quarter a year earlier), balance{...}, split{axis:
    [{label, value, prior, yoy, share, in? (its parent), parts? (a parent's count)}]}, concentration[{customer, pct, of}],
    plans[{name, title, adopted|terminated, expires, shares, rule}], text{subsequentEvents, legal, ...}, schema, labels}.
    labels (z289): the filing's label file read by lab_labels - member names become the filing's own words."""
    root = ET.fromstring(xml_bytes)
    ctx = {}
    for c in root:
        if _ln(c.tag) != "context":
            continue
        cid = c.get("id")
        st = _txt(c, "startDate")
        en = _txt(c, "endDate")
        ins = _txt(c, "instant")
        dims = {}
        for m in _all(c, "explicitMember"):
            dims[_ln(m.get("dimension", "")).split(":")[-1] or m.get("dimension", "").split(":")[-1]] = (m.text or "").strip()
        for m in _all(c, "typedMember"):
            ax = (m.get("dimension") or "").split(":")[-1]
            v = " ".join((x.text or "").strip() for x in m.iter() if (x.text or "").strip())
            dims[ax] = v
        ctx[cid] = {"start": st[:10] or None, "end": (en or ins)[:10] or None, "instant": bool(ins), "dims": dims}
    dei = {}
    facts = []
    for f in root:
        ln = _ln(f.tag)
        cref = f.get("contextRef")
        if not cref or cref not in ctx:
            continue
        if ln in ("DocumentType", "DocumentPeriodEndDate", "DocumentFiscalYearFocus", "DocumentFiscalPeriodFocus",
                  "EntityRegistrantName", "EntityCommonStockSharesOutstanding", "TradingSymbol"):
            dei.setdefault(ln, (f.text or "").strip())
            continue
        if ln in HEAD or ln in INST or ln in TEXT or ln in ARR or ln == "ConcentrationRiskPercentage1":
            facts.append((ln, cref, (f.text or "").strip() if ln not in TEXT else "".join(f.itertext()).strip()))
    period = (dei.get("DocumentPeriodEndDate") or "")[:10]
    if not re.match(r"\d{4}-\d{2}-\d{2}$", period):
        ends = sorted({c["end"] for c in ctx.values() if c["end"]})
        period = ends[-1] if ends else None
    form = dei.get("DocumentType") or ""
    if form:
        q_len = (80, 100) if form.upper().startswith("10-Q") else (350, 380)
    else:                                       # z289: no DocumentType - a quarter when a ~90-day context ends on the period
        q_len = (80, 100) if any(c["end"] == period and c["start"] and 80 <= (_days_between(c["start"], c["end"]) or 0) <= 100
                                 for c in ctx.values()) else (350, 380)

    def is_main(c):          # the reporting period: a quarter (10-Q) or a year (10-K) ending on the period date
        n = _days_between(c["start"], c["end"]) if c["start"] else None
        return (not c["instant"]) and c["end"] == period and n is not None and q_len[0] <= n <= q_len[1]

    def is_prior(c):
        n = _days_between(c["start"], c["end"]) if c["start"] else None
        e = _days_between(c["end"], period) if c["end"] else None
        return (not c["instant"]) and n is not None and q_len[0] <= n <= q_len[1] and e is not None and 350 <= e <= 380

    def is_ytd(c):
        return (not c["instant"]) and c["end"] == period and c["start"] is not None
    quarter, prior, ytd, bal = {}, {}, {}, {}
    split = {}
    conc, plans, text = [], {}, {}
    for ln, cref, v in facts:
        c = ctx[cref]
        dims = c["dims"]
        if ln in TEXT and not dims:
            t = html_text(v)
            if t and TEXT[ln] not in text:
                text[TEXT[ln]] = t[:excerpt] + ("…" if len(t) > excerpt else "")
            continue
        if ln in ARR:
            who = dims.get("IndividualAxis") or "_"
            p = plans.setdefault(who, {})
            key = ARR[ln]
            if key in ("adopted", "terminated", "expires"):
                p[key] = _mdy(v) or (_long_date(v) if v else None) or v[:20]
            elif key in ("shares", "days"):
                p[key] = _num(v)
            elif key.endswith(("Adopted", "Terminated")):
                if v.lower() in ("true", "1"):
                    p.setdefault("flags", []).append(key)
            else:
                p[key] = v[:120]
            ax = dims.get("TradingArrangementAxis") or ""
            if ax:
                p["arr"] = _member_label(ax, labels)
            continue
        if ln == "ConcentrationRiskPercentage1":
            pct = _num(v)
            if pct is None:
                continue
            pct = pct * 100 if pct <= 1.0 else pct
            cust = dims.get("MajorCustomersAxis") or dims.get("ConcentrationRiskByTypeAxis")
            of = dims.get("ConcentrationRiskByBenchmarkAxis") or ""
            if not (is_main(c) or (c["instant"] and c["end"] == period)):
                continue
            conc.append({"customer": _member_label(cust, labels) if cust else "", "of": _member_label(of, labels), "pct": round(pct, 2)})
            continue
        x = _num(v)
        if x is None:
            continue
        if ln in INST:
            if c["instant"] and c["end"] == period and not dims:
                bal.setdefault(INST[ln], x)
            continue
        key = HEAD[ln]
        if not dims:
            if is_main(c):
                quarter.setdefault(key, x)
            elif is_prior(c):
                prior.setdefault(key, x)
            elif key.endswith("Ytd") and is_ytd(c):
                ytd[key] = max(ytd.get(key, x), x) if key != "buybackCashYtd" else max(ytd.get(key, x), x)
            continue
        if ln in REV and dims:
            d1 = dict(dims)
            if len(d1) == 2 and "StatementBusinessSegmentsAxis" in d1 and str(d1.get("ConsolidationItemsAxis") or "").split(":")[-1] in SEG_CONSOLIDATION:
                d1.pop("ConsolidationItemsAxis")         # z289: the segment, tagged with 'operating segments' (ASU 2023-07)
            if len(d1) != 1:
                continue
            ax, mem = next(iter(d1.items()))
            kind = SPLIT_AXES.get(ax)
            if not kind:
                continue
            row = split.setdefault(kind, {}).setdefault(mem, {"label": _member_label(mem, labels)})
            if is_main(c):
                row.setdefault("value", x)
            elif is_prior(c):
                row.setdefault("prior", x)
    for k in ("operatingCashFlowYtd", "buybackCashYtd", "sbcYtd"):
        if k in ytd:
            quarter[k] = ytd[k]
    rev = quarter.get("revenue")
    if rev and quarter.get("grossProfit") is not None:
        quarter["grossMargin"] = round(quarter["grossProfit"] / rev * 100, 2)
    if rev and quarter.get("operatingIncome") is not None:
        quarter["operatingMargin"] = round(quarter["operatingIncome"] / rev * 100, 2)
    if rev and prior.get("revenue"):
        quarter["revenueYoY"] = round((rev / prior["revenue"] - 1) * 100, 2)
    sp = {}
    for kind, rows in split.items():
        lst = [r for r in rows.values() if r.get("value") is not None]
        for r in lst:
            if r.get("prior"):
                r["yoy"] = round((r["value"] / r["prior"] - 1) * 100, 2)
            if rev:
                r["share"] = round(r["value"] / rev * 100, 2)
        if lst:
            sp[kind] = _nest(sorted(lst, key=lambda r: -r["value"])[:12])
    pl = []
    for who, p in plans.items():
        if not p.get("name") and who == "_":
            continue
        p.setdefault("name", _member_label(who, labels))
        p["action"] = "terminated" if p.get("terminated") or any("Terminated" in f for f in p.get("flags") or []) else "adopted"
        p["rule"] = "non-Rule 10b5-1" if any(f.startswith("nonRule") for f in p.get("flags") or []) else "Rule 10b5-1"
        p.pop("flags", None)
        p["key"] = name_key(p["name"])
        pl.append(p)
    uniq = {}
    for c in conc:
        uniq[(c["customer"], c["of"])] = c
    shares = _num(dei.get("EntityCommonStockSharesOutstanding"))
    return {"form": form, "period": period, "fy": dei.get("DocumentFiscalYearFocus"), "fp": dei.get("DocumentFiscalPeriodFocus"),
            "company": dei.get("EntityRegistrantName"), "shares": shares, "quarter": quarter, "prior": prior, "balance": bal,
            "split": sp, "concentration": sorted(uniq.values(), key=lambda c: -c["pct"])[:12],
            "plans": sorted(pl, key=lambda p: p.get("adopted") or p.get("terminated") or "")[:30], "text": text,
            "schema": schema_ref(xml_bytes), "labels": bool(labels)}


# ------------------------------------------------------------------------------------------- leadership timeline
# z265: ONE PERSON, TWO SPELLINGS - ASKED, NOT GUESSED. The 8-K, the Form 4 and the 10-Q write one person's name in
# different ways ('J. E. Davis' / 'James E. Davis' at DGX, 'Vlad Tenev' / 'Vladimir Tenev' at HOOD, 'Ms. Girshick' /
# 'Birgit Girshick' at CRL), and name_key() keeps them apart: 9 companies showed their CEO twice on 12-22. Two keys of
# one company whose names could be one person (the same last name; first names equal, an initial, a nickname, or one
# going by a middle name; no two different generational suffixes; never two different SEC filer numbers) go to Review
# as a question (leadership 'ask' -> data/sec/same_person/open.json -> the Market Wrap's feed -> the app's Review hub).
# The answer comes back through XTRAPP (pipeline/people_review.py -> data/sec/same_person/decisions.json): 'same'
# merges the two (one row, every spelling kept in 'aka'), 'different' keeps them apart; neither is asked again.
# Nothing is merged without an answer: one Form 4 filer number is not one person (a joint filing gives a trust, a fund
# and the people behind it one number - TEM, ICE, TSLA on 12-22); two different filer numbers are never asked.
NICK = {}
for _g in ("vladimir vlad", "james jim jimmy jamie", "william bill will billy", "robert bob rob bobby", "michael mike mick",
           "david dave", "daniel dan danny", "thomas tom tommy", "joseph joe joey", "christopher chris", "stephen steve",
           "steven steve", "matthew matt", "mathew matt", "andrew andy drew", "anthony tony", "richard rick rich dick",
           "edward ed eddie ted ned", "theodore ted teddy", "kenneth ken kenny", "ronald ron ronnie", "donald don",
           "gregory greg", "jeffrey jeff", "jeffery jeff", "geoffrey geoff", "jonathan jon", "john jack johnny",
           "patrick pat", "patricia pat patty tricia", "katherine kate kathy katie", "catherine cathy kate cate",
           "kathryn kate kathy", "elizabeth liz beth betsy libby", "susan sue susie", "jennifer jen jenny",
           "alexander alex", "alexandra alex", "samuel sam", "samantha sam", "benjamin ben", "nicholas nick",
           "charles charlie chuck chip", "henry hank harry", "margaret peggy meg maggie", "lawrence larry",
           "laurence larry", "eugene gene", "frederick fred", "frederic fred", "francis frank", "franklin frank",
           "gerald jerry", "terrence terry", "terence terry", "timothy tim", "philip phil", "phillip phil", "raymond ray",
           "walter walt", "harold hal harry", "arthur art", "alan al", "allen al", "albert al", "nathan nate",
           "nathaniel nate", "zachary zach", "douglas doug", "mitchell mitch", "vincent vince", "russell russ",
           "stanley stan", "leonard len", "rebecca becky", "deborah deb debbie", "barbara barb", "pamela pam",
           "cynthia cindy", "christine chris", "christina chris tina", "victoria vicky", "jacqueline jackie",
           "judith judy", "joshua josh", "jacob jake", "kristopher kris", "randall randy", "abraham abe", "louis lou",
           "dennis denny", "maximilian max", "maxwell max", "tobias toby", "rodney rod", "roderick rod", "valerie val"):
    for _w in _g.split():
        NICK.setdefault(_w, set()).update(_g.split())
_HON = {"mr", "ms", "mrs", "dr", "miss", "sir", "prof"}
_GEN = {"jr", "sr", "ii", "iii", "iv", "v"}
_DEG = {"md", "phd", "cpa", "esq", "ttee", "trustee", "cfa", "jd", "mba"}
_ENTITY_NAME = re.compile(r"\b(?:trust|llc|l\.?p|lp|inc|corp|corporation|co|company|partners|partnership|fund|capital|"
                          r"holdings?|foundation|estate|ltd|limited|gst|f/b/o|fbo|c/o|u/t/a|u/a|investments?|group|"
                          r"associates|management|ventures|advisors|family)\b", re.I)


def _name_parts(name):
    """'Robert E. Moritz, Jr.' -> (['robert', 'e'], 'moritz', ['jr']); 'Ms. Girshick' -> ([], 'girshick', [])."""
    t = re.sub(r"[^A-Za-z\s\-']", " ", str(name or "")).replace("'", "")
    toks = [w for w in t.split() if w]
    low = [w.lower() for w in toks]
    gen = [w for w in low if w in _GEN]
    toks = [w for w in low if w not in _GEN and w not in _DEG and w not in _HON]
    if not toks:
        return [], "", gen
    return toks[:-1], toks[-1], gen


def _given_ok(a, b):
    def tok(x, y):
        if x == y:
            return "the same first name"
        if len(x) == 1 or len(y) == 1:
            return "an initial" if x[0] == y[0] else None
        return "a nickname" if y in NICK.get(x, ()) else None
    if not a or not b:
        return "one is written with the last name only"
    w = tok(a[0], b[0])
    if w:
        for x, y in zip(a[1:], b[1:]):              # middle names, where both have one, agree
            if not tok(x, y):
                return None
        return w
    if (len(a[0]) > 1 and a[0] in b[1:]) or (len(b[0]) > 1 and b[0] in a[1:]):
        return "one goes by a middle name"
    return None


def same_person_hint(n1, n2, o1=None, o2=None):
    """Why two names of one company could be one person - or None. Never for a trust / company / fund.
    z394: o1 / o2 'unsure': which word is the last name isn't settled ('Chen Yu') - then both ways count."""
    if not n1 or not n2 or _ENTITY_NAME.search(n1) or _ENTITY_NAME.search(n2) or person_names.is_entity(n1) or person_names.is_entity(n2):
        return None

    def ways(n, o):
        g, l, s = _name_parts(n)
        return [(g, l, s)] + ([(g[1:] + [l], g[0], s)] if o == "unsure" and g else [])
    for g1, l1, s1 in ways(n1, o1):
        for g2, l2, s2 in ways(n2, o2):
            if not l1 or l1 != l2 or len(l1) < 2:
                continue
            if s1 and s2 and set(s1) != set(s2):
                continue                              # 'II' and 'III': father and son
            why = _given_ok(g1, g2)
            if why:
                return why
    return None


def _pair_id(a, b):
    return "+".join(sorted((a, b)))


def _aliases(same):
    """raw key -> the key it is merged into: the pairs a human answered 'same' in Review. The kept key: the one with
    more name parts, then the longer, then the first."""
    parent = {}

    def find(k):
        while parent.get(k, k) != k:
            k = parent[k]
        return k

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            keep = sorted((ra, rb), key=lambda k: (-len(k.split("-")), -len(k), k))[0]
            parent[ra] = parent[rb] = keep
            parent.setdefault(keep, keep)
    for a, b in same or []:
        if a and b:
            union(a, b)
    return {k: find(k) for k in list(parent) if find(k) != k}


LEX = None                 # z394: the name lexicon (data/sec/names/lexicon.json), read once


def name_rows(events, f4, f144, plans=None, s13=None):
    """z394: every person's name in one company's filings -> [(as filed, form, SEC filer number, name key)] for person_names.company."""
    out = [(e.get("name"), "8-K", None, e.get("key") or name_key(e.get("name"))) for e in events or []]
    out += [(t.get("owner"), "Form 4", t.get("ownerCik"), name_key(t.get("owner"))) for t in f4 or []]
    out += [(x.get("seller"), "Form 144", x.get("sellerCik"), name_key(x.get("seller"))) for x in f144 or []]
    out += [(pl.get("name"), "10-Q", None, pl.get("key") or name_key(pl.get("name"))) for pl in plans or []]
    out += [(x.get("name"), "13D/G", x.get("cik"), name_key(x.get("name"))) for x in s13 or [] if "IN" in str(x.get("type") or "").split("/")]
    return out


def company_order(rows, same=None, said=None, lex=None):
    """z394: person_names.company with the lexicon on file and the pairs Review merged."""
    global LEX
    if lex is None:
        LEX = lex = LEX or person_names.load()
    return person_names.company(rows, lex, said=said, same=_aliases(same))


def assumed_people(people, order, apart=None):
    """z394: a last name alone ('Stedke' in a 10-Q, 'Mr. Burgess') is the one person with that last name at the company - or, with the
    same SEC filer number, the one whose name holds the word ('Katy', 'Katy Chen'). -> {its key: that person's key}. Not with two of
    them, not with one whose last name isn't settled, not against a 'Different people'."""
    last, done, out = order["last"], {_pair_id(a, b) for a, b in apart or [] if a and b}, {}
    full = [(k, p) for k, p in people.items() if not person_names.bare(p.get("name")) and not person_names.is_entity(p.get("name")) and p.get("roles")]
    for k, p in people.items():
        w = person_names.bare(p.get("name"))
        if not w or not p.get("roles"):
            continue
        hit = {k2 for k2, _p in full if str(last.get(k2) or "").split(" ")[-1:] == [w]}
        if any(w in k2.split("-") for k2, _p in full if k2 not in last):
            continue
        if not hit and p.get("cik"):
            hit = {k2 for k2, p2 in full if w in k2.split("-") and str(p2.get("cik")) == str(p["cik"])}
        if len(hit) == 1:
            k2 = hit.pop()
            if _pair_id(k, k2) not in done and not (p.get("cik") and people[k2].get("cik") and str(p["cik"]) != str(people[k2]["cik"])):
                out[k] = k2
    return out


def one_number(people, apart=None):
    """z394: pairs with one SEC filer number whose names fit ('Dan Rogers' and 'Daniel Mark Rogers'). They help to tell which word is the
    last name, and the question says so ("number"); z265's rule stays: nothing is merged without an answer (a joint filing gives a
    trust, a fund and the people behind it one number)."""
    done = {_pair_id(a, b) for a, b in apart or [] if a and b}
    items, out = [(k, p) for k, p in sorted(people.items()) if p.get("cik")], []
    for i, (ka, a) in enumerate(items):
        for kb, b in items[i + 1:]:
            if str(a["cik"]) == str(b["cik"]) and _pair_id(ka, kb) not in done and same_person_hint(
                    a.get("name"), b.get("name"), a.get("order"), b.get("order")):
                out.append([ka, kb])
    return out


def ask_again(asked, order):
    """z394: which answered pairs go back to Review, and why. asked: {pair id: {answer, at, names}} - answered on a card from before
    z394, which showed a name the wrong way round or didn't say that one was only a last name."""
    out = {}
    for pid, r in (asked or {}).items():
        why = []
        for k, n in zip(pid.split("+"), sorted_names(pid, r.get("names"))):
            w = person_names.bare(n) if n else (k if "-" not in k else None)
            low = [x for _r, x in person_names.split(n)["words"]] if n else []
            last = str(order["last"].get(k) or "").split(" ")[-1]
            if w:
                why.append(f"'{n or w.title()}' alone is not specific enough")
            elif last and len(low) > 1 and low[-1] != last and last in low:
                why.append(f"the card said '{n}', the last name is {last.title()}")
            elif not last and len(low) > 1 and not person_names.is_entity(n):
                why.append(f"it isn't settled which word of '{n}' is the last name")
        if why:
            out[pid] = dict(r, why=" and ".join(why))
    return out


def sorted_names(pid, names):
    """A pair's names in the order of its keys (the question's a and b are); [None, None] when they weren't kept."""
    ks, ns = pid.split("+"), list(names or [None, None])[:2]
    if len(ns) == 2 and all(ns) and name_key(ns[0]) != ks[0] and name_key(ns[0]) == ks[1]:
        ns.reverse()
    return ns


def leadership_timeline(events, f4, f144, plans=None, today=None, entity=None, same=None, apart=None, vague=None, asked=None, said=None, s13=None):
    """One company's leadership, built from its filings (_leadership). z265: same / apart - [key, key] pairs a human answered in
    Review (one person / two); 'ask' - the pairs still open.
    z394: every name first name first (company_order), an unsettled one as filed, with "order": 'unsure'. A last name alone counts as the one person who has it ("assumed" on that person)
    and is still asked, with that said on the card, unless Review answered 'Not specific enough' (vague). asked - pairs answered before
    z394: those whose card had a name the wrong way round or only a last name are asked once more ("again": the answer they have,
    which keeps counting). "names": {"shown": {as filed: first name first}, "last": {...}, "unsure": {...}} for the caller."""
    rows, args = name_rows(events, f4, f144, plans, s13), (events, f4, f144, plans, today, entity)
    order = company_order(rows, same, said)
    raw = _leadership(*args, None, order)["people"]
    known, pairs = one_number(raw, apart), list(same or [])
    if known:
        order = company_order(rows, pairs + known, said)
    out = _leadership(*args, pairs, order)
    guess = assumed_people(out["people"], order, apart)
    ask = same_person_questions(out["people"], pairs, list(apart or []) + list(vague or []), guess)
    for q in ask:
        if [q["a"]["key"], q["b"]["key"]] in known:
            q["number"] = True
    again = ask_again(asked, order)
    if again:
        for q in same_person_questions(raw, None, None, assumed_people(raw, order), only=set(again)):
            ask.append(dict(q, again={k: again[q["id"]].get(k) for k in ("answer", "at", "why")}))
    if guess:
        was = {k: (out["people"][k].get("name"), sorted({r.get("source") for r in out["people"][k]["roles"] if r.get("source")})) for k in guess}
        out = _leadership(*args, pairs + [[k, k2] for k, k2 in guess.items()], order)
        for k, k2 in guess.items():
            p = out["people"].get(_aliases(pairs + [[k, k2]]).get(k2, k2))
            if p:
                p.setdefault("assumed", []).append({"said": was[k][0], "in": was[k][1]})
    if ask:
        out["ask"] = sorted(ask, key=lambda q: q["id"])
    out["names"] = order
    return out


def _leadership(events, f4, f144, plans, today, entity, same, order):
    """8-K 5.02 events lead; Form 4 titles, Form 144 relationships and 10-Q plan titles fill in who holds what when no 8-K says so.
    events: [{name, key, action, titles[], interim, effective, acc, filed}] (8-K)
    f4:     [{owner, ownerCik?, role, date, acc}] (Form 4 rows)
    f144:   [{seller, sellerCik, relationship[], filed, acc}] (Form 144)
    -> {people: {key: {name, last?, order?, cik, roles[{title, kind, status, start, end, source, acc, endInferred?}], events[...],
                       sold144{n, shares, value, last}, form4{first, last, titles[]}, aka[]?}}, changes[...]}"""
    people = {}
    alias = _aliases(same)
    K = lambda k: alias.get(k, k)                    # noqa: E731 - z265: a merged key -> the kept one
    merged = set(alias.values())
    shown = lambda n: order["shown"].get(str(n)) or display_name(n)                  # noqa: E731 - z394: first name first

    spellings = {}                                   # z265: a merged person's names, as filed

    def person(key, name, cik=None):
        p = people.setdefault(key, {"name": name, "cik": cik, "roles": [], "events": []})
        if cik and not p.get("cik"):
            p["cik"] = cik
        if name and (len(name) > len(p.get("name") or "") and not name.isupper()):
            p["name"] = name
        if key in merged and name:
            spellings.setdefault(key, set()).add(name)
        return p
    open_roles = {}            # (title) -> [(key, role)] currently held
    changes = []
    for e in sorted(events or [], key=lambda e: (e.get("effective") or e.get("filed") or "", e.get("acc") or "")):
        e = dict(e, key=K(e["key"]), name=shown(e["name"]))
        p = person(e["key"], e["name"])
        p["events"].append({k: e.get(k) for k in ("action", "titles", "effective", "filed", "acc", "interim")})
        eff = e.get("effective") or e.get("filed")
        titles = e.get("titles") or []
        if e["action"] in ("appointed", "elected", "reinstated"):
            for t in titles:
                base = base_title(t)
                if not t.startswith("Interim") and base in UNIQUE:
                    for k2, r2 in list(open_roles.get(base, [])) + list(open_roles.get("Interim " + base, [])):
                        if k2 != e["key"] and r2["status"] != "former":
                            r2.update(end=eff, status="former", endInferred=True, endNote=f"{people[k2]['name']} succeeded by {e['name']} ({e['action']} {eff})")
                        elif k2 == e["key"] and r2["status"] != "former" and r2["title"].startswith("Interim"):
                            r2.update(end=eff, status="former", endInferred=True,       # z265: DLTR's Creedon - interim, then CEO
                                      endNote=f"{e['name']} made permanent ({e['action']} {eff})")
                    open_roles[base] = [(k, r) for k, r in open_roles.get(base, []) if r["status"] != "former"]
                    open_roles["Interim " + base] = []
                cur = next((r for r in p["roles"] if r["title"] == t and r["status"] != "former"), None)
                if cur:
                    continue
                r = {"title": t, "kind": kind_of(t), "status": "interim" if t.startswith("Interim") else "current", "start": eff,
                     "end": None, "source": "8-K", "acc": e.get("acc")}
                p["roles"].append(r)
                open_roles.setdefault(t, []).append((e["key"], r))
            changes.append({"date": eff, "name": p["name"], "key": e["key"], "action": e["action"], "titles": titles, "acc": e.get("acc")})
        elif e["action"] in ("resigned", "terminated", "not standing"):
            held = [r for r in p["roles"] if r["status"] != "former"]
            hit = [r for r in held if not titles or r["title"] in titles or base_title(r["title"]) in [base_title(t) for t in titles]]
            if not hit:
                for t in (titles or ["(role not stated)"]):
                    r = {"title": t, "kind": kind_of(t), "status": "former", "start": None, "end": eff, "source": "8-K", "acc": e.get("acc")}
                    p["roles"].append(r)
            for r in hit:
                r.update(status="former", end=eff, endAcc=e.get("acc"))
            changes.append({"date": eff, "name": p["name"], "key": e["key"], "action": e["action"], "titles": titles, "acc": e.get("acc")})
    # Form 4: the title on each filing (officer title / director / 10 % owner)
    for t in sorted(f4 or [], key=lambda t: t.get("date") or ""):
        nm = shown(t.get("owner"))
        k = K(name_key(t.get("owner")))
        if not k:
            continue
        p = person(k, nm, t.get("ownerCik"))
        f = p.setdefault("form4", {"first": t.get("date"), "last": t.get("date"), "titles": []})
        f["last"] = max(f["last"] or "", t.get("date") or "")
        for ti in canon_titles(t.get("role") or "", entity) or ([t.get("role")] if t.get("role") and "10%" not in t.get("role") else []):
            if ti and ti not in f["titles"]:
                f["titles"].append(ti)
        if "10% owner" in (t.get("role") or ""):
            f["tenPct"] = True
    for x in f144 or []:
        nm = shown(x.get("seller"))                                  # z394: a Form 144 comes in either order - it was turned round every time
        k = K(name_key(x.get("seller")))
        if not k:
            continue
        p = person(k, nm, x.get("sellerCik"))
        s = p.setdefault("sold144", {"n": 0, "shares": 0.0, "value": 0.0, "last": None, "rel": []})
        s["n"] += 1
        s["shares"] += x.get("shares") or 0
        s["value"] += x.get("value") or 0
        s["last"] = max(s["last"] or "", x.get("saleDate") or x.get("filed") or "")
        for r in x.get("relationship") or []:
            if r not in s["rel"]:
                s["rel"].append(r)
    for pl in plans or []:
        k = K(pl.get("key") or name_key(pl.get("name")))
        if not k:
            continue
        p = person(k, shown(pl.get("name")))
        p.setdefault("plans", []).append({kk: pl.get(kk) for kk in ("action", "adopted", "terminated", "expires", "shares", "rule", "title")})
    # who holds a role now, where no 8-K said: the latest Form 4 titles (as reported) / 10-Q plan titles
    for k, p in people.items():
        have = {base_title(r["title"]) for r in p["roles"]}
        for ti in (p.get("form4") or {}).get("titles") or []:
            if base_title(ti) not in have:
                ended = any(r["status"] == "former" and base_title(r["title"]) == base_title(ti) for r in p["roles"])
                p["roles"].append({"title": ti, "kind": kind_of(ti), "status": "former" if ended else "reported",
                                   "start": None, "end": None, "source": "Form 4", "asOf": p["form4"]["last"]})
                have.add(base_title(ti))
        if not p["roles"] and p.get("sold144"):
            for r in p["sold144"]["rel"]:
                p["roles"].append({"title": r.title(), "kind": "director" if "director" in r.lower() else "officer",
                                   "status": "reported", "start": None, "end": None, "source": "Form 144", "asOf": p["sold144"]["last"]})
        if not p["roles"] and p.get("plans"):                       # the 10-Q's plan table names the title
            for ti in canon_titles(next((x.get("title") for x in p["plans"] if x.get("title")), ""), entity):
                p["roles"].append({"title": ti, "kind": kind_of(ti), "status": "reported", "start": None, "end": None,
                                   "source": "10-Q", "asOf": max((x.get("adopted") or x.get("terminated") or "") for x in p["plans"]) or None})
        for r in p["roles"]:
            r.setdefault("kind", kind_of(r["title"]))
    # z264: no one holds the plain CEO title, but exactly one unit head is also a director - that is the company's CEO
    # writing its own name short ('director, CEO, UHG' at UnitedHealth Group beside 'CEO, Optum' and 'CEO, UHC')
    live = lambda r: r.get("status") != "former"                     # noqa: E731
    if not any(live(r) and base_title(r["title"]) == "CEO" for p in people.values() for r in p["roles"]):
        heads = [(p, r) for p in people.values() for r in p["roles"]
                 if live(r) and base_title(r["title"]).startswith("CEO, ")
                 and any(live(x) and x["title"] == "Director" for x in p["roles"])]
        if len(heads) == 1:
            p, r = heads[0]
            r["unitAsFiled"] = r["title"].split(", ", 1)[1]
            r["title"] = ("Interim CEO" if r["title"].startswith("Interim") else "CEO")
            r["kind"] = kind_of(r["title"])
    for k, names in spellings.items():
        if k in people and len(names - {people[k]["name"]}):
            people[k]["aka"] = sorted(names - {people[k]["name"]})
    for k, p in people.items():                      # z394
        if order["last"].get(k):
            p["last"] = order["last"][k]
        elif len(person_names.split(p.get("name"))["words"]) > 1 and not person_names.is_entity(p.get("name")):
            p["order"] = "unsure"
    return {"people": people, "changes": sorted(changes, key=lambda c: c["date"] or "", reverse=True)}


def same_person_questions(people, same=None, apart=None, guess=None, only=None):
    """z265: the pairs of this company's people that could be one person and no one has answered - for Review.
    z394: guess - {key of a last name alone: the person it is taken for}: said on the question ("assumed"). only - these pairs, whether
    or not their names are alike (an answered pair that is asked again)."""
    done = {_pair_id(a, b) for a, b in list(same or []) + list(apart or []) if a and b}
    items = [(k, p) for k, p in sorted(people.items()) if p.get("roles")]
    out = []
    for i, (ka, a) in enumerate(items):
        for kb, b in items[i + 1:]:
            pid = _pair_id(ka, kb)
            if pid in done or (only is not None and pid not in only) or (only is None and a.get("cik") and b.get("cik") and str(a["cik"]) != str(b["cik"])):
                continue
            why = same_person_hint(a.get("name"), b.get("name"), a.get("order"), b.get("order"))
            if (guess or {}).get(ka) == kb or (guess or {}).get(kb) == ka:
                why = why or "one is written with one word only"
            if not why and only is None:
                continue
            live = lambda p: [r for r in p["roles"] if r.get("status") != "former"]      # noqa: E731
            both = {base_title(r["title"]) for r in live(a)} & {base_title(r["title"]) for r in live(b)} & UNIQUE
            desc = lambda p: [{"title": r["title"], "status": r.get("status"), "source": r.get("source"),   # noqa: E731
                               "start": r.get("start"), "asOf": r.get("asOf")} for r in p["roles"]][:6]
            one = person_names.bare(a.get("name")) or person_names.bare(b.get("name"))
            q = {"id": pid, "a": {"key": ka, "name": a.get("name"), "cik": a.get("cik"), "roles": desc(a)},
                 "b": {"key": kb, "name": b.get("name"), "cik": b.get("cik"), "roles": desc(b)},
                 "why": "one is written with one word only" if one and why else why or "answered before", "both": sorted(both), "v": 2}
            if one:                                      # z394: 'Not specific enough' is an answer too
                q["bare"] = one
                q["assumed"] = (guess or {}).get(ka) == kb or (guess or {}).get(kb) == ka
            out.append(q)
    return out


# ---------------------------------------------------------------------------------------------- DEF 14A: the board
# z285 (build order #20, part 4): how independent the board is, from the company's newest proxy (DEF 14A). Wording
# read on real proxies (Apple 2026; Berkshire 2023; Amazon 2018; small Nasdaq filers 2022-2026: MDB Capital, Immix,
# Greenidge, Caliber, IsoPlexis, Cytori-style 'all … with the exception of …'), and the forms they use:
#   counts  'Three of our current directors are independent' (+ 'Our Board … is currently composed of seven members'),
#           'four of the seven members of the Board are independent', 'comprised of seven directors of which four are
#           independent', 'consists of nine directors, five of whom are not independent', '11 of 12 of our director
#           nominees … are independent', 'A majority (six (6) of ten (10) directors) are independent'
#   all but 'all Board members, other than Mr. Cook, are independent', 'all our directors and nominees, with the exception
#           of Sean Mackay, our Chief Executive Officer and President, are independent', 'with the exception of Dr. Zocca,
#           our Chief Executive Officer, each member of our board of directors is an "independent director"', 'all
#           directors of the Company are independent with the exception of Robert F. Clarke, an employee director'
#   lists   'the following directors are independent …: Mr. Alberg, Mr. Brown, …', '… act as an independent director:
#           Stephen B. Burke; Kenneth I. Chenault; …' (counted against the board's size when the proxy states it)
#   control 'the Company is a controlled company under the Nasdaq listing rules', 'As a "controlled company," …', 'we can be
#           classified as a "controlled company"'; 'following the time at which we are no longer a "controlled company"'
#           and 'we anticipate losing our controlled company qualification' are the future, not the present
#   chair   combined: 'The Chief Executive Officer, Ilya Rachman, also serves as Chairman of the Board', 'having the role of
#           Chief Executive Officer and Chairman of the Board combined', "Warren E. Buffett is Berkshire's Chief Executive
#           Officer and Chairman of the Board", a letter signed '/s/ … Chairman and Chief Executive Officer';
#           independent: 'our independent Chair', 'serves as our independent Chairman', 'Our Board has an independent
#           Chairman'; separate: 'the roles of Chief Executive Officer and Chairman of the Board are separated'.
#           A director's other company ('founder, chairman and Chief Executive Officer of Rayliant'), a shareholder
#           proposal ('require the Chair of the Board to be an independent director') and a policy ('may be separated or
#           combined') are not this company's structure.
#   lead    "Susan A. Decker is the Board's lead independent director", 'have appointed a lead director'; 'the creation of a
#           lead independent director position is not necessary at this time' is none.
# Anything not recognised stays None and is shown as not read - never guessed, never scored.
# z292 (live check #938 on the 12-24 07:05 ET run, five proxies against EDGAR): 'all but one of our directors are
# independent' was read as 1 of 4 (BLNK, -4), '57% of our independent Board members are diverse' as 57 % independent
# (CLW, -2), '7/9 of the directors are independent' as 9 of 9 (ANET), 'With the exception of Mr. Gallagher, all Board
# members are independent' and '… is independent under applicable Nasdaq rules, except for John C. Rademacher' as all
# independent (AJG, OPCH, SLVM, TXNM), a biography's past ('From November 2013 until July 2017, Mr. Viola served as our
# Executive Chairman', 'Mr. Haddad was our President and Chief Executive Officer and Chairman of our Board from May 2016
# until October 2021') as today's Chair (VIRT -2, FPH, GIC, FBRT, COR, WDAY, ZVIA), a former, a hypothetical or another
# company's lead director as this board's (FR, FSS, LYFT, GTY, GROV, AGM, FCPT, BLNK's fee table, AVTR's skills list).
# Now: 'all but N', 'N/M', 'X% of our independent …' (a share OF the independents, not of the board), 'the Board will
# have 8 members, 7 of whom are independent', an exception after a qualifier ('…, except …') or before the subject
# ('With the exception of …, all Board members …'); a sentence in the past ('previously', 'served as', 'was our', 'from
# … until …', 'prior to') is not today's structure unless it says so ('currently', 'has served', 'continues to serve');
# 'We currently separate the roles of chairman … and CEO' is separate. PROXY_VER 2: proxies read by z285 are read again
# (their own budget, SEC_PROXY_REREAD) and, until then, only their 'controlled company' finding is scored.
PROXY_VER = 2          # z285: the board reader's version - a proxy read by an older reader is read again (z292: 2)
PROXY_DAYS = 548       # z285: the newest DEF 14A within ~18 months (one annual meeting a year)

_NW = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                  "fifteen sixteen seventeen eighteen nineteen twenty".split())}
_NUM = r"(?:\d{1,2}|" + "|".join(sorted(_NW, key=len, reverse=True)) + r")(?:\s*\(\d{1,2}\))?"
_DIRS = (r"(?:current\s+|continuing\s+|incumbent\s+)?(?:director\s+nominees|directors|nominees|Board\s+members|members\s+of\s+(?:our|the)\s+"
         r"(?:Board|board)(?:\s+of\s+[Dd]irectors)?)")
_IS_IND = (r"(?:are|is|were|qualify\s+as|qualifies\s+as|(?:have|has)\s+been\s+(?:determined|deemed)\s+to\s+be|to\s+be)\s+(?:an?\s+)?"
           r"(?:(?!not\b|non\b)\w+\s+)?\"?independent")                           # 'are not independent' is not a count of independents
_END = re.compile(r"(?<![A-Z])(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bMx)(?<!\bMrs)(?<!\bJr)(?<!\bSr)(?<!\bSt)(?<!\bNo)(?<!\bInc)"
                  r"(?<!\bCo)(?<!\bMessrs)(?<!\bMses)(?<!\bvs)[.?!]\"?\s+(?=[A-Z\"(•●▪■]|\d)|[•●▪■]")
_TITLE_W = set("chief executive officer president chair chairman chairwoman chairperson ceo cfo coo cto founder co-founder "
               "director directors board company vice senior general counsel financial operating technology our the of "
               "jr sr ii iii iv md phd mba esq secretary treasurer employee management member members executive-chair "
               "ceopres presceo chairceo lead independent non-employee".split())
_CO_STOP = set("the first new american united general national international global china west east north south great royal "
               "bank trust capital group holdings pacific atlantic central southern northern western eastern".split())
_HYPO = re.compile(r"\b(?:proposals?|proponents?|request(?:s|ed|ing)?|should|shall|would|could|whether|requir(?:e|es|ed|ing)|if|when|"
                   r"whenever|might|may(?!\s+\d{1,2}\b)|future|wish(?:es)?|believes?\s+it\s+would|in\s+the\s+event|in\s+case|to\s+be\s+(?:appointed|designated))\b", re.I)
# z292: a biography's past, and the words that say a sentence is about today
_PAST_RX = re.compile(r"\b(?:previously|formerly|former|prior\s+to|having\s+served|had\s+served|(?<!has\s)(?<!have\s)served\s+as|"
                      r"until\s+(?:his|her|their)\s+(?:passing|death|retirement|resignation|departure))\b", re.I)
# a date range that ended: 'from May 2016 until October 2021', 'until September 30, 2024', 'through July 2022' - only a
# year before this one (a term 'through the 2027 annual meeting' is the future)
_DATED_RX = re.compile(r"\b(?:from\s+(?:\w+\s+)?(?:\d{1,2},\s+)?(?:19|20)\d\d\s+(?:until|to|through|thru)|until|through|thru)\s+"
                       r"(?:the\s+)?(?:[A-Z][a-z]+\s+)?(?:\d{1,2},\s+)?((?:19|20)\d\d)\b")
_PAST_END_RX = re.compile(r"\b(?:was|were|had\s+been)\s*$", re.I)
_NOW_RX = re.compile(r"\b(?:currently|presently|now|continues?\s+to\s+serve|(?:has|have)\s+(?:served|been)|serves|is\s+(?:our|the|also)|"
                     r"are\s+(?:our|the))\b", re.I)


def _n(s):
    """'seven (7)' / '7' / 'Seven' -> 7; None if not a number."""
    w = re.sub(r"\s*\(\d+\)", "", str(s or "")).strip().lower()
    return int(w) if w.isdigit() else _NW.get(w)


def _flat(text):
    t = str(text or "").replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", t.replace("\u00a0", " "))


def _sent(t, i, j, cap=340):
    """The sentence of t around [i, j): from the previous sentence end to the next (honorifics, initials, 'Inc.'
    don't end one), trimmed to cap characters around the match."""
    a = 0
    for m in _END.finditer(t, max(0, i - 700), i):
        a = m.end()
    m = _END.search(t, j, min(len(t), j + 700))
    b = m.start() + 1 if m else min(len(t), j + 300)
    s = t[a:b].strip(" •●▪■")
    if len(s) > cap:
        k = max(0, (i - a) - cap // 3)
        s = ("…" if k else "") + s[k:k + cap].strip() + "…"
    return s


def _sent_start(t, i):
    """z292: where the sentence holding position i starts (the _sent rules)."""
    a = 0
    for m in _END.finditer(t, max(0, i - 700), i):
        a = m.end()
    return a


def _past(t, i, j):
    """z292: is the phrase at t[i:j] said of the past ('previously served as', 'was our …', '… from May 2016 until
    October 2021', 'Chairman and CEO until September 30, 2024')? Not when the words right before it say today
    ('currently serves as', 'has served as … since', 'continues to serve as', 'is our'), and not for another subject's
    past in the same sentence ('Ursula Capital Partners served as a financial advisor to Michael Walrath, our Chief
    Executive Officer and Chairman' - only the clause before the phrase counts) or 'Prior to serving as the Non-Executive
    Chairman, …' (the role is today's)."""
    a = _sent_start(t, i)
    if _NOW_RX.search(t[max(a, i - 40):i + 8]):
        return False
    lo = max(a, i - 90)
    k = max(t.rfind(",", lo, i), t.rfind(";", lo, i))
    clause = t[k + 1:i] if k >= 0 else t[lo:i]
    if re.search(r"\bprior\s+to\s+(?:(?:being|serving|becoming|his|her|their|appointment|election|as|the|our|a|an)\s+)*$", clause, re.I):
        return False
    if _PAST_RX.search(clause) or _PAST_END_RX.search(clause):
        return True
    year = date.today().year
    if any(int(m.group(1)) < year for m in _DATED_RX.finditer(clause[-60:])):
        return True
    m = re.match(r"[^,;.]{0,25}?" + _DATED_RX.pattern, t[j:j + 120])      # a range attached to the role itself
    return bool(m and int(m.group(1)) < year)


def _people(s):
    """How many people a phrase names: 'Mr. Cook' 1, 'Steve Jobs and Fred Anderson' 2, 'Messrs. Neuscheler, Rogers, Lowe
    and Zeynel' 4, 'Sean Mackay, our Chief Executive Officer and President' 1, 'our CEO' 1; 0 when it can't tell."""
    s = re.sub(r"\([^)]*\)", " ", str(s or ""))
    s = re.sub(r"\bChair(?:man|woman|person)?(?:\s+of\s+the\s+Board)?\s*(?:,|and|&)\s*(?:Chief\s+Executive\s+Officer|CEO)\b", "chairceo", s)
    s = re.sub(r"\b(?:Chief\s+Executive\s+Officer|CEO)\s*(?:,|and|&)\s*(?:President|Chair(?:man|woman|person)?(?:\s+of\s+the\s+Board)?)\b", "ceopres", s)
    s = re.sub(r"\bPresident\s*(?:,|and|&)\s*(?:Chief\s+Executive\s+Officer|CEO)\b", "presceo", s)
    s = re.sub(r"\bExecutive\s+Chair(?:man|woman|person)?\b", "executive-chair", s)
    n = 0
    for m in list(re.finditer(r"\b(?:Messrs|Mses|Mmes|Drs)\.?\s+((?:(?:Mr|Ms|Mrs|Dr)\.?\s+)?[A-Z][\w'-]+(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|&\s*)"
                              r"(?:(?:Mr|Ms|Mrs|Dr)\.?\s+)?[A-Z][\w'-]+)*)", s)):
        n += len([p for p in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*", m.group(1)) if p.strip()])
        s = s.replace(m.group(0), " ")
    n += len(re.findall(r"\b(?:Mr|Ms|Mrs|Dr|Mx)\.?\s+[A-Z]", s))
    if n:
        return n
    pieces = [re.sub(r"^(?:and|&)\s+", "", p.strip()) for p in re.split(r"\s*[,;]\s*|\s+and\s+|\s*&\s*", s)]
    roles = 0
    for p in pieces:
        if not p:
            continue
        words = re.findall(r"[A-Za-z][\w'.-]*", p)
        low = [w.lower().strip(".") for w in words]
        if p[0].islower():
            roles += any(w in ("ceo", "ceopres", "presceo", "chairceo", "president", "executive-chair", "founder", "co-founder", "chairman",
                               "chair", "cfo", "coo") or w == "chief" for w in low)
            continue
        if not words or all(w in _TITLE_W for w in low):
            continue
        n += 1
    return n or roles


def _board_size(t):
    """(n, how, sentence) - the board's size: its stated composition first, then a fixed size, then the number to be
    elected (not on a classified board, where that is one class)."""
    m = re.search(r"\b[Bb]oard(?:\s+of\s+[Dd]irectors)?\b(?:(?![Cc]ommittee)[^.]){0,40}?\b(?:consists|consisting|is\s+comprised|comprised|"
                  r"is\s+composed|composed|comprises|is\s+made\s+up)\s+of\s+(" + _NUM + r")\s+(?:directors|members)\b", t)
    if m and 3 <= (_n(m.group(1)) or 0) <= 30:
        return _n(m.group(1)), "board", _sent(t, m.start(), m.end())
    m = re.search(r"\b[Bb]oard(?:\s+of\s+[Dd]irectors)?\s+(?:will\s+have|currently\s+has|has|had)\s+(" + _NUM + r")\s+(?:directors|members)\b", t)
    if m and 3 <= (_n(m.group(1)) or 0) <= 30:                                   # z292: 'the Board will have 8 members, 7 of whom …'
        return _n(m.group(1)), "board", _sent(t, m.start(), m.end())
    m = re.search(r"\bfixed\s+the\s+(?:number|size)\s+of\s+(?:directors|the\s+Board)(?:\s+constituting\s+the\s+Board)?\s+at\s+(" + _NUM + r")\b", t)
    if m and 3 <= (_n(m.group(1)) or 0) <= 30:
        return _n(m.group(1)), "fixed", _sent(t, m.start(), m.end())
    if re.search(r"\bclassified\s+board|\bdivided\s+into\s+(?:three|two)\s+classes|\bstaggered\s+board|\bClass\s+I+\s+[Dd]irectors?\b", t):
        return None, None, None
    m = re.search(r"\b(?:elect(?:ion\s+of)?\s+(?:each\s+of\s+)?(?:the\s+|our\s+)?(" + _NUM + r")\s+(?:director\s+)?(?:nominees|directors)\b|(?:the|our)\s+("
                  + _NUM + r")\s+director\s+nominees\b)", t, re.I)
    if m:
        v = _n(m.group(1) or m.group(2))
        if v and 3 <= v <= 30:
            return v, "elect", _sent(t, m.start(), m.end())
    return None, None, None


def _independence(t):
    """{n, of, share, allBut, pct, how, text} from the proxy's board-level independence statement, or None."""
    size, size_how, size_text = _board_size(t)
    cands = []
    rx = [  # n of total
        (r"\b(" + _NUM + r")\s+(?:out\s+)?of\s+(?:our\s+|the\s+|its\s+)?(" + _NUM + r")\s+(?:of\s+(?:our|the)\s+)?" + _DIRS +
         r"\b(?:(?![Cc]ommittee)[^.]){0,80}?\b" + _IS_IND, "count", (1, 2)),
        (r"\bOf\s+(?:the|our)\s+(" + _NUM + r")\s+" + _DIRS + r"\s*,\s*(" + _NUM + r")\s+(?:are|is|were|have\s+been\s+determined\s+to\s+be)\s+"
         r"(?:(?!not\b|non\b)\w+\s+)?independent", "count", (2, 1)),
        (r"\b[Bb]oard(?:\s+of\s+[Dd]irectors)?\b(?:(?![Cc]ommittee)[^.]){0,40}?\b(?:consists|consisting|is\s+comprised|comprised|is\s+composed|"
         r"composed|comprises|is\s+made\s+up)\s+of\s+(" + _NUM + r")\s+(?:directors|members)\s*,?\s*(?:(?:of\s+which|of\s+whom)\s+(" + _NUM +
         r")|(" + _NUM + r")\s+of\s+(?:which|whom))\s+(?:are|is)\s+(not\s+)?independent", "board", (2, 1)),
        (r"\b[Bb]oard(?:\s+of\s+[Dd]irectors)?\s+(?:will\s+have|currently\s+has|has|had)\s+(" + _NUM + r")\s+(?:directors|members)\s*,\s*"
         r"(?:(?:of\s+which|of\s+whom)\s+(" + _NUM + r")|(" + _NUM + r")\s+of\s+(?:which|whom))\s+(?:are|is|will\s+be)\s+(not\s+)?independent",
         "board", (2, 1)),                                                       # z292: CLW 2026
        (r"(?<![\d/])(\d{1,2})\s*/\s*(\d{1,2})\s+(?:of\s+(?:our|the)\s+)?" + _DIRS + r"\b(?:(?![Cc]ommittee)[^.]){0,40}?\b" + _IS_IND,
         "count", (1, 2)),                                                      # z292: '7/9 of the directors are independent' (ANET)
    ]
    for pat, how, (ia, ib) in rx:
        for m in re.finditer(pat, t, re.I):
            if how == "board":                                  # '… of which four are' / '…, five of whom are not'
                a, b = _n(m.group(2) or m.group(3)), _n(m.group(1))
            else:
                a, b = _n(m.group(ia)), _n(m.group(ib))
            if how == "board" and m.group(4):
                a = b - a if a is not None and b is not None else None
            if a is None or not b or not (3 <= b <= 30) or not (0 <= a <= b):
                continue
            cands.append((1 if "nominee" in m.group(0).lower() else 2, m.start(), {"n": a, "of": b, "how": "count",
                                                                                   "text": _sent(t, m.start(), m.end())}))
    # all but (the exception before or after 'are independent')
    allbut = [
        r"\b(?:all|each)\s+(?:of\s+)?(?:our\s+|the\s+|its\s+)?" + _DIRS + r"(?:\s+and\s+(?:director\s+)?nominees)?(?:\s+of\s+the\s+Company)?\s*,?\s*"
        r"(?:other\s+than|except(?:\s+for)?|with\s+the\s+exception\s+of|excluding)\s+(.{3,220}?)\s*,?\s+" + _IS_IND,
        # z292: the exception after a qualifier - '… is independent under applicable Nasdaq rules, except for John C.
        # Rademacher' (OPCH), '… are independent directors, except Ms. Collawn, … and Mr. Tarry, …' (TXNM)
        r"\b(?:all|each)\s+(?:of\s+)?(?:our\s+|the\s+|its\s+)?" + _DIRS + r"(?:\s+and\s+(?:director\s+)?nominees)?(?:\s+of\s+the\s+Company)?\s+" +
        _IS_IND + r"\"?(?:\s+(?:directors?|members?))?(?:[^.;:]|\.(?=\w)|(?<=\b[A-Z])\.){0,140}?,?\s+(?:other\s+than|except(?:\s+for)?|"
        r"with\s+the\s+exception\s+of|excluding)\s+(.{3,220}?)(?=(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\b[A-Z])\.\s+[A-Z]|\.\s*$|;|\s+\()",
        r"\b(?:other\s+than|except(?:\s+for)?|with\s+the\s+exception\s+of|excluding)\s+(.{3,160}?)\s*,\s*(?:all|each)\s+(?:of\s+)?(?:the\s+)?"
        r"(?:members?\s+of\s+(?:our|the)\s+[Bb]oard(?:\s+of\s+[Dd]irectors)?|(?:our\s+|the\s+)?(?:[Bb]oard\s+members|directors|director\s+nominees|"
        r"nominees))\s+(?:is|are)\s+(?:an?\s+)?\"?independent",                     # z292: + 'all Board members' (AJG)
        r"\ball\s+but\s+(" + _NUM + r")\s+(?:of\s+)?(?:our\s+|the\s+|its\s+)?" + _DIRS + r"\s+" + _IS_IND,     # z292: BLNK
    ]
    for pat in allbut:
        for m in re.finditer(pat, t, re.I):
            exc = m.group(1)
            if re.search(r"[Cc]ommittee", exc):
                continue
            k = _n(exc) if pat.startswith(r"\ball\s+but") else _people(exc)
            if not k or k > 6:
                continue
            d = {"allBut": k, "text": _sent(t, m.start(), m.end()), "how": "allbut", "n": None, "of": None}
            if size and size_how in ("board", "fixed", "elect") and k < size:
                d.update(n=size - k, of=size, size=size_how)
            cands.append((3 if d["of"] else 5, m.start(), d))
    # n only, against the board's size
    for m in re.finditer(r"(?<![\d/])\b(" + _NUM + r")\s+of\s+(?:our|the)\s+(?:current\s+)?(?:directors|director\s+nominees|nominees|Board\s+members)\s+"
                         r"(?:are|is|were|qualify\s+as)\s+independent", t, re.I):
        if re.search(r"\b(?:all\s+but|all\s+except|other\s+than|but)\s*$", t[max(0, m.start() - 16):m.start()], re.I):
            continue                                                             # z292: 'all but one of our directors' (BLNK)
        a = _n(m.group(1))
        if a and size and a <= size:
            cands.append((4, m.start(), {"n": a, "of": size, "size": size_how, "how": "count", "text": _sent(t, m.start(), m.end())}))
    # a named list
    for m in re.finditer(r"(?:\bfollowing\s+(?:directors|director\s+nominees|nominees|individuals|persons)\s+(?:are|is|were|to\s+be|qualify\s+as)\s+"
                         r"independent[^:.]{0,120}|\b(?:act|serve)\s+as\s+(?:an\s+)?independent\s+director)\s*:\s*", t, re.I):
        if re.search(r"[Cc]ommittee", t[max(0, m.start() - 160):m.start()]):
            continue
        e = _END.search(t, m.end(), min(len(t), m.end() + 900))
        names = t[m.end():e.start() if e else m.end() + 600]
        k = _people(names)
        if k and size and size_how == "board" and k < size:
            cands.append((4, m.start(), {"n": k, "of": size, "size": size_how, "how": "list", "text": _sent(t, m.start(), m.end())}))
        elif k:
            cands.append((6, m.start(), {"n": k, "of": None, "size": size_how, "sizeN": size, "how": "list",
                                         "text": _sent(t, m.start(), m.end())}))
    # a percentage
    for m in re.finditer(r"\b(\d{2,3})\s*%\s+(of\s+(?:our|the)\s+)?((?:director\s+nominees|directors|nominees|Board(?:\s+members)?)\s+"
                         r"(?:are|is)\s+)?independent\b(?!\s+(?:committees?|audit|compensation|nominating|key))", t, re.I):
        if re.search(r"[Cc]ommittee", t[max(0, m.start() - 60):m.start()]) or not (30 <= int(m.group(1)) <= 100):
            continue
        if m.group(2) and not m.group(3):
            continue                                       # z292: '57% of our independent Board members are diverse' (CLW)
        cands.append((5, m.start(), {"pct": int(m.group(1)), "how": "pct", "n": None, "of": None, "text": _sent(t, m.start(), m.end())}))
    # all of them
    for m in re.finditer(r"\b(?:all|each)\s+(?:of\s+)?(?:our\s+|the\s+)?(?:current\s+)?(?:directors|director\s+nominees|nominees|Board\s+members|"
                         r"members\s+of\s+(?:our|the)\s+Board)(?:\s+and\s+(?:director\s+)?nominees)?\s+(?:are|is|were|qualify\s+as)\s+independent\b"
                         r"(?!\s*,?\s*(?:other\s+than|except|with\s+the\s+exception|excluding))", t, re.I):
        s_all = _sent(t, m.start(), m.end(), cap=2000)
        if re.search(r"\b(?:other\s+than|except|with\s+the\s+exception|excluding|all\s+but)\b", s_all, re.I):
            continue                                       # z292: '…, except for John C. Rademacher' / 'With the exception of Mr. Gallagher, …'
        cands.append((7, m.start(), {"allBut": 0, "how": "all", "n": size, "of": size, "text": _sent(t, m.start(), m.end())}))
    if not cands:
        return None
    cands.sort(key=lambda c: (c[0], c[1]))
    d = dict(cands[0][2])
    share = d["n"] / d["of"] if d.get("n") is not None and d.get("of") else (d["pct"] / 100 if d.get("pct") else None)
    if share is None and d.get("how") == "all":
        share = 1.0
    d["share"] = round(share, 3) if share is not None else None
    if size and "sizeText" not in d:
        d["sizeN"], d["sizeHow"], d["sizeText"] = size, size_how, size_text
    return d


def _controlled(t):
    """(True / False / None, sentence): the company says it is a controlled company (the exchange's exemptions), says it
    no longer is, or doesn't say."""
    yes = no = None
    for m in re.finditer(r"\"?controlled\s+company\"?", t, re.I):
        s = _sent(t, m.start(), m.end(), cap=400)
        pre = t[max(0, m.start() - 160):m.end()]
        cond = r"(?:\b(?:at\s+which|when|if|once|after|until|following|unless)\s+|\bin\s+the\s+event(?:\s+that)?\s+)$"
        for nm in re.finditer(r"\b(?:we|the\s+company|it)\s+(?:are|is)\s+no\s+longer\s+(?:a\s+)?\"?controlled\s+company|\b(?:has|have)?\s*ceased\s+to\s+"
                              r"(?:be|qualify\s+as)\s+(?:a\s+)?\"?controlled\s+company|\bno\s+longer\s+(?:qualif(?:y|ies)|considered|deemed)\s+(?:as\s+)?"
                              r"(?:a\s+)?\"?controlled\s+company|\b(?:we|the\s+company)\s+(?:are|is)\s+not\s+(?:a\s+)?\"?controlled\s+company", pre, re.I):
            if not re.search(cond, pre[:nm.start()], re.I):
                no = no or s
        for am in re.finditer(r"\b(?:we|the\s+company|company|it|[A-Z][\w&.'-]*)\s+(?:is|are|remains?|continues?\s+to\s+be|qualif(?:y|ies)\s+as|(?:can|may)\s+be\s+"
                              r"(?:classified|considered|deemed)\s+(?:as\s+)?|(?:is|are)\s+(?:considered|deemed|classified\s+as))\s+(?:a\s+)?\"?controlled\s+company|"
                              r"\bas\s+a\s+\"?controlled\s+company|\b(?:determined|concluded)\s+that\s+(?:the\s+company|we|it)\s+(?:is|are|qualifies\s+as)\s+(?:a\s+)?"
                              r"\"?controlled", pre, re.I):
            if not re.search(cond, pre[:am.start()], re.I) and not re.search(r"\bno\s+longer\s*$", pre[:am.start() + 40][-60:], re.I):
                yes = yes or s
    if no:
        return False, no
    return (True, yes) if yes else (None, None)


def _chair(t, company=None):
    """('combined' | 'executive' | 'independent' | 'separate' | 'mixed' | None, sentence, other sentence)."""
    ceo = r"(?:Chief\s+Executive\s+Officer|CEO)"
    chair = r"Chair(?:man|woman|person)?(?:\s+of\s+(?:the|our)\s+[Bb]oard(?:\s+of\s+[Dd]irectors)?)?"
    co = company if company and len(company) >= 4 and company.lower() not in _CO_STOP else None      # 'Berkshire's', 'Amazon's'
    own = r"(?:our|the\s+Company's|the\s+Corporation's" + (r"|" + re.escape(co) + r"'s" if co else "") + r")"
    of_own = r"(?:the\s+Company|the\s+Corporation|our\s+Company)"            # never 'of <name>' - biographies name other companies
    combined = [
        r"\b(?:roles?|positions?|offices?)\s+(?:and\s+responsibilities\s+)?of\s+(?:the\s+)?(?:" + ceo + r"|" + chair + r")\s+and\s+(?:the\s+)?(?:" + chair + r"|" + ceo +
        r")\s+(?:are|is)\s+(?:currently\s+)?(?:combined|held\s+by\s+(?:the\s+same|one|a\s+single))",
        r"\b(?:roles?|positions?|offices?)\s+of\s+(?:the\s+)?(?:" + ceo + r"|" + chair + r")\s+and\s+(?:the\s+)?(?:" + chair + r"|" + ceo + r")\s+combined\b",
        r"\b(?:our|the|" + own + r")\s+(?:founder\s+and\s+)?" + ceo + r"(?:\s*\(CEO\))?(?:\s*,?\s*[^,.]{3,60}?,?)?\s+(?:also\s+)?(?:serves?|serving|to\s+serve|serve|acts?)\s+as\s+"
        r"(?:our\s+|the\s+)?(?:Board\s+)?Chair",
        r"\b(?:our|the)\s+(?:founder\s+and\s+)?" + ceo + r"\s*,\s*[^,.]{3,60},\s+as\s+(?:our\s+|the\s+)?Chair",
        r"\bChair(?:man|woman|person)?\s+of\s+the\s+[Bb]oard\b[^.]{0,60}?\b(?:currently\s+)?is\s+(?:also\s+)?(?:our|the)\s+(?:founder\s+and\s+)?" + ceo + r"\b",
        r"\b(?:service|serving|serves?)\s+as\s+(?:both\s+)?(?:our\s+|the\s+)?" + chair + r"\s+and\s+(?:as\s+)?(?:our\s+|the\s+)?" + ceo + r"\b(?!\s+of\s+(?!the\s+Company|our))",
        r"\bthe\s+combined\s+(?:role|position|office)s?\s+of\s+(?:" + chair + r"|" + ceo + r")\s+and\s+(?:" + ceo + r"|" + chair + r")",
        r"\b" + own + r"\s+(?:Executive\s+)?" + chair + r"(?:\s*,\s*President)?\s*(?:,|and|&)\s*(?:President\s+and\s+)?" + ceo + r"\b",
        r"\b" + own + r"\s+(?:President\s*,\s*)?" + ceo + r"(?:\s*,\s*President)?\s*,?\s*(?:and\s+|&\s*)?(?:President\s+and\s+)?Chair(?:man|woman|person)?\b",
        r"\b(?:" + chair + r"(?:\s*,\s*President)?\s*(?:,|and|&)\s*(?:President\s+and\s+)?" + ceo + r"|" + ceo + r"\s+and\s+Chair(?:man|woman|person)?)\s+of\s+"
        r"(?:" + of_own + r"|" + own + r"\s+[Bb]oard)\b",
        r"(?:/s/|\bSincerely,)[^/]{0,90}?\b(?:Chair(?:man|woman|person)?(?:\s+of\s+the\s+Board)?(?:\s*,\s*President)?\s*(?:,|and|&)\s*(?:President\s+and\s+)?" + ceo +
        r"|" + ceo + r"\s+and\s+Chair(?:man|woman|person)?)\b",
    ]
    indep = [                                         # the leadership section's own wording first, a fee table's last
        r"\b(?:our\s+)?[Bb]oard\s+(?:has|is\s+led\s+by)\s+an\s+(?:independent|non-executive)\s+Chair",
        r"\b(?:serves?|serving)\s+as\s+(?:our\s+|the\s+)?(?:independent|non-executive|non-employee)\s+Chair",
        r"\bour\s+(?:independent|non-executive|non-employee)\s+Chair(?:man|woman|person)?\b",
        r"\b(?:our\s+)?Chair(?:man|woman|person)?(?:\s+of\s+the\s+[Bb]oard)?\s+is\s+(?:an\s+)?independent\b",
        r"\bthe\s+(?:independent|non-executive|non-employee)\s+Chair(?:man|woman|person)?\s+of\s+our\s+[Bb]oard",
    ]
    separate = [
        r"\b(?:roles?|positions?|offices?)\s+(?:and\s+responsibilities\s+)?of\s+(?:the\s+)?(?:" + ceo + r"|" + chair + r")\s+and\s+(?:the\s+)?(?:" + chair + r"|" + ceo +
        r")\s+(?:are|is|have\s+been|remain)\s+(?:currently\s+)?(?:separated|separate|split|held\s+by\s+(?:two\s+)?(?:different|separate))",
        r"\b(?:we|the\s+Board|the\s+Company|our\s+Board)\s+(?:currently\s+)?(?:separates?|splits?|ha(?:s|ve)\s+separated)\s+the\s+(?:roles?|positions?|offices?)\s+of\s+"
        r"(?:the\s+)?(?:" + ceo + r"|" + chair + r")\s+and\s+(?:the\s+)?(?:" + chair + r"|" + ceo + r")",          # z292: VIRT 2026
    ]
    execu = [r"\bour\s+Executive\s+Chair(?:man|woman|person)?\b(?!\s*(?:,|and|&)\s*(?:President|Chief|CEO))",
             r"\bExecutive\s+Chair(?:man|woman|person)?\s+of\s+(?:our|the\s+Company's)\s+[Bb]oard"]

    def first(pats, hypo=True):
        for pat in pats:
            for m in re.finditer(pat, t, re.I if pat not in execu else 0):
                s0 = t[max(0, m.start() - 140):m.start()]
                s0 = s0[max(s0.rfind(". ") + 1, 0):]
                if hypo and _HYPO.search(s0):
                    continue
                if _past(t, m.start(), m.end()):
                    continue                              # z292: 'From November 2013 until July 2017, Mr. Viola served as our Executive Chairman'
                return _sent(t, m.start(), m.end())
        return None
    c, i, s, e = first(combined), first(indep), first(separate), first(execu)
    other = i or s
    if c and other:
        return "mixed", c, other
    if c:
        return "combined", c, None
    if i:
        return "independent", i, None
    if e:
        return "executive", e, None
    if s:
        return "separate", s, None
    return None, None, None


def _lead(t):
    """('yes' | 'no' | None, sentence): a lead independent (or presiding) director named, said not to exist, or not said."""
    yes = no = None
    neg = re.compile(r"(?:do|does|did)\s+not\s+(?:currently\s+)?have\s+(?:a|an)\s+(?:designated\s+)?(?:lead|presiding)|(?:has|have)\s+not\s+(?:designated|appointed|"
                     r"elected|named|selected|established|created)\s+(?:a|an)\s+(?:lead|presiding)|\bno\s+(?:designated\s+)?(?:lead|presiding)\s+(?:independent\s+)?"
                     r"director|(?:lead|presiding)\s+(?:independent\s+)?director\s+(?:position|role)\s+(?:is|was)\s+(?:not\s+(?:necessary|needed|required|warranted)|"
                     r"unnecessary)|\bwithout\s+a\s+(?:lead|presiding)", re.I)
    for m in re.finditer(r"\b(?:lead\s+independent\s+director|independent\s+lead\s+director|lead\s+director|presiding\s+(?:independent\s+)?director)s?\b", t, re.I):
        s = _sent(t, m.start(), m.end())
        if neg.search(s):
            no = no or s
            continue
        before = t[max(_sent_start(t, m.start()), m.start() - 300):m.start()]      # z292: the whole sentence so far (FCPT)
        if re.search(r"\b(?:if|whenever|in\s+the\s+event|should|would|may(?!\s+\d{1,2}\b)|when|unless|absence\s+of|will\s+designate|to\s+be\s+(?:appointed|designated))\b",
                     before, re.I):
            continue
        if _past(t, m.start(), m.end()):
            continue                                      # z292: 'previously served as our Lead Independent Director' (LYFT, FSS, FR, GTY)
        if re.match(r"s?\s+(?:to\s+be\s+(?:appointed|designated|elected|named)|(?:will|would|shall)\s+be\s+(?:appointed|designated)|if\b|in\s+the\s+event)",
                    t[m.end():m.end() + 40], re.I):
            continue                                      # z292: 'A lead independent director to be appointed in the event …' (NRG)
        if re.search(r"\bor\s+(?:the\s+)?$", before[-12:], re.I) or re.match(r"s?\s*,?\s+or\s+\w", t[m.end():m.end() + 12], re.I):
            continue                                      # z292: 'The chairman or lead independent director … receives' (a fee), 'Board chair, lead director or committee chair' (skills)
        if re.match(r"s?\s+(?:at|of|for)\s+(?!the\s+[Bb]oard|our\s+[Bb]oard|the\s+Company|[A-Z][\w&.-]*'s\s+[Bb]oard)[A-Z]", t[m.end():m.end() + 60]):
            continue                                                          # another company's lead director (a biography)
        yes = yes or s
    return ("yes", yes) if yes else ("no", no) if no else (None, None)


def proxy_board(text, company=None):
    """z285: a DEF 14A's text -> {independent, controlled, chair, lead, read, chars, ver} (see the section's note)."""
    t = _flat(text)
    ind = _independence(t)
    ctl, ctl_s = _controlled(t)
    ch, ch_s, ch_o = _chair(t, company)
    ld, ld_s = _lead(t)
    out = {"ver": PROXY_VER, "chars": len(t), "independent": ind, "controlled": ctl, "controlledText": ctl_s,
           "chair": ch, "chairText": ch_s, "lead": ld, "leadText": ld_s}
    if ch == "mixed":
        out["chairOther"] = ch_o
    out["read"] = bool(ind or ctl is not None or ch or ld)
    return out


def proxy_list(sub, today, days=PROXY_DAYS):
    """[(filed, acc, doc)] the DEF 14A filings (definitive proxies) within `days`, newest first."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    rows = [(fd, acc, doc) for form, fd, acc, doc in zip(r.get("form") or [], r.get("filingDate") or [],
                                                         r.get("accessionNumber") or [], r.get("primaryDocument") or [])
            if form == "DEF 14A" and fd >= cut and doc]
    return sorted(rows, reverse=True)


# ---------------------------------------------------------------------------------------------- 10-K: customers, Item 1
# z288 (#21 Business Web P1 continued): who buys from whom, named in the company's own 10-K, and what the company says it
# is (Item 1). XBRL concentration facts name customers only as 'Customer A' / 'Major Customer One' (135 SEC records
# 12-23: 4 real names), so the text is read. Real sentences the reader is built on:
#   Clorox 2016   'Net sales to the Company's largest customer, Walmart Stores, Inc. and its affiliates, were 27%, 26% and
#                 27% of consolidated net sales for each of the fiscal years ended June 30, 2016, 2015 and 2014, respectively'
#   Skyworks 2021 'In fiscal 2021, 2020, and 2019, Apple, through sales to multiple distributors, contract manufacturers, and
#                 direct sales for multiple applications including smartphones, …, in the aggregate accounted for 59 %, 56 %,
#                 and 51 % of the Company's net revenue, respectively' / '…, constituted more than ten percent of our net
#                 revenue'
#   AbbVie 2025   'three wholesale distributors (McKesson Corporation, Cardinal Health, Inc. and Cencora, Inc.) accounted for
#                 substantially all of AbbVie's pharmaceutical product sales in the United States'
#   Church & Dwight 2025 'A group of four customers accounted for approximately 44 % … , of which a single customer ( Walmart
#                 Inc. and its affiliates ) accounted for approximately 23 % …'
# Names are kept as the filing writes them; matching them to tickers is the Business Web's (web_build.py), so a better
# matcher never needs the filings read again. A product ('sales of liquid bleach represented 13%'), a group with no name
# ('our five largest customers accounted for 46%'), 'No other customer accounted for more than 10%', a share repurchase
# ('represented 80% of the total shares') are not customers.
K10_VER = 3            # z354 (3): read again from the ground up against an answer key of 238 sentences (below, 'the customer
#                        sentences read again'); a block of version 2 is made over from its sentences until its 10-K is read
#                        z293 (2): the customer names need evidence (a suffix, a known company, the government, or a word the
#                        filing never writes in lower case, with a customer cue); 'respectively' maps shares one by one;
#                        headings and page lines are cut first; Item 1's opening is no table of contents or definition
K10_DAYS = 460                     # the newest 10-K within ~15 months
_CVERB = re.compile(r"\b(?:accounted\s+for|account\s+for|represented|represent|constituted|comprised|made\s+up|amounted\s+to|"
                    r"contributed|were|was)\b", re.I)
_COF = re.compile(r"\b(?:of\s+(?:(?:our|the|its|[A-Z][\w&'’.-]*['’]s|the\s+Company['’]s|aggregate)\s+)*(?:total\s+|consolidated\s+|"
                  r"gross\s+|net\s+|worldwide\s+|U\.?S\.?\s+|annual\s+|product\s+|pharmaceutical\s+product\s+|segment\s+|"
                  r"(?!shares\b|employees\b|workforce\b|assets\b)[a-z]{3,}\s+){0,3}"
                  r"(?P<of>net\s+revenues?|revenues?|net\s+sales|sales|gross\s+revenues?|accounts\s+receivable|receivables|"
                  r"trade\s+receivables|purchases|cost\s+of\s+(?:sales|goods\s+sold|revenue)|inventory\s+purchases|backlog))\b", re.I)
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)")
_ATLEAST = re.compile(r"\b(?:more|greater)\s+than\s+(?:ten|10)\s*(?:%|percent)|\bover\s+(?:ten|10)\s*(?:%|percent)|\bin\s+excess\s+of\s+(?:ten|10)\s*(?:%|percent)", re.I)
_ALL = re.compile(r"\b(?:substantially\s+all|nearly\s+all|almost\s+all|the\s+majority|a\s+majority)\b", re.I)
_SUFFIX = r"(?:Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|LLC|L\.L\.C|plc|PLC|N\.V|B\.V|S\.A|S\.p\.A|p\.l\.c|GmbH|AB|ASA|AG|SE|LP|L\.P|Holdings|Group)\.?"
_NOT_NAME = set("a an the our its their his her we us you it this that these those each every any all no none other another our "
                "in during for fiscal year years net sales sales revenue revenues customer customers company company's companies "
                "largest single one two three four five six seven eight nine ten group distributor distributors wholesaler wholesalers "
                "retailer retailers oem oems approximately including include through and or of to from with by on at as "
                "january february march april may june july august september october november december item note part "
                "u.s u.s. united states america north south europe asia china japan international domestic federal government "
                "department agency agencies state states segment segments product products business businesses customer’s "
                "total consolidated our largest top major key certain significant contract manufacturers subsidiaries affiliates "
                "table contents page fiscal2025 sale revenue's".split())
_GEO = set("taiwan korea japan germany india mexico canada brazil france singapore malaysia vietnam thailand israel ireland "
           "netherlands switzerland italy spain australia philippines indonesia emea apac americas latin pacific middle east "
           "africa kingdom hong kong greater rest world china europe asia north south america united states u.s u.s. us".split())
# z293: sentence adverbs and words a heading or table puts at the front of a 'name'; US states, big US cities and
# nationalities (a 'Phoenix' or 'California' is where, not who)
_SENT_ADV = set("furthermore moreover however additionally accordingly although collectively nearly further therefore thus also "
                "similarly conversely likewise notably specifically overall finally lastly generally typically currently historically "
                "primarily principally there within over less initial specific percent adjusted additional ended defined independent "
                "approximately both either neither while whereas because since unless form".split())
# z354: words a heading, a table or a term puts where a name would stand; places; acronyms that are things, not buyers
_NO_BUYER = set("concentration concentrations topic dependence activation scale unity planned spin-off risks risk agreement agreements custo tenant tenants "
                "related party parties rental income coffeehouses coffeehouse app saas gpo gpos ngl ngls trio initial note notes significant bitcoin ethereum "
                "xrp ether solana crypto write-offs mountain lodging non-transaction non-cancellable profit-share investment-grade government-sponsored "
                "additions balance recoveries various commercial wholesale retail institutional subscription subscriptions licensing royalty royalties "
                "factors policies accounting statements financial organization summary overview forbes fortune magazine council association index "
                "purchasers purchaser marketers marketer members member investors borrowers operators lessees licensees global".split())
_ACRO_NOT = {"NGL", "NGLS", "API", "ICE", "EPA", "DOE", "SAAS", "AI", "IT", "PC", "OEM", "ODM", "ATM", "ARR", "RPO", "CEO", "CFO", "EPS", "ESG", "ETF", "REIT", "SEC",
             "USA", "UK", "EU", "UAE", "NOTE", "ALL", "MAIN", "CAN", "ARE", "BOP", "HMO", "PPO", "PBM", "GPO", "GPOS", "REP", "REPS", "LNG", "FERC", "GAAP"}
_PLACES = set("ukraine venezuela russia belarus guyana suriname gulf northeast northwest southeast southwest midwest sunbelt beach roads puerto rico caribbean "
              "permian bakken marcellus utica haynesville basin turkey egypt argentina chile colombia peru poland sweden norway denmark finland belgium "
              "austria greece portugal czech hungary romania kazakhstan nigeria angola ghana kenya qatar kuwait oman bahrain emirates pakistan bangladesh zealand "
              "manhattan brooklyn queens bronx downtown midtown county counties city town center coast coastal island islands bay valley hampton harbor".split())
_STATES = set("alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho illinois indiana "
              "iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana nebraska "
              "nevada hampshire jersey mexico york carolina dakota ohio oklahoma oregon pennsylvania rhode tennessee texas utah vermont "
              "virginia washington wisconsin wyoming phoenix dallas houston atlanta chicago denver miami seattle boston austin orlando "
              "tampa charlotte nashville vegas los angeles san francisco diego jose antonio salt lake philadelphia detroit minneapolis "
              "portland baltimore pittsburgh cleveland cincinnati columbus indianapolis raleigh richmond sacramento "
              "american canadian european chinese japanese korean mexican brazilian indian german french british australian taiwanese "
              "asian african latin".split())
_GOV = re.compile(r"\b(?:U\.?\s?S\.?|United\s+States|federal)\s+(?:Federal\s+)?government\b|\bDepartment\s+of\s+(?:Defense|Energy|Veterans\s+Affairs|"
                  r"Health\s+and\s+Human\s+Services)\b|\bU\.?S\.?\s+(?:Navy|Army|Air\s+Force)\b|\b(?:DoD|Medicare|Medicaid)\b", re.I)


def _nn(tok):
    """A word that is no name ('Company’s', 'The', 'Table', a month …)."""
    x = tok.lower().replace("’", "'").strip(".,'\"")
    x = x[:-2] if x.endswith("'s") else x
    return x in _NOT_NAME


def _sentences_10k(t):
    """z348: its own name - as a second '_sentences' (z288, 12-23) it replaced the 5.02 reader's, which joins wrapped lines:
    every title broken across a line was lost (101 of 347 departures had none, NVIDIA's CEO among them).
    Sentences of a filing's text - a period after Inc. / Corp. / Co. / Ltd. / U.S. / No. / an initial doesn't end one."""
    out, a = [], 0
    for m in re.finditer(r"[.!?](?=\s+[A-Z(“\"\d]|\s*$)", t):
        pre = t[max(a, m.start() - 6):m.start()]
        if re.search(r"(?:\bInc|\bCorp|\bCo|\bLtd|\bU\.S|\bNo|\bMr|\bMs|\bDr|\bJr|\bSr|\bSt|\bvs|\bL\.P|\bN\.V|\bS\.A|\b[A-Z])$", pre):
            continue
        out.append(t[a:m.end()].strip())
        a = m.end()
    if a < len(t):
        out.append(t[a:].strip())
    return out


# ---- z354: the customer sentences read again from the ground up. The rows on file 12-30 were scored against 238 sentences of 171
# companies read by hand: of 319 rows 138 were right, 128 were no customer ('Eliquis', 'Mountain', 'Ukraine', 'Concentration',
# a name twice), 53 had another share (General Dynamics' U.S. government: 8 %, really 68 %). What the grammar has to know:
#   - what a share is a share OF: 'of AEC's net revenues', 'of the segment's net sales', 'of our Crypto services revenue' are
#     not the company's revenue (base); 'of our AUM', 'of our total long-lived assets' is no revenue at all; 'of global
#     recorded music revenues' is a market;
#   - whose year it is: '41% of our net sales during 2024 and 0.1% … during 2025', '11%, 11% and 10% … in fiscal 2024, 2025 and
#     2026' - the newest year's share is the one, and it carries its year (yr);
#   - how many names share how many shares: one each ('respectively'), one for all ('collectively'), one a year;
#   - 'more than 10 %', '10 % or more', 'over 25 %' are floors (atLeast, min), 'less than 1 %' is no customer;
#   - the sentence turned round: '68% of our revenue was from the U.S. government', '66% of our sales were made to Auramet',
#     'one customer that represented 28% (i.e., Amazon)', 'Bank of America (4.3%)', and tables 'Target 18 % 23 % 25 %'.
_Y = r"20[0-4]\d"
_SH = re.compile(r"(?P<lead>\b(?:(?:more|greater|less|fewer|higher|lower)\s+than|over|above|below|under|in\s+excess\s+of|at\s+least|"
                 r"exceed(?:s|ed|ing)?|up\s+to)\s+(?:approximately\s+|about\s+)?)?(?<![\d.,$])(?P<n>\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)"
                 r"(?P<tail>\s+or\s+(?:more|greater|higher|less|fewer)\b)?", re.I)
_RUN = re.compile(rf"\b{_Y}\b(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)(?:(?:for\s+)?(?:the\s+)?(?:fiscal\s+)?(?:years?\s+)?(?:ended\s+)?"
                  rf"(?:as\s+of\s+)?(?:[A-Z][a-z]{{2,8}}\s+\d{{1,2}}\s*,\s*)?)?{_Y}\b)+")
_REVW = (r"net\s+revenues?|revenues?|net\s+sales|sales|accounts\s+receivable|trade\s+receivables?|receivables?|"
         r"inventory\s+purchases|purchases|cost\s+of\s+(?:sales|goods\s+sold|revenues?)|backlog")
_NOADJ = r"(?!(?:assets?|shares?|employees|workforce|aum|equity|shareholders|stockholders|in|at|from|for|to|by|as|which|that|who|is|are|was|were|has|have)\b)"
_OFN = re.compile(r"of\s+(?:(?P<own>our|its|their|the\s+(?:Company|Partnership|Trust|Corporation|Registrant|segment)['’]s|"
                  r"(?:[A-Z][\w&.’'\-]*\s+){0,4}[A-Z][\w&.\-]*(?:['’]s|s['’])|the|aggregate)\s+)?"
                  r"(?P<adj>(?:" + _NOADJ + r"(?:\$\s?[\d.,]+\s+(?:billion|million)|20[0-4]\d|[A-Z][a-z]{2,8}\s+\d{1,2},\s+20[0-4]\d|[A-Za-z&][\w&.\-/]*)\s+){0,8}?)"
                  r"(?P<of>" + _REVW + r")\b", re.I)
_LINK = re.compile(r"\s*\)?\s*,?\s*(?:respectively\s*,?\s*)?(?=of\b)", re.I)          # '… and 12.5% respectively, of our revenues'
_LISTGAP = re.compile(r"^(?:\s*\([a-z][a-z ]{2,30}\))?[\s,)]*(?:(?:and|or|to)\s+)?(?:\$\s?[\d.,]+\s*(?:billion|million|thousand)?\s*,?\s*(?:or|and)?\s*\(?\s*)?(?:approximately\s+|about\s+)?$", re.I)
_GENERIC = set("total consolidated net gross worldwide annual annualized aggregate operating overall company reported trade outstanding contract "
               "contracted product products rental base lease leasing income gaap combined voyage fiscal current entire recognized corporate system "
               "and other year service services oil natural gas ngl ngls crude liquids production our its their the of all "
               "energy contract-based customer billed external third-party revenue sales net global january february march april may june july august september october november december".split())
_CAPW = r"[A-Z][\w&.’'\-]*"
_AFTER_OF = re.compile(r"^\s*,?\s*(?:of|for|from|in|within)\s+(?:our|its|the|(?=[A-Z][\w&.’'\- ]{1,40}['’]s?\s))\s*((?:" + _CAPW + r"|and|&)(?:\s+(?:" + _CAPW + r"|and|&|[a-z]+))*?)\s+"
                       r"(?:reportable\s+|operating\s+)?(segments?|business(?:es)?|division|unit|mine|field|plant|facility)\b")
_MARKET = re.compile(r"\b(?:global|world|worldwide|industry|market|nationwide|national|domestic|U\.S\.)\b", re.I)
_COMB = re.compile(r"\b(?:collectively|combined|together|(?:in\s+(?:the\s+)?|an\s+)aggregate|in\s+total)\b", re.I)
_EACH = re.compile(r"\b(?:each|individually)\b", re.I)
_CWORD = (r"(?:customers?|clients?|distributors?|wholesalers?|retailers?|resellers?|tenants?|lessees?|purchasers?|payors?|payers?|licensees?|"
          r"off-?takers?|charterers?|dealers?|partners?|marketers?|suppliers?|vendors?)")
_NEG = re.compile(r"\b(?:no|not\s+(?:one|any|a\s+single)|none\s+of\s+(?:our|its|the|these))\s+(?:[\w’'-]+\s+){0,6}" + _CWORD + r"\b|\b(?:do|does|did)\s+not\s+have\b", re.I)
_SKIPSUBJ = re.compile(r"\b(?:expenses?|costs?|compensation|as\s+a\s+percentage\s+of|market\s+share)\b|\boperations\s+(?:in|within)\b|\blocated\s+in\b|"
                       r"\bmarkets?\b(?=[^.;]{0,40}$)|\bmarkets?,\s+(?:most\s+)?notably\b", re.I)
_BUYSIDE = re.compile(r"\b" + _CWORD + r"\b|\b(?:sales|sold|leases?|leased)\s+to\b|\b(?:contracts?|agreements?)\s+with\b|\brevenues?\s+(?:earned\s+|recognized\s+|derived\s+)?from\b|\bpurchase[sd]?\s+from\b", re.I)
_GOVN = re.compile(r"(?<!non-)(?<!non )\b(?:(?P<g>(?:U\.?\s?S\.?|United\s+States|federal)\s+(?:federal\s+)?government(?:al)?(?:\s+agenc(?:y|ies))?(?:\s+(?:and|or)\s+its\s+agencies)?)|"
                   r"(?:U\.?S\.?\s+)?(?P<d>Department\s+of\s+(?:Defense|War|Energy|Veterans\s+Affairs|Homeland\s+Security|Health\s+and\s+Human\s+Services)|DoD|DOD)|"
                   r"U\.?S\.?\s+(?P<m>Navy|Army|Air\s+Force)|(?P<p>Medicare|Medicaid))\b", re.I)
_GOVNAMES = {"U.S. government", "Medicare", "Medicaid"}
_HEADWORD = set("additional tenant tenants significant major concentration concentrations dependence information risk risks customer customers sales".split())
_NAMEOF = (r"(?:(?:Government|Commonwealth|State|City|County|Province|Kingdom|Republic|University|Ministry)\s+of\s+(?:the\s+)?" + _CAPW + r"(?:\s+" + _CAPW + r")*"
           r"|Bank\s+of\s+" + _CAPW + r"(?:\s+" + _CAPW + r")*|7-Eleven|3M\b|Phillips\s+66)")
_AFTER_NAME = set("and or which who that whose in for during as at on under through with by from to of is was were are be has have had each both together "
                  "collectively individually combined respectively our its the a an including excluding formerly also alone represented accounted comprised "
                  "constituted contributed amounted made stores affiliates subsidiaries entities companies contracts orders locations dealers franchisees "
                  "warehouses clubs plc".split())


def _name_spans(s, isname=None):
    """The company-like names of a clean clause with their places: runs of capitalised words, a corporate suffix kept with
    its name, 'Bank of America', '7-Eleven', 'Government of Puerto Rico' whole; sentence words, months and places left out.
    In a comma list 'Cook County Health and Hospitals System' is one name. isname: a run it knows as it stands keeps its
    first word ('International Paper', 'State Street'). -> [(name, start, end)]"""
    out = []
    pat = (r"(?:(?P<whole>" + _NAMEOF + r")|(?:[A-Z][\w&'’.\-/]*|&)(?:\s+(?:[A-Z][\w&'’.\-/]*|&|(?:de|du|von|van)\b|and(?=\s+[A-Z][a-z]+\s+(?:Inc|Corp|Co|Company)\b)))*)"
           r"(?:,?\s+" + _SUFFIX + r"(?![\w]))?")
    for m in re.finditer(pat, s):
        w, a = m.group(0), m.start()
        w = w.rstrip(" ,")
        toks = w.split()
        while len(toks) > 1 and toks[0] in ("The", "A", "An"):
            toks = toks[1:]
        whole = bool(m.group("whole")) or bool(isname and len(toks) > 1 and _nn(toks[0]) and isname(" ".join(toks)))
        toks = [x for i, x in enumerate(toks) if not i or x != toks[i - 1]]      # a heading and the word it heads: 'Industrials Industrials'
        while not whole and toks and _nn(toks[0]) and not (toks[0] in ("United", "US", "U.S.") and len(toks) > 1
                                             and toks[1].strip(".,").lower() not in ("states", "kingdom", "arab", "nations") and not _nn(toks[1])
                                             and toks[1].strip(".,").lower() not in _GEO | _PLACES):
            toks = toks[1:]                                    # 'United Therapeutics', 'US Foods' keep their first word
        while not whole and len(toks) > 1 and toks[0].lower().strip(".,:") in _HEADWORD:
            toks = toks[1:]                                    # 'Significant Tenant Bloomberg'
        while not whole and toks and _nn(toks[-1]) and not re.fullmatch(_SUFFIX, toks[-1]):
            toks = toks[:-1]
        w = " ".join(toks).strip(" ,")
        w = w[:-1] if re.search(r"[a-z]{3}\.$", w) and not re.search(r"(?:^|[\s,])" + _SUFFIX + r"$", w) else w
        parts = re.split(r"(?<=[a-z]{4})\.\s+(?=[A-Z])", w)          # '"Commercial Agreements." Delek Holdings' is two things
        w = parts[-1] if len(parts) > 1 and not re.search(r"(?:^|\s)" + _SUFFIX + r"$", parts[-2] + ".") else w
        if not w or not re.search(r"[A-Za-z]{2}", w) or re.fullmatch(r"(?:Customer|Distributor|Client|Vendor|Payor|Supplier|Party|REP|Tenant|Partner)"
                                                                       r"\s*(?:[A-Z]|\d+|One|Two|Three|Four|Five)", w, re.I):
            continue
        if re.fullmatch(_SUFFIX, w) and out:
            n0, a0, _ = out[-1]
            out[-1] = (n0 + ", " + w, a0, m.end())              # 'Cardinal Health' + 'Inc.'
            continue
        if not whole and _nn(w) or re.fullmatch(r"\d.*", w) and not re.match(r"7-Eleven|3M", w) or all(_nn(x) or x.lower().strip(".,") in _GEO for x in w.split()):
            continue                                           # a sentence word, a number or a place ('Taiwan', 'North America')
        p = s.find(w, a, m.end())
        out.append((w, p, p + len(w)) if p >= 0 else (w, a, m.start() + len(m.group(0).rstrip(" ,"))))
    i = 1
    while i < len(out):                                          # ', Cook County Health and Hospitals System, …'
        (n1, a1, e1), (n2, a2, e2) = out[i - 1], out[i]
        if s[e1:a2].strip() == "and" and re.match(r"\s*,", s[e2:]) and i + 1 < len(out) and i >= 2 and re.search(r",\s*$", s[:a1]):
            out[i - 1:i + 1] = [(s[a1:e2].strip(), a1, e2)]
            continue
        i += 1
    return out


def _names_in(s):
    """The names of a clause as text ('Walmart Stores, Inc.', 'McKesson Corporation'), quotes and brackets ignored."""
    return [n for n, _, _ in _name_spans(re.sub(r"\s+", " ", re.sub(r"[()“”\"]", " ", s)))]


def _shares(s, a, b):
    """The shares between a and b: [{n, cmp ('' | '>' | '<'), s, e}] - 'more than 10 %' and '10 % or more' are floors, 'less
    than 1 %' a ceiling."""
    out = []
    for m in _SH.finditer(s, a, b):
        lead, tail = (m.group("lead") or "").lower(), (m.group("tail") or "").lower()
        c = "<" if re.match(r"less|fewer|lower|below|under|up", lead) or re.search(r"less|fewer", tail) else ">" if lead or tail else ""
        if out and "hi" not in out[-1] and (re.fullmatch(r"\s*(?:to|-|–)\s*(?:approximately\s+)?", s[out[-1]["e"]:m.start("n")]) or
                    re.search(r"\bbetween\s+(?:approximately\s+)?$", s[max(0, out[-1]["s"] - 30):out[-1]["s"]], re.I) and re.fullmatch(r"\s*and\s+(?:approximately\s+)?", s[out[-1]["e"]:m.start("n")])):
            out[-1].update(hi=float(m.group("n")), e=m.end())   # 'approximately 3% to 5% of our purchases'
            continue
        out.append({"n": float(m.group("n")), "cmp": c, "s": m.start(), "e": m.end()})
    return out


def _share_groups(s, sh, limit):
    """Shares by what they are shares of: [{shares, m (the 'of …' match), end}]. A share followed by 'of' and no revenue
    word ('of our AUM', 'of our total long-lived assets') belongs to nothing and is dropped; one in a list takes the
    next one's; one after its noun ('27% of revenue in 2025 and 29% in 2024') the last one's."""
    own = []
    for i, x in enumerate(sh):
        l = _LINK.match(s, x["e"])
        at = l.end() if l else None
        own.append((_OFN.match(s, at) or False) if at is not None and re.match(r"of\b", s[at:at + 3], re.I) else None)
    got = [None] * len(sh)
    for i in range(len(sh) - 1, -1, -1):
        if own[i] is not None:
            got[i] = own[i]
        elif i + 1 < len(sh) and _LISTGAP.match(s[sh[i]["e"]:sh[i + 1]["s"]]):
            got[i] = got[i + 1]                                  # '11%, 10% and 10% of net sales'
    for i in range(len(sh)):
        if got[i] is None:
            prev = next((g for g in reversed(got[:i]) if g is not None), None)
            got[i] = prev if prev is not None else (_OFN.search(s, sh[i]["e"], limit) or False)
    out = []
    for x, g in zip(sh, got):
        if not g:
            continue
        if out and (out[-1]["m"].group("of").lower(), out[-1]["m"].group("adj").lower().strip()) == (g.group("of").lower(), g.group("adj").lower().strip()) \
                and (out[-1]["m"].group("own") or "").lower() == (g.group("own") or "").lower():
            out[-1]["shares"].append(x)
        else:
            out.append({"shares": [x], "m": g})
    return out


def _year_shares(s, shares, a, end, clause=None):
    """Give each share its year: from the words behind it ('41% … during 2024 and 0.1% … during 2025'), else from a run of as
    many years ('in 2025, 2024 and 2023'), else one year for all. -> how the shares go: 'years' | 'one' | None"""
    k = len(shares)
    gaps = [s[x["e"]:(shares[i + 1]["s"] if i + 1 < k else end)] for i, x in enumerate(shares)]
    gaps[-1] = re.split(r"\bcompared\s+(?:to|with)\b", gaps[-1])[0]
    if end < len(s):                                              # '74% of our revenue and for the year 2024, four customers …' - the next clause's year
        gaps[-1] = re.sub(r"(?:[,;]|\band\b|\bwhile\b|\bwhereas\b)\s*(?:and\s+)?(?:for|in|during|as\s+of|at)\s+(?:the\s+)?(?:fiscal\s+)?(?:years?\s+)?(?:ended\s+)?"
                          rf"(?:[A-Z][a-z]+\s+\d{{1,2}}\s*,\s*)?{_Y}\b[^%]*$", " ", gaps[-1])
    ys = [[int(y) for y in re.findall(rf"\b({_Y})\b", g)] for g in gaps]
    for i in range(k - 2, -1, -1):
        if not ys[i] and any(ys[:i] + ys[i + 1:]) and len([y for y in ys if y]) > 1 and _LISTGAP.match(gaps[i]):
            ys[i] = ys[i + 1]                                    # '18.8 %, 16.3 % and 11.5 % … in 2025, 17.6 %, 16.5 % and 12.2 % … in 2024'
    if k >= 2 and not ys[0] and all(ys[1:]) and not _LISTGAP.match(gaps[0]):
        b = re.search(rf"\b({_Y})\b(?![^%]*\band\b)[^%]*$", s[clause or a:shares[0]["s"]])       # 'In 2025, … 36% of our sales, compared to 38% in 2024'
        ys[0] = [int(b.group(1))] if b else []
    if k >= 2 and all(ys):
        for x, y in zip(shares, ys):
            x["yr"] = max(y)
        return "years" if len({x["yr"] for x in shares}) > 1 else "one"
    if k >= 2:
        for r in list(_RUN.finditer(s, shares[-1]["e"], end)) + list(_RUN.finditer(s, a, shares[0]["s"]))[::-1]:
            run = [int(y) for y in re.findall(_Y, r.group(0))]
            if re.search(r"\bboth\s+(?:\w+\s+){0,3}$", s[max(0, r.start() - 40):r.start()], re.I):
                for x in shares:                                 # 'our two largest customers: 13 % and 11 % in both 2024 and 2025'
                    x["yr"] = max(run)
                return "one"
            if len(run) == k:
                for x, y in zip(shares, run):
                    x["yr"] = y
                return "years"
            if k % len(run) == 0 and len(run) >= 2:
                return "grid"                                    # names x years
    tail = ys[-1] if k else []
    near = tail or [int(y) for y in re.findall(rf"\b({_Y})\b", s[clause or a:shares[0]["s"]])] or [int(y) for y in re.findall(rf"\b({_Y})\b", s[a:shares[0]["s"]])]
    for x in shares:
        x["yr"] = max(near) if near else None
    return "one"


def _base_of(s, g, subj, mine):
    """What part of the company a share is of - None for the company's own total: 'AEC' ('of AEC's net revenues'), 'Foodservice
    segment' ('of the segment's net sales'), 'Crypto services' ('of our Crypto services revenue'), 'Power Solutions
    business' ('of net sales from our Power Solutions business'), 'Transco' (its own largest customer)."""
    own, adj = (g["m"].group("own") or "").strip(), g["m"].group("adj").strip()
    m = _AFTER_OF.match(s[g["m"].end():g["m"].end() + 120])
    if m:
        return f"{m.group(1)} {m.group(2)}"[:60]
    m = re.match(r"\s+(?:for|at)\s+(" + _CAPW + r"(?:\s+" + _CAPW + r")*)", s[g["m"].end():g["m"].end() + 80])
    if m and not mine(m.group(1)) and not _nn(m.group(1).split()[0]) and not re.match(r"(?:Fiscal|Year|Fiscal\s)", m.group(1)):
        return m.group(1)[:60]                                   # 'operating revenues for Spire Missouri'
    if re.match(r"the\s+segment", own, re.I) or (own.lower() in ("its", "their") and re.search(r"\bsegment\b", subj)):
        m = re.search(r"\b(?:our|the|its)\s+((?:" + _CAPW + r"|and|&)(?:\s+(?:" + _CAPW + r"|and|&))*\s+segment)\b", subj)
        return (m.group(1) if m else "segment")[:60]
    x = re.sub(r"(?:['’]s|['’])$", "", own).strip()
    if x and not re.fullmatch(r"our|its|their|the|aggregate|(?:the\s+)?(?:company|partnership|trust|corporation|registrant|bank|firm|group)", x, re.I):
        if not mine(x):
            return x[:60]
    else:
        m = re.search(r"\b(" + _CAPW + r"(?:\s+" + _CAPW + r")*)['’]s?\s+(?:\w+\s+){0,2}largest\s+(?:\w+\s+)?" + _CWORD, subj)
        if m and own.lower() == "its" and not mine(m.group(1)) and not re.fullmatch(r"(?:The\s+)?(?:Company|Partnership|Trust|Corporation|Registrant|Bank|Firm|Group)", m.group(1)):
            return m.group(1)[:60]                               # 'Transco's largest customer was …, 9 percent of its operating revenue'
    w = [y for y in re.split(r"\s+", adj) if y and not re.fullmatch(r"\$?[\d.,]*|billion|million|fiscal", y)]
    if any(y.lower() == "segment" for y in w) or any(y.lower().strip(".,") not in _GENERIC for y in w):
        while w and w[0].lower() in ("total", "consolidated", "net", "gross", "aggregate", "annual", "the", "our"):
            w = w[1:]
        return " ".join(w)[:60] or None
    return None


def _clean_subject(x):
    """A subject without what is no part of the list of names: defined terms ('(“CVS”)'), quotations, 'a joint venture
    between BP and Eni', 'formerly known as …', 'Excluding Amazon and Google,', 'including Sam's Club' behind Walmart, 'primarily
    related to the A&D segment', page lines and headings in capitals."""
    x = re.sub(r"\((?:[^()]*\b(?:millions|thousands|billions|except|per\s+share)\b[^()]*)\)", " ", x, flags=re.I)
    x = re.sub(r"\(\s*(?:(?:the|collectively|together|each|hereinafter|or)\b[^()“\"]{0,30})?[“\"][^()]{1,60}[”\"]\s*\)|\([A-Z][\w&.’'\-]{1,20}\)|\((?:NASDAQ|NYSE)[^()]*\)", " ", x)
    x = re.sub(r"\(\s*(?!includ)[a-z][^()]*\)|\(\d\)", " ", x)          # 'UNFI (the primary distributor for Whole Foods)', '(i)'
    x = re.sub(r"[“\"][^”\"]{0,500}[”\"]", " ", x)
    x = re.sub(r"\b(?:excluding|other\s+than|except(?:\s+for)?|apart\s+from|besides)\b[^,;]*(?:,|$)", " ", x, flags=re.I)
    x = re.sub(r",?\s*\b(?:formerly|previously)\s+(?:known\s+as\s+)?" + _CAPW + r"(?:\s+" + _CAPW + r")*(?:,\s*(?:Inc|Corp|LLC|Ltd)\.?)?", " ", x)
    x = re.sub(r"\ba\s+joint\s+venture\s+between\s+[^,;]+?\s+and\s+" + _CAPW + r"(?:\s+" + _CAPW + r")*(?:\s+S\.p\.A\.?)?", " ", x)
    x = re.sub(r"\ba\s+joint\s+venture\s+(?:of\s+which|through\s+which|that|in\s+which)\b.*$", " ", x)
    x = re.sub(r",?\s*(?:which\s+)?(?:primarily|mainly)\s+relate[sd]?\s+to\b[^,;]*(?:,|$)", " , ", x)
    x = re.sub(r"\b(?:of|in|within|by|under|for|to)\s+(?:our|its|the)\s+(?:" + _CAPW + r"|and|&)(?:\s+(?:" + _CAPW + r"|and|&))*\s+segments?\b", " ", x)
    x = re.sub(r"\b(?:our|its)\s+(?:" + _CAPW + r"\s+)+segment\b", "our", x)

    def shout(mm):                                               # '49 CHURCH & DWIGHT CO., INC AND SUBSIDIARIES', 'CONCENTRATION OF RISK'
        caps = [w for w in mm.group(0).split() if re.search(r"[A-Z]{2}", w) and not re.fullmatch(_SUFFIX, w.strip(",."), re.I)]
        return " " if len(caps) >= (2 if not x[:mm.start()].strip(" 0123456789") else 3) else mm.group(0)
    x = re.sub(r"(?:(?<=\s)|^)(?:[A-Z][A-Z0-9&.,'’-]*\s+|&\s+){1,}[A-Z][A-Z0-9&.,'’-]*(?=\s|$)", shout, x)
    return re.sub(r"\s+", " ", re.sub(r"[()“”\"•]", " ", re.sub(r"^\s*\d{1,3}\s+", " ", x))).strip()


def _gov_name(m):
    if m.group("p"):
        return m.group("p").capitalize()
    if m.group("d"):
        d = m.group("d")
        return "U.S. Department of Defense" if d.upper() == "DOD" else "U.S. " + d
    return f"U.S. {m.group('m')}" if m.group("m") else "U.S. government"


def customers_10k(text, company=None, names=None, known=None, tickers=None, strict=False, trusted=None):
    """A 10-K's text -> {"customers": [{name, pct, together?, with?, atLeast, min?, all, of, base?, yr?, kind, cue, text}],
    "groups": [{pct, of, kind, who, text}]}. kind: 'revenue' (sales / revenue), 'receivables', 'backlog', 'supplier' (the
    company's purchases from the name). pct: the newest year's share as filed (yr its year when the filing says); together:
    one share of several names (with); atLeast / min: 'more than 10 %'; base: a segment's or a unit's figure, not the
    company's. cue: the sentence speaks of customers, or the name carries a corporate suffix. company / names: the
    filer's own names (never its own customer). known (name cores of companies the books / SEC know) and tickers let a
    name in; every other name needs the filing's own evidence (customer_name_ok, _is_buyer). strict: a sentence kept by
    an older reader, made over - no such evidence beyond trusted (the names that reader had checked against the filing)."""
    t = re.sub(r"\s+", " ", re.sub("[\u200b\u200c\u200d\ufeff\u00ad]", "", str(text or "").replace("\u00a0", " ")))
    found, groups = [], []
    own_names = [x for x in (list(names or []) or [company]) if x]        # full names when given ('GENERAL' alone would hide General Motors)
    me = {name_core(x) for x in own_names}
    me.discard("")
    lower = None if strict else set(re.findall(r"(?<![A-Za-z’'])[a-z][a-z]+", t))
    body = "" if strict else t
    me_tokens, me_words = set(), set()
    for x in own_names:
        for w in re.split(r"[^A-Za-z]+", str(x or "")):
            me_words.add(w.lower())
            if len(w) >= 5 and w.lower() not in _CORE_DROP and w.lower() not in _NOT_NAME and (lower is None or w.lower() not in lower):
                me_tokens.add(w.lower())
    sfx = re.compile(r"(?:^|[\s,])" + _SUFFIX + r"$")
    trusted, line = trusted or set(), []
    checked = {}

    def mine(n):
        return _is_self(n, me) or _self_token(n, me_tokens, known, me_words) or n.upper() in {re.sub(r"[^A-Z]", "", x) for x in own_names if x.isupper()} \
            or (n.isupper() and len(n) >= 2 and any("".join(w[0] for w in re.split(r"[^A-Za-z]+", x) if w).upper().startswith(n) for x in own_names))

    def real(n):
        """Is it a name at all - known, a company by its suffix, the government, or a word the filing never writes small?"""
        if n not in checked:
            checked[n] = n in _GOVNAMES or re.match(r"(?:Government|Commonwealth|State|City|County|Province|Republic|Ministry|University)\s+of\s", n) is not None or n.startswith("U.S. ") and _GOVN.fullmatch(n) is not None or (
                not (known_core(n, known, tickers) is None and _thing(n, body))
                and (customer_name_ok(n, known, tickers, lower) or (name_core(n) in trusted and not _thing(n, ""))))
        return checked[n]

    def buyer(n, clause, peers, cue_s):
        if n in _GOVNAMES or n.startswith("U.S. ") or known_core(n, known, tickers) or sfx.search(n):
            return True
        if any(p != n and (p in _GOVNAMES or known_core(p, known, tickers) or sfx.search(p)) for p in peers):
            return True                                        # named in one breath with a company ('Home Depot and Menards')
        return cue_s and (_is_buyer(n, clause, body) or bool(line))      # line: the sentence has named a buyer already ('Aurubis 21%; … and Trafigura 14%')

    def add(sent, vm, nm, subj, sh, how, g, member, cue_s, after="", peers=()):
        """nm: the raw names in order; sh: this group's shares; -> rows into found"""
        ofw = re.sub(r"\s+", " ", g["m"].group("of")).lower()
        adj = g["m"].group("adj")
        ownw = g["m"].group("own")
        if not ownw and (_MARKET.search(adj) or re.match(r"\s+(?:of\s+(?!the\s+(?:Company|Partnership|Trust|combined|consolidated)|our\b)[a-z]|in\s+the\s+(?:United\s+States|U\.S|world))",
                                                         sent[g["m"].end():]) and "consolidated" not in adj.lower()):
            return                                             # a market's sales ('total retail sales of propane in the United States')
        kind = ("supplier" if re.search(r"purchase|cost\s+of", ofw) or re.search(r"\b(?:purchases|purchased|bought)\s+from\b", subj, re.I)
                else "receivables" if "receivable" in ofw else "backlog" if "backlog" in ofw else "revenue")
        if kind == "supplier" and re.search(r"cost\s+of", ofw) and not _BUYSIDE.search(subj):
            return                                             # an expense line's share of the cost of revenue
        sh = [x for x in sh if x["cmp"] != "<"]
        base = _base_of(sent, g, subj, lambda x: name_core(x) in me or mine(x) and not any(name_core(x).startswith(m) for m in me))      # 'Southern Company Gas' is a unit, 'Devon' the filer
        cand = [n for n in nm if mine(n) or real(n)]
        if len(nm) == len(sh) >= 3 and len(cand) * 2 >= len(nm):
            for n in nm:                                         # 'Phillips 66, Plains All American Pipeline, Energy Transfer Partners and …':
                if n not in cand and len(n.split()) >= 2 and not _thing(n, body):      # one share each: a name among names
                    checked[n] = True
            cand = [n for n in nm if mine(n) or real(n)]
        good = [n for n in cand if not mine(n) and buyer(n, subj, list(peers) or cand, cue_s)]
        allf = bool(re.search(r"\b(?:substantially|nearly|almost|virtually)\s+all\b", after, re.I)) and not sh
        maj = bool(re.search(r"\b(?:the|a)\s+majority\b", after, re.I)) and not sh
        if not sh and not allf and not maj:
            return
        near = sent[max(0, vm.start() - 60):vm.start()] + " | " + after[:90]
        comb = bool(_COMB.search(near) or re.search(r"\bon\s+a\s+combined\s+basis\b", after, re.I)) or member
        if len(cand) == 1 and comb and re.search(r"\bon\s+a\s+combined\s+basis\b|\bcollectively\b", near + after, re.I) \
                and re.search(r"\b(?:and|&)\s+(?:the\s+)?" + re.escape(cand[0].split(",")[0]), subj):
            member = True                                        # one of several, the others' names not at hand
        each = bool(_EACH.search(sent[max(0, vm.start() - 40):vm.start()] + " " + after[:30]))
        if how == "years":
            ymax = max(x["yr"] for x in sh)
            cur = [x for x in sh if x["yr"] == ymax]
        else:
            cur = sh[:1]                                         # a list: only shares that follow each other
            for a_, b_ in zip(sh, sh[1:]):
                if not _LISTGAP.match(sent[a_["e"]:b_["s"]]):
                    break
                cur.append(b_)
        yr = cur[0].get("yr") if cur else None

        def one(n, x=None, **k):
            r = {"name": n, "pct": None, "atLeast": False, "all": False}
            if x is not None and x["cmp"] == ">":
                r.update(atLeast=True, min=x["n"])
            elif x is not None:
                r["pct"] = x["n"]
                r["hi"] = x.get("hi")
            r.update(k)
            return r
        rows = []
        if allf or maj:
            rows = [one(n, all=allf, atLeast=maj, **({"min": 50.0} if maj else {})) for n in good]
            if len(cand) > 1:
                rows = [dict(r, **{"with": [x for x in good if x != r["name"]]}) for r in rows]
        elif len(cand) == 1 and not member:
            if len(sh) > 1 and how != "years" and len(nm) == len(sh) and re.search(r"\brespectively\b", sent, re.I):
                i = nm.index(cand[0])                             # 'GM and Distribution accounted for 41% and 13%, respectively'
                rows = [one(n, sh[i]) for n in good]
            else:
                rows = [one(n, cur[0]) for n in good]
        elif cand:
            lists = [x for x in (cand, nm) if len(x) == len(cur) and len(cur) > 1]
            if comb or (how == "years" and len(cur) == 1 and len(sh) > 1 and len(cand) != len(sh)):
                if cur[0]["cmp"] == ">" and each:
                    rows = [one(n, cur[0]) for n in good]
                else:
                    rows = [dict(one(n), together=cur[0]["n"], **({"atLeast": True, "min": cur[0]["n"]} if cur[0]["cmp"] == ">" else {})) for n in good]
                    if any(r.get("atLeast") for r in rows):
                        rows = [dict(r, together=None) for r in rows]
                    rows = [dict(r, **{"with": [x for x in good if x != r["name"]]}) for r in rows]
            elif lists and how != "years":                        # 'A, B and C accounted for 31%, 28% and 24%, respectively'
                rows = [one(n, x) for n, x in zip(lists[0], cur) if n in good]
            elif how == "grid":
                rows = [one(n, x) for n, x in zip(cand, sh) if n in good]
            elif len(cur) == 1 and (each or cur[0]["cmp"] == ">" and cur[0]["n"] <= 10):
                rows = [one(n, cur[0]) for n in good]             # 'more than 10 %' of two names: the SEC's threshold, each
            elif len(cur) == 1 and cur[0]["cmp"] == ">":
                rows = [dict(one(n, cur[0]), **{"with": [x for x in good if x != n]}) for n in good]      # 'over 25% of our purchases' - of both
            elif len(cur) == 1 and len(sh) == 1:
                rows = [dict(one(n), together=cur[0]["n"], **{"with": [x for x in good if x != n]}) for n in good]
            else:
                rows = [one(n) for n in good]                    # the counts differ - no share claimed
        sn = sent if len(sent) <= 420 else sent[max(0, vm.start() - 260):vm.end() + 160]
        if not rows:
            x = cur[0] if cur else None
            who = _who(subj)
            if x is not None and not [n for n in cand if not mine(n)] and who and (not x["cmp"] or re.match(r"(?:one|two|three|four|five|six|seven|eight|a\s+single|only|single)\b", who, re.I)):
                gr = {"pct": None if x["cmp"] else x["n"], "of": ofw, "kind": kind, "who": who, "text": sn[:420], "yr": yr, "base": base, "hi": x.get("hi")}
                if x["cmp"]:
                    gr.update(atLeast=True, min=x["n"])
                if len(cur) > 1 and how in ("one", "years") and not x["cmp"] and not comb:
                    gr["each"] = [y["n"] for y in cur][:6]       # 'two customers accounted for 20 % and 10 %'
                groups.append({k: v for k, v in gr.items() if v is not None or k == "pct"})
            return
        for r in rows:
            r = {k: v for k, v in r.items() if v not in (None, []) or k == "pct"}
            if base:
                r["base"] = base
            if yr:
                r["yr"] = yr
            cu = bool(cue_s or r["name"] in _GOVNAMES or r["name"].startswith("U.S. ") or sfx.search(r["name"]))
            found.append(dict(r, atLeast=bool(r.get("atLeast")), all=bool(r.get("all")), of=ofw, kind=kind, cue=cu, text=sn[:420]))
            line.append(r["name"])

    def spans_of(s):
        return _name_spans(s, lambda w: known_core(w, known, tickers) is not None)

    def listed(cl, spans, govs):
        """The names a subject lists - without headings, words that describe another ('Shell eggs') and owners of the buyer."""
        nm = []
        for n, a, e in spans:
            mg = re.fullmatch(r"Usgovt(\d+)x", n)
            if mg:
                nm.append(govs[int(mg.group(1))])
                continue
            if re.match(r"\s*:", cl[e:]):
                continue                                         # a heading ('Africa & APAC: Bharti Airtel …')
            f = re.match(r"\s+([a-z][a-z\-]*)", cl[e:])
            if f and f.group(1) not in _AFTER_NAME and not f.group(1).endswith("ly"):
                continue                                         # 'Shell eggs accounted', 'SaaS subscriptions', 'Apple Inc. products'
            if re.search(r"['’]s?(?:\s|$)", n) and (re.search(r"['’]s?$", n) or not known_core(n, known, tickers)) \
                    and re.match(r"\s+(?:\w+\s+){0,3}(?:" + _CWORD + r"|largest|revenues?|sales)\b", cl[e:], re.I):
                continue                                         # 'Kronos' largest ten customers', 'WhiteFiber's Initial Customer'
            if mine(n) and re.search(r"\b(?:of|by|with|to|for)\s+(?:the\s+)?$", cl[:a]):
                continue                                         # '… is a customer of Verisk, and our revenue from it was …'
            if re.search(r"\b(?:our|the\s+Company['’]s)\s+$", cl[:a]) and not known_core(n, known, tickers):
                continue                                         # 'our Bernstein …'
            nm.append(n)
        return nm

    prev_sent = ""
    for sent in _sentences_10k(t):
        ctx, prev_sent = prev_sent, sent
        line.clear()
        if len(sent) > 1400 or not re.search(r"\d\s*%|percent|substantially all|nearly all|majority", sent, re.I) or not re.search(r"\b(?:" + _REVW + r")\b", sent, re.I):
            continue
        if re.search(r"\b(?:internal\s+control|acquisitions?|acquired|total\s+assets|goodwill|Form\s+10-K)\b", sent, re.I) or re.search(r"\bTotal\s+100\s*%", sent):
            continue                                       # z293: an acquisition's share of sales / assets, not a buyer; a table of parts
        sent = re.sub(r"^\d{0,3}\s*Table of Contents\s*", "", sent)
        cue_s = bool(_CUE.search(sent) or _CUE.search(ctx[-300:]))
        for r in _share_table(sent, cue_s):                    # 'Target 18 % 23 % 25 % Walmart 13 % 16 % 17 %'
            at = r.pop("at")
            if r.get("who"):
                groups.append({k: r[k] for k in ("pct", "of", "kind", "who", "yr")} | {"text": sent[:420]})
            elif not mine(r["name"]) and real(r["name"]) and buyer(r["name"], sent[:at], [], cue_s):
                found.append(dict(r, cue=True, text=sent[:420]))
        for vm, nm, subj, g, sh, how in _turned_round(sent):   # '68% of our revenue was from the U.S. government'
            add(sent, vm, nm, subj, sh, how, g, False, cue_s)
        last_names, last_end, last_g, last_subj = [], 0, None, ""
        verbs = list(_CVERB.finditer(sent))
        for i, vm in enumerate(verbs):
            nxt = verbs[i + 1].start() if i + 1 < len(verbs) else len(sent)
            w = re.compile(r",?\s+with\s+(?:no|none|each|an?\s+additional|the\s+(?:remaining|largest))\b").search(sent, vm.end(), nxt)
            stop_ = w.start() if w and _SH.search(sent, vm.end(), w.start()) else nxt      # ', with no customer over 3 %' is another statement
            sh = _shares(sent, vm.end(), stop_)
            region = sent[vm.end():stop_]
            allm = None if sh else re.match(r"\s*(?:for\s+)?(?:(?:substantially|nearly|almost|virtually)\s+all|(?:the|a)\s+majority)\s+(?=of\b)", region, re.I)
            if not sh and not allm:
                continue
            raw = sent[last_end:vm.start()]
            cut = [m.end() for m in re.finditer(r"\d\s*%\s+(?=(?:[A-Z][a-z]+|A)\s)", raw)]
            if cut:                                              # a table before the sentence: '… Traton SE 10 % 11 % 11 % Two customers'
                raw = raw[cut[-1]:]
            subj = _own_clause(raw)
            if allm:
                m = _OFN.match(sent, vm.end() + allm.end())
                gs = [{"shares": [], "m": m}] if m else []
            else:
                gs = _share_groups(sent, sh, min(len(sent), vm.end() + 420))
            which = bool(last_subj) and re.fullmatch(r"[\s,;]*(?:and\s+)?(?:which|that|who)\s*", raw) is not None
            if not gs and sh and last_g is not None and (which or re.search(r"\bof\s+which\b", raw, re.I) or (
                    not re.match(r"[\s)]*of\b", sent[sh[0]["e"]:nxt]) and re.match(r"\s*(?:(?:approximately|about|nearly|only|roughly|another|an\s+additional)\s+)*$", sent[vm.end():sh[0]["s"]]))):
                gs = [{"shares": sh, "m": last_g}]              # '44% of net sales, of which a single customer … accounted for 23%', '…, and our largest one 9%.'
            if which:
                subj = last_subj
            end_ = max([x["e"] for x in sh] + [g["m"].end() for g in gs if g["m"].end() <= nxt] + [vm.end()])
            last_end = max(last_end, end_)
            if not gs:
                continue
            last_g, last_subj = gs[0]["m"], subj
            if re.match(r"\s*(?:as\s+follows|as\s+presented|shown|presented|summarized)\b", region):
                continue                                         # a table's opening words: _share_table reads the table
            neg = None
            for neg in _NEG.finditer(subj):
                pass
            if neg and not re.search(r"\b(?:our|the|its|these|two|three|four|five|one)\s+(?:[\w-]+\s+){0,4}" + _CWORD + r"\b", subj[neg.end():], re.I) or (_SKIPSUBJ.search(subj) and not re.search(r"\b" + _CWORD + r"\b|\b(?:sales|sold)\s+to\b", subj, re.I)):
                continue
            if re.search(r"\bsales\s+of\b(?!\s+(?:our|its)\s+products\s+to)", subj, re.I) and not re.search(r"\bsales\s+to\b|\bto\s+[A-Z]", subj):
                continue                                         # a product line, not a customer
            if (re.search(r"\b(?:product\s+lines?|products?|brands?|franchises?|programs?|platforms?|drugs?|therapies|segments?|subscriptions?|subsidiaries)\b", re.sub(r"\band\s+(?:its\s+)?(?:affiliates|subsidiaries)|\bits\s+subsidiaries", " ", subj), re.I)
                    and not _BUYSIDE.search(subj)):
                continue                                         # a product, a brand, a segment or a unit, not a buyer
            if re.search(r"\bour\s+(?:\w+\s+){0,4}subsidiar(?:y|ies)\b", subj, re.I):
                continue
            if re.search(r"\bsales\s+of\s+[A-Z][^,;%]{1,50}\bproducts\b", sent) and re.search(r"\bsales\s+from\b", subj, re.I):
                continue                                         # TD SYNNEX: 'sales of Apple products comprised 12%, and sales from HP 10%' - its vendors
            if re.search(r"\bcustomers?['’]?s?\s+(?:location|domicile|geograph)|\brevenues?\s+from\s+(?:the\s+)?(?-i:United\s+States|U\.S\.(?!\s+(?:[Ff]ederal\s+)?[Gg]overnment)|North\s+America|EMEA|Europe|Asia|China|Japan)\b|"
                         r"\b(?:international|foreign|domestic|overseas|export)\s+(?:net\s+|product\s+)?(?:sales|revenues?|customers?|clients?|markets?|operations|shipments|business|segments?)\b|"
                         r"\boutside\s+(?:of\s+)?the\s+(?:United|U\.S)|(?-i:\b(?:geograph\w*|regions?|regional|countr(?:y|ies))\b)|"
                         r"\b(?:customers?|clients?|sales)\s+(?:located\s+|based\s+|headquartered\s+)?in\s+(?:the\s+)?(?-i:[A-Z])(?!\w*\s+aggregate)", subj, re.I):
                continue                                         # where the sales are, not who buys (z354: 'International Paper' is a buyer)
            if not re.search(r"\b" + _CWORD + r"\b", subj, re.I) and re.search(r"(?:\b(?:[Oo]ur|[Ii]ts)\b[^,;]{0,40}|['’]s?\s+(?:\w+\s+){0,2})\b(?:revenues?|sales)\b(?!\s+(?:\w+\s+){0,2}(?:from|to|under|with|through)\b)[^,;]{0,80}$", subj) \
                    and not re.search(r"\b(?:to|from|with|through)\s+(?:the\s+|our\s+|its\s+)?(?:\w+\s+){0,6}[A-Z]", subj):
                continue                                         # the filer's or a unit's own revenue ('GRE's revenues represented 95%')
            member = False
            cl = _clean_subject(subj)
            inc = re.search(r"[,(]?\s*\b(?:which\s+)?includ(?:ing|es?)\s+(?=(?:the\s+)?(?:[A-Z]|7-))", cl)
            govs = []

            def gsub(m):
                govs.append(_gov_name(m))
                return f" Usgovt{len(govs) - 1}x "
            if inc:
                before = _GOVN.sub(gsub, cl[:inc.start()])
                if [n for n in listed(before, spans_of(before), govs) if real(n)]:
                    cl = cl[:inc.start()]                        # 'Walmart Inc. and its affiliates, including Sam's Club'
                else:
                    member = not re.search(r"\b(?:largest|top|major|significant|principal)\s+(?:\w+\s+){0,2}" + _CWORD + r"\s*$", cl[:inc.start()].rstrip(" ,("), re.I) \
                        or bool(re.search(r"\bthese\b", cl[:inc.start()]))      # one of a group: the share is the group's
                govs.clear()
            cl = _GOVN.sub(gsub, cl)
            spans = spans_of(cl)
            nm = listed(cl, spans, govs)
            nm = [n for i2, n in enumerate(nm) if n not in nm[:i2]]
            if "U.S. government" in nm:                          # its agencies are the government ('three federal agencies, the BOP, ICE and the U.S. Marshals Service')
                nm = [n for n in nm if n == "U.S. government" or not (n.startswith("U.S. ") or n in ("BOP", "ICE", "USMS", "DHS", "HHS", "VA", "NASA", "FAA", "IRS", "CMS"))]
            pinned = _pinned(cl, spans, sent, gs[0]) if not allm else []
            if pinned:                                           # 'only Bank of America (4.3%) and Asurion (3.5%) accounted for more than 3%'
                for n, x in pinned:
                    add(sent, vm, [n], subj, [x], "one", gs[0], False, cue_s, region, nm)
                continue
            if which and not nm:
                nm = last_names
            if not nm and last_names and re.match(r"[\s,;]*(?:and\s+)?(?:together|collectively|combined|in\s+(?:the\s+)?aggregate)\b", raw[-60:].lstrip() if len(raw) > 60 else raw, re.I):
                nm = last_names                                  # '…, each more than 10%, and together made up 45.7%'
            if len(nm) > 8:
                continue                                         # a list of brands or products, not of buyers
            if nm:
                last_names = nm
            if not nm and sh and re.fullmatch(r"was|were", vm.group(0), re.I) and re.search(r"\b" + _CWORD + r"\b", subj, re.I):
                c2 = _GOVN.sub(gsub, _clean_subject(sent[vm.end():sh[0]["s"]]))      # 'our largest customers were Amazon and Wal-Mart with 11 % and 9 %'
                nm = listed(c2, spans_of(c2), govs)
                last_names = nm or last_names
            for gi, g in enumerate(gs):
                stop = gs[gi + 1]["shares"][0]["s"] if gi + 1 < len(gs) and gs[gi + 1]["shares"] else stop_
                how = _year_shares(sent, g["shares"], 0, max(stop, g["shares"][-1]["e"]), vm.start() - len(raw)) if g["shares"] else None
                n2, s2 = nm, subj
                if gi and g["shares"]:
                    mid = sent[gs[gi - 1]["m"].end():g["shares"][0]["s"]]
                    if re.search(r"\bwith\b[^%]*\b(?:" + _CWORD + r"|" + _CAPW + r")\b[^%]*\b(?:accounting|representing|contributing|comprising)\b", mid):
                        s2 = mid[re.search(r"\bwith\b", mid).end():]      # '…, with two customers accounting for approximately 12% and 11%'
                        c2 = _GOVN.sub(gsub, _clean_subject(s2))
                        n2 = listed(c2, spans_of(c2), govs)
                add(sent, vm, n2, s2, g["shares"], how, g, member, cue_s, region)
        for n, x, g in _in_brackets(sent):                       # 'one customer that represented 28% … (i.e., Amazon, …)'
            if real(n) and not mine(n):
                kind = "receivables" if "receivable" in g.group("of").lower() else "revenue"
                found.append({"name": n, "pct": x["n"], "atLeast": False, "all": False, "of": re.sub(r"\s+", " ", g.group("of")).lower(), "kind": kind,
                              "cue": True, "text": sent[:420], **({"yr": x["yr"]} if x.get("yr") else {})})
    best = _best_rows(found)
    return {"customers": best[:16], "groups": _best_groups(groups, best)[:6]}


def _own_clause(raw):
    """The subject's own clause: after '…, of which' (not 'each of which'), after a finished clause and a semicolon."""
    m = None
    for m in re.finditer(r"(?<!each )(?<!all )(?<!both )(?<!some )(?<!most )(?<!many )(?<!none )(?<!venture )\bof\s+which\b", raw, re.I):
        pass
    if m and re.search(r"[A-Z][a-z]", raw[m.end():]) and _name_spans(re.sub(r"[()“”\"]", " ", _GOVN.sub(" Usgovt ", raw[m.end():]))):
        raw = raw[m.end():]
    k = raw.rfind(";")
    if k >= 0 and re.search(r"\b(?:is|are|was|were|has|have|accounted|represented)\b", raw[:k]) and _name_spans(raw[k + 1:]):
        raw = raw[k + 1:]
    return raw


def _pinned(cl, spans, sent, g):
    """Names with their own share in brackets right behind them."""
    out = []
    for n, a, e in spans:
        m = re.search(re.escape(n) + r"\s*\(\s*(\d{1,3}(?:\.\d+)?)\s*%\s*\)", sent)
        if m:
            ys = [int(y) for y in re.findall(rf"\b({_Y})\b", sent)]
            out.append((n, {"n": float(m.group(1)), "cmp": "", "s": m.start(1), "e": m.end(), "yr": max(ys) if ys else None}))
    return out


_ROUND = re.compile(r"(?P<sh>\d{1,3}(?:\.\d+)?\s*(?:%|percent))\s+(?P<ofx>of\s+[^,;%]{3,80}?)\s+(?:(?:was|were|is|are|has\s+been|have\s+been)\s+)?"
                    r"(?:(?:derived|generated|earned|made|attributable|attributed|sold|recognized|received|billed)\s+)?(?:directly\s+or\s+indirectly\s+)?"
                    r"(?:from|to|with)\s+(?:sales\s+to\s+)?(?=(?:the\s+)?(?:[A-Z]|7-))(?P<who>[^,;%]{2,80})", re.I)


def _turned_round(sent):
    """'68% of our consolidated revenue was from the U.S. government', '32% of our sales were made to Asahi and 66% …': the
    share first, the buyer behind it -> (match, names, clause, share group, shares, how)"""
    for m in _ROUND.finditer(sent):
        g = _OFN.match(m.group("ofx"))
        if not g or g.end() < len(m.group("ofx").rstrip()) or re.match(r"of\s+(?:the\s+)?(?:segment|aggregate)", m.group("ofx"), re.I):
            continue
        gm = _OFN.match(sent, m.start("ofx"))
        if not (gm and (re.match(r"our|its|their|the\s", gm.group("own") or "", re.I) or re.search(r"\b(?:total|consolidated|net)\b", gm.group("adj") + gm.group("of"), re.I))):
            continue                                             # 'consumer purchases from Velocity'
        who = re.split(r"\s+and\s+\d|(?<=[a-z]{3})\.\s", m.group("who"))[0]
        who = re.split(r"\b(?:in|during|for|as|which|that|where|under|pursuant|through|while|compared)\b", who)[0]
        govs = []

        def gsub(x):
            govs.append(_gov_name(x))
            return f" Usgovt{len(govs) - 1}x "
        cl = _GOVN.sub(gsub, _clean_subject(who))
        nm = []
        for n, a, e in _name_spans(cl):
            mg = re.fullmatch(r"Usgovt(\d+)x", n)
            f = re.match(r"\s+([a-z][a-z\-]*)", cl[e:])
            if mg:
                nm.append(govs[int(mg.group(1))])
            elif not (f and f.group(1) not in _AFTER_NAME and not f.group(1).endswith("ly")):
                nm.append(n)
        if not gm or not nm or len(nm) > 4:
            continue
        x = {"n": float(re.match(r"[\d.]+", m.group("sh")).group(0)), "cmp": "", "s": m.start("sh"), "e": m.end("sh")}
        if re.search(r"(?:less|fewer|lower)\s+than\s*(?:approximately\s*)?$|under\s*$|below\s*$", sent[:m.start()], re.I):
            continue
        ys = [int(y) for y in re.findall(rf"\b({_Y})\b", sent[m.end():m.end() + 60])] or [int(y) for y in re.findall(rf"\b({_Y})\b", sent[:m.start()])]
        x["yr"] = max(ys) if ys else None
        yield m, nm, "sales to " + m.group("who"), {"shares": [x], "m": gm}, [x], "one"


def _in_brackets(sent):
    """'The Company had one customer that represented 28 % of total revenue … (i.e., Amazon, …)' -> [(name, share, the 'of' match)]"""
    out = []
    for m in re.finditer(r"\b(?:one|a\s+single|our\s+largest)\s+" + _CWORD + r"\s+(?:that|which|who)?\s*(?:individually\s+)?(?:represented|accounted\s+for|comprised|constituted)\b", sent, re.I):
        b = re.compile(r"\(\s*(?:i\.e\.\s*,?\s*)?((?:[A-Z]|7-)[^()]{1,120})\)").search(sent, m.end(), min(len(sent), m.end() + 260))
        if not b:
            continue
        sh = _shares(sent, m.end(), b.start())
        g = _OFN.search(sent, m.end(), b.start())
        nm = _name_spans(b.group(1))
        if len(sh) == 1 and not sh[0]["cmp"] and g and nm:
            _year_shares(sent, sh, 0, b.start())
            out.append((nm[0][0], sh[0], g))
    return out


_CELL = r"(?:\d{1,3}(?:\.\d+)?\s*%?|\*+|[—–-]+\s*%?|N/?A|<\s*10\s*%?)(?=[\s.;]|$)"


_TDATE = rf"(?:(?:[Aa]s\s+of|[Yy]ears?\s+[Ee]nded|[Ff]iscal(?:\s+[Yy]ear)?)\s+)?(?:[A-Z][a-z]{{2,8}}\s+\d{{1,2}}\s*,\s*)?{_Y}"
_THEAD = re.compile(rf"(?<![\d,] )(?:{_TDATE}\s+){{1,2}}{_TDATE}\s+(?=[A-Z7])")
_UNNAMED = re.compile(r"(?:(?:Direct|End|Distribution)\s+)?(?:Customer|Distributor|Client|Vendor|Supplier|Tenant|Partner|Reseller|Purchaser|Payor|REP|Wholesaler)\s+(?:[A-Z]|\d{1,2})")


def _share_table(sent, cue):
    """A table in the text: years across, one buyer a line. -> [{name | who, pct, yr, of, kind, atLeast, all, at}] - the newest
    year that has a number ('*' and '—' are under 10 % or none); 'Customer A' stays unnamed (who)."""
    out = []
    for h in _THEAD.finditer(sent):
        yrs = [int(y) for y in re.findall(_Y, h.group(0))]
        if len(set(yrs)) != len(yrs) or max(yrs) - min(yrs) != len(yrs) - 1:
            continue
        pre = sent[:h.start()]
        g = None
        for g in _OFN.finditer(pre):
            pass
        g2 = re.search(r"(?:%|percent(?:age)?)\s+of\s+(?:\w+\s+){0,3}?(" + _REVW + r")\s*$", pre.rstrip(), re.I)
        if not (cue and (g2 or g and (_CUE.search(pre) or re.search(r"\b" + _CWORD + r"\b", pre, re.I)))):
            continue
        ofw = re.sub(r"\s+", " ", (g2.group(1) if g2 else g.group("of"))).lower()
        kind = "receivables" if "receivable" in ofw else "supplier" if "purchase" in ofw else "revenue"
        row = re.compile(r"(?P<name>(?:[A-Z]|7-)(?:[\w&.,'’\-/()“” ]{1,70}?)?)\s+(?P<cells>(?:" + _CELL + r"\s*){" + str(len(yrs)) + r"})(?=[\s.;]|$)")
        p, n0 = h.end(), 0
        while True:
            m = row.match(sent, p)
            if not m or ("%" not in m.group("cells") and n0 == 0):
                break
            cells = re.findall(_CELL, m.group("cells"))
            name = re.sub(r"\([^()]*\)", " ", m.group("name")).strip()
            nums = [(y, float(re.match(r"[\d.]+", c).group(0))) for y, c in zip(yrs, cells) if re.match(r"\d", c)]
            r = {"pct": None, "yr": None, "atLeast": False, "all": False, "of": ofw, "kind": kind, "at": h.start()}
            if nums:
                r["yr"], r["pct"] = max(nums)
                un = _UNNAMED.search(name)
                nm = _name_spans(name)
                if un and un.end() == len(name) or re.fullmatch(r"[A-Z]", name) and re.search(r"\bCustomer\b", pre[-40:]):
                    out.append(dict(r, who=un.group(0) if un else "Customer " + name))
                elif len(nm) == 1:
                    out.append(dict(r, name=nm[0][0]))
            n0 += 1
            p = m.end()
            while p < len(sent) and sent[p] == " ":
                p += 1
    return out


def _best_rows(found):
    """One line per buyer and kind: a stated share of the whole company of the newest year first; 'Spotify' and 'Spotify AB' are
    one buyer. What another sentence adds is kept: two names with 51 % together, each over 10 %."""
    now = max([c["yr"] for c in found if c.get("yr")] + [0])

    def rank(c):
        return (c.get("base") is None, (c.get("yr") or 9999) >= now, c.get("pct") is not None, c.get("together") is not None, bool(c.get("atLeast") or c.get("all")), c.get("yr") or 9999,
                bool(c.get("cue")), len(name_core(c["name"])))
    best = {}
    for c in found:
        k = (name_core(c["name"]), c["kind"])
        same = next((q for q in best if q[1] == k[1] and min(len(q[0]), len(k[0])) >= 3 and (q[0].startswith(k[0]) or k[0].startswith(q[0]))), k)
        o = best.get(same)
        if o is None:
            best[k] = c
            continue
        a, b = (c, o) if rank(c) > rank(o) else (o, c)
        if a.get("pct") is None and a.get("together") is not None and b.get("atLeast") and not a.get("atLeast") and b.get("base") == a.get("base"):
            a = dict(a, atLeast=True, **({"min": b["min"]} if b.get("min") else {}))
        best.pop(same)
        best[(name_core(a["name"]), a["kind"])] = a
    return sorted(best.values(), key=lambda c: (c["kind"] != "revenue", c.get("base") is not None, -(c.get("pct") or c.get("together") or 0)))


def _best_groups(groups, named=()):
    """The unnamed buyers of the newest year: 'our ten largest customers' once per figure they are a share of. Left out: 'these
    customers' (they point at others), an older year's, and the unnamed twin of a named one ('one customer … 28%' is Amazon)."""
    plain = [g for g in groups if not re.match(r"(?:this|these|those|such)\b(?!\s+of\b)", str(g.get("who")), re.I)]
    groups = plain if named or plain else groups
    now = {}
    for x in list(groups) + list(named):
        now[x["kind"]] = max(now.get(x["kind"], 0), x.get("yr") or 0)
    twin = {(c["kind"], c["pct"]) for c in named if c.get("pct") is not None}
    out, seen = [], set()
    for g in sorted(groups, key=lambda g: g.get("pct") is None):       # a figure before 'more than 10 %'
        k = (str(g.get("who")).lower(), g["kind"], g.get("base"))
        v = (g.get("pct"), g.get("min"), g["kind"], g.get("base"))
        if (g.get("yr") or 9999) < now[g["kind"]] or k in seen or v in seen or ("each" not in g and (g["kind"], g.get("pct")) in twin):
            continue
        seen |= {k, v}
        out.append(g)
    return sorted(out, key=lambda g: (g["kind"] != "revenue", g.get("base") is not None, g.get("pct") is None))


def _who(subj):
    """The unnamed customers a share belongs to, in the filing's words: 'our ten largest customers', 'Customer A', 'A group
    of four customers', 'The largest of these wholesalers', 'Industrial customers'."""
    m = re.search(r"\b(?:[Cc]ustomer|[Dd]istributor|[Cc]lient|[Ww]holesaler|[Pp]ayor|[Pp]ayer|[Pp]artner|[Tt]enant|[Vv]endor|[Ss]upplier)\s+(?:[A-Z]|\d{1,2}|One|Two|Three|Four|Five)\b(?!['’])", subj)
    if m:
        return m.group(0)[0].upper() + m.group(0)[1:]
    k = re.search(r",?\s*\(?\bincluding\b", subj)
    if k and re.search(r"\b" + _CWORD + r"\b", subj[:k.start()], re.I):
        rel = re.search(r"\b" + _CWORD + r"\s*,?\s*(?:that|which|who)\b", subj[k.end():], re.I)
        subj = subj[k.end():] if rel else subj[:k.start()]       # 'major customers, including two large customers that constituted 24%' / 'commercial
    last = None                                                 # customers, including major airlines and OEM suppliers'
    for last in re.finditer(r"\b(?:" + _CWORD + r"|(?<=largest )accounts\s+receivable\s+balances|(?<!doubtful )accounts?(?!\s+receivable))\b(?!-|\s+(?:revenues?|balances?|location|base|pay|traffic|purchases|service|deposits|relationships?)\b)", subj, re.I):
        pass
    if not last:
        return None
    a = max(0, last.start() - 70)
    cut = [x.end() for x in re.finditer(r"[,;:]", subj[a:last.start()])]
    a += cut[-1] if cut else 0                                     # '…, and our largest customer' -> after the last comma
    d = re.search(r"\b(?:our|its|the|these|those(?!\s+of)|such|this|their|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twenty|\d{1,2}(?=\s+[a-z]))\b",
                  subj[a:last.end()], re.I)
    if not d:
        d = re.search(r"\b(?:(?!(?:and|or|of|from|to|with|in|by|for|between|sales|revenues?)\b)(?<![\w’'])[A-Za-z][\w’'-]*\s+){1,2}$", subj[a:last.start()])
    w = subj[a + d.start() if d else last.start():last.end()]
    w = re.sub(r"\s+", " ", w).strip(" ,")
    k = [x.end() for x in re.finditer(r"\b(?:was|were|is|are|from|with|that|which|had|have|has|derived|between|to)\s+(?=\S)", w, re.I)]
    w = w[k[-1]:] if k else w                                      # z354: 'our total gross revenue was from our top four customers'
    if re.fullmatch(r"(?:(?:Major|Significant|Principal|Key|Largest)\s+)?(?:Customers|Clients|Suppliers|Vendors|Tenants|Distributors|CUSTOMERS)", w):
        return None                                                # a heading
    return w[:80] or None


_CUE = re.compile(r"\b(?:customers?|clients?|distributors?|wholesalers?|retailers?|resellers?|tenants?|lessees?|payors?|payers?|sales\s+to|sold\s+to|revenues?\s+from|"
                  r"purchases?\s+from|purchased\s+from|suppliers?|vendors?|licensees?|counterpart(?:y|ies)|concentration|purchasers?|contracts?\s+with|"
                  r"to\s+whom\s+we)\b", re.I)
_CORE_DROP = set("the inc incorporated corp corporation co company com ltd limited llc plc nv sa ag se lp holdings holding group "
                 "de del n v s a l p l l c and its affiliates subsidiaries".split())


def name_core(s):
    """A company name's condensed core for matching: 'Walmart Stores, Inc.' -> 'walmartstores', 'WAL MART STORES INC' ->
    'walmartstores', 'CLOROX CO /DE/' -> 'clorox', 'The Home Depot, Inc.' -> 'homedepot', 'AT&T Inc.' -> 'atandt'."""
    x = re.sub(r"/[A-Za-z]{2,4}(?:/|(?=\s|$))", " ", str(s or ""))       # EDGAR's state tags: 'CLOROX CO /DE/' (z354: not 'Amazon/Whole Foods')
    x = x.lower().replace("&", " and ").replace("’", "'")
    x = re.sub(r"'s\b", "", x)
    w = [{"cos": "companies"}.get(y, y) for y in re.split(r"[^a-z0-9]+", x) if y]      # z293: 'TJX Cos., Inc. (The)'
    while w and w[0] in ("the",):
        w = w[1:]
    while len(w) > 1 and w[-1] in _CORE_DROP:
        w = w[:-1]
    return "".join(w)


_NOT_A_NAME = _CORE_DROP | {"the", "and", "of", "de", "new", "adr", "ads", "class", "holding", "holdings", "group", "international", "global", "company",
                            "companies", "corporation", "incorporated", "limited", "ordinary", "common", "shares", "trust", "industries"}


def same_company(a, b, ticker=None):
    """z348: can two spellings be one company's? True: a distinctive word in common ('British American Tobacco PLC' and
    '… p.l.c.'), or one's first word begins the other's ('Jinko Holdings', 'JinkoSolar'). False: nothing in common ('Airbus SE'
    and 'AAR Corp.'). None: nothing to compare - a name is missing, or the books only have the ticker for one."""
    if ticker and str(b or "").upper() == str(ticker).upper():
        return None
    A, B = ([w for w in re.split(r"[^a-z0-9]+", str(x or "").lower()) if len(w) > 1 and w not in _NOT_A_NAME] for x in (a, b))
    if not A or not B:
        return None
    if set(A) & set(B):
        return True
    x, y = sorted((A[0], B[0]), key=len)
    return len(x) >= 4 and y.startswith(x)


def company_display(name):
    """z348: an SEC registrant name for display: 'HUNTINGTON BANCSHARES INC /MD/' -> 'Huntington Bancshares Inc'; one already in
    mixed case stays as it is."""
    s = re.sub(r"\s*/[A-Z]{2,4}/?\s*$", "", str(name or "")).strip()
    if not s or s != s.upper():
        return s or None
    keep = {"LP", "LLC", "PLC", "USA", "US", "NV", "SA", "AG", "SE", "II", "III", "IV"}

    def word(m):
        w = m.group(0)
        if w in keep or "&" in w or (w != "LTD" and len(w) <= 4 and not re.search("[AEIOUY]", w)):
            return w                                         # 'AT&T', 'LVMH', 'MGM'
        return w.capitalize()
    return re.sub(r"[A-Z][A-Z'&]*", word, s)


def _is_self(n, me):
    c = name_core(n)
    return bool(c) and any(c == m or (len(m) >= 5 and c.startswith(m)) for m in me)


_CURATED = None


def curated():
    """z354: the name cores of config/company_aliases.json - names written by hand, so a short one ('Lowe's', 'Ford') is one."""
    global _CURATED
    if _CURATED is None:
        try:
            _CURATED = {name_core(a) for a in (json.loads((Path(__file__).resolve().parents[1] / "config" / "company_aliases.json").read_text())
                                               .get("aliases") or {})} - {""}
        except (OSError, ValueError):
            _CURATED = set()
    return _CURATED


def known_core(name, known, tickers=None):
    """z293: the name core a known company answers to ('Amazon/Whole Foods Market' -> 'amazon' when Amazon is known), or
    None. A one-word name needs a core of 5+ letters ('Walgreens', 'Lennar') or to be a ticker the books list written
    in capitals ('GM', 'TJX') - 'Form' (of 'Form 10-K') is no company."""
    if not known:
        return None
    for part in [name] + (str(name).split("/") if "/" in str(name) else []):
        part = part.strip()
        c = name_core(part)
        if not c or c not in known:
            continue
        if len(part.split()) >= 2 or len(c) >= 5 or c in curated() or (part.isupper() and (tickers is None or part.replace("&", "") in tickers
                                                                         or part in tickers)):
            return c
    return None


def _word(tk):
    w = tk.strip(".,;:()\"“”").replace("’", "'")
    return w[:-2] if w.endswith("'s") else w


def customer_name_ok(name, known=None, tickers=None, lower=None):
    """z293: is a name a 10-K reader may list as a customer? Yes for the U.S. government, a company the books or the SEC
    know by that name (known: name cores), a name ending in a corporate suffix ('Albertsons Companies, Inc.'); else only
    with evidence from the filing itself (lower: the words the filing writes in lower case) - one word in it the filing
    never writes in lower case ('Trafigura', 'Walgreens'), not a sentence word ('Furthermore', 'Minimum'), a place
    ('California', 'Phoenix'), an acronym the books don't list as a ticker ('AUM', 'NGLs'), a possessive ('Sterno's' -
    the filer's own unit), a '-affiliated' compound or a division / segment. lower None: no evidence - the first three
    only (a block made over from the sentences it kept)."""
    n = str(name or "").strip()
    if not n:
        return False
    if n == "U.S. government" or known_core(n, known, tickers):
        return True
    if re.search(r"-(?:affiliated|enabled|based|owned|plus|price|fee)\b", n, re.I) or re.search(r"\b(?:Division|Segment|Business\s+Unit)\b", n):
        return False
    toks = n.replace("/", " ").split()
    if not toks or re.search(r"['’]s$", toks[-1]):
        return False
    if len(toks) >= 2 and re.search(r"(?:^|[\s,])" + _SUFFIX + r"$", n) and not all(t.isupper() for t in toks if re.search(r"[A-Za-z]{2}", t)):
        rest = [_word(x).lower() for x in toks if not re.fullmatch(_SUFFIX + r",?", x.strip(","))]
        if any(w and re.search(r"[a-z]{2}", w) and w not in _NOT_NAME and w not in _SENT_ADV and w not in _GEO and w not in _STATES
               for w in rest):
            return True                                    # 'Albertsons Companies, Inc.' - not 'a Korean Company'
        return False
    if lower is None:
        return False
    for tk in toks:
        w = _word(tk)
        lw = w.lower()
        if not re.search(r"[A-Za-z]{2}", w) or lw in _NOT_NAME or lw in _SENT_ADV or lw in _GEO or lw in _STATES:
            continue
        if w.isupper():
            if tickers and w in tickers and len(toks) == 1 and w not in _ACRO_NOT:
                return True
            continue
        if lw not in lower:
            return True
    return False


def _thing(n, text):
    """z354: a name-like word that is no buyer: a heading or a table's word, a place, or - by how the filing uses it - the
    filer's own product, unit or fee ('Activation revenue', 'the Azar app', 'sales of Eliquis', 'Trio ®')."""
    if re.match(r"(?:Government|Commonwealth|State|City|County|Province|Republic|University|Ministry)\s+of\s", str(n)):
        return False                                           # z354: 'the Government of Puerto Rico' buys
    toks = [_word(x) for x in str(n).replace("/", " ").split()]
    core = [w.lower() for w in toks if w and not re.fullmatch(_SUFFIX, w)]
    if not core or all(w in _NO_BUYER or w in _PLACES or w in _GEO or w in _STATES or w in _NOT_NAME for w in core):
        return True
    if any(w in ("agreement", "agreements", "risks", "income", "coffeehouses") for w in core) or re.match(r"(?:Non|Write|Profit|Investment|Company|Self|Pre|Post)-", str(n)):
        return True
    if len(toks) == 1 and toks[0].isupper() and toks[0].replace(".", "") in _ACRO_NOT:
        return True
    if not text or re.search(r"(?:^|[\s,])" + _SUFFIX + r"$", str(n)):
        return False
    e = re.escape(str(n))
    return len(re.findall(rf"\b{e}\s*(?:®|™)|\b{e}\s+(?:segments?|revenues?|solutions?|products?|offerings?|business(?:es)?|fees?|services|app|platform|brands?|"
                          rf"subscriptions?|transactions?)\b|\b(?:sales|revenues?)\s+of\s+{e}\b", text)) >= 2


_BUYER = (r"(?:customers?|clients?|tenants?|lessees?|distributors?|wholesalers?|retailers?|resellers?|purchasers?|payors?|payers?|licensees?|partners?|offtakers?|"
          r"sales\s+to|sold\s+to|made\s+to|revenues?\s+from|suppliers?|vendors?|purchases?\s+from|counterpart(?:y|ies))")


def _is_buyer(n, clause, text):
    """z354: is a name nobody knows said to be a buyer? In the clause itself ('our largest customer, Webull, …', 'contracts with
    Caltrans', 'X, to whom we provide …'), or anywhere in the filing right beside it ('customers such as Huawei')."""
    if re.search(rf"\b{_BUYER}\b|\b(?:contracts?|agreements?|leases?)\s+with\b|\bto\s+whom\b", clause, re.I):
        return True
    e = re.escape(str(n))
    who = _BUYER.replace(r"revenues?\s+from|", "")               # z354: 'revenue from Activation' says nothing of a buyer
    return bool(text) and bool(re.search(rf"\b{who}\b[^.;]{{0,90}}\b{e}\b|\b{e}\b[^.;]{{0,60}}\b(?:is|was|are|were|as)\s+(?:an?\s+|our\s+|the\s+|its\s+|one\s+)?(?:\w+\s+){{0,3}}{who}\b", text, re.I))


def _self_token(n, me_tokens, known, me_words=()):
    """z293: a name made only of the filer's own distinctive words ('Gallagher Re' in Gallagher's 10-K, 'Antero' in
    Antero Midstream's) - unless it is another company the books know ('Antero Resources')."""
    if not me_tokens or known_core(n, known, None):
        return False
    ws = [_word(x).lower() for x in str(n).replace("/", " ").split()]
    ws = [w for w in ws if len(w) >= 3 and w not in _NOT_NAME and w not in _CORE_DROP]
    if any(len(w) >= 7 and any(w != m and (m.startswith(w) or m.endswith(w)) for m in me_tokens) for w in ws):
        return True                                            # z354: 'Bernstein Research Services' at AllianceBernstein
    return bool(ws) and all(w in me_tokens or w in me_words for w in ws) and any(w in me_tokens for w in ws)      # z354: 'XTO Energy' is not Liberty Energy


def k10_list(sub, today, days=K10_DAYS):
    """[(filed, acc, doc, report)] the 10-K filings (annual reports) within `days`, newest first."""
    r = (sub.get("filings") or {}).get("recent") or {}
    cut = (today - timedelta(days=days)).isoformat()
    rows = [(fd, acc, doc, rd) for form, fd, acc, doc, rd in zip(r.get("form") or [], r.get("filingDate") or [],
                                                                 r.get("accessionNumber") or [], r.get("primaryDocument") or [],
                                                                 r.get("reportDate") or [""] * len(r.get("form") or []))
            if form == "10-K" and fd >= cut and doc]
    return sorted(rows, reverse=True)


_NOT_DESC = re.compile(r"\b(?:was\s+(?:incorporated|organized|founded|formed|established)|incorporated\s+in|headquartered|principal\s+"
                       r"executive\s+offices?|our\s+website|web\s+site|free\s+of\s+charge|forward[-\s]looking|Securities\s+and\s+"
                       r"Exchange\s+Commission|telephone\s+number|fiscal\s+year\s+ends?|refer(?:s|red)?\s+to|unless\s+the\s+context|"
                       r"cash\s+position|borrowing\s+capacity|stress\s+tests?|rounding)", re.I)
# z293: a table of contents line ('AutoZone Websites 11 Information about our Executive Officers 11 Item 1A.'), a
# definition ('Board means the Board of Directors'), or who the company is without what it does ('… (“Amplify,” the
# “Company,” “we” …), is a publicly traded Delaware corporation', '… (“ARMOUR”) and its subsidiaries.')
_TOC_DEF = re.compile(r"\bItem\s+\d{1,2}[A-C]?\.(?:\s|$)|(?:\b[A-Za-z][\w’']*\s+\d{1,3}\s+){2,}|\b\d{1,3}\s*\u200b|\bmeans\b|"
                      r"\bis\s+a\s+(?:publicly[\s-]+(?:traded|held)\s+)?(?:[A-Z][a-z]+\s+)?(?:corporation|limited\s+partnership|"
                      r"limited\s+liability\s+company|statutory\s+trust)\b|^[^,]{0,90}\([“\"][^)]{1,120}[”\"]\)\s+and\s+(?:its|their)\s+"
                      r"(?:consolidated\s+)?subsidiaries\.?$")
_DOES = re.compile(r"\b(?:is|are|operat\w+|provid\w+|design\w*|develop\w*|offer\w*|sell\w*|manufactur\w+|make[s]?|making|"
                   r"produc\w+|market\w*|own[s]?|owning|invest\w*|engag\w+|serv\w+|deliver\w*|build\w*|creat\w+|leas\w+|acquir\w+|"
                   r"explor\w+|generat\w+|distribut\w+|help\w*|enabl\w+|combin\w+|focus\w*|specializ\w+|suppl\w+|franchis\w+|"
                   r"licens\w+|discover\w*|commercializ\w+|transport\w*|originat\w+|underwrit\w+|insur\w+|retail\w*|transform\w*|"
                   r"emerg\w+|lead(?:s|ing)?|manag\w+|support\w*|connect\w*|power(?:s|ing)?|was\s+founded|began)\b", re.I)


def profile_ok(p):
    """z293: an Item 1 opening that says what the company does - not a table of contents, a definition or only its legal
    identity."""
    p = str(p or "").strip()
    return bool(p) and len(p) >= 40 and not _TOC_DEF.search(p[:260]) and not _NOT_DESC.search(p[:260]) and bool(_DOES.search(p))


def business_profile(text, company=None, names=None):
    """Item 1's opening - what the company says it is ('The Clorox Company is a leading multinational manufacturer and
    marketer of consumer and professional products …'): the first sentence that describes the business (not where it was
    incorporated, not its website), and the next one when it does too. None when the section or such a sentence isn't
    found. company / names: the filer's names - the paragraph that starts with one is preferred."""
    t = re.sub(r"\s+", " ", str(text or "").replace("\u00a0", " "))
    best = None
    for m in re.finditer(r"\bITEM\s*1\s*[.:\-–—]?\s*BUSINESS\b\.?", t, re.I):
        nxt = t[m.end():m.end() + 400]
        if re.search(r"\bItem\s*1\s*\.?\s*A\b|\bRisk\s+Factors\b", nxt[:160], re.I):
            continue                                                # the table of contents
        best = m
        break
    if not best:
        return None
    w = t[best.end():best.end() + 4000]
    firsts = []
    for x in [company] + list(names or []):
        c = re.sub(r"/[A-Za-z]{2,4}/?", " ", str(x or "")).strip()
        wd = [y for y in re.split(r"[^\w&'’.-]+", c) if y and y.lower() not in ("the",)]
        if wd and len(wd[0]) >= 3:
            firsts.append(wd[0].strip(".,"))
    start = None
    for pat in [r"\b" + re.escape(f) + r"\b" for f in dict.fromkeys(firsts)] + [r"\bWe\b", r"\bThe\s+Company\b", r"\bOur\s+Company\b"]:
        mm = re.search(pat, w[:1200], re.I if pat not in (r"\bWe\b",) else 0)
        if mm and (start is None or mm.start() < start):
            start = mm.start()
    if start is None:
        return None
    if w[max(0, start - 4):start].lower() == "the ":
        start -= 4
    out = []
    for snt in _sentences_10k(w[start:start + 2400])[:10]:
        snt = snt.strip()
        if (len(snt) < 30 or _NOT_DESC.search(snt) or re.match(r"(?:References|Unless|In\s+this|As\s+used|This\s+Annual|See)\b", snt)
                or not profile_ok(snt)):                                   # z293: not a contents line, definition or identity only
            if out:
                break
            continue
        out.append(snt)
        if len(" ".join(out)) > 280 or len(out) == 2:
            break
    p = " ".join(out).strip()
    return (p[:520].rsplit(" ", 1)[0] + "…") if len(p) > 520 else (p or None)


def k10_refresh(k, known=None, tickers=None, company=None, names=None):
    """z293: a 10-K block kept by an older reader (ver < K10_VER), made over from what it kept - nothing fetched: its
    customers (z354: and unnamed groups) read again from their own sentences (strict: a suffix, a known company or the government - the filing's
    other words aren't at hand), their cue kept; its Item 1 opening kept only when profile_ok. The 10-K is read again
    (fetch_sec's k10Re budget); this is what the web shows until then."""
    if not isinstance(k, dict) or (k.get("ver") or 0) >= K10_VER or k.get("err"):
        return k
    cues = {name_core(c.get("name")) for c in k.get("customers") or [] if c.get("cue")}
    trusted = cues if (k.get("ver") or 0) >= 2 else set()        # z354: the z293 reader checked these names against the whole filing
    found, groups = [], []
    for snt in dict.fromkeys(c.get("text") for c in (k.get("customers") or []) + (k.get("groups") or []) if c.get("text")):
        r = customers_10k(snt, company, names, known=known, tickers=tickers, strict=True, trusted=trusted)
        for c in r["customers"]:
            if name_core(c["name"]) in cues:
                c["cue"] = True
            found.append(c)
        groups += r["groups"]                                     # z354: the unnamed ones too ('No single customer … 10%' was one of 10 %)
    best = _best_rows(found)
    out = dict(k, customers=best[:16], groups=_best_groups(groups, best)[:6], madeOver=K10_VER)
    keep = []
    for snt in _sentences_10k(str(k.get("profile") or "")):
        if not profile_ok(snt):
            break                                           # the opening up to its first contents line / definition
        keep.append(snt)
    out["profile"] = " ".join(keep) or None
    return out
