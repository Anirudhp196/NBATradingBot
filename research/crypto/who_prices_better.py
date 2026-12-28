"""Owner's question 2026-12-25: is Kalshi inherently better than Polymarket at pricing the 15-minute crypto markets?
From the fast recorder's readings (live feeds on both venues), one reading a minute per window with 1-14 min left and
both books fresh (changed within 2 s): how far apart the two mids are, and which predicted Kalshi's result better
(Brier score, lower is better), in all and on the readings where they disagreed. Run from the project folder.
Readings within a window are correlated; windows of different coins at the same time are too."""
import glob, gzip, json, random, sys
sys.path.insert(0, ".")
from bot import kalshi

pick = {}                                   # (tk, minute) -> reading
for path in sorted(glob.glob("data/crypto_fast/snapshots_*.jsonl*")):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as f:
        for line in f:
            d = json.loads(line)
            k, pm = d.get("k") or {}, d.get("pm") or {}
            if k.get("bid") is None or k.get("ask") is None or not pm.get("bids") or not pm.get("offers"):
                continue
            if (d.get("k_age") or 99) > 2 or (d.get("pm_age") or 99) > 2:
                continue
            left = d["close"] - d["t"]
            if not 60 <= left <= 840 or k["ask"] - k["bid"] > 0.03 or pm["offers"][0][0] - pm["bids"][0][0] > 0.03:
                continue
            key = (d["tk"], int(left // 60))
            pick.setdefault(key, (d["coin"], left, (k["bid"] + k["ask"]) / 2, (pm["bids"][0][0] + pm["offers"][0][0]) / 2))
res = kalshi.results({tk for tk, _ in pick})
rows = [(tk, c, left, km, pmm, 1.0 if res[tk] == "yes" else 0.0) for (tk, _), (c, left, km, pmm) in pick.items()
        if res.get(tk) in ("yes", "no")]
wins = sorted({r[0] for r in rows})
print(f"{len(rows)} readings from {len(wins)} settled windows")

def brier(rs, i):
    return sum((r[i] - r[5]) ** 2 for r in rs) / len(rs)

def boot(rs, n=1000):
    """90% range of Brier(Polymarket) - Brier(Kalshi), resampling whole windows."""
    random.seed(1)
    by = {}
    for r in rs:
        by.setdefault(r[0], []).append(r)
    keys = list(by)
    ds = []
    for _ in range(n):
        s = [r for k in (random.choice(keys) for _ in keys) for r in by[k]]
        ds.append(brier(s, 4) - brier(s, 3))
    ds.sort()
    return ds[int(0.05 * n)], ds[int(0.95 * n)]

gaps = sorted(abs(r[3] - r[4]) for r in rows)
print(f"gap between the mids: median {100 * gaps[len(gaps) // 2]:.1f} pts, 90th percentile {100 * gaps[int(0.9 * len(gaps))]:.1f}, "
      f"2+ pts {sum(g >= 0.02 for g in gaps) / len(gaps):.0%}, 5+ pts {sum(g >= 0.05 for g in gaps) / len(gaps):.1%}")
print("group                         readings  windows  Brier Kalshi  Brier Polymarket  PM - Kalshi [90%]   Kalshi closer")
for name, rs in [("all", rows)] + [(c.upper(), [r for r in rows if r[1] == c]) for c in ("btc", "eth", "sol", "xrp")] + [
        ("mids 2+ pts apart", [r for r in rows if abs(r[3] - r[4]) >= 0.02]),
        ("mids 3+ pts apart", [r for r in rows if abs(r[3] - r[4]) >= 0.03])]:
    if len({r[0] for r in rs}) < 5:
        continue
    lo, hi = boot(rs)
    closer = sum(abs(r[3] - r[5]) < abs(r[4] - r[5]) for r in rs if abs(r[3] - r[4]) > 1e-9)
    diff = sum(abs(r[3] - r[4]) > 1e-9 for r in rs)
    print(f"{name:28}  {len(rs):8}  {len({r[0] for r in rs}):7}  {brier(rs, 3):12.4f}  {brier(rs, 4):16.4f}  "
          f"{brier(rs, 4) - brier(rs, 3):+.4f} [{lo:+.4f}, {hi:+.4f}]  {closer}/{diff}")

# Depth at the best price and the spread, both venues, from every fresh reading with 1-14 min left
from statistics import median
dep = {}
for path in sorted(glob.glob("data/crypto_fast/snapshots_*.jsonl*")):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as f:
        for line in f:
            d = json.loads(line)
            k, pm = d.get("k") or {}, d.get("pm") or {}
            if k.get("bid") is None or k.get("ask") is None or not pm.get("bids") or not pm.get("offers"):
                continue
            if (d.get("k_age") or 99) > 2 or (d.get("pm_age") or 99) > 2 or not 60 <= d["close"] - d["t"] <= 840:
                continue
            x = dep.setdefault(d["coin"], {"k": [], "pm": [], "ks": [], "ps": []})
            x["k"].append(min(k.get("bid_sz") or 0, k.get("ask_sz") or 0))
            x["pm"].append(min(pm["bids"][0][1], pm["offers"][0][1]))
            x["ks"].append(k["ask"] - k["bid"])
            x["ps"].append(pm["offers"][0][0] - pm["bids"][0][0])
print("\ncoin  median shares at the best price (smaller side): Kalshi  Polymarket | median spread: Kalshi  Polymarket")
for c, x in dep.items():
    print(f"{c.upper():4}  {median(x['k']):50.0f}  {median(x['pm']):10.0f} | {100 * median(x['ks']):20.1f}c  {100 * median(x['ps']):9.1f}c")
