"""Do hit streaks make Kalshi NBA prop legs win more often than their price says?

A streak is the number of his most recent games this season, before the game date, in
which he cleared the exact Kalshi line (YES: stat >= k; NO: stat < k). Only games he
played count: a missed game (not in the box score) neither extends nor breaks a streak.
"X of last N" uses the same played games.

Legs: settled Kalshi rungs with a two-sided quote no wider than 6c in the last hourly
candle before tip, bought at the ask with the 0.07*p*(1-p) taker fee; YES and NO sides;
voids (player did not play) are refunded and left out. Ranges resample whole nights.

Inputs (run from this folder): nba_box.json (pull_box.py) and, for each series used,
{SERIES}_settled.json and {SERIES}_pregame.json (download_settled.py, pull_pregame.py).
Series without both files are skipped.
    python3 streaks.py
"""
import collections
import itertools
import json
import math
import os
import random
import re
import unicodedata

FEE = 0.07
MIN_GAMES = 5
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
SERIES = {"KXNBAPTS": ("PTS", ("pts",)), "KXNBAREB": ("REB", ("reb",)), "KXNBAAST": ("AST", ("ast",)),
          "KXNBA3PT": ("3PM", ("tpm",)), "KXNBAPRA": ("PRA", ("pts", "reb", "ast"))}
BANDS = ((0.0, 0.70, "<70c"), (0.70, 0.85, "70-85c"), (0.85, 0.99, "85-98c"))


def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def fee(p):
    return FEE * p * (1 - p)


def run_len(flags):
    n = 0
    for f in reversed(flags):
        if not f:
            break
        n += 1
    return n


# ---------- box scores ----------
games = json.load(open("nba_box.json"))
hist = collections.defaultdict(list)          # player -> [(date, team, row)] in date order
sched = collections.defaultdict(dict)         # date -> team -> (opp, game id)
for g in games:
    a, b = g["teams"]
    for t, u in ((a, b), (b, a)):
        sched[g["date"]][t["team"]] = (u["team"], g["id"])
        for p in t["players"]:
            hist[norm(p["name"])].append((g["date"], t["team"], p))

# ---------- legs ----------
legs, used = [], []
for series, (stat, cols) in SERIES.items():
    if not (os.path.exists(f"{series}_settled.json") and os.path.exists(f"{series}_pregame.json")):
        continue
    used.append(stat)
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
        if len(before) < MIN_GAMES or before[-1][1] not in sched.get(date, {}):
            continue
        team = before[-1][1]
        opp, gid = sched[date][team]
        k = int(round(m["floor_strike"] + 0.5))
        vals = [sum(h[2][c] for c in cols) for h in before]
        over = [v >= k for v in vals]
        base = {"date": date, "player": who, "team": team, "game": gid, "stat": stat, "k": k, "n": len(vals)}
        yes = m["result"] == "yes"
        for side, flags, ask_, bid_, won in (("yes", over, ask, bid, yes),
                                             ("no", [not f for f in over], round(1 - bid, 2), round(1 - ask, 2), not yes)):
            other = [not f for f in flags]
            legs.append(dict(base, side=side, ask=ask_, bid=bid_, won=won, streak=run_len(flags),
                             opp_streak=run_len(other), l5=sum(flags[-5:]), l10=sum(flags[-10:]),
                             n5=len(flags[-5:]), n10=len(flags[-10:]), season=sum(flags) / len(flags)))

CUTS = [0]                                     # how many buckets were looked at


def roi(ls):
    c = sum(l["ask"] + fee(l["ask"]) for l in ls)
    return sum(l["won"] - l["ask"] - fee(l["ask"]) for l in ls) / c if c else float("nan")


def ci(ls, reps=1000):
    days = collections.defaultdict(list)
    for l in ls:
        days[l["date"]].append(l)
    keys, rnd, out = list(days), random.Random(1), []
    for _ in range(reps):
        out.append(roi([l for k in (rnd.choice(keys) for _ in keys) for l in days[k]]))
    out.sort()
    return out[int(0.025 * reps)], out[int(0.975 * reps)]


def show(label, ls, min_n=30):
    CUTS[0] += 1
    if len(ls) < min_n:
        print(f"  {label:40s} n={len(ls):5d}  (too few)")
        return
    lo, hi = ci(ls)
    nights = len({l["date"] for l in ls})
    won = sum(l["won"] for l in ls) / len(ls)
    price = sum(l["ask"] for l in ls) / len(ls)
    print(f"  {label:40s} n={len(ls):5d} nights={nights:2d}  won {won:6.1%}  price {price:6.1%}  "
          f"won-price {100 * (won - price):+5.1f}  ROI {roi(ls):+6.1%} [{lo:+.1%}, {hi:+.1%}]")


def main():
    nights = sorted({l["date"] for l in legs})
    print(f"stats used: {used}; {len(legs)} legs (both sides), {len(nights)} nights {nights[0]} to {nights[-1]}; "
          f"players need {MIN_GAMES}+ played games before the date")

    print("\n1) Current streak on the exact line, by price band (buying the side that has the streak)")
    sb = ((0, 0, "streak 0"), (1, 2, "streak 1-2"), (3, 4, "streak 3-4"), (5, 6, "streak 5-6"), (7, 9, "streak 7-9"),
          (10, 999, "streak 10+"))
    for lo, hi, band in BANDS:
        print(f" price {band}")
        for a, b, name in sb:
            show(f"   {name}", [l for l in legs if lo <= l["ask"] < hi and a <= l["streak"] <= b])

    print("\n2) 'X of last N' (needs N played games), all prices and 85-98c")
    for N, key, opts in ((5, "l5", (5, 4, 3)), (10, "l10", (10, 9, 8, 7))):
        for x in opts:
            sel = [l for l in legs if l[f"n{N}"] == N and l[key] == x]
            show(f"   {x}/{N} all prices", sel)
            show(f"   {x}/{N} priced 85-98c", [l for l in sel if 0.85 <= l["ask"] < 0.99])

    print("\n3) Fading: buy the side AGAINST a streak of 5+ (e.g. NO after 5 straight overs)")
    for lo, hi, band in BANDS:
        show(f"   against 5+ streak, {band}", [l for l in legs if lo <= l["ask"] < hi and l["opp_streak"] >= 5])

    print("\n4) By side: YES streak legs vs NO streak legs (streak 5+)")
    for side in ("yes", "no"):
        for lo, hi, band in BANDS:
            show(f"   {side.upper()} streak 5+, {band}", [l for l in legs if l["side"] == side and lo <= l["ask"] < hi and l["streak"] >= 5])

    print("\n5) Parlays from streak legs: every cross-game pair/triple each night (one leg per player, likeliest first)")
    pools = {"streak 5+, 85-98c": lambda l: l["streak"] >= 5 and 0.85 <= l["ask"] < 0.99,
             "streak 5+, 70-98c": lambda l: l["streak"] >= 5 and 0.70 <= l["ask"] < 0.99,
             "streak 10+, any price": lambda l: l["streak"] >= 10}
    for pname, f in pools.items():
        by_night = collections.defaultdict(dict)
        for l in legs:
            if f(l) and (l["player"] not in by_night[l["date"]] or l["ask"] > by_night[l["date"]][l["player"]]["ask"]):
                by_night[l["date"]][l["player"]] = l
        for size in (2, 3):
            combos = []
            for d, best in by_night.items():
                ls = sorted(best.values(), key=lambda l: -l["ask"])[:14]
                for c in itertools.combinations(ls, size):
                    if len({l["game"] for l in c}) == size:
                        combos.append({"date": d, "ask": math.prod(l["ask"] for l in c), "won": all(l["won"] for l in c)})
            CUTS[0] += 1
            if len(combos) < 30:
                print(f"  {pname:24s} {size}-leg n={len(combos)} (too few)")
                continue
            lo, hi = ci(combos, reps=500)
            print(f"  {pname:24s} {size}-leg n={len(combos):6d} nights={len({c['date'] for c in combos}):2d}  "
                  f"won {sum(c['won'] for c in combos) / len(combos):5.1%}  priced {sum(c['ask'] for c in combos) / len(combos):5.1%}  "
                  f"ROI {roi(combos):+5.1%} [{lo:+.1%}, {hi:+.1%}]")

    print("\n6) Same-game pairs of streak legs (streak 5+, 70-98c, different players)")
    by_game = collections.defaultdict(dict)
    for l in legs:
        if l["streak"] >= 5 and 0.70 <= l["ask"] < 0.99:
            key = (l["player"], l["side"])
            if key not in by_game[l["game"]] or l["ask"] > by_game[l["game"]][key]["ask"]:
                by_game[l["game"]][key] = l
    for kind, same in (("teammates", True), ("opponents", False)):
        pairs = [(a, b) for best in by_game.values() for a, b in itertools.combinations(best.values(), 2)
                 if a["player"] != b["player"] and (a["team"] == b["team"]) == same]
        CUTS[0] += 1
        if not pairs:
            continue
        both = sum(a["won"] and b["won"] for a, b in pairs) / len(pairs)
        indep = (sum(a["won"] for a, _ in pairs) / len(pairs)) * (sum(b["won"] for _, b in pairs) / len(pairs))
        price = sum(a["ask"] * b["ask"] for a, b in pairs) / len(pairs)
        print(f"  {kind:10s} pairs={len(pairs):5d}  both won {both:5.1%}  if independent {indep:5.1%}  product of prices {price:5.1%}")

    print(f"\n{CUTS[0]} buckets/cuts examined; at 95% ranges, about 1 in 20 would look 'significant' by chance.")


if __name__ == "__main__":
    main()
