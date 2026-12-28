"""Follow-up: NCAA women's basketball spread markets, NO bought at the ask for 0.70-0.80 (the favourite fails to
cover). The first sample (every 15th game by hash) showed +18.8% on 40 quotes; this re-scores the games added when
the sample was widened to every 3rd game (disjoint from the first), as an out-of-sample check, plus every band.
Usage: python3 research/sweep/sports_other/ncaawb_spread.py"""
import hashlib, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import analyze as A
from pooled import line


def main():
    rows, _, _ = A.build_rows()
    s = [r for r in rows if r["series"] == "KXNCAAWBSPREAD" and r["horizon"] == "1h"]
    first = lambda r: int(hashlib.md5(r["group"].encode()).hexdigest(), 16) % 15 == 0
    for side in ("NO taker", "YES taker"):
        print(f"\n== KXNCAAWBSPREAD {side}, 1 h before tip-off")
        for lo, hi in ((0.02, 0.30), (0.30, 0.55), (0.55, 0.70), (0.70, 0.80), (0.80, 0.99)):
            b = [r for r in s if r["side"] == side and lo <= r["price"] < hi]
            print(line(f"first sample {lo:.2f}-{hi:.2f}", [r for r in b if first(r)]))
            print(line(f"new games    {lo:.2f}-{hi:.2f}", [r for r in b if not first(r)]))


if __name__ == "__main__":
    main()
