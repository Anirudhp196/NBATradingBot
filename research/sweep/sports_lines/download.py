"""Settled Kalshi game-line and NFL prop markets (US leagues), compact copy in data/{series}_markets.json.

Recent markets (/markets, about 55 days back from 2026-12-25) for every series below; MLB's season is over, so MLB
series come from /historical (only the market list here; candles for a sample in pull_hist.py).

Run from the project folder:  python3 research/sweep/sports_lines/download.py [SERIES ...]
"""
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
MAX_CLOSE = int(K.ts("2026-12-25T05:00:00Z"))   # fixed end so reruns read the same cached pages

RECENT = [
    # game winner / spread / total, six leagues
    "KXNFLGAME", "KXNFLSPREAD", "KXNFLTOTAL", "KXNCAAFGAME", "KXNCAAFSPREAD", "KXNCAAFTOTAL",
    "KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL", "KXNHLGAME", "KXNHLSPREAD", "KXNHLTOTAL",
    "KXNCAAMBGAME", "KXNCAAMBSPREAD", "KXNCAAMBTOTAL",
    # team totals and first halves with some volume
    "KXNFLTEAMTOTAL", "KXNCAAFTEAMTOTAL", "KXNBATEAMTOTAL", "KXNFL1HSPREAD", "KXNFL1HTOTAL", "KXNCAAF1HSPREAD",
    "KXNCAAF1HTOTAL", "KXNBA1HSPREAD", "KXNBA1HTOTAL", "KXNCAAMB1HSPREAD", "KXNCAAMB1HTOTAL",
    # NFL player props
    "KXNFLTD", "KXNFLANYTD", "KXNFLFIRSTTD", "KXNFL2TD", "KXNFLRECYDS", "KXNFLRSHYDS", "KXNFLPASSYDS", "KXNFLREC",
    "KXNFLPASSTDS",
]
HIST = ["KXMLBGAME", "KXMLBTOTAL", "KXMLBSPREAD", "KXMLBRFI"]   # first-5-innings and team totals left out (request budget)
KEEP = ["ticker", "event_ticker", "open_time", "occurrence_datetime", "expected_expiration_time", "close_time",
        "result", "settlement_value_dollars", "yes_sub_title", "no_sub_title", "floor_strike", "strike_type",
        "volume_fp", "title"]


def pull(series, hist):
    path = os.path.join(DATA, f"{series}_markets.json")
    if os.path.exists(path):
        return json.load(open(path))
    if hist:
        ms, cur = [], None
        while True:
            d = K.kalshi("/historical/markets", series_ticker=series, limit=1000, cursor=cur)
            ms += [dict(m, _hist=True) for m in d.get("markets", [])]
            cur = d.get("cursor")
            if not cur or not d.get("markets"):
                break
    else:
        ms = K.settled(series, max_close_ts=MAX_CLOSE, hist=False)
    out = [dict({k: m.get(k) for k in KEEP}, _hist=bool(m.get("_hist"))) for m in ms]
    os.makedirs(DATA, exist_ok=True)
    json.dump(out, open(path, "w"))
    return out


if __name__ == "__main__":
    want = sys.argv[1:] or RECENT + HIST
    for s in want:
        ms = pull(s, s in HIST)
        res = sum(1 for m in ms if m["result"] in ("yes", "no"))
        evs = len({m["event_ticker"] for m in ms})
        closes = sorted(m["close_time"] for m in ms if m.get("close_time"))
        print(f"{s:18} markets {len(ms):6}  settled yes/no {res:6}  events {evs:5}  "
              f"close {closes[0][:10] if closes else '-'} .. {closes[-1][:10] if closes else '-'}", flush=True)
