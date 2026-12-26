#!/usr/bin/env python3
# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   tests/test_fx_official.py
#  z251 - official FX (pipeline/fx_official.py): the ECB's reference-rate CSV read as the ECB writes it (a trailing
#  comma, N/A for a currency not fixed), US-dollar rates and crosses from one fixing, the fixing times, the FRED H.10
#  check, the pair histories, and that a failed download leaves yesterday's files alone. Offline, < 1 s.
#  z310 - the Saudi riyal from the IMF's monthly page (two tables a month, the year on its own line, NA on Fridays, the
#  page's tab-separated copy), the months it asks for, a refusal keeps the file, the 3.75 peg check.
# ============================================================
import io
import json
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import fx_official as fx  # noqa: E402

HEAD = ("Date,USD,JPY,BGN,CYP,CZK,DKK,EEK,GBP,HUF,LTL,LVL,MTL,PLN,ROL,RON,SEK,SIT,SKK,CHF,ISK,NOK,HRK,RUB,TRL,TRY,AUD,BRL,CAD,"
        "CNY,HKD,IDR,ILS,INR,KRW,MXN,MYR,NZD,PHP,SGD,THB,ZAR,")


def row(d, usd=1.045, jpy=163.5, gbp=0.829, chf=0.938, aud=1.665, krw=1525.0):
    vals = {"USD": usd, "JPY": jpy, "BGN": 1.9558, "CZK": 25.1, "DKK": 7.46, "GBP": gbp, "HUF": 410.2, "PLN": 4.27,
            "RON": 4.97, "SEK": 11.42, "CHF": chf, "ISK": 146.1, "NOK": 11.85, "TRY": 36.5, "AUD": aud, "BRL": 6.25,
            "CAD": 1.456, "CNY": 7.63, "HKD": 8.13, "IDR": 16950.0, "ILS": 3.85, "INR": 88.9, "KRW": krw, "MXN": 20.1,
            "MYR": 4.7, "NZD": 1.842, "PHP": 61.2, "SGD": 1.412, "THB": 35.6, "ZAR": 19.3}
    cols = HEAD.split(",")[1:]
    return d + "," + ",".join(("N/A" if c in ("CYP", "EEK", "LTL", "LVL", "MTL", "ROL", "SIT", "SKK", "HRK", "RUB", "TRL")
                               else ("" if not c else f"{vals[c]}")) for c in cols)


CSV = "\n".join([HEAD, row("2026-12-21"), row("2026-12-18", usd=1.04, jpy=163.0), row("2015-12-31", usd=1.0887, jpy=131.07),
                 row("2016-01-04", usd=1.0898, jpy=129.74)]) + "\n"           # the ECB writes newest first


def fred_fake():
    return {"EUR": [["2026-12-18", 1.0405], ["2026-12-21", 1.0452]],      # +0.02 %: fine
            "JPY": [["2026-12-21", 1 / 157.2]],                          # ECB 0.0063914 vs 0.0063613: +0.47 %, under 1 %
            "KRW": [["2026-12-21", 1 / 1400.0]],                         # -4.0 %: flagged
            "TWD": [["2026-12-19", 1 / 32.1]]}


def T(name, cond):
    global ok, fail
    if cond:
        ok += 1
        print(f"PASS {name}")
    else:
        fail += 1
        print(f"FAIL {name}")


ok = fail = 0
ecb = fx.parse_ecb_csv(CSV)
T(f"parse: 4 days, the trailing comma and N/A skipped ({len(ecb)}, {sorted(ecb['2026-12-21'])[:4]})",
  len(ecb) == 4 and "RUB" not in ecb["2026-12-21"] and "" not in ecb["2026-12-21"] and ecb["2026-12-21"]["KRW"] == 1525.0)
T("parse: a byte-order mark and Windows line ends", len(fx.parse_ecb_csv("\ufeff" + CSV.replace("\n", "\r\n"))) == 4)
try:
    fx.parse_ecb_csv("<html>blocked</html>")
    T("parse: not the ECB's CSV -> error", False)
except ValueError:
    T("parse: not the ECB's CSV -> error", True)
usd = fx.usd_per_unit(ecb)
m = usd["2026-12-21"]
T(f"USD per unit = USD per euro / units per euro (EUR {m['EUR']}, JPY {m['JPY']:.7f}, USD 1)",
  m["EUR"] == 1.045 and abs(m["JPY"] - 1.045 / 163.5) < 1e-12 and m["USD"] == 1.0)
T(f"pairs in Yahoo's convention: USDJPY = {fx.pair_rate(m, 'USDJPY=X'):.4f} (163.5 / 1.045), EURUSD = {fx.pair_rate(m, 'EURUSD=X')}",
  abs(fx.pair_rate(m, "USDJPY=X") - 163.5 / 1.045) < 1e-9 and fx.pair_rate(m, "EURUSD=X") == 1.045)
T(f"crosses from one fixing: EURGBP {fx.pair_rate(m, 'EURGBP=X'):.4f} = the ECB's own GBP per euro; AUDJPY {fx.pair_rate(m, 'AUDJPY=X'):.3f}",
  abs(fx.pair_rate(m, "EURGBP=X") - 0.829) < 1e-12 and abs(fx.pair_rate(m, "AUDJPY=X") - 163.5 / 1.665) < 1e-9)
T("a pair with a missing leg -> None", fx.pair_rate(m, "USDXXX=X") is None and fx.pair_legs("EURGBP=X") == ("EUR", "GBP"))
T(f"fixing times: the ECB 14:15 Frankfurt = {fx.fixed_at('2026-12-21', 'ecb')} in winter, {fx.fixed_at('2026-07-01', 'ecb')} in summer; "
  f"the Fed noon NY = {fx.fixed_at('2026-12-21', 'fed')}",
  fx.fixed_at("2026-12-21", "ecb") == "2026-12-21T13:15:00Z" and fx.fixed_at("2026-07-01", "ecb") == "2026-07-01T12:15:00Z"
  and fx.fixed_at("2026-12-21", "fed") == "2026-12-21T17:00:00Z")

now = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
doc, hist = fx.build(ecb, fred_fake(), now)
r = doc["rates"]
T(f"rates: the newest fixing, TRAPP2-1's shape (KRW {r['KRW']})",
  doc["latestDate"] == "2026-12-21" and set(r["KRW"]) >= {"usdPer", "perUsd", "pair", "date", "fixedAt", "src"}
  and r["KRW"]["pair"] == "USDKRW=X" and r["EUR"]["pair"] == "EURUSD=X" and abs(r["KRW"]["perUsd"] - 1525.0 / 1.045) < 1e-3
  and "USD" not in r and r["EUR"]["fixedAt"] == "2026-12-21T13:15:00Z")
T(f"TWD from the Fed's H.10 (the ECB doesn't fix it): {r.get('TWD')}",
  r["TWD"]["date"] == "2026-12-19" and abs(r["TWD"]["perUsd"] - 32.1) < 1e-6 and "H.10" in r["TWD"]["src"])
c = doc["check"]
T(f"check vs FRED H.10: EUR {c['EUR']['diffPct']} % ok, JPY {c['JPY']['diffPct']} % ok, KRW {c['KRW']['diffPct']} % flagged",
  c["EUR"]["ok"] and c["JPY"]["ok"] and c["KRW"]["ok"] is False and doc["checkFails"] == ["KRW"] and "TWD" not in c)
T(f"histories: {len(hist)} of the app's {len(fx.PAIRS)} pairs, from 2016 (the 2015 row left out), oldest first",
  len(hist) == len(fx.PAIRS) and hist["EURGBP=X"][0][0] == "2016-01-04" and [x[0] for x in hist["USDJPY=X"]] == ["2016-01-04", "2026-12-18", "2026-12-21"]
  and doc["history"]["pairs"]["USDKRW=X"]["file"] == "data/fx/history/USDKRW=X.json")
T("every pair the app lists is quoted as XYZ per ABC with both legs fixed by the ECB",
  all(fx.pair_rate(m, p) for p in fx.PAIRS))

def no_imf(have, read, now):
    return {}, []


# main: writes once, then nothing changes; a failed download leaves the files alone
tmp = Path(tempfile.mkdtemp())
fx.OUT, fx.HIST_DIR = tmp / "fx" / "official.json", tmp / "fx" / "history"
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("eurofxref-hist.csv", CSV)
zbytes = buf.getvalue()
T("fetch_ecb: the zip as the ECB serves it", fx.fetch_ecb(get=lambda url: zbytes, tries=1)["2026-12-21"]["USD"] == 1.045)
rc = fx.main(ecb_fetch=lambda: fx.fetch_ecb(get=lambda url: zbytes, tries=1), fred_fetch=fred_fake, now=now,
             imf_fetch=no_imf)
files = sorted(p.name for p in fx.HIST_DIR.iterdir())
h = json.loads((fx.HIST_DIR / "AUDJPY=X.json").read_text())
T(f"main: official.json + {len(files)} history files; AUDJPY=X reads like a book's history ({h['history'][-1]})",
  rc == 0 and fx.OUT.exists() and len(files) == len(fx.PAIRS) and h["ticker"] == "AUDJPY=X" and isinstance(h["history"][0], list))
before = fx.OUT.read_text()
fx.main(ecb_fetch=lambda: fx.fetch_ecb(get=lambda url: zbytes, tries=1), fred_fetch=fred_fake,
        now=datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc), imf_fetch=no_imf)
T("main again with the same fixing: official.json untouched (asOf alone doesn't count)", fx.OUT.read_text() == before)


def boom():
    raise RuntimeError("ECB reference rates not read: URLError")


T("main: the ECB unreachable -> exit 0, yesterday's files kept", fx.main(ecb_fetch=boom, fred_fetch=fred_fake) == 0
  and fx.OUT.read_text() == before)
T("main: FRED unreachable -> the rates still written, no check",
  fx.main(ecb_fetch=lambda: fx.parse_ecb_csv(CSV.replace("2026-12-21,1.045", "2026-12-22,1.046", 1)),
          fred_fetch=lambda: (_ for _ in ()).throw(RuntimeError("FRED down")), imf_fetch=no_imf) == 0
  and json.loads(fx.OUT.read_text())["latestDate"] == "2026-12-22" and json.loads(fx.OUT.read_text())["check"] == {})

# ---------------------------------------------------------------------------------------- z310: the riyal from the IMF
def page(title, first, rest, sar, extra=""):
    """The IMF's monthly page as it is laid out: two tables, dates 'December 01,<br>2026', 'NA' where nothing was reported."""
    def tab(days, vals):
        return ("<table><tr><th>Currency</th>" + "".join(f"<th nowrap>{d.rsplit(' ', 1)[0]}<br>{d.rsplit(' ', 1)[1]}</th>" for d in days) + "</tr>"
                + "<tr><td>Indonesian rupiah</td>" + "".join("<td>18,347.000000</td>" for _ in days) + "</tr>"
                + "<tr><td>U.K. pound <sup>(1)</sup></td>" + "".join("<td>1.250000</td>" for _ in days) + "</tr>"
                + "<tr><td align=left>Saudi Arabian riyal&nbsp;</td>" + "".join(f"<td>{v}</td>" for v in vals) + "</tr></table>")
    return f"<html><table><tr><td><h2>{title}</h2>{tab(first, sar[:len(first)])}{tab(rest, sar[len(first):])}{extra}</td></tr></table></html>"


DEC = page("Representative Exchange Rates for Selected Currencies for December 2026",
           ["December 01, 2026", "December 03, 2026", "December 04, 2026"], ["December 23, 2026", "December 24, 2026"],
           ["3.750000", "3.750000", "NA", "3.750000", "3.750000"])
got, days = fx.parse_imf_month(DEC)
T(f"IMF page: the riyal over both tables, NA (a Friday) left out ({got['SAR']})",
  got == {"SAR": {"2026-12-01": 3.75, "2026-12-03": 3.75, "2026-12-23": 3.75, "2026-12-24": 3.75}} and len(days) == 5)
got, _ = fx.parse_imf_month(DEC, {"IDR": "Indonesian rupiah", "GBP": "U.K. pound"})
T(f"IMF page: thousands separators; (1) = quoted as USD per unit, turned round ({got['IDR']['2026-12-01']}, {got['GBP']['2026-12-01']})",
  got["IDR"]["2026-12-01"] == 18347.0 and abs(got["GBP"]["2026-12-01"] - 0.8) < 1e-12)
TSV = "Representative Exchange Rates\r\n\r\nCurrency\tDecember 01, 2026\tDecember 02, 2026\r\nSaudi Arabian riyal\t3.750000\t\r\n"
T("IMF page: its tab-separated copy reads the same", fx.parse_imf_month(TSV) == ({"SAR": {"2026-12-01": 3.75}}, ["2026-12-01", "2026-12-02"]))
T("IMF page: a refusal page has no dates", fx.parse_imf_month("<html><h1>Access Denied</h1></html>") == ({}, []))
at = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)
ms = fx.imf_months(set(), at)
T(f"months: the first run asks for every month since 2016 ({len(ms)}), later runs for this one, the last and any gap",
  len(ms) == 132 and ms[0] == (2026, 12) and ms[-1] == (2016, 1)
  and fx.imf_months({f"{y}-{m:02d}" for y, m in ms} - {"2020-05"}, at) == [(2026, 12), (2026, 11), (2020, 5)])
asked = []


def imf_get(url):
    asked.append(url)
    if "SelectDate=2026-12-26" in url:
        return DEC.encode()
    if "SelectDate=2026-11-30" in url:
        return page("November", ["November 02, 2026"], ["November 30, 2026"], ["3.750000", "3.750000"]).encode()
    raise OSError("HTTP Error 403: Forbidden")


have = {"SAR": [["2026-10-29", 3.75], ["2026-12-01", 3.7]]}
rows, read = fx.fetch_imf(have, ["2026-10"], at, get=imf_get, pause=0)
T(f"fetch: what's on file is kept, a corrected day replaced, a refusal ends the run after {fx.IMF_GIVE_UP} pages ({len(asked)} asked)",
  rows["SAR"][0] == ["2026-10-29", 3.75] and dict(map(tuple, rows["SAR"]))["2026-12-01"] == 3.75 and rows["SAR"][-1] == ["2026-12-24", 3.75]
  and read == ["2026-10", "2026-11", "2026-12"] and len(asked) == 2 + fx.IMF_GIVE_UP)
n0 = len(asked)
rows0, read0 = fx.fetch_imf(have, ["2026-10"], at, get=imf_get, pause=0, seconds=-1)
T("fetch: past its share of the run's time it asks for nothing more - what's on file stays, the rest comes next run",
  len(asked) == n0 and rows0 == have and read0 == ["2026-10"])
T("fetch: no date after today is asked for", not any("2026-12-31" in u for u in asked))
doc, hist = fx.build(ecb, fred_fake(), now, rows)
r = doc["rates"]["SAR"]
T(f"the riyal's rate: {r}", r["perUsd"] == 3.75 and abs(r["usdPer"] - 1 / 3.75) < 1e-8 and r["pair"] == "USDSAR=X" and r["date"] == "2026-12-24"
  and r["fixedAt"] == "2026-12-24T09:00:00Z" and r["prev"] == {"date": "2026-12-23", "perUsd": 3.75} and "Saudi Central Bank" in r["src"])
T("its history is units per dollar, oldest first, and it's checked against the peg",
  hist["USDSAR=X"][0] == ["2026-10-29", 3.75] and doc["history"]["pairs"]["USDSAR=X"]["file"] == "data/fx/history/USDSAR=X.json"
  and doc["check"]["SAR"]["ok"] and doc["checkFails"] == ["KRW"] and doc["latestDate"] == "2026-12-21")
bad, _ = fx.build(ecb, {}, now, {"SAR": [["2026-12-23", 3.75], ["2026-12-24", 3.6375]]})
T(f"3 % off the peg (Yahoo's 12-24 close) is flagged ({bad['check']['SAR']['diffPct']} %)", bad["checkFails"] == ["SAR"])


def zip_ecb():
    return fx.fetch_ecb(get=lambda url: zbytes, tries=1)


fx.main(ecb_fetch=zip_ecb, fred_fetch=fred_fake, now=now, imf_fetch=lambda h, r, n: (rows, read))
f = json.loads((fx.HIST_DIR / "USDSAR=X.json").read_text())
T(f"main: USDSAR=X.json beside the others ({f['src']})", f["ticker"] == "USDSAR=X" and f["monthsRead"] == read and f["history"] == rows["SAR"]
  and fx.imf_on_file() == ({"SAR": rows["SAR"]}, read))
fx.main(ecb_fetch=zip_ecb, fred_fetch=fred_fake, now=now, imf_fetch=lambda h, r, n: (_ for _ in ()).throw(RuntimeError("down")))
T("main: the IMF down -> the last riyal rate stays, dated", json.loads(fx.OUT.read_text())["rates"]["SAR"]["date"] == "2026-12-24"
  and json.loads((fx.HIST_DIR / "USDSAR=X.json").read_text()) == f)

wf = (ROOT / ".github" / "workflows" / "fx.yml").read_text(encoding="utf-8")
T("fx.yml: self-test first, then the pipeline, commits data/fx only",
  wf.index("python tests/test_fx_official.py") < wf.index("python pipeline/fx_official.py") and "git add -A data/fx" in wf)
shutil.rmtree(tmp)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
