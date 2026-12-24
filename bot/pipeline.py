"""Build one slate: Kalshi prop ladders priced against de-vigged sportsbook ladders,
with game-log context for each leg and the resulting parlays."""
import datetime as dt
import json
import os
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import config as C
from . import edge, espn, fair, kalshi
from . import polymarket_us as pmus
from .net import DATA


def _hist(games, log_names, k, side):
    vals = [sum(g["stats"].get(n, 0) for n in log_names) for g in games]
    if not vals:
        return None
    hit = [(v >= k) if side == "yes" else (v < k) for v in vals]
    mins = [g["stats"]["minutes"] for g in games if "minutes" in g["stats"]]

    def rate(xs):
        return round(sum(xs) / len(xs), 3) if xs else None
    return {"n": len(vals), "season": rate(hit), "l10": rate(hit[:10]), "l5": rate(hit[:5]),
            "avg": round(sum(vals) / len(vals), 1), "avg_l5": round(sum(vals[:5]) / len(vals[:5]), 1),
            "last": [int(v) for v in vals[:10]], "opps": [g["opp"] for g in games[:10]],
            "min_avg": round(sum(mins) / len(mins), 1) if mins else None,
            "min_l5": round(sum(mins[:5]) / len(mins[:5]), 1) if mins else None}


def _notes(leg, lad, game, teammates_out):
    n = []
    if leg["injury"]:
        n.append(f"{leg['player']} is listed {leg['injury'].lower()} — the leg loses if he sits or is limited.")
    if teammates_out:
        n.append("Teammates out: " + ", ".join(teammates_out[:4]) + ". Usage and minutes shift toward whoever remains.")
    if lad.get("open_line") is not None and lad["line"] is not None and lad["open_line"] != lad["line"]:
        n.append(f"DraftKings moved the main line from {lad['open_line']} to {lad['line']}.")
    elif lad.get("open_p_over") and abs(lad["p_over"] - lad["open_p_over"]) >= 0.03:
        n.append(f"DraftKings over price at {lad['line']} moved from {lad['open_p_over']:.0%} to {lad['p_over']:.0%} since open.")
    h = leg.get("hist")
    if h:
        if h["min_avg"] and abs(h["min_l5"] - h["min_avg"]) >= 3:
            n.append(f"Minutes trend: {h['min_l5']} over the last five games vs {h['min_avg']} on the season.")
        if h["n"] >= 10 and abs(h["l10"] - leg["fair"]) >= 0.2:
            n.append(f"Recent form and price disagree: hit in {h['l10']:.0%} of the last ten, fair value {leg['fair']:.0%}. "
                     "The book usually knows why (role, minutes, opponent); check the news before trusting form.")
    m = re.search(r"-(\d+\.?\d*)", game.get("spread") or "")
    if m and float(m.group(1)) >= 10:
        n.append(f"Spread is {game['spread']}: blowout risk can cut starters' minutes.")
    if leg["src"] == "interp":
        n.append("Fair value is interpolated between two sportsbook rungs, so it is less exact.")
    if not leg["usable"]:
        n.append("Thin or wide quote: fewer than %d contracts at this price, or a spread above %d¢." % (C.MIN_SIZE, C.MAX_SPREAD * 100))
    return n


def build(sport="nba", date=None):
    cfg = C.SPORTS[sport]
    games = espn.slate(cfg, date)
    warnings = []
    by_game = defaultdict(list)
    for stat, scfg in cfg["stats"].items():
        try:
            for r in kalshi.rungs(scfg["series"]):
                by_game[(r["date_code"], r["teams"])].append((stat, r))
        except Exception as e:                      # one missing series should not sink the slate
            warnings.append(f"Kalshi {scfg['series']}: {e}")

    legs, games_out, logs_needed, ctx, unpriced = [], [], set(), {}, []
    pm_events = None
    if C.POLYMARKET_QUOTES and cfg.get("pm_league"):
        try:
            pm_events = pmus.events(cfg["pm_league"])
        except Exception as e:                      # second venue is optional: never sink the slate
            warnings.append(f"Polymarket US events: {e}")
    for g in games:
        al = cfg["alias"]
        key = (g["date_code"], al.get(g["away"]["abbr"], g["away"]["abbr"]) + al.get(g["home"]["abbr"], g["home"]["abbr"]))
        rungs = by_game.get(key, [])
        info = dict(g, kalshi_rungs=len(rungs), priced=0, unmatched=0, injuries=[])
        games_out.append(info)
        if g["state"] != "pre":
            info["note"] = "Already started — pre-game pricing only."
            continue
        people, out_by_team = {}, defaultdict(list)
        for side in ("away", "home"):
            try:
                for aid, a in espn.roster(cfg, g[side]["id"]).items():
                    people[aid] = dict(a, team=g[side]["abbr"])
                    if a["injury"]:
                        info["injuries"].append({"name": a["name"], "team": g[side]["abbr"], "status": a["injury"], "pos": a["pos"]})
                        if a["injury"].lower() == "out":
                            out_by_team[g[side]["abbr"]].append(a["name"])
            except Exception as e:
                warnings.append(f"Roster {g[side]['abbr']}: {e}")
        by_name = {espn.norm(a["name"]): aid for aid, a in people.items()}
        try:
            items = espn.props(cfg, g["id"])
            if items and not any("odds" in i for i in items):
                unpriced.append(g["short"])
            ladders = fair.build_ladders(items, cfg["stats"])
        except Exception as e:
            warnings.append(f"Sportsbook props {g['short']}: {e}")
            ladders = {}
        info["book_ladders"] = len(ladders)
        pm_lad = None
        if pm_events is not None:
            try:
                ev = pmus.find_event(pm_events, g, cfg["alias"])
                pm_lad = pmus.ladder(ev["slug"], cfg["stats"]) if ev else None
                info["pm_event"] = ev["slug"] if ev else None
            except Exception as e:
                warnings.append(f"Polymarket US {g['short']}: {e}")
        for stat, r in rungs:
            aid = by_name.get(espn.norm(r["player"]))
            lad = ladders.get((aid, stat)) if aid else None
            p, src = fair.fair_at(lad, r["k"]) if lad else (None, None)
            if p is None or not r["active"]:
                info["unmatched"] += 1
                continue
            info["priced"] += 1
            label = cfg["stats"][stat]["label"]
            spread = round(r["yes_ask"] - r["yes_bid"], 2)
            two_sided = r["yes_bid"] > 0 and r["yes_ask"] < 1
            for side, price, size, f, best_bid, text in (
                    ("yes", r["yes_ask"], r["ask_size"], p, r["yes_bid"], f"{r['player']} {r['k']}+ {label}"),
                    ("no", round(1 - r["yes_bid"], 2), r["bid_size"], 1 - p, round(1 - r["yes_ask"], 2),
                     f"{r['player']} under {r['k']} {label}")):
                if not 0.02 <= price <= 0.98:
                    continue
                mk = min(edge.maker_bid(f), round(price - 0.01, 2))   # never bid through the ask
                leg = {"id": f"{r['ticker']}:{side}", "ticker": r["ticker"], "side": side, "label": text,
                       "player": r["player"], "aid": aid, "team": people[aid]["team"], "injury": people[aid]["injury"],
                       "game": g["short"], "game_id": g["id"], "start": g["start"], "stat": stat, "k": r["k"],
                       "price": price, "best_bid": best_bid, "spread": spread, "size": size,
                       "volume": r["volume"], "fair": round(f, 4), "src": src,
                       "edge": round(f - price, 4), "maker_bid": mk,
                       "usable": two_sided and size >= C.MIN_SIZE and spread <= C.MAX_SPREAD,
                       "book": {"line": lad["line"], "p_over": lad["p_over"], "hold": lad["hold"]},
                       "alt": {}, **edge.price_leg(f, price)}
                pq = pmus.quote(pm_lad, r["player"], stat, r["k"], side) if pm_lad else None
                if pq:
                    leg["alt"]["polymarket_us"] = pq
                anchored = lad["line"] is not None       # two-sided main line exists for this player
                cheap = price < C.MIN_BET_PRICE          # owner's floor: no buys, taken or resting, below it
                leg["verdict"] = ("pass" if cheap else "bet" if leg["usable"] and anchored and leg["ev"] >= C.MIN_EDGE
                                  else "rest" if two_sided and anchored and mk > best_bid and f >= 0.5 else "pass")
                legs.append(leg)
                logs_needed.add(aid)
                ctx[leg["id"]] = (lad, g, [n for n in out_by_team[people[aid]["team"]] if n != r["player"]])

    if unpriced:
        warnings.append(f"The free ESPN feed lists DraftKings {cfg['label']} prop lines without prices for {len(unpriced)} "
                        "game(s), so no fair value can be computed. This sport needs a paid odds feed (see README).")

    def fetch(aid):
        try:
            return aid, espn.gamelog(cfg, aid)
        except Exception:
            return aid, []
    with ThreadPoolExecutor(8) as ex:
        logs = dict(ex.map(fetch, logs_needed))
    for leg in legs:
        leg["hist"] = _hist(logs.get(leg["aid"], []), cfg["stats"][leg["stat"]]["log"], leg["k"], leg["side"])
        leg["notes"] = _notes(leg, *ctx[leg["id"]])

    legs.sort(key=lambda l: l["roi"], reverse=True)
    parlays = edge.build_parlays(legs)
    n_value = sum(p["ev"] > 0 and not p["same_game"] for p in parlays["value"])
    usable = [l for l in legs if l["usable"]]
    slate = {"sport": sport, "label": cfg["label"], "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "games": games_out, "legs": legs, "parlays": parlays, "warnings": warnings,
             "summary": {"legs": len(legs), "usable": len(usable),
                         "bets": sum(l["verdict"] == "bet" for l in legs),
                         "rest": sum(l["verdict"] == "rest" for l in legs),
                         "avg_roi_usable": round(sum(l["roi"] for l in usable) / len(usable), 4) if usable else None,
                         "pm_matched": sum(bool(l["alt"]) for l in legs),
                         "parlay_bets": n_value},
             "config": {"taker_fee": C.TAKER_FEE, "min_edge": C.MIN_EDGE, "min_bet_price": C.MIN_BET_PRICE, "maker_margin": C.MAKER_MARGIN,
                        "min_size": C.MIN_SIZE, "parlay_min_p": C.PARLAY_MIN_P,
                        "bankroll": C.PAPER_BANKROLL, "kelly_fraction": C.KELLY_FRACTION,
                        "max_stake_pct": C.MAX_STAKE_PCT, "log_before_min": C.PAPER_LOG_BEFORE_MIN}}
    os.makedirs(os.path.join(DATA, "slates"), exist_ok=True)
    with open(os.path.join(DATA, "slates", f"{sport}_latest.json"), "w") as f:
        json.dump(slate, f)
    return slate
