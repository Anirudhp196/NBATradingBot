"""Crypto paper test (bot/crossfollow.py): book reading, the rule, delayed fills, scoring. No network."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import config as C, crossfollow as X  # noqa: E402

T0 = 1_800_000_000.0


def snap(t, kb, ka, pb, po, tk="W1", close=T0 + 600, depth=500):
    return {"t": t, "tk": tk, "slug": "s", "close": close, "strike": 1.0,
            "k": {"bid": kb, "bid_sz": 1000, "ask": ka, "ask_sz": 1000},
            "pm": {"bids": [[pb, depth], [pb - 0.01, 900]], "offers": [[po, depth], [po + 0.01, 900]]}}


class Books(unittest.TestCase):
    def test_kalshi_best_is_the_highest_level(self):
        book = {"yes_dollars": [["0.6600", "10"], ["0.7400", "5"]], "no_dollars": [["0.2000", "3"], ["0.2500", "7"]]}
        self.assertEqual(X.kalshi_top(book), {"bid": 0.74, "bid_sz": 5.0, "ask": 0.75, "ask_sz": 7.0})
        self.assertIsNone(X.kalshi_top({"yes_dollars": [], "no_dollars": [["0.2", "1"]]}))

    def test_polymarket_sides(self):
        pm = X.pm_top({"bids": [{"px": {"value": "0.40"}, "qty": "5"}, {"px": {"value": "0.42"}, "qty": "9"}],
                       "offers": [{"px": {"value": "0.45"}, "qty": "4"}, {"px": {"value": "0.44"}, "qty": "6"}]})
        self.assertEqual(X.side_levels(pm, "up")[0], (0.44, 6.0))
        self.assertEqual(X.side_levels(pm, "down")[0], (0.58, 9.0))          # Down = 1 - best Up bid

    def test_fill_walks_the_book_with_fee(self):
        f = X.fill([(0.50, 4), (0.60, 100)], 10.0, 0.11)
        unit1, unit2 = 0.50 + 0.11 * 0.25, 0.60 + 0.11 * 0.24
        self.assertAlmostEqual(f["shares"], 4 + (10 - 4 * unit1) / unit2, places=3)
        self.assertTrue(f["full"])
        self.assertFalse(X.fill([(0.5, 1)], 10.0, 0.11)["full"])


class Rule(unittest.TestCase):
    def test_gap_side_time_spread_and_depth(self):
        self.assertEqual(X.signal(snap(T0, 0.70, 0.71, 0.63, 0.64)), "up")      # Kalshi 70.5 vs PM 63.5
        self.assertEqual(X.signal(snap(T0, 0.30, 0.31, 0.37, 0.38)), "down")
        self.assertIsNone(X.signal(snap(T0, 0.70, 0.71, 0.67, 0.68)))          # 3 points: too small
        self.assertIsNone(X.signal(snap(T0 + 560, 0.70, 0.71, 0.63, 0.64)))    # 40 s left
        self.assertIsNone(X.signal(snap(T0, 0.70, 0.71, 0.60, 0.66)))          # Polymarket spread 6c
        self.assertIsNone(X.signal(snap(T0, 0.70, 0.71, 0.63, 0.64, depth=10)))


class Trades(unittest.TestCase):
    def test_delayed_fills_then_score(self):
        s0 = snap(T0, 0.70, 0.71, 0.63, 0.64)
        r = X.open_trade(s0, "up")
        X.add_fills(r, s0)
        self.assertEqual(list(r["fills"]), ["0"])
        X.add_fills(r, snap(T0 + 10, 0.70, 0.71, 0.68, 0.69))                 # Polymarket caught up
        self.assertAlmostEqual(r["fills"]["10"]["price"], 0.69)
        self.assertAlmostEqual(r["gap_after"]["10"], 0.02)
        X.add_fills(r, snap(T0 + 200, 0.70, 0.71, 0.68, 0.69))                # 30 and 60 s: no snapshot near
        self.assertIsNone(r["fills"]["30"])
        self.assertIsNone(r["fills"]["60"])
        X.score(r, up_won=True)
        f = r["fills"]["0"]
        self.assertAlmostEqual(r["pnl"]["0"]["app"], f["shares"] - f["shares"] * (f["price"] + 0.11 * f["price"] * (1 - f["price"])), places=3)
        self.assertGreater(r["pnl"]["0"]["app"], r["pnl"]["10"]["app"])         # the later fill paid more
        self.assertGreater(r["pnl"]["0"]["api"], r["pnl"]["0"]["app"])          # API fee is lower

    def test_settle_waits_for_close_and_summarises(self):
        path = os.path.join(tempfile.mkdtemp(), "f.json")
        s0 = snap(T0, 0.30, 0.31, 0.37, 0.38)
        r = X.open_trade(s0, "down")
        X.add_fills(r, s0)
        X.save([r], path)
        self.assertEqual(X.settle(path, fetch=lambda t: {"W1": "no"}, now=T0 + 650)[0]["status"], "open")   # 50 s after close
        rows = X.settle(path, fetch=lambda t: {"W1": "no"}, now=T0 + 800)
        self.assertEqual(rows[0]["status"], "won")
        s = X.summary(rows)
        self.assertEqual((s["signals"], s["settled"], s["by_delay"]["0"]["n"], s["by_delay"]["0"]["won"]), (1, 1, 1, 1))
        self.assertGreater(s["by_delay"]["0"]["app"]["pnl"], 0)
        self.assertEqual(C.CROSS["delays_s"][0], 0)
        self.assertEqual(s["by_coin"]["btc"]["settled"], 1)                    # a row without "coin" is BTC
        self.assertEqual(s["by_coin"]["eth"]["signals"], 0)
        f, cost = rows[0]["fills"]["0"], rows[0]["pnl"]["0"]["app_cost"]       # Kalshi gave Down 1 - 0.305
        self.assertAlmostEqual(s["by_delay"]["0"]["app"]["exp_roi"], (f["shares"] * (1 - rows[0]["k_mid"]) - cost) / cost, places=3)
        self.assertNotIn("exp_roi", s["by_delay"]["10"]["app"])

    def test_five_second_fill_needs_a_close_snapshot(self):
        s0 = snap(T0, 0.70, 0.71, 0.63, 0.64)
        late = X.open_trade(s0, "up")
        X.add_fills(late, snap(T0 + 10, 0.70, 0.71, 0.68, 0.69))              # next read 10 s on: not a 5 s fill
        self.assertIsNone(late["fills"]["5"])
        self.assertAlmostEqual(late["fills"]["10"]["price"], 0.69)
        ok = X.open_trade(s0, "up")
        X.add_fills(ok, snap(T0 + 5.2, 0.70, 0.71, 0.66, 0.67))
        self.assertAlmostEqual(ok["fills"]["5"]["price"], 0.67)
        self.assertNotIn("10", ok["fills"])

    def test_loop_pid_ignores_missing_dead_and_other_processes(self):
        old = X.DIR
        try:
            X.DIR = tempfile.mkdtemp()
            self.assertIsNone(X.loop_pid())                                     # no PID file
            with open(os.path.join(X.DIR, "PID"), "w") as f:
                f.write(str(os.getpid()))                                         # alive, but not a recorder
            self.assertIsNone(X.loop_pid())
            with open(os.path.join(X.DIR, "PID"), "w") as f:
                f.write("999999")                                                 # no such process
            self.assertIsNone(X.loop_pid())
        finally:
            X.DIR = old

    def test_coin_from_ticker(self):
        self.assertEqual(X.coin_of({"tk": "KXETH15M-26DEC241330-30"}), "eth")
        self.assertEqual(X.coin_of({"tk": "KXBTC15M-26DEC241330-30"}), "btc")
        self.assertEqual(X.coin_of({"tk": "KXXRP15M-1", "coin": "xrp"}), "xrp")
        self.assertEqual(X.open_trade(dict(snap(T0, 0.70, 0.71, 0.63, 0.64), coin="sol"), "up")["coin"], "sol")
        for coin, (series, slug) in C.CROSS["coins"].items():
            self.assertTrue(series.endswith("15M") and "{start}" in slug and coin in slug, coin)


if __name__ == "__main__":
    unittest.main()
