"""Kalshi trading client: authenticated REST, Trade API v2 "V2 orders" (docs.kalshi.com,
read 2026-12-22; the older /portfolio/orders write endpoints were removed in June 2026).

Signing: KALSHI-ACCESS-KEY, KALSHI-ACCESS-TIMESTAMP (ms, within 30 s of Kalshi's clock)
and KALSHI-ACCESS-SIGNATURE = sign(timestamp + METHOD + path), path including
/trade-api/v2 and excluding the query string. Ed25519 (Kalshi's default) or RSA-PSS keys.

V2 orders are priced on the YES book only:
  buy YES at p  ->  side "bid", price p
  buy NO  at p  ->  side "ask", price 1 - p
Counts and prices are decimal strings.

Our two intents:
  take -> immediate_or_cancel at the ask: fills now or not at all
  rest -> good_till_canceled, post_only, expiration_time before tip-off (prop markets
          trade in-game; a bid left past tip gets picked off)

Before the first live order: NBA markets sit on exchange shard 3, and API orders do not
move money between shards. Fund shard 3 from the Kalshi website first, or every order
fails with insufficient_shard_balance. Keys also need location attestation to keep
trading sports markets.

Only _order_body and _result know Kalshi's field names.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from ..net import _CTX
from . import auth
from .model import Broker, Result


def _urlopen(req, timeout=15):
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return r.status, r.read()


def _num(x):
    return float(x) if x not in (None, "") else 0.0


class KalshiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


class KalshiBroker(Broker):
    name = "kalshi"
    MIN_GAP = 0.15        # seconds between requests: an order costs 10 of the Basic tier's 100 write tokens/s

    def __init__(self, base, creds, live=False, transport=None, key=None):
        self.base = base.rstrip("/")
        self.prefix = urllib.parse.urlparse(self.base).path          # "/trade-api/v2"
        self.key_id = creds.key_id
        self.key = key or auth.private_key(creds)
        self.live = live
        self.transport = transport or _urlopen
        self._last = 0.0

    # ---- transport ----
    def headers(self, method, path, ts_ms=None):
        ts = str(ts_ms if ts_ms is not None else int(time.time() * 1000))
        sig = auth.sign(self.key, (ts + method + self.prefix + path).encode())
        return {"KALSHI-ACCESS-KEY": self.key_id, "KALSHI-ACCESS-TIMESTAMP": ts, "KALSHI-ACCESS-SIGNATURE": sig,
                "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "prop-edge/0.1"}

    def _req(self, method, path, body=None, params=None, retry=True):
        for attempt in range(4):
            wait = self.MIN_GAP - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
            data = json.dumps(body).encode() if body is not None else None
            req = urllib.request.Request(url, data=data, method=method, headers=self.headers(method, path))
            self._last = time.time()
            try:
                _, raw = self.transport(req)
                return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                # 429 means not processed, so any call may retry. Other failures retry only for reads:
                # an order is never re-sent blindly; the next cycle finds it by client_order_id.
                if retry and (e.code == 429 or (method == "GET" and e.code in (500, 502, 503, 504))):
                    time.sleep(0.5 * 2 ** attempt)
                    continue
                raise KalshiError(e.code, text)
        raise KalshiError(429, "still rate limited after retries")

    # ---- field mapping ----
    @staticmethod
    def _order_body(o):
        yes_price = o.price if o.side == "yes" else 1 - o.price
        body = {"ticker": o.market, "client_order_id": o.client_id,
                "side": "bid" if o.side == "yes" else "ask",
                "count": str(int(o.count)), "price": f"{yes_price:.4f}",
                "self_trade_prevention_type": "taker_at_cross"}
        if o.intent == "take":
            body["time_in_force"] = "immediate_or_cancel"
        else:
            body.update(time_in_force="good_till_canceled", post_only=True, expiration_time=int(o.expires_ts))
        return body

    @staticmethod
    def _result(d, order=None):
        """Create replies carry fill/remaining counts; order objects carry a status. order: our Order, if known."""
        o = d.get("order", d)
        filled = int(_num(o.get("fill_count_fp", o.get("fill_count"))))
        remaining = int(_num(o.get("remaining_count_fp", o.get("remaining_count"))))
        st = o.get("status")
        if st is None:                                   # reply to a create
            intent = order.intent if order else "rest"
            if remaining == 0:
                status = "filled" if filled else "canceled"
            elif intent == "take":                       # IOC: the rest was cancelled
                status = "partial" if filled else "canceled"
            else:
                status = "partial_resting" if filled else "resting"
        elif st == "resting":
            status = "partial_resting" if filled else "resting"
        elif st == "executed":
            status = "filled"
        elif st == "canceled":
            status = "partial" if filled else "canceled"
        else:
            status = st
        side = order.side if order else ("no" if o.get("book_side") == "ask" or o.get("outcome_side") == "no" else "yes")
        yes_px = _num(o.get("average_fill_price") or o.get("yes_price_dollars"))
        px = (yes_px if side == "yes" else 1 - yes_px) if yes_px else (order.price if order else 0.0)
        return Result(status, filled=filled, avg_price=round(px, 4), venue_order_id=o.get("order_id", ""), raw=o)

    # ---- Broker interface ----
    def place(self, order):
        try:
            return self._result(self._req("POST", "/portfolio/events/orders", self._order_body(order), retry=False),
                                order)
        except KalshiError as e:
            if 400 <= e.status < 500 and e.status != 429:   # refused, e.g. post-only cross, no balance
                return Result("rejected", message=str(e))
            raise

    def order_status(self, vid):
        return self._result(self._req("GET", f"/portfolio/orders/{vid}"))

    def find(self, client_id, market=""):
        cursor = None
        for _ in range(5):
            params = {"limit": 200, **({"ticker": market} if market else {}), **({"cursor": cursor} if cursor else {})}
            d = self._req("GET", "/portfolio/orders", params=params)
            for o in d.get("orders", []):
                if o.get("client_order_id") == client_id:
                    return self._result(o)
            cursor = d.get("cursor")
            if not cursor:
                break
        return None

    def cancel(self, vid, market=""):
        try:
            self._req("DELETE", f"/portfolio/events/orders/{vid}", params={"market_ticker": market} if market else None)
        except KalshiError as e:
            if e.status == 409 and "market_inactive" in e.body:     # market closed: Kalshi cancelled it already
                return Result("canceled", venue_order_id=vid, message="market closed")
            if e.status != 404:                                     # 404 may be the wrong shard: check below
                raise
        return self.order_status(vid)

    def open_orders(self):
        d = self._req("GET", "/portfolio/orders", params={"status": "resting", "limit": 200})
        out = []
        for o in d.get("orders", []):
            r = self._result(o)
            out.append({"venue_order_id": r.venue_order_id, "client_id": o.get("client_order_id", ""),
                        "market": o.get("ticker", ""), "side": "no" if o.get("book_side") == "ask" else "yes",
                        "price": r.avg_price, "remaining": int(_num(o.get("remaining_count_fp")))})
        return out

    def balance(self):
        d = self._req("GET", "/portfolio/balance")
        return _num(d["balance_dollars"]) if "balance_dollars" in d else d.get("balance", 0) / 100

    def positions(self):
        return self._req("GET", "/portfolio/positions", params={"count_filter": "position", "limit": 200}
                         ).get("market_positions", [])
