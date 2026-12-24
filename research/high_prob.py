"""High-probability legs and parlays built from them, on Kalshi history.

Questions (owner, 2026-12-23): which near-certain legs make parlays that hit at a very high
rate, and do they hit more often than their price says?

Pool: every settled Kalshi NBA prop rung (points, rebounds, assists, threes, PRA) with a
two-sided quote no wider than 6c in the last hourly candle before tip, both YES and NO,
bought at the ask. A void (player did not play) is refunded and left out.
Features are as of the morning of the game, from ESPN box scores (research/pull_box.py,
with --odds for the DraftKings spread): minutes, starts, back-to-back, game spread, and
the player's hit rate on that line this season.
    python3 high_prob.py            (run from this folder, after download_settled.py and
                                     pull_pregame.py for each series)
"""
import collections
import datetime as dt
import itertools
import json
import math
import os
import random
import re
import unicodedata

FEE = 0.07
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
SERIES = {"KXNBAPTS": ("PTS", ("pts",)), "KXNBAREB": ("REB", ("reb",)), "KXNBAAST": ("AST", ("ast",)),
          "KXNBA3PT": ("3PM", ("tpm",)), "KXNBAPRA": ("PRA", ("pts", "reb", "ast"))}
MIN_GAMES = 8


def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def fee(p):
    return FEE * p * (1 - p)


# ---------- box scores: history, schedule, lines ----------
games = json.load(open("nba_box.json"))
hist = collections.defaultdict(list)          # player key -> [(date, team, opp, row)] in date order
played = {}                                   # (date, player key) -> (row, team, opp, game id)
team_dates = collections.defaultdict(set)
line = {}                                     # (date, team) -> points the team is favoured by (negative = underdog)
total = {}
for g in games:
    a, b = g["teams"]
    o = g.get("odds") or {}
    for t, u in ((a, b), (b, a)):
        team_dates[t["team"]].add(g["date"])
        if o.get("spread") is not None:
            line[(g["date"], t["team"])] = o["spread"] if o.get("fav") == t["team"] else -o["spread"] if o.get("fav") else 0.0
            total[(g["date"], t["team"])] = o.get("total")
        for p in t["players"]:
            k = norm(p["name"])
            hist[k].append((g["date"], t["team"], u["team"], p))
            played[(g["date"], k)] = (p, t["team"], u["team"], g["id"])
by_date_team = collections.defaultdict(dict)
for g in games:
    a, b = g["teams"]
    by_date_team[g["date"]][a["team"]] = (b["team"], g["id"])
    by_date_team[g["date"]][b["team"]] = (a["team"], g["id"])


def stat(row, cols):
    return sum(row[c] for c in cols)


# ---------- Kalshi legs ----------
legs = []
for series, (name, cols) in SERIES.items():
    if not (os.path.exists(f"{series}_settled.json") and os.path.exists(f"{series}_pregame.json")):
        print("missing", series, "- skipped")
        continue
    pre = json.load(open(f"{series}_pregame.json"))
    for m in json.load(open(f"{series}_settled.json")):
        q = pre.get(m["ticker"])
        if not q or m["result"] not in ("yes", "no") or q["ask"] is None or q["bid"] is None:
            continue
        ask, bid = float(q["ask"]), float(q["bid"])
        if bid <= 0 or ask >= 1 or ask - bid > 0.06 + 1e-9:
            continue
        t = m["event_ticker"].split("-")[1]
        date = f"20{t[:2]}-{MONTHS[t[2:5]]:02d}-{t[5:7]}"
        who = norm(m["yes_sub_title"].split(":")[0])
        before = [h for h in hist.get(who, []) if h[0] < date]
        if len(before) < MIN_GAMES:
            continue
        team = before[-1][1]
        if team not in by_date_team.get(date, {}):
            continue
        opp, gid = by_date_team[date][team]
        k = int(round(m["floor_strike"] + 0.5))
        vals = [stat(h[3], cols) for h in before]
        mins = [h[3]["min"] for h in before]
        night = played.get((date, who))
        base = {"date": date, "player": who, "team": team, "opp": opp, "game": gid, "stat": name, "k": k,
                "mpg": sum(mins) / len(mins), "min_l5": sum(mins[-5:]) / len(mins[-5:]),
                "starts": sum(h[3]["starter"] for h in before) / len(before), "n": len(before),
                "b2b": (dt.date.fromisoformat(date) - dt.timedelta(days=1)).isoformat() in team_dates[team],
                "fav_by": line.get((date, team)), "total": total.get((date, team)),
                "min_tonight": night[0]["min"] if night else None, "avg": sum(vals) / len(vals)}
        yes = m["result"] == "yes"
        legs.append(dict(base, side="yes", ask=ask, bid=bid, won=yes, hist=sum(v >= k for v in vals) / len(vals)))
        legs.append(dict(base, side="no", ask=round(1 - bid, 2), bid=round(1 - ask, 2), won=not yes,
                         hist=sum(v < k for v in vals) / len(vals)))


def roi(ls):
    c = sum(l["ask"] + fee(l["ask"]) for l in ls)
    return sum(l["won"] - l["ask"] - fee(l["ask"]) for l in ls) / c if c else float("nan")


def ci(ls, f=roi, reps=2000):
    days = collections.defaultdict(list)
    for l in ls:
        days[l["date"]].append(l)
    keys, rnd, out = list(days), random.Random(1), []
    for _ in range(reps):
        out.append(f([l for k in (rnd.choice(keys) for _ in keys) for l in days[k]]))
    out.sort()
    return out[int(0.025 * reps)], out[int(0.975 * reps)]


def show(label, ls):
    if not ls:
        print(f"  {label:44s} n=0")
        return
    lo, hi = ci(ls)
    print(f"  {label:44s} n={len(ls):5d}  won {sum(l['won'] for l in ls) / len(ls):6.2%}  price {sum(l['ask'] for l in ls) / len(ls):6.2%}  "
          f"ROI {roi(ls):+6.2%} [{lo:+.1%}, {hi:+.1%}]")


def tracker_rule():
    """bot/safe.py's recipe and greedy choice, replayed night by night on Kalshi history."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from bot import config as C, safe
    S = C.SAFE
    ok = [l for l in legs if l["side"] == "yes" and S["min_price"] <= l["ask"] <= S["max_price"] and l["starts"] >= S["min_start_share"]
          and l["mpg"] >= S["min_mpg"] and l["fav_by"] is not None and abs(l["fav_by"]) < S["max_game_spread"] and not l["b2b"]]
    nights = collections.defaultdict(list)
    for l in ok:
        nights[l["date"]].append(dict(l, aid=l["player"], price=l["ask"], game_id=l["game"], label=f"{l['player']} {l['k']}+ {l['stat']}"))
    print(f"\n5) The tracker's exact rule (bot/safe.py), replayed on {len(nights)} nights: up to "
          f"{S['parlays_per_night']} {S['legs']}-leg parlays a night")
    variants = {
        "likeliest legs first (as built)": lambda c: (-c["price"], -c["mpg"], c["label"]),
        "legs closest to 92c": lambda c: (abs(c["price"] - 0.92), -c["mpg"], c["label"]),
        "legs closest to 90c (cheapest allowed)": lambda c: (c["price"], -c["mpg"], c["label"]),
    }
    for name, key in variants.items():
        out = []
        for d, ls in sorted(nights.items()):
            ranked = sorted(ls, key=key)
            for i, c in enumerate(ranked):           # choose() sorts by price; feed it a rank instead
                c["price_rank"] = -i
            picks = safe.choose([dict(c, price=c["price_rank"]) for c in ranked], legs=S["legs"], n=S["parlays_per_night"])
            for p in picks:
                real = [next(x for x in ranked if x["aid"] == q["aid"]) for q in p]
                price = math.prod(x["ask"] for x in real)
                out.append({"date": d, "price": price, "won": all(x["won"] for x in real)})
        if not out:
            continue
        n, won = len(out), sum(o["won"] for o in out)
        for fee_name, f in (("Kalshi fee", safe.kalshi_fee), ("Polymarket app combo fee", safe.pm_combo_fee)):
            cost = sum(o["price"] + f(o["price"]) for o in out)
            pnl = sum(o["won"] - o["price"] - f(o["price"]) for o in out)
            print(f"  {name:40s} {fee_name:25s} parlays={n:4d}  won {won / n:5.1%}  avg price {sum(o['price'] for o in out) / n:5.1%}  "
                  f"ROI {pnl / cost:+5.1%}")


def main():
    days = sorted({l["date"] for l in legs})
    print(f"{len(legs)} legs (both sides), {len(days)} nights {days[0]} to {days[-1]}, "
          f"stats: {dict(collections.Counter(l['stat'] for l in legs if l['side'] == 'yes'))}")

    print("\n1) Are near-certain legs priced right? By price at the ask (ranges resample whole nights)")
    for side in ("yes", "no"):
        for lo, hi in ((0.80, 0.85), (0.85, 0.90), (0.90, 0.95), (0.95, 0.99)):
            show(f"{side.upper():3s} {lo:.0%}-{hi:.0%}", [l for l in legs if l["side"] == side and lo <= l["ask"] < hi])

    hp = [l for l in legs if 0.85 <= l["ask"] < 0.99]
    print(f"\n2) Why near-certain legs lose: {len(hp)} legs priced 85-98c, {sum(not l['won'] for l in hp)} lost")
    lost = [l for l in hp if not l["won"] and l["min_tonight"]]
    short = [l for l in lost if l["min_tonight"] < 0.75 * l["mpg"]]
    print(f"  of the losses with a box score, {len(short) / max(1, len(lost)):.0%} played under 75% of his usual minutes "
          f"(vs {sum(l['min_tonight'] < 0.75 * l['mpg'] for l in hp if l['won'] and l['min_tonight']) / max(1, sum(1 for l in hp if l['won'] and l['min_tonight'])):.0%} of the wins)")
    print("  pre-game warning signs (85-98c legs), each split in two:")
    tests = {
        "game spread 10+ points": lambda l: l["fav_by"] is not None and abs(l["fav_by"]) >= 10,
        "his team favoured by 10+": lambda l: l["fav_by"] is not None and l["fav_by"] >= 10,
        "second night of a back-to-back": lambda l: l["b2b"],
        "minutes down 3+ over last 5": lambda l: l["min_l5"] <= l["mpg"] - 3,
        "starts under 80% of games": lambda l: l["starts"] < 0.8,
        "under 28 minutes a game": lambda l: l["mpg"] < 28,
        "season hit rate below the price": lambda l: l["hist"] < l["ask"],
        "season hit rate 100%": lambda l: l["hist"] == 1,
    }
    for name, f in tests.items():
        yes_ = [l for l in hp if f(l)]
        no_ = [l for l in hp if not f(l)]
        show(f"{name}", yes_)
        show("  otherwise", no_)

    print("\n3) Parlays: each night, every cross-game pair / triple from the legs below (one leg per player and game)")
    pools = {
        "YES legs 90-98c": lambda l: l["side"] == "yes" and 0.90 <= l["ask"] < 0.99,
        "YES legs 90-98c, starter, no 10+ spread, not b2b": lambda l: l["side"] == "yes" and 0.90 <= l["ask"] < 0.99
            and l["starts"] >= 0.8 and l["fav_by"] is not None and abs(l["fav_by"]) < 10 and not l["b2b"],
        "NO legs (unders) 90-98c": lambda l: l["side"] == "no" and 0.90 <= l["ask"] < 0.99,
        "any side 85-98c": lambda l: 0.85 <= l["ask"] < 0.99,
    }
    for pname, f in pools.items():
        by_night = collections.defaultdict(list)
        for l in legs:
            if f(l):
                by_night[l["date"]].append(l)
        for size in (2, 3, 4):
            combos = []
            for d, ls in by_night.items():
                best = {}
                for l in ls:                              # one rung per player: the priciest (likeliest)
                    if l["player"] not in best or l["ask"] > best[l["player"]]["ask"]:
                        best[l["player"]] = l
                ls = sorted(best.values(), key=lambda l: -l["ask"])[:14]
                for c in itertools.combinations(ls, size):
                    if len({l["game"] for l in c}) < size:
                        continue
                    p = math.prod(l["ask"] for l in c)
                    combos.append({"date": d, "ask": p, "won": all(l["won"] for l in c)})
            if combos:
                lo, hi = ci(combos, reps=500)
                print(f"  {pname:48s} {size}-leg n={len(combos):6d} ({len(by_night)} nights)  won {sum(c['won'] for c in combos) / len(combos):5.1%}  "
                      f"priced {sum(c['ask'] for c in combos) / len(combos):5.1%}  ROI {roi(combos):+5.1%} [{lo:+.1%}, {hi:+.1%}]")

    tracker_rule()

    print("\n4) Same-game: do two near-certain legs in one game win together more often than independent legs would?")
    hp90 = [l for l in legs if 0.85 <= l["ask"] < 0.99]
    by_game = collections.defaultdict(list)
    for l in hp90:
        by_game[l["game"]].append(l)
    for kind, same_team, side in (("teammates, both YES", True, "yes"), ("opponents, both YES", False, "yes"),
                                  ("teammates, both NO", True, "no"), ("one YES one NO, teammates", True, None)):
        pairs = []
        for g, ls in by_game.items():
            best = {}
            for l in ls:
                key = (l["player"], l["side"])
                if key not in best or l["ask"] > best[key]["ask"]:
                    best[key] = l
            ls = list(best.values())
            for a, b in itertools.combinations(ls, 2):
                if a["player"] == b["player"] or (a["team"] == b["team"]) != same_team:
                    continue
                if side and not (a["side"] == side == b["side"]):
                    continue
                if side is None and a["side"] == b["side"]:
                    continue
                pairs.append((a, b))
        if not pairs:
            continue
        both = sum(a["won"] and b["won"] for a, b in pairs) / len(pairs)
        indep = sum(a["won"] for a, _ in pairs) / len(pairs) * sum(b["won"] for _, b in pairs) / len(pairs)
        price = sum(a["ask"] * b["ask"] for a, b in pairs) / len(pairs)
        print(f"  {kind:28s} pairs={len(pairs):5d}  both won {both:5.1%}   if independent {indep:5.1%}   product of prices {price:5.1%}")


if __name__ == "__main__":
    main()
