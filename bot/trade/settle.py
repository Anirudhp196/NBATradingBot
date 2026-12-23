"""Score filled orders from Kalshi's official results, and summarise each order type.

Results come from the Kalshi ticker in the leg id. An order routed to Polymarket US is on
the same player, stat and threshold, so it settles the same way unless the venues' rules
differ (e.g. a player who never plays); check that before trusting live Polymarket P&L.
"""
from collections import defaultdict

from .. import kalshi
from .journal import ACTIVE


def settle(journal, results=kalshi.results):
    """Write a settle event for every finished order with fills and a result. Returns how many."""
    todo = [(cid, s) for cid, s in journal.orders().items()
            if s["filled"] > 0 and "settle" not in s and s["status"] not in ACTIVE]
    if not todo:
        return 0
    res = results([s["order"]["leg_id"].split(":")[0] for _, s in todo])
    n = 0
    for cid, s in todo:
        o = s["order"]
        outcome = res.get(o["leg_id"].split(":")[0], "")
        if not outcome:
            continue                                     # not settled yet
        price = s["avg_price"] or o["price"]
        fee = o["est_fee"] * s["filled"] / o["count"] if o["intent"] == "take" and o["count"] else 0.0
        cost = price * s["filled"] + fee
        journal.settled(cid, outcome, cost, s["filled"] if outcome == o["side"] else 0.0)
        n += 1
    return n


def summary(journal):
    """Per order type: sent, filled, settled, won, money in and out."""
    out = defaultdict(lambda: {"sent": 0, "filled": 0, "open": 0, "settled": 0, "won": 0, "cost": 0.0, "pnl": 0.0})
    for s in journal.orders().values():
        o = s["order"]
        g = out[o["intent"]]
        g["sent"] += 1
        g["filled"] += s["filled"] > 0
        g["open"] += s["status"] in ACTIVE
        if "settle" in s:
            st = s["settle"]
            g["settled"] += 1
            g["won"] += st["payout"] > 0
            g["cost"] += st["cost"]
            g["pnl"] += st["pnl"]
    for g in out.values():
        g["roi"] = round(g["pnl"] / g["cost"], 4) if g["cost"] else None
        g["fill_rate"] = round(g["filled"] / g["sent"], 4) if g["sent"] else None
        g["cost"], g["pnl"] = round(g["cost"], 2), round(g["pnl"], 2)
    return dict(out)
