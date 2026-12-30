# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_people_review.py
#  z265 - one person under two spellings: the question (sec_more.same_person_questions), the open file
#  (fetch_sec.write_asks), Review's answer from XTRAPP (people_review.py) and the merge (fetch_sec.rebuild_leadership).
#  Offline, < 1 s. sec.yml runs it before people_review.py; a failure leaves the answers unrecorded that run.
# ============================================================
import io
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_sec as fs  # noqa: E402
import management_score as ms  # noqa: E402
import people_review as pr  # noqa: E402
import review_state as rs  # noqa: E402
import sec_more as sm  # noqa: E402

TODAY = date(2026, 12, 23)


def dgx():
    """12-22: DGX listed its CEO twice - 'J. E. Davis' (Form 4 'DAVIS J E') and 'James E. Davis' (the 10-Q's plan table)."""
    return {"ticker": "DGX", "leadershipV": 2, "k502": [], "form144": [],
            "f4People": {"davis": {"name": "DAVIS J E", "role": "director, Chairman, President and CEO", "last": "2026-11-20"},
                         "doherty": {"name": "Doherty Catherine T.", "role": "EVP", "last": "2026-11-02"}},
            "periodic": {"plans": [{"name": "James E. Davis", "key": "davis-james", "action": "adopted", "adopted": "2026-08-14",
                                    "title": "Chairman, Chief Executive Officer and President"},
                                   {"name": "Cathy Doherty", "key": "cathy-doherty", "action": "adopted", "adopted": "2026-08-20",
                                    "title": "Executive Vice President"}]}}


def ceos(doc):
    return sorted(p["name"] for p in doc["leadership"]["people"].values()
                  for r in p["roles"] if r["title"] == "CEO" and r.get("status") != "former")


def test_the_hint():
    h = sm.same_person_hint
    assert h("J. E. Davis", "James E. Davis") == "an initial"
    assert h("Vlad Tenev", "Vladimir Tenev") == "a nickname" and h("Jim Kessler", "James Francis Kessler") == "a nickname"
    assert h("Ms. Girshick", "Birgit Girshick") == "one is written with the last name only"
    assert h("David Taylor Lauber", "Taylor Lauber") == "one goes by a middle name"
    assert h("Chi Tsang", "Chi Keung Tsang") == "the same first name"
    assert h("Robert E. Moritz, Jr.", "Robert Edward Jr. Moritz") == "the same first name"
    # not asked: father and son, two first names, a middle name that differs, a trust, two last names
    assert h("William Dillard II", "William Dillard III") is None and h("Daniel Taylor", "Peter Taylor") is None
    assert h("J Christopher Donahue", "John F Donahue") is None
    assert h("BTR 2020 GST Trust f/b/o Clara R. Williams", "Clara R Williams") is None and h("Ann Drew", "Ann Smith") is None


def test_asked_then_merged_or_kept_apart():
    doc = dgx()
    assert fs.rebuild_leadership(doc, TODAY, {"names": ["QUEST DIAGNOSTICS INC", "DGX"]}) is True
    assert ceos(doc) == ["J. E. Davis", "James E. Davis"]                     # the 12-22 picture
    ask = doc["leadership"]["ask"]
    ids = sorted(q["id"] for q in ask)
    assert ids == ["catherine-doherty+cathy-doherty", "davis+davis-james"], ids
    q = next(q for q in ask if q["id"] == "davis+davis-james")
    assert q["why"] == "an initial" and q["both"] == ["CEO", "Chair", "President"] and q["a"]["name"] and q["b"]["name"]
    with tempfile.TemporaryDirectory() as td:
        op = Path(td) / "open.json"
        assert fs.write_asks({"DGX": doc}, op, now="2026-12-23T12:00:00Z") == 2
        items = json.loads(op.read_text())["items"]
        assert items[1]["id"] == "person:DGX:davis+davis-james" and items[1]["ticker"] == "DGX"
        stamp = op.stat().st_mtime_ns
        assert fs.write_asks({"DGX": doc}, op, now="2026-12-24T12:00:00Z") == 2 and op.stat().st_mtime_ns == stamp   # unchanged: not rewritten
        # Review: 'Same person' for Davis, 'Different people' for the Dohertys (as the hub writes them into XTRAPP)
        resolved = {"person:DGX:davis+davis-james": "2026-12-23T12:05:00Z", "person:DGX:davis+davis-james#same": "2026-12-23T12:05:00Z",
                    "person:DGX:catherine-doherty+cathy-doherty": "2026-12-23T12:06:00Z",
                    "person:DGX:catherine-doherty+cathy-doherty#different": "2026-12-23T12:06:00Z",
                    "wrap:privacy.public:2026-12-22": "2026-12-23T12:07:00Z"}
        dec, n = pr.record({}, resolved, items, now="2026-12-23T12:10:00Z")
        assert n == 2 and dec["decisions"]["DGX"]["davis+davis-james"]["answer"] == "same"
        assert dec["decisions"]["DGX"]["davis+davis-james"]["names"] == ["J. E. Davis", "James E. Davis"]
        dz = fs.decided_for(dec, "DGX")
        assert dz == {"same": [["davis", "davis-james"]], "apart": [["catherine-doherty", "cathy-doherty"]]}      # asked with "v": 2 - not again
        assert fs.rebuild_leadership(doc, TODAY, {"names": ["QUEST DIAGNOSTICS INC", "DGX"]}, dz) is True
        assert ceos(doc) == ["James E. Davis"], ceos(doc)
        p = doc["leadership"]["people"]["davis-james"]
        assert p["aka"] == ["J. E. Davis"] and {r["title"] for r in p["roles"]} >= {"CEO", "President", "Director"}
        assert "davis" not in doc["leadership"]["people"] and "ask" not in doc["leadership"]
        assert {"cathy-doherty", "catherine-doherty"} <= set(doc["leadership"]["people"])          # kept apart
        assert json.loads(doc["peopleDecided"]) == dz
        assert fs.rebuild_leadership(doc, TODAY, {"names": ["QUEST DIAGNOSTICS INC", "DGX"]}, dz) is False   # nothing new


def test_record_keeps_a_decision():
    dec, n = pr.record({}, {"person:HOOD:tenev-vlad+tenev-vladimir": "2026-12-23T12:00:00Z"}, now="t1")
    assert n == 1 and dec["decisions"]["HOOD"]["tenev-vlad+tenev-vladimir"]["answer"] == "dismissed"   # marked reviewed, no answer
    dec, n = pr.record(dec, {"person:HOOD:tenev-vladimir+tenev-vlad#same": "2026-12-23T13:00:00Z"}, now="t2")
    assert n == 1 and dec["decisions"]["HOOD"]["tenev-vlad+tenev-vladimir"]["answer"] == "same"         # an answer replaces it
    dec2, n = pr.record(dec, {"person:HOOD:tenev-vlad+tenev-vladimir#different": "2026-12-22T13:00:00Z"}, now="t3")
    assert n == 0 and dec2 == dec and pr.record(dec, {}, now="t3") == (dec, 0)                        # an answer stays: an older one, or none at all, changes nothing
    dec2, n = pr.record(dec, {"person:HOOD:tenev-vlad+tenev-vladimir#different": "2026-12-24T13:00:00Z"}, now="t3")
    assert n == 1 and dec2["decisions"]["HOOD"]["tenev-vlad+tenev-vladimir"]["answer"] == "different"  # z385: changed in Review since
    assert dec2["earlier"] == [{"ticker": "HOOD", "key": "tenev-vlad+tenev-vladimir", "answer": "same", "answeredAt": "2026-12-23T13:00:00Z",
                                "until": "2026-12-24T13:00:00Z", "why": "changed"}]
    assert pr.answers({"person:BRK-B:abel-greg+abel-gregory#same": "x", "person:bad id": "x", "fin:AAPL:eps": "x"}) == \
        {("BRK-B", "abel-greg+abel-gregory"): {"answer": "same", "at": "x"}}


def xt_after(*steps):
    """What the app leaves in XTRAPP after these steps (id, answer or 'undo', time): reviewResolved as an older device may still
    hold it, with every key ever written, and the history with a record for each step."""
    res, hist = {}, []
    for i, a, at in steps:
        if a != "undo":
            res.update({i: at, f"{i}#{a}": at})
        hist.append({"id": i, "a": a, "at": at})
    return {"reviewResolved": res, "reviewHistory": hist}


def test_z385_what_stands():
    a, b, c = (f"2026-12-30T{h}:00:00.000Z" for h in (19, 20, 21))
    p = "person:DGX:davis+davis-james"
    assert rs.live(xt_after((p, "same", a))) == {p: a, p + "#same": a}
    assert rs.live(xt_after((p, "same", a), (p, "undo", b))) == {}                                    # put back: as if never answered
    assert rs.live(xt_after((p, "same", a), (p, "undo", b), (p, "different", c))) == {p: c, p + "#different": c}
    assert rs.live(xt_after((p, "same", a), (p, "different", b))) == {p: b, p + "#different": b}      # the later of two
    old = dict(xt_after((p, "same", a), (p, "different", b)), reviewResolved={p: a, p + "#same": a})    # an old page saved over the later answer
    assert rs.live(old) == {p: b, p + "#different": b} and rs.live(dict(old, reviewResolved={})) == {p: b, p + "#different": b}
    # one press put back in one record; other kinds of card; what can't be read changes nothing
    xt = {"reviewResolved": {"fin:T:missing:1": a, "fin:T:missing:2": a, "wrap:x:2026-12-30": c},
          "reviewHistory": [{"id": "undo:fin:T:missing:1", "a": "undo", "at": b, "items": [{"id": "fin:T:missing:1", "of": a}, {"id": "wrap:x:2026-12-30", "of": a}]}, None, {"a": "undo"}, "x"]}
    assert rs.live(xt) == {"fin:T:missing:2": a, "wrap:x:2026-12-30": c}
    assert rs.live(None) == rs.live({}) == rs.live({"reviewResolved": [1]}) == {} and rs.live({"reviewResolved": {"k": a}, "reviewHistory": "x"}) == {"k": a}


def run_main(xt, td):
    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    f = [Path(td) / n for n in ("dec.json", "ask.json", "hdec.json", "hask.json")]
    pr.main(opener=lambda req, timeout=0: R(json.dumps(xt).encode()), decided_file=f[0], ask_file=f[1], hold_decided=f[2], hold_ask=f[3])
    return json.loads(f[0].read_text()) if f[0].exists() else {}, json.loads(f[2].read_text())


def test_z385_same_person_by_mistake_is_split_again_and_asked_again():
    ent, p = {"names": ["QUEST DIAGNOSTICS INC", "DGX"]}, "person:DGX:davis+davis-james"
    a, b, c = (f"2026-12-30T{h}:00:00.000Z" for h in (19, 23, 25 - 2))
    doc = dgx()
    fs.rebuild_leadership(doc, TODAY, ent)
    with tempfile.TemporaryDirectory() as td:
        dec, _ = run_main(xt_after((p, "same", a)), td)
        dz = fs.decided_for(dec, "DGX2", ["DGX", "DGX2"])                       # the company's other ticker follows too
        assert fs.rebuild_leadership(doc, TODAY, ent, dz) is True and ceos(doc) == ["James E. Davis"]
        # taken back after the run recorded it: the next run lets it go, whatever an older device still holds
        dec, _ = run_main(xt_after((p, "same", a), (p, "undo", b)), td)
        assert dec["decisions"] == {} and [(x["answer"], x["why"], x["until"]) for x in dec["earlier"]] == [("same", "put back", b)]
        dz = fs.decided_for(dec, "DGX2", ["DGX", "DGX2"])
        assert dz is None and doc.get("peopleDecided", "") != fs.decided_sig(dz)          # so fetch_sec.py builds this one again
        assert fs.rebuild_leadership(doc, TODAY, ent, dz) is True and ceos(doc) == ["J. E. Davis", "James E. Davis"] and "peopleDecided" not in doc
        assert "davis+davis-james" in [q["id"] for q in doc["leadership"]["ask"]]
        assert fs.write_asks({"DGX": doc}, Path(td) / "o.json", now="t") == 2             # asked again
        again, _ = run_main(xt_after((p, "same", a), (p, "undo", b)), td)
        assert again == dec                                                               # and nothing moves on the run after
        dec, _ = run_main(xt_after((p, "same", a), (p, "undo", b), (p, "different", "2026-12-31T01:00:00.000Z")), td)
        assert dec["decisions"]["DGX"]["davis+davis-james"]["answer"] == "different" and len(dec["earlier"]) == 1


def test_z385_a_holder_taken_back_or_changed():
    h, a, b, c = "holder:TV:azcarraga-emilio", "2026-12-30T19:00:00.000Z", "2026-12-30T20:00:00.000Z", "2026-12-30T21:00:00.000Z"
    role = lambda t, **k: dict({"role": t, "status": "current"}, **k)          # noqa: E731
    with tempfile.TemporaryDirectory() as td:
        xt = xt_after((h, "yes", a))
        xt["reviewHistory"][0]["more"] = role("Chairman")
        _, hd = run_main(xt, td)
        assert ms.holder_decisions(Path(td) / "hdec.json") == {"TV": {"azcarraga-emilio": "yes"}} and hd["decisions"]["TV"]["azcarraga-emilio"]["role"]["title"] == "Chairman"
        xt2 = xt_after((h, "yes", a), (h, "undo", b))                            # put back: the stake isn't counted, and the role isn't public any more
        _, hd = run_main(xt2, td)
        assert ms.holder_decisions(Path(td) / "hdec.json") == {} and "Chairman" not in json.dumps(hd)
        xt3 = xt_after((h, "yes", a), (h, "undo", b), (h, "yes", c))
        xt3["reviewHistory"][2]["more"] = role("CEO")
        _, hd = run_main(xt3, td)
        assert hd["decisions"]["TV"]["azcarraga-emilio"]["role"]["title"] == "CEO"
        xt4 = xt_after((h, "yes", a), (h, "undo", b), (h, "yes", c), (h, "no", "2026-12-30T22:00:00.000Z"))    # 'Change answer', no undo between
        _, hd = run_main(xt4, td)
        row = hd["decisions"]["TV"]["azcarraga-emilio"]
        assert row["answer"] == "no" and "role" not in row and [x["why"] for x in hd["earlier"]] == ["put back", "changed"]
    # the same answer with another role, given later
    d1, _ = pr.record_holders({}, {h + "#yes": a}, history=[{"id": h, "a": "yes", "at": a, "more": role("Chairman")}])
    d2, n = pr.record_holders(d1, {h + "#yes": b}, history=[{"id": h, "a": "yes", "at": b, "more": role("CEO")}])
    assert n == 1 and d2["decisions"]["TV"]["azcarraga-emilio"]["role"]["title"] == "CEO"
    assert pr.record_holders(d2, {h + "#yes": b}, history=[{"id": h, "a": "yes", "at": b, "more": role("CEO")}])[1] == 0


def test_z276_holder_answers_recorded():
    """What role does this 5 %+ holder have? Yes / no / no answer (dismissed); a later answer replaces a dismissal; the
    same-person answers are untouched."""
    xt = {"reviewResolved": {"holder:TSLA:elon-musk#yes": "2026-12-23T19:30:00Z", "holder:TSLA:elon-musk": "2026-12-23T19:30:00Z",
                             "holder:DELL:dell-michael": "2026-12-23T19:31:00Z", "holder:XYZ:some-one#no": "2026-12-23T19:32:00Z",
                             "holder:bad:Key#yes": "x"}}

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout=None):
        return R(json.dumps(xt).encode())
    with tempfile.TemporaryDirectory() as td:
        df, af = Path(td) / "decisions.json", Path(td) / "open.json"
        hd, ha = Path(td) / "h" / "decisions.json", Path(td) / "h" / "open.json"
        ha.parent.mkdir()
        ha.write_text(json.dumps({"items": [{"id": "holder:TSLA:elon-musk", "name": "Elon R. Musk"}]}))
        assert pr.main(opener, df, af, hd, ha) == 0
        d = json.loads(hd.read_text())["decisions"]
        assert d["TSLA"]["elon-musk"]["answer"] == "yes" and d["TSLA"]["elon-musk"]["name"] == "Elon R. Musk", d
        assert d["DELL"]["dell-michael"]["answer"] == "dismissed" and d["XYZ"]["some-one"]["answer"] == "no"
        assert "bad" not in d and not df.exists(), "no same-person answers - that file not written"
        xt["reviewResolved"]["holder:DELL:dell-michael#yes"] = "2026-12-23T20:00:00Z"
        assert pr.main(opener, df, af, hd, ha) == 0
        assert json.loads(hd.read_text())["decisions"]["DELL"]["dell-michael"]["answer"] == "yes"


def test_z370_a_role_goes_with_the_answer():
    """Emilio Azcarraga Jean at TV: the role, the dates and the source he gives go into the public file, his note doesn't."""
    tv, h = "holder:TV:azcarraga-emilio-fernando-jean", "2026-12-30T20:00:00Z"
    more = {"role": "Chairman", "status": "current", "from": "1997", "source": "https://www.forbes.com/profile/x/?sh=abc#top",
            "note": "took a leave in 2024, PRIVATE"}
    hist = [{"id": tv, "at": "2026-12-01T00:00:00Z", "a": "no", "more": {"role": "Founder"}}, {"id": tv, "at": h, "k": "holder", "a": "yes", "more": more},
            {"id": "holder:DELL:dell-michael", "at": h, "a": "no", "more": {"role": "CEO", "status": "former", "to": "2004-07"}},
            {"id": "person:TV:a+b", "at": h, "a": "same"}, "junk", {"id": 5}]
    res = {tv + "#yes": h, tv: h, "holder:DELL:dell-michael#no": h, "holder:XYZ:some-one#yes": h}
    dec, n = pr.record_holders({}, res, [], now="N", history=hist)
    d = dec["decisions"]
    assert n == 3 and d["TV"]["azcarraga-emilio-fernando-jean"] == {"answer": "yes", "answeredAt": h, "recordedAt": "N", "role": {
        "title": "Chairman", "status": "current", "from": "1997", "source": "https://www.forbes.com/profile/x/", "by": "entered", "at": h}}, d["TV"]
    assert d["DELL"]["dell-michael"]["role"] == {"title": "CEO", "status": "former", "to": "2004-07", "by": "entered", "at": h}
    assert "role" not in d["XYZ"]["some-one"], "a plain yes stays a plain yes"
    assert "PRIVATE" not in json.dumps(dec) and "leave" not in json.dumps(dec), "the note never leaves XTRAPP"
    # a role sent later is added to the plain answer; the answer recorded stays
    dec2, n2 = pr.record_holders(dec, res, [], now="N2", history=hist + [{"id": "holder:XYZ:some-one", "at": h, "a": "yes", "more": {"role": "Director"}}])
    assert n2 == 1 and dec2["decisions"]["XYZ"]["some-one"] == {"answer": "yes", "answeredAt": h, "recordedAt": "N",
                                                                "role": {"title": "Director", "by": "entered", "at": h}}
    assert pr.record_holders(dec2, res, [], history=hist)[1] == 0, "nothing new, nothing written"
    assert pr.record_holders({}, res, [], now="N", history=None)[1] == 3, "no history in XTRAPP yet: the answers as before"


def test_z370_a_typed_role_never_makes_management():
    """A former officer, a family member or a controlling holder isn't management because a role was given with a yes."""
    def ans(more, a="yes"):
        dec, _ = pr.record_holders({}, {"holder:T:x-y#" + a: "2026-12-30T20:00:00Z"}, [], history=[
            {"id": "holder:T:x-y", "at": "2026-12-30T20:00:00Z", "a": a, "more": more}])
        return dec["decisions"]["T"]["x-y"]["answer"]
    assert ans({"role": "CEO", "status": "former"}) == "no" and ans({"role": "CEO", "to": "2018"}) == "no"
    assert ans({"role": "Controlling holder", "status": "current"}) == "no" and ans({"role": "Family member"}) == "no"
    assert ans({"role": "Chairman", "status": "current"}) == "yes" and ans({"role": "Chairman"}) == "yes"
    assert ans({"role": "Founder", "status": "current"}) == "yes" and ans({"role": "Founder"}, "no") == "no", "a founder: his answer decides"
    assert ans({"role": "Chief of the archives"}) == "yes" and ans({"role": "Chairman", "to": "2199"}) == "yes"


def test_z397_every_office_on_the_card_counts_while_it_is_held():
    """The card lists the whole board and every chief officer (TRAPP2-Frontend datareview.js ROLE_LIST, the same names). Each counts with a yes
    while it is held and never once it ended; a title that wasn't on the list before counted with a yes too, so no answer changes."""
    assert len(pr.OFFICES) == len(set(pr.OFFICES)) == 33 and set(pr.ROLES) == set(pr.OFFICES) | {"Founder", "Family member", "Controlling holder"}
    for t in ("Chairman", "Vice chairman", "Lead independent director", "CEO", "Co-CEO", "CTO", "CIO", "Chief legal officer", "President", "Executive vice president",
              "Senior vice president", "General counsel", "Treasurer", "Secretary", "Director"):
        assert t in pr.OFFICES, t
    old = {"Chairman", "Executive chairman", "CEO", "CFO", "COO", "President", "Director", "Officer or director"}
    for t in pr.OFFICES:
        r = pr.public_role({"role": t})
        assert r == {"title": t} and pr.counts_as("yes", r) == "yes" and pr.counts_as("no", r) == "no", t
        assert pr.counts_as("yes", pr.public_role({"role": t, "status": "former"})) == "no" and pr.counts_as("yes", pr.public_role({"role": t, "to": "2018"})) == "no", t
    assert old < set(pr.OFFICES) and pr.ROLES["Founder"] is None and pr.ROLES["Family member"] is False and pr.ROLES["Controlling holder"] is False


def test_z370_only_what_may_be_public():
    f = pr.public_role
    assert f({"role": "Vice chair of the board & co-founder"}) == {"title": "Vice chair of the board & co-founder"}
    assert f({"role": "Présidente"}) == {"title": "Présidente"}
    for bad in ("call me 555-0100", "a@b.com", "see https://x.com/y", "www.site.com", "x" * 61, "", None, "<b>CEO</b>", "ceo of forbes.com"):
        assert f({"role": bad, "source": "https://a.com/"}) is None, bad
    d = date(2026, 12, 30)
    assert [pr.public_day(x, d) for x in ("1997", "1997-03", "1997-03-04", "1997-13", "97", "1700", "2999", "2023-02-29", "x", None, "2018-01-31 ")] == \
        ["1997", "1997-03", "1997-03-04", None, None, None, None, None, None, None, "2018-01-31"]
    ok = pr.public_link
    assert ok("https://www.sec.gov/Archives/edgar/data/912892/x.htm?a=1#b") == "https://www.sec.gov/Archives/edgar/data/912892/x.htm"
    assert ok("https://forbes.com") == "https://forbes.com/"
    for bad in ("http://forbes.com/x", "https://user:pw@forbes.com/", "https://10.0.0.1/x", "https://localhost/x", "https://forbes.com:8443/x", "forbes.com",
                "https://docs.google.com/document/d/abc", "https://drive.google.com/x", "https://team.slack.com/a", "https://claude.ai/chat/1",
                "https://my.sharepoint.com/x", "https://nas.local/x", "https://a b.com/", "https://x.com/\"onload", "javascript:alert(1)", "", None,
                "https://" + "a" * 300 + ".com"):
        assert ok(bad) is None, bad


def test_main_reads_xtrapp():
    xt = {"reviewResolved": {"person:CRL:birgit-girshick+girshick-ms#same": "2026-12-23T12:00:00Z",
                             "person:CRL:birgit-girshick+girshick-ms": "2026-12-23T12:00:00Z"}}

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    seen = []

    def opener(req, timeout=None):
        seen.append(req.full_url)
        return R(json.dumps(xt).encode())
    with tempfile.TemporaryDirectory() as td:
        df, af = Path(td) / "decisions.json", Path(td) / "open.json"
        hold = (Path(td) / "h" / "decisions.json", Path(td) / "h" / "open.json")                   # z370: never the repository's own files
        assert pr.main(opener, df, af, *hold) == 0
        assert json.loads(hold[0].read_text())["decisions"] == {}, "z370: there from the first run, empty: the app reads it"
        d = json.loads(df.read_text())
        assert d["decisions"]["CRL"]["birgit-girshick+girshick-ms"]["answer"] == "same" and d["_schema"] == pr.SCHEMA
        assert seen and "XTRAPP" in seen[0]
        mt = df.stat().st_mtime_ns
        assert pr.main(opener, df, af, *hold) == 0 and df.stat().st_mtime_ns == mt                       # nothing new: not rewritten

        def broken(req, timeout=None):
            raise OSError("no route")
        assert pr.main(broken, df, af, *hold) == 0                                                         # never stops the run


def test_nothing_merged_without_an_answer():
    """One Form 4 filer number is not one person (a joint filing gives a trust and the people behind it one number -
    TEM, ICE, TSLA on 12-22): two spellings under one number are asked, never merged; two numbers are never asked."""
    f4 = [{"owner": "Forsyth John M", "ownerCik": 1778872, "role": "director", "date": "2026-10-01"},
          {"owner": "Forsyth John Matthew", "ownerCik": 1778872, "role": "director", "date": "2026-11-01"},
          {"owner": "Gallagher J Patrick Jr", "ownerCik": 1, "role": "director, Chairman, President and CEO", "date": "2026-11-01"},
          {"owner": "Gallagher Patrick Murphy", "ownerCik": 2, "role": "COO", "date": "2026-11-01"}]
    lead = sm.leadership_timeline([], f4, [], None, TODAY)
    assert len([p for p in lead["people"].values() if "Forsyth" in p["name"]]) == 2
    assert [q["id"] for q in lead["ask"]] == ["forsyth-john+forsyth-john-matthew"]           # asked; the Gallaghers never


def test_one_filer_two_tickers_and_an_interim_made_permanent():
    doc = dgx()
    fs.rebuild_leadership(doc, TODAY, {"names": ["QUEST DIAGNOSTICS INC", "DGX"]})
    with tempfile.TemporaryDirectory() as td:                    # GOOG / GOOGL: one filer, one question
        n = fs.write_asks({"DGX": dict(doc, cik=1022079), "DGX2": dict(doc, cik=1022079)}, Path(td) / "o.json", now="t")
        assert n == 2
    dec = {"decisions": {"DGX": {"davis+davis-james": {"answer": "same"}}}}
    d = fs.decided_for(dec, "DGX2", ["DGX", "DGX2"])
    assert d["same"] == [["davis", "davis-james"]] and d["apart"] == [] and set(d["asked"]) == {"davis+davis-james"}
    assert fs.decided_for(dec, "DGX2") is None
    # 12-22: DLTR showed Michael Creedon as 'Interim CEO' and 'CEO' at once - the interim role ends when he is made CEO
    ev = [{"name": "Michael C. Creedon, Jr.", "key": "creedon-michael", "action": "appointed", "titles": ["Interim CEO"],
           "effective": "2025-03-26", "acc": "a1"},
          {"name": "Michael C. Creedon, Jr.", "key": "creedon-michael", "action": "appointed", "titles": ["CEO"],
           "effective": "2025-06-04", "acc": "a2"}]
    roles = sm.leadership_timeline(ev, [], [], None, TODAY)["people"]["creedon-michael"]["roles"]
    assert [(r["title"], r["status"]) for r in roles] == [("Interim CEO", "former"), ("CEO", "current")], roles
    assert "made permanent" in roles[0]["endNote"]


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {ex}")
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
