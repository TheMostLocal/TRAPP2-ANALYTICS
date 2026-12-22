#!/usr/bin/env python3
# z228 - the management score (pipeline/management_score.py): each rule on a small hand-made filing record.
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import management_score as ms  # noqa: E402

TODAY = date(2026, 12, 18)
ok = 0


def check(name, cond, detail=""):
    global ok
    if not cond:
        print(f"FAIL {name} {detail}")
        sys.exit(1)
    ok += 1


def tx(day, code, owner, role="SVP", shares=1000, price=10.0, acc="0000000000-26-000001"):
    return {"date": day, "code": code, "owner": owner, "role": role, "shares": shares, "price": price, "acc": acc}


# 1. nothing on file but routine Form 4s -> 60 'steady', no reasons
d = {"ticker": "AAA", "cik": 1, "events": [], "insiderTx": [tx("2026-11-01", "A", f"P{i}") for i in range(6)]}
r = ms.score_company(d, TODAY)
check("neutral", r["score"] == 60 and r["label"] == "steady" and not r["reasons"], r)

# 2. too thin -> not scored (never a neutral 60)
r = ms.score_company({"ticker": "BBB", "cik": 2, "events": [], "insiderTx": [tx("2026-11-01", "S", "X")]}, TODAY)
check("not scored", r["score"] is None and r["label"] == "not scored", r)

# 3. CEO resigned, no successor named, interim CFO -> turnover points with links
d = {"ticker": "CCC", "cik": 320193, "k502Seen": {}, "events": [], "insiderTx": [],
     "k502": [{"name": "Ann Lee", "action": "resigned", "titles": ["CEO"], "effective": "2026-06-01", "filed": "2026-06-02", "acc": "0000320193-26-000010", "sentence": "Ms. Lee resigned."},
              {"name": "Bo Ray", "action": "appointed", "titles": ["CFO"], "interim": True, "effective": "2026-07-01", "filed": "2026-07-02", "acc": "0000320193-26-000011", "sentence": "Mr. Ray was appointed interim CFO."}]}
r = ms.score_company(d, TODAY)
kinds = [x["text"] for x in r["reasons"]]
check("ceo left", any(t.startswith("CEO left: Ann Lee") for t in kinds), kinds)
check("no successor", any("no permanent CEO named" in t for t in kinds), kinds)
check("interim cfo", any(t.startswith("interim CFO") for t in kinds), kinds)
check("score", r["score"] == 60 - 8 - 5 - 4, r["score"])
check("link", r["reasons"][0]["url"].startswith("https://www.sec.gov/Archives/edgar/data/320193/000032019326000010/"), r["reasons"][0]["url"])

# 4. a successor named within 60 days -> no 'no successor' point
d["k502"].append({"name": "Cy Dee", "action": "appointed", "titles": ["CEO"], "effective": "2026-06-20", "filed": "2026-06-20", "acc": "0000320193-26-000012", "sentence": "Mr. Dee was appointed CEO."})
r = ms.score_company(d, TODAY)
check("successor named", not any("no permanent CEO" in x["text"] for x in r["reasons"]), r["reasons"])

# 5. a 5.02 sentence citing cause -> conduct, the sentence kept
d2 = {"ticker": "DDD", "cik": 4, "k502Seen": {}, "events": [], "insiderTx": [],
      "k502": [{"name": "Ed Fox", "action": "terminated", "titles": ["CFO"], "effective": "2026-09-01", "filed": "2026-09-02", "acc": "0000000004-26-000001",
                "sentence": "The Board terminated Mr. Fox for cause following an investigation into violations of the Company's Code of Conduct."}]}
r = ms.score_company(d2, TODAY)
check("conduct 502", any(x["kind"] == "conduct" and "for cause" in x["text"] for x in r["reasons"]), r["reasons"])
check("conduct score", r["score"] == 60 - 6 - 20 - 5, r["score"])

# 6. 8-K red items, each kind once with its count; restatement capped with conduct
d3 = {"ticker": "EEE", "cik": 5, "insiderTx": [tx("2026-11-01", "A", f"P{i}") for i in range(5)],
      "events": [{"date": "2026-10-01", "form": "8-K", "items": ["3.01"], "acc": "0000000005-26-000001", "doc": "a.htm"},
                 {"date": "2026-11-01", "form": "8-K", "items": ["3.01"], "acc": "0000000005-26-000002", "doc": "b.htm"},
                 {"date": "2026-11-15", "form": "8-K", "items": ["4.02", "9.01"], "acc": "0000000005-26-000003", "doc": "c.htm"}]}
r = ms.score_company(d3, TODAY)
check("delisting once", sum(1 for x in r["reasons"] if "3.01" in x["text"]) == 1 and any("(2 filings in 180 days)" in x["text"] for x in r["reasons"]), r["reasons"])
check("restatement", any("4.02" in x["text"] for x in r["reasons"]) and r["score"] == 60 - 20 - 6, r["score"])
check("doc url", any(x["url"] and x["url"].endswith("/c.htm") for x in r["reasons"]), r["reasons"])

# 7. selling cluster (3 officers in 30 days) -> -6; mostly under 10b5-1 plans -> -2; a later cluster doesn't stack
sales = [tx("2026-11-02", "S", "Smith John"), tx("2026-11-10", "S", "Doe Jane"), tx("2026-11-20", "S", "Roe Rick"),
         tx("2026-12-05", "S", "Poe Pat"), tx("2026-12-08", "S", "Low Lou"), tx("2026-12-10", "S", "Kay Kim")]
r = ms.score_company({"ticker": "FFF", "cik": 6, "events": [], "insiderTx": sales}, TODAY)
check("cluster", r["score"] == 54 and sum(1 for x in r["reasons"] if "sold in the open market" in x["text"]) == 1, r)
f144 = [{"seller": n, "planDate": "2026-01-15"} for n in ("John Smith", "Jane Doe")]
r = ms.score_company({"ticker": "FFF", "cik": 6, "events": [], "insiderTx": sales[:3], "form144": f144}, TODAY)
check("cluster under plans", r["score"] == 58 and "under Rule 10b5-1 plans" in r["reasons"][0]["text"], r)

# 8. a sale within 90 days of the seller's own 10b5-1 adoption
d4 = {"ticker": "GGG", "cik": 7, "events": [], "insiderTx": [tx("2026-10-20", "S", "Burgum Melissa A")] + [tx("2026-11-01", "A", f"P{i}") for i in range(5)],
      "periodic": {"plans": [{"name": "Melissa Burgum", "key": "burgum-melissa", "adopted": "2026-09-01", "action": "adopted"}]}}
r = ms.score_company(d4, TODAY)
check("sale after plan", any("days after adopting a Rule 10b5-1 plan" in x["text"] for x in r["reasons"]), r["reasons"])

# 9. open-market buys: +4 per buyer (cap +12), CEO / CFO +4 more
buys = [tx("2026-11-0%d" % (i + 1), "P", f"Buyer{i}", role="director") for i in range(4)] + [tx("2026-11-09", "P", "Chief Boss", role="Chair and CEO")]
r = ms.score_company({"ticker": "HHH", "cik": 8, "events": [], "insiderTx": buys}, TODAY)
check("buyers capped", r["score"] == 60 + 12 + 4, r["score"])

# 10. a typo'd future trade date is not a trade
r = ms.score_company({"ticker": "III", "cik": 9, "events": [], "insiderTx": [tx("2027-09-03", "P", "Fut Ure", role="CEO")] * 6}, TODAY)
check("future date", r["score"] is None, r)

# 11. labels
check("labels", [ms.label_of(x) for x in (80, 75, 74, 60, 59, 45, 44, 30, 29, None)] ==
      ["strong", "strong", "steady", "steady", "watch", "watch", "weak", "weak", "poor", "not scored"])

# 12. retention pay within 180 days of a CEO exit
d5 = dict(d, ticker="JJJ", k502=d["k502"][:1], k502Review=[{"eventDate": "2026-08-01", "filed": "2026-08-02", "acc": "0000320193-26-000020",
                                                            "excerpt": "The Committee approved a retention equity award of RSUs to the CFO."}])
r = ms.score_company(d5, TODAY)
check("retention", any(x["kind"] == "pay" for x in r["reasons"]), r["reasons"])

# 13. z264: a unit head is not the CEO - an 8-K naming one leaving is no 'CEO left', a unit head's buy no 'CEO / CFO bought'
check("unit title set", ms._title_set(["EVP", "CEO, Boeing Commercial Airplanes"]) == set() and ms._title_set(["Interim CEO"]) == {"CEO"}
      and ms._title_set(["President", "CEO"]) == {"CEO"})
d6 = {"ticker": "BA", "cik": 12927, "k502Seen": {}, "events": [], "insiderTx": [],
      "k502": [{"name": "Stephanie Pope", "action": "resigned", "titles": ["Executive Vice President", "CEO, Boeing Commercial Airplanes"],
                "effective": "2026-12-01", "filed": "2026-12-02", "acc": "0000012927-26-000099", "sentence": "Ms. Pope resigned."}]}
r = ms.score_company(d6, TODAY)
check("unit head leaving", not any("CEO left" in x["text"] or "no permanent CEO" in x["text"] for x in r["reasons"]), r["reasons"])
unit_buy = [tx("2026-11-0%d" % (i + 1), "P", f"Buyer{i}", role="director") for i in range(2)] + \
           [tx("2026-11-09", "P", "Pope Stephanie F", role="EVP, Pres. & CEO, BCA")]
r = ms.score_company({"ticker": "BAB", "cik": 10, "events": [], "insiderTx": unit_buy}, TODAY)
check("unit head buy", not any("the CEO / CFO bought" in x["text"] for x in r["reasons"]), r["reasons"])
lead_doc = {"leadership": {"people": {"hemsley-stephen": {"name": "Stephen J Hemsley", "roles": [{"title": "CEO", "status": "reported"}]}}}}
check("the director rule's CEO", ms._ceo_cfo("director, CEO, UHG", lead_doc, "HEMSLEY STEPHEN J") is True
      and ms._ceo_cfo("Chief Executive Officer, Optum") is False and ms._ceo_cfo("Chair and CEO") is True
      and ms._ceo_cfo("CEO Americas Kloeckner Metals") is False and ms._ceo_cfo("Sr. V.P. CFO") is True)
check("vice chair", ms._title_set(["Vice Chair"]) == set() and ms._title_set(["Chair", "CEO"]) == {"Chair", "CEO"})

print(f"{ok} passed")
