"""Score one night's snapshots against Kalshi's results.

    python3 research/score_slate.py 20261222

Reads data/snapshots/nba_{date}.jsonl (written by every slate build), keeps the
snapshots taken before each game's tip, and reports:
  A. Brier score of DraftKings fair vs Kalshi mid on YES rungs (last pre-tip snapshot)
  B. where the two disagree by 3+ points, which one the results sided with
  C. how legs passing the bet rule did at the first and last snapshot
  D. whether Kalshi's ask or the fair value moved to close the gap

Every rung of one player's stat moves together, so the bootstrap in C resamples
player-stats, not legs. One night is a small, correlated sample: read it as a
direction, not a result. Source of the 2026-12-22 rows in CLAUDE.md §3.
"""
import collections, datetime as dt, json, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from bot import kalshi            # noqa: E402
from bot.edge import fee          # noqa: E402


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def main(day, sport="nba"):
    snaps = collections.defaultdict(list)
    for line in open(ROOT / "data" / "snapshots" / f"{sport}_{day}.jsonl"):
        r = json.loads(line)
        if ts(r["t"]) < ts(r["start"]):
            snaps[r["id"]].append(r)
    first = {k: min(v, key=lambda r: r["t"]) for k, v in snaps.items()}
    last = {k: max(v, key=lambda r: r["t"]) for k, v in snaps.items()}
    times = [r["t"] for v in snaps.values() for r in v]
    res = kalshi.results(sorted({k.split(":")[0] for k in last}))
    print(f"{len(last)} legs, snapshots {min(times)} to {max(times)}, "
          f"{sum(1 for v in res.values() if v)} tickers settled")

    def won(leg_id):
        t, side = leg_id.split(":")
        return res.get(t) == side

    def settled(leg_id):
        return res.get(leg_id.split(":")[0]) in ("yes", "no")

    def group(leg_id):
        return leg_id.split(":")[0].rsplit("-", 1)[0]

    # A. calibration on YES rungs with a two-sided quote, spread <= 5c
    rows = [(k, r["fair"], (r["bid"] + r["price"]) / 2, won(k)) for k, r in last.items()
            if k.endswith(":yes") and settled(k) and 0 < r["bid"] < r["price"] < 1
            and r["price"] - r["bid"] <= 0.05]
    if not rows:
        print("no settled two-sided YES rungs")
        return

    def brier(i):
        return sum((x[i] - x[3]) ** 2 for x in rows) / len(rows)
    print(f"A. {len(rows)} YES rungs ({len({group(x[0]) for x in rows})} player-stats). "
          f"Brier: DraftKings fair {brier(1):.4f}  Kalshi mid {brier(2):.4f}")
    for lo, hi in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)]:
        b = [x for x in rows if lo <= x[2] < hi]
        if b:
            print(f"   Kalshi mid {lo:.1f}-{min(hi, 1):.1f}: n={len(b):4d}  avg mid {sum(x[2] for x in b)/len(b):.3f}"
                  f"  avg fair {sum(x[1] for x in b)/len(b):.3f}  hit {sum(x[3] for x in b)/len(b):.3f}")

    # B. disagreements of 3+ points
    dis = [x for x in rows if abs(x[1] - x[2]) >= 0.03]
    for name, b in (("fair ABOVE Kalshi by 3+ pts", [x for x in dis if x[1] > x[2]]),
                    ("fair BELOW Kalshi by 3+ pts", [x for x in dis if x[1] < x[2]])):
        if b:
            print(f"B. {name}: n={len(b)}  avg mid {sum(x[2] for x in b)/len(b):.3f}"
                  f"  avg fair {sum(x[1] for x in b)/len(b):.3f}  hit {sum(x[3] for x in b)/len(b):.3f}")

    # C. the bet rule (approximate: snapshots lack the main-line check), 1 contract each
    def is_bet(r):
        return (r["fair"] - r["price"] - fee(r["price"]) >= 0.02 and r["bid"] > 0
                and r["price"] - r["bid"] <= 0.05 and r["size"] >= 25)
    for name, snap in (("first snapshot", first), ("last snapshot", last)):
        bets = [(k, r) for k, r in snap.items() if is_bet(r) and settled(k)]
        if not bets:
            print(f"C. bet rule at {name}: no legs")
            continue
        w = sum(won(k) for k, _ in bets)
        cost = sum(r["price"] + fee(r["price"]) for _, r in bets)
        g = collections.defaultdict(list)
        for k, r in bets:
            g[group(k)].append((won(k), r["price"] + fee(r["price"])))
        keys = list(g)
        random.seed(1)
        boots = []
        for _ in range(4000):
            pick = [g[random.choice(keys)] for _ in keys]
            c = sum(x[1] for p in pick for x in p)
            boots.append((sum(x[0] for p in pick for x in p) - c) / c)
        boots.sort()
        print(f"C. bet rule at {name}: {len(bets)} legs in {len(keys)} player-stats. won {w} vs "
              f"fair-expected {sum(r['fair'] for _, r in bets):.1f} vs price-expected "
              f"{sum(r['price'] for _, r in bets):.1f}. ROI {(w - cost)/cost:+.1%} "
              f"(90% range {boots[200]:+.1%} to {boots[3800]:+.1%})")

    # D. legs flagged at the first snapshot: who moved?
    mv = [(last[k]["price"] - r["price"], last[k]["fair"] - r["fair"]) for k, r in first.items()
          if is_bet(r) and last[k]["t"] > r["t"]]
    if mv:
        mins = (ts(max(times)) - ts(min(times))) / 60
        print(f"D. {len(mv)} legs flagged at the first snapshot: Kalshi ask {sum(x[0] for x in mv)/len(mv)*100:+.2f}c "
              f"on average, fair {sum(x[1] for x in mv)/len(mv)*100:+.2f}c (window ~{mins:.0f} min)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], *(sys.argv[2:3]))
