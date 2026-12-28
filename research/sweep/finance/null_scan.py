"""How many taker cells pass the bar by chance? (finance sweep, 2026-12-25)
Rebuilds every series' quotes exactly as analyze.py does, but replaces each outcome with a coin flip at Kalshi's mid
(a world where the mid is exactly right, so every taker cell's true return is minus the spread and fee), then counts
cells that pass scan.py's bar. Compare with the real count in out/SCAN.txt.
Usage: python3 research/sweep/finance/null_scan.py [SEEDS]   (series and horizons as in analyze_all.sh)
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K  # noqa: E402
from analyze import quote, et_day, DATA  # noqa: E402
from fetch import load  # noqa: E402
from scan import passes  # noqa: E402

RUNS = [("KXGOLD15M", "15m", [14, 10, 5, 2]), ("KXWTI15M", "15m", [14, 10, 5, 2]), ("KXSILVER15M", "15m", [14, 10, 5, 2]),
        ("KXEURUSD15M", "15m", [14, 10, 5, 2]), ("KXINX15M", "15m", [14, 10, 5, 2]), ("KXUSDJPY15M", "15m", [14, 10, 5, 2]),
        ("KXGBPUSD15M", "15m", [14, 10, 5, 2]), ("KXNATGAS15M", "15m", [14, 10, 5, 2]), ("KXCOPPER15M", "15m", [14, 10, 5, 2]),
        ("KXINXU", "strike", [60, 30, 15, 5]), ("KXNASDAQ100U", "strike", [60, 30, 15, 5]),
        ("KXINX", "strike", [125, 60, 15, 5]), ("KXETHD", "strike", [60, 30, 15, 5]), ("KXBTC", "strike", [60, 30, 15, 5]),
        ("KXSOLD", "strike", [60, 30, 15, 5]), ("KXXRPD", "strike", [60, 30, 15, 5]), ("KXWTI", "strike", [240, 120, 60, 15])]


def main():
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    for seed in range(seeds):
        rnd = random.Random(100 + seed)
        looked = hits = 0
        for series, mode, hs in RUNS:
            cpath = os.path.join(DATA, f"{series}_c1.json.gz")
            if not os.path.exists(cpath):
                continue
            ms = load(os.path.join(DATA, f"{series}_markets.json.gz"), [])
            cand = load(cpath, {})
            ms = [m for m in ms if m["t"] in cand]
            for h in hs:
                rows = []
                for m in ms:
                    t = m["c"] - 60 * h
                    lo = m["o"] if mode == "15m" else max(m["o"], m["c"] - 60 * (max(hs) + 15))
                    q = quote(cand[m["t"]], t, lo)
                    if not q or q[0] is None or q[1] is None:
                        continue
                    b, a = q
                    y = 1 if rnd.random() < (a + b) / 2 else 0
                    rows += K.legs(b, a, y, group=et_day(m["c"]), when=m["c"], ev=m["e"])
                pooled = [dict(r, side="YES+NO taker") for r in rows if "taker" in r["side"]]
                allr = rows + pooled
                for side in ("YES taker", "NO taker", "YES+NO taker"):
                    for c in K.table(allr, side, boot=300):
                        lo_, hi_ = (float(x) for x in c["band"].split("-"))
                        c["events"] = len({x["ev"] for x in allr if x["side"] == side and lo_ <= x["price"] < hi_})
                        looked += 1
                        hits += passes(c)
        print(f"seed {seed}: {hits} of {looked} taker cells pass with outcomes drawn at Kalshi's mid", flush=True)


if __name__ == "__main__":
    main()
