"""Fast recorder's paper trades (live feeds, 22:31 ET 12-24 onward), by coin: wins against what Kalshi's and Polymarket's
prices expected, and the return on a $10 buy (API fee) made at the signal and 0.1 / 0.25 / 0.5 / 1 s later.
Signals from a stale Kalshi book (snapshot k_age > 2 s at the signal, the 03:20-04:25 ET sleep) are left out."""
import json, random, sys
from collections import defaultdict
sys.path.insert(0, ".")
from bot import crossfast as F

rows = [r for r in F.load(F.PATH) if r["status"] in ("won", "lost")]
kage = {}
for line in open("data/crypto_fast/snapshots_20261225.jsonl"):
    d = json.loads(line)
    kage.setdefault(d["tk"], []).append((d["t"], d.get("k_age")))
def stale(r):
    xs = [a for t, a in kage.get(r["tk"], []) if abs(t - r["t_signal"]) <= 0.06 and a is not None]
    return bool(xs) and max(xs) > 2
dropped = [r for r in rows if stale(r)]
rows = [r for r in rows if not stale(r)]
print(f"{len(rows)} settled paper trades ({len(dropped)} stale-book ones left out)")

DELAYS = ("0", "0.1", "0.25", "0.5", "1")
def roi(rs, d):
    xs = [r["pnl"][d] for r in rs if d in r.get("pnl", {})]
    return (sum(x["api"] for x in xs) / sum(x["api_cost"] for x in xs)) if xs else None
def ci(rs, d, n=2000):
    random.seed(1)
    xs = [r for r in rs if d in r.get("pnl", {})]
    if len(xs) < 5:
        return None
    bs = sorted(roi([random.choice(xs) for _ in xs], d) for _ in range(n))
    return bs[int(0.05 * n)], bs[int(0.95 * n)]

groups = defaultdict(list)
for r in rows:
    groups[r["coin"]].append(r)
groups["all"] = rows
print("coin  trades  won  Kalshi-exp  PM-exp | return at  0 s   0.1 s  0.25 s  0.5 s   1 s  | 0.25 s 90% range")
for c in ("btc", "eth", "sol", "xrp", "all"):
    rs = groups[c]
    if not rs:
        continue
    won = sum(r["won"] for r in rs)
    kexp = sum(r["k_mid"] if r["side"] == "up" else 1 - r["k_mid"] for r in rs)
    pexp = sum(r["pm_mid"] if r["side"] == "up" else 1 - r["pm_mid"] for r in rs)
    rr = "  ".join(f"{100 * roi(rs, d):+5.0f}%" if roi(rs, d) is not None else "    - " for d in DELAYS)
    c25 = ci(rs, "0.25")
    print(f"{c:4}  {len(rs):6}  {won:3}  {kexp:9.1f}  {pexp:6.1f} |          {rr} | "
          + (f"{100 * c25[0]:+.0f}% to {100 * c25[1]:+.0f}%" if c25 else "-"))
