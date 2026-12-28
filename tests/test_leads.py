"""Paper forward tests of the sweep's leads (bot/leads.py): prices, the three rules, entry timing, settling, the loop
with a fake Kalshi and a fake clock. No network, no keys, no orders."""
import datetime as dt
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import leads as LD  # noqa: E402


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ob(yes_bid, yes_ask, size=500):
    """An order book whose best YES bid and ask are these (deeper levels 1c and 2c behind)."""
    yes = [[f"{yes_bid - 0.02:.4f}", "300"], [f"{yes_bid - 0.01:.4f}", "200"], [f"{yes_bid:.4f}", str(size)]] if yes_bid else []
    nb = 1 - yes_ask
    no = [[f"{nb - 0.02:.4f}", "300"], [f"{nb - 0.01:.4f}", "200"], [f"{nb:.4f}", str(size)]] if yes_ask else []
    return {"orderbook_fp": {"yes_dollars": yes, "no_dollars": no}}


class FakeKalshi:
    def __init__(self):
        self.markets, self.books, self.milestones, self.trades, self.settled, self.calls = [], {}, {}, {}, {}, []

    def market(self, ticker, event, series, close, exp=None, opened=0, sub=None, bid=None, ask=None):
        self.markets.append({"ticker": ticker, "event_ticker": event, "series": series, "close_time": iso(close),
                             "expected_expiration_time": iso(exp or close), "open_time": iso(opened),
                             "yes_sub_title": sub or ticker, "title": event + " title"})
        self.books[ticker] = ob(bid, ask)

    def __call__(self, path, **p):
        self.calls.append((path, p))
        if path == "/markets" and "tickers" in p:
            return {"markets": [dict(m, **self.settled[m["ticker"]]) for m in self.markets
                                if m["ticker"] in p["tickers"].split(",") and m["ticker"] in self.settled]}
        if path == "/markets":
            xs = [m for m in self.markets if m["ticker"] not in self.settled
                  and (("series_ticker" not in p or m["series"] == p["series_ticker"])
                       and ("event_ticker" not in p or m["event_ticker"] == p["event_ticker"]))]
            return {"markets": xs, "cursor": ""}
        if path.endswith("/orderbook"):
            return self.books[path.split("/")[2]]
        if path == "/milestones":
            ev = p["related_event_ticker"]
            return {"milestones": [{"start_date": iso(self.milestones[ev]), "related_event_tickers": [ev]}]
                    if ev in self.milestones else []}
        if path == "/markets/trades":
            return {"trades": self.trades.get(p["ticker"], []), "cursor": ""}
        raise AssertionError(path)


class PriceTest(unittest.TestCase):
    def test_book_quote_and_offers(self):
        b = LD.book(ob(0.40, 0.44))
        self.assertEqual((b["yes_bid"], b["yes_ask"]), (0.40, 0.44))
        q = LD.quote(b)
        self.assertEqual((q["mid"], q["spread"]), (0.42, 0.04))
        self.assertEqual(LD.asks(b, "no")[0], (0.60, 500.0))          # NO offers are the YES bids at 1 - p
        self.assertEqual(LD.asks(b, "yes")[0], (0.44, 500.0))
        self.assertIsNone(LD.quote(LD.book(ob(None, 0.44))))

    def test_fee_rounds_up_per_order(self):
        self.assertEqual(LD.fee(0.07, 10, 0.97), 0.03)                 # 0.0204 -> 3c
        self.assertEqual(LD.fee(0.07, 16, 0.60), 0.27)                 # 0.2688 -> 27c
        self.assertEqual(LD.fee(0.07, 0, 0.60), 0.0)

    def test_buy_walks_the_book_in_whole_contracts(self):
        b = LD.book({"orderbook_fp": {"yes_dollars": [], "no_dollars": [["0.0300", "4"], ["0.0400", "100"]]}})
        f = LD.buy(b, "yes", stake=10)                                  # asks 96c x 100, 97c x 4
        self.assertEqual((f["price"], f["contracts"], f["at_ask"], f["within_2c"]), (0.96, 10, 100.0, 104.0))
        self.assertAlmostEqual(f["cost"], 9.60)
        b = LD.book({"orderbook_fp": {"yes_dollars": [], "no_dollars": [["0.0300", "4"], ["0.0400", "6"]]}})
        f = LD.buy(b, "yes", stake=10)
        self.assertEqual((f["contracts"], f["short"]), (10, 0))
        self.assertAlmostEqual(f["cost"], 6 * 0.96 + 4 * 0.97)


class RuleTest(unittest.TestCase):
    def q(self, bid, ask):
        return LD.quote(LD.book(ob(bid, ask)))

    def test_rt_buys_no_on_45_to_80c_mids_with_tight_spreads(self):
        qs = {"A": self.q(0.28, 0.32), "B": self.q(0.48, 0.52), "C": self.q(0.68, 0.72), "D": self.q(0.84, 0.86),
              "E": self.q(0.46, 0.54), "F": None}
        self.assertEqual(LD.choose("rt", qs), [("B", "no"), ("C", "no")])  # E: spread 8c

    def test_trump_buys_no_on_every_word_with_a_tight_spread(self):
        qs = {"W1": self.q(0.08, 0.10), "W2": self.q(0.60, 0.70), "W3": self.q(0.40, 0.43)}
        self.assertEqual(LD.choose("trump", qs), [("W1", "no"), ("W3", "no")])

    def test_ncaamb_buys_the_95_to_99c_favourite_only(self):
        self.assertEqual(LD.choose("ncaamb", {"G-A": self.q(0.95, 0.96), "G-B": self.q(0.04, 0.05)}), [("G-A", "yes")])
        self.assertEqual(LD.choose("ncaamb", {"G-A": self.q(0.91, 0.92), "G-B": self.q(0.08, 0.09)}), [])


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.k = FakeKalshi()
        self.t = 1_800_000_000.0
        k, t = self.k, self.t
        # a film closing in 7 days + 10 min, a Trump event starting in 1 h 30 min, a game starting in 2 h
        close = t + 7 * 86400 + 600
        k.market("KXRT-F-50", "KXRT-F", "KXRT", close, bid=0.58, ask=0.62)
        k.market("KXRT-F-60", "KXRT-F", "KXRT", close, bid=0.30, ask=0.34)
        k.market("KXTRUMPMENTION-X-TARI", "KXTRUMPMENTION-X", "KXTRUMPMENTION", t + 86400, bid=0.10, ask=0.12)
        k.market("KXTRUMPMENTION-X-CHIN", "KXTRUMPMENTION-X", "KXTRUMPMENTION", t + 86400, bid=0.50, ask=0.53)
        k.milestones["KXTRUMPMENTION-X"] = t + 5400
        exp = t + 7200 + 3 * 3600
        k.market("KXNCAAMBGAME-G-A", "KXNCAAMBGAME-G", "KXNCAAMBGAME", t + 3 * 86400, exp=exp, bid=0.96, ask=0.97)
        k.market("KXNCAAMBGAME-G-B", "KXNCAAMBGAME-G", "KXNCAAMBGAME", t + 3 * 86400, exp=exp, bid=0.03, ask=0.04)
        # listed after its entry time: missed, not priced late
        k.market("KXRT-L-70", "KXRT-L", "KXRT", t + 2 * 86400, opened=t - 3600, bid=0.48, ask=0.52)

    def test_refresh_sets_entry_times_and_marks_late_listings_missed(self):
        s = LD.load(os.devnull)
        LD.refresh(s, self.k, self.t, out=lambda *_: None)
        ev = s["events"]
        self.assertAlmostEqual(ev["KXRT-F"]["entry_at"], self.t + 600)
        self.assertAlmostEqual(ev["KXTRUMPMENTION-X"]["entry_at"], self.t + 1800)
        self.assertAlmostEqual(ev["KXNCAAMBGAME-G"]["entry_at"], self.t + 3600)
        self.assertEqual(ev["KXRT-L"]["status"], "missed")
        self.assertEqual(ev["KXRT-L"]["why"], "listed after its entry time")
        self.assertEqual(LD.due(s, self.t), [])

    def test_loop_enters_each_event_at_its_time_and_settles(self):
        clock = [self.t]
        out = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(LD, "STOP", os.path.join(d, "STOP")):
            path = os.path.join(d, "state.json")
            s = LD.run(max_seconds=4000, out=out.append, get=self.k, clock=lambda: clock[0],
                       sleep=lambda x: clock.__setitem__(0, clock[0] + x), path=path)
            s2 = LD.load(path)
        self.assertEqual(len(s2["trades"]), len(s["trades"]))
        ids = {r["id"]: r for r in s["trades"]}
        self.assertEqual(set(ids), {"rt:KXRT-F-50:no", "trump:KXTRUMPMENTION-X-TARI:no",
                                    "trump:KXTRUMPMENTION-X-CHIN:no", "ncaamb:KXNCAAMBGAME-G-A:yes"})
        r = ids["rt:KXRT-F-50:no"]
        self.assertEqual((r["price"], r["contracts"]), (0.42, 23))     # NO at 1 - YES bid
        self.assertTrue(0 <= r["late_s"] < 61)
        w = ids["trump:KXTRUMPMENTION-X-TARI:no"]
        self.assertTrue(w["longshot"])
        self.assertEqual(w["rest"]["px"], 0.88)                         # best NO bid = 1 - YES ask
        self.assertFalse(ids["trump:KXTRUMPMENTION-X-CHIN:no"]["longshot"])
        g = ids["ncaamb:KXNCAAMBGAME-G-A:yes"]
        self.assertEqual((g["price"], g["contracts"]), (0.97, 10))
        # nothing was priced before its time
        for r in s["trades"]:
            self.assertGreaterEqual(r["t"], r["entry_at"])

        # results: the film's 50 strike settles NO, the long-shot word NO with a trade through 12c, CHIN YES, game YES
        self.k.settled = {"KXRT-F-50": {"status": "finalized", "result": "no", "settlement_value_dollars": "0.0000"},
                          "KXTRUMPMENTION-X-TARI": {"status": "finalized", "result": "no", "settlement_value_dollars": "0.0000"},
                          "KXTRUMPMENTION-X-CHIN": {"status": "finalized", "result": "yes", "settlement_value_dollars": "1.0000"},
                          "KXNCAAMBGAME-G-A": {"status": "finalized", "result": "yes", "settlement_value_dollars": "1.0000"}}
        self.k.trades["KXTRUMPMENTION-X-TARI"] = [{"yes_price_dollars": "0.1300"}]
        self.k.trades["KXTRUMPMENTION-X-CHIN"] = [{"yes_price_dollars": "0.5300"}]
        LD.settle(s, self.k, self.t + 8 * 86400, out=lambda *_: None)
        ids = {r["id"]: r for r in s["trades"]}
        r = ids["rt:KXRT-F-50:no"]
        self.assertAlmostEqual(r["pnl"], 23 - r["cost"] - r["fee"])
        self.assertAlmostEqual(ids["trump:KXTRUMPMENTION-X-CHIN:no"]["pnl"], -ids["trump:KXTRUMPMENTION-X-CHIN:no"]["cost"]
                               - ids["trump:KXTRUMPMENTION-X-CHIN:no"]["fee"])
        self.assertEqual(ids["trump:KXTRUMPMENTION-X-TARI:no"]["rest"]["fill"], "through")
        self.assertEqual(ids["trump:KXTRUMPMENTION-X-CHIN:no"]["rest"]["fill"], "touched")
        sm = LD.summary(s, self.t)
        self.assertEqual(sm["rt"]["all"]["won"], 1)
        self.assertEqual(sm["trump"]["all"]["settled"], 2)
        self.assertEqual(sm["trump"]["resting"]["filled_through"], 1)
        self.assertEqual(sm["ncaamb"]["all"]["won"], 1)
        self.assertIn("Rotten Tomatoes", LD.text(s, self.t))

    def test_entry_reached_late_is_missed(self):
        s = LD.load(os.devnull)
        LD.refresh(s, self.k, self.t, out=lambda *_: None)
        e = s["events"]["KXNCAAMBGAME-G"]
        self.assertEqual(LD.enter(s, e, self.k, e["entry_at"] + 1300, out=lambda *_: None), [])
        self.assertEqual(e["status"], "missed")
        self.assertFalse(any(p.endswith("/orderbook") for p, _ in self.k.calls))


class ReadOnlyTest(unittest.TestCase):
    def test_module_cannot_send_orders(self):
        with open(LD.__file__) as f:
            src = f.read()
        self.assertNotIn("POST", src)
        self.assertNotIn("portfolio", src)
        self.assertIsNone(re.search(r"from \.trade|import trade|auth", src))


if __name__ == "__main__":
    unittest.main()
