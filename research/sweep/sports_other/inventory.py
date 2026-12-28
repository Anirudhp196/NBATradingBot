"""Step 1: every recently settled market (close on or after 2026-10-01, i.e. what /markets still serves) of each
in-scope Sports series with lifetime volume >= 1e7. Writes data/inventory.json: {series: [compact market, ...]}.
Resumable; pages are cached by common.py. Usage: python3 research/sweep/sports_other/inventory.py [min_volume]"""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import scope as S

OUT = os.path.join(HERE, "data", "inventory.json")
KEEP = ("ticker", "event_ticker", "open_time", "close_time", "expected_expiration_time", "occurrence_datetime",
        "settlement_ts", "result", "volume_fp", "yes_sub_title", "title", "market_type", "can_close_early",
        "strike_type", "floor_strike", "cap_strike", "_hist")


def compact(m):
    return {k: m.get(k) for k in KEEP if m.get(k) is not None}


def main():
    mv = float(sys.argv[1]) if len(sys.argv) > 1 else 1e7
    inv = json.load(open(OUT)) if os.path.exists(OUT) else {}
    series = S.scope(mv)
    t0 = time.time()
    for i, s in enumerate(series):
        t = s["ticker"]
        if t in inv:
            continue
        try:
            ms = K.settled(t, min_close_ts=int(K.ts("2026-10-01T00:00:00Z")), hist=False)
        except Exception as e:
            print("fail", t, e, flush=True)
            continue
        inv[t] = [compact(m) for m in ms if m.get("result") in ("yes", "no")]
        if i % 10 == 0:
            json.dump(inv, open(OUT, "w"))
            print(i, t, len(inv[t]), round(time.time() - t0), "s", flush=True)
    json.dump(inv, open(OUT, "w"))
    print("done", len(inv), "series", sum(len(v) for v in inv.values()), "markets")


if __name__ == "__main__":
    main()
