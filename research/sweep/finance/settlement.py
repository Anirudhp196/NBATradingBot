"""Which minute does a 15-minute up/down market really settle on? (finance sweep, 2026-12-25)
Correlates each window's settled move, ln(settlement value / target), with the free 1-minute futures/index/FX move
over the same window shifted by k minutes: ln(F(close + k) / F(open + k)), F(T) = close of the 1-minute bar ending
at T. The k with the highest correlation is when the settlement prices are effectively taken, relative to the
market's own open and close times. Also: the end shifted alone (start fixed at the open).
Usage: python3 research/sweep/finance/settlement.py SERIES NAME   (needs fetch.py and underlying_1m.py output)"""
import gzip
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")


def corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((y - mb) ** 2 for y in b))
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)


series, name = sys.argv[1], sys.argv[2]
ms = json.load(gzip.open(os.path.join(DATA, f"{series}_markets.json.gz"), "rt"))
u = json.load(gzip.open(os.path.join(DATA, f"u_{name}_1m.json.gz"), "rt"))
F = {t + 60: c for t, c in zip(u["t"], u["c"])}          # keyed by bar end
print(f"{series} vs {name} 1-minute bars")
for label, shift_start in (("both ends shifted", True), ("end shifted only", False)):
    print(" ", label)
    for k in range(-3, 4):
        xs, fs, agree = [], [], 0
        for m in ms:
            if not m["x"] or not m["fl"]:
                continue
            a, b = F.get(m["o"] + (60 * k if shift_start else 0)), F.get(m["c"] + 60 * k)
            if a is None or b is None:
                continue
            dx, df = math.log(m["x"] / m["fl"]), math.log(b / a)
            xs.append(dx)
            fs.append(df)
            agree += (dx > 0) == (df > 0)
        if len(xs) > 50:
            print(f"    k={k:+d} min: n={len(xs)}  corr {corr(xs, fs):.3f}  same sign {100 * agree / len(xs):.1f}%")
