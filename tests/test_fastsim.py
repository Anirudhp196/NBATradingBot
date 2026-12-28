"""Simulated real orders (bot/fastsim.py). No network, no keys."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import config as C, crossfast as F, fastlive, fastsim  # noqa: E402
from tests.test_crossfast import FakeFeed, FakeKalshi, FakeKFeed  # noqa: E402

CLOSE = 2_000_000_000.0


def snap(t, offers, k=(0.70, 0.71), coin="btc", tk="KXBTC15M-W", close=CLOSE):
    return {"coin": coin, "tk": tk, "slug": "s-" + coin, "close": close, "t": t,
            "k": {"bid": k[0], "ask": k[1]}, "pm": {"bids": [[0.60, 500]], "offers": offers}}


def row(coin="btc", tk="KXBTC15M-W", side="up", close=CLOSE):
    return {"coin": coin, "tk": tk, "slug": "s-" + coin, "close": close, "side": side, "t_signal": 1000.0, "k_mid": 0.705}


DEEP = [[0.61, 500], [0.62, 900]]


class SimTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.path, self.traces = os.path.join(d, "sim.json"), os.path.join(d, "sim_trace.jsonl")
        self.log = []
        self.sim = fastsim.Sim(path=self.path, traces=self.traces, out=self.log.append)

    def go(self, sim, r, ticks, t0=1000.0, side=None):
        """A gap at t0; then the books at each (seconds after, offers)."""
        at = lambda t, offers: snap(t, offers, coin=r["coin"], tk=r["tk"], close=r["close"])
        o = sim.prepare(r, at(t0, ticks[0][1]), t0, side=side)
        if o is None:
            return None
        sim.send(o, r, at(t0, ticks[0][1]))
        for ds, offers in ticks:
            sim.observe(at(t0 + ds, offers), t0 + ds)
        return sim.rows[-1]

    def test_the_real_tests_order_fills_when_the_shares_stay_to_the_decision_time(self):
        r = row()
        s = self.go(self.sim, r, [(0, DEEP), (0.05, DEEP), (0.1, DEEP), (0.15, DEEP), (0.2, DEEP)])
        p = fastlive.plan(snap(1000.0, DEEP), "up", dict(C.CROSS_PROBE, stake=0.20))
        self.assertEqual((s["limit"], s["count"]), (p["limit"], p["count"]))      # the same order as the real test
        self.assertEqual((s["state"], s["filled"], s["avg_price"]), ("filled", p["count"], 0.61))
        self.assertAlmostEqual(s["decided_s"], 0.2, places=3)
        self.assertEqual(s["fee"], fastlive.cents_up(s["filled"] * 0.0695 * 0.61 * 0.39))
        self.assertAlmostEqual(s["big"]["shares"], 10 / (0.61 + 0.0695 * 0.61 * 0.39), places=2)
        self.assertEqual(self.sim.poll(), [(s["id"], {"state": "filled", "filled": s["filled"], "avg_price": 0.61})])
        self.assertEqual(r["sim"]["client_id"], s["id"])
        # one filled order a window across coins: another coin's gap in the same window does not try
        self.assertIsNone(self.sim.prepare(row("eth", "KXETH15M-W"), snap(1010.0, DEEP, coin="eth", tk="KXETH15M-W"), 1010.0))
        self.assertEqual(fastsim.load(self.path)[0]["state"], "filled")

    def test_no_fill_when_the_shares_go_before_the_decision_time_and_the_window_tries_again(self):
        r = row()
        s = self.go(self.sim, r, [(0, DEEP), (0.05, DEEP), (0.1, [[0.65, 500]])])
        self.assertEqual((s["state"], s["filled"], s["gone_s"]), ("not filled", 0.0, 0.1))
        self.assertIsNone(self.sim.prepare(r, snap(1001.0, DEEP), 1001.0, side="up"))     # 2 s per coin
        s2 = self.go(self.sim, r, [(0, DEEP), (0.2, DEEP)], t0=1002.5, side="up")
        self.assertEqual(s2["state"], "filled")                                          # a later gap: filled
        self.assertEqual(len(self.sim.rows), 2)
        self.assertIn("not filled (no shares at our limit 0.10 s after the gap)", self.log[0])

    def test_settles_from_the_windows_paper_trade_and_summarises(self):
        r = row()
        s = self.go(self.sim, r, [(0, DEEP), (0.2, DEEP)])
        self.go(self.sim, row("eth", "KXETH15M-X", close=CLOSE + 900), [(0, DEEP), (0.1, [])])   # next window: not filled
        self.assertFalse(self.sim.settle([dict(r, status="open")]))
        self.assertTrue(self.sim.settle([dict(r, status="won")]))
        s = fastsim.load(self.path)[0]
        cost = round(s["filled"] * 0.61 + s["fee"], 4)
        self.assertEqual((s["won"], s["payout"], s["cost"], s["pnl"]), (True, s["filled"], cost, round(s["filled"] - cost, 4)))
        self.assertGreater(s["big"]["pnl"], 0)
        a = fastsim.summary(fastsim.load(self.path))["all"]
        self.assertEqual((a["tries"], a["filled"], a["settled"], a["won"]), (2, 1, 1, 1))
        self.assertAlmostEqual(a["worth_roi"], (s["filled"] * 0.705 - cost) / cost, places=3)
        self.assertIn("simulated orders since", fastsim.report(fastsim.summary(fastsim.load(self.path))))

    def test_a_win_for_the_other_side_is_a_loss(self):
        r = row()
        self.go(self.sim, r, [(0, DEEP), (0.2, DEEP)])
        self.sim.settle([dict(r, side="down", status="won")])
        s = fastsim.load(self.path)[0]
        self.assertEqual((s["won"], s["payout"]), (False, 0.0))
        self.assertEqual(s["pnl"], -s["cost"])

    def test_trace_saved_after_the_watch_and_a_restart_drops_an_unjudged_try(self):
        r = row()
        self.go(self.sim, r, [(0, DEEP), (0.2, DEEP), (1.1, [[0.70, 5]])])
        with open(self.traces) as f:
            self.assertIn('"trace":[[0.0,0.61,', f.read())
        r2 = row("sol", "KXSOL15M-Y", close=CLOSE + 900)
        o = self.sim.prepare(r2, snap(2000.0, DEEP, coin="sol", tk="KXSOL15M-Y", close=CLOSE + 900), 2000.0)
        self.sim.send(o, r2, snap(2000.0, DEEP, coin="sol", tk="KXSOL15M-Y", close=CLOSE + 900))
        again = fastsim.Sim(path=self.path, traces=self.traces, out=lambda s: None)
        self.assertEqual([x["state"] for x in again.rows], ["filled", "no data"])

    def test_never_builds_a_broker_or_touches_the_network(self):
        boom = mock.Mock(side_effect=AssertionError("network"))
        with mock.patch.object(fastlive, "broker", boom), mock.patch.object(fastlive, "connect", boom), \
                mock.patch("urllib.request.urlopen", boom), mock.patch("http.client.HTTPSConnection", boom):
            r = row()
            self.go(self.sim, r, [(0, DEEP), (0.2, DEEP)])
            self.sim.poll()
            self.sim.settle([dict(r, status="won")])
        self.assertFalse(boom.called)
        self.assertFalse(hasattr(self.sim, "brk"))


class SimLoopTest(unittest.TestCase):
    def test_the_recorder_runs_the_simulated_order_at_its_signal(self):
        d = tempfile.mkdtemp()
        sim = fastsim.Sim(path=os.path.join(d, "sim.json"), traces=os.path.join(d, "t.jsonl"), out=lambda s: None)
        close = time.time() + 600
        with mock.patch.multiple(F, DIR=d, PATH=os.path.join(d, "follow.json"), STOP=os.path.join(d, "STOP"),
                                 PIDFILE=os.path.join(d, "PID"), EPISODES=os.path.join(d, "episodes.jsonl")), \
                mock.patch.dict(F.CFG, {"coins": {"btc": F.CFG["coins"]["btc"]}}), \
                mock.patch.dict(C.CROSS_SIM, {"watch_s": 0.4}):
            F.run(max_seconds=0.8, out=lambda s: None, kal=FakeKalshi(close), feed=FakeFeed(), kfeed=FakeKFeed(), live=sim)
            rows = F.load(os.path.join(d, "follow.json"))
        s = fastsim.load(os.path.join(d, "sim.json"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(s), 1)                                   # one filled try: the window is then taken
        self.assertEqual((s[0]["state"], s[0]["side"], s[0]["avg_price"]), ("filled", "up", 0.61))
        self.assertEqual(rows[0]["sim"]["state"], "filled")          # the result reached the paper trade
        self.assertNotIn("live", rows[0])
        self.assertTrue(os.path.exists(os.path.join(d, "t.jsonl")))
        self.assertTrue(sim.halt)


if __name__ == "__main__":
    unittest.main()
