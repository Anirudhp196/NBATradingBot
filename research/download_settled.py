"""Download every settled market in a Kalshi series, e.g.  python3 download_settled.py KXNBAPTS
Then: python3 pull_pregame.py KXNBAPTS && python3 calib2.py KXNBAPTS   (run from this folder)"""
import json, sys, time
from kget import BASE, get

ser = sys.argv[1]
out, cur = [], ""
while True:
    d = get(f"{BASE}/markets?series_ticker={ser}&status=settled&limit=1000" + (f"&cursor={cur}" if cur else ""))
    out += d.get("markets", [])
    cur = d.get("cursor")
    time.sleep(0.5)
    if not cur:
        break
json.dump(out, open(f"{ser}_settled.json", "w"))
print(ser, len(out), "settled markets")
