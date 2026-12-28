"""Resting bids on the underdog side of the index hourly series, by band (finance sweep, 2026-12-25).
Section 6 found S&P / Nasdaq-100 hourly favourites priced 2-4 points above how often they won, so the cheap side
looked worth buying with a resting bid (upper bound +27% to +43% at 10-20 cents). This counts a bid as filled only if a
later trade printed at least 1 cent through it (minute lows/highs, as in analyze.py), and reports by the price paid.
Reads the downloaded data only; no requests.
Usage: python3 research/sweep/finance/underdog_maker.py [SERIES ...]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
from analyze import et_day, quote, later_trades, roi_ci, fmt_roi, DATA  # noqa: E402
from fetch import load  # noqa: E402

HS = (60, 30, 15, 5)
BANDS = [(0.02, 0.10), (0.10, 0.20), (0.20, 0.30), (0.30, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 0.90),
         (0.90, 0.99)]


def main():
    for series in sys.argv[1:] or ["KXINXU", "KXNASDAQ100U"]:
        ms = load(os.path.join(DATA, f"{series}_markets.json.gz"), [])
        cand = load(os.path.join(DATA, f"{series}_c1.json.gz"), {})
        ms = [m for m in ms if m["t"] in cand]
        print(f"{series}: resting bid at the quote's bid, filled only if a later trade printed 1c+ through it; "
              f"YES and NO pooled by the price paid; no fee (makers pay none on these series)")
        for h in HS:
            fills, posted = [], {}
            for m in ms:
                t = m["c"] - 60 * h
                lo = max(m["o"], m["c"] - 60 * (max(HS) + 15))
                q = quote(cand[m["t"]], t, lo)
                if not q or q[0] is None or q[1] is None:
                    continue
                b, a = q
                if not (0 < b < a < 1) or a - b > 0.06 + 1e-9:
                    continue
                day = et_day(m["c"])
                lo_t, hi_t = later_trades(cand[m["t"]], t, m["c"])
                for px, win, hit in ((b, m["y"], lo_t is not None and lo_t <= b - 0.01 + 1e-9),
                                     (1 - a, 1 - m["y"], hi_t is not None and hi_t >= a + 0.01 - 1e-9)):
                    for lo_, hi_ in BANDS:
                        if lo_ <= px < hi_:
                            posted[(lo_, hi_)] = posted.get((lo_, hi_), 0) + 1
                            if hit:
                                fills.append(((lo_, hi_), day, px, win))
            print(f"  {h} min before close")
            for band in BANDS:
                tr = [(d, c, w) for bd, d, c, w in fills if bd == band]
                if not tr:
                    continue
                won = sum(w for _, _, w in tr) / len(tr)
                avg = sum(c for _, c, _ in tr) / len(tr)
                print(f"    {band[0]:.2f}-{band[1]:.2f} bids {posted[band]:5}  filled {len(tr):5} "
                      f"({100 * len(tr) / posted[band]:4.1f}%)  won {100 * won:5.1f}% at {100 * avg:4.1f}c  "
                      f"{fmt_roi(roi_ci(tr))}")


if __name__ == "__main__":
    main()
