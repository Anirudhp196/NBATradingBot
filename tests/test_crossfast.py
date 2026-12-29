"""Fast recorder (bot/crossfast.py) and the WebSocket client (bot/ws.py). No network, no keys."""
import base64
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import crossfast as F, crossfollow as X  # noqa: E402
from bot.trade.auth import Creds  # noqa: E402
from bot.ws import WebSocket  # noqa: E402

try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
except ImportError:                                   # signing tests need it, like test_venues.py
    ed25519 = None


def book(bid, offer, size=500):
    return {"bids": [[bid, size], [round(bid - 0.01, 2), 900]], "offers": [[offer, size], [round(offer + 0.01, 2), 900]]}


@unittest.skipIf(ed25519 is None, "needs cryptography")
class ReadOnlyKalshiTest(unittest.TestCase):
    def setUp(self):
        self.key = ed25519.Ed25519PrivateKey.generate()
        self.sent = []
        self.k = F.ReadOnlyKalshi(Creds("kalshi", "prod", "kid"), key=self.key,
                                  transport=lambda req: self.sent.append(req) or {"ok": 1})

    def test_refuses_anything_but_market_data(self):
        for path in ("/portfolio/balance", "/portfolio/events/orders", "/marketsX", "/api_keys"):
            with self.assertRaises(ValueError):
                self.k.get(path)
        self.assertEqual(self.sent, [])

    def test_signed_get_excludes_the_query_from_the_signature(self):
        self.k.get("/markets", {"series_ticker": "KXBTC15M"})
        req = self.sent[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertTrue(req.full_url.endswith("/trade-api/v2/markets?series_ticker=KXBTC15M"))
        h = {k.lower(): v for k, v in req.header_items()}
        msg = (h["kalshi-access-timestamp"] + "GET" + "/trade-api/v2/markets").encode()
        self.key.public_key().verify(base64.b64decode(h["kalshi-access-signature"]), msg)   # raises if wrong
        self.assertEqual(h["kalshi-access-key"], "kid")


class FakeWS:
    def __init__(self):
        self.sent = []

    def send(self, text):
        self.sent.append(json.loads(text))


class FeedTest(unittest.TestCase):
    def setUp(self):
        self.msgs = []
        self.f = F.PolymarketFeed(out=self.msgs.append, connect=lambda: None)
        self.f.connected, self.f.last_msg = True, time.time()

    def test_book_message_is_kept_as_top_of_book(self):
        m = {"requestId": "md-1", "marketData": {"marketSlug": "s1",
             "bids": [{"px": {"value": "0.40"}, "qty": "10"}, {"px": {"value": "0.41"}, "qty": "5"}],
             "offers": [{"px": {"value": "0.43"}, "qty": "7"}]}}
        self.f.handle(json.dumps(m), now=100.0)
        t, top = self.f.books["s1"]
        self.assertEqual(t, 100.0)
        self.assertEqual(top["bids"][0], (0.41, 5.0))                # highest bid first
        self.assertEqual(top["offers"][0], (0.43, 7.0))
        self.f.handle(json.dumps({"requestId": "x", "error": "bad slug"}))
        self.assertTrue(any("error" in m for m in self.msgs))

    def test_no_book_when_disconnected_or_silent(self):
        self.f.books["s1"] = (time.time(), book(0.4, 0.41))
        self.assertIsNotNone(self.f.book("s1"))
        self.assertIsNone(self.f.book("s1", now=self.f.last_msg + 16))
        self.f.connected = False
        self.assertIsNone(self.f.book("s1"))

    def test_subscribes_resubscribes_unlisted_and_drops_old(self):
        ws = FakeWS()
        self.f.watch(["a"])
        self.f._sync(ws, now=0)
        self.assertEqual(ws.sent[-1]["subscribe"]["marketSlugs"], ["a"])
        self.f._sync(ws, now=5)
        self.assertEqual(len(ws.sent), 1)                            # not yet: within pm_resubscribe_s
        self.f._sync(ws, now=11)                                     # still no book for "a": ask again
        self.assertEqual([list(m) for m in ws.sent[1:]], [["unsubscribe"], ["subscribe"]])
        self.f.books["a"] = (11, book(0.4, 0.41))
        self.f._sync(ws, now=30)
        self.assertEqual(len(ws.sent), 3)                            # has a book: leave it
        self.f.watch(["b"])
        self.f._sync(ws, now=31)
        kinds = [list(m)[0] for m in ws.sent[3:]]
        self.assertEqual(kinds, ["unsubscribe", "subscribe"])
        self.assertNotIn("a", self.f.books)


class WebSocketFramesTest(unittest.TestCase):
    def test_text_ping_and_fragments(self):
        a, b = socket.socketpair()
        ws = WebSocket.__new__(WebSocket)
        ws.sock, ws.buf = a, bytearray()
        frame = lambda op, data, fin=True: bytes([(0x80 if fin else 0) | op, len(data)]) + data   # server frames: unmasked
        b.sendall(frame(0x1, b"hello") + frame(0x9, b"p") + frame(0x1, b"wor", fin=False) + frame(0x0, b"ld"))
        self.assertEqual(ws.recv(), "hello")
        self.assertEqual(ws.recv(), "world")
        b.settimeout(1)
        pong = b.recv(64)                                            # the ping was answered, masked
        self.assertEqual(pong[0], 0x8A)
        self.assertTrue(pong[1] & 0x80)
        mask, body = pong[2:6], pong[6:]
        self.assertEqual(bytes(x ^ mask[i % 4] for i, x in enumerate(body)), b"p")
        ws.send("hi")
        got = b.recv(64)
        self.assertEqual(got[0], 0x81)
        mask = got[2:6]
        self.assertEqual(bytes(x ^ mask[i % 4] for i, x in enumerate(got[6:])), b"hi")
        b.sendall(bytes([0x88, 2]) + struct.pack(">H", 1000))
        with self.assertRaises(Exception):
            ws.recv()
        a.close(), b.close()


def snap(t, kb, ka, pb, po, tk="KXBTC15M-W", close=9_600.0):
    return {"t": t, "coin": "btc", "tk": tk, "slug": "s", "close": close, "strike": 1.0,
            "k": {"bid": kb, "bid_sz": 1000, "ask": ka, "ask_sz": 1000}, "pm": book(pb, po)}


class KalshiFeedTest(unittest.TestCase):
    def setUp(self):
        self.msgs = []
        self.f = F.KalshiFeed(out=self.msgs.append, connect=lambda: None)
        self.f.connected, self.t = True, time.time()
        self.f.watch(["T1"])

    def feed(self, d, dt=0.0):
        self.f.handle(json.dumps(d), now=self.t + dt)

    def subscribed_with_book(self):
        self.feed({"type": "subscribed", "id": 1, "msg": {"channel": "orderbook_delta", "sid": 7}})
        self.feed({"type": "orderbook_snapshot", "sid": 7, "seq": 1, "msg": {"market_ticker": "T1",
                   "yes_dollars_fp": [["0.6900", "100.00"], ["0.7000", "50.00"]], "no_dollars_fp": [["0.2800", "40.00"]]}})

    def delta(self, seq, price, size, side, dt):
        self.feed({"type": "orderbook_delta", "sid": 7, "seq": seq, "msg": {"market_ticker": "T1", "price_dollars": price,
                   "delta_fp": size, "side": side, "ts_ms": 0}}, dt)

    def test_book_from_snapshot_and_deltas(self):
        self.subscribed_with_book()
        t, top = self.f.top("T1")
        self.assertEqual((t, top["bid"], top["bid_sz"], top["ask"], top["ask_sz"]), (self.t, 0.70, 50.0, 0.72, 40.0))
        self.delta(2, "0.7000", "-50.00", "yes", 1.0)                 # the best YES bid leaves
        self.delta(3, "0.2950", "10.00", "no", 2.0)                   # a sub-penny NO bid: YES ask 70.5
        t, top = self.f.top("T1")
        self.assertEqual((t, top["bid"], top["ask"], top["ask_sz"]), (self.t + 2.0, 0.69, 0.705, 10.0))
        self.delta(4, "0.2950", "-10.00", "no", 3.0)
        self.delta(5, "0.2800", "-40.00", "no", 4.0)                  # no NO bids left: no YES ask
        self.assertEqual(self.f.top("T1"), (self.t + 4.0, None))
        with self.assertRaises(ConnectionError):                      # a skipped message is a missed change
            self.delta(7, "0.6900", "-1.00", "yes", 5.0)

    def test_settled_market_and_silence(self):
        self.subscribed_with_book()
        self.assertIsNotNone(self.f.top("T1"))
        self.assertIsNone(self.f.top("T1", now=self.t + 16))         # nothing for 15 s: a dead link
        self.feed({"type": "orderbook_snapshot", "sid": 7, "seq": 2, "msg": {"market_ticker": "T1"}})
        self.assertIsNone(self.f.top("T1"))                          # Kalshi empties a settled market's book
        self.f.connected = False
        self.assertIsNone(self.f.top("T1"))

    def test_sends_only_order_book_subscriptions(self):
        ws = FakeWS()
        for bad in ({"cmd": "subscribe", "params": {"channels": ["fill"]}}, {"cmd": "create_order", "params": {}},
                    {"cmd": "subscribe", "params": {"channels": ["orderbook_delta", "user_orders"]}}):
            with self.assertRaises(ValueError):
                self.f.send(ws, bad)
        self.assertEqual(ws.sent, [])

    def test_subscribes_adds_markets_and_asks_again_for_a_missing_book(self):
        ws = FakeWS()
        self.f._sync(ws, now=0)
        self.assertEqual((ws.sent[-1]["cmd"], ws.sent[-1]["params"]["market_tickers"]), ("subscribe", ["T1"]))
        self.f._sync(ws, now=5)
        self.assertEqual(len(ws.sent), 1)                            # waiting for the answer
        self.f.handle(json.dumps({"type": "subscribed", "id": 1, "msg": {"channel": "orderbook_delta", "sid": 3}}))
        self.f.watch(["T1", "T2"])
        self.f._sync(ws, now=6)
        self.assertEqual(ws.sent[-1]["params"], {"sids": [3], "market_tickers": ["T2"], "action": "add_markets"})
        self.f._sync(ws, now=11)                                     # still no book for T1 after 10 s
        self.assertEqual(ws.sent[-1]["params"], {"sids": [3], "market_tickers": ["T1"], "action": "get_snapshot"})
        self.assertEqual(len(ws.sent), 3)
        self.f.handle(json.dumps({"type": "orderbook_snapshot", "sid": 3, "seq": 1, "msg": {"market_ticker": "T1",
                                  "yes_dollars_fp": [["0.5", "1"]], "no_dollars_fp": [["0.4", "1"]]}}))
        self.f.watch(["T2"])
        self.f._sync(ws, now=12)
        self.assertIsNone(self.f.top("T1"))                          # window over: book dropped


class FastFillsTest(unittest.TestCase):
    def test_sub_second_fills_come_from_a_snapshot_at_or_just_after_their_time(self):
        s0 = snap(9_000.0, 0.70, 0.71, 0.60, 0.61)
        self.assertEqual(X.signal(s0, F.CFG), "up")
        r = X.open_trade(s0, "up", F.CFG)
        X.add_fills(r, s0, F.CFG)
        self.assertEqual(list(r["fills"]), ["0"])                      # not the 0.1 s fill from the signal's own snapshot
        X.add_fills(r, snap(9_000.05, 0.70, 0.71, 0.62, 0.63), F.CFG)
        self.assertNotIn("0.1", r["fills"])                            # too early for it
        X.add_fills(r, snap(9_000.1, 0.70, 0.71, 0.63, 0.64), F.CFG)
        self.assertAlmostEqual(r["fills"]["0.1"]["price"], 0.64)
        X.add_fills(r, snap(9_000.45, 0.70, 0.71, 0.65, 0.66), F.CFG)  # 0.2 s after the 0.25 s fill was due
        self.assertIsNone(r["fills"]["0.25"])
        self.assertNotIn("0.5", r["fills"])
        X.add_fills(r, snap(9_000.5, 0.70, 0.71, 0.66, 0.67), F.CFG)
        self.assertAlmostEqual(r["fills"]["0.5"]["price"], 0.67)


class FakeKalshi:
    def __init__(self, close):
        self.close, self.calls = close, []

    def get(self, path, params=None):
        self.calls.append(path)
        if path != "/markets":
            raise AssertionError("the loop reads Kalshi's books from the feed, not REST")
        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.close))
        return {"markets": [{"ticker": "KXBTC15M-W", "close_time": iso, "floor_strike": 1.0}]}


class FakeFeed:
    connected = True

    def __init__(self):
        self.watched = set()

    def is_alive(self):
        return True

    def watch(self, slugs):
        self.watched = set(slugs)

    def book(self, slug):
        return (time.time() - 0.2, book(0.60, 0.61)) if slug in self.watched else None


class FakeKFeed(FakeFeed):
    """Kalshi at 70/71 (10 points above Polymarket) until close_after seconds from the first look, then 60/61."""
    def __init__(self, close_after=None):
        super().__init__()
        self.close_after, self.first = close_after, None

    def top(self, tk):
        if tk not in self.watched:
            return None
        now = time.time()
        self.first = self.first or now
        hi = self.close_after is None or now - self.first < self.close_after
        b, a = (0.70, 0.71) if hi else (0.60, 0.61)
        return now - 0.01, {"bid": b, "bid_sz": 500.0, "ask": a, "ask_sz": 500.0}


class LoopTest(unittest.TestCase):
    def run_loop(self, seconds, kfeed, live=None):
        d = tempfile.mkdtemp()
        close = time.time() + 600
        with mock.patch.multiple(F, DIR=d, PATH=os.path.join(d, "follow.json"), STOP=os.path.join(d, "STOP"),
                                 PIDFILE=os.path.join(d, "PID"), EPISODES=os.path.join(d, "episodes.jsonl")), \
                mock.patch.dict(F.CFG, {"coins": {"btc": F.CFG["coins"]["btc"]}}):
            F.run(max_seconds=seconds, out=lambda s: None, kal=FakeKalshi(close), feed=FakeFeed(), kfeed=kfeed, live=live)
            self.assertFalse(os.path.exists(os.path.join(d, "PID")))
            rows = F.load(os.path.join(d, "follow.json"))
            snaps = []
            for name in os.listdir(d):
                if name.startswith("snapshots_"):
                    with open(os.path.join(d, name)) as fh:
                        snaps += [json.loads(x) for x in fh]
            eps = F.episodes(os.path.join(d, "episodes.jsonl"))
        return rows, snaps, eps

    def test_loop_records_one_trade_per_window_with_sub_second_fills(self):
        rows, snaps, eps = self.run_loop(1.4, FakeKFeed())
        self.assertEqual(len(rows), 1)                               # Kalshi 70.5 vs Polymarket 60.5: one signal
        r = rows[0]
        self.assertEqual(r["side"], "up")
        for d in (0.1, 0.25, 0.5, 1):
            self.assertLessEqual(abs(r["fills"][str(d)]["t"] - (r["t_signal"] + d)), 0.15)
        self.assertGreaterEqual(len(snaps), 3)                       # routine, the signal, and one per fill
        self.assertTrue(all(0 < s["pm_age"] < 1 and 0 < s["k_age"] < 1 for s in snaps))
        self.assertEqual(eps, [])                                    # the gap never closed

    def test_gap_episode_is_timed_and_credited_to_the_venue_that_moved(self):
        rows, snaps, eps = self.run_loop(1.2, FakeKFeed(close_after=0.5))
        self.assertEqual(len(eps), 1)
        e = eps[0]
        self.assertEqual((e["why"], e["side"]), ("gap", "up"))
        self.assertAlmostEqual(e["dur"], 0.5, delta=0.12)
        s = F.episode_summary(eps)["all"]
        self.assertEqual((s["n"], s["closed"], s["by_pm"]), (1, 1, 0.0))   # Kalshi came down to Polymarket
        self.assertAlmostEqual(s["k_move"], 0.10, places=4)
        self.assertEqual(s["over"]["0.25"], 1.0)
        self.assertEqual(s["over"]["1"], 0.0)


class FakeLive:
    """Stands in for bot.fastlive.Live: records the calls and answers one order."""
    def __init__(self, path):
        self.path, self.sent, self.halt, self.done, self.seen, self.later = path, [], False, [], [], []

    def prepare(self, row, snap, now, side=None):
        if side is not None:                                # later gaps in the window: counted, not sent
            self.later.append(side)
            return None
        row["plan"] = {"limit": 0.62, "count": 1}
        return "order-1"

    def send(self, order, row, snap=None):
        saved = F.load(self.path)
        self.saved_before_send = any(r["tk"] == row["tk"] for r in saved)
        row["live"] = {"client_id": "c1", "status": "sending"}
        self.sent.append(order)
        self.done.append(("c1", {"status": "filled", "filled": 1}))

    def observe(self, snap, now):
        self.seen.append((snap["tk"], "pm_ts" in snap))

    def poll(self):
        out, self.done = self.done, []
        return out

    def settle(self, rows):
        return False


class LiveHookTest(LoopTest):
    def test_order_sent_after_the_trade_is_saved_and_result_attached(self):
        d = tempfile.mkdtemp()
        live = FakeLive(os.path.join(d, "follow.json"))
        close = time.time() + 600
        with mock.patch.multiple(F, DIR=d, PATH=os.path.join(d, "follow.json"), STOP=os.path.join(d, "STOP"),
                                 PIDFILE=os.path.join(d, "PID"), EPISODES=os.path.join(d, "episodes.jsonl")), \
                mock.patch.dict(F.CFG, {"coins": {"btc": F.CFG["coins"]["btc"]}}):
            F.run(max_seconds=0.6, out=lambda s: None, kal=FakeKalshi(close), feed=FakeFeed(), kfeed=FakeKFeed(), live=live)
            rows = F.load(os.path.join(d, "follow.json"))
        self.assertEqual(live.sent, ["order-1"])
        self.assertTrue(live.saved_before_send)
        self.assertTrue(live.seen and all(has_ts for _, has_ts in live.seen))   # every tick reaches the timing trace
        self.assertEqual(rows[0]["live"], {"client_id": "c1", "status": "filled", "filled": 1})
        self.assertTrue(live.halt)


class FlickerKFeed(FakeKFeed):
    """Kalshi 10 points above Polymarket for 0.2 s, level with it for 0.2 s, and so on."""
    def top(self, tk):
        if tk not in self.watched:
            return None
        now = time.time()
        self.first = self.first or now
        b, a = (0.70, 0.71) if int((now - self.first) / 0.2) % 2 == 0 else (0.60, 0.61)
        return now - 0.01, {"bid": b, "bid_sz": 500.0, "ask": a, "ask_sz": 500.0}


class LaterGapsTest(LoopTest):
    def test_each_new_gap_in_the_window_asks_the_order_step_again(self):
        d = tempfile.mkdtemp()
        live = FakeLive(os.path.join(d, "follow.json"))
        close = time.time() + 600
        with mock.patch.multiple(F, DIR=d, PATH=os.path.join(d, "follow.json"), STOP=os.path.join(d, "STOP"),
                                 PIDFILE=os.path.join(d, "PID"), EPISODES=os.path.join(d, "episodes.jsonl")), \
                mock.patch.dict(F.CFG, {"coins": {"btc": F.CFG["coins"]["btc"]}}):
            F.run(max_seconds=0.95, out=lambda s: None, kal=FakeKalshi(close), feed=FakeFeed(), kfeed=FlickerKFeed(), live=live)
            rows = F.load(os.path.join(d, "follow.json"))
        self.assertEqual(len(rows), 1)                                  # the paper test: still one trade a window
        self.assertEqual(live.sent, ["order-1"])                        # its first signal
        self.assertGreaterEqual(len(live.later), 1)                     # the gaps that opened again after it
        self.assertTrue(all(s == "up" for s in live.later))


class CompareTest(unittest.TestCase):
    def test_same_windows_and_windows_only_one_recorder_traded(self):
        def row(tk, close, won, pnl, status=None):
            return {"tk": tk, "close": close, "status": status or ("won" if won else "lost"), "won": won,
                    "pnl": {} if status == "open" else {"0": {"app": pnl, "app_cost": 10.0}}}
        fast = [row("A", 100, False, -10.0), row("B", 200, True, 5.0), row("F", 300, True, 2.0)]
        slow = [row("Z", 50, True, 9.0),                              # before the fast recorder's first window
                row("A", 100, True, 8.0), row("B", 200, True, 6.0),
                row("S", 250, False, -10.0), row("T", 400, False, 0, status="open")]
        m = F.compare(fast, slow)
        self.assertEqual(m["windows"], 2)
        self.assertEqual((m["fast"]["won"], m["fast"]["pnl"], m["fast"]["roi"]), (1, -5.0, -0.25))
        self.assertEqual((m["slow"]["won"], m["slow"]["pnl"]), (2, 14.0))
        self.assertEqual(m["only_slow"], 2)                           # S and T; Z predates the fast recorder
        self.assertEqual((m["only_slow_settled"]["n"], m["only_slow_settled"]["pnl"]), (1, -10.0))
        self.assertEqual(m["only_fast"], 1)


if __name__ == "__main__":
    unittest.main()


class StaleKFeed(FakeKFeed):
    """The 2026-12-25 03:54 ET case: Kalshi's link dead after the Mac slept, its book of the market 14.2 s old."""
    def top(self, tk):
        got = super().top(tk)
        return (time.time() - 14.2, got[1]) if got else None


class Fresh:
    def __init__(self, last_msg):
        self.last_msg = last_msg


class CurrentBooksTest(unittest.TestCase):
    run_loop = LoopTest.run_loop
    def test_no_signal_on_an_old_kalshi_book(self):
        rows, snaps, eps = self.run_loop(1.0, StaleKFeed())
        self.assertEqual(rows, [])                                   # a 10-pt "gap" against a 14 s old Kalshi book
        self.assertTrue(snaps and all(s["k_age"] > 14 for s in snaps))   # still recorded

    def test_books_current(self):
        now = 1000.0
        ok, snap = Fresh(now - 0.1), {"k_age": 0.05}
        self.assertTrue(F.books_current(snap, ok, ok, now))
        self.assertFalse(F.books_current({"k_age": 14.2}, ok, ok, now))              # Kalshi's book sat still
        self.assertFalse(F.books_current(snap, ok, Fresh(now - 3), now))            # a feed silent for 3 s
        self.assertFalse(F.books_current(snap, Fresh(now - 0.5), ok, now, resumed=now - 0.2))  # not heard since waking
        self.assertTrue(F.books_current(snap, ok, ok, now, resumed=now - 0.2))
        self.assertFalse(F.books_current({"k_age": None}, ok, ok, now))


class FeedDelayTest(unittest.TestCase):
    """2026-12-28: a feed can run seconds behind its venue while its books still change, so each feed measures how
    late it runs against the venue's own timestamps, and no rule acts on a book from a late feed."""
    def pm(self, f, slug, tt, now):
        f.handle(json.dumps({"marketData": {"marketSlug": slug, "transactTime": tt,
                 "bids": [{"px": {"value": "0.40"}, "qty": "10"}], "offers": [{"px": {"value": "0.42"}, "qty": "10"}]}}),
                 now=now)

    def test_polymarket_delay_from_transact_time_on_changes_only(self):
        f = F.PolymarketFeed(out=lambda s: None, connect=lambda: None)
        t0 = F.iso_s("2026-12-28T15:00:00Z")
        self.pm(f, "a", "2026-12-28T14:50:00.000000000Z", t0)          # first book after subscribing: not a change
        self.pm(f, "a", "2026-12-28T14:50:00.000000000Z", t0 + 1)      # the same book again
        self.assertIsNone(f.delay("a", now=t0 + 1))
        self.pm(f, "a", "2026-12-28T15:00:00.950000000Z", t0 + 1.0)    # a change, arriving 0.05 s after its time
        self.assertAlmostEqual(f.delay("a", now=t0 + 1.0), 0.05, places=3)
        self.pm(f, "b", "2026-12-28T15:00:00.000000000Z", t0 + 1.1)
        self.pm(f, "b", "2026-12-28T15:00:01.100000000Z", t0 + 3.1)    # b's change, 2 s late
        self.assertAlmostEqual(f.delay("b", now=t0 + 3.1), 2.0, places=3)
        self.assertAlmostEqual(f.delay("a", now=t0 + 3.1), 2.0, places=3)   # a late link delays every book on it
        self.pm(f, "a", "2026-12-28T15:00:03.150000000Z", t0 + 3.2)    # the link on time again
        self.assertAlmostEqual(f.delay("a", now=t0 + 3.2), 0.05, places=3)
        self.assertAlmostEqual(f.delay("b", now=t0 + 3.2), 2.0, places=3)   # b's own latest change was late ...
        self.assertAlmostEqual(f.delay("b", now=t0 + 8.15), 0.05, places=3)  # ... but that reading lapses after
        self.assertIsNone(f.delay("b", now=t0 + 9.0))                        # delay_hold_s, and then a's too

    def test_kalshi_delay_from_ts_ms(self):
        f = F.KalshiFeed(out=lambda s: None, connect=lambda: None)
        f.watch(["T1", "T2"])
        t = 1_800_000_000.0
        h = lambda d, now: f.handle(json.dumps(d), now=now)
        h({"type": "subscribed", "msg": {"sid": 7}}, t)
        for i, tk in enumerate(("T1", "T2")):
            h({"type": "orderbook_snapshot", "sid": 7, "seq": i + 1, "msg": {"market_ticker": tk,
               "yes_dollars_fp": [["0.50", "10"]], "no_dollars_fp": [["0.48", "10"]]}}, t)
        self.assertIsNone(f.delay("T1", now=t))                        # no change seen yet
        delta = lambda seq, tk, ts: {"type": "orderbook_delta", "sid": 7, "seq": seq, "msg": {
            "market_ticker": tk, "price_dollars": "0.51", "delta_fp": "5", "side": "yes", "ts_ms": int(ts * 1000)}}
        h(delta(3, "T1", t + 1), t + 1.004)
        self.assertAlmostEqual(f.delay("T1", now=t + 1.004), 0.004, places=3)
        h(delta(4, "T2", t + 2), t + 5)                                # 3 s late
        self.assertAlmostEqual(f.delay("T1", now=t + 5), 3.0, places=3)
        self.assertAlmostEqual(f.delay("T2", now=t + 5), 3.0, places=3)
        h(delta(5, "T1", t + 6), t + 6.01)                             # on time again; T2 quiet since its late change
        self.assertAlmostEqual(f.delay("T2", now=t + 6.01), 3.0, places=3)
        self.assertAlmostEqual(f.delay("T2", now=t + 10.1), 0.01, places=3)  # its reading lapsed after 5 s
        self.assertIsNone(f.delay("T2", now=t + 11.1))

    def test_books_current_refuses_a_late_feed(self):
        class Late(Fresh):
            def __init__(self, last_msg, d):
                super().__init__(last_msg)
                self.d = d

            def delay(self, key, now=None):
                return self.d
        now, snap, behind = 1000.0, {"k_age": 0.05, "tk": "T", "slug": "s"}, {}
        self.assertTrue(F.books_current(snap, Late(now, 0.05), Late(now, 0.01), now, behind=behind))
        self.assertFalse(F.books_current(snap, Late(now, 0.05), Late(now, 1.2), now, behind=behind))
        self.assertFalse(F.books_current(snap, Late(now, 3.0), Late(now, 0.01), now, behind=behind))
        self.assertEqual(behind, {"kalshi": 1, "polymarket": 1})
        self.assertTrue(F.books_current(snap, Late(now, None), Fresh(now), now))     # nothing measured yet


class LateKFeed(FakeKFeed):
    """Kalshi 10 pts above Polymarket, but its feed 1.5 s behind (the 2026-12-27 11:40 ET BTC case)."""
    def delay(self, tk, now=None):
        return 1.5


class LateFeedLoopTest(unittest.TestCase):
    run_loop = LoopTest.run_loop

    def test_no_signal_from_a_late_feed(self):
        rows, snaps, eps = self.run_loop(1.0, LateKFeed())
        self.assertEqual((rows, eps), ([], []))
        self.assertTrue(snaps and all(s["k_lag"] == 1.5 and s["pm_lag"] is None for s in snaps))   # still recorded
