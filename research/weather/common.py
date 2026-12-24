"""Shared helpers: fee, quote filter, ROI with day-resampled 95% range."""
import json, math, random, collections, statistics as stt, datetime as dt, sys
sys.path.insert(0, '.')

fee = lambda p: 0.07 * p * (1 - p)
random.seed(7)
def two_sided(r, maxspr=0.06):
    b, a = r['bid'], r['ask']
    return b is not None and a is not None and 0 < b < a < 1 and a - b <= maxspr + 1e-9


def roi_ci(trades, reps=1000):
    """trades: list of (date, cost, payoff). ROI = sum(payoff-cost)/sum(cost); CI resamples whole dates."""
    if not trades:
        return None
    byd = collections.defaultdict(list)
    for d, c, p in trades:
        byd[d].append((c, p))
    days = list(byd)
    f = lambda xs: sum(p - c for c, p in xs) / sum(c for c, p in xs)
    allx = [x for d in days for x in byd[d]]
    bs = []
    for _ in range(reps):
        xs = [x for d in random.choices(days, k=len(days)) for x in byd[d]]
        bs.append(f(xs))
    bs.sort()
    return len(allx), len(days), f(allx), bs[int(0.025 * reps)], bs[int(0.975 * reps)]


def fmt(res):
    if not res:
        return 'n=0'
    n, nd, r, lo, hi = res
    return f"n={n:5d} days={nd:3d} ROI {r*100:+6.1f}% [{lo*100:+.1f}, {hi*100:+.1f}]"


