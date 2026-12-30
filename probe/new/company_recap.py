#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/company_recap.py
#
#  z375 - THE MARKET RECAP SAYS WHICH COMPANIES WERE BOUGHT, WENT BANKRUPT OR LEFT THEIR EXCHANGE. Collin 12-30: "we could use
#  this as news for our own market recaps for bigger names sucking up another and delistings/bankruptcies. this will need to
#  be in sync with news".
#  market_wrap.py adds these to the day, the week and the month. Everything comes from the symbol registry
#  (data/symbols/registry.json, z372: each event dated, with its filing), never from a headline:
#    Companies   what happened between two sessions, the biggest first
#    Deals       the ones announced and not closed yet
#  WHICH ONES: a name an open trade holds; a company worth $2 billion or more; one whose size isn't known when the event was
#  written and checked by hand. The smaller ones are counted, not named.
#  cards(): a Review card for a held name with a deal announced, a delisting started or a headline nobody has matched to a
#  filing yet. Stdlib only. Offline self-test: tests/test_company_recap.py.
# ============================================================
import re

BUILD = "z375"
SCHEMA = "valuatio-symbols/v1"
BIG = 2e9
MOST = {"daily": 4, "weekly": 6, "monthly": 8}
KINDS = ("acquired", "merged", "delisted", "renamed", "bankruptcy")
_LEGAL = re.compile(r"[,\s]+(?:Inc|Incorporated|Corp|Corporation|Ltd|Limited|PLC|plc|N\.V|S\.A|L\.P|LLC|Co|Company|Holdings|Bancorp(?=\W*$))\.?\s*$", re.I)
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def day(d):
    d = str(d)
    return f"{_MON[int(d[5:7]) - 1]} {int(d[8:10])}" if len(d) >= 10 else d


def short(name):
    """'Organon & Co.' -> 'Organon', 'Kenvue Inc.' -> 'Kenvue'."""
    s = re.sub(r"\s*\((?:now|formerly)[^)]*\)", "", str(name or "")).strip()
    s = re.sub(r"^The\s+(?=\S{2,}\s)", "", s)
    for _ in range(2):
        t = _LEGAL.sub("", s).strip(" ,&")
        if len(t) < 3:
            break
        s = t
    return s


def money(v):
    return f"${v / 1e12:.1f} trillion" if v >= 1e12 else f"${v / 1e9:.1f} billion" if v >= 1e9 else f"${v / 1e6:.0f} million"


def _terms(e):
    d = e.get("deal") or {}
    p = []
    if d.get("ratio"):
        p.append(f"{d['ratio']:.6f}".rstrip("0").rstrip(".") + f" {d.get('toTicker') or e.get('byTicker') or e.get('to') or 'of its'} share" + ("" if d["ratio"] == 1 else "s"))
    if d.get("cash"):
        p.append(f"${d['cash']:,.2f} in cash")
    return " and ".join(p) + " a share" if p else ""


def sentence(sym, e):
    """One event for the recap."""
    n, t = f"{short(e.get('name') or sym)} ({sym})", e["type"]
    if t in ("acquired", "merged"):
        who = short(e.get("by") or e.get("toName") or e.get("to") or "another company")
        out = f"{n} " + ("was taken private by " if e.get("private") else "merged into " if t == "merged" else "was bought by ") + who + (f" for {_terms(e)}" if _terms(e) else "")
    elif t == "bankruptcy":
        out = f"{n} filed for {'Chapter ' + str(e['chapter']) + ' ' if e.get('chapter') else ''}bankruptcy"
    elif t == "renamed":
        out = f"{n} trades as {e.get('to')} now"
    elif e.get("fund"):
        out = f"{n} closed"
    else:
        out = f"{n} was taken off {'the ' if str(e.get('exchange')) == 'NYSE' else ''}{e.get('exchange') or 'its exchange'}"
    return out + f" on {day(e['date'])}"


def happened(reg, base, S, held=()):
    """The events after `base` up to `S` -> (the ones to name, biggest first; how many smaller ones)."""
    out, small = [], 0
    for sym, rec in ((reg or {}).get("symbols") or {}).items():
        for e in rec.get("events") or []:
            d = str(e.get("date"))[:10]
            if e.get("type") not in KINDS or not (str(base) < d <= str(S)):
                continue
            size = e.get("size") or rec.get("size") or (rec.get("expired") or {}).get("size")
            if sym in held or (size or 0) >= BIG or (size is None and e.get("checked") and not e.get("fund")):
                out.append(dict(e, symbol=sym, size=size, held=sym in held))
            else:
                small += 1
    out.sort(key=lambda e: (not e["held"], -(e["size"] or 0), e["date"], e["symbol"]))
    return out, small


def announced(reg, base, S, held=()):
    p = [x for x in (reg or {}).get("pending") or [] if str(base) < str(x.get("announced"))[:10] <= str(S) and (x["symbol"] in held or (x.get("size") or 0) >= BIG)]
    return sorted(p, key=lambda x: (x["symbol"] not in held, -(x.get("size") or 0), x["symbol"]))


def lines(reg, kind, base, S, held=()):
    """-> (the recap's lines, the same as data)"""
    if not isinstance(reg, dict) or reg.get("schema") != SCHEMA or kind not in MOST:
        return [], None
    ev, small = happened(reg, base, S, held)
    dl = announced(reg, base, S, held)
    n, out = MOST[kind], []
    if ev:
        more = len(ev) - n if len(ev) > n else 0
        out.append("Companies: " + " · ".join(sentence(e["symbol"], e) + (", held in an open trade" if e["held"] else "") for e in ev[:n])
                   + (f" · {more + small} more" if more + small else ""))
    if dl:
        out.append("Deals announced: " + " · ".join(f"{short(x.get('by')) or 'a buyer'} is buying {short(x.get('name') or x['symbol'])} ({x['symbol']})"
                                                     + (f" for {_terms({'deal': x, 'byTicker': x.get('byTicker')})}" if _terms({"deal": x, "byTicker": x.get("byTicker")}) else "")
                                                     + (f", about {money(x['size'])}" if (x.get("size") or 0) >= BIG else "") for x in dl[:n]) + (f" · {len(dl) - n} more" if len(dl) > n else ""))
    if not out:
        return [], None
    return out, {"events": [{k: e.get(k) for k in ("symbol", "type", "date", "name", "by", "byTicker", "to", "deal", "source", "size", "held", "private") if e.get(k)} for e in ev],
                 "smaller": small, "announced": dl}


def add(periods, reg, held=()):
    """Put them on the wrap's day, week and month, before the bot's own lines."""
    for k in MOST:
        p = (periods or {}).get(k)
        if not isinstance(p, dict) or not p.get("from"):
            continue
        ls, data = lines(reg, k, p["from"], p["through"], held)
        if ls:
            b = p.setdefault("bullets", [])
            at = next((i for i, x in enumerate(b) if str(x).startswith(("Macro:", "Bot:", "Quant book:"))), len(b))
            b[at:at] = ls
            p["companies"] = data
    return periods


def cards(reg, held=()):
    """One Review card for each thing a trader's money is waiting on -> the feed's items."""
    if not isinstance(reg, dict) or reg.get("schema") != SCHEMA:
        return []
    out = []

    def card(sym, key, sev, label, detail, src):
        out.append({"id": f"company:{sym}:{key}", "type": "dataCheck", "source": "Company events", "area": "Bot", "kind": "company", "sev": sev, "ticker": sym, "label": label,
                    "detail": detail + (f" Source: {src}" if src else ""), "asOf": reg.get("asOf")})
    for p in reg.get("pending") or []:
        if p.get("symbol") in held:
            what = _terms({"deal": p, "byTicker": p.get("byTicker")})
            card(p["symbol"], f"deal:{p.get('announced')}", "watch", f"{p['symbol']} is being bought and an open trade holds it",
                 f"{p.get('text')}, announced {p.get('announced')}" + (f", expected to close {p['expected']}" if p.get("expected") else "") + ". "
                 + (f"The trade settles by itself at {what} on the day it closes." if what and not p.get("unclear") else f"Its terms do not read one way ({p.get('unclear') or 'none found'}), so the trade will freeze that day and wait for you."),
                 p.get("source"))
    for x in reg.get("leads") or []:
        if x.get("ticker") in held and not x.get("onFile"):
            key = re.sub(r"[^a-z0-9]+", "-", str(x.get("headline") or x.get("kind")).lower())[:48]
            card(x["ticker"], f"lead:{key}", "watch", f"{x['ticker']}: news about its future, and an open trade holds it",
                 f"“{x.get('headline')}” ({x.get('source') or 'news'}, {str(x.get('at'))[:10]}). No filing on file says what happens to its shares yet. Nothing is settled on a headline.", x.get("url"))
    return out
