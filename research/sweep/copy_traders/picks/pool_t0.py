"""Step 1, per period: a pool of accounts active before T0, from trades made before T0 only (as ../pool.py).

The 500 highest-volume markets that ended in the 30 days before T0 (Gamma), plus 40 sampled 15-minute crypto up/down
markets from those days; every wallet with a $200+ fill inside the window joins the pool.

Usage: python3 research/sweep/copy_traders/picks/pool_t0.py [PERIOD ...]   (e.g. 2026-09; default all)
Output: data/picks/pool_{PERIOD}.json {wallet: {fills, usdc, markets}}
"""
import collections
import datetime as dt
import random
import sys

from cfgp import DATA, GAMMA, K, PERIODS, SEL_DAYS, load, pages, rpath, save

MIN_FILL = 200
MAX_PAGES = 3


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def top_markets(a, b, n=500):
    out = []
    for off in range(0, n, 100):
        out += K.get(f"{GAMMA}/markets?closed=true&end_date_min={iso(a)}&end_date_max={iso(b)}"
                     f"&order=volumeNum&ascending=false&limit=100&offset={off}")
    return out


def crypto_markets(a, b, k=40, seed=3):
    rnd = random.Random(seed)
    out = []
    starts = list(range(a - a % 900, b, 900))
    for coin in ("btc", "eth", "sol", "xrp"):
        for s in rnd.sample(starts, k // 4):
            try:
                d = K.get(f"{GAMMA}/events?slug={coin}-updown-15m-{s}")
            except Exception:
                d = []
            for ev in d:
                out += ev.get("markets") or []
    return out


def build(label, t0):
    a = t0 - SEL_DAYS * 86400
    out = rpath(f"pool_{label}.json")
    if load(out):
        print(label, "done already", file=sys.stderr)
        return
    mk = top_markets(a, t0) + crypto_markets(a, t0)
    print(label, "markets", len(mk), file=sys.stderr)
    pool = collections.defaultdict(lambda: {"fills": 0, "usdc": 0.0, "markets": 0})
    for i, m in enumerate(mk):
        seen = set()
        url = (f"{DATA}/v2/trades?condition={m['conditionId']}&limit=1000&taker_only=false&filter_type=CASH"
               f"&filter_amount={MIN_FILL}")
        try:
            for r in pages(url, max_pages=MAX_PAGES):
                if not (a <= r["timestamp"] < t0):
                    continue
                w = r["proxy_wallet"].lower()
                p = pool[w]
                p["fills"] += 1
                p["usdc"] += r["size"] * r["price"]
                if w not in seen:
                    p["markets"] += 1
                    seen.add(w)
        except Exception as e:
            print("skip", m.get("slug"), e, file=sys.stderr)
        if i % 100 == 0:
            print(label, i, len(pool), file=sys.stderr)
    save(out, dict(pool))
    print(label, "pool", len(pool), "with $5k+", sum(1 for p in pool.values() if p["usdc"] >= 5000))


def main():
    want = sys.argv[1:] or [p[0] for p in PERIODS]
    for label, t0, _ in PERIODS:
        if label in want:
            build(label, t0)


if __name__ == "__main__":
    main()
