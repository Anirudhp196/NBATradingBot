"""Robustness cuts on the quotes analyze.py saved (quotes.csv.gz): the cells that looked interesting, split by the
game's 24 h volume, by month, by spread, and pooled across neighbouring horizons; plus a binomial check for the
rare-loss bands (a bootstrap range is unreliable when a band has only a handful of losses).

Run from the project folder:  python3 research/sweep/sports_lines/cuts.py
"""
import collections
import datetime as dt
import gzip
import math
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from analyze import boot_ratio, roi  # noqa: E402


def load():
    out = []
    with gzip.open(os.path.join(HERE, "quotes.csv.gz"), "rt") as f:
        head = f.readline().strip().split(",")
        for line in f:
            r = dict(zip(head, line.strip().split(",")))
            for k in ("hours_before", "start_ts"):
                r[k] = int(float(r[k]))
            for k in ("yes_bid", "yes_ask", "settled", "fee_mult", "maker_mult", "vol24"):
                r[k] = float(r[k])
            out.append(r)
    return out


def legs(qs, side):
    rows = []
    for q in qs:
        for leg in K.legs(q["yes_bid"], q["yes_ask"], q["settled"], group=q["event"], when=q["start_ts"],
                          mult=q["fee_mult"], maker_mult=q["maker_mult"]):
            if leg["side"] == side:
                leg["q"] = q
                rows.append(leg)
    return rows


def line(rows, label):
    if not rows:
        return f"    {label:34} n 0"
    g = collections.defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        g[r["group"]][0] += r["win"] - r["cost"]
        g[r["group"]][1] += r["cost"]
    ci = boot_ratio(list(g.values()), 500)
    won = sum(r["win"] for r in rows) / len(rows)
    px = sum(r["price"] for r in rows) / len(rows)
    return (f"    {label:34} n {len(rows):5} games {len(g):5}  price {px:.3f}  won {100 * won:5.1f}%  return "
            f"{100 * roi(rows):+6.1f}% [{100 * ci[0]:+6.1f}, {100 * ci[1]:+6.1f}]")


def binom_tail(n, k, p):
    """P(at most k losses in n) when each bet loses with probability p."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def cut(qs, label, side, lo, hi, out):
    rows = [r for r in legs(qs, side) if lo <= r["price"] < hi]
    out.append(f"  {label}: {side}, price {lo:.2f}-{hi:.2f}")
    out.append(line(rows, "all"))
    if not rows:
        return
    vols = sorted(r["q"]["vol24"] for r in rows)
    t1, t2 = vols[len(vols) // 3], vols[2 * len(vols) // 3]
    out.append(line([r for r in rows if r["q"]["vol24"] < t1], f"24h volume < {t1:,.0f}"))
    out.append(line([r for r in rows if t1 <= r["q"]["vol24"] < t2], f"24h volume {t1:,.0f}-{t2:,.0f}"))
    out.append(line([r for r in rows if r["q"]["vol24"] >= t2], f"24h volume >= {t2:,.0f}"))
    for sp_lo, sp_hi, name in ((0, 0.015, "spread 1c"), (0.015, 0.07, "spread 2-6c")):
        out.append(line([r for r in rows if sp_lo <= r["spread"] < sp_hi], name))
    months = collections.defaultdict(list)
    for r in rows:
        months[dt.datetime.utcfromtimestamp(r["q"]["start_ts"] - 5 * 3600).strftime("%Y-%m")].append(r)
    for m in sorted(months):
        out.append(line(months[m], f"games in {m}"))
    if hi > 0.9:
        n = len(rows)
        k = round(sum(1 - r["win"] for r in rows))
        be = sum(r["cost"] for r in rows) / n                          # break-even win rate
        out.append(f"    binomial: {k} losses in {n}; at the break-even win rate {be:.3f} the chance of {k} or fewer is "
                   f"{binom_tail(n, k, 1 - be):.3f} (bets within a game are not independent)")


def favourites(qs):
    """One market per game: the favourite's (higher mid); vol = both markets' 24 h volume."""
    fav, vol = {}, collections.Counter()
    for x in qs:
        vol[x["event"]] += x["vol24"]
        m = (x["yes_bid"] + x["yes_ask"]) / 2
        if x["event"] not in fav or m > (fav[x["event"]]["yes_bid"] + fav[x["event"]]["yes_ask"]) / 2:
            fav[x["event"]] = x
    for e, x in fav.items():
        x["game_vol"] = vol[e]
    return list(fav.values())


def by_volume(qs):
    """Game winners: favourite's YES (at the ask) and the underdog bet (favourite's NO at the ask), by favourite price
    and by the game's 24 h volume tercile (terciles over all the league's games at that horizon)."""
    out = ["Game winners by the game's 24 h volume (both markets), favourite's market, 1 h before the start"]
    for lg in ("NCAAMB", "NCAAF", "NBA", "NHL", "NFL", "MLB"):
        for h in (6, 1) if lg == "NCAAMB" else (1,):
            fq = favourites([q for q in qs if q["league"] == lg and q["type"] == "game" and q["hours_before"] == h])
            if len(fq) < 60:
                continue
            vs = sorted(x["game_vol"] for x in fq)
            t1, t2 = vs[len(vs) // 3], vs[2 * len(vs) // 3]
            out.append(f"  {lg} {h} h: {len(fq)} games; volume terciles at {t1:,.0f} / {t2:,.0f} contracts")
            for name, f in (("low", lambda x: x["game_vol"] < t1), ("mid", lambda x: t1 <= x["game_vol"] < t2),
                            ("high", lambda x: x["game_vol"] >= t2)):
                sub = [x for x in fq if f(x)]
                for lo, hi in ((0.50, 0.70), (0.70, 0.90), (0.90, 0.99)):
                    yes = [r for r in legs(sub, "YES taker") if lo <= (r["q"]["yes_bid"] + r["q"]["yes_ask"]) / 2 < hi]
                    no = [r for r in legs(sub, "NO taker") if lo <= (r["q"]["yes_bid"] + r["q"]["yes_ask"]) / 2 < hi]
                    out.append(line(yes, f"{name} vol, fav mid {lo:.2f}-{hi:.2f}, fav YES"))
                    out.append(line(no, f"{name} vol, fav mid {lo:.2f}-{hi:.2f}, dog"))
                    if name == "high" and lo == 0.50:
                        for m in sorted({dt.datetime.utcfromtimestamp(r["q"]["start_ts"] - 5 * 3600).strftime("%Y-%m") for r in no}):
                            out.append(line([r for r in no if dt.datetime.utcfromtimestamp(r["q"]["start_ts"] - 5 * 3600)
                                             .strftime("%Y-%m") == m], f"   ... dog, games in {m}"))
        out.append("")
    return out


def heavy(qs):
    """Is 'heavy favourites are underpriced' general? Every quote whose YES or NO ask is 90-99c, pooled by market family
    and league, at 6 h and 1 h (games resampled whole; the strikes of one game are not independent)."""
    out = ["Heavy favourites everywhere: YES or NO bought at the ask when that ask is 90-95c / 95-99c"]
    fam = lambda t: "game" if t == "game" else ("player prop / first TD" if t in ("player prop", "first TD") else "lines")
    for h in (6, 1):
        for f in ("game", "lines", "player prop / first TD"):
            for lg in ("NCAAMB", "NCAAF", "NBA", "NHL", "NFL", "MLB", "all"):
                sub = [q for q in qs if q["hours_before"] == h and fam(q["type"]) == f and (lg == "all" or q["league"] == lg)]
                if not sub:
                    continue
                rows = [r for side in ("YES taker", "NO taker") for r in legs(sub, side)]
                for lo, hi in ((0.90, 0.95), (0.95, 0.99)):
                    b = [r for r in rows if lo <= r["price"] < hi]
                    if len({r["group"] for r in b}) >= 30:
                        out.append(line(b, f"{h}h {f[:12]:12} {lg:6} {lo:.2f}-{hi:.2f}"))
        out.append("")
    return out


def main():
    qs = load()
    out = []
    sel = lambda lg, ty, h: [q for q in qs if q["league"] == lg and q["type"] == ty and q["hours_before"] == h]
    # NCAAMB game winners: heavy favourites and the 55-70c favourites
    for h in (6, 1):
        q = sel("NCAAMB", "game", h)
        # one market per game: the favourite's (higher mid), so the mirror market does not double the count
        fav = {}
        for x in q:
            m = (x["yes_bid"] + x["yes_ask"]) / 2
            if x["event"] not in fav or m > (fav[x["event"]]["yes_bid"] + fav[x["event"]]["yes_ask"]) / 2:
                fav[x["event"]] = x
        fq = list(fav.values())
        cut(fq, f"NCAAMB game, {h} h, favourite's market only", "YES taker", 0.95, 0.99, out)
        cut(fq, f"NCAAMB game, {h} h, favourite's market only", "YES taker", 0.90, 0.99, out)
        cut(fq, f"NCAAMB game, {h} h, favourite's market only", "YES taker", 0.55, 0.70, out)
        cut(fq, f"NCAAMB game, {h} h, favourite's market only", "NO taker", 0.30, 0.45, out)
        out.append("")
    for lg in ("NBA", "NHL", "NCAAF", "NFL", "MLB"):
        q = sel(lg, "game", 1)
        fav = {}
        for x in q:
            m = (x["yes_bid"] + x["yes_ask"]) / 2
            if x["event"] not in fav or m > (fav[x["event"]]["yes_bid"] + fav[x["event"]]["yes_ask"]) / 2:
                fav[x["event"]] = x
        fq = list(fav.values())
        out.append(f"  {lg} game, 1 h, favourite's market only")
        for lo, hi in ((0.5, 0.55), (0.55, 0.70), (0.70, 0.90), (0.90, 0.99)):
            out.append(line([r for r in legs(fq, "YES taker") if lo <= r["price"] < hi], f"favourite YES at {lo:.2f}-{hi:.2f}"))
        out.append("")
    out += by_volume(qs)
    out += heavy(qs)
    text = "\n".join(out)
    open(os.path.join(HERE, "cuts.txt"), "w").write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
