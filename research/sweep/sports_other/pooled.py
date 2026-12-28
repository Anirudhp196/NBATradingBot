"""Step 5: follow-up tests on the patterns the band tables show, pooled across sports so the samples are larger.
- Favourite-longshot: YES taker by band over every single-event market (games, matches, fights, races, golf) at 1 h.
- Favourites only (YES ask >= 80c) per sport and pooled, with the 90% range from resampling events and, because
  some cells have no losses, a Wilson 90% range on the win rate turned into a return.
- Cells that looked good in analyze.py, split by series and by half.
Usage: python3 research/sweep/sports_other/pooled.py"""
import math, os, random, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import analyze as A


def wilson(k, n, z=1.645):
    if n == 0:
        return (0, 1)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def line(label, rs):
    if not rs:
        return f"  {label:46} -"
    p = A.pooled(rs, rs[0]["side"])
    cost = sum(r["cost"] for r in rs) / len(rs)
    lo, hi = wilson(sum(r["win"] for r in rs), len(rs))
    ws = sorted(r["when"] for r in rs)
    cut = ws[len(ws) // 2]
    h1 = K._roi([r for r in rs if r["when"] < cut])
    h2 = K._roi([r for r in rs if r["when"] >= cut])
    f = lambda x: "   -  " if x is None else f"{100 * x:+5.1f}%"
    return (f"  {label:46} n={p['n']:5} ev={p['groups']:5} px={p['px']:.3f} won={100 * p['win']:5.1f}% "
            f"roi={100 * p['roi']:+5.1f}% [{100 * p['lo']:+5.1f},{100 * p['hi']:+5.1f}] "
            f"wilson[{100 * (lo - cost) / cost:+5.1f},{100 * (hi - cost) / cost:+5.1f}] halves {f(h1)}/{f(h2)}")


def main():
    rows, _, _ = A.build_rows()
    ev = [r for r in rows if r["mtype"] != "future/award/outright"]
    for hz in ("1h", "24h"):
        y = [r for r in ev if r["side"] == "YES taker" and r["horizon"] == hz]
        print(f"\n== YES taker, every single-event market in scope, {hz} before the start, by band")
        for lo, hi in K.BANDS:
            print(line(f"{lo:.2f}-{hi:.2f}", [r for r in y if lo <= r["price"] < hi]))
        print(f"\n== Favourites (YES ask 0.80-0.99), {hz}, game/match winners only, per sport")
        fav = [r for r in y if r["price"] >= 0.80 and r["mtype"] in ("game/match winner", "doubles match winner")]
        for sp in sorted({r["sport"] for r in fav}):
            print(line(sp, [r for r in fav if r["sport"] == sp]))
        print(line("ALL game/match winners", fav))
        for lo, hi in ((0.80, 0.90), (0.90, 0.95), (0.95, 0.99)):
            print(line(f"  ALL {lo:.2f}-{hi:.2f}", [r for r in fav if lo <= r["price"] < hi]))
    print("\n== Follow-ups by series (1 h, YES taker)")
    y1 = [r for r in ev if r["side"] == "YES taker" and r["horizon"] == "1h"]
    for name, cond in (("MMA method/round 0.30-0.45", lambda r: r["sport"] == "MMA" and r["mtype"] == "fight method/round" and 0.30 <= r["price"] < 0.45),
                       ("MMA method/round 0.10-0.45", lambda r: r["sport"] == "MMA" and r["mtype"] == "fight method/round" and 0.10 <= r["price"] < 0.45),
                       ("Basketball (other) 0.20-0.45", lambda r: r["sport"] == "Basketball (other)" and 0.20 <= r["price"] < 0.45),
                       ("Basketball (other) 0.55-0.80", lambda r: r["sport"] == "Basketball (other)" and 0.55 <= r["price"] < 0.80)):
        sel = [r for r in y1 if cond(r)]
        print(line(name, sel))
        for ser in sorted({r["series"] for r in sel}):
            print(line("   " + ser, [r for r in sel if r["series"] == ser]))


if __name__ == "__main__" and "--soccer" not in sys.argv:
    main()


def soccer():
    """Soccer 1X2 markets at 1 h: World Cup 2026 vs the big European competitions vs every other league; home/away
    sides and the draw ('-TIE' markets) separately."""
    rows, _, _ = A.build_rows()
    big = {"KXEPLGAME", "KXLALIGAGAME", "KXSERIEAGAME", "KXBUNDESLIGAGAME", "KXLIGUE1GAME", "KXUCLGAME", "KXUELGAME"}
    s = [r for r in rows if r["sport"] == "Soccer" and r["mtype"] == "game/match winner" and r["side"] == "YES taker"
         and r["horizon"] == "1h" and r["series"] != "KXLIGAMXADVANCE"]
    groups = (("World Cup 2026 (Jun-Jul)", lambda r: r["series"] == "KXWCGAME"),
              ("EPL/LaLiga/SerieA/Bundesliga/Ligue1/UCL/UEL", lambda r: r["series"] in big),
              ("all other leagues", lambda r: r["series"] not in big and r["series"] != "KXWCGAME"))
    print("\n== Soccer 1X2, YES taker 1 h before kickoff")
    for name, cond in groups:
        g = [r for r in s if cond(r)]
        print(line(name + " draws", [r for r in g if r["ticker"].endswith("-TIE")]))
        t = [r for r in g if not r["ticker"].endswith("-TIE")]
        for lo, hi in ((0.02, 0.30), (0.30, 0.55), (0.55, 0.99)):
            print(line(f"{name} teams {lo:.2f}-{hi:.2f}", [r for r in t if lo <= r["price"] < hi]))


if __name__ == "__main__" and "--soccer" in sys.argv:
    soccer()
