# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_company_recap.py
#  z375 - the recap's lines on companies that were bought, went bankrupt or left their exchange (pipeline/company_recap.py)
# ============================================================
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import company_recap as cr  # noqa: E402


def reg(symbols, pending=(), leads=()):
    return {"schema": cr.SCHEMA, "asOf": "2026-12-30", "symbols": symbols, "pending": list(pending), "leads": list(leads)}


def e(t, d, **k):
    return dict({"type": t, "date": d, "checked": None, "detected": d}, **k)


R = reg({
    "MKTX": {"events": [e("acquired", "2026-12-18", name="MarketAxess Holdings Inc.", by="Intercontinental Exchange, Inc.", byTicker="ICE", deal={"cash": 167.0}, size=5.9e9)]},
    "OGN": {"events": [e("acquired", "2026-12-11", name="Organon & Co.", by="Sun Pharmaceutical Industries", deal={"cash": 14.0})], "expired": {"size": 3.7e9}},
    "RIGG": {"events": [e("acquired", "2026-12-15", name="Valaris Limited", by="Transocean Ltd.", byTicker="RIG", deal={"ratio": 15.235, "toTicker": "RIG"}, size=5.4e9)]},
    "CHMI": {"events": [e("acquired", "2026-12-21", name="Cherry Hill", by="TPG", size=8e7)]},
    "TINY": {"events": [e("delisted", "2026-12-17", name="Tiny Corp", exchange="Nasdaq", size=1e7)]},
    "OPTU": {"events": [e("bankruptcy", "2026-12-16", name="Optimum Communications, Inc.", chapter="11", size=1.4e8)]},
    "HAND": {"events": [e("merged", "2026-12-16", name="Hand Checked Corp", to="NEWC", toName="New Corp", checked="2026-12-30")]},
    "FORM": {"events": [e("form", "2026-12-16", name="x", to="^X")]}},
    pending=[{"symbol": "BIGG", "name": "Big Co", "by": "Buyer Corp.", "byTicker": "BUY", "cash": 40.0, "announced": "2026-12-17", "size": 9e9, "text": "Buyer Corp. agreed to buy Big Co for $40 in cash a share"},
             {"symbol": "SMOL", "name": "Small Co", "by": "Buyer", "cash": 4.0, "announced": "2026-12-17", "size": 9e7, "text": "x"}])


def test_words():
    assert cr.short("Organon & Co.") == "Organon" and cr.short("MarketAxess Holdings Inc.") == "MarketAxess" and cr.short("Barrick Gold Corporation (now Barrick Mining Corporation)") == "Barrick Gold"
    assert cr.short("Coca-Cola Company") == "Coca-Cola" and cr.short("X Co") == "X Co"
    assert cr.day("2026-12-08") == "Dec 8" and cr.money(5.9e9) == "$5.9 billion"


def test_a_week():
    ls, d = cr.lines(R, "weekly", "2026-12-11", "2026-12-18")
    assert ls[0] == ("Companies: MarketAxess (MKTX) was bought by Intercontinental Exchange for $167.00 in cash a share on Dec 18 · Valaris (RIGG) was bought by Transocean for 15.235 RIG shares a share on Dec 15 · "
                     "Hand Checked (HAND) merged into New on Dec 16 · 2 more"), ls[0]
    assert ls[1] == "Deals announced: Buyer is buying Big (BIGG) for $40.00 in cash a share, about $9.0 billion", ls[1]
    assert d["smaller"] == 2 and [x["symbol"] for x in d["events"]] == ["MKTX", "RIGG", "HAND"], "the day the week starts from is not in it (OGN, Dec 11)"
    assert cr.lines(R, "daily", "2026-12-22", "2026-12-23") == ([], None) and cr.lines(None, "daily", "a", "b") == ([], None)


def test_a_held_name_comes_first_whatever_its_size():
    ls, _ = cr.lines(R, "daily", "2026-12-15", "2026-12-16", {"OPTU"})
    assert ls[0].startswith("Companies: Optimum Communications (OPTU) filed for Chapter 11 bankruptcy on Dec 16, held in an open trade"), ls


def test_it_goes_before_the_bots_line():
    p = {"daily": {"from": "2026-12-17", "through": "2026-12-18", "bullets": ["Sectors: x", "Macro: y", "Bot: z"]}, "weekly": {"from": "2026-12-23", "through": "2026-12-24", "bullets": ["Bot: z"]}, "prevWeek": {"from": "2026-12-11"}}
    cr.add(p, R)
    assert [b.split(":")[0] for b in p["daily"]["bullets"]] == ["Sectors", "Companies", "Macro", "Bot"] and p["daily"]["companies"]["events"][0]["symbol"] == "MKTX"
    assert p["weekly"] == {"from": "2026-12-23", "through": "2026-12-24", "bullets": ["Bot: z"]} and "bullets" not in p["prevWeek"]


def test_cards_only_for_what_a_trade_holds():
    r = reg({}, pending=R["pending"] + [{"symbol": "ODD", "by": "Someone", "unclear": "holders could choose between cash and shares", "announced": "2026-12-20", "text": "Someone agreed to buy Odd", "source": "https://sec/odd"}],
            leads=[{"ticker": "HELD", "kind": "delisted", "headline": "Held Corp to be delisted from Nasdaq", "source": "Wire", "at": "2026-12-29T10:00:00Z", "url": "https://n/x"},
                   {"ticker": "NOPE", "headline": "Nope to be acquired"}, {"ticker": "BIGG", "headline": "Big to be acquired", "onFile": True}])
    c = cr.cards(r, {"BIGG", "ODD", "HELD"})
    assert [x["ticker"] for x in c] == ["BIGG", "ODD", "HELD"] and len({x["id"] for x in c}) == 3 and all(x["type"] == "dataCheck" and x["sev"] == "watch" for x in c)
    assert "settles by itself at $40.00 in cash a share" in c[0]["detail"] and "will freeze that day and wait for you" in c[1]["detail"] and "Nothing is settled on a headline" in c[2]["detail"]
    assert cr.cards(r, set()) == []


if __name__ == "__main__":
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {str(ex)[:700]}")
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
