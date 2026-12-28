"""Cross-series summary of the finance sweep (2026-12-25): reads research/sweep/finance/out/*.json written by
analyze.py and prints (1) every taker cell that passes the bar (90% range above zero, both halves positive, 30+
events, 10+ days) out of all taker cells looked at, (2) the same for the resting-bid upper bound, (3) model vs
Kalshi Brier per series and horizon, (4) near-certain sides (ask 95-99.5c), (5) resting bids counted as filled only
when a later trade printed through them.

Usage: python3 research/sweep/finance/scan.py > research/sweep/finance/out/SCAN.txt
"""
import glob
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def passes(c):
    ci = c.get("ci90")
    return (ci and ci[0] > 0 and c.get("half1") is not None and c["half1"] > 0 and c.get("half2") is not None
            and c["half2"] > 0 and c.get("events", 0) >= 30 and c.get("groups", 0) >= 10)


def pct(x):
    return "   -  " if x is None else f"{100 * x:+6.1f}%"


def main():
    files = sorted(glob.glob(os.path.join(OUT, "*.json")))
    S = [json.load(open(f)) for f in files]
    print("Series analysed:")
    for s in S:
        print(f"  {s['series']:14} {s['mode']:6} vs {s['underlying']:7} markets {s['markets']:6} events {s['events']:5} "
              f"days {s['days']:3} ({s['first']} .. {s['last']})")
    for kind, sides in (("TAKER", ("YES taker", "NO taker", "YES+NO taker")),
                        ("RESTING BID UPPER BOUND (every bid fills)", ("YES maker", "NO maker", "YES+NO maker"))):
        looked = hits = 0
        lines = []
        for s in S:
            if s["underlying"].endswith(":1m"):
                continue                      # same quotes as the main run; only its model rows are new
            for h, hs in s["horizons"].items():
                for c in hs["cells"]:
                    if c["side"] not in sides:
                        continue
                    looked += 1
                    if passes(c):
                        hits += 1
                        lines.append(f"  {s['series']:14} {h:>4} min  {c['side']:13} {c['band']}  n {c['n']:5} events "
                                     f"{c['events']:5} days {c['groups']:3}  px {c['avg_price']:.3f} won "
                                     f"{100 * c['win_rate']:5.1f}%  return {pct(c['roi'])} [{pct(c['ci90'][0])}, "
                                     f"{pct(c['ci90'][1])}]  halves {pct(c['half1'])} {pct(c['half2'])}")
        print(f"\n{kind}: {hits} of {looked} cells pass (90% range above zero, both halves > 0, 30+ events, 10+ days)")
        print("\n".join(lines))
    print("\nModel (lognormal, 2-hour trailing volatility from free 5-minute bars) vs Kalshi mid, same quotes:")
    print("  series        bars  min     n days  Kalshi  model   model-Kalshi [90%]      differ 5+  Kalshi nearer  model trades")
    for s in S:
        bars = "1m" if s["underlying"].endswith(":1m") else "5m"
        for h, hs in s["horizons"].items():
            b = hs.get("brier")
            if not b:
                continue
            mt = hs.get("model_trade") or {}
            mts = f"n {mt['n']} {pct(mt['roi'])} [{pct(mt['ci'][0])}, {pct(mt['ci'][1])}]" if mt else "-"
            print(f"  {s['series']:14} {bars}  {h:>4} {b['n']:6} {b['days']:4}  {b['kalshi']:.4f}  {b['model']:.4f}  "
                  f"{b['diff']:+.4f} [{b['ci'][0]:+.4f}, {b['ci'][1]:+.4f}]  {b['differ5']:6}  {b['kalshi_nearer'] or 0:6}   {mts}")
    print("\nNear-certain side (taker, ask 95-99.5c):")
    S = [s for s in S if not s["underlying"].endswith(":1m")]
    for s in S:
        for h, hs in s["horizons"].items():
            nc = hs.get("near_certain")
            if nc and nc["n"] >= 20:
                print(f"  {s['series']:14} {h:>4} min  n {nc['n']:6} days {nc['groups']:3}  won {100 * nc['won']:6.2f}% at "
                      f"{100 * nc['avg_price']:6.2f}c  return {pct(nc['roi'])} [{pct(nc['ci'][0])}, {pct(nc['ci'][1])}]")
    print("\nResting bids, filled only if a later trade printed through them (both sides; minute lows/highs, and each "
          "minute's last trade only, the rule KXGOLD15M's data allows):")
    for s in S:
        for h, hs in s["horizons"].items():
            m, mc = hs.get("maker_real"), hs.get("maker_real_close")
            if m:
                extra = (f"   last-trade rule: n {mc['n']:6} return {pct(mc['roi'])} [{pct(mc['ci'][0])}, {pct(mc['ci'][1])}]"
                         if mc else "")
                print(f"  {s['series']:14} {h:>4} min  n {m['n']:6} days {m['groups']:3}  return {pct(m['roi'])} "
                      f"[{pct(m['ci'][0])}, {pct(m['ci'][1])}]{extra}")
    print("\nShare of kept quotes that settled YES (direction of the sample):")
    for s in S:
        print("  " + s["series"].ljust(14) + "  ".join(f"{h} min {100 * hs.get('yes_rate', 0):.1f}%" for h, hs in s["horizons"].items()))


if __name__ == "__main__":
    main()
