"""Calibration of Kalshi's mid, split by spread and by how old the quote is (finance sweep, 2026-12-25).
For each quote (last 1-minute candle at or before close - H): mid band -> realised YES rate, separately for spread
<= 2c vs 3-6c and for quotes that changed within the last 2 minutes vs earlier (a quote that has not changed while the
underlying moved may be one faster traders left alone). Bands use the favourite's mid (max(mid, 1 - mid)), so the
direction of the sample cancels; "fav won" is how often the side the mid favoured won.
Usage: python3 research/sweep/finance/calib.py SERIES H1,H2,...  [MAXSPAN_MIN]
"""
import os
import random
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
from analyze import et_day, DATA  # noqa: E402
from fetch import load  # noqa: E402

BANDS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 0.99)]


def ci(rows, it=1000):
    g = defaultdict(list)
    for d, w, p in rows:
        g[d].append(w - p)
    ks = list(g)
    rnd = random.Random(1)
    sims = []
    for _ in range(it):
        v = [x for k in rnd.choices(ks, k=len(ks)) for x in g[k]]
        sims.append(sum(v) / len(v))
    sims.sort()
    return sims[int(0.05 * it)], sims[int(0.95 * it) - 1]


def main():
    series = sys.argv[1]
    hs = [int(h) for h in sys.argv[2].split(",")]
    maxspan = int(sys.argv[3]) if len(sys.argv) > 3 else 75
    ms = load(os.path.join(DATA, f"{series}_markets.json.gz"), [])
    cand = load(os.path.join(DATA, f"{series}_c1.json.gz"), {})
    for h in hs:
        cells = defaultdict(list)
        for m in ms:
            cs = cand.get(m["t"])
            if not cs:
                continue
            t = m["c"] - 60 * h
            lo = max(m["o"], m["c"] - 60 * maxspan)
            q = None
            for c in cs:
                if lo <= c[0] <= t:
                    q = c
                elif c[0] > t:
                    break
            if not q or q[1] is None or q[2] is None or not (0 < q[1] < q[2] < 1) or q[2] - q[1] > 0.06 + 1e-9:
                continue
            mid = (q[1] + q[2]) / 2
            fav = max(mid, 1 - mid)
            won = m["y"] if mid >= 0.5 else 1 - m["y"]
            sp = "spread<=2c" if q[2] - q[1] <= 0.02 + 1e-9 else "spread 3-6c"
            age = "changed <=2 min ago" if t - q[0] <= 120 else "unchanged 3+ min"
            for lo_, hi_ in BANDS:
                if lo_ <= fav < hi_:
                    for key in (("all",), (sp,), (age,)):
                        cells[(key[0], lo_, hi_)].append((et_day(m["c"]), won, fav))
        print(f"{series}, {h} min before close: favourite's mid vs how often it won (pts = won - mid), 90% range by day")
        for split in ("all", "spread<=2c", "spread 3-6c", "changed <=2 min ago", "unchanged 3+ min"):
            out = []
            for lo_, hi_ in BANDS:
                r = cells.get((split, lo_, hi_))
                if r and len(r) >= 20:
                    a, b = ci(r)
                    d = sum(w - p for _, w, p in r) / len(r)
                    out.append(f"{lo_:.2f}-{hi_:.2f} n {len(r):5} {100 * d:+5.1f} [{100 * a:+5.1f},{100 * b:+5.1f}]")
            print(f"  {split:20} " + " | ".join(out))


if __name__ == "__main__":
    main()
