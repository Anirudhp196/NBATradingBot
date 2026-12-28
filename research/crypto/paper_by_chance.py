"""Fast recorder's paper trades split by Kalshi's chance for the side bought and by time left in the window (owner's
question 2026-12-25: are the losers mostly the long shots, coin flips and early-window bets?). Same trades and return
as paper_by_coin.py: $10 walked book, API fee, bought at the signal and 0.1 / 0.25 / 0.5 / 1 s later; stale-book
signals left out. Run from the project folder."""
import json, random, sys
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
rows = [r for r in rows if not stale(r)]
def kp(r): return r["k_mid"] if r["side"] == "up" else 1 - r["k_mid"]
def pp(r): return r["pm_mid"] if r["side"] == "up" else 1 - r["pm_mid"]

DELAYS = ("0", "0.1", "0.25", "0.5", "1")
def roi(rs, d):
    xs = [r["pnl"][d] for r in rs if d in r.get("pnl", {})]
    c = sum(x["api_cost"] for x in xs)
    return sum(x["api"] for x in xs) / c if c else None
def ci(rs, d, n=2000):
    random.seed(1)
    xs = [r for r in rs if d in r.get("pnl", {})]
    if len(xs) < 5: return None
    bs = sorted(v for v in (roi([random.choice(xs) for _ in xs], d) for _ in range(n)) if v is not None)
    return bs[int(0.05 * len(bs))], bs[int(0.95 * len(bs))]

def table(title, groups):
    print(f"\n{title}")
    print("group                 trades  won  Kalshi-exp  PM-exp | return at  0 s   0.1 s  0.25 s  0.5 s   1 s  | 0.25 s 90% range")
    for name, rs in groups:
        if not rs: continue
        rr = "  ".join(f"{100 * roi(rs, d):+5.0f}%" if roi(rs, d) is not None else "    - " for d in DELAYS)
        c = ci(rs, "0.25")
        print(f"{name:20}  {len(rs):6}  {sum(r['won'] for r in rs):3}  {sum(map(kp, rs)):9.1f}  {sum(map(pp, rs)):6.1f} |          {rr} | "
              + (f"{100 * c[0]:+.0f}% to {100 * c[1]:+.0f}%" if c else "-"))

print(f"{len(rows)} settled paper trades")
table("By Kalshi's chance for the side bought", [
    ("under 30%", [r for r in rows if kp(r) < 0.30]),
    ("30-45%", [r for r in rows if 0.30 <= kp(r) < 0.45]),
    ("45-55% (coin flip)", [r for r in rows if 0.45 <= kp(r) < 0.55]),
    ("55-70%", [r for r in rows if 0.55 <= kp(r) < 0.70]),
    ("70% and up", [r for r in rows if kp(r) >= 0.70]),
    ("all", rows)])
table("By time left", [
    ("10-14 min", [r for r in rows if r["left_s"] >= 600]),
    ("5-10 min", [r for r in rows if 300 <= r["left_s"] < 600]),
    ("1-5 min", [r for r in rows if r["left_s"] < 300])])
fav = [r for r in rows if kp(r) >= 0.70]
table("Owner's cut: 70%+ and the last 5 min, against the rest", [
    ("70%+, 1-5 min left", [r for r in fav if r["left_s"] < 300]),
    ("70%+, 5+ min left", [r for r in fav if r["left_s"] >= 300]),
    ("55%+, 1-5 min left", [r for r in rows if kp(r) >= 0.55 and r["left_s"] < 300]),
    ("everything else", [r for r in rows if not (kp(r) >= 0.70 and r["left_s"] < 300)])])

# The wins above are noisy (a few lucky results swing a bucket). Less noisy: what each 0.25 s fill was worth at
# Kalshi's price (shares x Kalshi's chance - cost), at the signal, at the fill, and 10 s and 60 s after the signal.
import bisect
K = {}
for line in open("data/crypto_fast/snapshots_20261225.jsonl"):
    d = json.loads(line); k = d.get("k") or {}
    if k.get("bid") is not None and k.get("ask") is not None:
        K.setdefault(d["tk"], []).append((d["t"], (k["bid"] + k["ask"]) / 2))
for v in K.values(): v.sort()
def k_at(r, t):
    xs = K.get(r["tk"], []); i = bisect.bisect_left(xs, (t,))
    best = min((xs[j] for j in (i - 1, i) if 0 <= j < len(xs)), key=lambda x: abs(x[0] - t), default=None)
    if best is None or abs(best[0] - t) > 1.5: return None
    return best[1] if r["side"] == "up" else 1 - best[1]
def worth(rs, d="0.25", when=None):
    v = c = 0
    for r in rs:
        f, p = r["fills"].get(d), r["pnl"].get(d)
        if not f or not p: continue
        ch = kp(r) if when is None else k_at(r, f["t"] if when == "fill" else r["t_signal"] + when)
        if ch is None: continue
        v += f["shares"] * ch - p["api_cost"]; c += p["api_cost"]
    return v / c if c else None
print("\nWorth of the 0.25 s fill at Kalshi's chance (return), measured at: signal / fill / +10 s / +60 s")
for name, rs in [("under 45%", [r for r in rows if kp(r) < 0.45]), ("45-70%", [r for r in rows if 0.45 <= kp(r) < 0.70]),
                 ("70% and up", [r for r in rows if kp(r) >= 0.70]), ("all", rows)]:
    print(f"{name:12} {len(rs):4}  " + "  ".join(f"{100 * w:+5.1f}%" if w is not None else "   -  "
          for w in (worth(rs), worth(rs, when="fill"), worth(rs, when=10), worth(rs, when=60))))
