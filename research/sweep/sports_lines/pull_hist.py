"""Hourly candles for a random sample of settled MLB markets from Kalshi's /historical (one market per call, slow).

MLB's season ended before /markets' ~55-day window, so its markets are only in /historical, where candles come one
market per request. Sample: SAMPLE[series] games drawn at random (seed 1) from both seasons in /historical, one market per game (for spreads and
totals one random strike among those listed an hour or more before the start). Start = the ET time in the ticker
(26OCT282000 = 20:00 ET), see pull_candles.mlb_ticker_start. Saves data/hist_quotes.json in quotes.json's format.

Run from the project folder:  python3 research/sweep/sports_lines/pull_hist.py
"""
import collections
import json
import os
import random
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402
from download import DATA  # noqa: E402
from pull_candles import OFFSETS, mlb_ticker_start, settled_value  # noqa: E402

H = 3600
# Kalshi answered about one call every 6 s on 2026-12-25 (ten helpers sharing the IP), so the sample is small;
# first-5-innings and team-total series were left out.
SAMPLE = {"KXMLBGAME": 250, "KXMLBTOTAL": 120, "KXMLBSPREAD": 60, "KXMLBRFI": 100}


def main():
    path = os.path.join(DATA, "hist_quotes.json")
    quotes = json.load(open(path)) if os.path.exists(path) else {}
    rnd = random.Random(1)
    todo = []
    for s, n in SAMPLE.items():
        p = os.path.join(DATA, f"{s}_markets.json")
        if not os.path.exists(p):
            print(s, "no market file")
            continue
        evs = collections.defaultdict(list)
        for m in json.load(open(p)):
            suffix = m["event_ticker"].split("-", 1)[1]
            st = mlb_ticker_start(suffix)
            if st and settled_value(m) is not None and m.get("open_time") and K.ts(m["open_time"]) <= st - H:
                evs[suffix].append((st, m["ticker"]))
        keys = sorted(evs)
        pick = rnd.sample(keys, min(n, len(keys)))
        print(f"{s}: {len(keys)} games with a market listed 1 h+ before the start; sampling {len(pick)}", flush=True)
        for k in pick:
            todo.append(rnd.choice(sorted(evs[k])))
    todo = [x for x in todo if x[1] not in quotes]
    t0 = time.time()
    for i, (st, tk) in enumerate(todo):
        try:
            c = K.hist_candles(tk, st - 26 * H, st)
        except Exception as e:                       # one market lost, not the run
            print("  failed", tk, e, flush=True)
            continue
        q = {}
        for h in OFFSETS:
            r = K.quote_at(c, st - h * H)
            if r and r[2] > st - h * H - 2 * H:
                q[h] = r
        vol = sum(float(x.get("volume_fp") or x.get("volume") or 0) for x in c if st - 24 * H < x["end_period_ts"] <= st)
        quotes[tk] = {"start": st, "q": q, "vol": vol}
        if i % 50 == 0 or i == len(todo) - 1:
            json.dump(quotes, open(path + ".tmp", "w"))
            os.replace(path + ".tmp", path)
            print(f"  {i + 1}/{len(todo)}, {time.time() - t0:.0f} s", flush=True)
    json.dump(quotes, open(path + ".tmp", "w"))
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()
