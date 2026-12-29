"""Recompute a few copies by hand from the raw public prints, as a check on follow_t0.py's pricing.

For N random priced copies of a period: page the market's taker prints again (same cached pages), find with a plain
loop the first print at or after fill + 300 s that shows the token's ask, read the token's payout, and compare our buy
price, the copy's value and its P&L with what copies_{PERIOD}.json holds.

Usage: python3 research/sweep/copy_traders/picks/spotcheck.py PERIOD [N]
"""
import random
import sys

from cfgp import DATA, K, STAKE, load, pages, rpath


def main():
    label, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8
    rows = [r for r in load(rpath(f"copies_{label}.json")) if (r.get("d300") or {}).get("pnl") is not None
            and (r["d300"].get("how") == "settled")]
    rnd = random.Random(42)
    ok = 0
    for r in rnd.sample(rows, min(n, len(rows))):
        t = r["t"] + 300
        best = None
        for p in pages(f"{DATA}/v2/trades?condition={r['cond']}&limit=1000", max_pages=60):
            ts, tok, side, px = p["timestamp"], p["token_id"], p["side"], p["price"]
            if ts < t:
                if ts < t - 60:
                    break
                continue
            if not (0 < px < 1):
                continue
            ask = px if (tok == r["token"] and side == "BUY") else (1 - px if (tok != r["token"] and side == "SELL") else None)
            if ask is not None and (best is None or ts < best[1]):
                best = (ask, ts)        # pages run newest first; on a tie the first seen is kept, as follow.Feed does
        pay = K.get(f"{DATA}/v2/tokens?token_id={r['token']}", ttl=6 * 3600).get("data") or [{}]
        final = pay[0].get("final_price")
        sh = STAKE / best[0] if best else None
        cost = STAKE + sh * r["rate"] * best[0] * (1 - best[0]) if best else None
        pnl = sh * final - cost if best and final is not None else None
        same = best and abs(best[0] - r["d300"]["buy"]) < 1e-9 and pnl is not None and abs(pnl - r["d300"]["pnl"]) < 1e-6
        ok += bool(same)
        print(f"{r['title'][:50]:50} leader {r['lpx']:.3f} | file: buy {r['d300']['buy']:.3f} pnl {r['d300']['pnl']:+.2f} "
              f"| by hand: buy {best[0] if best else None} final {final} pnl {pnl if pnl is None else round(pnl, 2)} | {'same' if same else 'DIFFERENT'}")
    print(f"{ok} of {min(n, len(rows))} the same")


if __name__ == "__main__":
    main()
