"""Today's order-book depth on live markets of chosen series: best YES bid/ask, spread, contracts at the best YES and
NO ask, and dollars available within 2 cents of each ask. Reads only (public GETs, never cached).
Usage: python3 research/sweep/sports_other/depth.py N_PER_SERIES SERIES [SERIES ...] -> data/depth_<date>.json"""
import json, os, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K


def side_ask(opp_bids):
    """Asks for one side from the other side's resting bids (levels lowest first): [(price, size)], best first."""
    return sorted(((round(1 - float(p), 4), float(s)) for p, s in opp_bids), key=lambda x: x[0])


def book(ticker):
    ob = K.kalshi(f"/markets/{ticker}/orderbook", ttl=0).get("orderbook_fp") or {}
    yb, nb = ob.get("yes_dollars") or [], ob.get("no_dollars") or []
    out = {}
    for name, opp in (("yes", nb), ("no", yb)):
        asks = side_ask(opp)
        if not asks:
            continue
        best = asks[0][0]
        out[name] = dict(ask=best, size=sum(s for p, s in asks if p == best),
                         usd_2c=round(sum(s * p for p, s in asks if p <= best + 0.02 + 1e-9), 2))
    return out


def main():
    n = int(sys.argv[1])
    res = {}
    for ser in sys.argv[2:]:
        d = K.kalshi("/markets", ttl=0, series_ticker=ser, status="open", limit=200)
        ms = [m for m in d.get("markets", []) if float(m.get("volume_fp") or 0) > 0]
        ms.sort(key=lambda m: m.get("close_time") or "")
        rows = []
        for m in ms[:n]:
            b = book(m["ticker"])
            if "yes" in b and "no" in b:
                rows.append(dict(ticker=m["ticker"], yes_ask=b["yes"]["ask"], yes_size=b["yes"]["size"],
                                 yes_usd_2c=b["yes"]["usd_2c"], no_ask=b["no"]["ask"], no_size=b["no"]["size"],
                                 no_usd_2c=b["no"]["usd_2c"], spread=round(b["yes"]["ask"] + b["no"]["ask"] - 1, 4)))
        res[ser] = rows
        if rows:
            med = lambda k: statistics.median(r[k] for r in rows)
            print(f"{ser:24} n={len(rows):3} spread {med('spread'):.3f}  YES ask size {med('yes_size'):8.0f} "
                  f"${med('yes_usd_2c'):8.0f} within 2c | NO ask size {med('no_size'):8.0f} ${med('no_usd_2c'):8.0f}", flush=True)
        else:
            print(f"{ser:24} no two-sided live books", flush=True)
    path = os.path.join(HERE, "data", f"depth_{time.strftime('%Y%m%d')}.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    old.update(res)
    json.dump(old, open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
