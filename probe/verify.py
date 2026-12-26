# scratch (Claude Duet, 12-26): run the three changed pipelines on live data once; outputs go to probe/out, not data/
import json, os, shutil, subprocess, sys
from pathlib import Path
O = Path("probe/out"); O.mkdir(parents=True, exist_ok=True)
def run(*a, **e):
    print("$", *a, flush=True); print(subprocess.run([sys.executable, *a], env=dict(os.environ, **e), capture_output=True, text=True).stdout[-6000:], flush=True)
run("pipeline/macro_calendar.py"); shutil.copy("data/macro/calendar.json", O / "calendar.json")
run("pipeline/market_wrap.py"); shutil.copy("data/wrap/latest.json", O / "wrap.json")
run("pipeline/fetch_earnings.py", EARNINGS_YAHOO_WITH_FINNHUB="0", EARNINGS_NEXT_MAX="600", EARNINGS_PAUSE="0.1"); run("pipeline/build_earnings_season.py")
shutil.copy("data/earnings/calendar.json", O / "earnings_calendar.json")
