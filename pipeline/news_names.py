#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/news_names.py
#
#  z348 (Opus 5.6, the review of 12-29) - WHICH COMPANIES A HEADLINE NAMES. The news reader matched any one word of a
#  company's name: 'Wall Street Loves These 4 Stocks' was filed under MAIN (Main Street Capital), 'Canadian stock movers'
#  under CNQ (Canadian Natural), 'Rigetti Rises … Quantum System' under QBTS (D-Wave Quantum), 'SpaceX Has Stalled …: Why
#  Jefferies Sees 35% Upside' under JEF with the target on SNK, a 2x short SpaceX fund. Now:
#    * one word is a company only when it is that company's alone in the books and isn't an ordinary word (config/
#      news_names.json: 'everyday' - written in lower case in the news store's own summaries; 'generic' - places, given
#      names, numbers, sector and business words). Every other name needs its first words together ('Realty Income'),
#      its whole name when several companies share those ('Goldman Sachs BDC' is not Goldman Sachs)
#    * an ordinary word that opens a name (Carrier Global, Target, Strategy) counts with its context: 's, stock, shares,
#      Inc, (TICKER), or 'Heritage: 3 Key Takeaways'
#    * a word several companies share points to the one that dwarfs the others (Blackstone), and less plainly than the
#      company whose own feed brought the story (Blackstone Mortgage's 'Blackstone Seeks Foreclosure …')
#    * a fund is never named by its words - its symbol, or 'Sector Update: Energy' for the sector fund
#    * futures and indices by their own words (config override), in the headline only; a commodity's word in front of Corp,
#      Mining, Project, Stocks, ETF … is a company or a fund, and an index something is measured against ('trailed the
#      S&P 500') is not what the story is about
#    * a bank or broker giving its view ('Jefferies sees', 'per Morgan Stanley') is the speaker: the story is about a
#      company the headline or the summary names, else the bank's own
#  Pure, standard library; tests/test_news_names.py.
# ============================================================
import json
import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "news_names.json"
CORP = set(("inc incorporated corp corporation co company companies cos ltd limited plc sa sab de cv ag nv se spa asa ab oyj "
            "group holding holdings lp llc l p class a b c ordinary shares share adr ads common stock s/adr").split())
LINK = {"of", "and", "the", "for", "in", "de", "&", "la", "del", "to"}         # join two words of a name, never count as one
_W = r"[A-Za-z0-9À-ÿ][A-Za-z0-9À-ÿ&'’.]*|&"          # a hyphen parts two words: Archer-Daniels-Midland, T-Mobile
_CTX = (r"(?:['’]s\b|['’](?=\s)|,?\s+(?:Stock|Shares|Inc|Corp|Co\.|Company|Companies|PLC|plc|stock\b|shares\b|"
        r"[Uu]pgraded|[Dd]owngraded|\())")
_COMPANY_AFTER = re.compile(r"(?:\s+|/|-)(?:Corp|Inc|Ltd|Limited|Resources|Mining|Miners?|Mines?|Metals?|Minerals|Project|Property|Exploration|"
                            r"Royalt\w+|Producers?|ETFs?|Fund|Trust|Holdings?|Group|Fields|Standard|Rush|Card|Credit|Stocks?|Companies)\b")
_VIEW = (r"(?:sees?|says?|said|expects?|predicts?|forecasts?|thinks?|warns?|names?|picks?|raises?|raised|cuts?|lowers?|lowered|lifts?|"
         r"lifted|hiked?s?|boost(?:s|ed)?|named|picked|trims?|revamps?|resets?|reiterate[sd]?|maintain(?:s|ed)?|initiate[sd]?|starts?|upgrades?|downgrades?|calls?|makes?|likes?|"
         r"throws?|delivers?|outlines?|reveals?|unveils?|ranks?|flags?|lists?|adds?|turns?|stays?|remains?|backs?|recommends?|favou?rs?|analysts?|strategists?|economists?|CEO|CIO)")
_AGAINST = re.compile(r"(?:outperform\w*|underperform\w*|trail\w*|lag\w*|beat\w*|crush\w*|topp?\w*|match\w*|against|versus|vs\.?|than|join\w*|"
                      r"add\w*\s+to|out\s+of|leav\w*|enter\w*|over|of|in|into)\s+(?:the\s+)?$", re.I)
SECTOR_UPDATE = re.compile(r"^\s*Sector\s+Update\s*:\s*(.+)$", re.I)
SECTOR_FUNDS = (("XLE", r"energy"), ("XLF", r"financial"), ("XLK", r"tech"), ("XLV", r"health"), ("XLP", r"consumer"), ("XLY", r"consumer"), ("XLI", r"industrial"),
                ("XLU", r"utilit"), ("XLB", r"material"), ("XLRE", r"real\s+estate"))


def core_words(name):
    """The name without a leading 'The' and the Inc, Corp, Holdings, class letters … behind it, in order."""
    ws = [w.strip(".,'’") if w != "&" else w for w in re.findall(_W, re.sub(r"\([^)]*\)", " ", str(name or "")))]
    ws = [w for w in ws if w]
    if len(ws) > 1 and ws[0].lower() == "the":
        ws = ws[1:]
    while len(ws) > 1 and (ws[-1].lower().replace(".", "") in CORP or ws[-1].lower() in LINK):
        ws.pop()
    return ws


def _real(words, n):
    """The first words of the name up to its n-th real one ('Bank of America' = 2 real words)."""
    out, k = [], 0
    for w in words:
        out.append(w)
        k += w.lower() not in LINK
        if k == n:
            break
    return out


def _word(w):
    """One word as a pattern; three letters or fewer as the name has them ('TIM' is not Tim)."""
    p = re.sub(r"['’]", "['’]", re.escape(w))
    return p if len(re.sub(r"[^A-Za-z0-9]", "", w)) > 3 else f"(?-i:{p})"


def _pat(words):
    """The words side by side: 'Bristol-Myers Squibb' = 'Bristol Myers Squibb', 'O-I Glass' = 'OI Glass', 'T. Rowe Price'."""
    return r"[\s.\-]*".join(_word(w) for w in words)


def load_config(path=None):
    try:
        return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class NameIndex:
    """rows: [{ticker, name, asset_class, isetf, isfund}] -> which tickers a text names, and how plainly."""

    def __init__(self, rows, config=None):
        c = load_config() if config is None else config
        self.generic = {str(w).lower() for w in c.get("generic") or []}
        self.everyday = {str(w).lower() for w in c.get("everyday") or []} | self.generic
        self.pairs = {str(w).lower() for w in c.get("pairs") or []}       # 'new york', 'united states': a third word is needed
        over = c.get("override") or {}
        self.brokers = {str(t).upper() for t in c.get("brokers") or []}
        self.others = {tuple(str(p).lower().split()[:2]) for p in c.get("others") or []}     # 'Intuitive Surgical' is not Intuitive Machines
        self.not_symbol = {str(t).upper() for t in c.get("notSymbol") or {}}
        names, self.kind, self.tickers = {}, {}, set()
        for r in rows:
            t = str(r.get("ticker") or "").upper()
            if not t or t in self.tickers:
                continue
            self.tickers.add(t)
            ac, n = str(r.get("asset_class") or "Equity").strip().lower(), str(r.get("name") or "")
            fund = (ac in ("etf", "fund") or any(str(r.get(k) or "").lower() == "true" for k in ("isetf", "isfund"))
                    or bool(re.search(r"\b(?:ETF|ETN|Index Fund|Shares Trust)\b", n)))
            self.kind[t] = "fund" if fund else "company" if ac in ("equity", "stock", "") else "market"
            names[t] = n
        cores = {t: core_words(n) for t, n in names.items() if self.kind[t] == "company"}
        words, firsts, self.cap = {}, {}, {}                   # word / opening pair -> the companies that have it
        for r in rows:
            try:
                self.cap.setdefault(str(r.get("ticker") or "").upper(), float(r.get("marketcap") or 0))
            except (TypeError, ValueError):
                pass
        big = {}                                               # company -> its largest listing's market cap
        for t, core in cores.items():
            who = " ".join(core).lower()
            big[who] = max(big.get(who, 0), self.cap.get(t) or 0)
            for w in {x.lower() for x in core}:
                words.setdefault(w, set()).add(who)
            firsts.setdefault(" ".join(_real(core, 2)).lower(), set()).add(who)

        def dwarfs(who, others):                               # Apollo Global against Apollo Commercial
            rest = [big.get(o, 0) for o in others if o != who]
            return bool(rest) and big.get(who, 0) > 0 and big[who] >= 8 * max(rest)
        self._dwarfs = dwarfs
        aliases, self._shared = {}, {}
        for alias, tk in (c.get("aliases") or {}).items():
            aliases.setdefault(str(tk).upper(), []).append(r"(?-i:" + re.escape(alias) + r")")
        self.rx, self.loose, self.by_first = {}, {}, {}
        self.core = cores
        self.small = {t: c_[0][0] for t, c_ in cores.items() if c_ and c_[0][0].islower()}
        for t in names:
            pats = list(over[t]) if t in over else self._patterns(t, names[t], cores.get(t), words, firsts)
            pats += aliases.get(t, [])
            if not pats:
                continue
            self.rx[t] = re.compile(r"(?<![A-Za-z0-9$&])(?:" + "|".join(pats) + r")(?![A-Za-z0-9])", re.I)
            shared = [p for p in pats if p in self._shared.get(t, ())]
            if shared:                                         # what is left when only the shared word is there
                rest = [p for p in pats if p not in shared]
                self.loose[t] = re.compile(r"(?<![A-Za-z0-9$&])(?:" + "|".join(rest) + r")(?![A-Za-z0-9])", re.I) if rest else None
            for p in pats:
                f = re.search(r"[A-Za-z0-9À-ÿ]+", re.sub(r"\(\?-?[a-z]*:|\\[a-zA-Z.\-]|\[\\s[^\]]*\][*+]", " ", p))
                if f:
                    self.by_first.setdefault(f.group(0).lower(), set()).add(t)

    def _patterns(self, t, name, core, words, firsts):
        kind = self.kind[t]
        if kind == "fund":
            return []
        if kind == "market":                                  # a coin by its first word ('Bitcoin USD'); the rest: config
            w = (core_words(name) or [""])[0]
            return [_word(w)] if t.endswith("-USD") and len(w) >= 3 and w.lower() not in self.everyday else []
        if not core:
            return []
        who = " ".join(core).lower()
        size = lambda w: len(re.sub(r"[^A-Za-zÀ-ÿ]", "", w))          # letters: 'U.S' has two
        alone = lambda w: size(w) >= 3 and len(words.get(w.lower()) or ()) == 1 and w.lower() not in self.everyday
        out, two = [], _real(core, 2)
        if alone(core[0]):
            out.append(_word(core[0]))
        elif core[0].lower() not in self.everyday and size(core[0]) >= 3 and (len(core) == 1 or self._dwarfs(who, words.get(core[0].lower()) or ())):
            out.append(_word(core[0]))
            self._shared[t] = {_word(core[0])}
        stem = re.sub(r"\.(?:com|ai|io)$", "", core[0], flags=re.I)      # Amazon.com is 'Amazon' in the news
        if stem != core[0] and size(stem) >= 4 and not words.get(stem.lower()) and stem.lower() not in self.everyday:
            out.append(_word(stem))
        if len(two) >= 2 and two[-1].lower() not in LINK:
            key = " ".join(two).lower()
            if "acquisition" in who or (len(firsts.get(key) or ()) > 1 and not self._dwarfs(who, firsts[key])):
                two = core                                    # several companies open with it: this one's whole name
            elif key in self.pairs:
                two = _real(core, 3)
            if len(two) >= 2 and " ".join(two).lower() not in self.pairs:
                out.insert(0, _pat(two))                      # the longest first: 'Coca-Cola' before 'Coca'
        first = core[0]
        if _word(first) not in out and size(first) >= 3 and (len(core) == 1 or (first.lower() not in self.generic
                                                                               and len(words.get(first.lower()) or ()) == 1)):
            out.append(_word(first) + r"(?=" + _CTX + r")")    # an ordinary word: only as a company's name is used
            out.append(r"(?<![\w ])" + _word(first) + r"(?=:\s)")
        return out

    def hits(self, ticker, text):
        """The places `text` names the ticker's company, capitalized as a name is written."""
        rx = self.rx.get(ticker)
        if not rx or not text:
            return []
        out = []
        for m in rx.finditer(text):
            w = m.group(0)
            if not (any(ch.isupper() for ch in w) or w[0].isdigit() or w[0] == self.small.get(ticker)):
                continue                                      # 'apple pie', 'a target'; 'eBay', 'fuboTV', 'e.l.f. Beauty' do count
            nx = re.match(r"\s+([\w&]+)", text[m.end():])
            if nx and (w.lower(), nx.group(1).lower()) in self.others:
                continue                                      # another company that opens with the same word
            if self.kind.get(ticker) == "market" and (_COMPANY_AFTER.match(text, m.end()) or text[max(0, m.start() - 1):m.start()] == "/"
                                                      or (ticker.startswith("^") and _AGAINST.search(text[:m.start()]))):
                continue                                      # 'Copper Project', 'Gold Fields', 'Nickel/Copper', 'trailed the S&P 500'
            out.append(m)
        return out

    def named(self, text):
        """Every ticker whose company the text names. A name inside a longer one ('Goldman Sachs' in 'Goldman Sachs BDC')
        is the longer one's."""
        text = str(text or "")
        cands = set()
        for w in re.findall(r"[A-Za-z0-9À-ÿ]+", text):
            cands |= self.by_first.get(w.lower(), set())
        spans = {t: [m.span() for m in h] for t in cands for h in [self.hits(t, text)] if h}
        every = [s for v in spans.values() for s in v]
        inside = lambda s: any(o[0] <= s[0] and s[1] <= o[1] and o[1] - o[0] > s[1] - s[0] for o in every)
        out = {t for t, v in spans.items() if not all(inside(s) for s in v)}
        m = SECTOR_UPDATE.match(text)
        if m:
            out |= {t for t, rx in SECTOR_FUNDS if t in self.tickers and re.search(rx, m.group(1), re.I)}
        return out

    def first_at(self, ticker, head):
        """Where the headline first has the ticker (its name or its symbol); past the end when it doesn't."""
        at = [m.start() for m in self.hits(ticker, head)]
        m = re.search(r"(?<![A-Za-z0-9])" + re.escape(ticker) + r"(?![A-Za-z0-9])", head or "")
        return min(at + ([m.start()] if m else []) + [len(head or "") + 1])

    def speaking(self, ticker, head):
        """A bank or broker whose own view the headline gives, every time it names it."""
        if ticker not in self.brokers:
            return False
        ms = self.hits(ticker, head)

        def voice(m):
            after, before = head[m.end():m.end() + 40], head[max(0, m.start() - 24):m.start()]
            if re.match(r"(?:['’]s)?\s+(?:stock|shares|earnings|dividend|profit|bonus|layoffs)", after, re.I):
                return False
            return bool(re.match(r"(?:['’]s?)?\s+(?:\w+\s+){0,2}?" + _VIEW + r"\b", after, re.I)
                        or re.search(r"(?:\bper|\bsays|\bsaid|\baccording\s+to|\bfrom|\bby|\bat)\s+(?:the\s+)?$", before, re.I))
        return bool(ms) and all(voice(m) for m in ms)

    def own_word(self, ticker, head):
        """Where the headline has a word of the company's name that others share ('Vishay in 3 Points'), or an ordinary first
        word used as a name ('Heritage: 3 Key Takeaways', 'Southwest's Last Storm') - for the company whose feed brought it."""
        for k, w in enumerate(self.core.get(ticker) or []):
            if len(w) < 4:
                continue
            for m in re.finditer(r"(?<![A-Za-z0-9])" + _word(w) + r"(?![A-Za-z0-9])", head, re.I):
                if m.group(0)[0].isupper() and (w.lower() not in self.everyday
                                                or (k == 0 and re.match(r":|['’]s\b|\s+(?:Stock|Shares)\b", head[m.end():]))):
                    return m.span(), k
        return None

    def own(self, ticker, head):
        """What such a word is worth: 2 · 1.75 when another company's name covers it and more ('Coca-Cola' is KO, not
        Coca-Cola FEMSA) · 1.6 when it is another's name and only a later word of this one's (Corning, Owens Corning)."""
        hit = self.own_word(ticker, head)
        if not hit:
            return 0
        (a, b), k = hit
        over = [m.span() for t in self.named(head) - {ticker} if self.kind[t] == "company" for m in self.hits(t, head) if m.start() <= a and b <= m.end()]
        return 1.6 if over and k else 1.75 if any(y - x > b - a for x, y in over) else 2

    def symbol(self, ticker, text, symbol_hit, fetched=None):
        """The caller's symbol test, less the symbols that are somebody else's initials (config notSymbol: AP, RBC): those
        only as $AP or NYSE: AP - or as 'W&T (WTI)' in the company's own feed."""
        if ticker in self.not_symbol:
            t = re.escape(ticker)
            return bool(re.search(r"(?:\$|(?:NYSE|NASDAQ|Nasdaq|AMEX)\s*:\s*)" + t + r"(?![A-Za-z0-9])", text or "")
                        or (ticker == fetched and re.search(r"[A-Z][\w&.'’-]*\s+\(" + t + r"\)", text or "")))
        return symbol_hit(ticker, text)

    def evidence(self, ticker, head, summ, symbol_hit, fetched=None):
        """How plainly the story is about the ticker: 3 the headline has its symbol · 2 its name (for the company whose feed
        brought it, a word of its name is enough) · 1.8 a commodity's, a coin's or an index's name · 1.75 such a word inside
        another company's longer name · 1.7 a word it shares with smaller companies · 1.6 a later word of its name that is
        another company's · 1 only the summary has it (a company) · 0.9 the bank whose view the headline gives · 0 nothing."""
        head, summ = str(head or ""), str(summ or "")
        market = self.kind.get(ticker) == "market"
        explicit = re.search(r"(?:\$|\(|:\s*)" + re.escape(ticker) + r"(?![A-Za-z0-9])", head)
        if not explicit and self.speaking(ticker, head):
            return 1 if self.symbol(ticker, summ, symbol_hit) and not self.hits(ticker, summ) else 0.9
        if self.symbol(ticker, head, symbol_hit, fetched):
            return 3
        own = self.own(ticker, head) if ticker == fetched and not market else 0
        if ticker in self.named(head):
            if market:
                return 1.8
            if ticker not in self.loose:
                return 2
            rest = self.loose[ticker]
            return 2 if rest and any(any(ch.isupper() for ch in m.group(0)) for m in rest.finditer(head)) else max(1.7, own)
        if own:
            return own
        if self.symbol(ticker, summ, symbol_hit) or (not market and self.hits(ticker, summ)):
            return 1
        return 0

    def primary(self, fetched, candidates, head, summ, symbol_hit):
        """The ticker the story is about among the feed's, the candidates and every company the headline names: the
        plainest; on a tie the feed's own, then the one the headline has first. -> (ticker, evidence)"""
        cands = [fetched] if fetched else []
        for t in list(candidates or []) + sorted(self.named(head)):
            if t and t not in cands:
                cands.append(t)
        if not cands:
            return fetched or "", 0
        ev = {t: self.evidence(t, head, summ, symbol_hit, fetched) for t in cands}
        best = max(cands, key=lambda t: (ev[t], t == fetched, -self.first_at(t, head)))
        return best, ev[best]

    def one_company(self, text):
        """The only company a short text names ('SpaceX' of an analyst target), never a fund; None when it names two."""
        hits = [t for t in self.named(text) if self.kind[t] == "company"]
        if len(hits) == 1:
            return hits[0]
        return min(hits, key=lambda t: self.first_at(t, text)) if len({self.first_at(t, text) for t in hits}) == 1 and self._same(hits) else None

    def _same(self, ts):
        return len({" ".join(self.core.get(t) or [t]).lower() for t in ts}) == 1
