"""Disciplined high-probability 2-leg parlays (the owner's recipe), logged each night and
scored from ESPN box scores, on Kalshi and Polymarket US lines side by side.

Recipe (config.SAFE): overs only, each leg priced 90-98c, the player started 80%+ of his
games and plays 28+ minutes, his team is not on the second night of a back-to-back, the
game spread is under 10 and he has no injury tag. Legs come from different games, each
player is used once, legs nearest 90c first, up to three parlays a night per venue.

Prices: Kalshi legs at the ask; Polymarket legs priced from the order book for the
contracts the stake needs, because its best ask is often a fraction of a contract. The
parlay price is the product of the legs (Kalshi combos traded within a few percent of
that, research/; Polymarket combos are priced on their own book, so its number is an
estimate). Fees: Kalshi 0.07*p*(1-p) on the parlay; Polymarket's combo formula at the app
tier (docs.polymarket.us/fees, read 2026-12-23). A leg whose player does not play voids
the parlay and the stake comes back.

Files: data/safe_parlays.json (picks and results), data/nba_box.json (season box scores).
"""
import datetime as dt
import json
import math
import os
import time
from zoneinfo import ZoneInfo

from . import box, espn, kalshi
from . import config as C
from . import polymarket_us as pm
from .net import DATA, get_json

PATH = os.path.join(DATA, "safe_parlays.json")
ET = ZoneInfo("America/New_York")
COLS = {"PTS": ("pts",), "REB": ("reb",), "AST": ("ast",), "3PM": ("tpm",), "PRA": ("pts", "reb", "ast")}


def kalshi_fee(p, theta=None):
    return (C.SAFE["kalshi_combo_fee"] if theta is None else theta) * p * (1 - p)


def pm_combo_fee(p, theta=None):
    """Polymarket US combo taker fee per contract when buying at price p."""
    t = C.SAFE["pm_app_fee"] if theta is None else theta
    return p * (t * (1 - p) + 0.06 * (1 - p) ** 4) + 0.60 * p ** 8 * p * (1 - p)


def load(path=PATH):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)


def save(rows, path=PATH):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rows, f, indent=1)
    os.replace(tmp, path)


def _spread(s):
    """'ATL -2.5' -> 2.5, 'EVEN' -> 0, '' -> None."""
    s = (s or "").strip()
    if s.upper() in ("EVEN", "PK", "PICK"):
        return 0.0
    try:
        return abs(float(s.split()[-1]))
    except (ValueError, IndexError):
        return None


# ---------- tonight's eligible players ----------
def players_tonight(now=None, games=None, form=None, yesterday=None):
    """name key -> player facts, for players the recipe allows tonight. Returns (players, notes)."""
    cfg, S = C.SPORTS["nba"], C.SAFE
    now = now or time.time()
    today = dt.datetime.fromtimestamp(now, ET)
    games = games if games is not None else espn.slate(cfg)
    if form is None:
        box.update()
        form = box.form(box.load(), today.strftime("%Y-%m-%d"))
    if yesterday is None:
        y = (today - dt.timedelta(days=1)).strftime("%Y%m%d")
        yesterday = {g[s]["abbr"] for g in espn.slate(cfg, y) for s in ("away", "home")}
    out, notes = {}, {"games": 0, "skipped_games": []}
    for g in games:
        start = dt.datetime.fromisoformat(g["start"].replace("Z", "+00:00")).timestamp()
        spread = _spread(g.get("spread"))
        if g["state"] != "pre" or start - now < S["min_minutes_to_tip"] * 60:
            continue
        if spread is None or spread >= S["max_game_spread"]:
            notes["skipped_games"].append(f"{g['short']} (spread {g.get('spread') or 'unknown'})")
            continue
        notes["games"] += 1
        for side in ("away", "home"):
            team = g[side]
            if S["skip_back_to_back"] and team["abbr"] in yesterday:
                notes["skipped_games"].append(f"{team['abbr']} on a back-to-back")
                continue
            for aid, p in espn.roster(cfg, team["id"]).items():
                f = form.get(aid)
                if (not f or f["n"] < S["min_games"] or f["start_share"] < S["min_start_share"]
                        or f["mpg"] < S["min_mpg"] or (S["skip_injury_tag"] and p["injury"])):
                    continue
                facts = {"aid": aid, "player": p["name"], "team": team["abbr"], "game_id": g["id"], "game": g["short"],
                         "start": g["start"], "mpg": round(f["mpg"], 1), "start_share": round(f["start_share"], 2),
                         "games_played": f["n"], "game_spread": spread}
                full, short = pm._name_keys(p["name"])
                out[full] = facts
                out.setdefault("~" + short, facts)
    return out, notes


def _match(players, name):
    full, short = pm._name_keys(name)
    return players.get(full) or players.get("~" + short)


# ---------- candidate legs per venue ----------
def kalshi_legs(players, date_code):
    cfg, S = C.SPORTS["nba"], C.SAFE
    out = []
    for stat in S["stats"]:
        for r in kalshi.rungs(cfg["stats"][stat]["series"]):
            if r["date_code"] != date_code or not r["active"] or not r["yes_bid"] or not r["yes_ask"]:
                continue
            ask, bid = r["yes_ask"], r["yes_bid"]
            if not (S["min_price"] <= ask <= S["max_price"]) or ask - bid > S["max_spread_c"] + 1e-9:
                continue
            p = _match(players, r["player"])
            if p:
                out.append(dict(p, venue="kalshi", stat=stat, k=r["k"], price=ask, bid=bid, ref=r["ticker"],
                                label=f"{p['player']} {r['k']}+ {cfg['stats'][stat]['label']}"))
    return out


def pm_legs(players, games):
    cfg, S = C.SPORTS["nba"], C.SAFE
    by_type = {cfg["stats"][s]["pm"]: s for s in S["stats"]}
    evs = pm.events(cfg["pm_league"])
    out = []
    for g in games:
        ev = pm.find_event(evs, g, cfg["alias"])
        if not ev:
            continue
        d = get_json(f"{C.POLYMARKET_US_GATEWAY}/v1/events/slug/{ev['slug']}", ttl=C.POLYMARKET_TTL_S)
        for m in d.get("event", d).get("markets", []):
            stat = by_type.get(m.get("sportsMarketType"))
            name = (m.get("metadata") or {}).get("playerName")
            if not stat or not name or m.get("line") is None or m.get("closed") or not m.get("active", True):
                continue
            ask, bid = pm._px(m.get("bestAskQuote")), pm._px(m.get("bestBidQuote"))
            if ask is None or bid is None or not (S["min_price"] <= ask <= S["max_price"]) or ask - bid > S["max_spread_c"] + 1e-9:
                continue
            p = _match(players, name)
            if p and p["game_id"] == g["id"]:
                k = int(round(m["line"]))
                out.append(dict(p, venue="polymarket_us", stat=stat, k=k, price=ask, bid=bid, ref=m["slug"],
                                label=f"{p['player']} {k}+ {cfg['stats'][stat]['label']}"))
    return out


def pm_depth(leg, contracts):
    """Average price to buy `contracts` YES from the Polymarket book, or None if it is too thin."""
    b = get_json(f"{C.POLYMARKET_US_GATEWAY}/v1/markets/{leg['ref']}/book", ttl=60)
    offers = sorted((float(o["px"]["value"]), float(o["qty"])) for o in b.get("marketData", b).get("offers") or [])
    left, cost = contracts, 0.0
    for price, qty in offers:
        take = min(left, qty)
        cost, left = cost + take * price, left - take
        if left <= 1e-9:
            return round(cost / contracts, 4)
    return None


# ---------- building and logging ----------
def choose(cands, legs=None, n=None, reprice=None, pick=None):
    """Greedy, one leg per player, each parlay's legs from different games. pick="cheapest"
    takes the legs nearest the bottom of the price band first (config.SAFE["pick"]);
    "likeliest" the dearest. `reprice(leg)` may return a new price (or None to drop the leg)
    before it is used."""
    S = C.SAFE
    legs, n, pick = legs or S["legs"], n or S["parlays_per_night"], pick or S["pick"]
    sign = 1 if pick == "cheapest" else -1
    best = {}
    for c in cands:                                  # one rung per player
        if c["aid"] not in best or sign * c["price"] < sign * best[c["aid"]]["price"]:
            best[c["aid"]] = c
    pool = sorted(best.values(), key=lambda c: (sign * c["price"], -c["mpg"], c["label"]))
    used, out, dropped = set(), [], set()
    for _ in range(n):
        cur = []
        for c in pool:
            if c["aid"] in used or c["aid"] in dropped or any(c["game_id"] == x["game_id"] for x in cur):
                continue
            if reprice:
                p = reprice(c)
                if p is None or not (S["min_price"] <= p <= S["max_price"]):
                    dropped.add(c["aid"])
                    continue
                c = dict(c, price=p, quoted=c["price"])
            cur.append(c)
            if len(cur) == legs:
                break
        if len(cur) < legs:
            break
        used |= {x["aid"] for x in cur}
        out.append(cur)
    return out


def _entry(day, venue, legs, now):
    S = C.SAFE
    price = round(math.prod(l["price"] for l in legs), 4)
    fee = kalshi_fee(price) if venue == "kalshi" else pm_combo_fee(price)
    contracts = S["stake"] / (price + fee)
    keep = ("player", "aid", "team", "game", "game_id", "start", "stat", "k", "price", "quoted", "bid", "ref",
            "label", "mpg", "start_share", "game_spread")
    return {"id": f"{day}:{venue}:" + "+".join(l["ref"] for l in legs), "day": day, "venue": venue,
            "logged_at": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec="seconds"),
            "legs": [{k: l[k] for k in keep if k in l} for l in legs],
            "price": price, "fee_per_contract": round(fee, 4), "stake": S["stake"],
            "contracts": round(contracts, 4), "status": "open"}


def build(now=None, venues=None):
    """Tonight's parlays per venue, without saving. Returns {venue: [entry]}, notes."""
    now = now or time.time()
    day = dt.datetime.fromtimestamp(now, ET).strftime("%Y-%m-%d")
    games = espn.slate(C.SPORTS["nba"])
    players, notes = players_tonight(now, games)
    date_code = dt.datetime.fromtimestamp(now, ET).strftime("%y%b%d").upper()
    out = {}
    for venue in venues or C.SAFE["venues"]:
        try:
            if venue == "kalshi":
                picks = choose(kalshi_legs(players, date_code))
            else:
                need = C.SAFE["stake"] / (C.SAFE["min_price"] ** C.SAFE["legs"])
                picks = choose(pm_legs(players, games), reprice=lambda l: pm_depth(l, need))
            out[venue] = [_entry(day, venue, p, now) for p in picks]
        except Exception as e:                       # one venue failing must not stop the other
            notes.setdefault("errors", []).append(f"{venue}: {type(e).__name__}: {e}")
            out[venue] = []
    notes["eligible_players"] = len({p["aid"] for p in players.values()})
    return out, notes


def log(now=None, path=PATH):
    """Record tonight's parlays once per venue per day. Returns the entries added."""
    now = now or time.time()
    day = dt.datetime.fromtimestamp(now, ET).strftime("%Y-%m-%d")
    rows = load(path)
    done = {(r["day"], r["venue"]) for r in rows}
    venues = [v for v in C.SAFE["venues"] if (day, v) not in done]
    if not venues:
        return []
    built, notes = build(now, venues)
    added = [e for v in venues for e in built.get(v, [])]
    for v in venues:                                 # an empty night is recorded too, so it is not retried
        if not built.get(v) and not any(e for e in notes.get("errors", []) if e.startswith(v)):
            added.append({"id": f"{day}:{v}:none", "day": day, "venue": v, "status": "none", "legs": [],
                          "logged_at": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec="seconds"),
                          "note": f"no parlay met the recipe ({notes.get('eligible_players', 0)} eligible players)"})
    save(rows + added, path)
    return added


# ---------- results ----------
def _value(row, stat):
    return sum(row[c] for c in COLS[stat])


def settle(path=PATH, fetch=None):
    """Score open parlays whose games are final. Returns the rows."""
    fetch = fetch or box.game
    rows = load(path)
    cache, changed = {}, False
    for r in rows:
        if r["status"] != "open":
            continue
        results = []
        for l in r["legs"]:
            if l["game_id"] not in cache:
                try:
                    cache[l["game_id"]] = fetch(l["game_id"])
                except Exception:
                    cache[l["game_id"]] = None
            g = cache[l["game_id"]]
            if not g or not g.get("final"):
                results = None
                break
            row = next((p for t in g["teams"] for p in t["players"] if p["id"] == l["aid"]), None)
            l["actual"] = None if row is None else _value(row, l["stat"])
            results.append(None if row is None else l["actual"] >= l["k"])
        if results is None:
            continue
        if any(x is None for x in results):
            r.update(status="void", payout=r["stake"], pnl=0.0)
        else:
            won = all(results)
            payout = round(r["contracts"], 2) if won else 0.0
            r.update(status="won" if won else "lost", payout=payout, pnl=round(payout - r["stake"], 2))
        r["settled_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        changed = True
    if changed:
        save(rows, path)
    return rows


def summary(rows):
    out = {}
    for v in C.SAFE["venues"]:
        rs = [r for r in rows if r["venue"] == v and r["status"] != "none"]
        done = [r for r in rs if r["status"] in ("won", "lost")]
        staked = sum(r["stake"] for r in done)
        pnl = sum(r["pnl"] for r in done)
        out[v] = {"parlays": len(rs), "nights": len({r["day"] for r in rows if r["venue"] == v}),
                  "settled": len(done), "won": sum(r["status"] == "won" for r in done),
                  "void": sum(r["status"] == "void" for r in rs), "open": sum(r["status"] == "open" for r in rs),
                  "staked": round(staked, 2), "pnl": round(pnl, 2), "roi": round(pnl / staked, 4) if staked else None,
                  "hit_rate": round(sum(r["status"] == "won" for r in done) / len(done), 4) if done else None,
                  "avg_price": round(sum(r["price"] for r in done) / len(done), 4) if done else None,
                  "breakeven": round(sum((r["price"] + r["fee_per_contract"]) for r in done) / len(done), 4) if done else None}
    return out
