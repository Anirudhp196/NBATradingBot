"""Drill-down on the one lead: NO in Trump live-event mention markets (and press briefings), taken at the ask or rested
at the best NO bid, before the scheduled start.

Run from the project folder:  python3 research/sweep/mentions/lead.py > research/sweep/mentions/lead.txt
Needs candles.jsonl. No network.

Resting NO bid = joining the best NO bid (1 - YES ask) at the horizon and leaving it to S+5h; counted only if a later
1-minute candle shows a trade strictly above the YES ask or a YES bid strictly above it (the order must then have
filled). Capacity: contracts traded at YES prices at or above that ask after placement (a ceiling on what such bids
could have bought), and contracts traded in the hour before the horizon.
"""
import collections
import datetime as dt
import os
import random
import statistics as st
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as K
import analyze as A


def roi(rows):
    c = sum(r["cost"] for r in rows)
    return (sum(r["win"] for r in rows) - c) / c if c else float("nan")


def boot(rows, n=1000, seed=3):
    g = collections.defaultdict(list)
    for r in rows:
        g[r["group"]].append(r)
    keys = list(g)
    rnd = random.Random(seed)
    s = sorted(roi([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]) for _ in range(n))
    return s[int(0.05 * n)], s[int(0.95 * n) - 1], len(keys)


def line(label, rows):
    if len(rows) < 10:
        return f"  {label:34} n {len(rows):4}"
    lo, hi, ne = boot(rows)
    ws = sorted(r["when"] for r in rows)
    cut = ws[len(ws) // 2]
    h1 = roi([r for r in rows if r["when"] < cut])
    h2 = roi([r for r in rows if r["when"] >= cut])
    return (f"  {label:34} n {len(rows):4} ev {ne:4}  px {sum(r['price'] for r in rows) / len(rows):.3f}  "
            f"won {sum(r['win'] for r in rows) / len(rows):.3f}  return {100 * roi(rows):+6.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]"
            f"  halves {100 * h1:+.1f}% / {100 * h2:+.1f}%")


def kind(title):
    t = (title or "").lower()
    for k, words in (("rally", ("rally",)), ("interview/TV", ("interview", "fox", "hannity", "podcast", "60 minutes", "show")),
                     ("press conf/gaggle", ("press", "gaggle", "conference", "q&a")), ("speech/address", ("address", "speech", "remarks"))):
        if any(w in t for w in words):
            return k
    return "other"


def main():
    rows = A.load()
    by_tk = {m["ticker"]: m for m in rows}
    legs, _, _ = A.build(rows)
    import gzip, json
    with gzip.open(os.path.join(A.HERE, "markets.json.gz"), "rt") as f:
        title = {m["ticker"]: m["title"] for m in json.load(f)}
    for grp in ("trump_live", "briefings"):
        for h, off in (("S-1h", -3600), ("S-5min", -300)):
            L = [r for r in legs[h] if r["grp"] == grp]
            take = [r for r in L if r["side"] == "NO taker"]
            rest = [r for r in L if r["side"] == "NO maker"]
            rest_f = [r for r in rest if r["thru_no"]]
            print(f"=== {grp}  {h}")
            print(line("NO taker, all", take))
            print(line("NO resting bid, all (upper bound)", rest))
            print(line("NO resting bid, filled through", rest_f))
            print(f"  share of resting NO bids filled through: {len(rest_f) / max(1, len(rest)):.3f}")
            for lo, hi in ((0.02, 0.45), (0.45, 0.80), (0.80, 0.99)):
                print(line(f"NO taker, NO price {lo:.2f}-{hi:.2f}", [r for r in take if lo <= r["price"] < hi]))
                print(line(f"NO rest filled, NO price {lo:.2f}-{hi:.2f}", [r for r in rest_f if lo <= r["price"] < hi]))
            for s in sorted({r["series"] for r in take}):
                print(line(f"NO taker, {s}", [r for r in take if r["series"] == s]))
                print(line(f"NO rest filled, {s}", [r for r in rest_f if r["series"] == s]))
            if grp == "trump_live":
                for k in ("rally", "interview/TV", "press conf/gaggle", "speech/address", "other"):
                    print(line(f"NO taker, {k}", [r for r in take if kind(title.get(r["ticker"])) == k]))
                    print(line(f"NO rest filled, {k}", [r for r in rest_f if kind(title.get(r["ticker"])) == k]))
            q = lambda t: f"{dt.datetime.utcfromtimestamp(t):%Y}-Q{(dt.datetime.utcfromtimestamp(t).month - 1) // 3 + 1}"
            for p in sorted({q(r["when"]) for r in take}):
                print(line(f"NO taker, {p}", [r for r in take if q(r["when"]) == p]))
                print(line(f"NO rest filled, {p}", [r for r in rest_f if q(r["when"]) == p]))
            # capacity
            cap, before = [], []
            for r in rest:
                m = by_tk[r["ticker"]]
                t = m["start"] + off
                a = 1 - r["price"]               # the YES ask the NO bid sits against
                cap.append(sum(c[3] for c in m["candles"] if c[0] > t and c[4] is not None and c[4] >= a - 1e-9))
                before.append(r["vol"])
            if cap:
                print(f"  contracts traded at YES >= that ask after placement (per market): median {st.median(cap):.0f}, "
                      f"p25 {st.quantiles(cap, n=4)[0]:.0f}, mean {st.mean(cap):.0f}; traded in the hour before: median "
                      f"{st.median(before):.0f}")
            print()


if __name__ == "__main__":
    main()
