"""Simulated broker that answers the same calls a venue would.

Fill model (deliberately simple, and conservative for resting bids):
  take  fills at the current ask, up to the size shown there, if the ask is at or below
        the limit; whatever does not fill is cancelled (immediate-or-cancel).
  rest  rejected if it would cross the ask (a post-only order would be). Afterwards it
        counts as filled once a later snapshot shows the ask at or below the bid, i.e. a
        seller came down to our price. Sellers hitting the bid without moving the ask
        are not seen, so the real fill rate should be higher than this.
"""
import time

from .model import Broker, Result
from .plan import quote


class PaperBroker(Broker):
    name = "paper"              # simulates every venue, each at its own quote

    def __init__(self, legs, known=None, now=None):
        """legs: current slate legs by id. known: journal orders, for resting-order state."""
        self.legs = legs
        self.now = now if now is not None else time.time()
        self.resting = {s["venue_order_id"]: s for s in (known or {}).values()
                        if s["status"] in ("resting", "partial_resting") and s["venue_order_id"]}

    def place(self, order):
        leg = self.legs.get(order.leg_id)
        q = quote(leg, order.venue) if leg else None
        if q is None:
            return Result("rejected", message="market not in the current slate")
        ask = q["price"]
        avail = int(q["size"]) if q.get("size") is not None else order.count   # size unknown: assume enough
        vid = "paper-" + order.client_id
        if order.intent == "take":
            if ask > order.price or avail <= 0:
                return Result("canceled", venue_order_id=vid, message=f"ask {ask:.2f} above limit; nothing filled")
            n = min(order.count, avail)
            return Result("filled" if n == order.count else "partial", filled=n, avg_price=ask, venue_order_id=vid)
        if ask <= order.price:
            return Result("rejected", venue_order_id=vid, message="post-only bid would cross the ask")
        self.resting[vid] = {"order": order.to_dict(), "filled": 0, "status": "resting", "venue_order_id": vid}
        return Result("resting", venue_order_id=vid)

    def order_status(self, vid):
        s = self.resting.get(vid)
        if s is None:
            return Result("canceled", venue_order_id=vid, message="unknown paper order")
        o = s["order"]
        if o["expires_ts"] and self.now >= o["expires_ts"]:
            return Result("expired", filled=s["filled"], avg_price=o["price"], venue_order_id=vid)
        leg = self.legs.get(o["leg_id"])
        q = quote(leg, o["venue"]) if leg else None
        if q and q["price"] <= o["price"]:
            return Result("filled", filled=o["count"], avg_price=o["price"], venue_order_id=vid,
                          message=f"ask reached {q['price']:.2f}")
        return Result("resting", filled=s["filled"], venue_order_id=vid)

    def find(self, client_id, market=""):
        return self.order_status("paper-" + client_id)

    def cancel(self, vid, market=""):
        s = self.resting.pop(vid, None)
        return Result("canceled", filled=s["filled"] if s else 0, venue_order_id=vid)

    def open_orders(self):
        return [{"venue_order_id": k, "client_id": v["order"]["client_id"], "market": v["order"]["market"],
                 "side": v["order"]["side"], "price": v["order"]["price"], "remaining": v["order"]["count"] - v["filled"]}
                for k, v in self.resting.items()]

    def balance(self):
        return None

    def positions(self):
        return []
