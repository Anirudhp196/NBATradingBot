"""Does the Kalshi-history base-rate rule add anything once the price band is fixed?

Run from the project folder:  python3 research/sweep/mentions/baserate_band.py > research/sweep/mentions/baserate_band.txt
NO bought at the ask, S-1h and S-5min, all groups: within each NO price band, markets whose word's earlier hit rate is
10+ points below the YES bid vs the other markets with 3+ earlier listings. No network.
"""
import collections, gzip, json, os, sys
sys.path.insert(0, "research/sweep"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze as A
import baserate as B
import lead as L

with gzip.open(os.path.join(A.HERE, "markets.json.gz"), "rt") as f:
    M = json.load(f)
with gzip.open(os.path.join(A.HERE, "milestones.json.gz"), "rt") as f:
    ML = json.load(f)
ev_time = {}
for m in M:
    s = (ML.get(m["event"]) or {}).get("start")
    ev_time[m["event"]] = s if s else min(ev_time.get(m["event"], 1e12), m["close"])
hist = collections.defaultdict(list)
for m in M:
    hist[(B.FAMILY.get(m["series"], m["series"]), B.norm(m["word"]))].append((ev_time[m["event"]], m["event"], m["result"]))
rows = A.load()
by_tk = {m["ticker"]: m for m in rows}
legs, _, _ = A.build(rows)
for h in ("S-1h", "S-5min"):
    print("===", h)
    take = []
    for r in legs[h]:
        if r["side"] != "NO taker" or r["grp"] == "trump_window":
            continue
        m = by_tk[r["ticker"]]
        prior = {}
        for te, e, y in hist[(B.FAMILY.get(m["series"], m["series"]), B.norm(m["word"]))]:
            if te < m["start"] - 3600 and e != m["event"]:
                prior[e] = max(prior.get(e, 0), y)
        if len(prior) < 3:
            continue
        r = dict(r, base=sum(prior.values()) / len(prior))
        take.append(r)
    for lo, hi in ((0.02, 0.45), (0.45, 0.80), (0.80, 0.99), (0.02, 0.99)):
        b = [r for r in take if lo <= r["price"] < hi]
        yes_bid = lambda r: 1 - r["price"]
        print(L.line(f"NO {lo:.2f}-{hi:.2f}, base < bid-0.10", [r for r in b if r["base"] < yes_bid(r) - 0.10]))
        print(L.line(f"NO {lo:.2f}-{hi:.2f}, the rest", [r for r in b if r["base"] >= yes_bid(r) - 0.10]))

print()
print("=== S-1h, NO 0.02-0.45 with base < bid-0.10, by group; and by how far below")
h = "S-1h"
take = []
for r in legs[h]:
    if r["side"] != "NO taker" or r["grp"] == "trump_window" or not (0.02 <= r["price"] < 0.45):
        continue
    m = by_tk[r["ticker"]]
    prior = {}
    for te, e, y in hist[(B.FAMILY.get(m["series"], m["series"]), B.norm(m["word"]))]:
        if te < m["start"] - 3600 and e != m["event"]:
            prior[e] = max(prior.get(e, 0), y)
    if len(prior) >= 3:
        take.append(dict(r, base=sum(prior.values()) / len(prior), nprior=len(prior)))
sel = [r for r in take if r["base"] < (1 - r["price"]) - 0.10]
for g in sorted({r["grp"] for r in sel}):
    print(L.line(f"{g}", [r for r in sel if r["grp"] == g]))
for lo, hi in ((0.10, 0.25), (0.25, 0.40), (0.40, 1.0)):
    print(L.line(f"bid - base {lo:.2f}-{hi:.2f}", [r for r in take if lo <= (1 - r["price"]) - r["base"] < hi]))
for lo, hi in ((3, 6), (6, 15), (15, 1000)):
    print(L.line(f"{lo}-{hi} earlier listings", [r for r in sel if lo <= r["nprior"] < hi]))
