"""Venue-neutral order types and the interface every broker implements."""
import hashlib
import math
from dataclasses import asdict, dataclass, field


@dataclass
class Order:
    venue: str            # "kalshi" | "polymarket_us" | "paper"
    market: str           # venue market id (Kalshi ticker)
    side: str             # "yes" | "no"
    price: float          # limit price in dollars for one contract of `side`, whole cents
    count: int            # contracts
    intent: str           # "take" (cross the spread now) | "rest" (post a bid and wait)
    client_id: str        # idempotency key: the same order is never sent twice
    leg_id: str           # slate leg id (ticker:side)
    label: str = ""
    player: str = ""
    game: str = ""
    start: str = ""       # tip-off, ISO UTC
    expires_ts: int = 0   # unix seconds; resting orders expire before tip
    fair: float = 0.0
    est_fee: float = 0.0  # dollars for the whole order if it fills as a taker

    @property
    def cost(self):
        """Dollars at risk if the whole order fills, fee included."""
        return round(self.price * self.count + self.est_fee, 2)

    def to_dict(self):
        return asdict(self)


@dataclass
class Result:
    status: str                    # "filled" | "partial" | "resting" | "canceled" | "rejected" | "error"
    filled: int = 0                # contracts filled so far
    avg_price: float = 0.0
    venue_order_id: str = ""
    message: str = ""
    raw: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def client_id(day, leg_id, intent):
    """One order per leg, intent and day. Re-running a cycle can never duplicate it."""
    return "pe-" + hashlib.sha1(f"{day}|{leg_id}|{intent}".encode()).hexdigest()[:20]


def taker_fee(price, count, rate):
    """Kalshi charges rate * C * P * (1 - P) per order, rounded up to the next cent."""
    return math.ceil(round(rate * count * price * (1 - price) * 100, 6)) / 100


class Broker:
    """What a venue must provide. Prices are dollars, sizes are whole contracts."""
    name = "base"
    live = False          # True only for a broker that moves real money

    def place(self, order: Order) -> Result:
        raise NotImplementedError

    def cancel(self, venue_order_id: str, market: str = "") -> Result:
        raise NotImplementedError

    def order_status(self, venue_order_id: str) -> Result:
        raise NotImplementedError

    def find(self, client_id: str, market: str = ""):
        """Look an order up after a send whose reply was lost. None if the venue never saw it."""
        raise NotImplementedError

    def open_orders(self) -> list:
        """Resting orders: list of dicts with venue_order_id, client_id, market, side, price, remaining."""
        raise NotImplementedError

    def balance(self) -> float:
        raise NotImplementedError

    def positions(self) -> list:
        raise NotImplementedError
