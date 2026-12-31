"""Second-by-second: how soon after an official report is posted does Kalshi's price move, and what would a buyer
reading the report x seconds after posting have paid? (A closer look added 2026-12-30 after analyze.py showed that
the largest one-minute move often falls in the minute the report is posted: found after looking, not in PLAN.md.)

For each test event whose mid moved 2+ pts toward the news from T-1 min to T+5 min: Kalshi's trade prints from T-5 min
to T+5 min (`/markets/trades`, `/historical/trades` before the cutoff). "Paid at T+x" = the first trade at or after
T+x whose taker bought the side the news favours (his team's NO when ruled out, YES when cleared), a stand-in for the
ask then. Edge = the mid 5 min after T for that side − the price paid − the taker fee 0.07·p·(1−p).

    python3 timing.py [--all]      # --all: every test event, the version a rule could trade
"""
import json
import math
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "sweep"))
import common as C            # noqa: E402
import analyze as A           # noqa: E402

LAGS = [0, 2, 5, 10, 20, 30, 60, 120]
ALL = "--all" in sys.argv          # every test event, not only those that moved (what a rule could actually do)


def trades(ticker, lo, hi, hist):
    path = "/historical/trades" if hist else "/markets/trades"
    out, cur = [], None
    while True:
        d = C.kalshi(path, ticker=ticker, min_ts=int(lo), max_ts=int(hi), limit=1000, cursor=cur)
        out += d.get("trades", [])
        cur = d.get("cursor")
        if not cur or not d.get("trades"):
            break
    for t in out:
        t["ts"] = C.ts(t["created_time"])
        t["yes"] = float(t["yes_price_dollars"])
    return sorted(out, key=lambda t: t["ts"])


def fee(p):
    return 0.07 * p * (1 - p)


def main():
    rows = json.load(open(os.path.join(HERE, "data", "results.json")))
    mk = A.markets()
    sel = []
    for r in rows:
        m = r.get("mid") or {}
        a, b = m.get("-1"), m.get("5")
        if a is None or b is None or r["type"] not in ("ruled out", "cleared", "doubt"):
            continue
        if ALL or r["sign"] * (b - a) >= 0.02:
            sel.append(r)
    print(f"{len(sel)} events" + ("" if ALL else " whose mid moved 2+ pts toward the news from T-1 to T+5 min"))
    out = []
    for i, r in enumerate(sel):
        t = A.event_ticker(r["gdate"], r["matchup"]) + "-" + r["team"]
        T = r["T"]
        tr = trades(t, T - 300, T + 300, mk[t].get("_hist"))
        s = r["sign"]
        p0, p1 = r["mid"]["-1"], r["mid"]["5"]
        half = p0 + 0.5 * (p1 - p0)
        # first trade after T-60 at or past halfway toward the eventual price
        cross = next((x["ts"] - T for x in tr if x["ts"] >= T - 60 and s * (x["yes"] - half) >= 0), None)
        want = "yes" if s > 0 else "no"
        paid = {}
        for lag in LAGS:
            x = next((x for x in tr if x["ts"] >= T + lag and x.get("taker_side") == want), None)
            if x:
                p = x["yes"] if want == "yes" else 1 - x["yes"]
                worth = p1 if want == "yes" else 1 - p1
                paid[lag] = {"p": p, "edge": worth - p - fee(p), "at": x["ts"] - T}
        out.append({**{k: r[k] for k in ("gdate", "matchup", "team", "player", "type", "slot", "T", "mins")},
                    "move": s * (p1 - p0), "cross_s": cross, "paid": paid, "n_trades": len(tr)})
        if i % 25 == 0:
            print(f"  {i}/{len(sel)}", flush=True)
    json.dump(out, open(os.path.join(HERE, "data", "timing_all.json" if ALL else "timing.json"), "w"))
    cs = [o["cross_s"] for o in out if o["cross_s"] is not None]
    print(f"\nmove T-1 to T+5 min: median {100 * st.median(o['move'] for o in out):.1f} pts")
    print(f"first trade halfway to the new price, seconds after posting (n {len(cs)}): "
          f"before posting {sum(c < 0 for c in cs)}, 0-5 s {sum(0 <= c < 5 for c in cs)}, 5-10 s "
          f"{sum(5 <= c < 10 for c in cs)}, 10-30 s {sum(10 <= c < 30 for c in cs)}, 30-60 s "
          f"{sum(30 <= c < 60 for c in cs)}, 60 s+ {sum(c >= 60 for c in cs)}; median {st.median(cs):.1f} s")
    print("\nbuying the news side at the first taker trade x s after posting, against the mid 5 min later, after the fee:")
    for lag in LAGS:
        e = [o["paid"][lag]["edge"] for o in out if lag in o["paid"]]
        if e:
            print(f"  +{lag:3d} s: mean {100 * sum(e) / len(e):+.1f} pts, median {100 * st.median(e):+.1f}, "
                  f"positive in {sum(x > 0 for x in e)} of {len(e)}")
    for typ in ("ruled out", "cleared", "doubt"):
        sub = [o for o in out if o["type"] == typ]
        c2 = [o["cross_s"] for o in sub if o["cross_s"] is not None]
        e10 = [o["paid"][10]["edge"] for o in sub if 10 in o["paid"]]
        if c2:
            print(f"  {typ}: n {len(sub)}, halfway median {st.median(c2):.1f} s, edge buying at +10 s "
                  f"{100 * sum(e10) / max(1, len(e10)):+.1f} pts (n {len(e10)})")


if __name__ == "__main__":
    main()
