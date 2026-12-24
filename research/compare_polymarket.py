"""Tonight's Polymarket US player-prop ladders next to Kalshi's: which lines each lists,
prices on the lines both list (after each venue's taker fee), book depth on a sample, and
whether each venue lists the line a player has cleared in 90% of his games this season.
    python3 research/compare_polymarket.py            (run from the project folder)
Uses the bot's cached fetches (data/cache), so run it while the slate is fresh.
Needs research/nba_box.json (research/pull_box.py) for the 90% lines."""
import collections
import datetime as dt
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot import config as C, kalshi, polymarket_us as pm   # noqa: E402
from bot.net import get_json                                 # noqa: E402

KALSHI_FEE = 0.07
PM_APP_FEE = 0.11       # app/web taker under $10k 30-day volume (docs.polymarket.us/fees, 2026-12-23)
PM_API_FEE = 0.0695     # API takers; 70% of it rebated until 2026-12-31
STATS = {"PTS": ("KXNBAPTS", "basketball_player_points", ("pts",)),
         "REB": ("KXNBAREB", "basketball_player_rebounds", ("reb",)),
         "AST": ("KXNBAAST", "basketball_player_assists", ("ast",)),
         "3PM": ("KXNBA3PT", "basketball_player_threes", ("tpm",)),
         "PRA": ("KXNBAPRA", "basketball_player_points_rebounds_assists", ("pts", "reb", "ast")),
         "STL": ("KXNBASTL", "basketball_player_steals", ("stl",)),
         "BLK": ("KXNBABLK", "basketball_player_blocks", ("blk",))}


def px(q):
    return float(q["value"]) if q and q.get("value") not in (None, "") else None


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def main():
    slate = json.load(open("data/slates/nba_latest.json"))
    date_code = slate["games"][0]["date_code"]
    evs = pm.events("nba")
    pm_lad = collections.defaultdict(dict)       # (name key, stat) -> {k: quote}
    pm_names, types = {}, collections.Counter()
    for g in slate["games"]:
        ev = pm.find_event(evs, g, C.SPORTS["nba"]["alias"])
        if not ev:
            print("no Polymarket event for", g["short"])
            continue
        d = get_json(f"{C.POLYMARKET_US_GATEWAY}/v1/events/slug/{ev['slug']}", ttl=C.POLYMARKET_TTL_S)
        for m in d.get("event", d).get("markets", []):
            types[m.get("sportsMarketType")] += 1
            stat = next((s for s, v in STATS.items() if v[1] == m.get("sportsMarketType")), None)
            name = (m.get("metadata") or {}).get("playerName")
            if not stat or not name or m.get("line") is None or m.get("closed"):
                continue
            key = pm._name_keys(name)
            pm_names[key[0]] = key
            pm_lad[(key[0], stat)][int(round(m["line"]))] = {"slug": m["slug"], "bid": px(m.get("bestBidQuote")),
                                                             "ask": px(m.get("bestAskQuote"))}
    short_to_full = collections.defaultdict(set)
    for full, (_, short) in pm_names.items():
        short_to_full[short].add(full)

    k_lad, k_size = collections.defaultdict(dict), {}
    for stat, (series, _, _) in STATS.items():
        for r in kalshi.rungs(series):
            if r["date_code"] != date_code or not r["active"]:
                continue
            f, s = pm._name_keys(r["player"])
            if f not in pm_names and len(short_to_full.get(s, ())) == 1:
                f = next(iter(short_to_full[s]))          # "Ron Holland II" vs "Ronald Holland II"
            k_lad[(f, stat)][r["k"]] = {"bid": r["yes_bid"], "ask": r["yes_ask"], "size": r["ask_size"], "player": r["player"]}
        time.sleep(0.4)

    print(f"Tonight ({date_code}), {len(slate['games'])} games. Polymarket US market types across all games:")
    print("  " + ", ".join(f"{t.replace('basketball_', '')} {n}" for t, n in types.most_common()))

    # 1) ladder coverage
    print("\n1) Lines listed, per stat (player-stats on both venues; Polymarket-only and Kalshi-only players apart)")
    print(f"  {'stat':4s} {'both':>5s} {'PM only':>8s} {'K only':>7s} | {'lines PM':>8s} {'K':>6s} {'shared':>7s} | "
          f"{'PM lowest below K lowest':>25s} {'median gap':>10s}")
    for stat in STATS:
        pk = {p for p, s in pm_lad if s == stat}
        kk = {p for p, s in k_lad if s == stat}
        both = pk & kk
        n_pm = sum(len(pm_lad[(p, stat)]) for p in both)
        n_k = sum(len(k_lad[(p, stat)]) for p in both)
        shared = sum(len(set(pm_lad[(p, stat)]) & set(k_lad[(p, stat)])) for p in both)
        gaps = [min(k_lad[(p, stat)]) - min(pm_lad[(p, stat)]) for p in both]
        lower = sum(g > 0 for g in gaps)
        print(f"  {stat:4s} {len(both):5d} {len(pk - kk):8d} {len(kk - pk):7d} | {n_pm:8d} {n_k:6d} {shared:7d} | "
              f"{lower:>12d} of {len(both):<4d} ({lower / max(1, len(both)):4.0%}) {pct(gaps, 0.5) if gaps else '-':>10}")

    # 2) the 90% line
    box = json.load(open("research/nba_box.json")) if os.path.exists("research/nba_box.json") else []
    vals = collections.defaultdict(lambda: collections.defaultdict(list))
    mins = collections.defaultdict(list)
    for gm in box:
        for t in gm["teams"]:
            for p in t["players"]:
                key = pm._name_keys(p["name"])[0]
                mins[key].append(p["min"])
                for stat, (_, _, cols) in STATS.items():
                    vals[key][stat].append(sum(p[c] for c in cols))
    print("\n2) Is the line he has cleared in 90% of games this season listed? (25+ mpg, 10+ games)")
    for stat in ("PTS", "REB", "AST", "PRA"):
        rows = []
        for (p, s), lad in k_lad.items():
            v = vals.get(p, {}).get(stat, [])
            if s != stat or len(v) < 10 or sum(mins[p]) / len(mins[p]) < 25 or (p, stat) not in pm_lad:
                continue
            line90 = max((k for k in range(0, 80) if sum(x >= k for x in v) / len(v) >= 0.9), default=0)
            rows.append((line90 >= min(lad), line90 >= min(pm_lad[(p, stat)]), line90, min(lad), min(pm_lad[(p, stat)])))
        if rows:
            print(f"  {stat}: {len(rows)} players.  Kalshi lists it for {sum(r[0] for r in rows) / len(rows):4.0%}, "
                  f"Polymarket US for {sum(r[1] for r in rows) / len(rows):4.0%}.  median 90% line {pct([r[2] for r in rows], .5)}, "
                  f"median lowest line Kalshi {pct([r[3] for r in rows], .5)}, Polymarket {pct([r[4] for r in rows], .5)}")

    # 3) prices on shared lines
    print("\n3) Shared lines, two-sided on both venues: Polymarket price minus Kalshi price (cents)")
    diffs = collections.defaultdict(list)
    shared_rows = []
    for (p, stat), kl in k_lad.items():
        for k, kq in kl.items():
            q = pm_lad.get((p, stat), {}).get(k)
            if not q or None in (q["bid"], q["ask"], kq["bid"], kq["ask"]) or not (0 < kq["bid"] < kq["ask"] < 1) \
                    or not (0 < q["bid"] < q["ask"] < 1):
                continue
            shared_rows.append((p, stat, k, kq, q))
            for side, kp, pp in (("yes", kq["ask"], q["ask"]), ("no", 1 - kq["bid"], 1 - q["bid"])):
                if 0.05 <= kp <= 0.95:
                    diffs[side].append((round((pp - kp) * 100), kp, pp, kq["ask"] - kq["bid"], q["ask"] - q["bid"]))
    for side, d in diffs.items():
        c = collections.Counter(max(-3, min(3, x[0])) for x in d)
        fee_k = [x[1] + KALSHI_FEE * x[1] * (1 - x[1]) for x in d]
        fee_app = [x[2] + PM_APP_FEE * x[2] * (1 - x[2]) for x in d]
        fee_api = [x[2] + PM_API_FEE * 0.3 * x[2] * (1 - x[2]) for x in d]
        cheaper = lambda a: sum(y < z - 1e-9 for y, z in zip(a, fee_k)) / len(d)
        print(f"  buy {side.upper():3s} n={len(d):4d}  ask diff: " + "  ".join(f"{k:+d}c {v / len(d):.0%}" for k, v in sorted(c.items()))
              + f"   (-3/+3 = 3 or more)")
        print(f"            after fees, Polymarket cheaper on {cheaper(fee_app):.0%} in the app (0.11), "
              f"{cheaper(fee_api):.0%} via API this month (0.0695 less 70%)")
        print(f"            median spread Kalshi {pct([x[3] for x in d], .5) * 100:.0f}c, Polymarket {pct([x[4] for x in d], .5) * 100:.0f}c")

    # 4) depth sample
    sample = [r for r in shared_rows if 0.5 <= r[3]["ask"] <= 0.95]
    random.Random(7).shuffle(sample)
    sample = sample[:40]
    want = 25
    print(f"\n4) Buying {want} YES contracts, {len(sample)} random shared lines priced 50-95c (Polymarket book fetched now)")
    out = []
    for p, stat, k, kq, q in sample:
        try:
            b = get_json(f"{C.POLYMARKET_US_GATEWAY}/v1/markets/{q['slug']}/book", ttl=60)
        except Exception as e:
            print("  book failed:", e)
            continue
        offers = sorted(((float(o["px"]["value"]), float(o["qty"])) for o in b.get("marketData", b).get("offers") or []))
        if not offers:
            continue
        left, cost = want, 0.0
        for price, qty in offers:
            take = min(left, qty)
            cost, left = cost + take * price, left - take
            if left <= 0:
                break
        avg = cost / (want - left) if want > left else None
        out.append({"player": kq["player"], "stat": stat, "k": k, "k_ask": kq["ask"], "k_size": kq["size"],
                    "pm_ask": offers[0][0], "pm_top": offers[0][1], "pm_avg": avg if left <= 0 else None,
                    "pm_short": left > 0})
        time.sleep(0.25)
    for r in out[:15]:
        avg = f"{r['pm_avg']:.3f}" if r["pm_avg"] else "book too thin"
        print(f"  {r['player']:24s} {r['k']:3d}+ {r['stat']:4s}  Kalshi ask {r['k_ask']:.2f} ({r['k_size']:5.0f} there)   "
              f"Polymarket ask {r['pm_ask']:.2f} ({r['pm_top']:7.2f} there), {want} cost avg {avg}")
    if out:
        dust = sum(r["pm_top"] < 1 for r in out)
        ok = [r for r in out if r["pm_avg"]]
        k_ok = [r for r in ok if r["k_size"] >= want]
        print(f"  Polymarket best ask is under 1 contract on {dust} of {len(out)}; {want} contracts fillable on {len(ok)}; "
              f"Kalshi had {want}+ at its ask on {sum(r['k_size'] >= want for r in out)}")
        if k_ok:
            d = sorted(round((r["pm_avg"] - r["k_ask"]) * 100, 1) for r in k_ok)
            print(f"  where both could fill {want}: Polymarket average price minus Kalshi ask, cents: median {d[len(d) // 2]:+.1f}, "
                  f"Polymarket cheaper on {sum(x < 0 for x in d)} of {len(d)}, dearer on {sum(x > 0 for x in d)}")


if __name__ == "__main__":
    main()
