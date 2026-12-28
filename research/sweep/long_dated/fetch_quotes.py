"""Step 2: YES bid/ask at fixed horizons before each sampled market's close (reads only, public endpoints).

Horizons (before close_time, the actual close): 1 h, 1 d (hourly candles), 3 d, 7 d, 30 d (the last candle ending at
or before the 05:00 UTC daily boundary at or before close - h, so recent and historical markets are quoted alike).

- Recent markets (in /markets): up to RECENT_CAP a series (whole events at random), batched 100 tickers a call (hourly over the last 50 h, daily over the last
  33 d; Kalshi caps a call at 10,000 candles in all).
- Historical markets (/historical): one call each (hourly over the last 32 d + 2 h), so they are sampled: whole events
  drawn at random within each series, at most EV_CAP markets an event and SERIES_CAP a series (DATA_EV_CAP and
  DATA_CAPS for the data-release series), HIST_BUDGET in all, fetched in random order.

Output research/sweep/long_dated/quotes.json.gz: one record per market with {h: [bid, ask, candle_end]}.
Rerunning is free: every response is cached on disk by research/sweep/common.py.
"""
import gzip
import json
import os
import random
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
HORIZONS = {"1h": 3600, "1d": 86400, "3d": 3 * 86400, "7d": 7 * 86400, "30d": 30 * 86400}
HOURLY = ("1h", "1d")
HIST_BUDGET = int(os.environ.get("HIST_BUDGET", "1200"))   # one request each; ~0.15-0.3 requests/s were ours
RECENT_CAP, RECENT_EV_CAP = 500, 40     # recent markets per series / per event (whole events at random)
SERIES_CAP, EV_CAP = 3, 3               # historical, long-dated series: a few markets from each of many series
DATA_EV_CAP = 6                         # historical data-release series: random strikes from many events
DATA_CAPS = {"KXFEDDECISION": 150, "KXFED": 30, "KXCPIYOY": 48, "KXCPI": 36, "KXPAYROLLS": 48, "KXU3": 30,
             "KXGDP": 42, "KXJOBLESSCLAIMS": 24, "KXAAAGASD": 30, "KXAAAGASW": 24, "KXAAAGASM": 24, "KXCPICORE": 18,
             "KXCPICOREYOY": 18, "KXTRUMPAPPROVE": 0}
DATA_OTHER_CAP = 8
sys.path.insert(0, HERE)
from collect_markets import DATA_SERIES  # noqa: E402


def day_floor(t):
    """Latest 05:00 UTC boundary at or before t (Kalshi's daily candles end there)."""
    return t - ((t - 5 * 3600) % 86400)


def horizon_quotes(hourly, daily, close):
    out = {}
    for h, s in HORIZONS.items():
        if h in HOURLY:
            q = K.quote_at(hourly, close - s)
        else:
            q = K.quote_at(daily if daily is not None else hourly, day_floor(close - s))
        if q and q[0] is not None and q[1] is not None:
            out[h] = [q[0], q[1], q[2]]
    return out


def sample_hist(ms, seed=11, cap_of=None, ev_cap_of=None, budget=None):
    """Whole events at random within each series, a random subset of each event's markets, then shuffled (so a run
    stopped early is still a fair subsample)."""
    rnd = random.Random(seed)
    by_series = {}
    for m in ms:
        by_series.setdefault(m["series"], {}).setdefault(m["event_ticker"], []).append(m)
    picked = []
    for s in sorted(by_series):
        data = s in DATA_SERIES or s in DATA_CAPS
        cap = cap_of(s) if cap_of else (DATA_CAPS.get(s, DATA_OTHER_CAP) if data else SERIES_CAP)
        ev_cap = ev_cap_of(s) if ev_cap_of else (DATA_EV_CAP if data else EV_CAP)
        evs = sorted(by_series[s].items())
        rnd.shuffle(evs)
        got = []
        for _, xs in evs:
            xs = sorted(xs, key=lambda m: m["ticker"])
            rnd.shuffle(xs)
            got.extend(xs[:ev_cap])
            if len(got) >= cap:
                break
        picked.extend(got[:cap])
    rnd.shuffle(picked)
    budget = HIST_BUDGET if budget is None else budget
    return picked[:budget]


def batches(ms, window_s, period_s, limit=9500):
    """Groups of up to 100 markets sorted by close whose shared range stays under Kalshi's candle cap."""
    ms = sorted(ms, key=lambda m: m["_close"])
    cur = []
    for m in ms:
        trial = cur + [m]
        span = (trial[-1]["_close"] - trial[0]["_close"] + window_s) / period_s + 2
        if cur and (len(trial) > 100 or span * len(trial) > limit):
            yield cur
            cur = [m]
        else:
            cur = trial
    if cur:
        yield cur


def main():
    with gzip.open(os.path.join(HERE, "markets.json.gz"), "rt") as f:
        ms = json.load(f)
    ok = [m for m in ms if m.get("result") in ("yes", "no") and m.get("market_type", "binary") == "binary"
          and float(m.get("volume_fp") or 0) > 0 and m.get("close_time")]
    for m in ok:
        m["_close"] = K.ts(m["close_time"])
    recent = sample_hist([m for m in ok if not m["hist"]], seed=12, cap_of=lambda s: RECENT_CAP,
                         ev_cap_of=lambda s: RECENT_EV_CAP, budget=10 ** 9)
    hist = sample_hist([m for m in ok if m["hist"]])
    print(f"{len(ms)} listed, {len(ok)} binary yes/no traded; recent {len(recent)}, historical sampled {len(hist)}",
          flush=True)
    out = {}
    path = os.path.join(HERE, "quotes.json.gz")
    t0 = time.time()
    # recent: hourly then daily, batched
    hourly, daily = {}, {}
    for i, b in enumerate(batches(recent, 50 * 3600, 3600)):
        c = K.candles([m["ticker"] for m in b], b[0]["_close"] - 50 * 3600, b[-1]["_close"], period=60)
        hourly.update(c)
        if i % 20 == 0:
            print(f"recent hourly batch {i} {time.time() - t0:.0f}s", flush=True)
    for i, b in enumerate(batches(recent, 33 * 86400, 86400)):
        c = K.candles([m["ticker"] for m in b], b[0]["_close"] - 33 * 86400, b[-1]["_close"], period=1440)
        daily.update(c)
        if i % 20 == 0:
            print(f"recent daily batch {i} {time.time() - t0:.0f}s", flush=True)
    for m in recent:
        q = horizon_quotes(hourly.get(m["ticker"]), daily.get(m["ticker"]), m["_close"])
        out[m["ticker"]] = dict(m, q=q)
    for i, m in enumerate(hist):
        try:
            c = K.hist_candles(m["ticker"], m["_close"] - 32 * 86400 - 7200, m["_close"], period=60)
        except Exception as e:
            print("skip", m["ticker"], e, flush=True)
            continue
        out[m["ticker"]] = dict(m, q=horizon_quotes(c, None, m["_close"]))
        if i % 100 == 0:
            print(f"hist {i}/{len(hist)} {time.time() - t0:.0f}s", flush=True)
            with gzip.open(path + ".tmp", "wt") as f:
                json.dump(list(out.values()), f)
            os.replace(path + ".tmp", path)
    with gzip.open(path + ".tmp", "wt") as f:
        json.dump(list(out.values()), f)
    os.replace(path + ".tmp", path)
    print("saved", len(out), f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
