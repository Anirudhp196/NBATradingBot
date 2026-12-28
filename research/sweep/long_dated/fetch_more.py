"""Step 2b (optional): a second, larger historical sample for the long-dated categories (elections, politics, science
and technology, companies, world, health, social, transportation), added to quotes.json.gz. Reads only.

Same quotes as fetch_quotes.py (one /historical candle call per market, hourly over the last 32 d), markets not
already quoted, whole events at random, at most EV_CAP an event and SERIES_CAP a series, BUDGET in all, random order.
Also retries the historical tickers fetch_quotes.py skipped because they contain characters that need escaping.

  BUDGET=600 /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 research/sweep/long_dated/fetch_more.py
  SERIES=KXVOTEPRIMARY,KXPRIMARYMOV SERIES_CAP=260 EV_CAP=6 BUDGET=480 ... (the primaries pass used for the elections
  check in RESULTS.md)
"""
import gzip
import json
import os
import sys
import time
import urllib.parse

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_quotes as F  # noqa: E402

BUDGET = int(os.environ.get("BUDGET", "600"))
SERIES_CAP, EV_CAP = int(os.environ.get("SERIES_CAP", "12")), int(os.environ.get("EV_CAP", "4"))
ONLY = [s for s in os.environ.get("SERIES", "").split(",") if s]   # e.g. SERIES=KXVOTEPRIMARY,KXPRIMARYMOV
CATS = {"Elections", "Politics", "Science and Technology", "Companies", "World", "Health", "Social", "Transportation"}


def hist_candles(ticker, start, end):
    return K.kalshi(f"/historical/markets/{urllib.parse.quote(ticker, safe='')}/candlesticks", start_ts=int(start),
                    end_ts=int(end), period_interval=60).get("candlesticks", [])


def main():
    path = os.path.join(HERE, "quotes.json.gz")
    with gzip.open(path, "rt") as f:
        have = {m["ticker"]: m for m in json.load(f)}
    with gzip.open(os.path.join(HERE, "markets.json.gz"), "rt") as f:
        ms = json.load(f)
    ok = [m for m in ms if m.get("result") in ("yes", "no") and float(m.get("volume_fp") or 0) > 0
          and m.get("close_time") and m["hist"]]
    for m in ok:
        m["_close"] = K.ts(m["close_time"])
    first = F.sample_hist(ok)                                   # fetch_quotes.py's sample (same seed)
    retry = [m for m in first if m["ticker"] not in have]
    pool = [m for m in ok if (m["series"] in ONLY if ONLY else m["category"] in CATS) and m["ticker"] not in have]
    more = F.sample_hist(pool, seed=13, cap_of=lambda s: SERIES_CAP, ev_cap_of=lambda s: EV_CAP, budget=BUDGET)
    todo = retry + [m for m in more if m["ticker"] not in {r["ticker"] for r in retry}]
    print(f"have {len(have)}; retry {len(retry)}; new {len(todo) - len(retry)}", flush=True)
    t0 = time.time()
    for i, m in enumerate(todo):
        try:
            c = hist_candles(m["ticker"], m["_close"] - 32 * 86400 - 7200, m["_close"])
        except Exception as e:
            print("skip", m["ticker"], e, flush=True)
            continue
        have[m["ticker"]] = dict(m, q=F.horizon_quotes(c, None, m["_close"]), extra=True)
        if i % 100 == 0 or i == len(todo) - 1:
            print(f"{i}/{len(todo)} {time.time() - t0:.0f}s", flush=True)
            with gzip.open(path + ".tmp", "wt") as f:
                json.dump(list(have.values()), f)
            os.replace(path + ".tmp", path)
    print("saved", len(have))


if __name__ == "__main__":
    main()
