"""Index hourly, last minutes: is the cheap side underpriced near the close? (finance sweep, 2026-12-25)
One of the 42 passing taker cells was KXINXU 5 minutes before the hour, 10-20 cents, YES and NO pooled (+28%), and
the Nasdaq-100 cell next to it agreed on a small sample. Found after looking, so this re-reads every minute from 10
to 1 before the close (neighbouring minutes share most of their events, so they are a check on fragility, not new
samples), with the same quote rule as analyze.py (last 1-minute candle in the window, spread <= 6 cents, taker fee).
Reads the downloaded data only; no requests.
Usage: python3 research/sweep/finance/late_index.py [SERIES ...]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K  # noqa: E402
from analyze import et_day, quote, roi_ci, DATA  # noqa: E402
from fetch import load  # noqa: E402

HS = (10, 8, 7, 6, 5, 4, 3, 2, 1)
BANDS = [(0.10, 0.20), (0.20, 0.30), (0.10, 0.30), (0.70, 0.90)]


def main():
    for series in sys.argv[1:] or ["KXINXU", "KXNASDAQ100U"]:
        ms = load(os.path.join(DATA, f"{series}_markets.json.gz"), [])
        cand = load(os.path.join(DATA, f"{series}_c1.json.gz"), {})
        ms = [m for m in ms if m["t"] in cand]
        mid_day = sorted(et_day(m["c"]) for m in ms)[len(ms) // 2]
        print(f"{series}: taker at the ask after the fee, YES and NO pooled by the price of the side bought; "
              f"halves split at {mid_day}")
        for h in HS:
            tr = {b: [] for b in BANDS}
            for m in ms:
                t = m["c"] - 60 * h
                q = quote(cand[m["t"]], t, max(m["o"], m["c"] - 60 * 75))
                if not q or q[0] is None or q[1] is None:
                    continue
                b, a = q
                if not (0 < b < a < 1) or a - b > 0.06 + 1e-9:
                    continue
                day = et_day(m["c"])
                for px, win in ((a, m["y"]), (1 - b, 1 - m["y"])):
                    for lo, hi in BANDS:
                        if lo <= px < hi:
                            tr[(lo, hi)].append((day, px + K.taker_fee(px), win, px))
            out = []
            for band in BANDS:
                rows = tr[band]
                if len(rows) < 20:
                    continue
                r = roi_ci([(d, c, w) for d, c, w, _ in rows])
                halves = []
                for part in ([x for x in rows if x[0] < mid_day], [x for x in rows if x[0] >= mid_day]):
                    c = sum(x[1] for x in part)
                    halves.append(f"{100 * (sum(x[2] for x in part) - c) / c:+.0f}" if c else "-")
                won = sum(x[2] for x in rows) / len(rows)
                avg = sum(x[3] for x in rows) / len(rows)
                out.append(f"{band[0]:.2f}-{band[1]:.2f} n {r['n']:4} won {100 * won:4.1f}% at {100 * avg:4.1f}c "
                           f"{100 * r['roi']:+6.1f}% [{100 * r['ci'][0]:+.1f}, {100 * r['ci'][1]:+.1f}] "
                           f"halves {'/'.join(halves)}")
            print(f"  {h:2} min  " + "\n          ".join(out))


if __name__ == "__main__":
    main()
