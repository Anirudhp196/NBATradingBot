"""Backtest the owner's "usage x defence-vs-position x hit rate" PRA rule on Kalshi.

Rule as stated (2026-12-23): take a team's top-usage player whose opponent is bottom 5 at
guarding his position; on the alt PRA ladder, take the line he has cleared in about 90% of
his games this season and in his games against tonight's opponent; parlay 2-3 of them.

Everything is computed as of the morning of each game day, from games before it:
  usage %      Basketball-Reference formula from ESPN box scores
  defence/pos  PRA allowed per game to opponents at each position (PG/SG/SF/PF/C from
               Basketball-Reference; the most-allowed 5 teams are "bottom 5")
  hit rates    season games before the date; head-to-head adds last season's games
Prices are the last hourly Kalshi quote before tip (research/pull_pregame.py), bought at
the ask with the 0.07*p*(1-p) taker fee. Kalshi's own settlement is the result.

Inputs (run from this folder): nba_box.json (pull_box.py), KXNBAPRA_settled.json and
KXNBAPRA_pregame.json (download_settled.py, pull_pregame.py), bref_advanced_2027.json.
Fetches last season's ESPN game logs for candidates into prev_logs/ (cached).
    python3 backtest_matchup.py
"""
import collections
import datetime as dt
import gzip
import json
import math
import os
import random
import re
import ssl
import sys
import time
import unicodedata
import urllib.request

import certifi

FEE = 0.07
MIN_GAMES = 8          # player games before the date for a season hit rate
MIN_TEAM_GAMES = 8     # team games before the date for a defence ranking
MIN_MPG = 25
HIT = 0.90             # "approximately 90%"
MAX_SPREAD = 0.06
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
CTX = ssl.create_default_context(cafile=certifi.where())


def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def pra(p):
    return p["pts"] + p["reb"] + p["ast"]


def fee(p):
    return FEE * p * (1 - p)


# ---------- load ----------
games = json.load(open("nba_box.json"))
bref = {}
for r in json.load(open("bref_advanced_2027.json")):
    if r["pos"] in ("PG", "SG", "SF", "PF", "C") and norm(r["name_display"]) not in bref:
        bref[norm(r["name_display"])] = {"pos": r["pos"], "usg": float(r["usg_pct"] or 0), "g": int(r["games"] or 0)}

settled = json.load(open("KXNBAPRA_settled.json"))
pre = json.load(open("KXNBAPRA_pregame.json"))
rungs = collections.defaultdict(list)          # (date, player norm) -> rungs with a pre-game quote
for m in settled:
    q = pre.get(m["ticker"])
    if not q or m["result"] not in ("yes", "no") or q["ask"] is None or q["bid"] is None:
        continue
    ask, bid = float(q["ask"]), float(q["bid"])
    if not (0.01 <= ask <= 0.99) or bid <= 0 or ask - bid > MAX_SPREAD + 1e-9:
        continue
    t = m["event_ticker"].split("-")[1]
    date = f"20{t[:2]}-{MONTHS[t[2:5]]:02d}-{t[5:7]}"
    name = m["yes_sub_title"].split(":")[0]
    rungs[(date, norm(name))].append({"ticker": m["ticker"], "k": int(round(m["floor_strike"] + 0.5)),
                                      "ask": ask, "bid": bid, "yes": m["result"] == "yes", "name": name})

# ---------- per-player history from box scores ----------
hist = collections.defaultdict(list)           # aid -> [(date, opp, team, line, team totals)]
by_date = collections.defaultdict(list)        # date -> [(team, opp)]
team_games = collections.defaultdict(list)     # team -> [(date, {pos: PRA allowed})]
names = {}
for g in games:
    a, b = g["teams"]
    for t, o in ((a, b), (b, a)):
        by_date[g["date"]].append((t["team"], o["team"]))
        allowed = collections.Counter()
        for p in o["players"]:
            pos = bref.get(norm(p["name"]), {}).get("pos")
            if pos:
                allowed[pos] += pra(p)
        team_games[t["team"]].append((g["date"], allowed))
        for p in t["players"]:
            names[p["id"]] = p["name"]
            hist[p["id"]].append((g["date"], o["team"], t["team"], p, t))


def usage(rows):
    num = sum((p["fga"] + 0.44 * p["fta"] + p["tov"]) * (t["team_min"] / 5) for _, _, _, p, t in rows)
    den = sum(p["min"] * (t["fga"] + 0.44 * t["fta"] + t["tov"]) for _, _, _, p, t in rows)
    return 100 * num / den if den else 0


def dvp_rank(date):
    """Position -> teams ordered from most PRA allowed (worst defence) to least."""
    out = {}
    for pos in ("PG", "SG", "SF", "PF", "C"):
        avg = {}
        for team, rows in team_games.items():
            prior = [al[pos] for d, al in rows if d < date]
            if len(prior) >= MIN_TEAM_GAMES:
                avg[team] = sum(prior) / len(prior)
        out[pos] = sorted(avg, key=avg.get, reverse=True)
    return out


# ---------- last season's logs for head-to-head ----------
os.makedirs("prev_logs", exist_ok=True)


def prev_season(aid):
    path = f"prev_logs/{aid}.json"
    if not os.path.exists(path):
        url = f"https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{aid}/gamelog?season=2026"
        req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0", "Accept-Encoding": "gzip"})
        try:
            r = urllib.request.urlopen(req, timeout=30, context=CTX)
            b = r.read()
            d = json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)
        except Exception:
            d = {}
        rows = []
        nm, meta = d.get("names", []), d.get("events", {})
        for st in d.get("seasonTypes", []):
            if "Regular" not in st.get("displayName", ""):
                continue
            for cat in st.get("categories", []):
                for ev in cat.get("events", []):
                    s = dict(zip(nm, ev.get("stats", [])))
                    try:
                        v = sum(float(s[k]) for k in ("points", "totalRebounds", "assists"))
                    except (KeyError, ValueError):
                        continue
                    rows.append({"opp": meta.get(ev["eventId"], {}).get("opponent", {}).get("abbreviation", ""), "pra": v})
        json.dump(rows, open(path, "w"))
        time.sleep(0.4)
    return json.load(open(path))


# ---------- build candidate legs per day ----------
def legs_for(date, ranks):
    """Every player on tonight's slate with enough games, and the facts each rule needs."""
    out = []
    tonight = dict(by_date.get(date, []))
    team_of, prior = {}, {}
    for aid, rows in hist.items():
        before = [r for r in rows if r[0] < date]
        if len(before) >= MIN_GAMES:
            prior[aid] = before
            team_of[aid] = before[-1][2]
    usg = {aid: usage(rows) for aid, rows in prior.items()}
    top_team = {}
    for aid, rows in prior.items():
        mpg = sum(r[3]["min"] for r in rows) / len(rows)
        if mpg < MIN_MPG:
            continue
        t = team_of[aid]
        if t not in top_team or usg[aid] > usg[top_team[t]]:
            top_team[t] = aid
    league_top = sorted((a for a in prior if sum(r[3]["min"] for r in prior[a]) / len(prior[a]) >= MIN_MPG),
                        key=usg.get, reverse=True)[:30]
    for aid, rows in prior.items():
        team = team_of[aid]
        if team not in tonight:
            continue
        opp = tonight[team]
        mpg = sum(r[3]["min"] for r in rows) / len(rows)
        if mpg < MIN_MPG:
            continue
        rs = rungs.get((date, norm(names[aid])))
        if not rs:
            continue
        pos = bref.get(norm(names[aid]), {}).get("pos")
        order = ranks.get(pos, [])
        vals = [pra(r[3]) for r in rows]
        out.append({"date": date, "aid": aid, "name": names[aid], "team": team, "opp": opp, "pos": pos,
                    "usg": round(usg[aid], 1), "mpg": round(mpg, 1),
                    "team_top": top_team.get(team) == aid, "league_top": aid in league_top,
                    "dvp_rank": (len(order) - order.index(opp)) if opp in order else None,   # 30 = worst
                    "dvp_n": len(order), "vals": vals, "h2h_now": [pra(r[3]) for r in rows if r[1] == opp],
                    "rungs": sorted(rs, key=lambda r: r["k"])})
    return out


def pick_rung(c, h2h=None, hit=HIT):
    """Highest Kalshi rung he cleared in >= hit of season games (and of h2h games, if given)."""
    best = None
    for r in c["rungs"]:
        season = sum(v >= r["k"] for v in c["vals"]) / len(c["vals"])
        if season < hit:
            continue
        if h2h is not None and h2h and sum(v >= r["k"] for v in h2h) / len(h2h) < hit:
            continue
        best = dict(r, season=season)
    return best


def summarize(label, legs):
    if not legs:
        print(f"{label:58s}  n=0")
        return
    cost = sum(l["ask"] + fee(l["ask"]) for l in legs)
    pnl = sum(l["yes"] - l["ask"] - fee(l["ask"]) for l in legs)
    mk = sum(l["yes"] - l["bid"] for l in legs) / sum(l["bid"] for l in legs)
    days = collections.defaultdict(list)
    for l in legs:
        days[l["date"]].append(l)
    keys = list(days)
    rnd, boots = random.Random(1), []
    for _ in range(2000):
        s = [l for k in (rnd.choice(keys) for _ in keys) for l in days[k]]
        c = sum(l["ask"] + fee(l["ask"]) for l in s)
        boots.append(sum(l["yes"] - l["ask"] - fee(l["ask"]) for l in s) / c)
    boots.sort()
    hist_rate = sum(l["season"] for l in legs) / len(legs)
    print(f"{label:58s}  n={len(legs):4d}  days={len(keys):2d}  history {hist_rate:5.1%}  "
          f"hit {sum(l['yes'] for l in legs) / len(legs):5.1%}  avg ask {sum(l['ask'] for l in legs) / len(legs):5.1%}  "
          f"ROI {pnl / cost:+6.1%} [{boots[50]:+.1%}, {boots[1949]:+.1%}]  bid-fill ROI {mk:+.1%}")


def parlays(legs, size):
    """Each night, the `size` qualifying legs he'd rate best (highest season hit rate), one per game."""
    out = []
    days = collections.defaultdict(list)
    for l in legs:
        days[l["date"]].append(l)
    for d, ls in sorted(days.items()):
        ls = sorted(ls, key=lambda l: (-l["season"], l["ask"]))
        pick, games_used = [], set()
        for l in ls:
            g = frozenset((l["team"], l["opp"]))
            if g not in games_used:
                pick.append(l)
                games_used.add(g)
            if len(pick) == size:
                break
        if len(pick) == size:
            price = math.prod(l["ask"] for l in pick)
            out.append({"date": d, "price": price, "win": all(l["yes"] for l in pick), "p_hist": math.prod(l["season"] for l in pick)})
    if not out:
        return f"{size}-leg: no nights"
    cost = sum(p["price"] + fee(p["price"]) for p in out)
    pnl = sum(p["win"] - p["price"] - fee(p["price"]) for p in out)
    return (f"{size}-leg: {len(out)} nights, won {sum(p['win'] for p in out)} ({sum(p['win'] for p in out) / len(out):.0%}), "
            f"avg price {sum(p['price'] for p in out) / len(out):.0%}, history implied {sum(p['p_hist'] for p in out) / len(out):.0%}, "
            f"ROI {pnl / cost:+.1%} (same stake each night)")


def every_rung(all_c):
    """The rule's ingredients tested on every quoted Kalshi rung, since its 90% lines are rarely listed."""
    rows = []
    for c in all_c:
        for r in c["rungs"]:
            rows.append(dict(c, **r, season=sum(v >= r["k"] for v in c["vals"]) / len(c["vals"]),
                             l10=sum(v >= r["k"] for v in c["vals"][-10:]) / len(c["vals"][-10:])))
    print(f"\nEvery quoted rung, buying YES at the ask ({len(rows)} rungs; rungs of one player-night win or lose together,"
          " so the ranges resample whole days):")

    def tier(c):
        if c["dvp_rank"] is None:
            return None
        worst = c["dvp_n"] - c["dvp_rank"] + 1          # 1 = allows the most PRA to his position
        return "bottom 5" if worst <= 5 else "bottom 6-10" if worst <= 10 else "middle" if worst <= c["dvp_n"] - 5 else "top 5"
    print(" 1) Matchup: opponent's rank at defending his position (PRA allowed per game)")
    for who, f in (("team's top-usage player", lambda c: c["team_top"]), ("league top-30 usage", lambda c: c["league_top"]),
                   ("every 25+ mpg player", lambda c: True)):
        for t in ("bottom 5", "bottom 6-10", "middle", "top 5"):
            summarize(f"    {who:24s} vs {t}", [r for r in rows if f(r) and tier(r) == t])
    print(" 2) History vs price: (share of his games this season he cleared the line) minus Kalshi ask")
    for lo, hi in ((-1, -0.1), (-0.1, 0), (0, 0.1), (0.1, 0.2), (0.2, 1.01)):
        summarize(f"    history - ask in [{lo:+.0%}, {min(hi, 1):+.0%})", [r for r in rows if lo <= r["season"] - r["ask"] < hi])
    print("    same, last 10 games only")
    for lo, hi in ((-1, -0.1), (-0.1, 0), (0, 0.1), (0.1, 0.2), (0.2, 1.01)):
        summarize(f"    last-10 - ask in [{lo:+.0%}, {min(hi, 1):+.0%})",
                  [dict(r, season=r["l10"]) for r in rows if lo <= r["l10"] - r["ask"] < hi])
    print(" 3) Both: team top-usage, bottom-10 defence, history at least 10 points above the ask")
    summarize("    combined", [r for r in rows if r["team_top"] and tier(r) in ("bottom 5", "bottom 6-10") and r["season"] - r["ask"] >= 0.1])
    summarize("    same, any 25+ mpg player", [r for r in rows if tier(r) in ("bottom 5", "bottom 6-10") and r["season"] - r["ask"] >= 0.1])

    need = sorted({r["aid"] for r in rows})
    print(f"\nfetching last season's game logs for {len(need)} players (cached in prev_logs/)...", file=sys.stderr)
    prev = {aid: prev_season(aid) for aid in need}
    h = []
    for r in rows:
        games_vs = r["h2h_now"] + [g["pra"] for g in prev[r["aid"]] if g["opp"] == r["opp"]]
        if games_vs:
            h.append(dict(r, season=sum(v >= r["k"] for v in games_vs) / len(games_vs), h2h_n=len(games_vs)))
    print(f" 4) Head-to-head: share of his games vs tonight's opponent (this season + last) he cleared the line, minus ask"
          f" ({len(h)} rungs with at least one such game, median {sorted(x['h2h_n'] for x in h)[len(h) // 2]} games)")
    for lo, hi in ((-1, -0.2), (-0.2, 0), (0, 0.2), (0.2, 0.4), (0.4, 1.01)):
        summarize(f"    h2h - ask in [{lo:+.0%}, {min(hi, 1):+.0%})", [x for x in h if lo <= x["season"] - x["ask"] < hi])
    summarize("    cleared it in every h2h game (2+ games)", [x for x in h if x["season"] == 1 and x["h2h_n"] >= 2])


def main():
    dates = sorted({d for d, _ in rungs})
    all_c = []
    for d in dates:
        all_c += legs_for(d, dvp_rank(d))
    print(f"Kalshi PRA game days with pre-game quotes: {len(dates)} ({dates[0]} to {dates[-1]}); "
          f"player-nights with >= {MIN_GAMES} games, >= {MIN_MPG} mpg and a quoted ladder: {len(all_c)}")
    print(f"position known for {sum(c['pos'] is not None for c in all_c) / len(all_c):.0%}; "
          f"defence ranking available for {sum(c['dvp_rank'] is not None for c in all_c) / len(all_c):.0%}\n")

    bottom5 = lambda c: c["dvp_rank"] is not None and c["dvp_rank"] >= c["dvp_n"] - 4
    top5 = lambda c: c["dvp_rank"] is not None and c["dvp_rank"] <= 5
    groups = {
        "A  every 25+ mpg player, highest 90% rung": lambda c: True,
        "B  team's top-usage player": lambda c: c["team_top"],
        "C  team top-usage vs bottom-5 defence at his position": lambda c: c["team_top"] and bottom5(c),
        "C' team top-usage vs TOP-5 defence (opposite, control)": lambda c: c["team_top"] and top5(c),
        "D  league top-30 usage vs bottom-5 defence": lambda c: c["league_top"] and bottom5(c),
    }
    chosen = {}
    for label, f in groups.items():
        ls = [dict(c, **r) for c in all_c if f(c) for r in [pick_rung(c)] if r]
        chosen[label] = ls
        summarize(label, ls)

    # Head-to-head needs last season too: fetch logs only for the matchup candidates.
    cands = [c for c in all_c if (c["team_top"] or c["league_top"]) and bottom5(c)]
    need = sorted({c["aid"] for c in cands})
    print(f"\nfetching last season's game logs for {len(need)} players (cached in prev_logs/)...", file=sys.stderr)
    prev = {aid: prev_season(aid) for aid in need}
    full = []
    for c in cands:
        if not c["team_top"]:
            continue
        espn_opp = c["opp"]
        last = [r["pra"] for r in prev[c["aid"]] if r["opp"] == espn_opp]
        h2h = c["h2h_now"] + last
        r = pick_rung(c, h2h=h2h)
        if r and h2h:
            full.append(dict(c, **r, h2h_n=len(h2h)))
    summarize("E  = C + cleared it in >= 90% of h2h games (this + last season)", full)
    no_h2h_needed = [dict(c, **r) for c in cands if c["team_top"] for r in [pick_rung(c)] if r]

    # How often the history-implied 90% shows up in the result, across everything.
    print("\nCalibration of 'cleared it in X% of games this season' vs Kalshi price, all candidates in A:")
    a = chosen["A  every 25+ mpg player, highest 90% rung"]
    for lo, hi in ((0.9, 0.95), (0.95, 1.01)):
        s = [l for l in a if lo <= l["season"] < hi]
        if s:
            print(f"  history {lo:.0%}-{min(hi, 1):.0%}: n={len(s)}  history avg {sum(l['season'] for l in s) / len(s):.1%}  "
                  f"Kalshi ask avg {sum(l['ask'] for l in s) / len(s):.1%}  actual hit {sum(l['yes'] for l in s) / len(s):.1%}")

    print("\nParlays, one leg per game, best-rated legs each night (price = product of leg asks; taker fee on the combo):")
    for label, ls in (("C (no h2h)", no_h2h_needed), ("E (full rule)", full)):
        for n in (2, 3):
            print(f"  {label:14s} {parlays(ls, n)}")

    every_rung(all_c)
    json.dump({"E": full, "C": no_h2h_needed}, open("backtest_matchup_legs.json", "w"), default=str)
    print("\nlegs written to backtest_matchup_legs.json")


if __name__ == "__main__":
    main()
