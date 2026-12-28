"""Markdown summary for RESULTS.md: per sport x market type at one horizon, YES bought at the ask after the fee in
three price buckets (longshots < 30c, middle 30-70c, favourites >= 70c), 90% ranges from resampling events.
Usage: python3 research/sweep/sports_other/summary_md.py [horizon]"""
import os, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import analyze as A

BUCKETS = ((0.02, 0.30, "< 30c"), (0.30, 0.70, "30-70c"), (0.70, 0.99, ">= 70c"))


def cell(rs):
    if len({r["group"] for r in rs}) < 15:
        return "-"
    p = A.pooled(rs, "YES taker")
    return f"{100 * p['roi']:+.1f}% [{100 * p['lo']:+.0f}, {100 * p['hi']:+.0f}] ({p['groups']})"


def main():
    hz = sys.argv[1] if len(sys.argv) > 1 else "1h"
    rows, seen, dropped = A.build_rows()
    y = [r for r in rows if r["side"] == "YES taker" and r["horizon"] == hz]
    by = defaultdict(list)
    for r in y:
        by[(r["sport"], r["mtype"])].append(r)
    print(f"| sport | market type | events | quotes kept / dropped | " + " | ".join(f"YES {b[2]}" for b in BUCKETS) + " |")
    print("|---|---|---|---|" + "---|" * len(BUCKETS))
    for k in sorted(by, key=lambda k: (k[0], -len(by[k]))):
        rs = by[k]
        ev = len({r["group"] for r in rs})
        if ev < 20:
            continue
        cells = [cell([r for r in rs if lo <= r["price"] < hi]) for lo, hi, _ in BUCKETS]
        print(f"| {k[0]} | {k[1]} | {ev} | {len(rs)} / {dropped[(k[0], k[1], hz)]} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
