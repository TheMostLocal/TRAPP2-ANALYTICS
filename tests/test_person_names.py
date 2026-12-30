# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_person_names.py
#  z394 - which word is the last name (pipeline/person_names.py), and what follows: the leadership first name first, a last name alone
#  (ULCC's 'Stedke'), the name question, the accepted answers that are asked again. Real names from the 12-30 files. Offline, < 2 s.
# ============================================================
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_sec as fs  # noqa: E402
import management_score as ms  # noqa: E402
import market_wrap as mw  # noqa: E402
import people_review as pr  # noqa: E402
import person_names as pn  # noqa: E402
import review_state as rs  # noqa: E402
import sec_more as sm  # noqa: E402

LEX = pn.load()
TODAY = date(2026, 12, 30)


def read(name, source, said=None):
    s = pn.settle([(name, source)], LEX, said)
    return pn.show(name, s["last"]) if s["sure"] else None


def test_the_lexicon_is_on_file():
    assert LEX.last["stedke"] >= 1 and LEX.given["trevor"] >= 3 and sum(LEX.last.values()) > 9000


def test_a_form_144_comes_in_either_order():
    """ULCC on 12-30: every one of these was turned round, so 'Mark Mitchell' showed as 'Mitchell Mark'."""
    for filed, shown in (("Mark Mitchell", "Mark Mitchell"), ("Schuller Steve", "Steve Schuller"), ("Stedke Trevor J.", "Trevor J. Stedke"),
                         ("Trevor Stedke", "Trevor Stedke"), ("Biffle Barry", "Barry Biffle"), ("Barry Biffle", "Barry Biffle"),
                         ("Roland Friedrich Carl Goette", "Roland Friedrich Carl Goette"), ("Gregory Scott Thomas", "Gregory Scott Thomas"),
                         ("Kyle Kathryn W", "Kathryn W. Kyle"), ("Frank M. Svoboda", "Frank M. Svoboda")):
        assert read(filed, "Form 144") == shown, (filed, read(filed, "Form 144"))


def test_a_13g_name_and_a_form_4_name():
    for filed, shown in (("Peed Daniel", "Daniel Peed"), ("GOODMAN COREY S", "Corey S. Goodman"), ("DiSanto Fredrick D.", "Fredrick D. DiSanto"),
                         ("Dapice Joshua J.", "Joshua J. Dapice"), ("Feinberg, Jeff", "Jeff Feinberg"), ("Pierre F. Lapeyre, Jr.", "Pierre F. Lapeyre Jr."),
                         ("K. Rupert Murdoch", "K. Rupert Murdoch"), ("Mark H. Rachesky, M.D.", "Mark H. Rachesky"), ("Peter R. Kellogg", "Peter R. Kellogg")):
        assert read(filed, "13D/G") == shown, (filed, read(filed, "13D/G"))
    for filed, shown in (("MORITZ ROBERT EDWARD JR", "Robert Edward Moritz Jr."), ("De Witte Jan", "Jan De Witte"), ("O'BRIEN DEIRDRE", "Deirdre O'Brien"),
                         ("KOCH D CHRISTIAN", "D. Christian Koch"), ("Sridhar KR", "KR Sridhar"), ("Hainline Joseph Weedon III", "Joseph Weedon Hainline III"),
                         ("Maureen Sullivan", "Maureen Sullivan"), ("Lassiter Wright III", "Wright Lassiter III")):      # one entered the other way round, one that only looks it
        assert read(filed, "Form 4") == shown, (filed, read(filed, "Form 4"))
    assert read("Jay Jiang Yu 1", "10-Q") == "Jay Jiang Yu" and read("Lawton W. Fitt", "8-K") == "Lawton W. Fitt"


def test_what_the_words_cannot_tell_is_not_guessed():
    for n in ("Chen Yu", "He Zhengxu", "Alexander Lee"):
        assert read(n, "Form 4" if n == "Alexander Lee" else "13D/G") is None, n
    assert [c["shows"] for c in pn.either("Chen Yu")] == ["Chen Yu", "Yu Chen"] and [c["last"] for c in pn.either("Chen Yu")] == ["yu", "chen"]
    assert [c["shows"] for c in pn.either("John Sharon Price")] == ["John Sharon Price", "Sharon Price John"]
    assert read("Chen Yu", "13D/G", said="chen") == "Yu Chen" and read("Chen Yu", "13D/G", said="yu") == "Chen Yu"
    o = pn.company([("Chen Yu", "13D/G", 7, "chen-yu"), ("Yu Chen", "8-K", None, "chen-yu")], LEX)           # another filing of the company tells
    assert o["shown"] == {"Chen Yu": "Yu Chen", "Yu Chen": "Yu Chen"} and o["last"] == {"chen-yu": "chen"} and not o["unsure"]


def test_not_a_person():
    for n in ("The Caroline M. Kim Trust", "Richard T Schwartz 2024 Gift Trustu/A Dtd 10/25/2024", "Ernesto Garateix & Yvette Garateix", "TotalEnergies SE",
              "Group Holdings - Frontier LLC", "entity affiliated with Chad Richison", "Viessmann Traeger HoldCo GmbH", "ONTARIO TEACHERS PENSION PLAN BOARD"):
        assert pn.is_entity(n) and pn.odds(n, "Form 144", LEX) is None, n
    for n in ("Trevor J. Stedke", "Karen B. Bailo2,3", "Adaire Fox-Martin", "Grant Dixton", "Lian Yok Tan"):
        assert not pn.is_entity(n), n


def test_whom_a_text_means():
    """What a news reader or a person's page will ask (Collin: 'still assume if something comes in saying just Stedke that its for Trevor')."""
    P = [{"name": "Trevor J. Stedke", "last": "stedke", "also": ["Stedke Trevor J."]}, {"name": "Mark Christopher Mitchell", "last": "mitchell"},
         {"name": "William Dillard II", "last": "dillard"}, {"name": "Mike Dillard", "last": "dillard"}]
    for said in ("Stedke", "Mr. Stedke", "Stedke Trevor", "Trevor Stedke", "STEDKE TREVOR J"):
        assert pn.who(P, said)[0] is P[0], said
    assert pn.who(P, "Mark Mitchell")[0] is P[1] and pn.who(P, "Dillard")[0] is None and pn.who(P, "Mike Dillard")[0] is P[3]
    assert pn.who(P, "Trevor")[0] is None and pn.who(P, "Jones")[0] is None and pn.who([], "Stedke")[0] is None


def ulcc(**more):
    return dict({"ticker": "ULCC", "cik": 1670076, "secName": "Frontier Group Holdings, Inc.", "k502": [], "leadershipV": 4,
                 "f4People": {"stedke-trevor": {"name": "Stedke Trevor J.", "cik": 1853409, "role": "Sr. Vice President, Operations", "last": "2026-11-06"},
                              "bernard-han": {"name": "HAN BERNARD L", "cik": 1245319, "role": "director", "last": "2026-11-06"}},
                 "form144": [{"seller": "Trevor Stedke", "sellerCik": 1853409, "relationship": ["Officer"], "saleDate": "2026-08-10"},
                             {"seller": "Mark Mitchell", "sellerCik": 1854386, "relationship": ["Officer"], "saleDate": "2026-11-11"}],
                 "periodic": {"plans": [{"name": "Stedke", "key": "stedke", "action": "adopted", "adopted": "2026-08-07", "title": "Senior Vice President of Operations"}]},
                 "s13": [{"name": "Chen Yu", "type": "IN", "cik": 77, "kind": "13G", "pct": 6.0, "event": "2026-09-30"}],
                 "holders": [{"name": "Chen Yu", "type": "IN", "cik": 77, "kind": "13G", "pct": 6.0, "event": "2026-09-30"}]}, **more)


def rebuild(doc, dec=None):
    fs.rebuild_leadership(doc, TODAY, {"names": ["Frontier Group Holdings, Inc."]}, dec)
    return doc["leadership"]


def test_a_last_name_alone_is_taken_for_the_one_person_who_has_it():
    doc = ulcc()
    L = rebuild(doc)
    p = L["people"]["stedke-trevor"]
    assert p["name"] == "Trevor J. Stedke" and p["last"] == "stedke" and p["assumed"] == [{"said": "Stedke", "in": ["10-Q"]}] and "stedke" not in L["people"]
    assert "Stedke" in p["aka"] and L["people"]["mark-mitchell"]["name"] == "Mark Mitchell"
    q = next(q for q in L["ask"] if q["id"] == "stedke+stedke-trevor")
    assert q["bare"] == "stedke" and q["assumed"] is True and q["v"] == 2 and {q["a"]["name"], q["b"]["name"]} == {"Stedke", "Trevor J. Stedke"}
    card = next(c for c in mw.people_cards({"items": [dict(q, id="person:ULCC:" + q["id"], ticker="ULCC")]}))
    assert card["bare"] and "only 'Stedke'" in card["notice"] and "Counted as Trevor J. Stedke" in card["notice"]
    # 'Not specific enough': stays assumed, not asked again · 'Different people': apart, not assumed · 'Same person': settled
    L = rebuild(doc, {"vague": [["stedke", "stedke-trevor"]]})
    assert L["people"]["stedke-trevor"]["assumed"] and not L.get("ask")
    L = rebuild(doc, {"apart": [["stedke", "stedke-trevor"]]})
    assert L["people"]["stedke"]["name"] == "Stedke" and "assumed" not in L["people"]["stedke-trevor"] and not L.get("ask")
    L = rebuild(doc, {"same": [["stedke", "stedke-trevor"]]})
    assert "stedke" not in L["people"] and "assumed" not in L["people"]["stedke-trevor"] and not L.get("ask")


def test_two_with_the_last_name_nothing_is_assumed():
    doc = ulcc()
    doc["f4People"]["ann-stedke"] = {"name": "Stedke Ann", "cik": 5, "role": "director", "last": "2026-11-06"}
    L = rebuild(doc)
    assert "stedke" in L["people"] and not any(p.get("assumed") for p in L["people"].values())
    qs = [q for q in L["ask"] if q.get("bare")]
    assert len(qs) == 2 and not any(q["assumed"] for q in qs)
    assert "more than one person" in mw.people_cards({"items": [dict(qs[0], id="person:ULCC:x+y", ticker="ULCC")]})[0]["notice"]


def test_the_names_files():
    doc = ulcc()
    rebuild(doc)
    assert doc["names"]["shown"]["Stedke Trevor J."] == "Trevor J. Stedke" and doc["names"]["unsure"] == {"chen-yu": [["Chen Yu", "13D/G", "77"]]}
    with tempfile.TemporaryDirectory() as td:
        fs.NAME_DEC = {}
        other = ulcc(ticker="ALXO", cik=9, f4People={}, form144=[], periodic={})
        rebuild(other)
        n, ppl = fs.write_names({"ALXO": other, "ULCC": doc}, Path(td), now="t")
        q = json.loads((Path(td) / "open.json").read_text())["items"]
        assert n == 1 and q[0]["id"] == "name:ALXO:chen-yu" and q[0]["also"] == ["ULCC"] and q[0]["cik"] == "77", "one person at two companies: asked once"
        rows = json.loads((Path(td) / "u.json").read_text())["companies"]["ULCC"]
        st = next(r for r in rows if r["key"] == "stedke-trevor")
        assert set(st["also"]) == {"Stedke", "Stedke Trevor J.", "Trevor Stedke"} and pn.who(rows, "Stedke Trevor")[0] is st and pn.who(rows, "Stedke")[0] is st
        assert next(r for r in rows if r["key"] == "chen-yu")["roles"] == ["5 % holder"]
        stamp = (Path(td) / "u.json").stat().st_mtime_ns
        fs.write_names({"ALXO": other, "ULCC": doc}, Path(td), now="t2")
        assert (Path(td) / "u.json").stat().st_mtime_ns == stamp, "unchanged: not written again"
        c = mw.name_cards({"items": q})[0]
        assert c["kind"] == "name" and c["label"] == "ALXO: which is the last name? 'Chen Yu'" and [x["last"] for x in c["choices"]] == ["yu", "chen"]
        # the answer: recorded, and it holds at both companies (one SEC filer number)
        res = {"name:ALXO:chen-yu": "2026-12-30T22:00:00Z", "name:ALXO:chen-yu#last-chen": "2026-12-30T22:00:00Z"}
        dec, k = pr.record_names({}, rs.live({"reviewResolved": res}), q, now="N")
        assert k == 1 and dec["decisions"] == {"ALXO": {"chen-yu": {"answer": "chen", "answeredAt": "2026-12-30T22:00:00Z", "recordedAt": "N", "name": "Chen Yu", "cik": "77"}}}
        dz = fs.decided_for({}, "ULCC", (), dec, fs.person_numbers(doc))
        assert dz["said"] == {"chen-yu": "chen"} and fs.decided_for({}, "ZZZ", (), dec, {"chen-yu": {"5"}}) is None
        rebuild(doc, dz)
        assert doc["names"]["shown"]["Chen Yu"] == "Yu Chen" and doc["names"]["unsure"] == {}
        # taken back: asked again; 'can't tell': as filed, not asked again
        gone, k = pr.record_names(dec, {}, q, undone={"name:ALXO:chen-yu": "2026-12-30T23:00:00Z"})
        assert k == 1 and gone["decisions"] == {} and gone["earlier"][0]["why"] == "put back"
        dec, _ = pr.record_names({}, {"name:ALXO:chen-yu#unsure": "2026-12-30T22:00:00Z"}, q)
        fs.NAME_DEC = dec
        rebuild(other, fs.decided_for({}, "ALXO", (), dec))
        assert other["names"]["unsure"] and fs.write_names({"ALXO": other}, Path(td), now="t")[0] == 0
        fs.NAME_DEC = {}


def test_an_accepted_answer_comes_back_and_keeps_counting():
    """12-30: Collin accepted ULCC's card, which said 'Stedke' and nothing about it being only a last name."""
    old_q = [{"id": "person:ULCC:stedke+stedke-trevor", "a": {"key": "stedke", "name": "Stedke"}, "b": {"key": "stedke-trevor", "name": "Trevor J. Stedke"}}]
    p, t1, t2 = "person:ULCC:stedke+stedke-trevor", "2026-12-30T19:27:39.137Z", "2026-12-30T23:30:00.000Z"
    dec, _ = pr.record({}, {p: t1, p + "#same": t1}, old_q, now="N")
    assert "v" not in dec["decisions"]["ULCC"]["stedke+stedke-trevor"]
    dz = fs.decided_for(dec, "ULCC")
    doc = ulcc()
    L = rebuild(doc, dz)
    assert "stedke" not in L["people"], "still one person: his answer keeps counting"
    q = next(q for q in L["ask"] if q["id"] == "stedke+stedke-trevor")
    assert q["again"] == {"answer": "same", "at": t1, "why": "'Stedke' alone is not specific enough"}
    items = [dict(q, id=p, ticker="ULCC")]
    card = mw.people_cards({"items": items})[0]
    assert card["again"]["at"] == t1 and "You answered Same person on 2026-12-30, and it keeps counting" in card["detail"]
    # the feed: open although it is answered - until he answers after that
    feed = lambda res: [x["id"] for x in mw.review_feed([], None, TODAY, res, mw.datetime(2026, 12, 30, 23, tzinfo=mw.timezone.utc), people=[card])["items"]]   # noqa: E731
    assert feed({p: t1}) == [p] and feed({p: t2}) == []
    # the same answer on the new card settles it; the answer isn't logged as changed
    dec2, n = pr.record(dec, {p: t2, p + "#same": t2}, items, now="N2")
    row = dec2["decisions"]["ULCC"]["stedke+stedke-trevor"]
    assert n == 1 and row["v"] == 2 and row["answeredAt"] == t2 and "earlier" not in dec2
    assert pr.record(dec2, {p: t2, p + "#same": t2}, items)[1] == 0
    assert not rebuild(doc, fs.decided_for(dec2, "ULCC")).get("ask")
    # another answer is a change, as ever
    dec3, _ = pr.record(dec, {p: t2, p + "#vague": t2}, items, now="N2")
    assert dec3["decisions"]["ULCC"]["stedke+stedke-trevor"]["answer"] == "vague" and dec3["earlier"][0]["why"] == "changed"
    L = rebuild(doc, fs.decided_for(dec3, "ULCC"))
    assert L["people"]["stedke-trevor"]["assumed"] and not L.get("ask")


def test_a_card_that_showed_a_name_the_wrong_way_round_comes_back():
    order = {"last": {"goette-roland": "goette", "carl-goette": "goette"}, "unsure": {}, "shown": {}}
    a = {"carl-goette+goette-roland": {"answer": "same", "at": "x", "names": ["Goette Carl", "Goette Roland"]}}
    assert sm.ask_again(a, order)["carl-goette+goette-roland"]["why"] == \
        "the card said 'Goette Carl', the last name is Goette and the card said 'Goette Roland', the last name is Goette"
    a = {"carl-goette+goette-roland": {"answer": "same", "at": "x", "names": ["Carl Goette", "Roland Goette Jr."]}}
    assert sm.ask_again(a, order) == {}, "the right way round: not asked again"


def test_one_number_is_said_not_merged():
    f4 = [{"owner": "Rogers Daniel Mark", "ownerCik": 1573364, "role": "CEO", "date": "2026-10-01"}]
    x = [{"seller": "Dan Rogers", "sellerCik": 1573364, "relationship": ["Officer"], "saleDate": "2026-11-01"}]
    L = sm.leadership_timeline([], f4, x, None, TODAY)
    assert {p["name"] for p in L["people"].values()} == {"Daniel Mark Rogers", "Dan Rogers"} and L["ask"][0]["number"] is True
    assert "same SEC person number (1573364)" in mw.people_cards({"items": [dict(L["ask"][0], id="person:ASAN:a+b", ticker="ASAN")]})[0]["detail"]


def test_the_holder_question_names_who_is_on_file():
    """RDDT: 'is Steven Huffman management?' while Steve Ladd Huffman is on file as its CEO."""
    doc = {"ticker": "RDDT", "cik": 1, "leadershipV": 4, "k502": [], "form144": [], "periodic": {},
           "f4People": {"huffman-ladd-steve": {"name": "Huffman Steve Ladd", "role": "director, CEO & President", "last": "2026-12-22"}},
           "s13": [{"name": "HUFFMAN STEVEN", "type": "IN", "kind": "13G", "pct": 26.6, "shares": 266, "event": "2026-09-30", "cik": 5}]}
    fs.rebuild_leadership(doc, TODAY, {"names": ["Reddit"]})
    s = ms.score_company(doc, TODAY, 1000, {})
    x = s["ownership"]["individuals"]
    assert x[0]["name"] == "Steven Huffman" and x[0]["asFiled"] == "HUFFMAN STEVEN"
    q = ms.holder_questions({"RDDT": s}, helps={"RDDT": ms.holder_help(doc, x)})["items"][0]
    assert q["fits"][0][0] == "Steve Ladd Huffman" and q["fits"][0][4] == "a nickname" and q["asFiled"] == "HUFFMAN STEVEN"
    c = mw.holder_cards({"items": [q]})[0]
    assert c["notice"].startswith("Likely on file already: Steve Ladd Huffman") and "has exactly that name" in c["detail"]
    # merged in Review: the 13G's spelling is one of that person's, so the stake counts and nothing is asked
    doc["leadership"]["people"]["huffman-ladd-steve"]["aka"] = ["Steven Huffman"]
    assert not ms.score_company(doc, TODAY, 1000, {})["ownership"]["individuals"]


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
