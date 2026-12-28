"""Real-order test on the fast recorder (bot/fastlive.py): $0.20 bets, 5 filled at most, $1 in all, 1 a window.
Against fake brokers and connections only: no network, no keys."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import config as C, crossfollow as X, fastlive as FL  # noqa: E402
from bot.trade.model import Order, Result  # noqa: E402

T0 = 1_800_000_000.0


def snap(kb, ka, pb, po, tk="KXBTC15M-W1", close=T0 + 600, coin="btc", t=T0, pm_age=0.0):
    return {"t": t, "coin": coin, "tk": tk, "slug": "cpc-btc-w1", "close": close, "strike": 1.0, "pm_age": pm_age,
            "k": {"bid": kb, "bid_sz": 1000, "ask": ka, "ask_sz": 1000},
            "pm": {"bids": [[pb, 500], [pb - 0.01, 900]], "offers": [[po, 500], [po + 0.01, 900]]}}


class FakeBroker:
    last_balance = 10.0

    def __init__(self, filled=True, drop=None, sent_after=None):
        self.sent, self.filled, self.pings, self.bal = [], filled, 0, 10.0
        self.drop, self.sent_after = drop, sent_after

    def place(self, o):
        self.sent.append(o)
        raw = {"sent": (o.start_t + self.sent_after) if self.sent_after is not None else time.time(), "post_s": 0.09}
        if not self.filled:
            return Result("canceled", filled=0, venue_order_id=f"v{len(self.sent)}", raw=raw)
        self.bal -= self.drop if self.drop is not None else o.count * o.price + o.est_fee
        return Result("filled", filled=o.count, avg_price=o.price, venue_order_id=f"v{len(self.sent)}", raw=raw)

    def balance(self):
        self.pings += 1
        return round(self.bal, 4)


class Base(unittest.TestCase):
    def setUp(self):
        self.old = FL.DIR
        FL.DIR = tempfile.mkdtemp()
        p = mock.patch.dict(C.CROSS_PROBE, {"enabled": False, "stake": 0.20, "max_fills": 5, "max_total_cost": 1.00,
                                            "max_orders": 20, "max_per_window": 1, "max_open_cost": 1.00,
                                            "fee": 0.0695, "budget_fee": 0.11, "watch_s": 3,
                                            "min_attempt_gap_s": 0, "max_loss": None, "min_stake": 0.05,
                                            "coins": None})
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        FL.DIR = self.old

    def trade(self, s, side="up"):
        r = X.open_trade(s, side, C.CROSS_FAST)
        X.add_fills(r, s, C.CROSS_FAST)
        return r

    def wait(self, live, n, now=None):
        got, end = [], time.time() + 3
        while len(got) < n and time.time() < end:
            got += live.poll(now)
            time.sleep(0.01)
        return got

    def bet(self, live, tk, close, coin="btc"):
        """One signal; returns the order sent or None (with the reason on the trade)."""
        s = snap(0.70, 0.71, 0.63, 0.64, tk=tk, close=close, coin=coin)
        r = self.trade(s)
        o = live.prepare(r, s, now=T0)
        if o:
            live.send(o, r)
            self.wait(live, 1, now=T0)
        return o, r


class Switches(Base):
    def test_off_by_default_and_every_switch_counts(self):
        with mock.patch.multiple(C, LIVE_ENABLED=False, POLYMARKET_US_APPROVED=False):
            why = FL.problems(False)                                   # the patch.dict in setUp has enabled False
        for part in ("--live", "LIVE_ENABLED", "POLYMARKET_US_APPROVED", "CROSS_PROBE"):
            self.assertTrue(any(part in w for w in why), part)
        with mock.patch.multiple(C, LIVE_ENABLED=True, POLYMARKET_US_APPROVED=True), \
                mock.patch.dict(C.CROSS_PROBE, {"enabled": True}):
            self.assertEqual(FL.problems(True), [])
            open(FL.kill_path(), "w").close()
            self.assertTrue(any("kill" in w for w in FL.problems(True)))
        self.assertIsNone(FL.connect(False, out=lambda s: None))     # nothing is built while a switch is off


class Plan(Base):
    def test_up_bet_is_at_most_twenty_cents_at_the_app_fee(self):
        p = FL.plan(snap(0.70, 0.71, 0.63, 0.64), "up")                # Kalshi 70.5%, best offer 64c
        self.assertAlmostEqual(p["limit"], 0.65)
        self.assertAlmostEqual(p["count"], 0.29)                       # 0.30 would cost 0.195 + 1c fee
        self.assertEqual(p["est_fee"], 0.01)
        self.assertLessEqual(p["est_cost"], 0.20)

    def test_down_bet_fits_whichever_way_polymarket_reads_the_price(self):
        q = FL.plan(snap(0.40, 0.41, 0.52, 0.53), "down")              # Down at 48c + 1c
        self.assertAlmostEqual(q["limit"], 0.49)
        self.assertAlmostEqual(q["count"], 0.36)
        for px in (q["limit"], 1 - q["limit"]):
            self.assertLessEqual(q["count"] * px + q["est_fee"], 0.20 + 1e-9)
        cheap = FL.plan(snap(0.55, 0.56, 0.66, 0.67), "down")          # Down at 34c + 1c: sized as if 65c
        self.assertAlmostEqual(cheap["limit"], 0.35)
        self.assertLessEqual(cheap["count"] * 0.65 + cheap["est_fee"], 0.20 + 1e-9)
        self.assertGreater(cheap["count"] * 0.65 + cheap["est_fee"], 0.18)

    def test_spent_counts_the_worst_case_and_a_bigger_balance_drop(self):
        o = {"side": "no", "price": 0.40, "count": 0.30}
        filled = {"order": o, "status": "filled", "filled": 0.30, "history": [{"result": {"raw": {}}}]}
        self.assertAlmostEqual(FL.spent(filled), 0.30 * 0.60 + 0.01)   # Down at 40c counted at 60c
        unknown = dict(filled, status="unknown", filled=0)
        self.assertAlmostEqual(FL.spent(unknown), 0.30 * 0.60 + 0.01)
        none = dict(filled, status="canceled", filled=0)
        self.assertEqual(FL.spent(none), 0.0)
        dropped = dict(filled, history=[{"result": {"raw": {"balance_drop": 0.25}}}])
        self.assertEqual(FL.spent(dropped), 0.25)

    def test_fractional_quantity_goes_out_and_comes_back(self):
        from bot.trade.polymarket_us import PolymarketUSBroker as B
        o = Order(venue="polymarket_us", market="m", side="no", price=0.49, count=0.4, intent="take", client_id="c", leg_id="l")
        self.assertEqual(B._order_body(o)["quantity"], 0.4)
        self.assertEqual(B._order_body(Order("polymarket_us", "m", "yes", 0.5, 9, "take", "c", "l"))["quantity"], 9)
        r = B._result({"order": {"state": "ORDER_STATE_FILLED", "cumQuantity": 0.29, "avgPx": {"value": "0.36"},
                                 "intent": "ORDER_INTENT_BUY_SHORT", "id": "x"}})
        self.assertEqual((r.status, r.filled, r.avg_price), ("filled", 0.29, 0.64))


class Sending(Base):
    def test_sends_once_per_window_times_it_and_journals(self):
        brk = FakeBroker()
        live = FL.Live(brk, out=lambda s: None)
        o, r = self.bet(live, "A", T0 + 600)
        self.assertEqual(r["live"]["client_id"], o.client_id)
        live._send(o, r["t_signal"])                                   # a resend of the same window is dropped
        live.halt = True
        self.assertEqual(len(brk.sent), 1)
        orders = FL.journal().orders()
        self.assertEqual(list(orders), [o.client_id])
        raw = orders[o.client_id]["history"][0]["result"]["raw"]
        for k in ("signal_to_send_s", "signal_to_reply_s", "balance_before", "balance_after", "balance_drop"):
            self.assertIn(k, raw)

    def test_one_order_a_window_across_coins(self):
        live = FL.Live(FakeBroker(), out=lambda s: None)
        o1, _ = self.bet(live, "KXBTC15M-A", T0 + 600, coin="btc")
        o2, r2 = self.bet(live, "KXETH15M-A", T0 + 600, coin="eth")     # same window, another coin
        o3, _ = self.bet(live, "KXETH15M-B", T0 + 1500, coin="eth")     # next window
        live.halt = True
        self.assertTrue(o1 and o3)
        self.assertIsNone(o2)
        self.assertIn("1 filled order already in this window", r2["plan"]["blocked"])

    def test_an_unfilled_order_leaves_the_window_open(self):
        brk = FakeBroker(filled=False)
        live = FL.Live(brk, out=lambda s: None)
        o1, _ = self.bet(live, "KXBTC15M-A", T0 + 600, coin="btc")      # expires unfilled
        o2, _ = self.bet(live, "KXETH15M-A", T0 + 600, coin="eth")      # same window: still allowed
        brk.filled = True
        o3, _ = self.bet(live, "KXSOL15M-A", T0 + 600, coin="sol")      # fills: the window is done
        o4, r4 = self.bet(live, "KXXRP15M-A", T0 + 600, coin="xrp")
        live.halt = True
        self.assertTrue(o1 and o2 and o3)
        self.assertIsNone(o4)
        self.assertIn("1 filled order already in this window", r4["plan"]["blocked"])
        self.assertEqual(FL.summary()["filled"], 1)

    def test_a_later_gap_tries_again_with_its_own_id_but_not_at_every_flicker(self):
        with mock.patch.dict(C.CROSS_PROBE, {"min_attempt_gap_s": 2}):
            brk = FakeBroker(filled=False)
            live = FL.Live(brk, out=lambda s: None)
            o1, r = self.bet(live, "A", T0 + 600)                        # Up, expires
            s2 = snap(0.30, 0.31, 0.36, 0.37, tk="A", t=T0 + 1.0)        # gap the other way 1 s later: too soon
            self.assertIsNone(live.prepare(r, s2, now=T0 + 1.0, side="down"))
            s3 = dict(s2, t=T0 + 5.0)
            o3 = live.prepare(r, s3, now=T0 + 5.0, side="down")
            self.assertIsNotNone(o3)
            self.assertNotEqual(o3.client_id, o1.client_id)
            self.assertEqual((o3.side, r["plan"]["side"]), ("no", "down"))
            live.send(o3, r, s3)
            self.wait(live, 1, now=T0 + 5.0)
            live.halt = True
        self.assertEqual(len(brk.sent), 2)
        self.assertEqual((r["attempts"], r["live"]["side"], r["live"]["t_signal"]), (2, "down", T0 + 5.0))

    def test_settle_an_attempt_on_the_other_side_from_the_paper_trade(self):
        live = FL.Live(FakeBroker(), out=lambda s: None)
        s0 = snap(0.30, 0.31, 0.36, 0.37, tk="A")
        r = self.trade(s0, side="up")                                  # paper trade Up (as at its first signal)
        o = live.prepare(r, s0, now=T0 + 5, side="down")
        live.send(o, r, s0)
        self.wait(live, 1, now=T0)
        live.halt = True
        X.score(r, up_won=False)                                       # Up lost, so our Down won
        self.assertTrue(FL.settle_live([r]))
        self.assertGreater(r["live"]["pnl"], 0)
        self.assertEqual(FL.summary()["won"], 1)

    def test_five_filled_then_stop_and_never_past_a_dollar(self):
        brk = FakeBroker()
        live = FL.Live(brk, out=lambda s: None)
        made = [self.bet(live, f"W{i}", T0 + 900 * i) for i in range(7)]
        live.halt = True
        sent = [o for o, _ in made if o]
        self.assertEqual(len(sent), 5)
        self.assertIn("test stops at 5", made[5][1]["plan"]["blocked"])
        self.assertLessEqual(FL.summary()["spent"], 1.00)
        self.assertLessEqual(sum(FL.bound(o.side, o.price, o.count) for o in sent), 1.00 + 1e-9)
        self.assertGreaterEqual(brk.bal, 9.0 - 1e-9)

    def test_dollar_total_binds_before_five_when_bets_cost_more(self):
        with mock.patch.dict(C.CROSS_PROBE, {"stake": 0.30, "max_open_cost": 5.0}):
            live = FL.Live(FakeBroker(), out=lambda s: None)
            made = [self.bet(live, f"W{i}", T0 + 900 * i) for i in range(5)]
            live.halt = True
        self.assertEqual(sum(1 for o, _ in made if o), 3)                # 3 x ~$0.30; a 4th would pass $1
        self.assertIn("pass the $1.00 total", made[3][1]["plan"]["blocked"])

    def test_unfilled_orders_are_not_bets_but_count_as_orders(self):
        with mock.patch.dict(C.CROSS_PROBE, {"max_orders": 3}):
            live = FL.Live(FakeBroker(filled=False), out=lambda s: None)
            made = [self.bet(live, f"W{i}", T0 + 900 * i) for i in range(4)]
            live.halt = True
        self.assertEqual(sum(1 for o, _ in made if o), 3)
        self.assertIn("the cap is 3", made[3][1]["plan"]["blocked"])
        self.assertEqual(FL.summary()["spent"], 0.0)

    def test_an_order_on_the_wire_counts_against_the_caps(self):
        gate = threading.Event()

        class Slow(FakeBroker):
            def place(self, o):
                gate.wait(2)
                return super().place(o)

        with mock.patch.dict(C.CROSS_PROBE, {"max_fills": 1}):
            live = FL.Live(Slow(), out=lambda s: None)
            s1, s2 = snap(0.70, 0.71, 0.63, 0.64, tk="A"), snap(0.70, 0.71, 0.63, 0.64, tk="B", close=T0 + 1500)
            r1, r2 = self.trade(s1), self.trade(s2)
            live.send(live.prepare(r1, s1, now=T0), r1)                  # not journaled yet: the broker is waiting
            self.assertIsNone(live.prepare(r2, s2, now=T0))
            self.assertIn("bets made", r2["plan"]["blocked"])
            gate.set()
            self.wait(live, 1, now=T0)
            live.halt = True

    def test_no_orders_before_a_balance_is_read(self):
        class NoBal(FakeBroker):
            last_balance = None

            def balance(self):
                raise OSError("offline")

        live = FL.Live(NoBal(), out=lambda s: None)
        o, r = self.bet(live, "A", T0 + 600)
        live.halt = True
        self.assertIsNone(o)
        self.assertIn("no balance", r["plan"]["blocked"])

    def test_a_balance_drop_above_the_bound_stops_the_test(self):
        live = FL.Live(FakeBroker(drop=0.50), out=lambda s: None)       # charged far more than the sizing allows
        o1, _ = self.bet(live, "A", T0 + 600)
        o2, r2 = self.bet(live, "B", T0 + 1500)
        live.halt = True
        self.assertTrue(o1)
        self.assertIsNone(o2)
        self.assertTrue(os.path.exists(FL.kill_path()))
        self.assertEqual(FL.summary()["spent"], 0.5)                     # the drop counts, not the plan

    def test_balance_floor(self):
        with open(FL.start_path(), "w") as f:
            json.dump({"balance": 10.0}, f)
        brk = FakeBroker()
        brk.last_balance = 9.05                                          # something else took money since the start
        live = FL.Live(brk, out=lambda s: None)
        o, r = self.bet(live, "A", T0 + 600)
        live.halt = True
        self.assertIsNone(o)
        self.assertIn("below the $10.00 it started at", r["plan"]["blocked"])

    def test_net_loss_limit_sizes_the_last_bet_down_and_stops(self):
        # owner, 2026-12-25 ~13:50 ET: keep betting "until we have exhausted the full $1", counted as net loss
        with mock.patch.dict(C.CROSS_PROBE, {"max_loss": 0.50, "max_total_cost": None, "max_fills": 30,
                                             "max_open_cost": 5.0}):
            brk = FakeBroker()
            live = FL.Live(brk, out=lambda s: None)
            made = [self.bet(live, f"W{i}", T0 + 900 * i) for i in range(5)]
            live.halt = True
            sent = [o for o, _ in made if o]
            self.assertEqual(len(sent), 3)                               # $0.1985, $0.1985, then what is left
            self.assertEqual((sent[0].count, sent[2].count), (0.29, 0.13))
            self.assertLessEqual(made[2][1]["plan"]["est_cost"], 0.50 - 2 * 0.1985 + 1e-9)
            self.assertIn("net-loss limit", made[3][1]["plan"]["blocked"])
            self.assertLessEqual(FL.losses(), 0.50 + 1e-9)
            self.assertGreaterEqual(brk.bal, 10.0 - 0.50 - 1e-9)
            self.assertAlmostEqual(FL.summary()["room"], round(0.50 - FL.losses(), 4))

    def test_net_loss_counts_payouts_and_the_balance(self):
        with mock.patch.dict(C.CROSS_PROBE, {"max_loss": 1.00, "max_total_cost": None, "max_fills": 30}):
            live = FL.Live(FakeBroker(), out=lambda s: None)
            o, r = self.bet(live, "A", T0 + 600)
            for cid, info in live.poll(T0):
                r["live"].update(info)
            live.halt = True
            self.assertAlmostEqual(FL.losses(), 0.1985)                  # 0.29 x 65c + the 1c fee bound
            X.score(r, up_won=True)
            FL.settle_live([r])
            self.assertAlmostEqual(FL.losses(), round(0.1985 - 0.29, 4))  # a win gives room back
            self.assertAlmostEqual(FL.room(balance=9.50), 0.50)          # the balance's count, when it is the smaller
            self.assertAlmostEqual(FL.room([("w", 0.20)], balance=9.50), 0.30)   # less what is on the wire

    def test_a_coin_switched_off_sends_nothing(self):
        # owner, 2026-12-25 ~14:20 ET: "can you disable XRP"
        with mock.patch.dict(C.CROSS_PROBE, {"coins": ("btc", "eth", "sol")}):
            live = FL.Live(FakeBroker(), out=lambda s: None)
            o_xrp, r_xrp = self.bet(live, "X", T0 + 600, coin="xrp")
            o_btc, _ = self.bet(live, "B", T0 + 1500, coin="btc")
            live.halt = True
        self.assertIsNone(o_xrp)
        self.assertNotIn("plan", r_xrp)                                  # not even planned
        self.assertIsNotNone(o_btc)

    def test_the_owners_own_bets_are_not_the_tests_loss(self):
        # 2026-12-25 ~14:02 ET: the owner bet $0.988 on a parlay from the same account
        with mock.patch.dict(C.CROSS_PROBE, {"max_loss": 1.00, "max_total_cost": None, "max_fills": 30}):
            with open(FL.start_path(), "w") as f:
                json.dump({"balance": 10.0}, f)
            self.assertAlmostEqual(FL.room(balance=9.0118), 0.0118)      # without the record: the parlay looks like ours
            FL.add_outside(0.988201, "owner's parlay")
            self.assertAlmostEqual(FL.outside(), 0.988201)
            self.assertAlmostEqual(FL.room(balance=9.0118), 1.0, places=3)
            p = {"est_cost": 0.1985}
            self.assertIsNone(FL.limits(p, "W", balance=9.0118))           # nor does the balance floor count it
            self.assertIn("net-loss limit", FL.limits(p, "W", balance=8.00))   # $2 gone, $1.01 of it not the owner's

    def test_settle_records_payout_from_the_paper_result(self):
        live = FL.Live(FakeBroker(), out=lambda s: None)
        o, r = self.bet(live, "A", T0 + 600)
        for cid, info in live.poll(T0):
            r["live"].update(info)
        r["live"].update(status="filled", filled=o.count)
        live.halt = True
        X.score(r, up_won=True)
        self.assertTrue(FL.settle_live([r]))
        self.assertAlmostEqual(r["live"]["pnl"], round(0.29 - (0.29 * 0.65 + 0.01), 2))
        sm = FL.summary()
        self.assertEqual((sm["orders"], sm["filled"], sm["settled"], sm["won"]), (1, 1, 1, 1))


class Timing(Base):
    def run_one(self, filled):
        brk = FakeBroker(filled=filled)
        live = FL.Live(brk, out=lambda s: None)
        s0 = snap(0.70, 0.71, 0.63, 0.64, tk="A")
        r = self.trade(s0)
        o = live.prepare(r, s0, now=T0)
        o.start_t = T0                                                  # FakeBroker: sent 0.03 s after the signal
        brk.sent_after = 0.03
        live.send(o, r)
        live.observe(s0, now=T0)
        # 0.10 s later a Polymarket book that arrived 0.02 s earlier shows Up at 67/68c: no shares left at 65c, gap 3 pts
        live.observe(snap(0.70, 0.71, 0.67, 0.68, tk="A", t=T0 + 0.10, pm_age=0.02), now=T0 + 0.10)
        live.observe(snap(0.70, 0.71, 0.67, 0.68, tk="B", t=T0 + 0.15), now=T0 + 0.15)   # another market: ignored
        got = self.wait(live, 1, now=T0 + 0.2)
        self.assertEqual(len(got), 1)
        done = live.poll(now=T0 + 3.5)
        live.halt = True
        return o, dict(done)[o.client_id]["timing"]

    def test_order_against_the_price_filled(self):
        o, t = self.run_one(True)
        self.assertEqual((t["send_s"], t["post_s"], t["arrive_s"]), (0.03, 0.09, 0.075))
        self.assertEqual((t["pm_moved_s"], t["past_limit_s"], t["gap_closed_s"]), (0.08, 0.08, 0.1))
        self.assertEqual(t["gap_closed_by"], "Polymarket")
        self.assertTrue(t["arrived_first"])
        self.assertEqual((t["status"], t["filled"]), ("filled", 0.29))
        self.assertEqual(t["best_at_arrive"], 0.64)
        with open(FL.timing_path()) as f:
            line = json.loads(f.readline())
        self.assertEqual(len(line["trace"]), 2)
        d = FL.summary()["detail"][0]
        self.assertEqual((d["arrive_s"], d["past_limit_s"], d["arrived_first"]), (0.075, 0.08, True))

    def test_order_against_the_price_not_filled(self):
        o, t = self.run_one(False)
        self.assertEqual((t["status"], t["filled"]), ("canceled", 0))
        self.assertEqual(t["past_limit_s"], 0.08)
        self.assertEqual(FL.summary()["detail"][0]["status"], "canceled")

    def test_first_real_order_judged_on_polymarket_clock(self):
        # 2026-12-24 23:40 ET XRP: our estimate said the order arrived (0.07 s) before the shares ran out (book received
        # 0.11 s), but on Polymarket's clock the offer moved at .041 and our order was created at .083: 0.042 s late
        w = {"coin": "xrp", "tk": "A", "side": "up", "limit": 0.67, "count": 0.28, "t_signal": 1798173638.97,
             "best0": 0.66, "pm_moved_s": 0.11, "past_limit_s": 0.11, "gap_closed_s": 0.107,
             "pm_moved_pm_ts": "2026-12-25T04:40:39.040751789Z", "past_limit_pm_ts": "2026-12-25T04:40:39.040751789Z",
             "trace": [[0.002, -0.01, 0.66, 56.0, 0.655, 0.735, "2026-12-25T04:40:38.903107015Z"],
                       [0.107, 0.11, 0.72, 0, 0.7, 0.725, "2026-12-25T04:40:39.040751789Z"]],
             "reply": {"status": "expired", "filled": 0, "signal_to_send_s": 0.008, "post_s": 0.113,
                       "signal_to_reply_s": 0.121, "order_times": {"createTime": "2026-12-25T04:40:39.082523098Z",
                                                                   "insertTime": "2026-12-25T04:40:39.083645054Z"}}}
        t = FL.finish(w)
        self.assertAlmostEqual(t["arrive_s"], 0.065, delta=0.001)          # 0.008 + 0.113 / 2
        self.assertEqual(t["pm_clock_order_to_past_limit_s"], -0.042)
        self.assertEqual(t["pm_clock_book_to_order_s"], 0.179)
        self.assertEqual((t["arrived_first"], t["arrived_first_by"]), (False, "Polymarket clock"))

    def test_logged_before_the_move_but_filled_nothing_was_not_first(self):
        # 2026-12-25 01:27 ET BTC Up at 78c: created .225, the feed showed 1,292 shares at 77c until its .282 book, yet the
        # order expired with nothing filled at .227: Polymarket's engine had pulled the offers before its feed showed it
        w = {"coin": "btc", "tk": "B", "side": "up", "limit": 0.78, "count": 0.24, "t_signal": 1798180021.1,
             "best0": 0.77, "pm_moved_s": 0.16, "past_limit_s": 0.16, "gap_closed_s": 0.17,
             "pm_moved_pm_ts": "2026-12-25T06:27:01.282142357Z", "past_limit_pm_ts": "2026-12-25T06:27:01.282142357Z",
             "trace": [[0.0, -0.04, 0.77, 1291.59, 0.765, 0.815, "2026-12-25T06:27:01.066392690Z"],
                       [0.17, 0.16, 0.8, 0, 0.795, 0.785, "2026-12-25T06:27:01.282142357Z"]],
             "reply": {"status": "expired", "filled": 0, "signal_to_send_s": 0.017, "post_s": 0.11,
                       "signal_to_reply_s": 0.127, "order_times": {"createTime": "2026-12-25T06:27:01.225037350Z",
                                                                   "lastTransactTime": "2026-12-25T06:27:01.226850195Z"}}}
        t = FL.finish(w)
        self.assertEqual(t["pm_clock_order_to_past_limit_s"], 0.057)
        self.assertEqual((t["arrived_first"], t["arrived_first_by"], t["pm_feed_behind_s"]), (False, "filled nothing", 0.057))
        w2 = dict(w, reply=dict(w["reply"], status="filled", filled=0.24))
        self.assertEqual((FL.finish(w2)["arrived_first"], FL.finish(w2)["arrived_first_by"]), (True, "filled"))
        # records written before the rule get it when read back
        old = {k: v for k, v in t.items() if k != "pm_feed_behind_s"}
        old.update(arrived_first=True, arrived_first_by="Polymarket clock", client_id="c1")
        with open(FL.timing_path(), "w") as f:
            f.write(json.dumps(old) + "\n")
        self.assertEqual((FL.timings()["c1"]["arrived_first"], FL.timings()["c1"]["pm_feed_behind_s"]), (False, 0.057))

    def test_timestamps(self):
        self.assertAlmostEqual(FL._ts("2026-12-25T04:10:00.123456789Z"), 1798171800.123456789, places=5)
        self.assertAlmostEqual(FL._ts("2026-12-24T23:10:00.5-05:00"), 1798171800.5, places=5)
        self.assertAlmostEqual(FL._ts(1798171800123), 1798171800.123, places=3)
        self.assertIsNone(FL._ts("soon"))
        self.assertEqual(FL._times({"createTime": "x", "format": "y", "updatedAt": 1, "ok": True}),
                         {"createTime": "x", "updatedAt": 1})


class Fakes:
    """Keys and signing stand-ins, so the timed broker can be built without ~/.prop-edge."""
    @staticmethod
    def patches():
        from bot.trade import auth
        return [mock.patch.object(auth, "load", return_value=mock.Mock(key_id="k")),
                mock.patch.object(auth, "private_key", return_value=object()),
                mock.patch.object(auth, "sign", return_value="sig")]


class OrderSentOnce(unittest.TestCase):
    def setUp(self):
        for p in Fakes.patches():
            p.start()
            self.addCleanup(p.stop)
        self.o = Order("polymarket_us", "m", "yes", 0.5, 0.3, "take", "cid", "l")

    def brk(self, fail):
        calls = []

        def transport(req):
            calls.append(req.get_method())
            if req.get_method() == "POST":
                raise fail
            return 200, b'{"order": {"state": "ORDER_STATE_FILLED", "cumQuantity": 0.3}}'

        return FL.broker(transport=transport), calls

    def test_timeout_server_error_and_lost_reply_are_not_resent(self):
        for fail in (TimeoutError("slow"),
                     urllib.error.HTTPError("u", 503, "busy", {}, None),
                     http.client.RemoteDisconnected("gone")):
            b, calls = self.brk(fail)
            res = b.place(self.o)
            self.assertEqual(calls, ["POST"], fail)
            self.assertEqual(res.status, "error", fail)
            self.assertIn("sent", res.raw)

    def test_status_lookup_is_retried_while_polymarket_has_not_stored_the_order(self):
        import io
        calls, gets = [], [urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b'{"code":5,"message":"Order not found"}')),
                           (200, b'{"order": {"state": "ORDER_STATE_EXPIRED", "cumQuantity": 0, "id": "x", '
                                 b'"createTime": "2026-12-25T04:40:39.082523098Z"}}')]

        def transport(req):
            calls.append(req.get_method())
            if req.get_method() == "POST":
                return 200, b'{"id": "x", "executions": [], "pending": false}'
            g = gets.pop(0)
            if isinstance(g, Exception):
                raise g
            return g

        with mock.patch.object(FL.time, "sleep"):
            res = FL.broker(transport=transport).place(self.o)
        self.assertEqual(calls, ["POST", "GET", "GET"])                 # the order once, the read twice
        self.assertEqual((res.status, res.filled), ("expired", 0))
        self.assertEqual(FL._times(res.raw["order"]), {"createTime": "2026-12-25T04:40:39.082523098Z"})

    def test_a_refusal_is_a_rejection(self):
        import io
        b, calls = self.brk(urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b"bad price")))
        res = b.place(self.o)
        self.assertEqual((res.status, calls), ("rejected", ["POST"]))
        self.assertIn("bad price", res.message)


class FakeConn:
    """Stands in for http.client.HTTPSConnection: scripted responses or errors (("late", exc) fails after writing)."""
    def __init__(self, script):
        self.script, self.requests = script, []

    def request(self, method, path, body=None, headers=None):
        self.requests.append((method, path, body, headers))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        self.next = step

    def getresponse(self):
        if isinstance(self.next, tuple) and self.next[0] == "late":
            raise self.next[1]
        status, body = self.next
        r = mock.Mock(status=status, reason="R", headers={})
        r.read.return_value = body
        return r

    def close(self):
        pass


class KeepAliveTest(unittest.TestCase):
    def req(self, method="POST"):
        return urllib.request.Request("https://api.polymarket.us/v1/orders?x=1", data=b"{}" if method == "POST" else None,
                                      method=method, headers={"Idempotency-Key": "k"})

    def test_reuses_one_connection_and_reopens_one_that_failed_before_writing(self):
        conns = [FakeConn([(200, b'{"id": "a"}'), BrokenPipeError("idle")]), FakeConn([(200, b'{"id": "b"}')])]
        t = FL.KeepAlive("api.polymarket.us", 5, connect=lambda: conns.pop(0))
        self.assertEqual(t(self.req()), (200, b'{"id": "a"}'))
        self.assertEqual(t(self.req()), (200, b'{"id": "b"}'))
        self.assertEqual(conns, [])

    def test_an_order_that_failed_after_writing_is_not_resent_but_a_read_is(self):
        made = []
        t = FL.KeepAlive("h", 5, connect=lambda: made.append(1) or FakeConn([("late", http.client.RemoteDisconnected("x"))]))
        with self.assertRaises(http.client.RemoteDisconnected):
            t(self.req("POST"))
        self.assertEqual(len(made), 1)
        conns = [FakeConn([("late", http.client.RemoteDisconnected("x"))]), FakeConn([(200, b"{}")])]
        t2 = FL.KeepAlive("h", 5, connect=lambda: conns.pop(0))
        self.assertEqual(t2(self.req("GET")), (200, b"{}"))

    def test_errors_look_like_urllib_and_timeouts_are_not_resent(self):
        t = FL.KeepAlive("h", 5, connect=lambda: FakeConn([(400, b"bad price")]))
        with self.assertRaises(urllib.error.HTTPError) as e:
            t(self.req())
        self.assertEqual((e.exception.code, e.exception.read()), (400, b"bad price"))
        made = []
        t2 = FL.KeepAlive("h", 5, connect=lambda: made.append(1) or FakeConn([TimeoutError("slow")]))
        with self.assertRaises(TimeoutError):
            t2(self.req())
        self.assertEqual(len(made), 1)


if __name__ == "__main__":
    unittest.main()
