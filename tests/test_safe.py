"""Disciplined parlays: choosing legs, fees, settlement from box scores. No network."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot import safe  # noqa: E402


def leg(aid, game, price, k=10, stat="PTS", mpg=32.0):
    return {"aid": aid, "player": f"P{aid}", "team": "T", "game_id": game, "game": f"G{game}", "start": "2026-12-24T00:00Z",
            "stat": stat, "k": k, "price": price, "bid": price - 0.01, "ref": f"{aid}-{k}-{stat}",
            "label": f"P{aid} {k}+ {stat}", "mpg": mpg}


class Choose(unittest.TestCase):
    def test_cheapest_first_one_per_player_different_games(self):
        cands = [leg("a", 1, 0.95), leg("a", 1, 0.90, k=15), leg("b", 1, 0.91), leg("c", 2, 0.92), leg("d", 3, 0.97)]
        picks = safe.choose(cands, legs=2, n=3, pick="cheapest")
        self.assertEqual([[l["aid"] for l in p] for p in picks], [["a", "c"], ["b", "d"]])
        self.assertEqual(picks[0][0]["k"], 15)               # the player's cheapest rung in the band
        for p in picks:
            self.assertEqual(len({l["game_id"] for l in p}), len(p))

    def test_likeliest_first(self):
        cands = [leg("a", 1, 0.95), leg("a", 1, 0.90, k=15), leg("b", 2, 0.97)]
        picks = safe.choose(cands, legs=2, n=1, pick="likeliest")
        self.assertEqual({(l["aid"], l["price"]) for l in picks[0]}, {("a", 0.95), ("b", 0.97)})

    def test_reprice_can_drop_or_change(self):
        cands = [leg("a", 1, 0.90), leg("b", 2, 0.90), leg("c", 3, 0.91)]
        prices = {"a": None, "b": 0.93, "c": 0.91}           # a's book too thin, b dearer than quoted
        picks = safe.choose(cands, legs=2, n=1, pick="cheapest", reprice=lambda l: prices[l["aid"]])
        self.assertEqual([(l["aid"], l["price"]) for l in picks[0]], [("b", 0.93), ("c", 0.91)])
        self.assertEqual(picks[0][0]["quoted"], 0.90)

    def test_not_enough_games(self):
        self.assertEqual(safe.choose([leg("a", 1, 0.9), leg("b", 1, 0.9)], legs=2, n=3, pick="cheapest"), [])


class Fees(unittest.TestCase):
    def test_kalshi(self):
        self.assertAlmostEqual(safe.kalshi_fee(0.81, 0.07), 0.07 * 0.81 * 0.19)

    def test_polymarket_combo(self):
        # docs.polymarket.us/fees: C*x*[t*(1-x) + 0.06*(1-x)^4] + 0.60*p^8*C*p*(1-p)
        p = 0.81
        want = p * (0.11 * (1 - p) + 0.06 * (1 - p) ** 4) + 0.60 * p ** 8 * p * (1 - p)
        self.assertAlmostEqual(safe.pm_combo_fee(p, 0.11), want)
        self.assertAlmostEqual(safe.pm_combo_fee(p, 0.11), 0.0341, places=4)

    def test_spread(self):
        self.assertEqual(safe._spread("ATL -2.5"), 2.5)
        self.assertEqual(safe._spread("EVEN"), 0.0)
        self.assertIsNone(safe._spread(""))


class Settle(unittest.TestCase):
    def setUp(self):
        self.path = tempfile.mktemp(suffix=".json")
        e = safe._entry("2026-12-23", "kalshi", [dict(leg("1", "g1", 0.9, k=10)), dict(leg("2", "g2", 0.9, k=5, stat="REB"))], 0)
        safe.save([e], self.path)

    def tearDown(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    def box(self, rows, final=True):
        return lambda gid: {"final": final, "teams": [{"players": rows.get(gid, [])}]}

    def p(self, aid, pts=0, reb=0, ast=0):
        return {"id": aid, "pts": pts, "reb": reb, "ast": ast, "tpm": 0}

    def test_won(self):
        rows = safe.settle(self.path, fetch=self.box({"g1": [self.p("1", pts=12)], "g2": [self.p("2", reb=7)]}))
        self.assertEqual(rows[0]["status"], "won")
        self.assertAlmostEqual(rows[0]["pnl"], round(rows[0]["contracts"], 2) - 10.0)
        self.assertGreater(rows[0]["pnl"], 0)

    def test_lost(self):
        rows = safe.settle(self.path, fetch=self.box({"g1": [self.p("1", pts=12)], "g2": [self.p("2", reb=4)]}))
        self.assertEqual((rows[0]["status"], rows[0]["pnl"]), ("lost", -10.0))

    def test_did_not_play_voids(self):
        rows = safe.settle(self.path, fetch=self.box({"g1": [self.p("1", pts=12)], "g2": []}))
        self.assertEqual((rows[0]["status"], rows[0]["pnl"]), ("void", 0.0))

    def test_waits_for_final(self):
        rows = safe.settle(self.path, fetch=self.box({"g1": [self.p("1", pts=12)]}, final=False))
        self.assertEqual(rows[0]["status"], "open")

    def test_summary(self):
        safe.settle(self.path, fetch=self.box({"g1": [self.p("1", pts=12)], "g2": [self.p("2", reb=7)]}))
        s = safe.summary(safe.load(self.path))["kalshi"]
        self.assertEqual((s["parlays"], s["settled"], s["won"]), (1, 1, 1))
        self.assertAlmostEqual(s["avg_price"], 0.81)


if __name__ == "__main__":
    unittest.main()
