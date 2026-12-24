"""Turn a priced slate into the orders one cycle would like to send.

For each leg and each enabled venue, the slate's rule decides between:
  take  buy at the ask now, immediate-or-cancel, when fair - ask - fee >= MIN_EDGE (no take or rest below MIN_BET_PRICE)
  rest  post a bid at fair - MAKER_MARGIN that waits for a seller and expires before tip
A take beats a rest; among venues the best expected return per dollar wins.
Kalshi uses the verdict the pipeline computed; other venues apply the same rule to their
own quote and fee. Sizing is quarter Kelly on the configured bankroll, capped by limits.
"""
import datetime as dt
from zoneinfo import ZoneInfo

from .. import config as C
from .. import edge
from .model import Order, client_id, taker_fee

ET = ZoneInfo("America/New_York")


def tip_ts(leg):
    return dt.datetime.fromisoformat(leg["start"]).timestamp()


def trade_day(now):
    return dt.datetime.fromtimestamp(now, ET).strftime("%Y-%m-%d")


def quote(leg, venue):
    """What buying this leg costs on a venue: {market, price, best_bid, spread, size}, or None."""
    if venue == "kalshi":
        return {"market": leg["ticker"], "price": leg["price"], "best_bid": leg.get("best_bid", 0),
                "spread": leg.get("spread", 0), "size": leg.get("size")}
    q = leg.get("alt", {}).get(venue)
    return dict(q, size=None) if q else None


def assess(leg, venue, q):
    """(intent, price, return per dollar) for one venue, or None if the rule says pass."""
    f = leg["fair"]
    if venue == "kalshi":
        if leg["verdict"] == "bet":
            cost = q["price"] + edge.fee(q["price"], C.VENUE_FEES[venue]["taker"])
            return "take", q["price"], (f - cost) / cost
        if leg["verdict"] == "rest":
            return "rest", leg["maker_bid"], (f - leg["maker_bid"]) / leg["maker_bid"]
        return None
    if leg.get("book", {}).get("line") is None or not (0 < q["best_bid"] and q["price"] < 1):
        return None                                   # same anchoring and two-sided tests as the slate
    if q["price"] < C.MIN_BET_PRICE:
        return None                                   # owner's price floor, for takes and resting bids alike
    cost = q["price"] + edge.fee(q["price"], C.VENUE_FEES[venue]["taker"])
    if f - cost >= C.MIN_EDGE and q["spread"] <= C.MAX_SPREAD:
        return "take", q["price"], (f - cost) / cost
    mk = min(edge.maker_bid(f), round(q["price"] - 0.01, 2))
    if mk > q["best_bid"] and f >= 0.5 and mk > 0:
        return "rest", mk, (f - mk) / mk
    return None


def route(leg, venues):
    """Best (venue, quote, intent, price) across venues: any take before any rest."""
    best = None
    for v in venues:
        q = quote(leg, v)
        a = q and assess(leg, v, q)
        if a:
            key = (a[0] == "take", a[2])
            if best is None or key > best[0]:
                best = (key, v, q, a[0], a[1])
    return best[1:] if best else None


def size(fair, price, fee_rate, cfg, cap=None):
    """Contracts to buy, and the order's fee. Zero when the rounded fee eats the edge."""
    per = price + fee_rate * price * (1 - price)
    stake = min(edge.kelly_stake(fair, per, cfg["bankroll"]), cfg["max_order_cost"])
    n = min(int(stake // per), cfg["max_contracts_per_market"], cap if cap is not None else 10**9)
    while n > 0:
        fee = taker_fee(price, n, fee_rate) if fee_rate else 0.0
        if price * n + fee <= cfg["max_order_cost"] + 1e-9 and fair * n - (price * n + fee) > 0:
            return n, fee
        n -= 1
    return 0, 0.0


def plan(slate, cfg=None, now=None, venues=None, attempts=None):
    """attempts: {(leg_id, intent): earlier tries today}, so a retry gets a fresh client id."""
    cfg = cfg or C.TRADING
    venues = venues or cfg.get("venues", ("kalshi",))
    now = now if now is not None else dt.datetime.now(dt.timezone.utc).timestamp()
    day, attempts = trade_day(now), attempts or {}
    out = []
    for l in slate["legs"]:
        r = route(l, venues)
        if not r or r[2] not in cfg["intents"]:
            continue
        venue, q, intent, price = r
        tip = tip_ts(l)
        if tip - now < cfg["min_minutes_before_tip"] * 60:
            continue
        fee_rate = C.VENUE_FEES[venue]["taker" if intent == "take" else "maker"]
        cap = int(q["size"]) if intent == "take" and q.get("size") is not None else None
        n, fee = size(l["fair"], price, fee_rate, cfg, cap)
        if n <= 0:
            continue
        tries = attempts.get((l["id"], intent), 0)
        out.append(Order(
            venue=venue, market=q["market"], side=l["side"], price=round(price, 2), count=n, intent=intent,
            client_id=client_id(day, l["id"], f"{intent}#{tries}"), leg_id=l["id"], label=l["label"],
            player=l.get("player", ""), game=l["game"], start=l["start"], fair=l["fair"], est_fee=fee,
            expires_ts=int(tip - cfg["cancel_minutes_before_tip"] * 60) if intent == "rest" else 0))
    # takes first (they are only good at this moment), each group by expected return per dollar
    out.sort(key=lambda o: (o.intent != "take", -(o.fair * o.count - o.cost) / o.cost))
    return out
