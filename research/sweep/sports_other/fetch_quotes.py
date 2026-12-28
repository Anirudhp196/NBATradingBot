"""Step 3: the YES bid/ask of the last hourly candle ending at or before each horizon, for every recently settled
in-scope market. Events (games, matches, fights, races, golf rounds): 1 h and 24 h before the start (milestone start
time). Futures (season-long outrights, awards): 30 d, 7 d and 1 d before the event's close. Candles are fetched 100
markets a call and not cached raw (too large); the compact result data/quotes.json is resumable:
{ticker: {horizon: [bid, ask, candle_end_ts, candle_volume]}} (an empty list = no candle before the horizon).
Usage: python3 research/sweep/sports_other/fetch_quotes.py [max_calls] [series ...] [--cap N] [--hz 1h,24h]
(--cap: at most about N markets per series, by a fixed hash sample of events; --hz: only these horizons)"""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import classify as C

OUT = os.path.join(C.DATA, "quotes.json")
H_EVENT = {"1h": 3600, "24h": 86400}
H_FUT = {"30d": 30 * 86400, "7d": 7 * 86400, "1d": 86400}
MAX_MARKETS = 6000         # larger series (eSoccer: 75,000 markets in 53 days) keep a fixed hash sample of events


def sample_every(ms, cap=None):
    """Keep every N-th event (by hash of the event ticker) so that a series contributes about `cap` markets."""
    cap = cap or MAX_MARKETS
    return -(-len(ms) // cap) if len(ms) > cap else 1


def todo_items(inv, anc, quotes, only=None, cap=None, horizons=None):
    """(ticker, horizon, t) still to fetch: market open a full hour before t and not yet closed at t."""
    import hashlib
    items = []
    for ser, ms in inv.items():
        if only and ser not in only:
            continue
        every = sample_every(ms, cap)
        for m in ms:
            if every > 1 and int(hashlib.md5(m["event_ticker"].encode()).hexdigest(), 16) % every:
                continue
            a = anc.get(m["ticker"])
            if not a:
                continue
            kind, at, _ = a
            hs = H_EVENT if kind == "event" else H_FUT
            o, c = K.ts(m["open_time"]), K.ts(m["close_time"])
            for h, d in hs.items():
                if horizons and h not in horizons:
                    continue
                t = at - d
                if o + 3600 > t or c <= t:
                    continue
                if h in quotes.get(m["ticker"], {}):
                    continue
                items.append((m["ticker"], h, t))
    return items


def batches(items, span=12 * 3600, lookback=6 * 3600):
    """Groups of <= 100 distinct tickers whose horizon times lie within `span`; window [min t - lookback, max t]."""
    items.sort(key=lambda x: x[2])
    i = 0
    while i < len(items):
        grp = [items[i]]
        j = i + 1
        while j < len(items) and items[j][2] - items[i][2] <= span and len({g[0] for g in grp} | {items[j][0]}) <= 100:
            if items[j][0] not in {g[0] for g in grp}:
                grp.append(items[j])
            else:
                break        # same ticker twice (other horizon): next batch
            j += 1
        i = j
        yield grp


def main():
    args = sys.argv[1:]
    cap = int(args[args.index("--cap") + 1]) if "--cap" in args else None
    hz = set(args[args.index("--hz") + 1].split(",")) if "--hz" in args else None
    args = [a for i, a in enumerate(args) if not a.startswith("--") and not (i and args[i - 1].startswith("--"))]
    max_calls = int(args[0]) if args else 10 ** 9
    only = set(args[1:]) or None
    inv, mil = C.load()
    anc, _ = C.anchors(inv, mil)
    quotes = json.load(open(OUT)) if os.path.exists(OUT) else {}
    items = todo_items(inv, anc, quotes, only, cap, hz)
    print(len(items), "quotes to fetch", flush=True)
    calls, t0 = 0, time.time()
    for grp in batches(items):
        lo = min(g[2] for g in grp) - 6 * 3600
        hi = max(g[2] for g in grp) + 1
        try:
            cs = K.candles([g[0] for g in grp], lo, hi, 60, ttl=0)
        except Exception as e:
            print("fail", e, flush=True)
            time.sleep(5)
            continue
        calls += 1
        for tk, h, t in grp:
            q = K.quote_at(cs.get(tk, []), t)
            vol = None
            if q:
                c = [x for x in cs[tk] if x["end_period_ts"] == q[2]][0]
                vol = float(c.get("volume_fp") or 0)
            quotes.setdefault(tk, {})[h] = [q[0], q[1], q[2], vol] if q else []
        if calls % 25 == 0:
            json.dump(quotes, open(OUT, "w"))
            print(calls, "calls", len(quotes), "markets", round(time.time() - t0), "s", flush=True)
        if calls >= max_calls:
            break
    json.dump(quotes, open(OUT, "w"))
    print("done", calls, "calls", len(quotes), "markets")


if __name__ == "__main__":
    main()
