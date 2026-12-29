"""Step 2, per period: rank the pool on what was known at T0 (as ../rank.py), from each wallet's public daily PnL
series (/v2/user-pnl?interval=max, cached; one request a wallet, shared by every period).

For each pool wallet with $5,000+ of $200+ fills in the period's pool markets: position PnL (realized + marked), traded
USDC and fill count over the 30 days before T0 ("monthly"), position PnL from the start of the series to T0
("all time"), and the same over the follow window [T0, T1) for the leaders' own result.

Usage: python3 research/sweep/copy_traders/picks/rank_t0.py [PERIOD ...]
Output: data/picks/ranks_{PERIOD}.json {wallet: {...}}
"""
import concurrent.futures as cf
import sys

from cfgp import DATA, K, MIN_POOL_USDC, PERIODS, SEL_DAYS, load, rpath, save
from rank import at, diff


def series(w):
    d = K.get(f"{DATA}/v2/user-pnl?user={w}&interval=max&fidelity=1d", ttl=None)
    return sorted((d.get("data") or {}).get("points") or [], key=lambda p: p["timestamp"])


def row(w, t0, t1):
    pts = series(w)
    a = t0 - SEL_DAYS * 86400
    r = {"wallet": w, "first": pts[0]["timestamp"] if pts else None}
    for name, x, y in (("sel", a, t0), ("fol", t0, t1)):
        r[f"pnl_{name}"] = diff(pts, x, y, "position_pnl")
        r[f"vol_{name}"] = diff(pts, x, y, "volume_usdc")
        r[f"n_{name}"] = diff(pts, x, y, "trade_count")
    r["pnl_all"] = at(pts, t0, "position_pnl")      # cumulative from the series start (None: account opened later)
    r["vol_all"] = at(pts, t0, "volume_usdc")
    return r


def build(label, t0, t1):
    pool = load(rpath(f"pool_{label}.json"))
    if not pool:
        print(label, "no pool yet", file=sys.stderr)
        return
    ws = [w for w, p in pool.items() if p["usdc"] >= MIN_POOL_USDC]
    out = load(rpath(f"ranks_{label}.json"), {})
    todo = [w for w in ws if w not in out]
    print(label, "candidates", len(ws), "to fetch", len(todo), file=sys.stderr)

    def one(w):
        try:
            return w, row(w, t0, t1)
        except Exception as e:
            return w, e
    with cf.ThreadPoolExecutor(3) as ex:
        for i, (w, r) in enumerate(ex.map(one, todo)):
            if isinstance(r, Exception):
                print("pnl fail", w, r, file=sys.stderr)
                continue
            r["pool"] = pool[w]
            out[w] = r
            if i % 500 == 0:
                print(label, i, len(todo), file=sys.stderr)
                save(rpath(f"ranks_{label}.json"), out)
    save(rpath(f"ranks_{label}.json"), out)
    print(label, "ranked", len(out))


def main():
    want = sys.argv[1:] or [p[0] for p in PERIODS]
    for label, t0, t1 in PERIODS:
        if label in want:
            build(label, t0, t1)


if __name__ == "__main__":
    main()
