#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_company_identity.py
#
#  z261 - pipeline/company_identity.check against real 12-22 profiles (stdlib only, no network):
#    python tests/test_company_identity.py
#  The wrong entities the books' Wikidata fetch matched (UNH = University of New Hampshire …) fail; the right ones pass
#  by website or name; the headcount keeps only right QIDs and sends the wrong tickers to the listing lookup.
# ============================================================
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
os.environ.setdefault("T21_MIRROR", "off")
import company_identity as ci                                      # noqa: E402


def R(name, web_url, country, industry=""):
    return {"name": name, "web_url": web_url, "country": country, "industry": industry}


def W(name, description, website):
    return {"name": name, "description": description, "website": website}


NO = {
    "UNH": (R("UnitedHealth Group Incorporated", "https://www.unitedhealthgroup.com", "United States", "Healthcare Plans"),
            W("University of New Hampshire", "public research university in New Hampshire, United States", "https://www.unh.edu/")),
    "MS": (R("Morgan Stanley", "https://www.morganstanley.com", "United States"), W("EgyptAir", "national airline of Egypt", "https://www.egyptair.com/")),
    "KO": (R("The Coca-Cola Company", "https://www.coca-colacompany.com", "United States"),
           W("University of Copenhagen", "public research university in Copenhagen, Denmark", "https://www.ku.dk/")),
    "STEM": (R("Stem, Inc.", "https://www.stem.com", "United States"), W("STEM", "Czech company", "https://en.stem.cz/")),
    "CPRI": (R("Capri Holdings Limited", "https://www.capriholdings.com", "United Kingdom"),
             W("Capri Nusa Satu Property", "Indonesian company", "http://www.caprinusa.com")),
    "DUK": (R("Duke Energy Corporation", "https://www.duke-energy.com", "United States"),
            W("Duke University", "private university in Durham, North Carolina, USA", "https://duke.edu")),
    "DELL": (R("Dell Technologies Inc.", "https://www.dell.com", "United States"),
             W("Dell Publishing", "American publisher of books, magazines and comic books", "http://bantam-dell.atrandom.com/")),
}
YES = {
    "IBM": (R("International Business Machines Corporation", "https://www.ibm.com", "United States"),
            W("IBM", "American multinational technology company", "https://www.ibm.com/"), "same website"),
    "NFLX": (R("Netflix, Inc.", "https://www.netflix.com", "United States"), W("Netflix, Inc.", "American media company", "https://ir.netflix.net/"),
             "same name"),
    "BIRK": (R("Birkenstock Holding plc", "https://www.birkenstock-holding.com", "United Kingdom"),
             W("Birkenstock", "German shoe manufacturer", "https://www.birkenstock.com/"), "same name"),
    "TDOC": (R("Teladoc Health, Inc.", "https://www.teladochealth.com", "United States"),
             W("Teladoc", "American healthcare company", "http://www.teladoc.com/"), "same name (shorter form)"),
}


class Check(unittest.TestCase):
    def test_wrong_entities_fail(self):
        for t, (row, wd) in NO.items():
            ok, why = ci.check(row, wd)
            self.assertFalse(ok, f"{t}: {why}")
        self.assertEqual(ci.check(*NO["STEM"]), (False, "a company of czech republic; the listing's is united states"))
        self.assertTrue(ci.check(*NO["UNH"])[1].startswith("it describes 'public research university"))

    def test_right_ones_pass(self):
        for t, (row, wd, why) in YES.items():
            self.assertEqual(ci.check(row, wd), (True, why), t)

    def test_no_row_and_cik(self):
        self.assertEqual(ci.check(None, YES["IBM"][1]), (False, "no book row to check it against"))
        self.assertEqual(ci.check({}, {"name": "Alphabet Inc.", "matchedBy": "cik"}), (True, "SEC company number"))
        self.assertEqual(ci.domain("https://investors.spotify.com/home/default.aspx"), "spotify.com")
        self.assertEqual(ci.domain("https://www.nara-edu.ac.jp/"), "nara-edu.ac.jp")
        self.assertEqual(ci.core("The Charles Schwab Corporation"), "charles schwab")

    def test_same_rule_as_the_app(self):
        """The app's companyProfileCheck carries the same word lists (one rule, two languages)."""
        app = Path(__file__).resolve().parent.parent.parent / "trapp2-frontend" / "app.js"
        if not app.exists():
            self.skipTest("the Frontend checkout is not beside this one")
        a = app.read_text(encoding="utf-8")
        for k in ("south korean", "luxembourgish", "czech"):
            self.assertIn(f"'{k}':", a)
        self.assertIn("universit\\w*|college|school|museum", a)


class Headcount(unittest.TestCase):
    def test_wrong_qids_go_to_the_listing_lookup(self):
        import fetch_headcount as fh
        files = {"UNH": dict(NO["UNH"][1], qid="Q49207"), "IBM": dict(YES["IBM"][1], qid="Q37156")}
        uni = {"UNH": dict(NO["UNH"][0], book="TRAPP2"), "IBM": dict(YES["IBM"][0], book="TRAPP2")}
        seen = {"queries": [], "log": []}

        def get_json(url, timeout=60, **k):
            t = url.rsplit("/", 1)[1].replace(".json", "")
            if t in files:
                return files[t]
            raise OSError("404")

        def sparql(q, tries=5):
            seen["queries"].append(q)
            if "pq:P249" in q:
                return {"results": {"bindings": [{"tk": {"value": "UNH"}, "item": {"value": "http://www.wikidata.org/entity/Q2103926"}}]}}
            return {"results": {"bindings": [
                {"item": {"value": "http://www.wikidata.org/entity/Q2103926"}, "emp": {"value": "400000"}, "when": {"value": "2025-12-31T00:00:00Z"}},
                {"item": {"value": "http://www.wikidata.org/entity/Q49207"}, "emp": {"value": "976"}, "when": {"value": "2024-01-01T00:00:00Z"}},
                {"item": {"value": "http://www.wikidata.org/entity/Q37156"}, "emp": {"value": "270300"}, "when": {"value": "2024-12-31T00:00:00Z"}}]}}
        saved = (fh.get_json, fh.sparql, fh.time.sleep, fh.log)
        fh.get_json, fh.sparql, fh.time.sleep, fh.log = get_json, sparql, (lambda s: None), (lambda *a: seen["log"].append(" ".join(map(str, a))))
        try:
            out = fh.wikidata_points(uni)
        finally:
            fh.get_json, fh.sparql, fh.time.sleep, fh.log = saved
        self.assertEqual(out, {"UNH": [("2025-12-31", 400000)], "IBM": [("2024-12-31", 270300)]})   # never the university's 976
        self.assertTrue(any('"UNH"' in q and "pq:P249" in q for q in seen["queries"]), "UNH looked up by its listing")
        self.assertTrue(any("1 book profile(s) are another entity" in l and "UNH (University of New Hampshire)" in l for l in seen["log"]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
