"""Polymarket US trading client (api.polymarket.us, retail API v1; docs.polymarket.us read
2026-12-22). Not the international Polymarket CLOB, which US residents cannot trade.

Signing: X-PM-Access-Key, X-PM-Timestamp (ms, within 30 s of server time) and
X-PM-Signature = base64 Ed25519 signature of timestamp + METHOD + path (no query, no body).

Orders are priced on the YES side only:
  buy YES at p  ->  intent ORDER_INTENT_BUY_LONG,  price p
  buy NO  at p  ->  intent ORDER_INTENT_BUY_SHORT, price 1 - p
  take -> TIME_IN_FORCE_IMMEDIATE_OR_CANCEL
  rest -> TIME_IN_FORCE_GOOD_TILL_DATE + goodTillTime before tip, participateDontInitiate (post-only)
Retries are made safe by the Idempotency-Key header (our client id; kept 24 h).
Orders carry no client id, so a lost reply is reconciled from open orders and positions.

There is no sandbox. Retail API keys need only a verified account (docs, read 2026-12-24);
config.POLYMARKET_US_APPROVED keeps live orders off until the owner switches them on.
Items not yet confirmed against a real account are marked UNVERIFIED.
"""
import datetime as dt
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from ..net import _CTX
from . import auth
from .model import Broker, Result

STATES = {"ORDER_STATE_NEW": "resting", "ORDER_STATE_PENDING_NEW": "resting", "ORDER_STATE_PENDING_RISK": "resting",
          "ORDER_STATE_PARTIALLY_FILLED": "partial_resting", "ORDER_STATE_FILLED": "filled",
          "ORDER_STATE_CANCELED": "canceled", "ORDER_STATE_REPLACED": "canceled", "ORDER_STATE_PENDING_CANCEL": "resting",
          "ORDER_STATE_PENDING_REPLACE": "resting", "ORDER_STATE_REJECTED": "rejected", "ORDER_STATE_EXPIRED": "expired"}


def _urlopen(req, timeout=15):
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return r.status, r.read()


def _num(x):
    if isinstance(x, dict):
        x = x.get("value")
    return float(x) if x not in (None, "") else 0.0


def _qty(x):
    """Contracts: a whole number stays an int; a fractional one (crypto markets trade in 0.01 steps) keeps 2 decimals."""
    x = round(float(x), 4)
    return int(x) if x == int(x) else round(x, 2)


class PolymarketError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


class PolymarketUSBroker(Broker):
    name = "polymarket_us"
    MIN_GAP = 0.1          # docs give 20-25 requests/s; stay well under

    def __init__(self, base, creds, transport=None, key=None):
        self.base = base.rstrip("/")
        self.key_id = creds.key_id
        self.key = key or auth.private_key(creds)
        self.live = True                      # no sandbox exists
        self.transport = transport or _urlopen
        self._last = 0.0

    def headers(self, method, path, ts_ms=None):
        ts = str(ts_ms if ts_ms is not None else int(time.time() * 1000))
        return {"X-PM-Access-Key": self.key_id, "X-PM-Timestamp": ts,
                "X-PM-Signature": auth.sign(self.key, (ts + method + path).encode()),
                "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "prop-edge/0.1"}

    def _req(self, method, path, body=None, params=None, idem=None):
        for attempt in range(4):
            wait = self.MIN_GAP - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            url = self.base + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
            h = self.headers(method, path)
            if idem:
                h["Idempotency-Key"] = idem
            req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                         method=method, headers=h)
            self._last = time.time()
            try:
                _, raw = self.transport(req)
                return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                # with an idempotency key a retry cannot duplicate the order; without one only reads retry
                if e.code == 429 or (e.code >= 500 and (method == "GET" or idem)):
                    time.sleep(0.5 * 2 ** attempt)
                    continue
                raise PolymarketError(e.code, text)
        raise PolymarketError(429, "still failing after retries")

    @staticmethod
    def _order_body(o):
        yes_price = o.price if o.side == "yes" else 1 - o.price
        body = {"marketSlug": o.market, "type": "ORDER_TYPE_LIMIT",
                "price": {"value": f"{yes_price:.2f}", "currency": "USD"}, "quantity": _qty(o.count),
                "intent": "ORDER_INTENT_BUY_LONG" if o.side == "yes" else "ORDER_INTENT_BUY_SHORT",
                "manualOrderIndicator": "MANUAL_ORDER_INDICATOR_AUTOMATIC"}
        if o.intent == "take":
            body["tif"] = "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL"
        else:
            body.update(tif="TIME_IN_FORCE_GOOD_TILL_DATE", participateDontInitiate=True,
                        # UNVERIFIED format: the schema says string, Order objects return RFC 3339 date-time
                        goodTillTime=dt.datetime.fromtimestamp(o.expires_ts, dt.timezone.utc)
                        .strftime("%Y-%m-%dT%H:%M:%SZ"))
        return body

    @staticmethod
    def _result(d, side=None):
        o = d.get("order", d)
        filled = _qty(_num(o.get("cumQuantity")))
        status = STATES.get(o.get("state", ""), "unknown")
        if status == "canceled" and filled:
            status = "partial"
        if side is None:
            side = "no" if "SHORT" in (o.get("intent") or "") else "yes"
        yes_px = _num(o.get("avgPx"))                 # UNVERIFIED: assumed YES-side, like order prices
        px = (yes_px if side == "yes" else 1 - yes_px) if yes_px else 0.0
        return Result(status, filled=filled, avg_price=round(px, 4), venue_order_id=o.get("id", ""), raw=o)

    def place(self, order):
        try:
            d = self._req("POST", "/v1/orders", self._order_body(order), idem=order.client_id)
        except PolymarketError as e:
            if 400 <= e.status < 500 and e.status != 429:
                return Result("rejected", message=str(e))
            raise
        vid = d.get("id", "")
        try:
            return self._result(self._req("GET", f"/v1/order/{vid}"), order.side)
        except Exception as e:                        # accepted, state unknown: reconcile by id next cycle
            return Result("error", venue_order_id=vid, message=f"placed, status unknown: {e}")

    def order_status(self, vid):
        return self._result(self._req("GET", f"/v1/order/{vid}"))

    def find(self, client_id, market=""):
        """No client ids here: one leg per market means an open order or a position on it is ours."""
        for o in self._req("GET", "/v1/orders/open", params={"slugs": market} if market else None).get("orders", []):
            if not market or o.get("marketSlug") == market:
                return self._result(o)
        pos = self._req("GET", "/v1/portfolio/positions", params={"market": market} if market else None)
        held = pos.get("positions") or {}
        for p in (held.values() if isinstance(held, dict) else held):
            qty = abs(_num(p.get("netPositionDecimal") or p.get("netPosition")))
            if qty:
                return Result("filled", filled=_qty(qty), message="found as a position")
        return None

    def cancel(self, vid, market=""):
        self._req("POST", f"/v1/order/{vid}/cancel", {"marketSlug": market})
        return self.order_status(vid)

    def open_orders(self):
        out = []
        for o in self._req("GET", "/v1/orders/open").get("orders", []):
            r = self._result(o)
            out.append({"venue_order_id": r.venue_order_id, "client_id": "", "market": o.get("marketSlug", ""),
                        "side": "no" if "SHORT" in (o.get("intent") or "") else "yes",
                        "price": _num(o.get("price")), "remaining": int(_num(o.get("leavesQuantity")))})
        return out

    def balance(self):
        bal = self._req("GET", "/v1/account/balances").get("balances", [])
        usd = [b for b in bal if b.get("currency", "USD") == "USD"]
        return _num(usd[0].get("buyingPower", usd[0].get("currentBalance"))) if usd else 0.0

    def positions(self):
        return self._req("GET", "/v1/portfolio/positions").get("positions", {})
