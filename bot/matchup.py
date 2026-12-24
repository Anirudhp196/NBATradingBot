"""The owner's matchup parlays: a second disciplined track (2026-12-23), logged each night
next to bot/safe.py's parlays so the two ideas can be compared on the same slates.

The rule as the owner stated it in the first session (config.MATCHUP):
  - each team's top-usage player (usage % from this season's box scores, among players with
    8+ games and 25+ minutes a game; it matched Basketball-Reference to a median 0.2 points);
  - his opponent is one of the 5 teams allowing the most PRA to his position this season
    (positions from Basketball-Reference, PRA allowed per game from box scores);
  - the highest alternate PRA line he cleared in 90%+ of this season's games and of his games
    against tonight's opponent this season and last (with no head-to-head games, the season
    test alone, and the leg says so);
  - 2-3 such legs on one parlay (same-game legs allowed, as in his rule and on Polymarket's
    combos), priced on Polymarket US, which lists the low PRA lines Kalshi usually does not.
Added only to make it tradable: no injury tag, game not starting within 15 minutes, and the
leg must cost at most 98c from the order book for the stake.

Every qualifying leg is also recorded on its own, as if $10 were bought alone, so the legs'
hit rate can be compared with their price even on nights with a single leg. Scored from ESPN
box scores by safe.settle. File: data/matchup_parlays.json. Positions: data/positions.json
(Basketball-Reference, fetched at most once a day; the last good copy if the fetch fails).
"""
import collections
import datetime as dt
import json
import math
import os
import re
import time
from zoneinfo import ZoneInfo

from . import box, espn, safe
from . import config as C
from . import polymarket_us as pm
from .net import DATA, get_json, get_text

PATH = os.path.join(DATA, "matchup_parlays.json")
POS_PATH = os.path.join(DATA, "positions.json")
BREF = "https://www.basketball-reference.com/leagues/NBA_2027_advanced.html"
POSITIONS = ("PG", "SG", "SF", "PF", "C")
ET = ZoneInfo("America/New_York")


def _nth(n):
    if n is None:
        return "?"
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _pra(p):
    return p["pts"] + p["reb"] + p["ast"]


# ---------- positions ----------
def parse_bref(html):
    """Basketball-Reference advanced table -> {name key: position}. A traded player's first row wins."""
    out = {}
    for row in html.split("<tr")[1:]:
        n = re.search(r'data-stat="name_display"[^>]*>(?:<a[^>]*>)?([^<]+)', row)
        p = re.search(r'data-stat="pos"[^>]*>([^<]*)<', row)
        if n and p and p.group(1) in POSITIONS:
            out.setdefault(espn.norm(n.group(1)), p.group(1))
    return out


def positions():
    try:
        pos = parse_bref(get_text(BREF, ttl=86400))     # one request a day; they ask for <= 20 a minute
        if len(pos) > 300:
            safe.save(pos, POS_PATH)
            return pos
    except Exception:
        pass
    return safe.load(POS_PATH) or {}


# ---------- season facts from box scores ----------
def season_facts(games, before, pos):
    """Facts as of the morning of `before` (YYYY-MM-DD): each player's games, usage, team,
    each team's top-usage player, and each team's defence rank by position (1 = most PRA allowed)."""
    M = C.MATCHUP
    hist = collections.defaultdict(list)                 # aid -> [(date, opp, row, team totals)]
    allowed = collections.defaultdict(list)              # team -> [Counter(pos -> PRA allowed)]
    for g in sorted(games, key=lambda g: g["date"]):
        if g["date"] >= before:
            continue
        a, b = g["teams"]
        for t, o in ((a, b), (b, a)):
            per = collections.Counter()
            for p in o["players"]:
                if pos.get(espn.norm(p["name"])):
                    per[pos[espn.norm(p["name"])]] += _pra(p)
            allowed[t["team"]].append(per)
            for p in t["players"]:
                hist[p["id"]].append((g["date"], o["team"], p, t))
    usage, team, mpg = {}, {}, {}
    for aid, rows in hist.items():
        num = sum((p["fga"] + 0.44 * p["fta"] + p["tov"]) * (t["team_min"] / 5) for _, _, p, t in rows)
        den = sum(p["min"] * (t["fga"] + 0.44 * t["fta"] + t["tov"]) for _, _, p, t in rows)
        usage[aid] = 100 * num / den if den else 0.0
        team[aid] = rows[-1][3]["team"]
        mpg[aid] = sum(p["min"] for _, _, p, _ in rows) / len(rows)
    top = {}
    for aid in hist:
        if len(hist[aid]) >= M["min_games"] and mpg[aid] >= M["min_mpg"]:
            t = team[aid]
            if t not in top or usage[aid] > usage[top[t]]:
                top[t] = aid
    rank = {}
    for p in POSITIONS:
        avg = {t: sum(c[p] for c in v) / len(v) for t, v in allowed.items() if len(v) >= M["min_team_games"]}
        rank[p] = {t: i + 1 for i, t in enumerate(sorted(avg, key=avg.get, reverse=True))}
    return {"hist": hist, "usage": usage, "team": team, "mpg": mpg, "top": top, "rank": rank}


def last_season_vs(aid, opp):
    """PRA in last season's games against `opp` (ESPN game log)."""
    out = []
    for g in espn.gamelog(C.SPORTS["nba"], aid, season=C.MATCHUP["last_season"]):
        if g["opp"].split()[-1:] == [opp]:
            out.append(sum(g["stats"].get(n, 0.0) for n in C.SPORTS["nba"]["stats"]["PRA"]["log"]))
    return out


def pick_line(lines, season, h2h, hit=None):
    """Lines the rule allows, highest first: cleared in >= hit of season games and of h2h games (if any)."""
    hit = C.MATCHUP["hit"] if hit is None else hit
    ok = []
    for ln in sorted(lines, key=lambda x: -x["k"]):
        s = sum(v >= ln["k"] for v in season) / len(season)
        h = sum(v >= ln["k"] for v in h2h) / len(h2h) if h2h else None
        if s >= hit and (h is None or h >= hit):
            ok.append(dict(ln, season_hit=round(s, 3), h2h_hit=None if h is None else round(h, 3)))
    return ok


def choose(legs, one_per_game=None):
    """One parlay of 2-3 legs, the legs he'd rate best (highest season hit rate) first. Same-game
    legs are allowed unless config says one per game; each team gives at most one leg anyway."""
    M = C.MATCHUP
    one_per_game = M["one_per_game"] if one_per_game is None else one_per_game
    ranked = sorted(legs, key=lambda l: (-l["season_hit"], l["price"], l["label"]))
    if one_per_game:
        best = {}
        for l in ranked:
            best.setdefault(l["game_id"], l)
        ranked = sorted(best.values(), key=lambda l: (-l["season_hit"], l["price"], l["label"]))
    pick = ranked[:M["legs_max"]]
    return pick if len(pick) >= M["legs_min"] else []


# ---------- tonight ----------
def _pm_lines(markets, name):
    stat_type = C.SPORTS["nba"]["stats"][C.MATCHUP["stat"]]["pm"]
    full, short = pm._name_keys(name)
    out = []
    for m in markets:
        who = (m.get("metadata") or {}).get("playerName")
        if m.get("sportsMarketType") != stat_type or not who or m.get("line") is None or m.get("closed"):
            continue
        f2, s2 = pm._name_keys(who)
        if f2 == full or s2 == short:
            out.append({"k": int(round(m["line"])), "ref": m["slug"], "quoted": pm._px(m.get("bestAskQuote")),
                        "bid": pm._px(m.get("bestBidQuote"))})
    return out


def build(now=None):
    """Tonight's check of every team's top-usage player, the qualifying legs, and the parlay. No saving."""
    cfg, M = C.SPORTS["nba"], C.MATCHUP
    now = now or time.time()
    day = dt.datetime.fromtimestamp(now, ET).strftime("%Y-%m-%d")
    games = espn.slate(cfg)
    box.update()
    pos = positions()
    F = season_facts(box.load(), day, pos)
    evs = pm.events(cfg["pm_league"])
    need = M["stake"] / (0.9 ** M["legs_max"])              # contracts a $10 parlay of ~90c legs buys
    checked, legs, notes = [], [], []
    for g in games:
        start = dt.datetime.fromisoformat(g["start"].replace("Z", "+00:00")).timestamp()
        if g["state"] != "pre" or start - now < M["min_minutes_to_tip"] * 60:
            continue
        markets = None
        for side, other in (("away", "home"), ("home", "away")):
            t, o = g[side]["abbr"], g[other]["abbr"]
            row = {"team": t, "opp": o, "game": g["short"], "start": g["start"]}
            checked.append(row)
            aid = F["top"].get(t)
            if not aid:
                row["why"] = "no player with 8+ games at 25+ minutes"
                continue
            rows = F["hist"][aid]
            name = rows[-1][2]["name"]
            p = pos.get(espn.norm(name))
            row.update(player=name, aid=aid, usage=round(F["usage"][aid], 1), mpg=round(F["mpg"][aid], 1), pos=p,
                       def_rank=F["rank"].get(p, {}).get(o), games=len(rows))
            if not p:
                row["why"] = "position unknown"
                continue
            if row["def_rank"] is None or row["def_rank"] > M["worst_defences"]:
                row["why"] = (f"{o} is the {_nth(row['def_rank'])}-worst defence against {p}s; the rule needs "
                              f"one of the {M['worst_defences']} worst")
                continue
            if M["skip_injury_tag"]:
                inj = espn.roster(cfg, g[side]["id"]).get(aid, {}).get("injury")
                if inj:
                    row["why"] = f"injury tag: {inj}"
                    continue
            season = [_pra(r[2]) for r in rows]
            h2h = [_pra(r[2]) for r in rows if r[1] == o]
            try:
                h2h += last_season_vs(aid, o)
            except Exception as e:
                notes.append(f"{name}: last season's games not loaded ({type(e).__name__})")
            row["h2h"] = h2h
            if markets is None:
                ev = pm.find_event(evs, g, cfg["alias"])
                markets = (get_json(f"{C.POLYMARKET_US_GATEWAY}/v1/events/slug/{ev['slug']}", ttl=C.POLYMARKET_TTL_S)
                           .get("event", {}).get("markets", [])) if ev else []
            lines = _pm_lines(markets, name)
            ok = pick_line(lines, season, h2h)
            if not lines:
                row["why"] = "Polymarket lists no PRA line for him"
                continue
            if not ok:
                low = min(l["k"] for l in lines)
                row["why"] = (f"lowest Polymarket line {low}+ cleared in {sum(v >= low for v in season)}/{len(season)} games"
                              + (f", {sum(v >= low for v in h2h)}/{len(h2h)} vs {o}" if h2h else ""))
                continue
            for ln in ok:                                    # highest allowed line the book can fill
                price = safe.pm_depth(ln, need)
                if price is None:
                    continue
                if price > M["max_price"]:
                    break
                leg = {"player": name, "aid": aid, "team": t, "opp": o, "game": g["short"], "game_id": g["id"],
                       "start": g["start"], "stat": M["stat"], "k": ln["k"], "price": price, "quoted": ln["quoted"],
                       "bid": ln["bid"], "ref": ln["ref"], "label": f"{name} {ln['k']}+ pts+reb+ast",
                       "pos": p, "usage": row["usage"], "def_rank": row["def_rank"], "season_hit": ln["season_hit"],
                       "h2h_hit": ln["h2h_hit"], "h2h_n": len(h2h), "season_n": len(season)}
                legs.append(leg)
                row.update(line=ln["k"], price=price, season_hit=ln["season_hit"], h2h_hit=ln["h2h_hit"], why=None, leg=True)
                break
            else:
                row["why"] = f"{ok[0]['k']}+ qualifies but the book is too thin for ${M['stake']:.0f}"
            if not row.get("leg") and "why" not in row:
                row["why"] = f"{ok[0]['k']}+ qualifies but costs more than {M['max_price'] * 100:.0f}¢"
    parlay = choose(legs)
    return {"day": day, "checked": checked, "legs": legs, "parlay": parlay, "notes": notes}


def _parlay_entry(day, legs, now):
    M = C.MATCHUP
    price = round(math.prod(l["price"] for l in legs), 4)
    fee = safe.pm_combo_fee(price)
    return {"id": f"{day}:matchup:" + "+".join(l["ref"] for l in legs), "day": day, "kind": "parlay",
            "venue": "polymarket_us", "logged_at": _iso(now), "legs": legs, "price": price,
            "fee_per_contract": round(fee, 4), "stake": M["stake"], "contracts": round(M["stake"] / (price + fee), 4),
            "status": "open"}


def _leg_entry(day, leg, in_parlay, now):
    """The leg on its own, as if $10 were bought alone at the Polymarket app taker fee."""
    M = C.MATCHUP
    fee = M["single_fee"] * leg["price"] * (1 - leg["price"])
    return {"id": f"{day}:matchup-leg:{leg['ref']}", "day": day, "kind": "leg", "venue": "polymarket_us",
            "logged_at": _iso(now), "legs": [leg], "price": leg["price"], "fee_per_contract": round(fee, 4),
            "stake": M["stake"], "contracts": round(M["stake"] / (leg["price"] + fee), 4), "in_parlay": in_parlay,
            "status": "open"}


def _iso(now):
    return dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec="seconds")


def entries(b, now):
    """Rows for one night: the check of every team, the parlay (if 2+ legs), each leg on its own."""
    ids = {l["ref"] for l in b["parlay"]}
    out = [{"id": f"{b['day']}:matchup-night", "day": b["day"], "kind": "night", "status": "none",
            "logged_at": _iso(now), "checked": b["checked"], "notes": b["notes"]}]
    if b["parlay"]:
        out.append(_parlay_entry(b["day"], b["parlay"], now))
    out += [_leg_entry(b["day"], l, l["ref"] in ids, now) for l in b["legs"]]
    return out


def log(now=None, path=PATH):
    """Record tonight once. Returns the rows added."""
    now = now or time.time()
    day = dt.datetime.fromtimestamp(now, ET).strftime("%Y-%m-%d")
    rows = safe.load(path)
    if any(r["day"] == day for r in rows):
        return []
    added = entries(build(now), now)
    safe.save(rows + added, path)
    return added


def settle(path=PATH, fetch=None):
    return safe.settle(path, fetch)                  # same scoring: box score, a player who sat voids


def summary(rows):
    out = {"nights": len({r["day"] for r in rows if r.get("kind") == "night"})}
    for kind in ("parlay", "leg"):
        rs = [r for r in rows if r.get("kind") == kind]
        done = [r for r in rs if r["status"] in ("won", "lost")]
        staked, pnl = sum(r["stake"] for r in done), sum(r["pnl"] for r in done)
        out[kind] = {"n": len(rs), "settled": len(done), "won": sum(r["status"] == "won" for r in done),
                     "void": sum(r["status"] == "void" for r in rs), "open": sum(r["status"] == "open" for r in rs),
                     "staked": round(staked, 2), "pnl": round(pnl, 2), "roi": round(pnl / staked, 4) if staked else None,
                     "hit_rate": round(sum(r["status"] == "won" for r in done) / len(done), 4) if done else None,
                     "breakeven": round(sum(r["price"] + r["fee_per_contract"] for r in done) / len(done), 4) if done else None}
    return out
