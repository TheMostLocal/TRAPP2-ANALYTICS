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

# 4b. z348: one departure told in two filings (the notice, then the filing that names the successor) is scored once; a second
# departure years apart, or another person's, still counts
two = lambda filed, eff, nm="Mark Chi", ti="CFO", acc="0000320193-26-000020": {"name": nm, "action": "resigned", "titles": [ti], "effective": eff,  # noqa: E731
                                                                              "filed": filed, "acc": acc, "sentence": "He will step down."}
base = {"ticker": "CC2", "cik": 320193, "k502Seen": {}, "events": [], "insiderTx": []}
r = ms.score_company(dict(base, k502=[two("2026-08-19", "2026-09-25"), two("2026-09-10", "2026-09-25", acc="0000320193-26-000021")]), TODAY)
check("one departure, two filings", sum(x["text"].startswith("CFO left") for x in r["reasons"]) == 1 and r["score"] == 60 - 6 - 5, (r["score"], r["reasons"]))
r = ms.score_company(dict(base, k502=[two("2026-08-19", "2026-09-25", ti="CEO"), two("2026-09-10", "2026-09-25", ti="CEO", acc="0000320193-26-000021")]), TODAY)
check("told twice is not a revolving door", not any("CEO departures in 24 months" in x["text"] for x in r["reasons"]), r["reasons"])
r = ms.score_company(dict(base, k502=[two("2025-08-19", "2025-09-25"), two("2026-09-10", "2026-09-25", nm="Dee Oh", acc="0000320193-26-000021")]), TODAY)
check("two people, two departures", sum(x["text"].startswith("CFO left") for x in r["reasons"]) == 2, r["reasons"])

# 4c. z348: a successor named months ahead, with the departure, is a successor; an interim is not; an interim's own exit is no
# departure; a departure that names no title takes the one the person's Form 4s give; 'no successor' waits for today's reader
ev = lambda nm, act, ti, eff, filed, acc="0000320193-26-000030": {"name": nm, "key": nm.lower().replace(" ", "-"), "action": act, "titles": ti, "effective": eff, "filed": filed, "acc": acc,  # noqa: E731
                                                                "interim": ti[:1] == ["Interim CEO"], "sentence": "x."}
r = ms.score_company(dict(base, k502=[ev("Al Man", "resigned", ["CEO"], "2026-09-30", "2026-03-24"), ev("Jim Min", "appointed", ["CEO"], "2026-10-01", "2026-03-24")]), TODAY)
check("named with the departure, six months ahead", r["score"] == 60 - 8, r["reasons"])
r = ms.score_company(dict(base, k502=[ev("Al Man", "resigned", ["CEO"], "2026-09-30", "2026-09-30"), ev("Jo Int", "appointed", ["Interim CEO"], "2026-09-30", "2026-09-30")]), TODAY)
check("an interim is not the successor", any("no permanent CEO named" in x["text"] for x in r["reasons"]) and r["score"] == 60 - 8 - 5 - 6, (r["score"], r["reasons"]))
r = ms.score_company(dict(base, k502=[ev("Jo Int", "resigned", ["Interim CEO"], "2026-09-30", "2026-09-30")]), TODAY)
check("an interim making way is no departure", r["score"] == 60 and not r["reasons"], r["reasons"])
lead = {"people": {"julia-don": {"name": "Julia Don", "roles": [], "form4": {"titles": ["CFO"]}}}}
r = ms.score_company(dict(base, leadership=lead, k502=[ev("Julia Don", "resigned", [], "2026-12-01", "2026-10-05")]), TODAY)
check("the title from the Form 4s", r["score"] == 60 - 6 and "Julia Don (CFO on their Form 4)" in r["reasons"][0]["text"], r["reasons"])
old = dict(base, k502PaySeen={"0000320193-26-000030": "2026-06-02"}, k502=[ev("Al Man", "resigned", ["CEO"], "2026-06-01", "2026-06-02")])
check("read by an older reader: no word on a successor", ms.score_company(old, TODAY)["score"] == 60 - 8 and ms.score_company(dict(old, k502Ver=ms.sm.K502_VER), TODAY)["score"] == 60 - 8 - 5)

# 5. a 5.02 sentence citing cause -> conduct, the sentence kept
d2 = {"ticker": "DDD", "cik": 4, "k502Seen": {}, "events": [], "insiderTx": [],
      "k502": [{"name": "Ed Fox", "action": "terminated", "titles": ["CFO"], "effective": "2026-09-01", "filed": "2026-09-02", "acc": "0000000004-26-000001",
                "sentence": "The Board terminated Mr. Fox for cause following an investigation into violations of the Company's Code of Conduct."}]}
r = ms.score_company(d2, TODAY)
check("conduct 502", any(x["kind"] == "conduct" and "for cause" in x["text"] for x in r["reasons"]), r["reasons"])
check("conduct score", r["score"] == 60 - 6 - 20 - 5, r["score"])

# 6. 8-K red items, each kind once with its count; restatement capped with conduct
d3 = {"ticker": "EEE", "cik": 5, "insiderTx": [tx("2026-11-01", "A", f"P{i}") for i in range(5)],
      "events": [{"date": "2026-10-01", "form": "8-K", "items": ["3.01"], "listing": {"kind": "missed"}, "acc": "0000000005-26-000001", "doc": "a.htm"},
                 {"date": "2026-11-01", "form": "8-K", "items": ["3.01"], "listing": {"kind": "missed", "text": "The bid price had closed below $1.00."}, "acc": "0000000005-26-000002", "doc": "b.htm"},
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


# z275 (#20 v2) - ownership held: officers' and directors' newest Form 4 holdings over the SEC share count
def htx(day, owner, after, role="SVP", ind=False, cik=None, deriv=None, acc="0000000000-26-000009"):
    r = tx(day, "A", owner, role=role, acc=acc)          # an award line - no sale, so no selling cluster in these cases
    r["after"] = after
    if ind:
        r["indirect"] = True
    if cik:
        r["ownerCik"] = cik
    if deriv:
        r["deriv"] = deriv
    return r


base_tx = [tx("2026-11-01", "A", f"P{i}") for i in range(6)]
ceo = [htx("2026-06-01", "Doe Jane", 1_500_000, role="director, CEO", cik=11),
       htx("2026-09-01", "Doe Jane", 2_000_000, role="director, CEO", cik=11),          # newest direct line wins
       htx("2026-09-01", "Doe Jane", 500_000, role="director, CEO", ind=True, cik=11),  # + the trust
       htx("2026-09-01", "Doe Jane", 9_000_000, role="director, CEO", cik=11, deriv="Stock Option")]   # options never count
d = {"ticker": "OWN", "cik": 20, "events": [], "insiderTx": base_tx + ceo}
own = ms.ownership(d, 100_000_000, TODAY)
check("ownership sums the person's direct and indirect", own and own["shares"] == 2_500_000 and own["pct"] == 2.5
      and own["holders"][0]["name"] == "Doe Jane" and own["asOf"] == "2026-09-01", own)
r = ms.score_company(d, TODAY, 100_000_000)
o = [x for x in r["reasons"] if x["kind"] == "ownership"]
check("1 % or more is +3", len(o) == 1 and o[0]["pts"] == 3 and "at least 2.50% of the shares" in o[0]["text"]
      and "Doe Jane (director, CEO; Form 4) 2.50%" in o[0]["text"] and r["score"] == 63 and r["ownership"]["pct"] == 2.5, (o, r.get("score")))
r0 = ms.score_company(d, TODAY)
check("no share count, no ownership reason - the score as before", r0["score"] == 60 and r0["ownership"] is None
      and not any(x["kind"] == "ownership" for x in r0["reasons"]), r0)
many = base_tx + [htx("2026-10-01", n, 2_000_000, role="director") for n in ("Alpha Ann", "Beta Bob", "Gamma Gil")]
r = ms.score_company({"ticker": "OW5", "cik": 21, "events": [], "insiderTx": many}, TODAY, 100_000_000)
o = [x for x in r["reasons"] if x["kind"] == "ownership"]
check("5 % or more is +6, capped", len(o) == 1 and o[0]["pts"] == 6 and r["score"] == 66, o)
fund = base_tx + [htx("2026-10-01", "Big Fund LP", 30_000_000, role="10% owner")]
r = ms.score_company({"ticker": "FND", "cik": 22, "events": [], "insiderTx": fund}, TODAY, 100_000_000)
check("a holder that is only a 10% owner isn't management", not any(x["kind"] == "ownership" for x in r["reasons"]), r["reasons"])
old = base_tx + [htx("2023-01-01", "Gone Away", 5_000_000, role="director")]
check("a holding older than 3 years isn't counted", ms.ownership({"insiderTx": old}, 100_000_000, TODAY) is None)
odd = base_tx + [htx("2026-10-01", "Unit Mixup", 500_000_000, role="director")]
check("over 100 % of the shares is a unit mix-up, never scored", ms.ownership({"insiderTx": odd}, 100_000_000, TODAY) is None)
check("a small holding gets no points", not any(x["kind"] == "ownership" for x in ms.score_company(
    {"ticker": "SML", "cik": 23, "events": [], "insiderTx": base_tx + [htx("2026-10-01", "Small Hold", 50_000, role="CFO")]},
    TODAY, 100_000_000)["reasons"]))
# 13D / 13G: a founder who rarely trades counts when the filer is management on file; an unmatched individual is listed only
def s13(name, shares, event="2026-06-16", typ="IN", cik=None, kind="13G"):
    return {"kind": kind, "event": event, "name": name, "type": typ, "shares": shares, "pct": None, "cik": cik,
            "acc": "0001104659-26-000001"}


fdoc = {"ticker": "FDR", "cik": 30, "events": [], "insiderTx": base_tx,
        "leadership": {"people": {"musk-elon": {"name": "Elon Musk", "roles": [{"title": "CEO", "kind": "officer", "status": "reported"}]}}},
        "s13": [s13("Elon R. Musk", 700_000_000, "2025-09-30"), s13("Elon R. Musk", 717_323_438, "2026-06-16"),
                s13("Heir Rich Person", 300_000_000), s13("The Vanguard Group", 400_000_000, typ="IA")]}
own = ms.ownership(fdoc, 3_952_757_946, TODAY)
check("a founder's 13G counts (the newest)", own and own["holders"][0]["name"] == "Elon R. Musk" and own["holders"][0]["shares"] == 717_323_438
      and own["holders"][0]["src"] == "13G 2026-06-16" and round(own["pct"], 2) == 18.15, own)
check("an unmatched individual is listed, not scored", [x["name"] for x in own["individuals"]] == ["Heir Rich Person"]
      and own["shares"] == 717_323_438, own)
r = ms.score_company(fdoc, TODAY, 3_952_757_946)
check("the founder stake scores +6", [x["pts"] for x in r["reasons"] if x["kind"] == "ownership"] == [6] and r["score"] == 66, r["reasons"])
both = {"ticker": "BTH", "cik": 31, "events": [],
        "insiderTx": base_tx + [htx("2026-10-01", "Dell Michael S", 50_000_000, role="Chairman and CEO", cik=777)],
        "s13": [s13("Michael S. Dell", 280_000_000, "2025-12-31", cik=777, kind="13D")]}
own = ms.ownership(both, 623_532_182, TODAY)
check("the same person in Form 4 and 13D - the larger, not both", own and len(own["holders"]) == 1
      and own["holders"][0]["shares"] == 280_000_000 and own["holders"][0]["src"] == "13D 2025-12-31", own)
import json as _json, tempfile as _tf  # noqa: E401,E402
with _tf.TemporaryDirectory() as td:
    Path(td, "OWN.json").write_text(_json.dumps(d))
    Path(td, "shares.json").write_text(_json.dumps({"tickers": {"OWN": {"s": 100_000_000, "p": "sec"}}}))
    b = ms.build(TODAY, sec_dir=td)
    check("build reads the share count", b["scores"]["OWN"]["score"] == 63 and b["version"] >= 2 and b["build"] >= "z275"   # z285: version 3 (the board)
          and "ownership held" in b["method"], b["scores"]["OWN"])


# z276 - Review's answer to 'is this 5 %+ holder management?'
tdoc = {"ticker": "TSL", "cik": 40, "events": [], "insiderTx": base_tx, "s13": [s13("Elon R. Musk", 717_323_438, "2026-06-16")]}
own = ms.ownership(tdoc, 3_952_757_946, TODAY)
key = own["individuals"][0]["key"]
check("unmatched: asked, not counted", own["pct"] == 0.0 and own["holders"] == [] and own["individuals"][0]["name"] == "Elon R. Musk"
      and key, own)
q = ms.holder_questions({"TSL": ms.score_company(tdoc, TODAY, 3_952_757_946)})
check("the question", [i["id"] for i in q["items"]] == [f"holder:TSL:{key}"] and q["items"][0]["pct"] == 18.147
      and q["_schema"] == "valuatio-holder-questions/v1", q)
r = ms.score_company(tdoc, TODAY, 3_952_757_946, {key: "yes"})
check("a yes counts the stake", [x["pts"] for x in r["reasons"] if x["kind"] == "ownership"] == [6] and r["score"] == 66
      and r["ownership"]["individuals"] == [], r)
check("a yes is not asked again", ms.holder_questions({"TSL": r})["items"] == [])
r = ms.score_company(tdoc, TODAY, 3_952_757_946, {key: "no"})
check("a no never counts and isn't asked again", not any(x["kind"] == "ownership" for x in r["reasons"])
      and ms.holder_questions({"TSL": r})["items"] == [], r)
small = dict(tdoc, s13=[s13("Tiny Holder", 10_000_000, "2026-06-16")])
check("under 1 % is not asked", ms.holder_questions({"SM": ms.score_company(small, TODAY, 3_952_757_946)})["items"] == [])
with _tf.TemporaryDirectory() as td:
    Path(td, "TSL.json").write_text(_json.dumps(tdoc))
    Path(td, "shares.json").write_text(_json.dumps({"tickers": {"TSL": {"s": 3_952_757_946}}}))
    Path(td, "holders").mkdir()
    Path(td, "holders", "decisions.json").write_text(_json.dumps({"decisions": {"TSL": {key: {"answer": "yes"}}}}))
    b = ms.build(TODAY, sec_dir=td)
    check("build reads Review's answers", b["scores"]["TSL"]["score"] == 66 and b["build"] >= "z276", b["scores"]["TSL"])
    n = ms.write_questions(b, Path(td, "holders", "open.json"))
    check("no question once answered", n == 0 and _json.loads(Path(td, "holders", "open.json").read_text())["items"] == [])

# ------------------------------------------------------------------------------------------------------------- z370
# A stake reads the filing's own % where its share count doesn't fit ours - Televisa's 13D counts its A, B, D and L shares
# (79.0 bn), our count its ADSs (523 M): 22.3 %, not 15,099.6 %. Never over 100 %.
def s13p(name, shares, pct, event="2026-06-03", typ="IN", cik=None, kind="13D", acc="0001999371-26-012228", cls="Series A Shares"):
    return dict(s13(name, shares, event, typ, cik, kind), pct=pct, acc=acc, cls=cls)


# z401 (SR-254) - someone who left isn't management: BlackBerry's V. Prem Watsa resigned from the board on 2024-02-15 (8-K
# 5.02) and still files a 13D (4.50 %); Braemar's Ghassemieh sold under a Form 144 that calls the seller a former director
def lead(name, *roles):
    return {"people": {ms._name_key(name): {"name": name, "roles": [dict({"start": None, "end": None}, **r) for r in roles], "events": []}}}


def role(title, status, source="8-K", kind="director", **kw):
    return dict({"title": title, "kind": kind, "status": status, "source": source}, **kw)


bb = {"ticker": "BB", "cik": 1070235, "events": [], "k502Seen": {}, "insiderTx": base_tx + [htx("2026-12-01", "Lynch Lisa", 100_000, role="director")],
      "leadership": lead("V. Prem Watsa", role("Director", "former", end="2024-02-15", acc="0001070235-24-000036")),
      "s13": [s13p("V. PREM WATSA", 26_264_199, 4.5, "2026-05-04")]}
wk = ms._name_key("V. Prem Watsa")
r = ms.score_company(bb, TODAY, 584_022_080)
o = [x for x in r["reasons"] if x["kind"] == "ownership"]
check("a director who left: the stake is shown, not scored", r["score"] == 60 and [x["pts"] for x in o] == [0]
      and "V. Prem Watsa's 4.50% stake (13D 2026-05-04) isn't counted" in o[0]["text"] and "left as Director on 2024-02-15" in o[0]["text"]
      and "000107023524000036" in (o[0]["url"] or ""), o)
check("and nobody is asked about them", ms.holder_questions({"BB": r})["items"] == [], ms.holder_questions({"BB": r})["items"])
own = lambda d, dec=None: ms.ownership(d, 584_022_080, TODAY, dec) or {"pct": None}      # noqa: E731
check("Review's yes wins over the record", own(bb, {wk: "yes"})["pct"] == round(100 * 26_364_199 / 584_022_080, 3), own(bb, {wk: "yes"}))
stays = lambda *roles, **kw: own(dict(bb, leadership=lead("V. Prem Watsa", *roles), **kw))["pct"] > 4      # noqa: E731
check("back on the board since", stays(role("Director", "former", end="2024-02-15"), role("Chair", "current", start="2025-01-10")))
check("leaves on a day still to come (CVX's Pate, 2026-12-31)", stays(role("Director", "former", end="2026-12-31")))
check("a successor alone is no proof", stays(role("CEO", "former", kind="officer", end="2025-02-15", endInferred=True)))
line = lambda s: [{"name": "V. Prem Watsa", "action": "resigned", "titles": ["CEO"], "effective": "2023-02-15", "filed": "2023-02-10", "acc": "A1", "sentence": s}]  # noqa: E731
ceo = role("CEO", "former", kind="officer", end="2023-02-15", acc="A1")
check("a CEO who stays on the board", stays(ceo, k502=line("Mr. Watsa resigned as CEO and will continue to serve as a member of the Board.")))
check("a CEO who leaves altogether", not stays(ceo, k502=line("Mr. Watsa resigned as CEO effective February 15, 2023.")))
check("a Form 4 as director long after: not gone", stays(role("Director", "former", end="2024-02-15"),
                                                        insiderTx=bb["insiderTx"] + [htx("2026-06-01", "Watsa V. Prem", 10, role="director")]))
f144 = lambda *t, **kw: own(dict(bb, leadership=lead("V. Prem Watsa", *[role(x, "reported", "Form 144", asOf="2026-03-04") for x in t]), **kw))      # noqa: E731
check("a Form 144 that says former", f144("Former Director")["pct"] < 1 and f144("Former Director")["left"][0]["how"] == "Form 144", f144("Former Director"))
check("... beside an older office on the same notice", f144("Former Officer & Director", "Director")["pct"] < 1)
o = f144("Stakeholder")
check("a holder's own word is no office (EVC's 'Stakeholder'): asked, not counted", o["pct"] < 1 and [i["key"] for i in o["individuals"]] == [wk] and "left" not in o, o)
check("an office beside a holder's word is", f144("Director, 10% Stockholder")["pct"] > 4 and f144("Officer")["pct"] > 4)
check("_insider_role", [ms._insider_role(x) for x in ("director, 10% owner", "10% owner", "Former CFO", "See Remarks", "Chief Stakeholder Officer", "", None,
                                                    "Retired CEO, Consumer Banking", "Former CFO, director", "Affiliate Of Director")]
      == [True, False, False, True, True, False, False, False, True, False])
aka = lead("Prem Watsa", role("Director", "former", end="2024-02-15"))
aka["people"][ms._name_key("Prem Watsa")]["aka"] = ["Vivian Prem Watsa", "Prem Watsa"]
o = own(dict(bb, leadership=aka, s13=[s13p("WATSA VIVIAN PREM", 26_264_199, 4.5, "2026-05-04")]))
check("under another spelling of the same person too", o["pct"] < 1 and o["left"][0]["name"] == "Watsa Vivian Prem" and not o["individuals"], o)
gone4 = dict(bb, leadership=lead("Lisa Lynch", role("Director", "former", end="2026-11-30")), s13=[])
check("a Form 4 holding of someone who left isn't counted either", ms.ownership(dict(gone4, insiderTx=[htx("2026-11-20", "Lynch Lisa", 9_000_000, role="director")]), 584_022_080, TODAY) is None)


TV = 523_291_118
tv = {"ticker": "TV", "cik": 912892, "events": [], "insiderTx": base_tx, "k502Seen": {},
      "s13": [s13p("Emilio Fernando Azcarraga Jean", 67_417_116_707, 19.8, "2026-04-01"),
              s13p("Emilio Fernando Azcarraga Jean", 79_015_058_897, 22.3), s13p("Eduardo Tricio Haro", 32_928_706_980, 9.4),
              s13p("BlackRock, Inc.", 157_496_332, 5.2, "2026-06-30", typ="HC", kind="13G")]}
r = ms.score_company(tv, TODAY, TV)
q = ms.holder_questions({"TV": r})["items"]
check("TV's stakes are the filings' own", [(i["name"], i["pct"], i["basis"], i["filed"]) for i in q] ==
      [("Emilio Fernando Azcarraga Jean", 22.3, "filing", 22.3), ("Eduardo Tricio Haro", 9.4, "filing", 9.4)], q)
eaj = q[0]["key"]
r = ms.score_company(tv, TODAY, TV, {eaj: "yes"})
o = [x for x in r["reasons"] if x["kind"] == "ownership"]
check("a yes counts the filing's 22.3 % (it was over 100 % and counted for nothing)", [x["pts"] for x in o] == [6]
      and "at least 22.30% of the shares" in o[0]["text"] and "the filing's own for this stake" in o[0]["text"]
      and "79,015,058,897" not in o[0]["text"], o)
check("stake_of: ours where the counts fit", ms.stake_of(10_000_000, 9.9, 100_000_000) == (10.0, "shares"))
check("stake_of: a class's % (LEVI's Class A) isn't the company's", ms.stake_of(42_551_102, 30.2, 383_469_726) == (100 * 42_551_102 / 383_469_726, "shares"))
check("stake_of: over 100 % with no % on the filing isn't known", ms.stake_of(5e9, None, 1e8) == (None, None) and ms.stake_of(5e9, 0, 1e8) == (None, None)
      and ms.stake_of(5e9, 940, 1e8) == (None, None) and ms.stake_of(None, None, 1e8) == (None, None))
check("stake_of: a later count (IEP: 104 % of ours) reads the filing", ms.stake_of(787_059_822, 88.92, 756_961_276) == (88.92, "filing"))
nk = {"ticker": "NK", "cik": 41, "events": [], "insiderTx": base_tx, "s13": [s13("Some Holder", 5_000_000_000)]}
q = ms.holder_questions({"NK": ms.score_company(nk, TODAY, 100_000_000)})["items"]
check("a stake nothing gives is asked as not known, never over 100 %", len(q) == 1 and q[0]["pct"] is None, q)
r = ms.score_company(nk, TODAY, 100_000_000, {q[0]["key"]: "yes"})
check("and a yes to it counts nothing", not any(x["kind"] == "ownership" for x in r["reasons"]) and r["score"] == 60, r["reasons"])
ads = {"ticker": "ADS", "cik": 42, "events": [], "insiderTx": base_tx + [htx("2026-08-01", "Zhang Jun", 16_420_000, role="director, CEO")],
       "s13": [s13p("Fund One", 80_000_000, 13.5, "2026-06-30", typ="IA", kind="13G"), s13p("Fund Two", 48_000_000, 8.1, "2026-09-30", typ="IA", kind="13G")]}
own = ms.ownership(ads, 236_094_000, TODAY)
check("a Form 4 in other units isn't turned into a %", own is None and ms.units_differ(ads, 236_094_000, "2026-08-01"), own)
split = dict(ads, s13=[s13p("Early", 79_822_406, 48.7, "2026-06-11"), s13p("Late", 1_370_000, 14.2, "2026-08-19", typ="IA")],
             insiderTx=base_tx + [htx("2026-09-10", "Swenson Chris", 155_000, role="director")])
own = ms.ownership(split, 8_598_829, TODAY)
check("a reverse split since: a Form 4 beside a filing in today's units counts", own and own["pct"] == round(100 * 155_000 / 8_598_829, 3), own)
jt = {"ticker": "JNT", "cik": 43, "events": [], "insiderTx": base_tx + [htx("2026-10-01", n, 56_000_000, role="director") for n in ("Zegna Paolo", "Zegna Anna")]}
r = ms.score_company(jt, TODAY, 100_000_000)
o = [x for x in r["reasons"] if x["kind"] == "ownership"]
check("stakes that add up to over 100 % are partly the same shares: the largest counts", len(o) == 1 and "at least 56.00%" in o[0]["text"]
      and "only the largest counts" in o[0]["text"], o)
two = {"ticker": "TWO", "cik": 44, "events": [], "insiderTx": base_tx,
       "s13": [s13p("WESLEY MENDONCA BATISTA", 53_000_000, 53.0, "2026-12-01", cik=1), s13p("Wesley Mendonca Batista", 50_000_000, 50.0, "2025-06-30", cik=2)],
       "leadership": {"people": {"x": {"name": "Wesley Mendonca Batista", "roles": [{"title": "Director", "kind": "director", "status": "reported"}]}}}}
own = ms.ownership(two, 100_000_000, TODAY)
check("one name under two filer numbers is one person", own and own["pct"] == 53.0 and len(own["holders"]) == 1, own)
gen = dict(two, s13=[s13p("Ernest C. Garcia, III", 19_000_000, 19.0, cik=1), s13p("ERNEST C. GARCIA II", 3_000_000, 3.0, cik=2)],
           leadership={"people": {"x": {"name": "Ernest Garcia", "roles": [{"title": "CEO", "kind": "officer", "status": "reported"}]}}})
check("a father and a son stay two people", ms.ownership(gen, 100_000_000, TODAY)["pct"] == 22.0)
# what the records hold that helps to answer
hd = dict(tv, leadership={"people": {
    "a": {"name": "Alfonso Angoitia", "roles": [{"title": "Co-CEO", "kind": "officer", "status": "reported", "source": "Form 4", "asOf": "2026-11-23"}]},
    "b": {"name": "Rosa Azcarraga", "roles": [{"title": "Director", "kind": "director", "status": "current", "source": "8-K", "start": "2025-02-01"}]},
    "c": {"name": "Gone Person", "roles": [{"title": "CEO", "kind": "officer", "status": "former", "source": "8-K"}]}}})
with _tf.TemporaryDirectory() as td:
    Path(td, "TV.json").write_text(_json.dumps(hd))
    Path(td, "shares.json").write_text(_json.dumps({"tickers": {"TV": {"s": TV}}}))
    b = ms.build(TODAY, sec_dir=td)
    ms.write_questions(b, Path(td, "holders", "open.json"))
    i0 = _json.loads(Path(td, "holders", "open.json").read_text())["items"][0]
    check("the card's help: who runs it, the surname, the other holders, the filing", i0["officers"] == [["Alfonso Angoitia", "Co-CEO", "Form 4", "2026-11-23"]]
          and i0["same"] == [["Rosa Azcarraga", "Director", "8-K", "2025-02-01"]] and i0["others"] == [["Eduardo Tricio Haro", 9.4, "13D", "2026-06-03"]]
          and i0["cik"] == 912892 and i0["acc"] == "0001999371-26-012228", i0)
    ms.write(b, Path(td, "index.json"), Path(td, "shards"))
    check("the help stays out of the score files", "helps" not in _json.loads(Path(td, "index.json").read_text()))
    dj = Path(td, "decisions.json")
    dj.write_text(_json.dumps({"decisions": {"TV": {"k1": {"answer": "yes", "role": {"title": "CEO", "status": "former"}},
                                                    "k2": {"answer": "yes", "role": {"title": "Chairman", "to": "2026-11"}},
                                                    "k3": {"answer": "yes", "role": {"title": "Chairman", "to": "2026"}},
                                                    "k4": {"answer": "yes", "role": {"title": "Chairman", "from": "1997"}}, "k5": {"answer": "yes"}}}}))
    check("a former role, or one that has ended since, no longer counts", ms.holder_decisions(dj, TODAY) ==
          {"TV": {"k1": "no", "k2": "no", "k3": "yes", "k4": "yes", "k5": "yes"}}, ms.holder_decisions(dj, TODAY))

# ------------------------------------------------------------------------------------------------------------- z277
# The 5.02's pay sentences (sec_more.pay_502 -> doc.k502Pay) and the guarded conduct check, on NVIDIA's real 8-Ks
# (tests/test_sec_more.py: K1111, K1122 and K1207_REAL - the 12-09 5.02(e) as it reads on EDGAR).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sec_more as sm  # noqa: E402
from test_sec_more import K1111, K1122, K1207_REAL  # noqa: E402

A11, A22, A07 = "0001045810-26-000082", "0001045810-26-000090", "0001045810-26-000100"
ev11 = [dict(e, acc=A11, filed="2026-11-12", eventDate="2026-11-11") for e in
        sm.parse_502(sm.html_text(K1111), filed="2026-11-12", acc=A11, event_date="2026-11-11", company="NVIDIA")[0]]
ev22 = [dict(e, acc=A22, filed="2026-11-23", eventDate="2026-11-22") for e in
        sm.parse_502(sm.html_text(K1122), filed="2026-11-23", acc=A22, event_date="2026-11-22", company="NVIDIA")[0]]
pay07 = [dict(p, acc=A07, filed="2026-12-09", eventDate="2026-12-07") for p in sm.pay_502(sm.html_text(K1207_REAL))]
nv = {"ticker": "NVDA", "cik": 1045810, "events": [], "insiderTx": [], "k502Seen": {A11: "2026-11-12", A22: "2026-11-23", A07: "2026-12-09"},
      "k502": ev11 + ev22, "k502Pay": pay07, "k502PaySeen": {A11: "2026-11-12", A22: "2026-11-23", A07: "2026-12-09"}}
r = ms.score_company(nv, TODAY)
by = {}
for x in r["reasons"]:
    by.setdefault(x["kind"], []).append(x)
con = by.get("conduct") or []
check("z277 NVDA: the 5.02(e)'s conduct is scored", len(con) == 1 and con[0]["pts"] == -20 and con[0]["date"] == "2026-12-07"
      and "due to his violations of the Company’s Code of Conduct" in con[0]["text"]
      and con[0]["url"].endswith("/000104581026000100/0001045810-26-000100-index.htm"), con)
acc_ = by.get("accountability") or []
check("z277 NVDA: accountability - the board cut his pay", len(acc_) == 1 and acc_[0]["pts"] == 3
      and acc_[0]["text"].startswith("the board cut the officer's pay after the conduct / restatement on file")
      and "reduce his annual base salary to $1" in acc_[0]["text"], acc_)
pay = by.get("pay") or []
check("z277 NVDA: retention money after the CEO's departure", [x["pts"] for x in pay if x["pts"]] == [-3]
      and any(x["text"].startswith("retention money within 180 days of Jen-Hsun Huang's departure") for x in pay), pay)
check("z277 NVDA: the forfeiture is shown beside the conduct, 0 points",
      any(x["pts"] == 0 and "Mr. Huang forfeited all equity awards" in x["text"] for x in pay), pay)
check("z277 NVDA: the score", r["score"] == 60 - 8 - 6 - 3 - 20 + 3 - 3 and r["label"] == "poor", (r["score"], r["reasons"]))
# without k502Pay (before z277) the same record never saw the conduct, the pay cut or the retention money
r0 = ms.score_company(dict(nv, k502Pay=[], k502PaySeen={}), TODAY)
check("z277 NVDA: before - turnover only", r0["score"] == 60 - 8 - 6 - 3 and not any(x["kind"] in ("conduct", "accountability", "pay") for x in r0["reasons"]), r0)


def rec(**kw):
    base = {"ticker": "PAY", "cik": 77, "events": [], "insiderTx": [], "k502Seen": {}, "k502": [], "k502PaySeen": {"x": "2026-01-01"}}
    base.update(kw)
    return base


def pp(kind, sentence, day="2026-10-01", acc="0000000077-26-000005"):
    return {"kind": kind, "sentence": sentence, "acc": acc, "filed": day, "eventDate": day}


CLAW = "On October 1, 2026, the Committee determined to seek recovery of $2.4 million of incentive compensation paid to Mr. Smith."
r = ms.score_company(rec(k502Pay=[pp("clawback", CLAW)]), TODAY)
check("z277 a clawback alone is shown, not scored", r["score"] == 60 and [x["pts"] for x in r["reasons"]] == [0]
      and "shown, not scored" in r["reasons"][0]["text"], r["reasons"])
r = ms.score_company(rec(k502Pay=[pp("clawback", CLAW)], events=[{"date": "2026-08-01", "items": ["4.02"], "acc": "0000000077-26-000003"}]), TODAY)
check("z277 a clawback after a restatement: accountability +3", r["score"] == 60 - 20 + 3
      and any(x["kind"] == "accountability" and x["text"].startswith("pay clawed back after") for x in r["reasons"]), r["reasons"])
r = ms.score_company(rec(k502Pay=[pp("clawback", CLAW, day="2026-07-01")], events=[{"date": "2026-08-01", "items": ["4.02"], "acc": "0000000077-26-000003"}]), TODAY)
check("z277 a clawback 31+ days before the restatement is not its consequence", r["score"] == 60 - 20
      and not any(x["kind"] == "accountability" for x in r["reasons"]), r["reasons"])
ceo = {"name": "Ann Lee", "action": "resigned", "titles": ["CEO"], "effective": "2026-09-01", "filed": "2026-09-02",
       "acc": "0000000077-26-000001", "sentence": "Ms. Lee resigned as Chief Executive Officer."}
succ = {"name": "Bo Ray", "action": "appointed", "titles": ["CEO"], "effective": "2026-09-01", "filed": "2026-09-02",
        "acc": "0000000077-26-000001", "sentence": "Mr. Ray was appointed Chief Executive Officer."}
WAIVE = "The Committee determined that recovery of the erroneously awarded compensation from Ms. Lee would be impracticable."
RET = "The Committee approved a special one-time retention award of 50,000 RSUs to Mr. Kim."
r = ms.score_company(rec(k502=[ceo, succ], k502Pay=[pp("clawback_waived", WAIVE, acc="0000000077-26-000006"), pp("retention", RET)]), TODAY)
pts = sorted(x["pts"] for x in r["reasons"] if x["kind"] == "pay")
check("z277 a recovery not made -4 and retention money -3, pay capped at -6", pts == [-4, -2] and r["score"] == 60 - 8 - 6, r["reasons"])
r = ms.score_company(rec(k502=[ceo, succ], k502Pay=[pp("retention", RET, day="2027-04-01")]), date(2027, 4, 2))
check("z277 retention money 180+ days after the departure is not turmoil pay", not any(x["kind"] == "pay" for x in r["reasons"]), r["reasons"])
FW = "The Board waived the forfeiture of Mr. Smith's unvested equity awards."
r = ms.score_company(rec(k502Pay=[pp("forfeit_waived", FW)]), TODAY)
check("z277 a waived forfeiture with nothing adverse on file is not scored", r["score"] == 60 and not r["reasons"], r["reasons"])
cause = dict(ceo, action="terminated", sentence="The Board terminated Ms. Lee's employment for cause.", acc="0000000077-26-000004")
r = ms.score_company(rec(k502=[cause, succ], k502Pay=[pp("forfeit_waived", FW)]), TODAY)
check("z277 a forfeiture waived after conduct -4", any(x["pts"] == -4 and x["text"].startswith("a forfeiture waived after") for x in r["reasons"]), r["reasons"])
neg = dict(ceo, sentence="Ms. Lee's resignation was not the result of any disagreement with the Company or any violation of its policies.")
r = ms.score_company(rec(k502=[neg, succ]), TODAY)
check("z277 a negated conduct word is not conduct", not any(x["kind"] == "conduct" for x in r["reasons"]), r["reasons"])
r = ms.score_company(rec(k502=[cause, succ], k502Pay=[pp("conduct", "The Board terminated Ms. Lee's employment for cause.", acc=cause["acc"])]), TODAY)
check("z277 conduct counted once per filing", sum(1 for x in r["reasons"] if x["kind"] == "conduct") == 1, r["reasons"])
tko = [{"date": "2026-11-02", "items": ["2.01", "3.01", "3.03", "5.01", "5.02"], "acc": "0000000077-26-000009", "doc": "t.htm"}]
r = ms.score_company(rec(events=tko), TODAY)
check("z277 3.01 with 2.01 / 5.01 is a takeover, shown, not scored", r["score"] == 60 and [x["kind"] for x in r["reasons"]] == ["listing"]
      and r["reasons"][0]["pts"] == 0, r["reasons"])
r = ms.score_company(rec(events=tko + [{"date": "2026-10-02", "items": ["3.01"], "listing": {"kind": "missed"}, "acc": "0000000077-26-000008"}]), TODAY)
check("z277 a 3.01 alone still counts", r["score"] == 60 - 6, r["reasons"])
# z348: Hilton, GM, Kraft Heinz and Energy Transfer changed exchange and lost 6 points for 'a failure to meet a listing rule'
r = ms.score_company(rec(events=[{"date": "2026-10-20", "items": ["3.01", "7.01"], "listing": {"kind": "moves", "to": "Nasdaq Global Select Market"}, "acc": "0000000077-26-000007"}]), TODAY)
check("z348 a listing that moves is not charged", r["score"] == 60 and r["reasons"][0]["text"] == "8-K 3.01: the company moves its listing to Nasdaq Global Select Market - its own choice - not scored", r["reasons"])
r = ms.score_company(rec(events=[{"date": "2026-10-20", "items": ["3.01"], "acc": "0000000077-26-000007"}]), TODAY)
check("z348 a listing notice nobody read is not charged", r["score"] == 60 and "wasn't read" in r["reasons"][0]["text"], r["reasons"])
# a record not re-read for pay yet: its unrecognised 5.02s' excerpts are read the same way (z228's rule read any pay word)
achr = {"acc": "0001628280-25-036072", "filed": "2025-07-21", "eventDate": "2025-07-21",
        "excerpt": "Item 5.02 Departure of Directors or Principal Officers; Election of Directors; Appointment of Principal Officers. "
                   "Appointment of Chief Legal & Strategy Officer. Ms. Doe will receive an annual base salary of $500,000 and an equity grant."}
old_ceo = dict(ceo, effective="2025-06-01", filed="2025-06-02")
r = ms.score_company(rec(k502=[old_ceo, dict(succ, effective="2025-06-01")], k502PaySeen={}, k502Review=[achr]), date(2025, 12, 1))
check("z277 a new officer's pay package is not retention money (ACHR 2025-07-21)", not any(x["kind"] == "pay" for x in r["reasons"]), r["reasons"])
ret_rev = dict(achr, acc="0000000077-25-000002", excerpt="Item 5.02(e). On July 21, 2025, the Committee approved retention awards of RSUs to Mr. Kim and Ms. Cho.")
r = ms.score_company(rec(k502=[old_ceo, dict(succ, effective="2025-06-01")], k502PaySeen={}, k502Review=[ret_rev]), date(2025, 12, 1))
check("z277 a review excerpt's retention money counts", [x["pts"] for x in r["reasons"] if x["kind"] == "pay"] == [-3], r["reasons"])
r = ms.score_company(rec(k502=[old_ceo, dict(succ, effective="2025-06-01")], k502PaySeen={ret_rev["acc"]: "2025-07-21"}, k502Review=[ret_rev]),
                     date(2025, 12, 1))
check("z277 ... but not twice once the filing is re-read", not any(x["kind"] == "pay" for x in r["reasons"]), r["reasons"])

# z280: a sentence kept by z277's first reader is checked again before it is scored (SNOW 2026-07-15 was a term)
SNOW_TERM = ("In the event (i) it is determined by the Board that, either during a performance period or during the three (3) year period "
             "immediately preceding such performance period, Mr. Ramaswamy has engaged in Misconduct (as defined pursuant to the terms of the CEO Performance Award)")
r = ms.score_company(rec(k502Pay=[pp("conduct", SNOW_TERM)]), TODAY)
check("z280 a term kept as conduct by z277's reader is not scored", r["score"] == 60 and not any(x["kind"] == "conduct" for x in r["reasons"]), r["reasons"])
r = ms.score_company(rec(k502Pay=[dict(pp("conduct", "On May 3, 2026, the Board terminated Mr. Smith's employment for cause."), v=sm.PAY_V)]), TODAY)
check("z280 conduct read by this reader is scored", r["score"] == 40, r["reasons"])
JT = ("Mr. Tucker will also receive a one-time grant consisting of restricted stock units (“RSUs”) equal to an LTI value of $500,000.")
r = ms.score_company(rec(k502=[ceo, succ], k502Pay=[pp("retention", JT)]), TODAY)
check("z280 a new officer's one-time grant is not retention money (JACK 2025-02-20)", not any(x["kind"] == "pay" for x in r["reasons"]), r["reasons"])


# z285: the board (the newest DEF 14A) - capped -6; a controlled company -3 (its share shown, not scored again); under
# half independent -4, under two thirds -2; the CEO also Chair with no lead independent director -2; the rest shown at 0
def board(**kw):
    b = {"ver": sm.PROXY_VER, "chars": 90000, "independent": None, "controlled": None, "controlledText": None, "chair": None, "chairText": None,
         "lead": None, "leadText": None, "read": True}
    b.update(kw)
    return {"acc": "0000000077-26-000020", "filed": "2026-04-20", "doc": "def14a.htm", "ver": sm.PROXY_VER, "board": b}   # z292: today's reader


def ind(n, of, how="count", text="Our board is comprised of seven directors of which four are independent."):
    return {"n": n, "of": of, "share": round(n / of, 3), "how": how, "text": text}


def bpts(r):
    return sorted(x["pts"] for x in r["reasons"] if x["kind"] == "board")


r = ms.score_company(rec(proxy=board(independent=ind(4, 7), chair="combined", chairText="The Chief Executive Officer, Ilya Rachman, "
                                     "also serves as Chairman of the Board.", lead="no", leadText="We therefore believe that the creation "
                                     "of a lead independent director position is not necessary at this time.")), TODAY)
check("z285 4 of 7 independent -2, CEO also Chair with no lead independent director -2", bpts(r) == [-2, -2] and r["score"] == 56
      and r["window"]["proxy"]["acc"] == "0000000077-26-000020"
      and all(x["url"].endswith("/000000007726000020/def14a.htm") for x in r["reasons"] if x["kind"] == "board"), r["reasons"])
r = ms.score_company(rec(proxy=board(independent=ind(3, 7), controlled=True, controlledText="Therefore, the Company is a controlled company "
                                     "under the Nasdaq listing rules.", chair="combined", chairText="x", lead="yes", leadText="y")), TODAY)
check("z285 a controlled company -3; its 3 of 7 shown, not scored again; combined with a lead independent director 0",
      bpts(r) == [-3, 0, 0] and r["score"] == 57 and any("not scored again" in x["text"] for x in r["reasons"]), r["reasons"])
r = ms.score_company(rec(proxy=board(independent=ind(3, 7), chair="executive", chairText="our Executive Chairman")), TODAY)
check("z285 under half -4, an executive Chair and no lead director -2", bpts(r) == [-4, -2] and r["score"] == 54, r["reasons"])
r = ms.score_company(rec(proxy=board(independent=ind(2, 7), controlled=True, controlledText="c", chair="combined", chairText="x")), TODAY)
check("z285 the cap: a controlled company and no independent leader -5 (within -6)", bpts(r) == [-3, -2, 0] and r["score"] == 55, r["reasons"])
r = ms.score_company(rec(proxy=board(independent={"n": 9, "of": 10, "share": 0.9, "allBut": 1, "how": "allbut", "text": "t"},
                                     chair="independent", chairText="Dr. Peter Hirth serves as our independent Chairman.")), TODAY)
check("z285 9 of 10 and an independent Chair: shown, 0", bpts(r) == [0, 0] and r["score"] == 60, r["reasons"])
r = ms.score_company(rec(proxy=board(independent={"n": None, "of": None, "share": None, "allBut": 1, "how": "allbut", "text": "t"})), TODAY)
check("z285 all but one, the size not stated: shown, 0", bpts(r) == [0] and r["score"] == 60
      and "not scored" not in [x for x in r["reasons"] if x["kind"] == "board"][0]["text"], r["reasons"])
r = ms.score_company(rec(proxy=board(independent=ind(4, 7), chair="combined", chairText="x", chars=5000)), TODAY)
check("z285 a short text never scores a missing lead director", bpts(r) == [-2, 0], r["reasons"])
r = ms.score_company(rec(proxy=board(read=False)), TODAY)
check("z285 wording not recognised: shown as not read, 0", bpts(r) == [0] and "wasn't recognised" in r["reasons"][0]["text"]
      and r["score"] == 60, r["reasons"])
old = board(independent=ind(3, 7), controlled=True, controlledText="c")
old["filed"] = "2025-05-01"
r = ms.score_company(rec(proxy=old), TODAY)
check("z285 a proxy older than ~18 months isn't read into the score", bpts(r) == [] and r["score"] == 60 and r["window"]["proxy"] is None, r)
r = ms.score_company(rec(proxy={"acc": "0000000077-26-000020", "filed": "2026-04-20", "doc": "d.htm", "ver": 1, "err": "OSError"}), TODAY)
check("z285 an unreadable proxy: in the window, not scored", bpts(r) == [] and r["window"]["proxy"]["err"] == "OSError", r)
# end to end on a real proxy (Immix 2022's text, tests/fixtures/def14a): 4 of 7, the CEO also Chair, no lead director
import gzip as _gz  # noqa: E402
with _gz.open(next((Path(__file__).resolve().parent / "fixtures" / "def14a").glob("immix-2022_*.txt.gz")), "rt", encoding="utf-8") as _f:
    _bd = sm.proxy_board(_f.read(), company="IMMIX")
r = ms.score_company(rec(proxy={"acc": "0001493152-22-010781", "filed": "2026-04-20", "doc": "formdef14a.htm", "ver": sm.PROXY_VER, "board": _bd}), TODAY)
check("z285 Immix's real proxy: -2 and -2", bpts(r) == [-2, -2] and r["score"] == 56
      and any("4 of 7 directors independent - under two thirds" in x["text"] for x in r["reasons"]), r["reasons"])

# z292 (live check #938): a proxy read by z285's reader (ver 1) keeps only its controlled-company finding until read again
o = board(independent=ind(1, 4, text="… because all but one of our directors are independent …"), chair="executive", chairText="our Executive Chairman")
o["ver"] = o["board"]["ver"] = 1
r = ms.score_company(rec(proxy=o), TODAY)
check("z292 an older reader's count / Chair aren't scored (BLNK's 'all but one' read as 1 of 4)", bpts(r) == [0] and r["score"] == 60
      and "read again by the z292 board reader" in [x for x in r["reasons"] if x["kind"] == "board"][0]["text"], r["reasons"])
o = board(independent=ind(4, 7), controlled=True, controlledText="Controlled Company Status The Founder Member currently controls more than 50% of "
          "our combined voting power", chair="executive", chairText="From November 2013 until July 2017, Mr. Viola served as our Executive Chairman")
o["ver"] = o["board"]["ver"] = 1
r = ms.score_company(rec(proxy=o), TODAY)
check("z292 ... its controlled-company finding stands (VIRT -3, not -5)", bpts(r) == [-3, 0] and r["score"] == 57
      and "the controlled-company finding above stands" in r["reasons"][-1]["text"], r["reasons"])
CPRI_DEF = ("The Reddien Employment Agreement defines \u201cCause\u201d as the occurrence of any of the following events: (i) Mr. Reddien\u2019s "
            "gross negligence, willful misconduct or dishonesty in performing his duties under the Reddien Employment Agreement; (ii) Mr.")
r = ms.score_company(rec(k502Pay=[dict(pp("conduct", CPRI_DEF), v=2)]), TODAY)
check("z292 an agreement's definition of 'Cause' is not conduct (CPRI 2026-02-24, -20)", r["score"] == 60
      and not any(x["kind"] == "conduct" for x in r["reasons"]), r["reasons"])

print(f"{ok} passed")
