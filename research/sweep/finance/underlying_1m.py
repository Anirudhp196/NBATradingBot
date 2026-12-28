"""Yahoo Finance 1-minute bars for the last ~29 days (the most Yahoo serves at that interval), 7 days a call.
Usage: python3 research/sweep/finance/underlying_1m.py NAME [NAME ...]   (names as in underlying.py's YAHOO map)
Writes research/sweep/finance/data/u_NAME_1m.json.gz = {"t": [bar START ts...], "c": [close...]}.
Used to locate the minute a 15-minute market actually settles on (settlement.py)."""
import gzip
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as K  # noqa: E402
from underlying import END, YAHOO, DATA  # noqa: E402

for name in sys.argv[1:]:
    out = {}
    start = END - 29 * 86400
    t = start
    while t < END:
        e = min(t + 7 * 86400, END)
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(YAHOO[name])}?"
               f"period1={t}&period2={e}&interval=1m&includePrePost=false")
        try:
            r = K.get(url)["chart"]["result"][0]
            for ts, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0]["close"]):
                if c is not None and ts % 60 == 0:
                    out[int(ts)] = float(c)
        except Exception as ex:
            print(name, "chunk failed", t, ex)
        t = e
    ks = sorted(out)
    with gzip.open(os.path.join(DATA, f"u_{name}_1m.json.gz"), "wt") as fh:
        json.dump({"t": ks, "c": [out[k] for k in ks]}, fh)
    print(name, len(ks), "1-minute bars")
