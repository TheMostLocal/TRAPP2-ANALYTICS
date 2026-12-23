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
import people_review as pr  # noqa: E402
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
    assert ceos(doc) == ["J E Davis", "James E. Davis"]                     # the 12-22 picture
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
        assert dec["decisions"]["DGX"]["davis+davis-james"]["names"] == ["J E Davis", "James E. Davis"]
        dz = fs.decided_for(dec, "DGX")
        assert dz == {"same": [["davis", "davis-james"]], "apart": [["catherine-doherty", "cathy-doherty"]]}
        assert fs.rebuild_leadership(doc, TODAY, {"names": ["QUEST DIAGNOSTICS INC", "DGX"]}, dz) is True
        assert ceos(doc) == ["James E. Davis"], ceos(doc)
        p = doc["leadership"]["people"]["davis-james"]
        assert p["aka"] == ["J E Davis"] and {r["title"] for r in p["roles"]} >= {"CEO", "President", "Director"}
        assert "davis" not in doc["leadership"]["people"] and "ask" not in doc["leadership"]
        assert {"cathy-doherty", "catherine-doherty"} <= set(doc["leadership"]["people"])          # kept apart
        assert json.loads(doc["peopleDecided"]) == dz
        assert fs.rebuild_leadership(doc, TODAY, {"names": ["QUEST DIAGNOSTICS INC", "DGX"]}, dz) is False   # nothing new


def test_record_keeps_a_decision():
    dec, n = pr.record({}, {"person:HOOD:tenev-vlad+tenev-vladimir": "2026-12-23T12:00:00Z"}, now="t1")
    assert n == 1 and dec["decisions"]["HOOD"]["tenev-vlad+tenev-vladimir"]["answer"] == "dismissed"   # marked reviewed, no answer
    dec, n = pr.record(dec, {"person:HOOD:tenev-vladimir+tenev-vlad#same": "2026-12-23T13:00:00Z"}, now="t2")
    assert n == 1 and dec["decisions"]["HOOD"]["tenev-vlad+tenev-vladimir"]["answer"] == "same"         # an answer replaces it
    dec2, n = pr.record(dec, {"person:HOOD:tenev-vlad+tenev-vladimir#different": "2026-12-24T13:00:00Z"}, now="t3")
    assert n == 0 and dec2 == dec                                                                     # an answer stays
    assert pr.answers({"person:BRK-B:abel-greg+abel-gregory#same": "x", "person:bad id": "x", "fin:AAPL:eps": "x"}) == \
        {("BRK-B", "abel-greg+abel-gregory"): {"answer": "same", "at": "x"}}


def test_z276_holder_answers_recorded():
    """'Is this 5 %+ holder management?' - yes / no / no answer (dismissed); a later answer replaces a dismissal; the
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
        assert pr.main(opener, df, af) == 0
        d = json.loads(df.read_text())
        assert d["decisions"]["CRL"]["birgit-girshick+girshick-ms"]["answer"] == "same" and d["_schema"] == pr.SCHEMA
        assert seen and "XTRAPP" in seen[0]
        mt = df.stat().st_mtime_ns
        assert pr.main(opener, df, af) == 0 and df.stat().st_mtime_ns == mt                       # nothing new: not rewritten

        def broken(req, timeout=None):
            raise OSError("no route")
        assert pr.main(broken, df, af) == 0                                                         # never stops the run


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
    assert fs.decided_for(dec, "DGX2", ["DGX", "DGX2"]) == {"same": [["davis", "davis-james"]], "apart": []}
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
