"""Venue clients, signing, credentials, Polymarket matching and routing. No network:
a fake transport records each request and plays back a canned reply.

Needs the `cryptography` package (only the venue clients do).
"""
import base64
import datetime as dt
import json
import os
import stat
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.hazmat.primitives import hashes, serialization                # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa     # noqa: E402

from bot import config as C, polymarket_us as pm                                # noqa: E402
from bot.trade import auth, plan as P                                           # noqa: E402
from bot.trade.kalshi import KalshiBroker                                       # noqa: E402
from bot.trade.model import Order                                               # noqa: E402
from bot.trade.polymarket_us import PolymarketUSBroker                          # noqa: E402

TIP = "2026-12-23T00:00Z"
EXPIRES = int(dt.datetime.fromisoformat(TIP).timestamp()) - 300      # 5 minutes before tip


class Fake:
    """Transport double: records requests, returns queued (status, json) replies or raises HTTPError."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def __call__(self, req, timeout=15):
        self.sent.append(req)
        code, body = self.replies.pop(0)
        if code >= 400:
            raise urllib.error.HTTPError(req.full_url, code, "err", {}, _Body(json.dumps(body).encode()))
        return code, json.dumps(body).encode()


class _Body:
    def __init__(self, b):
        self.b = b

    def read(self, *a):
        return self.b

    def close(self):
        pass


def order(side="yes", intent="take", price=0.60, market="KXNBAPTS-26DEC22TORWAS-TORX-10"):
    return Order("kalshi", market, side, price, 5, intent, "pe-abc123", f"{market}:{side}",
                 label="X 10+ points", game="TOR @ WSH", start=TIP, expires_ts=EXPIRES if intent == "rest" else 0)


def creds():
    return auth.Creds("x", "test", "key-123", "/dev/null")


def body(req):
    return json.loads(req.data)


class KalshiClient(unittest.TestCase):
    def broker(self, fake, key):
        return KalshiBroker("https://demo.example/trade-api/v2", creds(), transport=fake, key=key)

    def test_rsa_signature_covers_ts_method_and_full_path_only(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        h = self.broker(Fake(), key).headers("GET", "/portfolio/balance", ts_ms=1700000000000)
        key.public_key().verify(base64.b64decode(h["KALSHI-ACCESS-SIGNATURE"]),
                                b"1700000000000GET/trade-api/v2/portfolio/balance",
                                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                                hashes.SHA256())
        self.assertEqual(h["KALSHI-ACCESS-KEY"], "key-123")

    def test_ed25519_signature_and_query_excluded(self):
        key = ed25519.Ed25519PrivateKey.generate()
        fake = Fake((200, {"orders": []}))
        b = self.broker(fake, key)
        b.open_orders()
        req = fake.sent[0]
        self.assertIn("status=resting", req.full_url)
        ts = req.headers["Kalshi-access-timestamp"]
        key.public_key().verify(base64.b64decode(req.headers["Kalshi-access-signature"]),
                                f"{ts}GET/trade-api/v2/portfolio/orders".encode())

    def test_take_yes_is_ioc_bid_on_yes_book(self):
        fake = Fake((201, {"order_id": "o1", "fill_count": "5.00", "remaining_count": "0.00",
                           "average_fill_price": "0.6000"}))
        r = self.broker(fake, ed25519.Ed25519PrivateKey.generate()).place(order())
        req = fake.sent[0]
        self.assertEqual((req.get_method(), req.full_url), ("POST", "https://demo.example/trade-api/v2/portfolio/events/orders"))
        self.assertEqual(body(req), {"ticker": "KXNBAPTS-26DEC22TORWAS-TORX-10", "client_order_id": "pe-abc123",
                                     "side": "bid", "count": "5", "price": "0.6000",
                                     "self_trade_prevention_type": "taker_at_cross", "time_in_force": "immediate_or_cancel"})
        self.assertEqual((r.status, r.filled, r.avg_price, r.venue_order_id), ("filled", 5, 0.6, "o1"))

    def test_rest_no_is_post_only_ask_at_one_minus_price_with_expiry(self):
        fake = Fake((201, {"order_id": "o2", "fill_count": "0.00", "remaining_count": "5.00"}))
        r = self.broker(fake, ed25519.Ed25519PrivateKey.generate()).place(order(side="no", intent="rest", price=0.30))
        b = body(fake.sent[0])
        self.assertEqual((b["side"], b["price"], b["time_in_force"], b["post_only"], b["expiration_time"]),
                         ("ask", "0.7000", "good_till_canceled", True, EXPIRES))
        self.assertEqual(r.status, "resting")

    def test_ioc_unfilled_is_canceled_and_refusal_is_rejected(self):
        k = ed25519.Ed25519PrivateKey.generate()
        r = self.broker(Fake((201, {"order_id": "o3", "fill_count": "0", "remaining_count": "5"})), k).place(order())
        self.assertEqual(r.status, "canceled")
        r = self.broker(Fake((400, {"error": {"code": "invalid_order", "details": "post only cross"}})), k).place(
            order(intent="rest"))
        self.assertEqual(r.status, "rejected")
        self.assertIn("post only cross", r.message)

    def test_order_object_statuses_and_no_side_price(self):
        o = {"order": {"order_id": "o4", "status": "resting", "book_side": "ask", "yes_price_dollars": "0.7000",
                       "fill_count_fp": "2.00", "remaining_count_fp": "3.00"}}
        r = KalshiBroker._result(o)
        self.assertEqual((r.status, r.filled, r.avg_price), ("partial_resting", 2, 0.3))
        self.assertEqual(KalshiBroker._result({"status": "executed", "fill_count_fp": "5"}).status, "filled")

    def test_cancel_sends_market_ticker_and_confirms(self):
        fake = Fake((200, {"order_id": "o5", "reduced_by": "5.00"}),
                    (200, {"order": {"order_id": "o5", "status": "canceled", "fill_count_fp": "0"}}))
        r = self.broker(fake, ed25519.Ed25519PrivateKey.generate()).cancel("o5", "KXT")
        self.assertEqual(fake.sent[0].get_method(), "DELETE")
        self.assertTrue(fake.sent[0].full_url.endswith("/portfolio/events/orders/o5?market_ticker=KXT"))
        self.assertEqual(r.status, "canceled")

    def test_order_send_is_not_retried_on_server_error(self):
        fake = Fake((503, {"error": "busy"}))
        with self.assertRaises(Exception):
            self.broker(fake, ed25519.Ed25519PrivateKey.generate()).place(order())
        self.assertEqual(len(fake.sent), 1)


class PolymarketClient(unittest.TestCase):
    def broker(self, fake, key):
        return PolymarketUSBroker("https://api.example", creds(), transport=fake, key=key)

    def test_signature_and_idempotency_key(self):
        key = ed25519.Ed25519PrivateKey.generate()
        fake = Fake((200, {"id": "p1", "executions": []}),
                    (200, {"order": {"id": "p1", "state": "ORDER_STATE_FILLED", "cumQuantity": 5,
                                     "intent": "ORDER_INTENT_BUY_SHORT", "avgPx": {"value": "0.7000"}}}))
        r = self.broker(fake, key).place(order(side="no", price=0.30, market="astatc-nba-tor-was-2026-12-22-pts-x-gte10"))
        req = fake.sent[0]
        ts = req.headers["X-pm-timestamp"]
        key.public_key().verify(base64.b64decode(req.headers["X-pm-signature"]), f"{ts}POST/v1/orders".encode())
        self.assertEqual(req.headers["Idempotency-key"], "pe-abc123")
        b = body(req)
        self.assertEqual((b["intent"], b["price"], b["tif"], b["manualOrderIndicator"]),
                         ("ORDER_INTENT_BUY_SHORT", {"value": "0.70", "currency": "USD"},
                          "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL", "MANUAL_ORDER_INDICATOR_AUTOMATIC"))
        self.assertEqual((r.status, r.filled, r.avg_price), ("filled", 5, 0.3))

    def test_rest_is_good_till_date_post_only(self):
        fake = Fake((200, {"id": "p2"}), (200, {"order": {"id": "p2", "state": "ORDER_STATE_NEW", "cumQuantity": 0}}))
        r = self.broker(fake, ed25519.Ed25519PrivateKey.generate()).place(order(intent="rest", market="slug"))
        b = body(fake.sent[0])
        self.assertEqual((b["tif"], b["participateDontInitiate"], b["goodTillTime"]),
                         ("TIME_IN_FORCE_GOOD_TILL_DATE", True, "2026-12-22T23:55:00Z"))
        self.assertEqual(r.status, "resting")

    def test_secret_seed_loads_as_ed25519(self):
        seed = os.urandom(32)
        k = auth.private_key(auth.Creds("polymarket_us", "prod", "id", secret=base64.b64encode(seed + os.urandom(32)).decode()))
        raw = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        self.assertEqual(raw, seed)


class Credentials(unittest.TestCase):
    def test_refuses_keys_in_project_and_readable_files(self):
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "_k.pem")
        open(here, "w").close()
        os.chmod(here, 0o600)
        try:
            with self.assertRaisesRegex(auth.CredentialError, "inside the project"):
                auth._check_file(here)
        finally:
            os.remove(here)
        f = tempfile.NamedTemporaryFile(delete=False)
        os.chmod(f.name, 0o644)
        with self.assertRaisesRegex(auth.CredentialError, "readable by other users"):
            auth._check_file(f.name)
        os.chmod(f.name, 0o600)
        self.assertTrue(auth._check_file(f.name))

    def test_missing_credentials_say_what_to_do(self):
        with mock.patch.object(auth, "CRED_DIR", tempfile.mkdtemp()), mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(auth.CredentialError, "KALSHI_DEMO_KEY_ID"):
                auth.load("kalshi", "demo")

    def test_repr_hides_secret(self):
        self.assertNotIn("s3cret", repr(auth.Creds("polymarket_us", "prod", "abcdef123", secret="s3cret")))


STATS = {"PTS": {"pm": "basketball_player_points"}, "3PM": {"pm": "basketball_player_threes"}}


def pm_market(name, typ, line, bid, ask, slug):
    return {"slug": slug, "sportsMarketType": typ, "line": line, "active": True, "closed": False,
            "metadata": {"playerName": name}, "bestBidQuote": {"value": bid}, "bestAskQuote": {"value": ask}}


class PolymarketMatching(unittest.TestCase):
    def setUp(self):
        ev = {"event": {"markets": [
            pm_market("Ron Holland II", "basketball_player_points", 15, "0.4000", "0.4300", "pts-ronhol-gte15"),
            pm_market("Isaiah Joe", "basketball_player_threes", 2, "0.6100", "0.6300", "3pm-isajoe-gte2"),
            pm_market("Isaiah Joe", "basketball_team_total_points", 110, "0.5", "0.52", "team")]}}
        with mock.patch.object(pm, "get_json", return_value=ev):
            self.lad = pm.ladder("nba-det-okc-2026-12-22", STATS)

    def test_yes_and_no_prices_and_nickname_fallback(self):
        q = pm.quote(self.lad, "Isaiah Joe", "3PM", 2, "yes")
        self.assertEqual((q["market"], q["price"], q["best_bid"]), ("3pm-isajoe-gte2", 0.63, 0.61))
        q = pm.quote(self.lad, "Ronald Holland II", "PTS", 15, "no")        # Kalshi's spelling
        self.assertEqual((q["price"], q["best_bid"]), (0.6, 0.57))
        self.assertIsNone(pm.quote(self.lad, "Isaiah Joe", "PTS", 110, "yes"))

    def test_event_matched_by_start_time_and_team(self):
        evs = [{"slug": "nba-tor-was-2026-12-22", "startDate": "2026-12-23T00:00:00Z"},
               {"slug": "nba-mia-bos-2026-12-22", "startDate": "2026-12-23T00:00:00Z"}]
        g = {"start": TIP, "away": {"abbr": "TOR"}, "home": {"abbr": "WSH"}}
        self.assertEqual(pm.find_event(evs, g, {"WSH": "WAS"})["slug"], "nba-tor-was-2026-12-22")


class Routing(unittest.TestCase):
    def leg(self, pm_ask, pm_bid):
        return {"id": "K1:yes", "ticker": "K1", "side": "yes", "label": "X 10+", "game": "G", "start": TIP,
                "price": 0.60, "best_bid": 0.58, "spread": 0.02, "size": 500, "fair": 0.66, "maker_bid": 0.64,
                "verdict": "bet", "book": {"line": 9.5},
                "alt": {"polymarket_us": {"market": "pm-k1", "price": pm_ask, "best_bid": pm_bid, "spread": 0.02}}}

    def test_cheaper_venue_wins_and_kalshi_only_ignores_polymarket(self):
        l = self.leg(0.57, 0.55)
        self.assertEqual(P.route(l, ("kalshi", "polymarket_us"))[0], "polymarket_us")
        self.assertEqual(P.route(l, ("kalshi",))[0], "kalshi")
        self.assertEqual(P.route(self.leg(0.63, 0.61), ("kalshi", "polymarket_us"))[0], "kalshi")

    def test_no_take_below_min_bet_price(self):
        # A cheap Polymarket ask with a big edge is still not taken (owner's price floor, 2026-12-23).
        l = dict(self.leg(0.20, 0.18), fair=0.60, maker_bid=0.58)
        self.assertIsNone(P.assess(l, "polymarket_us", l["alt"]["polymarket_us"]))
        self.assertEqual(P.assess(l, "polymarket_us", dict(l["alt"]["polymarket_us"], price=C.MIN_BET_PRICE))[0], "take")

    def test_plan_builds_order_for_routed_venue(self):
        now = dt.datetime(2026, 12, 22, 21, tzinfo=dt.timezone.utc).timestamp()
        (o,) = P.plan({"legs": [self.leg(0.57, 0.55)]}, now=now, venues=("kalshi", "polymarket_us"))
        self.assertEqual((o.venue, o.market, o.price, o.intent), ("polymarket_us", "pm-k1", 0.57, "take"))


if __name__ == "__main__":
    unittest.main()
