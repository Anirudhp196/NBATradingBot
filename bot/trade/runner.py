"""One trading cycle, identical for paper, demo and live:

  1. reconcile  ask the venue about every order that could still change
  2. cancel     resting bids near tip, on markets no longer priced, or whose fair value
                fell below the bid; everything if the kill switch is on
  3. plan       orders the current slate wants (plan.py)
  4. check      every order against the risk limits (risk.py)
  5. send       place, and journal the outcome before doing anything else
"""
import datetime as dt

from .. import config as C
from .. import edge
from . import plan as P
from . import risk
from .model import Order, Result


def _now():
    return dt.datetime.now(dt.timezone.utc).timestamp()


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:                     # network failure: state unknown, reconcile next cycle
        return Result("error", message=f"{type(e).__name__}: {e}")


def _pick(brokers, venue):
    return brokers if not isinstance(brokers, dict) else brokers.get(venue) or brokers.get("*")


def reconcile(brokers, journal, rep):
    """Ask the venue about every order that could still change; journal what moved."""
    for cid, s in journal.active().items():
        broker = _pick(brokers, s["order"]["venue"])
        if broker is None:
            rep["errors"].append(f"{s['order']['label']}: no {s['order']['venue']} connection to check it")
            continue
        r = (_safe(broker.order_status, s["venue_order_id"]) if s["venue_order_id"]
             else _safe(broker.find, cid, s["order"]["market"]))
        if r is None:                          # venue never saw it: the send failed before arriving
            r = Result("rejected", message="not found at venue")
        if r.status == "error":
            rep["errors"].append(f"{s['order']['label']}: {r.message}")
        elif r.status != s["status"] or r.filled != s["filled"]:
            journal.updated(cid, r)
            rep["updated"].append((s["order"], r))
    return rep


def cycle(slate, brokers, journal, cfg=None, now=None, dry=False):
    """brokers: {venue: Broker}, or one broker used for every venue (the paper broker)."""
    cfg = cfg or C.TRADING
    venues = tuple(brokers) if isinstance(brokers, dict) else cfg.get("venues", ("kalshi",))
    now = now if now is not None else _now()
    day = P.trade_day(now)
    legs = {l["id"]: l for l in slate["legs"]}
    rep = {"mode": journal.mode, "day": day, "updated": [], "canceled": [], "placed": [], "blocked": [], "errors": []}

    # 1. reconcile
    reconcile(brokers, journal, rep)

    # 2. cancel
    for cid, s in journal.active().items():
        o, leg = s["order"], legs.get(s["order"]["leg_id"])
        if s["status"] not in ("resting", "partial_resting"):
            continue
        if risk.killed():
            why = "kill switch"
        elif now >= P.tip_ts(o) - cfg["cancel_minutes_before_tip"] * 60:
            why = "tip-off is close"
        elif leg is None:
            why = "market no longer priced"
        elif edge.maker_bid(leg["fair"]) < o["price"]:
            why = f"fair value fell to {leg['fair']:.3f}; bid {o['price']:.2f} no longer has margin"
        else:
            continue
        if dry:
            rep["canceled"].append((o, why))
            continue
        broker = _pick(brokers, o["venue"])
        if broker is None:
            rep["errors"].append(f"cannot cancel {o['label']}: no {o['venue']} connection")
            continue
        r = _safe(broker.cancel, s["venue_order_id"], o["market"])
        if r.status == "error":
            rep["errors"].append(f"cancel {o['label']}: {r.message}")
        else:
            journal.updated(cid, r, reason=why)
            rep["canceled"].append((o, why))

    if risk.killed():
        rep["errors"].append("kill switch is on: no new orders")
        return rep
    age = now - dt.datetime.fromisoformat(slate["built_at"]).timestamp()
    if age > cfg["max_quote_age_s"]:
        rep["errors"].append(f"prices are {age / 60:.0f} minutes old: rebuild the slate before sending orders")
        return rep

    # 3-5. plan, check, send
    book = journal.book(day)
    for order in P.plan(slate, cfg, now, venues=venues, attempts=journal.attempts(day)):
        why = risk.check(order, book, cfg, now)
        if why:
            rep["blocked"].append((order, why))
            continue
        if dry:
            rep["placed"].append((order, Result("planned")))
            book.add(order.to_dict(), order.cost)
            continue
        r = _safe(_pick(brokers, order.venue).place, order)
        journal.placed(day, order, r)              # written before the next order goes out
        per = order.cost / order.count
        committed = order.cost if r.status in ("resting", "error", "partial_resting") else r.filled * per
        book.add(order.to_dict(), committed)
        if r.status == "error":                   # unknown outcome: committed in full above, so the
                                                   # leg counts as held and is never sent twice
            rep["errors"].append(f"{order.label}: {r.message}")
        rep["placed"].append((order, r))
    return rep


def cancel_all(brokers, journal):
    out = []
    for cid, s in journal.active().items():
        broker = _pick(brokers, s["order"]["venue"])
        if s["venue_order_id"] and broker is not None:
            r = _safe(broker.cancel, s["venue_order_id"], s["order"]["market"])
            if r.status != "error":
                journal.updated(cid, r, reason="cancel-all")
            out.append((s["order"], r))
    return out


def describe(rep):
    """Plain-text report of a cycle."""
    lines = [f"{rep['mode']} cycle for {rep['day']}"]
    for o, r in rep["updated"]:
        lines.append(f"  update   {o['label']:<44} -> {r.status} ({r.filled} filled) {r.message}")
    for o, why in rep["canceled"]:
        lines.append(f"  cancel   {o['label']:<44} {why}")
    for o, r in rep["placed"]:
        lines.append(f"  {o.intent:<8} {o.label:<44} {o.venue:<13} {o.side.upper():<3} {o.count:>3} @ {o.price:.2f}  "
                     f"cost ${o.cost:>5.2f}  fair {o.fair:.3f}  -> {r.status}"
                     + (f" {r.filled} filled" if r.filled else "") + (f"  {r.message}" if r.message else ""))
    for o, why in rep["blocked"]:
        lines.append(f"  blocked  {o.label:<44} {why}")
    for e in rep["errors"]:
        lines.append(f"  ERROR    {e}")
    if len(lines) == 1:
        lines.append("  nothing to do")
    return "\n".join(lines)
