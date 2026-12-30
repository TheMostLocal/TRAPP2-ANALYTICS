#!/usr/bin/env python3
"""
news_enrich.py - z336 (Opus, 12-29): what each news article holds, read once in the pipeline and stored with it.

Collin 12-29 0841 ET (STATUS entry 130 / ⏰ 155 (2)): "the bot should scan and cache them (ticker, summary, headline,
author, everything in it - new products, scandals, buzz)… analyst target prices said verbatim, and whether a named person
said it or the author… confirm the timestamps… awards paired with the right companies."

    enrich(item, raw_content, names, universe, symbol_hit, name_hit, fetched_at) -> the item plus
      id          sha1 of the canonical URL (the row key in Supabase news_articles)
      author      the byline the text carries ("By Karen Brettell NEW YORK … (Reuters)") - None when it has none
      tickers     every ticker the article is about, on evidence only: the confident fetched ticker, the tickers the
                  feed itself links (yfinance relatedTickers / stockTickers) that are in the book, explicit forms in the
                  text ($AAPL, (NASDAQ: AAPL)), and an award's winner
      topics      analyst, earnings, guidance, product, legal (scandals: suits, probes, fraud, recalls, short sellers…),
                  mna, award, management, layoffs, insider, dividend, buyback, macro
      targets     analyst price targets, each with the sentence it came from WORD FOR WORD (quote), where (headline /
                  summary), the number, the one before it, the move (raise / lower / initiate / reiterate / set / states),
                  the rating, and who said it: a named analyst (+ the firm), the firm's note, the consensus, or the
                  article's own author (by the byline, else the publisher)
      product     the product a launch / unveil / FDA approval names (a phrase from the text, not a product database)
      award_of    the ticker an award article is about - the company in front of "wins / named / recognized …"
      published   the publish time, ISO UTC; time_check: ok | future (after the fetch: clamped to it) | estimated (the feed
                  gave none: the fetch time) | old (over 400 days)
Pure functions, standard library only; tests/test_news_enrich.py.
"""
import hashlib
import re
import urllib.parse
from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------- ids, times, bylines
_TRACKING = re.compile(r"^(utm_|guccounter|guce_|ncid|soc_|yptr|.tsrc|cmpid|ref$|src$)", re.I)


def canonical_url(url):
    """The URL without tracking parameters or a fragment (the same story fetched under two tickers is one row)."""
    try:
        p = urllib.parse.urlsplit(str(url).strip())
    except ValueError:
        return str(url or "").strip()
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)]
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, urllib.parse.urlencode(q), ""))


def article_id(url):
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()[:20]


def _parse_time(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000 if v > 1e12 else v, tz=timezone.utc)
    s = re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], str(v).strip().replace("Z", "+00:00"), count=1)
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def time_check(published, fetched_at):
    """(ISO UTC publish time, flag). The feed's own time is kept unless it can't be right."""
    f = _parse_time(fetched_at) or datetime.now(timezone.utc)
    t = _parse_time(published)
    if t is None:
        return f.isoformat(timespec="seconds").replace("+00:00", "Z"), "estimated"
    if t > f + timedelta(minutes=10):
        return f.isoformat(timespec="seconds").replace("+00:00", "Z"), "future"
    flag = "old" if t < f - timedelta(days=400) else "ok"
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), flag


_NAME_TOK = r"(?:[A-Z][a-z][\w'’-]*|[A-Z]\.|Mc[A-Z][a-z]+|O'[A-Z][a-z]+)"
_BYLINE = re.compile(r"^\s*By\s+(" + _NAME_TOK + r"(?:\s+(?:" + _NAME_TOK + r"|de|van|von|da|di|del|la|le)){1,3}"
                     r"(?:\s*(?:,|and|&)\s*" + _NAME_TOK + r"(?:\s+" + _NAME_TOK + r"){1,3})*)")


def byline(summary, source=None):
    """'By Karen Brettell NEW YORK, Dec 29 (Reuters) -' -> 'Karen Brettell'. None when the text names no author."""
    m = _BYLINE.match(str(summary or ""))
    if not m:
        return None
    name = re.sub(r"\s+", " ", m.group(1)).strip(" ,&")
    if source and name.lower() in (str(source).lower(), f"{str(source).lower()} staff"):
        return None
    return name


# ---------------------------------------------------------------- sentences, topics
_ABBR = r"(?<!\bInc)(?<!\bCorp)(?<!\bCo)(?<!\bLtd)(?<!\bNo)(?<!\bU\.S)(?<!\bSt)(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bvs)(?<!\bJr)(?<!\b[A-Z])"


def sentences(text):
    """Split on . ! ? followed by a capital or a quote - not after Inc., Corp., U.S., a single initial ..."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    parts = re.split(_ABBR + r"(?<=[.!?])\s+(?=[\"“'‘(A-Z0-9$])", text)
    return [p.strip() for p in parts if p.strip()]


_T = lambda rx: re.compile(rx, re.I)   # noqa: E731
TOPICS = [
    ("analyst", _T(r"\b(?:price\s+target|target\s+price|price\s+objective|upgrad(?:e|es|ed)|downgrad(?:e|es|ed)|initiat(?:es|ed|ing)\s+coverage|"
                   r"(?:overweight|underweight|outperform|underperform|equal[- ]weight|market\s+perform)\b|(?-i:Buy|Sell|Hold|Neutral)\s+rating)")),
    ("earnings", _T(r"\b(?:earnings|(?-i:EPS)|quarterly\s+(?:results|profit|revenue)|(?-i:Q[1-4])\b|(?:first|second|third|fourth)[- ]quarter|"
                    r"beats?\s+(?:estimates|expectations)|miss(?:es|ed)?\s+(?:estimates|expectations)|results\s+(?:beat|miss|top))")),
    ("guidance", _T(r"\b(?:guidance|outlook|(?:raises|raised|cuts|cut|lowers|lowered|reaffirms|reaffirmed)\s+(?:its\s+)?(?:full[- ]year|annual|fiscal)|forecasts?\s+(?:revenue|sales|profit|earnings))")),
    ("product", _T(r"\b(?:launch(?:es|ed)?|unveil(?:s|ed)?|introduc(?:es|ed)|debut(?:s|ed)?|rolls?\s+out|rolled\s+out|"
                   r"new\s+(?:model|product|chip|drug|device|feature|service|app|phone|vehicle)|(?-i:FDA)\s+(?:approv|clear)\w*)")),
    ("legal", _T(r"\b(?:lawsuits?|sued|sues|class[- ]action|probe[ds]?|investigat(?:ion|ions|es|ed|ing)|subpoena\w*|fraud\w*|"
                 r"(?-i:SEC|DOJ|FTC)\s+(?:charge|sue|probe|settle|fine)\w*|antitrust|fined|penalt(?:y|ies)|settle(?:s|d|ment)\b|"
                 r"recall(?:s|ed)?\b|scandal\w*|whistleblower\w*|short[- ]sell(?:er|ers|ing)\s+report|data\s+breach|hack(?:ed|ers?)\b|"
                 r"indict(?:ed|ment)|accounting\s+(?:irregularit\w+|errors?|restatement))")),
    ("mna", _T(r"\b(?:acquir(?:e|es|ed|ing)|acquisition|merger|takeover|buyout|deal\s+to\s+buy|agrees\s+to\s+buy|bid\s+for|spin[- ]?off|divest\w*)")),
    ("award", _T(r"\b(?:awards?\b|awarded|named\s+(?:to|one\s+of|among|a\s+\d{4}|as\s+(?:a|one))|recogni[sz]ed\s+(?:as|by|for|among|on)|honou?red|"
                 r"wins?\s+[^.]{0,40}?(?:award|prize|honou?r)|ranked\s+(?:No\.|#|number|among|on)|best\s+places\s+to\s+work|most\s+admired|"
                 r"world'?s\s+most\s+(?:ethical|innovative|admired))")),
    ("management", _T(r"\b(?:(?-i:CEO|CFO|COO)\b[^.]{0,30}?(?:steps?\s+down|resign\w*|depart\w*|retire\w*|named|appointed)|chief\s+executive\s+(?:steps|resign|to\s+step)|"
                      r"appoints?\s+[^.]{0,40}?(?:(?-i:CEO|CFO|COO)|chief|president|chair))")),
    ("layoffs", _T(r"\b(?:layoffs?|job\s+cuts|cut(?:s|ting)?\s+(?:about\s+|some\s+|roughly\s+)?\d[\d,]*\s+jobs|workforce\s+reduction|headcount\s+reduction)")),
    ("insider", _T(r"\b(?:insider\s+(?:buy|sell|sale|purchase)\w*|(?-i:Form\s+4)|(?:director|CEO|CFO|officer)\s+(?:buys|sells|bought|sold)\s+[\d,$])")),
    ("dividend", _T(r"\b(?:dividend\w*|special\s+payout)")),
    ("buyback", _T(r"\b(?:buybacks?|share\s+repurchase\w*|repurchase\s+program)")),
    ("macro", _T(r"\b(?:(?-i:Fed)\b|Federal\s+Reserve|inflation|(?-i:CPI|PCE|GDP)\b|jobs\s+report|payrolls|rate\s+(?:cut|hike)s?|Treasury\s+yields?|tariffs?)")),
]


def topics_of(text):
    return [name for name, rx in TOPICS if rx.search(str(text or ""))]


# ---------------------------------------------------------------- analyst targets, said word for word
FIRMS = sorted({
    "Goldman Sachs", "Goldman", "Morgan Stanley", "JPMorgan", "J.P. Morgan", "JP Morgan", "Bank of America", "BofA Securities", "BofA",
    "Citigroup", "Citi", "UBS", "Barclays", "Deutsche Bank", "Wells Fargo", "Jefferies", "Evercore ISI", "Evercore", "Bernstein",
    "Mizuho", "Piper Sandler", "Raymond James", "RBC Capital Markets", "RBC Capital", "RBC", "TD Cowen", "TD Securities", "Cowen",
    "KeyBanc", "Needham", "Oppenheimer", "Wedbush", "Truist", "Stifel", "BMO Capital Markets", "BMO Capital", "BMO", "Baird",
    "Loop Capital", "Rosenblatt", "HSBC", "BNP Paribas", "Macquarie", "Nomura", "CLSA", "Guggenheim", "William Blair", "Benchmark",
    "D.A. Davidson", "DA Davidson", "Craig-Hallum", "Canaccord Genuity", "Canaccord", "Northland", "Susquehanna", "Argus", "Morningstar",
    "CFRA", "Daiwa", "Melius Research", "Melius", "Redburn", "Wolfe Research", "Seaport Research", "Tigress Financial", "Monness",
    "New Street Research", "MoffettNathanson", "KGI Securities", "Citizens JMP", "JMP Securities", "B. Riley", "B Riley", "H.C. Wainwright",
    "HC Wainwright", "Ladenburg Thalmann", "Maxim Group", "Roth Capital", "Roth MKM", "Lake Street", "Berenberg", "Kepler Cheuvreux",
    "Santander", "BTIG", "Compass Point", "Keefe, Bruyette & Woods", "KBW", "Autonomous Research", "Atlantic Equities", "Societe Generale",
    "Société Générale", "Scotiabank", "CIBC", "Desjardins", "Telsey Advisory", "Gordon Haskett", "Cantor Fitzgerald", "Cantor",
    "Leerink Partners", "Leerink", "Chardan", "Arete Research", "Erste Group", "China Renaissance", "CICC", "Haitong", "Itau BBA",
}, key=len, reverse=True)
_FIRM_RX = re.compile(r"(?<![\w])(" + "|".join(re.escape(f) for f in FIRMS) + r")(?![\w])")

_CUR = r"(?:US\$|C\$|A\$|HK\$|[$€£¥])"
_NUM = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d|[.,]\d)"
_NOT_BIG = r"(?!\s*(?:billion|million|trillion|bn\b|mln\b|mn\b|[bmkBMK]\b|%|percent|per\s*cent|-?\s*a\s+(?:year|share\s+in\s+(?:revenue|sales))))"
_TGT = r"(?:price\s+target|target\s+price|price\s+objective|price\s+forecast|(?-i:PT)\b|target)"
_VERB = (r"(?:rais(?:es|ed|ing|e)|lift(?:s|ed|ing)?|boost(?:s|ed|ing)?|up(?:s|ped)?|hik(?:es|ed|e)|increas(?:es|ed|e)|bump(?:s|ed)?|"
         r"cut(?:s|ting)?|lower(?:s|ed|ing)?|trim(?:s|med|ming)?|reduc(?:es|ed|e)|slash(?:es|ed)?|set(?:s|ting)?|initiat(?:es|ed|e|ing)|"
         r"start(?:s|ed)?|resum(?:es|ed|e)|reiterat(?:es|ed|e|ing)|maintain(?:s|ed|ing)?|keep(?:s|ing)?|kept|reaffirm(?:s|ed)?|"
         r"affirm(?:s|ed)?|mov(?:es|ed|e)|adjust(?:s|ed)?|tweak(?:s|ed)?)")
_FROM = r"(?:[^.;]{0,40}?\bfrom\s+(?P<cur2>" + _CUR + r")\s?(?P<frm>" + _NUM + r"))?"
_TARGET_RX = [
    # "raises its price target on Apple from $230 to $250"
    re.compile(r"\b(?P<verb>" + _VERB + r")\b[^.;]{0,80}?\b(?P<tgt>" + _TGT + r")\b[^.;]{0,40}?\bfrom\s+(?P<cur2>" + _CUR + r")\s?(?P<frm>"
               + _NUM + r")\s+to\s+(?P<cur>" + _CUR + r")\s?(?P<val>" + _NUM + r")" + _NOT_BIG, re.I),
    # "raised his price target on Apple to $273 from $252"
    re.compile(r"\b(?P<verb>" + _VERB + r")\b[^.;]{0,80}?\b(?P<tgt>" + _TGT + r")\b[^.;$€£¥]{0,40}?\b(?:to|at|of)\s+(?P<cur>" + _CUR
               + r")\s?(?P<val>" + _NUM + r")" + _NOT_BIG + _FROM, re.I),
    # "price target raised to $1,250 from $1,100", "target cut to $400"
    re.compile(r"\b(?P<tgt>" + _TGT + r")\s+(?:(?:was|is|has\s+been)\s+)?(?P<verb>raised|lifted|boosted|increased|hiked|bumped|cut|lowered|trimmed|"
               r"reduced|slashed|set|moved)\s+(?:to\s+)?(?P<cur>" + _CUR + r")\s?(?P<val>" + _NUM + r")" + _NOT_BIG + _FROM, re.I),
    # "with a $220 price target", "$350 PT"
    re.compile(r"(?P<cur>" + _CUR + r")\s?(?P<val>" + _NUM + r")\s*(?:-\s*)?(?:a\s+share\s+)?(?:12-month\s+)?(?P<tgt>price\s+target|target\s+price|price\s+objective|(?-i:PT))\b", re.I),
    # "a price target of $180", "target price at $95"
    re.compile(r"\b(?P<tgt>" + _TGT + r")(?:\s+(?:for|on)\s+[^.;$€£¥]{1,40}?)?\s+(?:of|at|to|is|was|stands\s+at|sits\s+at)\s+(?P<cur>" + _CUR
               + r")\s?(?P<val>" + _NUM + r")" + _NOT_BIG + _FROM, re.I),
]
_VERB_BEFORE = re.compile(r"\b(?:initiat\w*|start(?:s|ed)\s+coverage|resum\w*|reiterat\w*|maintain\w*|reaffirm\w*|kept|keeps|repeat(?:s|ed)|unchanged|rais(?:es|ed)|lift(?:s|ed)|"
                          r"boost(?:s|ed)|cut(?:s)?|lower(?:s|ed)|trim(?:s|med)|reduc(?:es|ed)|slash(?:es|ed))\b", re.I)
_NOT_SHARE_TARGET = re.compile(r"\b(?:revenue|sales|margin|earnings|ebitda|production|output|inflation|cost|savings|capex|deliveries|"
                               r"shipments|growth|dividend|buyback|spending|debt|deal|funding|valuation|market\s+cap)\s+$", re.I)
_RATING = re.compile(r"\b(Strong\s+Buy|Strong\s+Sell|Moderate\s+Buy|Overweight|Underweight|Equal[- ]?[Ww]eight|Market\s+Perform|Market\s+Outperform|"
                     r"Sector\s+Perform|Sector\s+Outperform|Sector\s+Underperform|Peer\s+Perform|Outperform|Underperform|Accumulate|In[- ]Line|"
                     r"Buy|Sell|Hold|Neutral|Reduce)\b")
_PERSON = r"(?P<name>[A-Z][a-z][\w'’-]+(?:\s+[A-Z]\.)?(?:\s+(?:Mc[A-Z][a-z]+|O'[A-Z][a-z]+|[A-Z][a-z][\w'’-]+|de|van|von|da|di|del|la|le)){1,2})"
_FIRMX = r"(?P<firm>" + "|".join(re.escape(f) for f in FIRMS) + r")"
_WHO_RX = [
    re.compile(r"\banalysts?\s+(?:led\s+by\s+)?" + _PERSON),
    re.compile(_FIRMX + r"(?:'s|’s)\s+(?:(?:senior\s+|lead\s+)?analyst\s+)?" + _PERSON),
    re.compile(_PERSON + r",\s+(?:an?\s+|the\s+)?(?:senior\s+|lead\s+)?analyst\s+(?:at|with|for)\s+" + _FIRMX),
    re.compile(_PERSON + r"\s+(?:of|at|from)\s+" + _FIRMX),
    re.compile(r"\b(?:said|says|wrote|writes|noted|notes|added|adds)\s+" + _PERSON),
    re.compile(_PERSON + r"\s+(?:said|says|wrote|writes|noted|notes|added|adds)\b"),
]
_NOT_NAME = {"The", "This", "That", "These", "Shares", "Stock", "Analyst", "Analysts", "Price", "Target", "Wall", "Street", "Monday",
             "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "May", "June",
             "July", "August", "September", "October", "November", "December", "Buy", "Sell", "Hold", "Overweight", "Neutral",
             "Outperform", "Underperform", "He", "She", "They", "We", "Our", "In", "On", "At", "As", "Last", "Next", "New", "Year",
             "Quarter", "Fiscal", "Fed", "Investors", "Traders", "Bank", "Research", "Capital", "Securities", "Markets", "Group"}
# "Freedom Broker downgraded PepsiCo …" - a capitalized subject right before a rating action (not a news wire)
_GENERIC_FIRM = re.compile(r"(?:^|[,;:]\s+|\.\s+)(?!The\b|According\b|Analysts?\b|Shares\b|Investors\b)([A-Z][\w&.'’-]*(?:\s+[A-Z][\w&.'’-]*){0,3})\s+"
                           r"(?:has\s+|have\s+)?(?:upgraded|downgraded|initiated|reiterated|maintained|kept|started\s+coverage|raised\s+(?:its|the)|"
                           r"lowered\s+(?:its|the)|cut\s+(?:its|the)|lifted\s+(?:its|the))\b")
_UNNAMED_FIRM = re.compile(r"\b(?:the|this)\s+(?:investment\s+bank|bank|firm|brokerage|broker)\b", re.I)
_CONSENSUS = re.compile(r"\b(?:average|consensus|mean|median)\s+(?:analyst\s+|12-month\s+)?(?:price\s+)?target", re.I)


def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


_PERSON_OF = re.compile(_PERSON + r"\s+(?:of|at|from)\s+(?P<org>[A-Z][\w&.'’-]*(?:\s+[A-Z][\w&.'’-]*){0,2})")


def _who(sentence, author, source, before=""):
    for rx in _WHO_RX + [_PERSON_OF]:
        for m in rx.finditer(sentence):
            name = re.sub(r"\s+", " ", m.group("name")).strip()
            first = name.split()[0]
            if first in _NOT_NAME or any(name.startswith(f) or f.startswith(name) for f in FIRMS):
                continue
            firm = m.groupdict().get("firm") or m.groupdict().get("org")
            if not firm:
                fm = _FIRM_RX.search(sentence) or _FIRM_RX.search(before)
                firm = fm.group(1) if fm else None
            return {"kind": "analyst", "name": name, "firm": firm}
    fm = _FIRM_RX.search(sentence) or _GENERIC_FIRM.search(sentence)
    if fm:
        return {"kind": "firm", "firm": fm.group(1)}
    if _UNNAMED_FIRM.search(sentence):
        fm = _FIRM_RX.search(before)
        if fm:
            return {"kind": "firm", "firm": fm.group(1)}
    if _CONSENSUS.search(sentence):
        return {"kind": "consensus"}
    return {"kind": "author", "name": author or source or None}


def _action(verb, val, frm):
    v = (verb or "").lower()
    if re.match(r"rais|lift|boost|up|hik|increas|bump", v):
        return "raise"
    if re.match(r"cut|lower|trim|reduc|slash", v):
        return "lower"
    if re.match(r"initiat|start|resum", v):
        return "initiate"
    if re.match(r"reiterat|maintain|keep|kept|reaffirm|affirm|repeat|unchanged", v):
        return "reiterate"
    if v and frm is not None and val is not None and frm != val:
        return "raise" if val > frm else "lower"
    return "set" if v else "states"


_CO = r"(?P<co>[A-Z][\w&.'’-]*(?:\s+[A-Z][\w&.'’-]*){0,3})"
_SUBJECT_RX = [
    re.compile(r"\((?:NYSE|NASDAQ|Nasdaq|NYSEARCA|AMEX|OTC|TSX)\s*:\s*(?P<sym>[A-Z]{1,5}(?:[.-][A-Z]{1,2})?)\)"),
    re.compile(r"\b(?:price\s+target|target\s+price|target)\s+(?:on|for)\s+(?:the\s+)?" + _CO),
    re.compile(r"\bcoverage\s+(?:of|on)\s+" + _CO),
    re.compile(r"\b(?i:its|his|her|their)\s+" + _CO + r"\s+(?i:(?:price\s+)?target)"),
    re.compile(r"\b(?i:raises|raised|lifts|lifted|cuts|cut|lowers|lowered|boosts|boosted|trims|trimmed|sets|set)\s+" + _CO + r"(?:'s|’s)?\s+(?i:(?:price\s+)?target)"),
]
_NOT_CO = {"Its", "The", "Stock", "Shares", "Price", "Target", "Wall", "Street", "This", "That", "Analyst", "Analysts", "Company"}


def target_subject(sentence):
    """(symbol or None, company words or None) the target is on, as the sentence says it."""
    for rx in _SUBJECT_RX:
        m = rx.search(sentence)
        if not m:
            continue
        if m.groupdict().get("sym"):
            return m.group("sym"), None
        co = re.sub(r"(?:'s|’s)$", "", m.group("co").rstrip(".,;:")).strip()
        co = re.sub(r"\s+(?:Stock|Shares|Inc|Corp|Price)$", "", co)
        if co and co.split()[0] not in _NOT_CO and co not in FIRMS:
            return None, co
    return None, None


def targets_of(headline, summary, author=None, source=None):
    """Every price target the article states, with the sentence it is in, word for word."""
    out, seen = [], set()
    for where, text in (("headline", headline), ("summary", summary)):
        text = re.sub(r"\bKey\s?Takeaways(?=[A-Z])", "Key Takeaways: ", str(text or ""))      # TIKR glues its heading to the text
        ss = sentences(text) if where == "summary" else ([text.strip()] if text.strip() else [])
        for k, s in enumerate(ss):
            before = " ".join(ss[max(0, k - 2):k])
            for rx in _TARGET_RX:
                m = rx.search(s)
                if not m:
                    continue
                if m.group("tgt").lower() == "target" and _NOT_SHARE_TARGET.search(s[:m.start("tgt")]):
                    continue
                val = _num(m.group("val"))
                if val is None or not (0.01 <= val < 1e6):
                    continue
                frm = _num(m.groupdict().get("frm")) if m.groupdict().get("frm") else None
                verb = m.groupdict().get("verb")
                if not verb:
                    vs = list(_VERB_BEFORE.finditer(s[max(0, m.start() - 90):m.start()]))
                    verb = vs[-1].group(0) if vs else None
                who = _who(s, author, source, before)
                sym, co = target_subject(s)
                key = (round(val, 4), who.get("firm") or who.get("name"))
                if key in seen:
                    break
                seen.add(key)
                rating = _RATING.search(s)
                out.append({"value": val, "from": frm, "cur": m.group("cur").replace("US$", "$"),
                            "action": _action(verb, val, frm),
                            "rating": re.sub(r"\s+", " ", rating.group(1)) if rating else None,
                            "firm": who.get("firm"), "analyst": who.get("name") if who["kind"] == "analyst" else None,
                            "by": who, "on": co, "onSymbol": sym, "quote": s[:400], "where": where})
                break
    return out


# ---------------------------------------------------------------- products, awards, tickers it is about
_PRODUCT_RX = [
    re.compile(r"\b(?:launch(?:es|ed)?|unveil(?:s|ed)?|introduc(?:es|ed)|debut(?:s|ed)?|roll(?:s|ed)?\s+out|releas(?:es|ed)|showcas(?:es|ed)|"
               r"announc(?:es|ed)\s+(?:the\s+)?new)\s+(?:its\s+|their\s+|the\s+|a\s+|an\s+)?(?:new\s+|latest\s+|next[- ]gen(?:eration)?\s+)?"
               r"(?P<p>(?:[A-Z0-9]|[a-z]+[A-Z])[\w+.-]*(?:\s+(?:[A-Z0-9][\w+.-]*|[a-z]+[A-Z][\w+.-]*|of|for|and|&)){0,5})"),
    re.compile(r"\bFDA\s+(?:[Aa]pprov(?:es|ed|al\s+(?:of|for))|[Cc]lear(?:s|ed|ance\s+(?:of|for)))\s+"
               r"(?:(?:[A-Z][\w&.-]*\s+){0,3}[A-Z][\w&.-]*(?:'s|’s)\s+)?(?P<p>[A-Z][\w-]*(?:\s+[A-Z(][\w)-]*){0,3})"),
]
_GENERIC_PRODUCT = {"Type", "Version", "Series", "Model", "Plan", "Program", "Platform", "Service", "Services", "Product", "Products",
                    "Update", "Feature", "Features", "Results", "Report", "Data", "Fund", "Offering"}
_NOT_PRODUCT = {"The", "A", "An", "Its", "New", "In", "On", "Today", "This", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"}


def product_of(text):
    for s in sentences(text):
        for rx in _PRODUCT_RX:
            m = rx.search(s)
            if not m:
                continue
            p = re.sub(r"(?:\s+(?:of|for|and|&))+$", "", m.group("p").strip(" .,;:")).strip(" .,")
            if (p and p.split()[0] not in _NOT_PRODUCT and len(p) <= 60 and re.search(r"[A-Za-z]{2}", p)
                    and not re.fullmatch(r"[\d.,]+|[A-Z]{1,3}-[a-z]+(?:\s.*)?", p) and not (" " not in p and p in _GENERIC_PRODUCT)):
                return p
    return None


_AWARD_SUBJ = re.compile(r"(?P<subj>[A-Z][\w&.'’-]*(?:\s+(?:[A-Z][\w&.'’-]*|&|of|and)){0,5})\s+(?:(?:has\s+been|have\s+been|was|is|were)\s+)?"
                         r"(?:wins?|won|named|recogni[sz]ed|receives?|received|earns?|earned|honou?red|awarded|ranked|selected|tops|"
                         r"takes\s+home|took\s+home|clinch(?:es|ed)|secur(?:es|ed)|garner(?:s|ed))\b")


def award_ticker(text, universe, names, symbol_hit, name_hit, prefer=None, index=None):
    """The ticker in front of the award verb: one company only (prefer = the fetched ticker when it is one of them).
    z348: with the name index, the companies it names there and the symbols written there."""
    for s in sentences(text):
        if not dict(TOPICS)["award"].search(s):
            continue
        for m in _AWARD_SUBJ.finditer(s):
            subj = m.group("subj")
            if index:
                hits = sorted(t for t in index.named(subj) if index.kind[t] == "company")
                hits += [t for t in set(re.findall(r"(?<![A-Za-z0-9])[A-Z]{1,5}(?![A-Za-z0-9])", subj)) if t in universe and t not in hits
                         and index.symbol(t, subj, symbol_hit)]
            else:
                hits = [t for t in universe if symbol_hit(t, subj) or any(name_hit(tok, subj) for tok in (names.get(t) or []))]
            if prefer in hits:
                return prefer
            if len(hits) == 1:
                return hits[0]
    return None


_EXPLICIT = re.compile(r"(?:\$|\((?:(?:NYSE|NASDAQ|Nasdaq|NYSEARCA|NYSE\s+American|AMEX|OTC|TSX|LSE)\s*:\s*)?)(?P<t>[A-Z]{1,5}(?:[.-][A-Z]{1,2})?)(?=\)|\b)")


def _explicit(m, index=None):
    """Is this match of _EXPLICIT a ticker the text gives as one? '(LNG)' after liquefied natural gas isn't (z348)."""
    f = m.group(0)
    if not (f.startswith("$") or ":" in f or f.startswith("(")):
        return False
    return not (index and m.group("t") in index.not_symbol and not (f.startswith("$") or ":" in f))


def tickers_about(primary, confident, related, text, universe, index=None):
    """The fetched ticker when confident, the feed's own links that are in the book, and explicit ($X / (NYSE: X)) forms."""
    uni = universe if isinstance(universe, (set, frozenset, dict)) else set(universe)
    out = [primary] if primary and confident else []
    for t in sorted(related or []):
        if t in uni and t not in out:
            out.append(t)
    for m in _EXPLICIT.finditer(str(text or "")):
        t = m.group("t")
        if t in uni and t not in out and _explicit(m, index):
            out.append(t)
    return out[:8]


# ---------------------------------------------------------------- the ticker a story is about (z342, SR-194)
RULES = "v3"          # z342: stamped on the store's 'via' so stored rows can be re-scored once · v3 = z348, the name index


def text_evidence(t, head, summ, names, symbol_hit, name_hit):
    """3 = the headline names it by symbol ($X, (X), (NYSE: X)), 2 = the headline names the company, 1 = the summary does,
    0 = neither. Yahoo linking a story to a ticker is not the text naming it."""
    toks = names.get(t) or []
    if symbol_hit(t, head):
        return 3
    if any(name_hit(tok, head) for tok in toks):
        return 2
    if symbol_hit(t, summ) or any(name_hit(tok, summ) for tok in toks):
        return 1
    return 0


def pick_primary(fetched, related, head, summ, universe, names, symbol_hit, name_hit, index=None):
    """z342 (SR-194, Claude Duet's audit 12-29 18:23 ET): a story Yahoo links to several book tickers was filed under
    whichever feed reached it first - 'Oracle Will Be Hit By Tax Loss Selling' under WMT, 'Walmart (WMT) …' under AMZN.
    The main ticker is now the candidate the text names most plainly (headline symbol > headline name > summary), the
    fetched one on a tie; confident only when the text names it. Candidates: the fetched ticker, Yahoo's links that are
    in the book, and explicit $X / (NYSE: X) forms in the text. -> (ticker, confident)
    z348: with the name index (news_names.NameIndex) a company is matched by its name, not by any one word of it, and every
    company the headline names is a candidate too, whoever's feed the story came in on."""
    uni = universe if isinstance(universe, (set, frozenset, dict)) else set(universe)
    cands = [fetched] if fetched else []
    for t in sorted(related or []):
        if t in uni and t not in cands:
            cands.append(t)
    for m in _EXPLICIT.finditer(f"{head} {summ}"):
        t = m.group("t")
        if t in uni and t not in cands and _explicit(m, index):
            cands.append(t)
    if index:
        t, ev = index.primary(fetched, cands, head, summ, symbol_hit)
        return (t, True) if ev > 0 else (fetched or t, False)
    if not cands:
        return fetched or "", False
    best = max(cands, key=lambda t: (text_evidence(t, head, summ, names, symbol_hit, name_hit), t == fetched))
    ev = text_evidence(best, head, summ, names, symbol_hit, name_hit)
    return (best, True) if ev > 0 else (fetched or best, False)


def rescore_row(row, universe, names, symbol_hit, name_hit, index=None):
    """A stored news_articles row under the rule of the day: None when nothing changes, else the fields to write."""
    cands = [x for x in [row.get("ticker"), row.get("suggested")] + list(row.get("tickers") or []) if x]
    fetched = row.get("suggested") or row.get("ticker") or (cands[0] if cands else "")
    t, conf = pick_primary(fetched, set(cands), row.get("headline") or "", row.get("summary") or "", universe, names, symbol_hit, name_hit, index)
    new_ticker = t if conf else ""
    was = row.get("ticker") or ""                              # a wrong main ticker leaves the story's list too, unless Yahoo's
    drop = {was} if index and was and was != new_ticker and was != fetched and not index.evidence(
        was, row.get("headline") or "", row.get("summary") or "", symbol_hit, fetched) else set()
    targets = [dict(x) for x in (row.get("targets") or []) if isinstance(x, dict)]
    moved = {}
    for x in targets if index else []:                         # z348: a target filed under a fund on the company, or another one
        on = index.one_company(x["on"]) if x.get("on") else None
        if on != x.get("ticker") and (on or index.kind.get(x.get("ticker")) == "fund"):
            moved[x.get("ticker")] = on
            x["ticker"] = on
    tick = [x for x in (row.get("tickers") or []) if x != new_ticker and x not in drop and not (x in moved and x != fetched)]
    tick += [x for x in moved.values() if x and x not in tick and x != new_ticker]
    new_tickers = ([new_ticker] if new_ticker else []) + tick
    if (not moved and new_ticker == (row.get("ticker") or "") and bool(conf) == bool(row.get("confident"))
            and new_tickers == list(row.get("tickers") or [])):
        return None
    out = {"ticker": new_ticker, "confident": bool(conf), "tickers": new_tickers[:8], "suggested": t or row.get("suggested")}
    return dict(out, targets=targets) if moved else out


# ---------------------------------------------------------------- all of it
def enrich(item, related=None, universe=(), names=None, symbol_hit=None, name_hit=None, fetched_at=None, index=None):
    names = names or {}
    fetched = fetched_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    head, summ = item.get("headline") or "", item.get("summary") or ""
    text = f"{head}. {summ}"
    out = dict(item)
    out["id"] = article_id(item.get("url"))
    out["author"] = byline(summ, item.get("source"))
    out["datetime"], out["timeCheck"] = time_check(item.get("datetime"), fetched)
    out["fetchedAt"] = fetched if isinstance(fetched, str) else fetched.isoformat(timespec="seconds")
    out["topics"] = topics_of(text)
    out["targets"] = targets_of(head, summ, out["author"], item.get("source"))
    if out["targets"] and "analyst" not in out["topics"]:
        out["topics"].insert(0, "analyst")
    uni = universe if isinstance(universe, (set, frozenset, dict)) else set(universe)
    for t in out["targets"]:
        on = t.pop("onSymbol", None)
        if not (on and on in uni) and t.get("on") and index:
            on = index.one_company(t["on"])                    # z348: the company named, never a fund on it (SNK = 2x short SpaceX)
        elif not (on and on in uni) and t.get("on") and name_hit:
            hits = [x for x in uni if any(name_hit(tok, t["on"]) for tok in (names.get(x) or []))]
            on = hits[0] if len(hits) == 1 else None
        t["ticker"] = on if on in uni else None
    out["product"] = product_of(text) if "product" in out["topics"] else None
    out["awardOf"] = None
    if "award" in out["topics"] and symbol_hit and name_hit:
        win = award_ticker(text, universe, names, symbol_hit, name_hit, prefer=item.get("_suggestedTicker") or item.get("ticker"), index=index)
        out["awardOf"] = win
        if win and win != (item.get("ticker") or ""):
            out["_reassignedFrom"] = item.get("ticker") or item.get("_suggestedTicker") or ""
            out["ticker"], out["_tickerConfident"] = win, True
    out["tickers"] = tickers_about(out.get("ticker"), out.get("_tickerConfident"), related, text, universe, index)
    if out["awardOf"] and out["awardOf"] not in out["tickers"]:
        out["tickers"].insert(0, out["awardOf"])
    for t in out["targets"]:
        if t.get("ticker") and t["ticker"] not in out["tickers"]:
            out["tickers"].append(t["ticker"])
    return out


def row_for_supabase(a):
    """One news_articles row (see supabase/news_articles.sql)."""
    return {"id": a["id"], "url": a["url"], "headline": (a.get("headline") or "")[:500], "summary": (a.get("summary") or "")[:1000] or None,
            "author": a.get("author"), "source": a.get("source"), "ticker": a.get("ticker") or "", "tickers": a.get("tickers") or [],
            "topics": a.get("topics") or [], "targets": a.get("targets") or [], "product": a.get("product"), "award_of": a.get("awardOf"),
            "published_at": a["datetime"], "time_check": a.get("timeCheck") or "ok", "fetched_at": a.get("fetchedAt"),
            "via": f"{a.get('via') or 'pipeline'}·{RULES}", "confident": bool(a.get("_tickerConfident")), "suggested": a.get("_suggestedTicker") or None}
