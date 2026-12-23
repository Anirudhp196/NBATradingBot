"""Append-only order log, one file per mode (data/trade/{paper,demo,live}.jsonl).

Nothing is ever rewritten: the current state of every order is rebuilt by replaying
the events, so a crash mid-cycle loses at most the event being written.
"""
import datetime as dt
import json
import os

from ..net import DATA
from .risk import Book

DIR = os.path.join(DATA, "trade")
ACTIVE = ("resting", "partial_resting", "unknown")      # may still change; reconcile these
FINAL = ("filled", "partial", "canceled", "rejected", "expired")


class Journal:
    def __init__(self, mode, path=None):
        self.mode = mode
        self.path = path or os.path.join(DIR, f"{mode}.jsonl")

    def _write(self, ev, **kw):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        rec = {"t": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "ev": ev, **kw}
        with open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return rec

    def placed(self, day, order, result):
        status = "unknown" if result.status == "error" else result.status
        return self._write("place", day=day, order=order.to_dict(), status=status, result=result.to_dict())

    def updated(self, cid, result, reason=""):
        return self._write("update", client_id=cid, status=result.status, result=result.to_dict(), reason=reason)

    def settled(self, cid, outcome, cost, payout):
        return self._write("settle", client_id=cid, outcome=outcome, cost=round(cost, 2), payout=round(payout, 2),
                           pnl=round(payout - cost, 2))

    def events(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path) as f:
            return [json.loads(line) for line in f if line.strip()]

    def orders(self):
        """client_id -> {order, day, status, filled, avg_price, venue_order_id, history[, settle]}."""
        out = {}
        for e in self.events():
            if e["ev"] == "place":
                o = e["order"]
                out[o["client_id"]] = {"order": o, "day": e["day"], "status": e["status"],
                                       "filled": e["result"]["filled"], "avg_price": e["result"]["avg_price"],
                                       "venue_order_id": e["result"]["venue_order_id"], "history": [e]}
            elif e["ev"] == "settle" and e["client_id"] in out:
                out[e["client_id"]]["settle"] = {k: e[k] for k in ("outcome", "cost", "payout", "pnl")}
            elif e["ev"] == "update" and e["client_id"] in out:
                s = out[e["client_id"]]
                r = e["result"]
                s["status"], s["history"] = e["status"], s["history"] + [e]
                s["filled"] = max(s["filled"], r["filled"])
                s["avg_price"] = r["avg_price"] or s["avg_price"]
                s["venue_order_id"] = r["venue_order_id"] or s["venue_order_id"]
        return out

    def active(self):
        return {k: v for k, v in self.orders().items() if v["status"] in ACTIVE}

    def book(self, day):
        """Committed money today: filled cost, plus the full cost of anything that could still fill."""
        b = Book()
        for s in self.orders().values():
            if s["day"] != day:
                continue
            o = s["order"]
            per = o["price"] + (o["est_fee"] / o["count"] if o["count"] else 0)
            committed = o["count"] * per if s["status"] in ACTIVE else s["filled"] * per
            b.add(o, round(committed, 2))
        return b

    def attempts(self, day):
        n = {}
        for s in self.orders().values():
            if s["day"] == day:
                k = (s["order"]["leg_id"], s["order"]["intent"])
                n[k] = n.get(k, 0) + 1
        return n
