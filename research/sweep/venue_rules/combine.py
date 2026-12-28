"""Reward minus fill losses for a small resting bid, by series and price band, combining:
- fill_vs_reward_{SERIES}.json: past program periods, one contract posted at the best bid for up to 24 h, fills
  valued at settlement, G = reward accrued while resting x D (see fill_vs_reward.py). Fill models: "through" (only a
  trade below our bid fills us: fewest fills), queue Q = 2000 / 500 / 100 contracts ahead of us at our price, and
  "at" (the first trade at our price fills us: most fills);
- lip_now_series.json + lip_now.json: today's books on the same series, giving the weighted qualifying size D of
  sides whose reference price is in the band, and q = the share of undecided markets (best YES bid 0.02-0.98)
  whose snapshot counts (both sides at target size).
Net per posted contract = q x G / D - fill loss, shown per dollar of collateral for one posting (<= 24 h).
D is today's, the fills are from earlier months: a rough combination, not a backtest.
Reads only local files. Run from the project folder: python3 research/sweep/venue_rules/combine.py"""
import collections
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
BANDS = [(0, .015), (.015, .05), (.05, .15), (.15, .35), (.35, .65), (.65, .85), (.85, .96), (.96, 1.0)]
MODELS = [("through", "cons"), ("Q2000", "q2000"), ("Q500", "q500"), ("Q100", "q100"), ("at", "q0")]


def load_books():
    out, seen = [], set()
    for name in ("lip_now_series.json", "lip_now.json"):
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            for r in json.load(open(p)):
                if "err" not in r and r["ticker"] not in seen:
                    seen.add(r["ticker"])
                    out.append(r)
    return out


def med(a):
    a = sorted(a)
    return a[len(a) // 2] if a else None


def net(sub, key, q, D):
    loss = -sum(r["win"] - r["price"] for r in sub if r["fill_" + key]) / len(sub)
    G = sum(r["G_" + key] for r in sub) / len(sub)
    pp = sum(r["price"] for r in sub) / len(sub)
    rew = (q or 0) * G / D if D else 0.0
    return (rew - loss) / pp, loss, G, rew / pp


def main():
    books = load_books()
    lines = []
    for f in sorted(os.listdir(HERE)):
        if not (f.startswith("fill_vs_reward_") and f.endswith(".json")):
            continue
        series = f[len("fill_vs_reward_"):-5]
        rows = json.load(open(os.path.join(HERE, f)))
        if not rows or "fill_q0" not in rows[0]:
            continue
        bk = [b for b in books if b["series"] == series]
        und = [b for b in bk if b.get("yes_bid") and b.get("yes_ask") and 0.02 <= float(b["yes_bid"]) <= 0.98]
        q = sum(b["both"] for b in und) / len(und) if und else None
        lines.append(f"== {series}: {len(rows)} past postings ({len({r['event'] for r in rows})} events); today's books "
                     f"{len(bk)}, undecided {len(und)}, both sides at target in {q if q is None else round(100 * q)}%")
        lines.append("   band         n  price  today's D (sides)  reward/$  net per $, fills: "
                     + "  ".join(f"{m:>8}" for m, _ in MODELS) + "   [90% range, Q500]")
        for lo, hi in BANDS:
            rs = [r for r in rows if lo <= r["price"] < hi]
            Ds = [b[s]["D"] for b in bk if b["both"] for s in ("yes", "no") if lo <= b[s]["ref"] < hi]
            if len(rs) < 20:
                continue
            D = med(Ds)
            p = sum(r["price"] for r in rs) / len(rs)
            vals = [net(rs, key, q, D) for _, key in MODELS]
            g = collections.defaultdict(list)
            for r in rs:
                g[r["event"]].append(r)
            keys = list(g)
            rnd = random.Random(9)
            sims = sorted(net([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]], "q500", q, D)[0] for _ in range(1000))
            Dtxt = f"{D:9,.0f} ({len(Ds):2})" if D else "     none     "
            lines.append(f"   {lo:.3f}-{hi:.3f} {len(rs):4}  {p:.3f}  {Dtxt}     {100 * vals[0][3]:+7.1f}%  "
                         + "  ".join(f"{100 * v[0]:+7.1f}%" for v in vals)
                         + f"   [{100 * sims[50]:+.1f}, {100 * sims[949]:+.1f}]")
        lines.append("   fill rate by model (all bands): " + ", ".join(
            f"{m} {sum(r['fill_' + k] for r in rows) / len(rows):.0%}" for m, k in MODELS))
    txt = "\n".join(lines)
    print(txt)
    with open(os.path.join(HERE, "combine.txt"), "w") as f:
        f.write(txt + "\n")


if __name__ == "__main__":
    main()
