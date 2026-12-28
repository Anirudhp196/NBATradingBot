"""Step 2: rank the pool on what was known at T0 (no look-ahead).

For each pool wallet with $5,000+ of large fills in the pool markets: the public PnL series (/v2/user-pnl, daily) gives
position PnL (realized + marked) and traded USDC over the 30 days before T0, and again over the follow window
(T0 to T1, and T0 to now) for the leaders' own result. For the 400 most active of them, closed positions in the
selection window (/v2/positions?status=CLOSED, by last event) give a win rate. Output ranks.json.
"""
import concurrent.futures as cf
import sys
import time
import urllib.parse

from cfg import DATA, K, SEL_START, T0, T1, load, save

WR_TOP = 400                        # win rate for the 400 most active (by 30-day volume)
MIN_POOL_USDC = 5000                # $5k+ of $200+ fills in the pool markets (6,815 of 20,568 wallets)


def at(points, t, key):
    """Cumulative value of the last daily point at or before t (None if the series starts later or is null)."""
    best = None
    for p in points:
        if p["timestamp"] <= t:
            best = p
        else:
            break
    return None if best is None else best.get(key)


def diff(points, a, b, key):
    va, vb = at(points, a, key), at(points, b, key)
    if vb is None:
        return None
    if va is None:                      # account opened inside the window
        va = 0.0 if points and points[0]["timestamp"] > a else None
    return None if va is None else vb - va


def pnl_row(w):
    d = K.get(f"{DATA}/v2/user-pnl?user={w}&interval=max&fidelity=1d", ttl=None)
    pts = sorted((d.get("data") or {}).get("points") or [], key=lambda p: p["timestamp"])
    now = time.time()
    r = {"wallet": w, "first": pts[0]["timestamp"] if pts else None}
    for name, a, b in (("sel", SEL_START, T0), ("fol", T0, T1), ("fol_now", T0, now), ("before", 0, T0)):
        r[f"pnl_{name}"] = diff(pts, a, b, "position_pnl")
        r[f"econ_{name}"] = diff(pts, a, b, "economic_pnl")
        r[f"vol_{name}"] = diff(pts, a, b, "volume_usdc")
        r[f"n_{name}"] = diff(pts, a, b, "trade_count")
    return r


def win_rate(w):
    url = f"{DATA}/v2/positions?user={w}&status=CLOSED&start={SEL_START}&end={T0 - 1}&limit=500&sort_by=TIMESTAMP"  # default order is by realized PnL: winners first
    rows, cur = [], None
    for _ in range(4):                  # at most 2,000 closed positions a wallet (a sample for the busiest)
        d = K.get(url + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
        rows += d.get("data") or []
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
    rows = [r for r in rows if SEL_START <= (r.get("last_event_at") or 0) < T0]
    n = len(rows)
    won = sum(1 for r in rows if (r.get("realized_pnl") or 0) > 0)
    return {"wr_sort": "TIMESTAMP", "closed": n, "won": won, "win_rate": won / n if n else None,
            "closed_pnl": sum(r.get("realized_pnl") or 0 for r in rows)}


def main():
    pool = load("pool.json")
    ws = [w for w, p in pool.items() if p["usdc"] >= MIN_POOL_USDC]
    print("candidates", len(ws), "of", len(pool), file=sys.stderr)
    out = load("ranks.json", {})
    for i, w in enumerate(ws):
        if w in out:
            continue
        try:
            out[w] = pnl_row(w)
            out[w]["pool"] = pool[w]
        except Exception as e:
            print("pnl fail", w, e, file=sys.stderr)
        if i % 200 == 0:
            print(i, file=sys.stderr)
            save("ranks.json", out)
    save("ranks.json", out)
    act = [r for r in out.values() if (r.get("vol_sel") or 0) > 0 and (r.get("n_sel") or 0) >= 10]
    act.sort(key=lambda r: -(r.get("vol_sel") or 0))
    todo = [r for r in act[:WR_TOP] if r.get("wr_sort") != "TIMESTAMP"]

    def one(r):
        try:
            return r, win_rate(r["wallet"])
        except Exception as e:
            return r, e
    with cf.ThreadPoolExecutor(3) as ex:
        for i, (r, res) in enumerate(ex.map(one, todo)):
            if isinstance(res, Exception):
                print("wr fail", r["wallet"], res, file=sys.stderr)
            else:
                r.update(res)
            if i % 100 == 0:
                print("wr", i, len(todo), file=sys.stderr)
                save("ranks.json", out)
    save("ranks.json", out)
    print("ranked", len(out), "active", len(act))


if __name__ == "__main__":
    main()
