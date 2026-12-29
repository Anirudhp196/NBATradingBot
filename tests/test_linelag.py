"""Sports lines, Kalshi against Polymarket US (bot/linelag.py): matching games and lines, prices in Polymarket's terms,
the paper-buy rule, fills, settling, the loop with fake feeds, and the feeds' liveness on quiet markets. No network,
no keys, no orders."""
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import crossfast as F, linelag as LL  # noqa: E402

T0 = 1798500000.0                                   # a fixed "now"
ISO = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def side(team, long, desc=None, ordering="away"):
    return {"long": long, "description": desc or team, "team": {"name": team, "safeName": team, "ordering": ordering}}


def pm_event(slug, away, home, start):
    return {"slug": slug, "title": f"{away} vs. {home}", "startTime": ISO(start),
            "markets": [{"slug": "aec-" + slug, "sportsMarketType": LL.ML, "closed": False,
                         "marketSides": [side(away, True), side(home, False, ordering="home")]}]}


def k_game(suf, start, teams):
    return {"suf": suf, "start": start, "spread": [], "total": [],
            "teams": {code: {"name": name, "tk": f"KXNBAGAME-{suf}-{code}", "mid": 0.5} for code, name in teams}}


class MatchTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(LL.name_score("New Orleans Pelicans", "New Orleans"), 0.95)
        self.assertEqual(LL.name_score("St. John's", "St Johns"), 1.0)
        self.assertGreater(LL.name_score("UL Monroe", "Louisiana-Monroe"), 0.6)
        self.assertLess(LL.name_score("Kentucky", "Gardner-Webb"), 0.4)

    def test_games_by_start_time_then_names(self):
        evs = [pm_event("nba-lac-ind", "Los Angeles Clippers", "Indiana Pacers", T0),
               pm_event("nba-mia-dal", "Miami Heat", "Dallas Mavericks", T0),
               pm_event("nba-lal-hou", "Los Angeles Lakers", "Houston Rockets", T0 + 7200),
               pm_event("nba-none", "Boston Celtics", "Chicago Bulls", T0 + 86400)]
        kg = {"A": k_game("A", T0, [("IND", "Indiana"), ("LAC", "Los Angeles C")]),     # home listed first
              "B": k_game("B", T0 + 60, [("MIA", "Miami"), ("DAL", "Dallas")]),
              "C": k_game("C", T0 + 7200, [("LAL", "Los Angeles L"), ("HOU", "Houston")])}
        got = {e["slug"]: (g["suf"], lc, sc) for e, ml, g, lc, sc in LL.match_games(evs, kg)}
        self.assertEqual(got, {"nba-lac-ind": ("A", "LAC", "IND"), "nba-mia-dal": ("B", "MIA", "DAL"),
                               "nba-lal-hou": ("C", "LAL", "HOU")})

    def test_no_match_when_two_games_at_the_time_score_alike(self):
        evs = [pm_event("cbb-x", "Alpha State", "Beta", T0)]
        kg = {"A": k_game("A", T0, [("AS", "Alpha State"), ("G", "Gamma")]),
              "B": k_game("B", T0, [("AS2", "Alpha State"), ("G2", "Gamma")])}
        self.assertEqual(LL.match_games(evs, kg), [])


class PairsTest(unittest.TestCase):
    def setUp(self):
        self.e = pm_event("cbb-chsou-old", "Charleston Southern", "Old Dominion", T0)
        self.ml = self.e["markets"][0]
        self.g = k_game("CHSOODU", T0, [("CHSO", "Charleston Southern"), ("ODU", "Old Dominion")])
        self.g["spread"] = [{"tk": "SP-ODU13", "team": "ODU", "line": 12.5, "mid": 0.55},
                            {"tk": "SP-ODU17", "team": "ODU", "line": 16.5, "mid": 0.30},
                            {"tk": "SP-CHSO3", "team": "CHSO", "line": 2.5, "mid": 0.10},
                            {"tk": "SP-ODU9", "team": "ODU", "line": 8.5, "mid": 0.70}]
        self.g["total"] = [{"tk": "TO-145", "line": 144.5, "mid": 0.52}]

        def spread(line):
            sign = "pos" if line > 0 else "neg"
            return {"slug": f"asc-{sign}-{abs(line)}", "sportsMarketType": LL.SPREAD, "line": line, "closed": False,
                    "marketSides": [side("Charleston Southern", True, f"{line:+.2f}"),
                                    side("Old Dominion", False, f"{-line:+.2f}", "home")]}
        self.detail = [spread(12.5), spread(16.5), spread(-2.5), spread(8.5), spread(20.5),
                       {"slug": "tsc-144.5", "sportsMarketType": LL.TOTAL, "line": 144.5, "closed": False,
                        "marketSides": [{"long": True, "description": "Over"}, {"long": False, "description": "Under"}]},
                       {"slug": "tsc-150.5", "sportsMarketType": LL.TOTAL, "line": 150.5, "closed": False,
                        "marketSides": [{"long": True, "description": "Over"}, {"long": False, "description": "Under"}]}]

    def test_winner_spreads_and_totals_with_the_right_direction(self):
        ps = LL.pairs_for("cbb", self.e, self.ml, self.g, "CHSO", "ODU", self.detail)
        by = {p["pm"]: p for p in ps}
        self.assertEqual(by["aec-cbb-chsou-old"]["k"], "KXNBAGAME-CHSOODU-CHSO")
        self.assertFalse(by["aec-cbb-chsou-old"]["flip"])
        # away +12.5 covers = Old Dominion does not win by over 12.5: Kalshi's NO
        self.assertEqual((by["asc-pos-12.5"]["k"], by["asc-pos-12.5"]["flip"]), ("SP-ODU13", True))
        # nearest 50c on Kalshi first, two spreads: 12.5 (55c) and 8.5 (70c), not 16.5 (30c) or -2.5 (10c)
        self.assertEqual({p["pm"] for p in ps if p["kind"] == "spread"}, {"asc-pos-12.5", "asc-pos-8.5"})
        self.assertEqual([(p["pm"], p["k"], p["flip"]) for p in ps if p["kind"] == "total"], [("tsc-144.5", "TO-145", False)])

    def test_long_team_favourite_line_is_kalshis_yes(self):
        L = dict(LL.cfg(), lines_per_type=5)
        ps = LL.pairs_for("cbb", self.e, self.ml, self.g, "CHSO", "ODU", self.detail, L)
        by = {p["pm"]: p for p in ps}
        self.assertEqual((by["asc-neg-2.5"]["k"], by["asc-neg-2.5"]["flip"]), ("SP-CHSO3", False))
        self.assertNotIn("asc-pos-20.5", by)             # Kalshi lists no 20.5


class PriceTest(unittest.TestCase):
    def q(self, kbid, kask, pbids, poffers, flip=False):
        kb = (T0, {"bid": kbid, "bid_sz": 100, "ask": kask, "ask_sz": 200})
        pb = (T0, {"bids": pbids, "offers": poffers})
        return LL.quote({"flip": flip}, kb, pb)

    def test_flip_puts_kalshi_in_polymarkets_terms(self):
        q = self.q(0.40, 0.42, [(0.57, 10)], [(0.59, 20)], flip=True)
        self.assertEqual((q["kb"], q["ka"], q["kbs"], q["kas"], q["kmid"], q["ksp"]), (0.58, 0.60, 200, 100, 0.59, 0.02))
        self.assertEqual((q["pb"], q["pa"], q["pmid"]), (0.57, 0.59, 0.58))

    def test_edge_after_fee_and_conditions(self):
        q = self.q(0.55, 0.57, [(0.45, 50)], [(0.50, 50)])
        self.assertAlmostEqual(LL.edge(q, "long"), round(0.56 - 0.50 - 0.0695 * 0.25, 4))
        self.assertLess(LL.edge(q, "short"), 0)                       # short costs 0.55 against Kalshi's 0.44
        self.assertIsNone(LL.edge(self.q(0.52, 0.57, [(0.45, 50)], [(0.50, 50)]), "long"))   # Kalshi spread 5c
        self.assertIsNone(LL.edge(self.q(0.55, 0.57, [(0.45, 50)], [(0.50, 4)]), "long"))    # 4 shares only
        self.assertIsNone(LL.edge(self.q(0.98, 0.99, [(0.45, 50)], [(0.97, 50)]), "long"))   # above 95c
        self.assertIsNone(LL.edge(self.q(0.55, 0.57, [], []), "long"))

    def test_fill_at_the_limit_only(self):
        t = {"px0": 0.50, "caps": {"0.5": {"lv": [[0.50, 4], [0.51, 6], [0.53, 100]]}, "1": {"lv": [[0.53, 100]]},
                                   "2": {"lv": None}}}
        f = LL.fill(t, 0.5)
        self.assertAlmostEqual(f["shares"], 10)                      # 4 at 50c + 6 at 51c; 53c is past the limit
        self.assertFalse(f["full"])
        self.assertIsNone(LL.fill(t, 1))
        self.assertIsNone(LL.fill(t, 2))

    def test_settle_through_a_flip(self):
        trades = [{"k": "SP-ODU13", "flip": True, "side": "long", "start": T0, "won": None},
                  {"k": "SP-ODU13", "flip": True, "side": "short", "start": T0, "won": None},
                  {"k": "ML", "flip": False, "side": "long", "start": T0, "won": None},
                  {"k": "LATE", "flip": False, "side": "long", "start": T0 + 86400, "won": None}]
        n = LL.settle(trades, fetch=lambda tks: {"SP-ODU13": "yes", "ML": ""}, now=T0 + 4 * 3600)
        self.assertEqual(n, 2)
        self.assertEqual([t["won"] for t in trades], [False, True, None, None])   # ODU covered: Charleston +12.5 lost


class FakeFeed:
    """Polymarket at 50/51 throughout; Kalshi 49/51 until move_at s, then 55/57 (Kalshi moves first)."""
    connected = True

    def __init__(self, kind, move_at=None, pm_follow_at=None):
        self.kind, self.move_at, self.pm_follow_at, self.t0 = kind, move_at, pm_follow_at, None
        self.watched, self.ts = set(), {}

    @property
    def last_msg(self):
        return time.time()

    def is_alive(self):
        return True

    def watch(self, names):
        self.watched = set(names)
        self.t0 = self.t0 or time.time()

    def top(self, tk, now=None):
        if tk not in self.watched:
            return None
        up = self.move_at is not None and time.time() - self.t0 >= self.move_at
        return time.time() - 0.01, ({"bid": 0.55, "bid_sz": 100, "ask": 0.57, "ask_sz": 100} if up else
                                    {"bid": 0.49, "bid_sz": 100, "ask": 0.51, "ask_sz": 100})

    def book(self, slug, now=None):
        if slug not in self.watched:
            return None
        up = self.pm_follow_at is not None and time.time() - self.t0 >= self.pm_follow_at
        return time.time() - 0.02, ({"bids": [(0.55, 50)], "offers": [(0.56, 50)]} if up else
                                    {"bids": [(0.50, 50)], "offers": [(0.51, 40), (0.52, 100)]})


class LoopTest(unittest.TestCase):
    def test_kalshi_moves_first_and_polymarket_follows(self):
        d = tempfile.mkdtemp()
        files = {n: os.path.join(d, f) for n, f in (("STOP", "STOP"), ("PIDFILE", "PID"), ("PAIRS", "pairs.json"),
                                                     ("TRADES", "trades.json"), ("EPISODES", "episodes.jsonl"),
                                                     ("LATEST", "latest.json"), ("LOG", "loop.log"))}
        # starts in 10 h: watched (from 30 h before the start)
        pair = {"id": "g:ml", "game": "g", "league": "nba", "start": time.time() + 10 * 3600, "title": "A vs. B",
                "kind": "ml", "k": "KXNBAGAME-G-A", "pm": "aec-g", "flip": False, "label": "A to win", "line": None, "kmid": 0.5}
        lister = lambda now, out, L: ({"g:ml": pair}, {"nba": {"pm_games": 1, "k_games": 1, "matched": 1, "pairs": 1}})
        L = dict(LL.cfg(), delays_s=(0, 0.25, 0.5), worth_s=(0.6,), tick_s=0.05)
        msgs = []
        with mock.patch.multiple(LL, DIR=d, **files), mock.patch.dict(LL.C.LINES, L):
            LL.run(max_seconds=1.6, out=msgs.append, feed=FakeFeed("p", pm_follow_at=0.9),
                   kfeed=FakeFeed("k", move_at=0.4), lister=lister)
        self.assertFalse(os.path.exists(files["PIDFILE"]))
        with open(files["LATEST"]) as fh:
            self.assertEqual(json.load(fh)["watched"], 1)
        with open(files["TRADES"]) as fh:
            trades = json.load(fh)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual((t["side"], t["px0"], t["fair0"], t["phase"], t["won"]), ("long", 0.51, 0.56, "pre", None))
        self.assertAlmostEqual(t["edge0"], round(0.56 - 0.51 - 0.0695 * 0.51 * 0.49, 4))
        self.assertEqual(set(t["caps"]), {"0", "0.25", "0.5"})
        self.assertEqual(t["caps"]["0"]["lv"], [[0.51, 40], [0.52, 100]])
        self.assertEqual(t["worth"]["0.6"], 0.56)                    # Kalshi's mid for the side 0.6 s later
        self.assertAlmostEqual(LL.fill(t, 0)["shares"], 10 / (0.51 + 0.0695 * 0.51 * 0.49), places=3)  # all at 51c
        with open(files["EPISODES"]) as fh:
            eps = [json.loads(x) for x in fh]
        self.assertEqual(len(eps), 1)
        e = eps[0]
        self.assertEqual((e["why"], e["closed_by"], e["side"]), ("gap", "pm", "long"))  # Polymarket moved to end it
        self.assertAlmostEqual(e["dur"], 0.5, delta=0.15)
        moves = [n for n in os.listdir(d) if n.startswith("moves_")]
        with open(os.path.join(d, moves[0])) as fh:
            mv = [json.loads(x) for x in fh]
        self.assertEqual([m["k"][:2] for m in mv], [[0.49, 0.51], [0.55, 0.57], [0.55, 0.57]])
        self.assertTrue(any("1 of 1 Polymarket games matched" in m for m in msgs))
        s = LL.summary(trades, files["EPISODES"], L)
        self.assertEqual((s["trades"], s["by_delay"]["0"]["filled"]), (1, 1))
        self.assertIn("paper buys", LL.text(s, {"g:ml": pair}))


    def test_no_paper_buy_from_a_late_feed(self):
        d = tempfile.mkdtemp()
        files = {n: os.path.join(d, f) for n, f in (("STOP", "STOP"), ("PIDFILE", "PID"), ("PAIRS", "pairs.json"),
                                                     ("TRADES", "trades.json"), ("EPISODES", "episodes.jsonl"),
                                                     ("LATEST", "latest.json"), ("LOG", "loop.log"))}
        pair = {"id": "g:ml", "game": "g", "league": "nba", "start": time.time() + 10 * 3600, "title": "A vs. B",
                "kind": "ml", "k": "KXNBAGAME-G-A", "pm": "aec-g", "flip": False, "label": "A to win", "line": None, "kmid": 0.5}
        lister = lambda now, out, L: ({"g:ml": pair}, {"nba": {"pm_games": 1, "k_games": 1, "matched": 1, "pairs": 1}})
        L = dict(LL.cfg(), delays_s=(0, 0.25, 0.5), worth_s=(0.6,), tick_s=0.05)
        k = FakeFeed("k", move_at=0.2)
        k.delay = lambda tk, now=None: 1.5                       # Kalshi's feed 1.5 s behind its ts_ms
        with mock.patch.multiple(LL, DIR=d, **files), mock.patch.dict(LL.C.LINES, L):
            LL.run(max_seconds=0.8, out=lambda s: None, feed=FakeFeed("p"), kfeed=k, lister=lister)
        with open(files["LATEST"]) as fh:
            late = json.load(fh)
        self.assertEqual((late["watched"], late["pairs"]), (1, {"g:ml": None}))   # watched, no price while late
        self.assertEqual(LL.load(files["TRADES"]) if os.path.exists(files["TRADES"]) else [], [])
        self.assertFalse(os.path.exists(files["EPISODES"]))


class BatchTest(unittest.TestCase):
    def test_many_markets_per_subscription(self):
        f = LL.PMFeed(out=lambda s: None, connect=lambda: None)
        f.batch, f.max_subs = 3, 2
        ws = mock.Mock()
        sent = lambda: [json.loads(c.args[0]) for c in ws.send.call_args_list]
        f.watch(["a", "b", "c", "d"])
        f._sync(ws, now=100.0)
        subs = [m["subscribe"]["marketSlugs"] for m in sent()]
        self.assertEqual(subs, [["a", "b", "c"], ["d"]])
        f.books.update({s: (100.0, {}) for s in "abcd"})
        ws.reset_mock()
        f.watch(["c", "d"])                              # a group with a wanted slug stays; nothing new to ask
        f._sync(ws, now=101.0)
        self.assertEqual(sent(), [])
        f.watch(["d"])                                   # no slug of the first group is wanted any more
        f._sync(ws, now=102.0)
        self.assertEqual([list(m) for m in sent()], [["unsubscribe"]])
        ws.reset_mock()
        f.watch(["d", "e", "f", "g", "h"])               # 4 new would need 2 more groups: more than 2 in all, so afresh
        f._sync(ws, now=103.0)
        m = sent()
        self.assertEqual([list(x)[0] for x in m], ["unsubscribe", "subscribe", "subscribe"])
        self.assertEqual([x["subscribe"]["marketSlugs"] for x in m[1:]], [["d", "e", "f"], ["g", "h"]])

    def test_a_slug_with_no_book_is_asked_again_then_given_up(self):
        f = LL.PMFeed(out=lambda s: None, connect=lambda: None)
        ws = mock.Mock()
        f.watch(["a", "b"])
        f._sync(ws, now=0.0)
        f.books["a"] = (1.0, {})
        for t in (200.0, 700.0, 1400.0, 2100.0):       # missing 2 min after asking; asked afresh at most every 10 min
            ws.reset_mock()
            f._sync(ws, now=t)
            f.books["a"] = (t, {})
        self.assertIn("b", f.dead)
        ws.reset_mock()
        f._sync(ws, now=2400.0)
        self.assertEqual(ws.send.call_count, 0)


class QuietWS:
    def __init__(self):
        self.last_frame, self.sent = time.time(), []

    def settimeout(self, t):
        pass

    def send(self, text):
        self.sent.append(text)

    def ping(self):
        self.last_frame = time.time()                  # its pong comes straight back

    def recv(self):
        time.sleep(0.02)
        raise socket.timeout()

    def close(self):
        pass


class LivenessTest(unittest.TestCase):
    def run_feed(self, cls):
        ws = QuietWS()
        f = cls(out=lambda s: None, connect=lambda: ws)
        f.ping_s = 0.1
        f.start()
        time.sleep(0.6)
        f.halt = True
        f.join(2)
        return f, ws

    def test_pongs_keep_a_quiet_feed_alive_only_when_asked(self):
        f, ws = self.run_feed(LL.PMFeed)
        self.assertGreater(f.last_msg, time.time() - 0.3)
        f, ws = self.run_feed(F.PolymarketFeed)          # the crypto recorders' behaviour is unchanged
        self.assertLess(f.last_msg, time.time() - 0.5)
        self.assertEqual((F.PolymarketFeed.ping_s, F.PolymarketFeed.pong_alive, F.KalshiFeed.pong_alive), (20, False, False))
        self.assertEqual((LL.KFeed.ping_s, LL.KFeed.pong_alive), (5, True))


class NoOrdersTest(unittest.TestCase):
    def test_no_order_code(self):
        with open(LL.__file__) as fh:
            src = fh.read()
        self.assertFalse(re.search(r"import .*(fastlive|crosslive|fastsim|trade)|from \.trade", src))
        self.assertNotIn("POST", src)
        self.assertNotIn("ReadOnlyKalshi", src)


if __name__ == "__main__":
    unittest.main()
