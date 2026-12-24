"""Is each coin's Kalshi-vs-Polymarket gap worth trading? Market quality and who moves, from the live 5 s readings.

For each coin (only readings since all four were recorded, 2026-12-24 13:30 ET, unless --all):
  - book quality: share of readings with a two-sided Polymarket book, median spreads, shares at Polymarket's best
    price (the recorder saves a reading only once Polymarket lists the window, so listing delays are not measurable here);
  - how often the live rule fires (share of 60-840 s readings that pass it);
  - who closes a gap: for every reading that passes the rule, the move over the next 30 s and 60 s of each venue's
    mid toward the other. If Polymarket does most of the moving, Kalshi leads (what the strategy needs); if Kalshi
    moves to Polymarket, the gap was Kalshi's noise. Readings within a window are autocorrelated: the count of
    windows is shown next to the count of readings.
Run from the project folder: python3 research/crypto/coin_quality.py [--all]
"""
import bisect, os, statistics as st, sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot import config as C, crossfollow as X
from time_in_window import load

SINCE = 1798137000  # 2026-12-24 13:30 ET


def later(snaps, ts, t, d):
    i = bisect.bisect_left(ts, t + d - 5)
    best = None
    for s in snaps[i:i + 4]:
        if abs(s["t"] - (t + d)) <= 5 and X.mids(s) and (best is None or abs(s["t"] - t - d) < abs(best["t"] - t - d)):
            best = s
    return best


def main():
    by_tk = load()
    since = 0 if "--all" in sys.argv else SINCE
    print(f"Readings since {'the start' if not since else '13:30 ET 2026-12-24 (all four coins)'}\n")
    hdr = (f"{'coin':5} {'readings':>8} {'2-sided PM':>10} {'K spread':>8} {'PM spread':>9} {'PM shares@best':>14} "
           f"{'rule fires':>10} | {'signal readings':>15} {'windows':>7} "
           f"{'PM moves 30s':>12} {'K moves 30s':>11} {'PM share':>8} {'PM share 60s':>12} {'gap open 30s':>12}")
    print(hdr)
    for coin in C.CROSS["coins"]:
        tks = [tk for tk, v in by_tk.items() if X.coin_of(v[0]) == coin]
        snaps_all = [s for tk in tks for s in by_tk[tk] if s["t"] >= since]
        if not snaps_all:
            continue
        two = [s for s in snaps_all if X.mids(s)]
        kspr = [s["k"]["ask"] - s["k"]["bid"] for s in two]
        pspr = [s["pm"]["offers"][0][0] - s["pm"]["bids"][0][0] for s in two]
        depth = [min(s["pm"]["offers"][0][1], s["pm"]["bids"][0][1]) for s in two]
        inrange = [s for s in two if 60 < s["close"] - s["t"] < 840]
        fired, moves = [], {30: [], 60: []}
        wins = set()
        for tk in tks:
            v = [s for s in by_tk[tk] if s["t"] >= since]
            ts = [s["t"] for s in v]
            for s in v:
                side = X.signal(s)
                if not side:
                    continue
                fired.append(s)
                wins.add(tk)
                km, pm = X.mids(s)
                sign = 1 if km > pm else -1
                for d in (30, 60):
                    s2 = later(v, ts, s["t"], d)
                    if s2:
                        km2, pm2 = X.mids(s2)
                        moves[d].append(((pm2 - pm) * sign, (km - km2) * sign, abs(km2 - pm2)))
        def share(m):
            a, b = sum(x[0] for x in m), sum(x[1] for x in m)
            return f"{a / (a + b):.0%}" if a + b > 0 else "-"
        m30 = moves[30]
        print(f"{coin.upper():5} {len(snaps_all):8} {len(two) / len(snaps_all):10.0%} {100 * st.median(kspr):7.1f}c {100 * st.median(pspr):8.1f}c "
              f"{st.median(depth):14.0f} {len(fired) / max(1, len(inrange)):10.1%} | "
              f"{len(fired):15} {len(wins):7} "
              f"{(100 * st.mean(x[0] for x in m30)) if m30 else 0:+11.1f}p {(100 * st.mean(x[1] for x in m30)) if m30 else 0:+10.1f}p "
              f"{share(m30):>8} {share(moves[60]):>12} {(sum(x[2] >= 0.05 for x in m30) / len(m30)) if m30 else 0:12.0%}")
    print("\nPM/K moves 30s: average points each venue's mid moved toward the other in the 30 s after a qualifying reading.")
    print("PM share: Polymarket's part of the closing (100% = Kalshi stood still and Polymarket came to it).")


if __name__ == "__main__":
    main()
