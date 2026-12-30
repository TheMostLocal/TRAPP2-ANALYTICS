#!/usr/bin/env python3
"""TRAPP2-ANALYTICS / tests/test_news_enrich.py - z336: pipeline/news_enrich.py on real-shaped headlines and summaries.
    python3 tests/test_news_enrich.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import news_enrich as ne                                                        # noqa: E402

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def one(head, summ="", **kw):
    t = ne.targets_of(head, summ, kw.get("author"), kw.get("source"))
    return t[0] if t else None


def main():
    # ids and times
    a = "https://finance.yahoo.com/news/x-123.html?utm_source=tw&guccounter=1&id=7#top"
    check(ne.canonical_url(a) == "https://finance.yahoo.com/news/x-123.html?id=7", "canonical URL drops tracking and the fragment")
    check(ne.article_id(a) == ne.article_id("https://finance.yahoo.com/news/x-123.html?id=7") and len(ne.article_id(a)) == 20, "one id per story")
    check(ne.time_check("2026-12-29T14:43:31Z", "2026-12-29T15:00:00Z") == ("2026-12-29T14:43:31Z", "ok"), "time ok")
    check(ne.time_check("2026-12-29T18:00:00Z", "2026-12-29T15:00:00Z") == ("2026-12-29T15:00:00Z", "future"), "a time after the fetch is clamped and flagged")
    check(ne.time_check(None, "2026-12-29T15:00:00Z") == ("2026-12-29T15:00:00Z", "estimated"), "no time: the fetch time, flagged")
    check(ne.time_check(1767020611, "2026-12-29T15:00:00Z")[1] == "ok" and ne.time_check("2024-06-01T00:00:00Z", "2026-12-29T15:00:00Z")[1] == "old", "unix seconds; over 400 days = old")
    check(ne.time_check("2026-12-29T14:43:31.51234+00:00", "2026-12-29T15:00:00Z")[0] == "2026-12-29T14:43:31Z", "Postgres-style fractions")

    # bylines
    check(ne.byline("By Karen Brettell NEW YORK, Dec 29 (Reuters) - The dollar edged down") == "Karen Brettell", "Reuters byline")
    check(ne.byline("By Jane Doe and John Q. Public, Bloomberg - shares") == "Jane Doe and John Q. Public", "two authors")
    check(ne.byline("Shares of Apple rose 2% after…") is None, "no byline - none")
    check(ne.byline("By Reuters Staff", "Reuters") is None, "the publisher is not an author")

    # analyst targets - the sentence word for word, and who said it
    t = one("Wedbush raises Apple price target to $350 from $325, keeps Outperform")
    check(t and (t["value"], t["from"], t["action"], t["firm"], t["rating"], t["by"]["kind"]) == (350, 325, "raise", "Wedbush", "Outperform", "firm"), f"firm note: {t}")
    check(t["quote"] == "Wedbush raises Apple price target to $350 from $325, keeps Outperform" and t["where"] == "headline", "quoted as written")
    s = "Apple shares rose 1%. Morgan Stanley analyst Erik Woodring raised his price target on Apple to $273 from $252 and kept an Overweight rating. The stock is up 30% this year."
    t = one("Apple gains", s)
    check(t and (t["value"], t["from"], t["analyst"], t["firm"], t["by"]["kind"], t["rating"]) == (273, 252, "Erik Woodring", "Morgan Stanley", "analyst", "Overweight"), f"named analyst: {t}")
    check(t["quote"].startswith("Morgan Stanley analyst Erik Woodring raised") and t["quote"].endswith("Overweight rating.") and t["where"] == "summary", "the sentence alone, as written")
    t = one("Nvidia's run", "JPMorgan's Samik Chatterjee lifted the target price to $255. He sees data-center demand holding.")
    check(t and (t["value"], t["analyst"], t["firm"], t["action"]) == (255, "Samik Chatterjee", "JPMorgan", "raise"), f"Firm's Name: {t}")
    t = one("Is Nvidia a buy?", "Our price target for Nvidia is $220, implying 15% upside from here.", author="Jane Doe", source="Motley Fool")
    check(t and t["value"] == 220 and t["by"] == {"kind": "author", "name": "Jane Doe"} and t["action"] == "states", f"the author's own target: {t}")
    t = one("Is Nvidia a buy?", "A price target of $220 makes sense.", source="Motley Fool")
    check(t and t["by"] == {"kind": "author", "name": "Motley Fool"}, "no byline: the publisher")
    t = one("Tesla slips", "Tesla shares fell 5% after Piper Sandler cut its price target to $400 from $450 but kept an Overweight rating.")
    check(t and (t["value"], t["from"], t["action"], t["firm"]) == (400, 450, "lower", "Piper Sandler"), f"a cut: {t}")
    t = one("Goldman Sachs initiates coverage of Snowflake with a Buy rating and $220 price target")
    check(t and (t["value"], t["action"], t["firm"], t["rating"]) == (220, "initiate", "Goldman Sachs", "Buy"), f"initiation: {t}")
    t = one("Netflix price target raised to $1,250 from $1,100 at Jefferies")
    check(t and (t["value"], t["from"], t["firm"]) == (1250, 1100, "Jefferies"), f"'price target raised to … at Jefferies': {t}")
    t = one("Analysts move", "Citi raises its price target on Meta from $700 to $800.")
    check(t and (t["value"], t["from"], t["action"]) == (800, 700, "raise"), f"from … to …: {t}")
    t = one("Wall Street mixed", "The average analyst price target is $180, according to LSEG data.")
    check(t and t["by"] == {"kind": "consensus"}, f"consensus: {t}")
    check(one("Company sets revenue target", "The company set a target of $10 billion in revenue by 2030.") is None, "a $10 billion goal is not a price target")
    check(one("Margins", "Management set a margin target of $5 per unit.") is None, "a margin target is not a price target")
    check(one("UBS sees the S&P 500 at 7,500 by end of 2027") is None, "an index level with no target words is not one")
    check(len(ne.targets_of("Wedbush raises Apple price target to $350", "Wedbush raises Apple price target to $350 from $325.")) == 1, "the same target twice in one article: once")

    # the firm one sentence back, an unlisted firm, kept = reiterate, the company the target is on
    t = one("Coinbase", "BTIG cut its view. According to TheFly, analyst Andrew Harte lowered the firm’s price target on the stock to $170 from $240 while maintaining a ‘Buy’ rating.")
    check(t and (t["analyst"], t["firm"], t["action"]) == ("Andrew Harte", "BTIG", "lower"), f"the firm from the sentence before: {t and (t['analyst'], t['firm'])}")
    t = one("PepsiCo", "According to The Fly, Freedom Broker downgraded PepsiCo to ‘Hold’ from ‘Buy’ with an unchanged price target of $147.")
    check(t and t["by"] == {"kind": "firm", "firm": "Freedom Broker"} and t["action"] == "reiterate", f"an unlisted firm: {t and t['by']}")
    t = one("SpaceX", "Dec. 24, Jefferies kept its Buy rating and $210 price target on SpaceX.")
    check(t and t["action"] == "reiterate" and t["on"] == "SpaceX", f"kept = reiterate, on SpaceX: {t and (t['action'], t['on'])}")
    t = one("Morgan Stanley Raises Its Spotify Target to $750. Is It Still Too Low?")
    check(t and (t["value"], t["action"], t["firm"], t["on"]) == (750, "raise", "Morgan Stanley", "Spotify"), f"a headline in title case: {t and (t['action'], t['on'])}")
    t = one("Spotify", "Key TakeawaysMorgan Stanley raised its Spotify price target to $750 from $700 and kept its Overweight rating.")
    check(t and t["firm"] == "Morgan Stanley" and t["on"] == "Spotify", f"TIKR's glued heading; on Spotify: {t and (t['firm'], t['on'])}")
    t = one("Palo Alto", "Key TakeawaysDan Ives of Yorkville Ives repeated his Outperform rating and $550 price target on Palo Alto Networks on Dec.")
    check(t and (t["analyst"], t["firm"], t["action"], t["on"]) == ("Dan Ives", "Yorkville Ives", "reiterate", "Palo Alto Networks"), f"a named person of an unlisted firm: {t and (t['analyst'], t['firm'], t['action'], t['on'])}")
    e = ne.enrich({"url": "https://x.com/b", "headline": "Goldman starts California Resources", "summary": "Goldman Sachs has started coverage of California Resources (NYSE: CRC) with a Buy rating and a 12-month price target of $54.",
                   "ticker": "OVV", "_tickerConfident": True, "source": "Investing.com", "datetime": "2026-12-29T13:00:00Z"},
                  universe={"OVV", "CRC"}, names={"OVV": ["OVINTIV"], "CRC": ["CALIFORNIA", "RESOURCES"]}, fetched_at="2026-12-29T15:00:00Z")
    check(e["targets"][0]["ticker"] == "CRC" and e["targets"][0]["action"] == "initiate" and "CRC" in e["tickers"], f"the target is on CRC, not OVV: {e['targets'][0].get('ticker')} {e['tickers']}")
    check(ne.product_of("The company unveils 24 new stores") is None and ne.product_of("Adobe launches AI-assisted editing") is None, "no bare numbers or 'AI-assisted' as products")

    # topics, products, awards, tickers
    tp = ne.topics_of("Apple faces DOJ probe over App Store; shares fall. The company unveils iPhone 18 Pro next week and raised its dividend.")
    check({"legal", "product", "dividend"} <= set(tp), f"topics {tp}")
    check(ne.topics_of("Boeing hit with class action over 737 MAX recall") [:1] == ["legal"], "a scandal is 'legal'")
    check(ne.product_of("Apple unveils iPhone 18 Pro with a new chip") == "iPhone 18 Pro", "product named")
    check(ne.product_of("FDA approves Eli Lilly's Kisunla for early Alzheimer's") == "Kisunla", "FDA approval names the drug")
    check(ne.product_of("Shares rose on Tuesday") is None, "no launch - no product")
    names = {"NVDA": ["NVIDIA"], "MSFT": ["MICROSOFT"], "COST": ["COSTCO", "WHOLESALE"]}
    uni = list(names)
    sym = lambda t, s: f"({t})" in s or f"${t}" in s                                   # noqa: E731
    nh = lambda tok, s: tok.lower() in s.lower() and any(w[:1].isupper() for w in s.split() if w.lower() == tok.lower())  # noqa: E731
    check(ne.award_ticker("Costco Wholesale named one of America's Most Admired Companies by Fortune.", uni, names, sym, nh, prefer="NVDA") == "COST",
          "the award goes to the company in front of 'named', not the ticker it was fetched under")
    check(ne.award_ticker("Microsoft and Nvidia were ranked among the best places to work.", uni, names, sym, nh, prefer="NVDA") == "NVDA", "two winners: the fetched one kept")
    e = ne.enrich({"url": "https://x.com/a", "headline": "Costco Wholesale named to Fortune's World's Most Admired list", "summary": "",
                   "ticker": "NVDA", "_suggestedTicker": "NVDA", "_tickerConfident": True, "source": "PR Newswire", "datetime": "2026-12-29T13:00:00Z"},
                  related=set(), universe=uni, names=names, symbol_hit=sym, name_hit=nh, fetched_at="2026-12-29T15:00:00Z")
    check(e["ticker"] == "COST" and e["awardOf"] == "COST" and e["_reassignedFrom"] == "NVDA" and e["tickers"][0] == "COST" and "award" in e["topics"], f"award re-paired: {e['ticker']} {e['tickers']}")
    ab = ne.tickers_about("AAPL", True, {"MSFT", "ZZZZ"}, "Apple (NASDAQ: AAPL) and $NVDA rally; IT spending (IT) rises", {"AAPL", "MSFT", "NVDA", "IT"})
    check(ab == ["AAPL", "MSFT", "NVDA", "IT"], f"about: the fetched ticker, the feed's links in the book, explicit forms ({ab})")
    check(ne.tickers_about("AAPL", False, set(), "Apple rallies", {"AAPL"}) == [], "not confident: no ticker claimed")
    # z342 (SR-194): the main ticker is the one the text names, not the feed that reached the story first
    names2 = {"WMT": ["WALMART"], "ORCL": ["ORACLE"], "AMZN": ["AMAZON"], "AMD": ["AMD", "ADVANCED"], "BIDU": ["BAIDU"], "PL": ["PLANET"], "SPGI": ["S&P", "GLOBAL"]}
    uni2 = set(names2)
    sym2 = lambda t, s: f"({t})" in s or f"${t}" in s or f": {t})" in s or f":{t})" in s           # noqa: E731
    nh2 = lambda tok, s: tok.lower() in s.lower().replace("’", "'").split() or tok.lower() in s.lower()   # noqa: E731
    pp = lambda f, rel, h, sm="": ne.pick_primary(f, rel, h, sm, uni2, names2, sym2, nh2)        # noqa: E731
    check(pp("WMT", {"WMT", "ORCL"}, "Oracle Will Be Hit By Tax Loss Selling") == ("ORCL", True), "Oracle's story is ORCL's, not the WMT feed's")
    check(pp("AMZN", {"AMZN", "WMT"}, "Walmart (WMT) Is a Great Retailer, but Is It a Great Investment?") == ("WMT", True), "'Walmart (WMT)' beats the AMZN feed")
    check(pp("AMD", {"AMD", "BIDU"}, "Baidu (BIDU) Stock Slides as AI Chip Unit Files for IPO") == ("BIDU", True), "Baidu's story is BIDU's")
    check(pp("PL", {"PL", "LUNR"}, "Rocket Lab Lands Another Launch Contract", "Rocket Lab shares rose") == ("PL", False), "Rocket Lab (not in the book): no ticker claimed")
    check(pp("AMZN", {"AMZN", "WMT"}, "Retail stocks to watch", "Amazon and Walmart both report") == ("AMZN", True), "both named in the summary: the fetched one keeps it")
    check(pp("WMT", set(), "Walmart raises its dividend") == ("WMT", True), "no links: the text decides")
    row = {"id": "x", "ticker": "WMT", "tickers": ["WMT", "ORCL"], "suggested": "WMT", "confident": True, "headline": "Oracle Will Be Hit By Tax Loss Selling", "summary": ""}
    fix = ne.rescore_row(row, uni2, names2, sym2, nh2)
    check(fix == {"ticker": "ORCL", "confident": True, "tickers": ["ORCL", "WMT"], "suggested": "ORCL"}, f"a stored row re-scored: {fix}")
    check(ne.rescore_row({"id": "y", "ticker": "WMT", "tickers": ["WMT"], "suggested": "WMT", "confident": True, "headline": "Walmart raises its dividend"}, uni2, names2, sym2, nh2) is None, "a right row: no change")

    r = ne.row_for_supabase(e)
    check(r["id"] == e["id"] and r["published_at"] == "2026-12-29T13:00:00Z" and r["award_of"] == "COST" and r["time_check"] == "ok" and r["via"].endswith("·v2"), "a Supabase row, stamped with the rule")
    print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
