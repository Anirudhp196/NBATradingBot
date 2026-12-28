"""Real-money step of the crypto test (bot/crosslive.py), against a fake broker. No network, no keys."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import config as C, crossfollow as X, crosslive as L  # noqa: E402
from bot.trade.model import Order, Result  # noqa: E402
from bot.trade.polymarket_us import PolymarketUSBroker  # noqa: E402

T0 = 1_800_000_000.0


def snap(kb, ka, pb, po, tk="KXBTC15M-W1", close=T0 + 600, depth=500):
    return {"t": T0, "coin": "btc", "tk": tk, "slug": "cpc-btc-w1", "close": close, "strike": 1.0,
            "k": {"bid": kb, "bid_sz": 1000, "ask": ka, "ask_sz": 1000},
            "pm": {"bids": [[pb, depth], [pb - 0.01, 900]], "offers": [[po, depth], [po + 0.01, 900]]}}


class FakeBroker:
    def __init__(self, filled=None):
        self.sent, self.filled = [], filled

    def place(self, o):
        self.sent.append(o)
        n = o.count if self.filled is None else self.filled
        return Result("filled" if n == o.count else "partial", filled=n, avg_price=o.price - 0.01, venue_order_id=f"v{len(self.sent)}")


class Base(unittest.TestCase):
    def setUp(self):
        self.old = L.DIR
        L.DIR = tempfile.mkdtemp()
        # the sizes these tests were written for, so changing the live sizes in config does not break them
        p = mock.patch.dict(C.CROSS_LIVE, {"stake": 5.00, "max_day_cost": 50.00, "max_day_loss": 25.00,
                                           "max_open_cost": 20.00, "max_orders_per_day": 40})
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        L.DIR = self.old

    def trade(self, s, side):
        r = X.open_trade(s, side)
        X.add_fills(r, s)
        return r


class Plan(Base):
    def test_up_limit_is_best_plus_slip_and_count_fits_stake(self):
        p = L.plan(snap(0.70, 0.71, 0.63, 0.64), "up")                 # Kalshi 70.5%, best offer 64c
        self.assertAlmostEqual(p["limit"], 0.65)
        self.assertEqual(p["count"], int(5.0 // (0.65 + 0.0695 * 0.65 * 0.35)))
        self.assertLessEqual(p["est_cost"], 5.0)

    def test_down_priced_from_up_bids_and_capped_by_kalshi(self):
        p = L.plan(snap(0.40, 0.41, 0.52, 0.53), "down")               # Kalshi Down 59.5%; Down offer = 1 - 0.52
        self.assertAlmostEqual(p["best"], 0.48)
        self.assertAlmostEqual(p["limit"], 0.49)
        q = L.plan(snap(0.40, 0.41, 0.44, 0.45), "down")                # Down offer 56c: no room under 59.5% - 2 - fee
        self.assertIn("skip", q)

    def test_down_order_body_is_buy_short_at_yes_price(self):
        o = Order(venue="polymarket_us", market="cpc-btc-w1", side="no", price=0.49, count=9, intent="take",
                  client_id="pe-x", leg_id="W1:down")
        b = PolymarketUSBroker._order_body(o)
        self.assertEqual((b["intent"], b["price"]["value"], b["tif"], b["manualOrderIndicator"]),
                         ("ORDER_INTENT_BUY_SHORT", "0.51", "TIME_IN_FORCE_IMMEDIATE_OR_CANCEL", "MANUAL_ORDER_INDICATOR_AUTOMATIC"))


class Switches(Base):
    def test_off_by_default_and_every_switch_counts(self):
        with mock.patch.multiple(C, LIVE_ENABLED=False, POLYMARKET_US_APPROVED=False), \
                mock.patch.dict(C.CROSS_LIVE, {"enabled": False}):
            self.assertGreaterEqual(len(L.problems(True)), 3)           # every config switch counts
        self.assertIn('config.CROSS_LIVE["enabled"] is False', L.problems(True))   # as shipped: this step stays off
        with mock.patch.object(C, "LIVE_ENABLED", True), mock.patch.object(C, "POLYMARKET_US_APPROVED", True), \
                mock.patch.dict(C.CROSS_LIVE, {"enabled": True}):
            self.assertEqual(L.problems(True), [])
            self.assertEqual(L.problems(False), ["started without --live"])
            open(L.kill_path(), "w").close()
            self.assertEqual(len(L.problems(True)), 1)
            self.assertIsNone(L.connect(True, out=lambda s: None))     # kill file: no broker, nothing raised

    def test_without_broker_only_the_plan_is_saved(self):
        s = snap(0.70, 0.71, 0.63, 0.64)
        r = self.trade(s, "up")
        self.assertIsNone(L.act(r, s, None, now=T0))
        self.assertIn("limit", r["plan"])
        self.assertNotIn("live", r)
        self.assertEqual(L.journal().events(), [])


class Sending(Base):
    def test_sends_once_per_window_and_journals(self):
        s = snap(0.70, 0.71, 0.63, 0.64)
        b = FakeBroker()
        r = self.trade(s, "up")
        L.act(r, s, b, now=T0, out=lambda m: None)
        self.assertEqual(len(b.sent), 1)
        o = b.sent[0]
        self.assertEqual((o.venue, o.market, o.side, o.intent), ("polymarket_us", "cpc-btc-w1", "yes", "take"))
        self.assertEqual(r["live"]["status"], "filled")
        r2 = self.trade(s, "up")                                         # same window again (e.g. after a restart)
        L.act(r2, s, b, now=T0, out=lambda m: None)
        self.assertEqual(len(b.sent), 1)
        self.assertEqual(len([e for e in L.journal().events() if e["ev"] == "place"]), 1)

    def test_caps_per_window_across_coins_and_day_loss(self):
        b = FakeBroker()
        with mock.patch.dict(C.CROSS_LIVE, {"max_per_window": 2}):
            for coin in ("btc", "eth", "sol"):
                s = dict(snap(0.70, 0.71, 0.63, 0.64, tk=f"KX{coin.upper()}15M-W1"), coin=coin)
                L.act(self.trade(s, "up"), s, b, now=T0, out=lambda m: None)
            self.assertEqual(len(b.sent), 2)                             # the third coin is held back
        J = L.journal()
        for cid in list(J.orders()):
            J.settled(cid, "no", 13.0, 0.0)                              # two losses of $13: past the $25 stop
        s = snap(0.70, 0.71, 0.63, 0.64, tk="KXBTC15M-W2", close=T0 + 1500)
        r = self.trade(s, "up")
        L.act(r, s, b, now=T0, out=lambda m: None)
        self.assertEqual(len(b.sent), 2)
        self.assertIn("down $26.00", r["plan"]["blocked"])

    def test_settle_live_records_payout_from_the_paper_result(self):
        s = snap(0.70, 0.71, 0.63, 0.64)
        r = self.trade(s, "up")
        L.act(r, s, FakeBroker(filled=4), now=T0, out=lambda m: None)
        X.score(r, up_won=True)
        self.assertTrue(L.settle_live([r]))
        st = L.journal().orders()[r["live"]["client_id"]]["settle"]
        px = r["live"]["avg_price"]
        self.assertAlmostEqual(st["payout"], 4.0)
        self.assertAlmostEqual(st["cost"], round(4 * (px + 0.0695 * px * (1 - px)), 2))
        self.assertAlmostEqual(r["live"]["pnl"], round(4.0 - 4 * (px + 0.0695 * px * (1 - px)), 2))
        self.assertFalse(L.settle_live([r]))                             # only once
        self.assertEqual(L.summary()["won"], 1)


if __name__ == "__main__":
    unittest.main()
