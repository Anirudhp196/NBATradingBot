"""Three-venue recorder (bot/crossgem.py): Gemini's public feed, quotes, the arbitrage walk and the loop with fake
feeds. No network, no keys, no orders."""
import collections
import datetime as dt
import json
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import crossfast as F, crossgem as G  # noqa: E402
from tests.test_crossfast import FakeKalshi, FakeWS, book  # noqa: E402


class QuoteArbTest(unittest.TestCase):
    def test_quote(self):
        q = G.quote(book(0.60, 0.62))
        self.assertEqual((q["bid"], q["ask"], q["mid"], q["spread"], q["ask_sz"]), (0.60, 0.62, 0.61, 0.02, 500))
        q = G.quote({"bids": [], "offers": [[0.30, 4.0]]})
        self.assertEqual((q["bid"], q["mid"], q["spread"], q["ask"]), (None, None, None, 0.30))

    def test_arb_walks_both_books_while_a_pair_costs_under_a_dollar(self):
        up = {"bids": [], "offers": [[0.40, 10], [0.42, 20]]}          # Up on Kalshi
        down = {"bids": [[0.58, 5], [0.50, 100]], "offers": []}        # Down on Gemini = 1 - its YES bids: 42c, 50c
        top_edge, top_sz, shares, dollars = G.arb(up, "k", down, "g")
        e = lambda u, d: 1 - (u + 0.07 * u * (1 - u) + d + 0.07 * d * (1 - d))
        self.assertAlmostEqual(top_edge, round(e(0.40, 0.42), 4))
        self.assertEqual((top_sz, shares), (5, 30))                     # 5 at 40+42, 5 at 40+50, 20 at 42+50
        self.assertAlmostEqual(dollars, 5 * e(0.40, 0.42) + 5 * e(0.40, 0.50) + 20 * e(0.42, 0.50), places=4)

    def test_no_arb_when_the_pair_costs_a_dollar_or_more(self):
        top_edge, _, shares, dollars = G.arb(book(0.60, 0.61), "p", book(0.60, 0.61), "k")
        self.assertLess(top_edge, 0)
        self.assertEqual((shares, dollars), (0, 0))
        self.assertIsNone(G.arb({"bids": [], "offers": []}, "p", book(0.6, 0.61), "k"))

    def test_iso_with_nanoseconds(self):
        t = dt.datetime(2026, 12, 25, 21, 0, 1, tzinfo=dt.timezone.utc).timestamp()
        self.assertAlmostEqual(G._iso("2026-12-25T21:00:01.123456789Z"), t + 0.123456789, places=6)
        self.assertIsNone(G._iso(None))
        self.assertIsNone(G._iso("not a time"))


class GeminiFeedTest(unittest.TestCase):
    def setUp(self):
        self.msgs = []
        self.f = G.GeminiFeed(out=self.msgs.append, connect=lambda: None)
        self.f.connected, self.t = True, 1000.0

    def tick(self, b, B, a, A, dt=0.0, e=None):
        self.f.handle(json.dumps({"u": 1, "E": int(((e if e is not None else self.t + dt) - 0.01) * 1e9),
                                  "s": "gemi-btc15m-up", "b": b, "B": B, "a": a, "A": A}), now=self.t + dt)

    def depth(self, bids, asks, dt=0.0):
        self.f.handle(json.dumps({"lastUpdateId": 1, "symbol": "gemi-btc15m-up", "bids": bids, "asks": asks}),
                      now=self.t + dt)

    def test_book_is_the_ticker_top_over_the_depth_levels(self):
        self.depth([["0.69", "10"], ["0.68", "5"], ["0.60", "1"]], [["0.72", "3"], ["0.75", "8"]])
        self.tick("0.70", "2", "0.72", "3", dt=0.05)
        t, b = self.f.book("GEMI-BTC15M-UP", now=self.t + 0.1)
        self.assertEqual(t, self.t + 0.05)
        self.assertEqual(b["bids"], [[0.70, 2.0], [0.69, 10.0], [0.68, 5.0]])
        self.assertEqual(b["offers"], [[0.72, 3.0], [0.75, 8.0]])
        self.assertEqual(list(self.f.lags), [])                     # the first top has no earlier one to change from
        self.tick("0.70", "2", "0.71", "4", dt=0.2)
        self.assertEqual(list(self.f.lags), [0.01])
        self.tick("0.70", "2", "0.71", "4", dt=0.3)                 # unchanged: neither its time nor a lag
        self.assertEqual(self.f.book("gemi-btc15m-up", now=self.t + 0.3)[0], self.t + 0.2)

    def test_empty_side_and_stale_or_silent_books(self):
        self.depth([["0.69", "10"]], [])
        self.tick("0.69", "10", "", "", dt=0.0)
        _, b = self.f.book("GEMI-BTC15M-UP", now=self.t)
        self.assertEqual((b["bids"], b["offers"]), ([[0.69, 10.0]], []))
        self.assertIsNone(self.f.book("GEMI-BTC15M-UP", now=self.t + 2.5))     # depth older than 2 s
        self.f.last_msg = self.t - 10
        self.assertIsNone(self.f.book("GEMI-BTC15M-UP", now=self.t))           # feed silent for 10 s
        self.f.last_msg, self.f.connected = self.t, False
        self.assertIsNone(self.f.book("GEMI-BTC15M-UP", now=self.t))
        self.f.handle(json.dumps({"id": 3, "status": 400, "error": "bad"}), now=self.t)
        self.assertTrue(any("gemini feed" in m for m in self.msgs))

    def test_subscribes_market_data_streams_only_and_drops_old_ones(self):
        ws = FakeWS()
        self.f.watch(["gemi-btc15m-up"])
        self.f._sync(ws)
        self.f._sync(ws)                                             # nothing new: nothing sent
        self.f.watch(["GEMI-ETH15M-UP"])
        self.depth([["0.5", "1"]], [["0.6", "1"]])
        self.f._sync(ws)
        self.assertEqual([m["method"] for m in ws.sent], ["SUBSCRIBE", "UNSUBSCRIBE", "SUBSCRIBE"])
        self.assertEqual(ws.sent[0]["params"], ["GEMI-BTC15M-UP@bookTicker", "GEMI-BTC15M-UP@depth10@100ms"])
        self.assertEqual(ws.sent[2]["params"], ["GEMI-ETH15M-UP@bookTicker", "GEMI-ETH15M-UP@depth10@100ms"])
        self.assertNotIn("GEMI-BTC15M-UP", self.f.depth)
        for m in ws.sent:
            self.assertTrue(all(re.fullmatch(r"GEMI-\w+-UP@(bookTicker|depth10@100ms)", p) for p in m["params"]))

    def test_module_cannot_send_orders(self):
        with open(G.__file__) as fh:
            src = fh.read()
        self.assertFalse(re.search(r"import .*(fastlive|crosslive|fastsim|trade)|from \.trade", src))
        self.assertNotIn("POST", src)


class PFeed:
    connected = True

    def __init__(self, bid=0.60, ask=0.61):
        self.watched, self.bid, self.ask = set(), bid, ask
        self.ts, self.lags = {}, collections.deque([0.01])

    @property
    def last_msg(self):
        return time.time()

    def is_alive(self):
        return True

    def watch(self, names):
        self.watched = set(names)

    def book(self, name, now=None):
        return (time.time() - 0.2, book(self.bid, self.ask)) if name in self.watched else None


class KFeed(PFeed):
    """Kalshi at 70/71 until close_after seconds from its first read, then at 60/61 like Polymarket."""
    def __init__(self, close_after=None):
        super().__init__(0.70, 0.71)
        self.close_after, self.first = close_after, None

    def levels(self, tk, n=3, now=None):
        if tk not in self.watched:
            return None
        t = time.time()
        self.first = self.first or t
        hi = self.close_after is None or t - self.first < self.close_after
        return t - 0.01, book(0.70, 0.71) if hi else book(0.60, 0.61)


class LoopTest(unittest.TestCase):
    def test_gaps_and_arbitrage_between_each_pair_of_venues(self):
        d = tempfile.mkdtemp()
        close = time.time() + 600
        files = {n: os.path.join(d, f) for n, f in (("STOP", "STOP"), ("PIDFILE", "PID"), ("GAPS", "gaps.jsonl"),
                                                     ("ARBS", "arbs.jsonl"), ("WINDOWS", "windows.json"))}
        gem = {"sym": "GEMI-BTC15M-W-UP", "strike": 1.5, "source": "lukka"}
        with mock.patch.multiple(G, DIR=d, **files), mock.patch.object(G, "gem_event", return_value=gem), \
                mock.patch.dict(F.CFG, {"coins": {"btc": F.CFG["coins"]["btc"]}}), \
                mock.patch.dict(G.C.CROSS_GEM, {"delays_s": (0, 0.1, 0.25)}):
            G.run(max_seconds=1.2, out=lambda s: None, kal=FakeKalshi(close), feed=PFeed(),
                  kfeed=KFeed(close_after=0.5), gfeed=PFeed(0.70, 0.71))
        self.assertFalse(os.path.exists(files["PIDFILE"]))
        def rd(p):
            if not os.path.exists(p):
                return []
            with open(p) as fh:
                return [json.loads(x) for x in fh]
        gaps, arbs = rd(files["GAPS"]), rd(files["ARBS"])
        snaps = sum((rd(os.path.join(d, n)) for n in os.listdir(d) if n.startswith("snapshots_")), [])
        with open(files["WINDOWS"]) as fh:
            w = json.load(fh)["KXBTC15M-W"]
        self.assertEqual((w["gsym"], w["g_strike"], w["k_strike"]), ("GEMI-BTC15M-W-UP", 1.5, 1.0))

        self.assertTrue(snaps and all(s["cur"] == "kpg" for s in snaps))
        self.assertEqual(snaps[0]["g"]["offers"][0], [0.71, 500])
        by = {g["pair"]: g for g in gaps}
        self.assertEqual(set(by), {"kp", "kg", "gp"})
        kp = by["kp"]                                                   # Kalshi came down to Polymarket at 0.5 s
        self.assertEqual((kp["why"], kp["high"], kp["closed_by"]), ("gap", "k", "k"))
        self.assertAlmostEqual(kp["dur"], 0.5, delta=0.12)
        self.assertEqual(set(kp["caps"]), {"0", "0.1", "0.25"})
        self.assertEqual(kp["caps"]["0"]["p"], {"mid": 0.605, "up": 0.61, "up_sz": 500, "down": 0.4, "down_sz": 500})
        self.assertEqual((by["kg"]["high"], by["kg"]["a0"], by["kg"]["b0"]), ("g", 0.605, 0.705))  # opened at 0.5 s
        self.assertEqual(by["gp"]["why"], "stop")                       # Gemini stayed 10 points above Polymarket

        ab = {a["up_on"] + a["down_on"]: a for a in arbs}
        self.assertEqual(set(ab), {"pk", "pg", "kg"})                   # Up where it is cheap, Down where Up is dear
        pk = ab["pk"]
        self.assertEqual((pk["why"], pk["up"], pk["down"]), ("closed", 0.61, 0.3))
        self.assertAlmostEqual(pk["edge0"], round(1 - (0.61 + 0.0695 * 0.61 * 0.39 + 0.30 + 0.07 * 0.3 * 0.7), 4))
        self.assertEqual((pk["top_sz0"], pk["shares0"]), (500, 1400))  # the second levels (62c + 31c) still under $1
        self.assertEqual(ab["pg"]["why"], "stop")
        self.assertTrue(all(a["dur"] > 0 for a in arbs))


    def test_a_late_kalshi_feed_is_not_current(self):
        d = tempfile.mkdtemp()
        files = {n: os.path.join(d, f) for n, f in (("STOP", "STOP"), ("PIDFILE", "PID"), ("GAPS", "gaps.jsonl"),
                                                     ("ARBS", "arbs.jsonl"), ("WINDOWS", "windows.json"))}
        gem = {"sym": "GEMI-BTC15M-W-UP", "strike": 1.5, "source": "lukka"}
        k = KFeed()
        k.delay = lambda tk, now=None: 1.5                       # 1.5 s behind Kalshi's ts_ms (2026-12-28)
        with mock.patch.multiple(G, DIR=d, **files), mock.patch.object(G, "gem_event", return_value=gem), \
                mock.patch.dict(F.CFG, {"coins": {"btc": F.CFG["coins"]["btc"]}}), \
                mock.patch.dict(G.C.CROSS_GEM, {"delays_s": (0, 0.1, 0.25)}):
            G.run(max_seconds=0.8, out=lambda s: None, kal=FakeKalshi(close=time.time() + 600), feed=PFeed(),
                  kfeed=k, gfeed=PFeed(0.70, 0.71))
        rd = lambda p: [json.loads(x) for x in open(p)] if os.path.exists(p) else []
        snaps = sum((rd(os.path.join(d, n)) for n in os.listdir(d) if n.startswith("snapshots_")), [])
        self.assertTrue(snaps and all(s["cur"] == "pg" and s["k_lag"] == 1.5 for s in snaps))
        self.assertTrue(all("k" not in g["pair"] for g in rd(files["GAPS"])))
        self.assertTrue(all("k" not in a["up_on"] + a["down_on"] for a in rd(files["ARBS"])))


class ReportTest(unittest.TestCase):
    def test_gap_whose_venue_has_no_mid_is_skipped(self):
        # a Gemini book with one side empty has no mid; the report crashed on it (2026-12-25 20:30 ET)
        from bot import gemreport
        with tempfile.TemporaryDirectory() as d:
            gaps = os.path.join(d, "gaps.jsonl")
            cap = {"k": {"mid": 0.70, "up": 0.71, "up_sz": 50, "down": 0.31, "down_sz": 50},
                   "g": {"mid": None, "up": 0.66, "up_sz": 3, "down": None, "down_sz": None}}
            good = {"k": {"mid": 0.70, "up": 0.71, "up_sz": 50, "down": 0.31, "down_sz": 50},
                    "g": {"mid": 0.64, "up": 0.66, "up_sz": 3, "down": 0.38, "down_sz": 2}}
            with open(gaps, "w") as f:
                for c in (cap, good):
                    f.write(json.dumps({"pair": "kg", "dur": 0.1, "closed_by": "g", "caps": {"0": c, "0.1": c, "5": c}}) + "\n")
            with mock.patch.object(G, "DIR", d), mock.patch.object(G, "GAPS", gaps), \
                    mock.patch.object(G, "ARBS", os.path.join(d, "arbs.jsonl")), \
                    mock.patch.object(G, "load_windows", lambda *a, **k: {}), \
                    mock.patch.object(gemreport, "results", lambda *a, **k: {}):
                r = gemreport.build()
        self.assertEqual(r["gaps"]["kg"]["n"], 2)
        self.assertEqual(r["follow"]["g after k"]["0"]["n"], 1)        # only the gap with both mids


if __name__ == "__main__":
    unittest.main()
