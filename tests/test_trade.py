"""Order planning, risk limits, journal and paper cycles. No network.

Run from the project folder:  python3 -m unittest discover -s tests -v
"""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import config as C                                    # noqa: E402
from bot.trade import plan as P, risk, runner                  # noqa: E402
from bot.trade.journal import Journal                          # noqa: E402
from bot.trade.model import Order, Result, client_id, taker_fee  # noqa: E402
from bot.trade.paper import PaperBroker                        # noqa: E402

NOW = dt.datetime(2026, 12, 22, 21, 0, tzinfo=dt.timezone.utc).timestamp()   # 4 PM ET
TIP = "2026-12-23T00:00Z"                                                     # 7 PM ET


def leg(i, verdict, price, fair, maker_bid, game="TOR @ WSH", start=TIP, size=500, side="yes"):
    return {"id": f"T{i}:{side}", "ticker": f"T{i}", "side": side, "label": f"Player {i} 10+ points",
            "game": game, "start": start, "price": price, "fair": fair, "maker_bid": maker_bid,
            "size": size, "verdict": verdict}


def slate(legs, built=NOW):
    return {"built_at": dt.datetime.fromtimestamp(built, dt.timezone.utc).isoformat(), "legs": legs}


class Fees(unittest.TestCase):
    def test_rounds_up_per_order(self):
        self.assertEqual(taker_fee(0.5, 1, 0.07), 0.02)      # 1.75c -> 2c
        self.assertEqual(taker_fee(0.6, 5, 0.07), 0.09)      # 8.4c -> 9c
        self.assertEqual(taker_fee(0.5, 100, 0.07), 1.75)    # exact cents stay put

    def test_client_id_is_stable_and_retries_differ(self):
        a = client_id("2026-12-22", "T1:yes", "take#0")
        self.assertEqual(a, client_id("2026-12-22", "T1:yes", "take#0"))
        self.assertNotEqual(a, client_id("2026-12-22", "T1:yes", "take#1"))


class Planning(unittest.TestCase):
    def test_bet_becomes_take_at_ask_within_caps(self):
        (o,) = P.plan(slate([leg(1, "bet", 0.60, 0.66, 0.64)]), now=NOW)
        self.assertEqual((o.intent, o.price, o.expires_ts), ("take", 0.60, 0))
        self.assertLessEqual(o.cost, C.TRADING["max_order_cost"])
        self.assertGreater(o.fair * o.count, o.cost)          # still +EV after the rounded fee

    def test_rest_bids_at_maker_price_and_expires_before_tip(self):
        (o,) = P.plan(slate([leg(2, "rest", 0.84, 0.835, 0.81)]), now=NOW)
        tip = dt.datetime.fromisoformat(TIP).timestamp()
        self.assertEqual((o.intent, o.price, o.est_fee), ("rest", 0.81, 0.0))
        self.assertEqual(o.expires_ts, tip - C.TRADING["cancel_minutes_before_tip"] * 60)

    def test_skips_pass_legs_and_legs_close_to_tip(self):
        soon = dt.datetime.fromtimestamp(NOW + 600, dt.timezone.utc).isoformat()
        legs = [leg(1, "pass", 0.6, 0.6, 0.58), leg(2, "bet", 0.6, 0.66, 0.64, start=soon)]
        self.assertEqual(P.plan(slate(legs), now=NOW), [])

    def test_take_never_asks_for_more_than_is_offered(self):
        (o,) = P.plan(slate([leg(1, "bet", 0.20, 0.30, 0.28, size=3)]), now=NOW)
        self.assertLessEqual(o.count, 3)


class Risk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kill = mock.patch.object(risk, "KILL", os.path.join(self.tmp, "KILL"))
        self.kill.start()

    def tearDown(self):
        self.kill.stop()

    def order(self, cost=4.0, leg_id="T1:yes", game="G1"):
        return Order("paper", "T1", "yes", 0.5, int(cost / 0.5), "take", "cid", leg_id, game=game)

    def test_limits(self):
        cfg = dict(C.TRADING, max_order_cost=5, max_day_cost=10, max_game_cost=6)
        b = risk.Book()
        self.assertIsNone(risk.check(self.order(), b, cfg))
        self.assertIn("order cost", risk.check(self.order(cost=6), b, cfg))
        b.add({"game": "G1", "leg_id": "T9:yes"}, 4.0)
        self.assertIn("game limit", risk.check(self.order(), b, cfg))
        self.assertIsNone(risk.check(self.order(game="G2"), b, cfg))
        b.add({"game": "G2", "leg_id": "T8:yes"}, 4.0)
        self.assertIn("day limit", risk.check(self.order(game="G3"), b, cfg))
        b.legs.add("T1:yes")
        self.assertIn("already", risk.check(self.order(game="G3", cost=1), b, cfg))

    def test_kill_switch(self):
        open(risk.KILL, "w").close()
        self.assertIn("kill switch", risk.check(self.order(), risk.Book()))


class PaperCycles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kill = mock.patch.object(risk, "KILL", os.path.join(self.tmp, "KILL"))
        self.kill.start()
        self.j = Journal("paper", path=os.path.join(self.tmp, "paper.jsonl"))
        self.legs = [leg(1, "bet", 0.60, 0.66, 0.64), leg(2, "rest", 0.84, 0.835, 0.81, game="DET @ OKC")]

    def tearDown(self):
        self.kill.stop()

    def run_cycle(self, legs, now=NOW, built=None):
        s = slate(legs, built if built is not None else now)
        b = PaperBroker({l["id"]: l for l in legs}, self.j.orders(), now=now)
        return runner.cycle(s, b, self.j, now=now)

    def test_full_day(self):
        rep = self.run_cycle(self.legs)
        self.assertEqual(sorted(r.status for _, r in rep["placed"]), ["filled", "resting"])

        rep = self.run_cycle(self.legs, now=NOW + 600)             # same prices: nothing new
        self.assertEqual(rep["placed"], [])
        self.assertTrue(any("already" in why for _, why in rep["blocked"]))

        moved = [self.legs[0], dict(self.legs[1], price=0.81)]      # a seller came down to our bid
        rep = self.run_cycle(moved, now=NOW + 1200)
        self.assertEqual([r.status for _, r in rep["updated"]], ["filled"])
        self.assertEqual(self.j.active(), {})

    def test_resting_bid_cancelled_when_fair_value_falls(self):
        self.run_cycle(self.legs)
        worse = [self.legs[0], dict(self.legs[1], fair=0.80, maker_bid=0.78)]
        rep = self.run_cycle(worse, now=NOW + 600)
        self.assertEqual(len(rep["canceled"]), 1)
        self.assertIn("fair value fell", rep["canceled"][0][1])

    def test_resting_bid_expires_before_tip(self):
        self.run_cycle(self.legs)
        tip = dt.datetime.fromisoformat(TIP).timestamp()
        rep = self.run_cycle(self.legs, now=tip - 120)
        self.assertEqual([r.status for _, r in rep["updated"]], ["expired"])

    def test_stale_prices_send_nothing(self):
        rep = self.run_cycle(self.legs, now=NOW, built=NOW - 3600)
        self.assertEqual(rep["placed"], [])
        self.assertTrue(any("minutes old" in e for e in rep["errors"]))

    def test_kill_switch_cancels_and_stops(self):
        self.run_cycle(self.legs)
        open(risk.KILL, "w").close()
        rep = self.run_cycle(self.legs, now=NOW + 60)
        self.assertEqual([why for _, why in rep["canceled"]], ["kill switch"])
        self.assertEqual(rep["placed"], [])

    def test_lost_reply_is_never_sent_twice(self):
        s = slate(self.legs)
        b = PaperBroker({l["id"]: l for l in self.legs}, now=NOW)
        with mock.patch.object(PaperBroker, "place", side_effect=TimeoutError("read timed out")):
            rep = runner.cycle(s, b, self.j, now=NOW)
        self.assertEqual(len(rep["errors"]), 2)
        self.assertEqual({v["status"] for v in self.j.orders().values()}, {"unknown"})
        # next cycle asks the venue by client id instead of sending again
        b2 = PaperBroker({l["id"]: l for l in self.legs}, self.j.orders(), now=NOW + 60)
        with mock.patch.object(PaperBroker, "find", return_value=Result("filled", filled=5, avg_price=0.6)) as f:
            rep = runner.cycle(slate(self.legs, NOW + 60), b2, self.j, now=NOW + 60)
        self.assertEqual(f.call_count, 2)
        self.assertEqual(rep["placed"], [])

    def test_one_leg_per_player(self):
        a, b = leg(1, "bet", 0.57, 0.62, 0.60), leg(2, "bet", 0.25, 0.29, 0.27)
        a["player"] = b["player"] = "Caleb Martin"
        rep = self.run_cycle([a, b])
        self.assertEqual(len(rep["placed"]), 1)
        self.assertIn("already exposed to Caleb Martin", rep["blocked"][0][1])

    def test_day_limit_holds_across_cycles(self):
        many = [leg(i, "bet", 0.50, 0.58, 0.56, game=f"G{i}") for i in range(30)]
        self.run_cycle(many)
        self.run_cycle(many, now=NOW + 600)
        book = self.j.book(P.trade_day(NOW))
        self.assertLessEqual(book.day_cost, C.TRADING["max_day_cost"] + 1e-9)


if __name__ == "__main__":
    unittest.main()
