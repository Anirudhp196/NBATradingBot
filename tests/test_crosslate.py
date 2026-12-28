"""Crypto late-window side track (bot/crosslate.py): stretch choice, delayed fills, dedupe, settling. No network."""
import gzip
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import crosslate as L  # noqa: E402

T0 = 1_800_000_000.0
CLOSE = T0 + 900


def snap(left, km, pm, tk="KXBTC15M-W1"):
    """A reading `left` s before the close: Kalshi mid km, Polymarket mid pm, 1c spreads, deep books."""
    return {"t": CLOSE - left, "tk": tk, "close": CLOSE,
            "k": {"bid": km - 0.005, "bid_sz": 1000, "ask": km + 0.005, "ask_sz": 1000},
            "pm": {"bids": [[round(pm - 0.005, 3), 500]], "offers": [[round(pm + 0.005, 3), 500]]}}


def window(gaps, tk="KXBTC15M-W1"):
    """Readings every 5 s from 840 to 5 s left; Kalshi at 0.60, Polymarket at 0.60 unless `gaps` says otherwise."""
    out = []
    for left in range(840, 0, -5):
        pm = next((p for (lo, hi), p in gaps.items() if lo <= left <= hi), 0.60)
        out.append(snap(left, 0.60, pm, tk))
    return out


class LateTrack(unittest.TestCase):
    def test_stretches_take_their_own_first_signal(self):
        snaps = window({(780, 800): 0.50, (240, 250): 0.52, (100, 110): 0.40})
        rows = {r["stretch"]: r for r in L.trades({"KXBTC15M-W1": snaps})}
        self.assertEqual(round(rows["last 5-3 min"]["left_s"]), 250)        # not the 800 s gap the live test takes
        self.assertEqual(rows["last 5-3 min"]["side"], "up")                # Kalshi 60 vs Polymarket 52
        self.assertEqual(round(rows["last 5-1 min"]["left_s"]), 250)
        only_late = {r["stretch"]: r for r in L.trades({"KXBTC15M-W1": window({(100, 110): 0.40})})}
        self.assertNotIn("last 5-3 min", only_late)
        self.assertEqual(round(only_late["last 5-1 min"]["left_s"]), 110)

    def test_delayed_fills_come_from_later_readings(self):
        r = [r for r in L.trades({"KXBTC15M-W1": window({(245, 250): 0.52, (220, 244): 0.56})}) if r["stretch"] == "last 5-3 min"][0]
        self.assertAlmostEqual(r["fills"]["0"]["price"], 0.525)
        self.assertAlmostEqual(r["fills"]["10"]["price"], 0.565)             # Polymarket moved toward Kalshi
        self.assertAlmostEqual(r["fills"]["60"]["price"], 0.605)

    def test_files_deduped_settled_and_results_cached(self):
        d = tempfile.mkdtemp()
        snaps = window({(240, 250): 0.52})
        with open(os.path.join(d, "snapshots_20270115.jsonl"), "w") as f:
            f.write("\n".join(json.dumps(s) for s in snaps + snaps[:20]) + "\n{\"t\": 1")   # repeats, and a cut line
        with gzip.open(os.path.join(d, "snapshots_20270114.jsonl.gz"), "wt") as f:
            f.write(json.dumps(snap(250, 0.60, 0.52, "KXETH15M-W0")) + "\n")
        calls = []
        fetch = lambda tks: calls.append(list(tks)) or {tk: "yes" for tk in tks}
        path = os.path.join(d, "late.json")
        rows = L.run(now=CLOSE + 60, fetch=fetch, pattern=os.path.join(d, "snapshots_*"), path=path)
        self.assertEqual(len(L.snapshots(os.path.join(d, "snapshots_*"))["KXBTC15M-W1"]), len(snaps))
        self.assertTrue(all(r["status"] == "open" for r in rows) and not calls)   # 60 s after close: too soon
        rows = L.run(now=CLOSE + 200, fetch=fetch, pattern=os.path.join(d, "snapshots_*"), path=path)
        self.assertEqual({r["status"] for r in rows}, {"won"})
        self.assertEqual(sorted(calls[0]), ["KXBTC15M-W1", "KXETH15M-W0"])
        L.run(now=CLOSE + 300, fetch=fetch, pattern=os.path.join(d, "snapshots_*"), path=path)
        self.assertEqual(len(calls), 1)                                      # results came from the cache
        text = L.report(rows, [])
        self.assertIn("last 5-3 min", text)
        self.assertIn("ETH", text)


if __name__ == "__main__":
    unittest.main()
