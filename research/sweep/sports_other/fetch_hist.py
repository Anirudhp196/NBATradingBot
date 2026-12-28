"""Step 3b: markets settled before Kalshi's historical cutoff (~2026-11-01), one market per candle call, so only for
chosen series: the 2026 World Cup, WNBA, and season-long futures. Same horizons and output format as fetch_quotes.py,
written to data/quotes_hist.json; the markets themselves go to data/inventory_hist.json.
Usage: python3 research/sweep/sports_other/fetch_hist.py SERIES [SERIES ...]
       (add --every N to keep every N-th event of a series, --max N to stop after N candle calls)"""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import classify as C
import inventory as I
from fetch_quotes import H_EVENT, H_FUT

INV = os.path.join(C.DATA, "inventory_hist.json")
OUT = os.path.join(C.DATA, "quotes_hist.json")


def main():
    args = sys.argv[1:]
    every = int(args[args.index("--every") + 1]) if "--every" in args else 1
    maxc = int(args[args.index("--max") + 1]) if "--max" in args else 10 ** 9
    series = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or not args[i - 1].startswith("--"))]
    inv = json.load(open(INV)) if os.path.exists(INV) else {}
    quotes = json.load(open(OUT)) if os.path.exists(OUT) else {}
    mil = json.load(open(os.path.join(C.DATA, "milestones.json")))
    calls, t0 = 0, time.time()
    for ser in series:
        if ser not in inv:
            ms = [m for m in K.settled(ser, hist=True) if m.get("_hist") and m.get("result") in ("yes", "no")]
            inv[ser] = [I.compact(m) for m in ms]
            json.dump(inv, open(INV, "w"))
        ms = inv[ser]
        if every > 1:
            import analyze as A
            ms = A.thin(ms, every)
        anc, _ = C.anchors({ser: ms}, mil)
        print(ser, len(ms), "markets", len({m['event_ticker'] for m in ms}), "events",
              sum(1 for t in anc.values() if t[0] == "event"), "events-kind", flush=True)
        for m in ms:
            a = anc.get(m["ticker"])
            if not a or m["ticker"] in quotes:
                continue
            kind, at, _ = a
            hs = H_EVENT if kind == "event" else H_FUT
            o, c = K.ts(m["open_time"]), K.ts(m["close_time"])
            want = {h: at - d for h, d in hs.items() if o + 3600 <= at - d < c}
            if not want:
                quotes[m["ticker"]] = {}
                continue
            lo, hi = min(want.values()) - 6 * 3600, max(want.values()) + 1
            try:
                cs = K.hist_candles(m["ticker"], lo, hi, 60, ttl=0)
            except Exception as e:
                print("fail", m["ticker"], e, flush=True)
                continue
            calls += 1
            q = {}
            for h, t in want.items():
                x = K.quote_at(cs, t)
                if x:
                    c0 = [y for y in cs if y["end_period_ts"] == x[2]][0]
                    q[h] = [x[0], x[1], x[2], float(c0.get("volume") or c0.get("volume_fp") or 0)]
                else:
                    q[h] = []
            quotes[m["ticker"]] = q
            if calls % 25 == 0:
                json.dump(quotes, open(OUT, "w"))
                print(calls, "calls", round(time.time() - t0), "s", flush=True)
            if calls >= maxc:
                break
        json.dump(quotes, open(OUT, "w"))
        if calls >= maxc:
            break
    print("done", calls, "calls")


if __name__ == "__main__":
    main()
