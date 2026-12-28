"""Was our Kalshi book current at each past real order and simulated try? Kalshi's public trade prints within 1 s of
the signal against our recorded Kalshi Up mid and Polymarket's. Reads only (public /markets/trades, paced).
verdict: "stale" = Kalshi printed over 3 pts from our Kalshi mid and nearer Polymarket's; "real" = within 2 pts.
Writes research/crypto/stale_kalshi_check.json (one row per signal). Run 2026-12-28 (CLAUDE.md §2)."""
import json, os, sys, time, math, statistics, collections, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from bot import net
B = "https://api.elections.kalshi.com/trade-api/v2"

def ts(t):
    return dt.datetime.fromisoformat(t["created_time"].replace("Z", "+00:00")).timestamp()

def prints(tk, t):
    a, b = math.floor(t) - 1, math.ceil(t) + 1
    out, cur = [], ""
    for _ in range(5):
        d = net.get_json(f"{B}/markets/trades?ticker={tk}&min_ts={a}&max_ts={b}&limit=1000" + (f"&cursor={cur}" if cur else ""), ttl=30 * 86400)
        out += d.get("trades", [])
        cur = d.get("cursor")
        time.sleep(0.35)
        if not cur:
            break
    return [float(x["yes_price_dollars"]) for x in out if abs(ts(x) - t) <= 1.0]

def verdict(med, k, p):
    if med is None:
        return "no prints"
    if abs(med - k) <= 0.02:
        return "real"
    if abs(med - k) > 0.03 and abs(med - p) < abs(med - k):
        return "stale"
    return "unclear"

recs = []
sim = json.load(open(f"{ROOT}/data/crypto_fast/sim.json"))
for s in sim:
    if s.get("k_up0") is None or s.get("state") in (None, "no data"):
        continue
    k_up = s["k_up0"]
    # pm_p is Polymarket's price for the side bought; Kalshi's for the side is kalshi_p
    pm_up = s["pm_p"] if s["side"] == "up" else 1 - s["pm_p"]
    recs.append({"src": "sim", "tk": s["tk"], "t": s["t_signal"], "k": k_up, "p": pm_up, "side": s["side"],
                 "filled": s.get("state") == "filled", "won": s.get("won"), "kp": s.get("kalshi_p")})
lt = {}
for l in open(f"{ROOT}/data/crypto_fast/live_timing.jsonl"):
    r = json.loads(l)
    lt[r.get("client_id")] = r                       # a later line corrects an earlier one
for r in lt.values():
    if r.get("k0") is None:
        continue
    recs.append({"src": "real", "tk": r["tk"], "t": r["t_signal"], "k": r["k0"], "p": r["pm0"], "side": r["side"],
                 "filled": (r.get("filled") or 0) > 0, "won": None, "kp": r["k0"] if r["side"] == "up" else 1 - r["k0"]})
print(len(recs), "records", collections.Counter(x["src"] for x in recs), flush=True)
for i, x in enumerate(recs):
    try:
        ps = prints(x["tk"], x["t"])
    except Exception as e:
        ps = None
        print("fetch failed", x["tk"], type(e).__name__, flush=True)
    x["n_prints"] = len(ps) if ps is not None else None
    x["med"] = statistics.median(ps) if ps else None
    x["verdict"] = verdict(x["med"], x["k"], x["p"]) if ps is not None else "fetch failed"
    if i % 100 == 0:
        print(i, "done", flush=True)
json.dump(recs, open(f"{ROOT}/research/crypto/stale_kalshi_check.json", "w"))
print("saved", flush=True)
