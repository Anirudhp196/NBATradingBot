"""Season-long futures and awards (Super Bowl, NBA / NHL / MLB champions, March Madness, golf majors, MVPs, Ballon
d'Or, Champions League, conference champions, Heisman...) at 30 d, 7 d and 1 d before the event's close, next to
single-game markets at 1 h before the start. Per horizon: YES / NO bought at the ask by price band after the fee,
90% ranges from resampling whole events (few events: wide ranges), and the median sum of YES asks per event.
Usage: python3 research/sweep/sports_other/futures.py"""
import os, statistics, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import analyze as A

BANDS = [(0.01, 0.05), (0.05, 0.10), (0.10, 0.20), (0.20, 0.45), (0.45, 0.80), (0.80, 0.99)]


def main():
    rows, seen, dropped = A.build_rows()
    fut = [r for r in rows if r["mtype"] == "future/award/outright"]
    print("futures series used:", ", ".join(sorted({r["series"] for r in fut})))
    for hz in ("30d", "7d", "1d"):
        rs = [r for r in fut if r["horizon"] == hz]
        ev = {r["group"] for r in rs}
        print(f"\n== futures {hz} before close: {len([r for r in rs if r['side'] == 'YES taker'])} quotes, {len(ev)} events, "
              f"{sum(v for k, v in dropped.items() if k[1] == 'future/award/outright' and k[2] == hz)} quotes dropped (spread > 6c)")
        print(K.show(rs, sides=("YES taker", "NO taker"), bands=BANDS))
        for side in ("YES taker", "NO taker"):
            p = A.pooled(rs, side)
            if p:
                print(f"  all bands {side}: n={p['n']} events={p['groups']} roi {100 * p['roi']:+.1f}% [{100 * p['lo']:+.1f}, {100 * p['hi']:+.1f}]")
    print("\n== per series and horizon: events, quotes kept, YES taker return (all prices)")
    by = defaultdict(list)
    for r in fut:
        if r["side"] == "YES taker":
            by[(r["series"], r["horizon"])].append(r)
    for (s, h), rs in sorted(by.items()):
        print(f"  {s:16} {h:4} events={len({r['group'] for r in rs}):3} quotes={len(rs):4} won={sum(r['win'] for r in rs):3} "
              f"sum px={sum(r['price'] for r in rs):6.2f}  YES taker {100 * K._roi(rs):+6.1f}%")


if __name__ == "__main__":
    main()
