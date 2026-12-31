"""Kalshi's game prices around each official-report status change (PLAN.md measures 1-4).

    python3 analyze.py            # fetch what is missing (cached), print the tables, write data/results.json

Kalshi public reads through research/sweep/common.py (shared pacing and cache). Reads only.
"""
import datetime as dt
import json
import math
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "sweep"))
import common as C            # noqa: E402
import events as E            # noqa: E402

OFFS = [-90, -60, -30, -15, -5, -1, 0, 1, 5, 15, 30, 60]       # minutes from T
MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
STAKE = 10.0


def event_ticker(gdate, matchup):
    d = dt.date.fromisoformat(gdate)
    away, home = matchup.split("@")
    return f"KXNBAGAME-{d.year % 100:02d}{MON[d.month - 1]}{d.day:02d}{away}{home}"


def markets():
    return {m["ticker"]: m for m in C.settled("KXNBAGAME")}


def fetch(evs, mk):
    """{market ticker: candles} for the window around every event of each game, cached by common.get."""
    games = {}
    for e in evs:
        t = event_ticker(e["gdate"], e["matchup"]) + "-" + e["team"]
        if t not in mk:
            continue
        lo, hi = games.get(t, (e["T"], e["T"]))
        games[t] = (min(lo, e["T"]), max(hi, e["T"]))
    out = {}
    for i, (t, (lo, hi)) in enumerate(sorted(games.items())):
        a, b = int(lo // 60 * 60 - 95 * 60), int(hi // 60 * 60 + 65 * 60)
        if mk[t].get("_hist"):
            out[t] = C.hist_candles(t, a, b, period=1)
        else:
            out[t] = C.candles([t], a, b, period=1).get(t, [])
        if i % 50 == 0:
            print(f"  candles {i}/{len(games)}", flush=True)
    return out


def quote(cands, t):
    q = C.quote_at(cands, t)
    if not q or q[0] is None or q[1] is None or q[1] - q[0] > 0.06 or q[1] <= q[0] - 1e-9:
        return None
    # a candle with no book change keeps its last quote; one ending more than 30 min before t is too old
    if t - q[2] > 1800:
        return None
    return q[0], q[1]


def fee(n, p):
    return math.ceil(0.07 * n * p * (1 - p) * 100 - 1e-9) / 100


def buy(q_at, q_val, side, won):
    bid, ask = q_at
    p = ask if side == "yes" else 1 - bid
    if not 0.02 <= p <= 0.98:
        return None
    n = int(STAKE // p)
    if n < 1:
        return None
    cost = n * p + fee(n, p)
    vmid = (q_val[0] + q_val[1]) / 2 if q_val else None
    val = None if vmid is None else n * (vmid if side == "yes" else 1 - vmid)
    res = n * (1.0 if won == (side == "yes") else 0.0)
    return {"p": p, "n": n, "cost": cost, "pnl_mid30": None if val is None else val - cost, "pnl_result": res - cost,
            "won": won == (side == "yes")}


def measure(e, cands, result):
    s = 1 if e["type"] == "cleared" else -1
    T = e["T"]
    qs = {o: quote(cands, T + o * 60) for o in OFFS}
    mid = {o: (q[0] + q[1]) / 2 if q else None for o, q in qs.items()}
    r = {**e, "sign": s, "mid": mid, "result": result}
    if mid[0] is None or mid[-60] is None or mid[30] is None:
        return r
    r["before"] = s * (mid[0] - mid[-60])
    r["after"] = s * (mid[30] - mid[0])
    r["after5"] = s * (mid[5] - mid[0]) if mid[5] is not None else None
    r["pre"] = s * (mid[-60] - mid[-90]) if mid[-90] is not None else None
    tot = r["before"] + r["after"]
    r["share_before"] = r["before"] / tot if abs(tot) >= 0.02 else None
    # largest one-minute change of the mid between T-60 and T+30
    best = None
    prev = None
    for m in range(-60, 31):
        q = quote(cands, T + m * 60)
        md = (q[0] + q[1]) / 2 if q else None
        if md is not None and prev is not None:
            d = s * (md - prev)
            if best is None or abs(d) > abs(best[1]):
                best = (m, d)
        prev = md if md is not None else prev
    r["jump"] = best
    if e["type"] in ("ruled out", "cleared") and result in ("yes", "no"):
        side = "yes" if s > 0 else "no"
        won = result == "yes"
        for lag in (1, 5):
            qa = qs.get(lag)
            if qa:
                r[f"buy{lag}"] = buy(qa, qs.get(30), side, won)
    return r


def boot(rows, f, n=2000, seed=11):
    """Mean of f over rows and its 90% range, resampling game days."""
    vals = [(r["gdate"], f(r)) for r in rows if f(r) is not None]
    if not vals:
        return None, None, None, 0
    days = {}
    for d, v in vals:
        days.setdefault(d, []).append(v)
    keys = list(days)
    rnd = random.Random(seed)
    means = []
    for _ in range(n):
        xs = [v for k in (rnd.choice(keys) for _ in keys) for v in days[k]]
        means.append(sum(xs) / len(xs))
    means.sort()
    return sum(v for _, v in vals) / len(vals), means[int(0.05 * n)], means[int(0.95 * n)], len(vals)


def roi(rows, key, val):
    xs = [r[key] for r in rows if r.get(key) and r[key].get(val) is not None]
    if not xs:
        return None
    return sum(x[val] for x in xs) / sum(x["cost"] for x in xs)


def boot_roi(rows, key, val, n=2000, seed=5):
    xs = [(r["gdate"], r[key]) for r in rows if r.get(key) and r[key].get(val) is not None]
    if not xs:
        return None, None, None, 0
    days = {}
    for d, x in xs:
        days.setdefault(d, []).append(x)
    keys = list(days)
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        b = [x for k in (rnd.choice(keys) for _ in keys) for x in days[k]]
        c = sum(x["cost"] for x in b)
        out.append(sum(x[val] for x in b) / c if c else 0)
    out.sort()
    return sum(x[val] for _, x in xs) / sum(x["cost"] for _, x in xs), out[int(0.05 * n)], out[int(0.95 * n)], len(xs)


def pct(x):
    return "—" if x is None else f"{100 * x:+.1f}"


def table(rows, title):
    print(f"\n{title}: {len(rows)} events, {len({r['gdate'] for r in rows})} game days")
    for name, f in (("moved before (pts, toward the news, T-60 to T)", lambda r: r.get("before")),
                    ("moved after (T to T+30)", lambda r: r.get("after")),
                    ("moved after (T to T+5)", lambda r: r.get("after5")),
                    ("control: T-90 to T-60", lambda r: r.get("pre"))):
        m, lo, hi, n = boot(rows, f)
        if n:
            med = st.median([f(r) for r in rows if f(r) is not None])
            print(f"  {name:50s} mean {pct(m)} [{pct(lo)}, {pct(hi)}], median {pct(med)}, n {n}")
    sb = [r["share_before"] for r in rows if r.get("share_before") is not None]
    if sb:
        print(f"  share of the move done before T (total 2+ pts): median {100 * st.median(sb):.0f}%, "
              f"over 90% in {sum(x > 0.9 for x in sb)} of {len(sb)}, under 50% in {sum(x < 0.5 for x in sb)}")
    j = [r["jump"][0] for r in rows if r.get("jump") and abs(r["jump"][1]) >= 0.02 and r["jump"][1] > 0]
    if j:
        print(f"  largest one-minute move toward the news (2+ pts, {len(j)} events): before T in "
              f"{sum(x <= 0 for x in j)}, within 5 min after in {sum(0 < x <= 5 for x in j)}, later "
              f"{sum(x > 5 for x in j)}; median minute {st.median(j):+.0f}")
    for lag in (1, 5):
        for val, lab in (("pnl_mid30", "valued at the mid 30 min later"), ("pnl_result", "at the result")):
            m, lo, hi, n = boot_roi(rows, f"buy{lag}", val)
            if n:
                extra = ""
                if val == "pnl_result":
                    xs = [r[f"buy{lag}"] for r in rows if r.get(f"buy{lag}")]
                    extra = f", won {sum(x['won'] for x in xs)} vs priced {sum(x['p'] for x in xs):.1f}"
                print(f"  buy {lag} min after, {lab:32s} {pct(m)}% [{pct(lo)}, {pct(hi)}], n {n}{extra}")


def main():
    ev = E.main_events(E.events())
    mk = markets()
    print(f"{len(ev)} events in the test; fetching Kalshi candles", flush=True)
    cands = fetch(ev, mk)
    rows = []
    for e in ev:
        t = event_ticker(e["gdate"], e["matchup"]) + "-" + e["team"]
        if t in cands:
            rows.append(measure(e, cands[t], mk[t].get("result")))
    ok = [r for r in rows if r.get("after") is not None]
    print(f"{len(rows)} with a Kalshi market, {len(ok)} with quotes at T-60, T and T+30")
    table(ok, "All events")
    for t in ("ruled out", "cleared", "doubt"):
        table([r for r in ok if r["type"] == t], t)
    table([r for r in ok if r["type"] == "ruled out" and r["mins"] >= 30], "ruled out, 30+ min players")
    table([r for r in ok if r["type"] == "ruled out" and r["mins"] < 30], "ruled out, 24-30 min players")
    for lo, hi in ((0, 1), (1, 3), (3, 8)):
        table([r for r in ok if r["type"] == "ruled out" and lo * 3600 <= r["tip"] - r["T"] < hi * 3600],
              f"ruled out, posted {lo}-{hi} h before tip")
    with open(os.path.join(HERE, "data", "results.json"), "w") as f:
        json.dump(rows, f)


if __name__ == "__main__":
    main()
