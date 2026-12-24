"""Does it matter when in the 15-minute window the Kalshi-vs-Polymarket gap is bought?

Replays the live recorder's 5 s snapshots (data/crypto/snapshots_*.jsonl[.gz]). For every window and coin,
and for each stretch of the window, takes the first reading in that stretch that passes the live rule
(5+ pt gap, both spreads <= 3c, 25+ shares at the best price) and buys $10 of the side Kalshi favours by
walking that reading's Polymarket book, app fee 0.11. Scored from Kalshi's result (same settlement rule).

The same window can appear in several stretches, and coins in one window move together, so ranges resample
whole windows (all coins and stretches of one close time together). Run from the project folder:
    python3 research/crypto/time_in_window.py
"""
import glob, gzip, json, os, random, sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.getcwd())
from bot import config as C, crossfollow as X, kalshi

RATE = C.CROSS["pm_fee_app"]
STRETCHES = [(720, 840, "minutes 1-3"), (540, 720, "minutes 3-6"), (360, 540, "minutes 6-9"),
             (180, 360, "minutes 9-12"), (60, 180, "minutes 12-14")]


def load():
    seen, by_tk = set(), {}
    for path in sorted(glob.glob("data/crypto/snapshots_*.jsonl*")):
        op = gzip.open if path.endswith(".gz") else open
        with op(path, "rt") as f:
            for line in f:
                try:
                    s = json.loads(line)
                except ValueError:
                    continue
                key = (s["tk"], round(s["t"]))          # 12:55-13:24 ET 12-24 two recorders wrote each reading
                if key in seen:
                    continue
                seen.add(key)
                by_tk.setdefault(s["tk"], []).append(s)
    for v in by_tk.values():
        v.sort(key=lambda s: s["t"])
    return by_tk


def trades(by_tk, results):
    out = []
    for tk, snaps in by_tk.items():
        res = results.get(tk)
        if res not in ("yes", "no"):
            continue
        for lo, hi, name in STRETCHES:
            cfg = dict(C.CROSS, min_left_s=lo, max_left_s=hi)
            for s in snaps:
                side = X.signal(s, cfg)
                if not side:
                    continue
                f = X.fill(X.side_levels(s["pm"], side), 10.0, RATE)
                if not f or not f["full"]:
                    continue
                km, pmm = X.mids(s)
                kp = km if side == "up" else 1 - km
                pp = pmm if side == "up" else 1 - pmm
                won = (res == "yes") == (side == "up")
                out.append({"tk": tk, "close": s["close"], "stretch": name, "coin": X.coin_of(s), "side": side,
                            "gap": abs(km - pmm), "price": f["price"], "shares": f["shares"], "cost": f["cost"],
                            "kp": kp, "pp": pp, "won": won, "pnl": (f["shares"] if won else 0) - f["cost"],
                            "exp": f["shares"] * kp - f["cost"]})
                break
    return out


def boot(rows, key, n=2000, seed=1):
    groups = {}
    for r in rows:
        groups.setdefault(r["close"], []).append(r)
    g = list(groups.values())
    rnd, vals = random.Random(seed), []
    for _ in range(n):
        pick = [r for _ in g for r in rnd.choice(g)]
        c = sum(r["cost"] for r in pick)
        vals.append(sum(r[key] for r in pick) / c if c else 0)
    vals.sort()
    return vals[int(0.05 * n)], vals[int(0.95 * n)]


def line(name, rs):
    c = sum(r["cost"] for r in rs)
    lo, hi = boot(rs, "pnl")
    return (f"{name:14} n {len(rs):3}  won {sum(r['won'] for r in rs):3}  Kalshi expected {sum(r['kp'] for r in rs):5.1f}"
            f"  Polymarket expected {sum(r['pp'] for r in rs):5.1f}  avg price {100 * sum(r['price'] for r in rs) / len(rs):4.1f}c"
            f"  return {sum(r['pnl'] for r in rs) / c:+6.1%} [{lo:+.0%}, {hi:+.0%}]  Kalshi-expected {sum(r['exp'] for r in rs) / c:+6.1%}")


def main():
    by_tk = load()
    results = kalshi.results(list(by_tk))
    rows = trades(by_tk, results)
    closes = sorted({r["close"] for r in rows})
    et = lambda t: datetime.fromtimestamp(t, ZoneInfo("America/New_York")).strftime("%m-%d %H:%M")
    print(f"{len(by_tk)} windows recorded, {sum(v in ('yes', 'no') for v in results.values())} settled; "
          f"{len(closes)} close times with a qualifying reading, {et(closes[0])} to {et(closes[-1])} ET")
    print("Each stretch: first qualifying reading in it, $10 at the walked Polymarket price, app fee. [90% range, windows resampled]\n")
    for lo, hi, name in STRETCHES:
        rs = [r for r in rows if r["stretch"] == name]
        if rs:
            print(line(name, rs))
    print("\nSame, gap 8+ points only")
    for lo, hi, name in STRETCHES:
        rs = [r for r in rows if r["stretch"] == name and r["gap"] >= 0.08 - 1e-9]
        if rs:
            print(line(name, rs))
    print("\nBy coin, all stretches")
    for coin in C.CROSS["coins"]:
        rs = [r for r in rows if r["coin"] == coin]
        if rs:
            print(line(coin.upper(), rs))


if __name__ == "__main__":
    main()
