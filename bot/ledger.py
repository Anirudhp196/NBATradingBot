"""Paper trading: log each slate's picks, settle them from Kalshi results, and keep
a price snapshot of every leg so closing-line value and calibration can be measured.

Three strategies are logged side by side on every slate so they can be compared:
  edge-singles     every leg the rule calls a bet, sized by fractional Kelly
  edge-parlay      the best-value cross-game parlays
  hit-rate-parlay  the most probable cross-game parlays regardless of price (baseline)
"""
import datetime as dt
import json
import os
from collections import defaultdict
from zoneinfo import ZoneInfo

from . import config as C
from . import edge, kalshi
from .net import DATA

PATH = os.path.join(DATA, "ledger.json")
ET = ZoneInfo("America/New_York")


def load():
    if not os.path.exists(PATH):
        return []
    with open(PATH) as f:
        return json.load(f)


def _save(rows):
    os.makedirs(DATA, exist_ok=True)
    with open(PATH, "w") as f:
        json.dump(rows, f, indent=1)


def snapshot(slate):
    """Append the current price and fair value of every leg (one JSON line each)."""
    d = os.path.join(DATA, "snapshots")
    os.makedirs(d, exist_ok=True)
    day = dt.datetime.now(ET).strftime("%Y%m%d")
    with open(os.path.join(d, f"{slate['sport']}_{day}.jsonl"), "a") as f:
        for l in slate["legs"]:
            f.write(json.dumps({"t": slate["built_at"], "id": l["id"], "price": l["price"], "bid": l["best_bid"],
                                "fair": l["fair"], "size": l["size"], "start": l["start"]}) + "\n")


def _entry(slate, day, strategy, legs, fair, price, stake):
    cost = price + edge.fee(price)
    return {"id": f"{slate['sport']}-{day}-{strategy}-" + "+".join(l["id"] for l in legs),
            "day": day, "sport": slate["sport"], "strategy": strategy, "logged_at": slate["built_at"],
            "legs": [{"ticker": l["ticker"], "side": l["side"], "label": l["label"], "game": l["game"],
                      "price": l["price"], "fair": l["fair"]} for l in legs],
            "fair": round(fair, 4), "price": round(price, 4), "cost": round(cost, 4),
            "exp_roi": round((fair - cost) / cost, 4), "stake": stake, "status": "open", "pnl": 0.0}


def log_slate(slate):
    """Record today's picks once per sport and day. Returns the entries added."""
    rows = load()
    day = dt.datetime.now(ET).strftime("%Y-%m-%d")
    if any(r["day"] == day and r["sport"] == slate["sport"] for r in rows):
        return []
    new = picks(slate, day)
    _save(rows + new)
    return new


def picks(slate, day=None):
    """The entries log_slate would record for this slate, without saving them."""
    day = day or dt.datetime.now(ET).strftime("%Y-%m-%d")
    by_id = {l["id"]: l for l in slate["legs"]}
    flat = round(C.PAPER_BANKROLL * 0.01, 2)
    new, players, per_game = [], set(), defaultdict(int)
    for l in [l for l in slate["legs"] if l["verdict"] == "bet"]:       # legs arrive best return first
        if l["player"] in players or per_game[l["game"]] >= C.PAPER_MAX_SINGLES_PER_GAME:
            continue
        stake = edge.kelly_stake(l["fair"], l["cost"])
        if stake > 0:
            new.append(_entry(slate, day, "edge-singles", [l], l["fair"], l["price"], stake))
            players.add(l["player"])
            per_game[l["game"]] += 1
            if len(new) == C.PAPER_MAX_SINGLES:
                break
    for strategy, key, want_ev in (("edge-parlay", "value", True), ("hit-rate-parlay", "hit", False)):
        players, n = set(), 0                        # no player twice within one strategy's parlays
        for p in slate["parlays"][key]:
            legs = [by_id[i] for i in p["legs"]]
            if p["same_game"] or (want_ev and p["ev"] <= 0) or players & {l["player"] for l in legs}:
                continue
            new.append(_entry(slate, day, strategy, legs, p["p"], p["price"], flat))
            players |= {l["player"] for l in legs}
            n += 1
            if n == 3:
                break
    return new


def settle():
    """Mark open entries won or lost from Kalshi's settled results."""
    rows = load()
    open_rows = [r for r in rows if r["status"] == "open"]
    if not open_rows:
        return rows
    res = kalshi.results([l["ticker"] for r in open_rows for l in r["legs"]])
    for r in open_rows:
        outcomes = [res.get(l["ticker"], "") for l in r["legs"]]
        won = [o == l["side"] for o, l in zip(outcomes, r["legs"]) if o]
        if won and not all(won):
            r["status"], r["pnl"] = "lost", -r["stake"]
        elif len(won) == len(r["legs"]):
            r["status"], r["pnl"] = "won", round(r["stake"] / r["cost"] - r["stake"], 2)
    _save(rows)
    return rows


def summary(rows):
    out = defaultdict(lambda: {"n": 0, "open": 0, "settled": 0, "won": 0, "staked": 0.0, "pnl": 0.0, "exp": 0.0, "exp_hit": 0.0})
    for r in rows:
        s = out[r["strategy"]]
        s["n"] += 1
        if r["status"] == "open":
            s["open"] += 1
            continue
        s["settled"] += 1
        s["won"] += r["status"] == "won"
        s["staked"] += r["stake"]
        s["pnl"] += r["pnl"]
        s["exp"] += r["exp_roi"] * r["stake"]
        s["exp_hit"] += r["fair"]
    for s in out.values():
        s["roi"] = round(s["pnl"] / s["staked"], 4) if s["staked"] else None
        s["exp_roi"] = round(s["exp"] / s["staked"], 4) if s["staked"] else None
        s["hit_rate"] = round(s["won"] / s["settled"], 4) if s["settled"] else None
        s["exp_hit_rate"] = round(s["exp_hit"] / s["settled"], 4) if s["settled"] else None
        s["pnl"], s["staked"] = round(s["pnl"], 2), round(s["staked"], 2)
        del s["exp"], s["exp_hit"]
    return dict(out)
