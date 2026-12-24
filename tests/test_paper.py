"""Practice-pick logging limits and practice-order settlement. No network."""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import config as C, ledger                          # noqa: E402
from bot.trade import runner, settle as S                    # noqa: E402
from bot.trade.journal import Journal                        # noqa: E402
from bot.trade.model import Order, Result                    # noqa: E402
from bot.trade.paper import PaperBroker                      # noqa: E402

TIP = "2026-12-23T00:00Z"


def leg(i, player, game, verdict="bet", price=0.60, fair=0.66):
    return {"id": f"T{i}:yes", "ticker": f"T{i}", "side": "yes", "label": f"{player} {i}+", "player": player,
            "game": game, "price": price, "fair": fair, "cost": price + 0.0168, "verdict": verdict}


class PickLimits(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(ledger, "PATH", os.path.join(tempfile.mkdtemp(), "ledger.json"))
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_one_leg_per_player_and_three_per_game(self):
        legs = [leg(1, "Caleb Martin", "DAL @ GS"), leg(2, "Caleb Martin", "DAL @ GS")]
        legs += [leg(10 + i, f"P{i}", "DAL @ GS") for i in range(5)] + [leg(20, "Q", "TOR @ WSH")]
        slate = {"sport": "nba", "built_at": "t", "legs": legs, "parlays": {"value": [], "hit": []}}
        picks = [r for r in ledger.log_slate(slate) if r["strategy"] == "edge-singles"]
        names = [r["legs"][0]["label"] for r in picks]
        self.assertEqual(sum(n.startswith("Caleb Martin") for n in names), 1)
        self.assertEqual(sum(r["legs"][0]["game"] == "DAL @ GS" for r in picks), C.PAPER_MAX_SINGLES_PER_GAME)
        self.assertIn("Q 20+", names)

    def test_parlays_do_not_repeat_a_player(self):
        legs = [leg(1, "A", "G1"), leg(2, "A", "G1", price=0.7, fair=0.75), leg(3, "B", "G2"), leg(4, "C", "G3")]
        par = lambda ids: {"legs": ids, "same_game": False, "ev": 0.05, "p": 0.4, "price": 0.36}
        slate = {"sport": "nba", "built_at": "t", "legs": legs,
                 "parlays": {"value": [par(["T1:yes", "T3:yes"]), par(["T2:yes", "T4:yes"])], "hit": []}}
        pars = [r for r in ledger.log_slate(slate) if r["strategy"] == "edge-parlay"]
        self.assertEqual(len(pars), 1)                       # second parlay reuses player A

    def test_preview_matches_log_and_saves_nothing(self):
        # The UI shows ledger.picks() before the loop logs; it must be the same choice, unsaved.
        legs = [leg(1, "A", "G1"), leg(2, "B", "G2")]
        slate = {"sport": "nba", "built_at": "t", "legs": legs, "parlays": {"value": [], "hit": []}}
        preview = ledger.picks(slate)
        self.assertEqual(ledger.load(), [])
        self.assertEqual([r["id"] for r in preview], [r["id"] for r in ledger.log_slate(slate)])
        self.assertEqual(ledger.log_slate(slate), [])        # once per day


class OrderSettlement(unittest.TestCase):
    def setUp(self):
        self.j = Journal("paper", path=os.path.join(tempfile.mkdtemp(), "paper.jsonl"))

    def place(self, cid, side, intent, price, count, status, filled, fee=0.0, expires=0):
        o = Order("kalshi", cid.upper(), side, price, count, intent, cid, f"{cid.upper()}:{side}", label=cid,
                  game="G", start=TIP, est_fee=fee, expires_ts=expires)
        self.j.placed("2026-12-22", o, Result(status, filled=filled, avg_price=price, venue_order_id="paper-" + cid))

    def test_wins_losses_fees_and_unfilled(self):
        self.place("a", "yes", "take", 0.26, 18, "filled", 18, fee=0.24)      # won
        self.place("b", "no", "take", 0.84, 5, "filled", 5, fee=0.05)         # lost
        self.place("c", "yes", "rest", 0.48, 10, "canceled", 0)               # never filled: nothing to score
        n = S.settle(self.j, results=lambda t: {"A": "yes", "B": "yes", "C": "yes"})
        self.assertEqual(n, 2)
        o = self.j.orders()
        self.assertEqual(o["a"]["settle"]["pnl"], round(18 - (0.26 * 18 + 0.24), 2))
        self.assertEqual(o["b"]["settle"]["pnl"], -round(0.84 * 5 + 0.05, 2))
        self.assertNotIn("settle", o["c"])
        self.assertEqual(S.settle(self.j, results=lambda t: {}), 0)            # idempotent
        s = S.summary(self.j)
        self.assertEqual((s["take"]["won"], s["take"]["settled"], s["rest"]["filled"]), (1, 2, 0))

    def test_unsettled_markets_wait(self):
        self.place("a", "yes", "take", 0.5, 2, "filled", 2)
        self.assertEqual(S.settle(self.j, results=lambda t: {"A": ""}), 0)

    def test_resting_bid_past_expiry_is_closed_before_scoring(self):
        expires = int(dt.datetime.fromisoformat(TIP).timestamp()) - 300
        self.place("r", "yes", "rest", 0.48, 10, "resting", 0, expires=expires)
        runner.reconcile(PaperBroker({}, self.j.orders(), now=expires + 1), self.j, {"updated": [], "errors": []})
        self.assertEqual(self.j.orders()["r"]["status"], "expired")


if __name__ == "__main__":
    unittest.main()
