# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_sec_bulk.py
#  z221 - every company's statements from the SEC's nightly bulk file (pipeline/sec_bulk.py): a small companyfacts.zip
#  built from the statements fixtures (NVDA-shaped US GAAP, TSM-shaped IFRS in TWD), data/sec docs for the CIK map
#  (GOOG + GOOGL share one CIK), a company not in the zip, an unchanged second run, a newer file kept, a broken zip.
#  Offline, < 2 s. Run: python tests/test_sec_bulk.py
# ============================================================
import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import sec_bulk as sb  # noqa: E402
import test_sec_statements as T  # noqa: E402


def setup(tmp):
    sec, fin = Path(tmp) / "sec", Path(tmp) / "fin"
    sec.mkdir()
    for t, cik, fye in (("NVDA", 1045810, "0131"), ("TSM", 1046179, "1231"), ("GOOG", 1652044, "1231"), ("GOOGL", 1652044, "1231"),
                        ("ZZZ", 999999, "1231")):
        (sec / f"{t}.json").write_text(json.dumps({"ticker": t, "cik": cik, "profile": {"fiscalYearEnd": fye}, "facts": {}}))
    (sec / "index.json").write_text(json.dumps({"companies": {}}))
    zp = Path(tmp) / "companyfacts.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("CIK0001045810.json", json.dumps(T.companyfacts()))
        z.writestr("CIK0001046179.json", json.dumps(T.tsm_facts()))
        z.writestr("CIK0001652044.json", json.dumps(T.companyfacts()))
        z.writestr("CIK0000000001.json", json.dumps({"facts": {}}))            # a filer we don't follow
    return sec, fin, zp


def test_universe_and_build():
    with tempfile.TemporaryDirectory() as tmp:
        sec, fin, zp = setup(tmp)
        uni = sb.universe(sec)
        assert uni[1652044] == [("GOOG", "1231"), ("GOOGL", "1231")] and len(uni) == 4
        c = sb.run(zp, sec, fin)
        assert c["companies"] == 3 and c["written"] == 4 and c["notInZip"] == 1, c
        assert c["basis"] == {"us-gaap USD": 2, "ifrs-full TWD": 1}
        n = json.loads((fin / "NVDA.json").read_text())
        assert n["via"] == "sec-bulk" and n["cik"] == 1045810 and n["latest"]["quarter"] == "2026-10-25" and n["fye"] == "0131"
        t = json.loads((fin / "TSM.json").read_text())
        assert t["currency"] == "TWD" and t["taxonomy"] == "ifrs-full" and t["balance"][0]["totalCurrentLiabilities"] > 0
        g, gl = json.loads((fin / "GOOG.json").read_text()), json.loads((fin / "GOOGL.json").read_text())
        assert g["ticker"] == "GOOG" and gl["ticker"] == "GOOGL" and g["income"] == gl["income"]
        st = json.loads((fin / "_bulk.json").read_text())
        assert st["build"] == "z221" and st["counts"]["companies"] == 3
        c = sb.run(zp, sec, fin)                                                  # nothing new: nothing rewritten
        assert c.get("written", 0) == 0 and c["same"] == 4


def test_newer_file_kept_and_broken_zip():
    with tempfile.TemporaryDirectory() as tmp:
        sec, fin, zp = setup(tmp)
        fin.mkdir()
        (fin / "NVDA.json").write_text(json.dumps({"ticker": "NVDA", "latest": {"filed": "2027-01-05"}, "income": []}))
        c = sb.run(zp, sec, fin)
        assert c["newer"] == 1 and json.loads((fin / "NVDA.json").read_text())["latest"]["filed"] == "2027-01-05"
        bad = Path(tmp) / "bad.zip"
        bad.write_bytes(b"not a zip")
        try:
            sb.run(bad, sec, fin)
            raise AssertionError("a broken zip must raise inside run()")
        except zipfile.BadZipFile:
            pass
        import os
        os.environ["SEC_BULK_ZIP"] = str(bad)
        try:
            assert sb.main() == 0                                                 # main() never fails the job
        finally:
            del os.environ["SEC_BULK_ZIP"]


def test_no_user_agent_no_download():
    with tempfile.TemporaryDirectory() as tmp:
        sec, fin, _ = setup(tmp)
        c = sb.run(None, sec, fin, ua=None)
        assert c == {"universe": 4} and not fin.exists()


if __name__ == "__main__":                       # plain-python runner (the workflow has no pytest)
    ok = fail = 0
    for name, fn in sorted((k, v) for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            ok += 1
            print(f"PASS {name}")
        except Exception as ex:                  # noqa: BLE001
            import traceback
            fail += 1
            print(f"FAIL {name}: {type(ex).__name__} {ex}")
            traceback.print_exc(limit=3)
    print(f"\n{ok} passed, {fail} failed")
    sys.exit(1 if fail else 0)
