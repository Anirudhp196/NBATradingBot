"""Hard limits checked before every order, and the kill switch.

The limits count money committed: filled contracts plus whatever a resting order could
still fill. Because every position is pre-game and settles that night, the day's
committed total is also the most the day can lose.
"""
import os
from collections import defaultdict

from .. import config as C
from ..net import DATA

KILL = os.path.join(DATA, "trade", "KILL")


def killed():
    return os.path.exists(KILL)


class Book:
    """Today's committed money, built from the journal and updated as orders go out."""

    def __init__(self):
        self.day_cost, self.n_orders = 0.0, 0
        self.game_cost = defaultdict(float)
        self.legs = set()            # legs with live exposure (resting, filled or unknown)
        self.players = defaultdict(int)  # legs with exposure per player: rungs on one player move together

    def add(self, order, committed):
        self.n_orders += 1
        self.day_cost += committed
        self.game_cost[order["game"]] += committed
        if committed > 0 and order["leg_id"] not in self.legs:
            self.legs.add(order["leg_id"])
            self.players[order.get("player", "")] += 1


def check(order, book, cfg=None, now=None):
    """Reason the order must not go out, or None."""
    cfg = cfg or C.TRADING
    if killed():
        return "kill switch is on (data/trade/KILL)"
    if not cfg["min_price"] <= order.price <= cfg["max_price"]:
        return f"price {order.price:.2f} outside {cfg['min_price']:.2f}-{cfg['max_price']:.2f}"
    if order.count <= 0 or order.count > cfg["max_contracts_per_market"]:
        return f"{order.count} contracts outside 1-{cfg['max_contracts_per_market']}"
    if order.cost > cfg["max_order_cost"] + 1e-9:
        return f"order cost ${order.cost:.2f} over ${cfg['max_order_cost']:.2f}"
    if order.leg_id in book.legs:
        return "already holding or bidding on this leg today"
    if order.player and book.players[order.player] >= cfg["max_legs_per_player"]:
        return f"already exposed to {order.player} today"
    if book.n_orders >= cfg["max_orders_per_day"]:
        return f"{cfg['max_orders_per_day']} orders already sent today"
    if book.day_cost + order.cost > cfg["max_day_cost"] + 1e-9:
        return f"day limit: ${book.day_cost:.2f} committed of ${cfg['max_day_cost']:.2f}"
    if book.game_cost[order.game] + order.cost > cfg["max_game_cost"] + 1e-9:
        return f"game limit for {order.game}: ${book.game_cost[order.game]:.2f} committed of ${cfg['max_game_cost']:.2f}"
    if order.intent == "rest" and now is not None and order.expires_ts <= now:
        return "too close to tip for a resting order"
    return None
