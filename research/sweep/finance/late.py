"""Late-window test on 15-minute up/down series (finance sweep, 2026-12-25). Found in KXGOLD15M after looking: in the
last minutes Kalshi's price looked too sure (cheap sides won more often than priced). Pre-set rules, applied
unchanged to every other 15-minute series as the out-of-sample check:
  LONGSHOT: H minutes before close, buy at the ask the side (YES or NO) priced 10-30 cents, taker fee.
  MODEL:    same time, buy the side a lognormal model from free 1-minute bars rates 3+ pts above its ask + fee
            (sigma from the trailing 2 hours of 1-minute returns; Yahoo bars, last ~29 days only).
Also printed: both rules by price bucket of the side bought. Spread <= 6 cents. 90% ranges resample ET days.
Usage: python3 research/sweep/finance/late.py SERIES NAME [H1,H2,...]   (NAME as in underlying.py; default H 4,3,2,1)
"""
import math
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
from analyze import Under, quote, roi_ci, fmt_roi, et_day, DATA, Phi  # noqa: E402
from fetch import load  # noqa: E402

FEE = lambda p: 0.07 * p * (1 - p)
BUCKETS = [(0.02, 0.10), (0.10, 0.20), (0.20, 0.30), (0.30, 0.50), (0.50, 0.70), (0.70, 0.90), (0.90, 0.99)]


def run(series, name, hs, out=print):
    ms = load(os.path.join(DATA, f"{series}_markets.json.gz"), [])
    cand = load(os.path.join(DATA, f"{series}_c1.json.gz"), {})
    U = Under(name + ":1m")
    ms = [m for m in ms if m["t"] in cand]
    res = {}
    for h in hs:
        longs, mod, longs_1m = [], [], []
        by_px = defaultdict(list)
        for m in ms:
            t = m["c"] - 60 * h
            q = quote(cand[m["t"]], t, m["o"])
            if not q or q[0] is None or q[1] is None:
                continue
            b, a = q
            if not (0 < b < a < 1) or a - b > 0.06 + 1e-9:
                continue
            day = et_day(m["c"])
            sides = (("YES", a, m["y"]), ("NO", 1 - b, 1 - m["y"]))
            covered = U.covers(t) and U.at(t) is not None
            for nm, px, win in sides:
                if 0.10 <= px < 0.30:
                    longs.append((day, px + FEE(px), win))
                    if covered:
                        longs_1m.append((day, px + FEE(px), win))
            sg, s_t, s_o = U.sigma(t), U.at(t), U.at(m["o"])
            if sg and s_t and s_o:
                p = Phi(math.log(s_t / s_o) / (sg * math.sqrt(h)))
                for nm, px, win in sides:
                    fair = p if nm == "YES" else 1 - p
                    if fair - px - FEE(px) >= 0.03:
                        mod.append((day, px + FEE(px), win))
                        for lo, hi in BUCKETS:
                            if lo <= px < hi:
                                by_px[(lo, hi)].append((day, px + FEE(px), win))
        out(f"{series} {h} min before close")
        out(f"  LONGSHOT 10-30c, all days:            {fmt_roi(roi_ci(longs))}")
        out(f"  LONGSHOT 10-30c, days with 1m data:   {fmt_roi(roi_ci(longs_1m))}")
        out(f"  MODEL 3+ pts (1m data days):          {fmt_roi(roi_ci(mod))}")
        for k in BUCKETS:
            if by_px.get(k):
                out(f"    model buys at {k[0]:.2f}-{k[1]:.2f}:          {fmt_roi(roi_ci(by_px[k]))}")
        res[h] = dict(longshot=roi_ci(longs), longshot_1m=roi_ci(longs_1m), model=roi_ci(mod))
    return res


if __name__ == "__main__":
    hs = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else [4, 3, 2, 1]
    run(sys.argv[1], sys.argv[2], hs)
