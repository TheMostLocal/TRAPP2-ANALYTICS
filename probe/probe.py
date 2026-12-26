# scratch (Claude Duet, 12-26): read the public schedules and Finnhub's fresh earnings calendar once; removed before the PR is ready
import json, sys, time, urllib.request, urllib.parse
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, "pipeline")
OUT = Path("probe/out"); OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept": "text/html,application/json,text/calendar,*/*", "Accept-Language": "en-US,en;q=0.9"}
def get(name, url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
            b = r.read(); (OUT / name).write_bytes(b); print(name, r.status, len(b), r.headers.get("Content-Type"))
    except Exception as e:
        print(name, "FAILED", e)
get("fomc.html", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
get("sep.html", "https://www.federalreserve.gov/monetarypolicy/fomcprojtabl20261209.htm")
get("bls.ics", "https://www.bls.gov/schedule/news_release/bls.ics")
get("bls_cpi.html", "https://www.bls.gov/schedule/news_release/cpi.htm")
get("bls_2027.html", "https://www.bls.gov/schedule/2027/home.htm")
get("bea.json", "https://apps.bea.gov/API/signup/release_dates.json")
get("bea_next.html", "https://www.bea.gov/news/schedule/next-year")
get("nyse.html", "https://www.nyse.com/markets/hours-calendars")
B = "https://gixshznhazbnsnwzmyrr.supabase.co/storage/v1/object/public/mirror/TRAPP2-1/main/data"
get("monitor.json", B + "/fed/monitor.json")
import fetch_earnings as fe
today = date.today()
cal = fe.finnhub_calendar(today, today + timedelta(days=66))
if cal:
    (OUT / "finnhub.json").write_text(json.dumps({t: [{k: r.get(k) for k in ("date", "hour", "epsEstimate", "epsActual", "year", "quarter")} for r in v] for t, v in cal.items()}, separators=(",", ":")))
    print("finnhub", len(cal))
try:
    import yfinance as yf
    uni = json.load(open("data/earnings/universe.json")); c = json.load(open("data/earnings/calendar.json"))["tickers"]
    sp = sorted(m["ticker"] for m in uni["indices"]["SPY"]["members"])
    names = [t for t in sp if ((c.get(t) or {}).get("next") or {}).get("date", "9") <= "2027-02-05"]
    out, bad = {}, 0
    for t in names:
        try:
            i = yf.Ticker(t).get_info() or {}
            out[t] = {k: i.get(k) for k in ("earningsTimestamp", "earningsTimestampStart", "earningsTimestampEnd", "isEarningsDateEstimate", "earningsCallTimestampStart")}
        except Exception as e:
            bad += 1
            if bad > 25 and not out: raise
        time.sleep(0.15)
    (OUT / "yahoo.json").write_text(json.dumps(out)); print("yahoo", len(out), "of", len(names), "failed", bad)
except Exception as e:
    print("yahoo FAILED", e)
