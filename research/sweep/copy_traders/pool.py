"""Step 1: a pool of accounts active before T0, built only from trades made before T0 (no look-ahead).

Sources: the 500 highest-volume Polymarket markets that ended in the 30 days before T0 (Gamma), plus a sample of
15-minute crypto up/down markets from the same days (they are too small to make the volume list but host many bots).
From each market's public trade feed (Data API v2 /v2/trades, maker and taker rows) every wallet with a fill of
$200+ inside the selection window joins the pool. Output pool.json {wallet: {fills, usdc, markets}}.
"""
import collections
import random
import sys

from cfg import DATA, GAMMA, K, SEL_START, T0, load, pages, save

MIN_FILL = 200
MAX_PAGES = 3


def top_markets(n=500):
    out = []
    for off in range(0, n, 100):
        d = K.get(f"{GAMMA}/markets?closed=true&end_date_min=2026-10-14T00:00:00Z&end_date_max=2026-11-13T00:00:00Z"
                  f"&order=volumeNum&ascending=false&limit=100&offset={off}")
        out += d
    return out


def crypto_markets(k=40, seed=3):
    rnd = random.Random(seed)
    out = []
    starts = list(range(SEL_START - SEL_START % 900, T0, 900))
    for coin in ("btc", "eth", "sol", "xrp"):
        for s in rnd.sample(starts, k // 4):
            try:                        # /markets?slug= serves open markets only; the event carries the closed one
                d = K.get(f"{GAMMA}/events?slug={coin}-updown-15m-{s}")
            except Exception:
                d = []
            for ev in d:
                out += ev.get("markets") or []
    return out


def main():
    add = "--add-crypto" in sys.argv          # the first run's crypto lookup used /markets?slug= and found none
    mk = crypto_markets() if add else top_markets() + crypto_markets()
    print("markets", len(mk), file=sys.stderr)
    pool = collections.defaultdict(lambda: {"fills": 0, "usdc": 0.0, "markets": 0})
    if add:
        pool.update(load("pool.json"))
    for i, m in enumerate(mk):
        seen = set()
        url = f"{DATA}/v2/trades?condition={m['conditionId']}&limit=1000&taker_only=false&filter_type=CASH&filter_amount={MIN_FILL}"
        try:
            for r in pages(url, max_pages=MAX_PAGES):
                if not (SEL_START <= r["timestamp"] < T0):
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
        if i % 50 == 0:
            print(i, len(pool), file=sys.stderr)
    save("pool.json", dict(pool))
    print("pool", len(pool))


if __name__ == "__main__":
    main()
