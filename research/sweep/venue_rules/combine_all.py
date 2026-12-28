"""All price bands together: post at the best bid on both sides of every quote (as fill_vs_reward.py did), reward at
today's D for the bid's price band (none where today's books have no side in that band), fills by model; net per $ of
collateral per posting, 90% range from resampling events. Writes nothing; run from the project folder:
python3 research/sweep/venue_rules/combine_all.py > research/sweep/venue_rules/combine_all.txt"""
import collections
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import combine as C  # noqa: E402

books = C.load_books()
for s in ("KXHORMUZWEEKLY", "KXRT", "KXYTVIEWSW"):
    rows = json.load(open(os.path.join(HERE, f"fill_vs_reward_{s}.json")))
    bk = [b for b in books if b["series"] == s]
    und = [b for b in bk if b.get("yes_bid") and b.get("yes_ask") and 0.02 <= float(b["yes_bid"]) <= 0.98]
    q = sum(b["both"] for b in und) / len(und)
    Dband = {(lo, hi): C.med([b[x]["D"] for b in bk if b["both"] for x in ("yes", "no") if lo <= b[x]["ref"] < hi])
             for lo, hi in C.BANDS}

    def D_of(p):
        for (lo, hi), d in Dband.items():
            if lo <= p < hi:
                return d

    def tot(sub, key, cheap=True):
        sub = [r for r in sub if cheap or r["price"] >= 0.05]
        if not sub:
            return float("nan")
        num = sum(((q * r["G_" + key] / D_of(r["price"])) if D_of(r["price"]) else 0)
                  - (r["price"] - r["win"] if r["fill_" + key] else 0) for r in sub)
        return num / sum(r["price"] for r in sub)

    g = collections.defaultdict(list)
    for r in rows:
        g[r["event"]].append(r)
    keys = list(g)
    out = []
    for name, key in C.MODELS:
        for cheap in (True, False):
            rnd = random.Random(4)
            sims = sorted(tot([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]], key, cheap) for _ in range(500))
            out.append(f"{name}{'' if cheap else ' (>=5c only)'} {100 * tot(rows, key, cheap):+.1f}% "
                       f"[{100 * sims[25]:+.1f}, {100 * sims[474]:+.1f}]")
    print(f"{s}: q {q:.0%}; net per $ per posting, all bands: " + "; ".join(out))
