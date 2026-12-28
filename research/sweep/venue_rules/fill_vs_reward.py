"""Would a resting bid at the top of the book in Kalshi markets that paid liquidity rewards have earned more in rewards
than it lost to the traders who filled it? Same fill logic as research/tennis/fill_sim.py, plus the reward.

For a sample of settled markets of a series that had liquidity programs (programs.json): every 24 h while a program
was running, post one contract at the best YES bid and one at the best NO bid (= 1 - YES ask) from the hourly candle,
and hold it for up to 24 h (or to the program's end or the market's close). Filled: a later trade printed at or through
the bid ("at or through", optimistic: the queue ahead may not have cleared) or strictly through it ("through", sure:
price priority means a resting bid fills before anyone trades below it), plus a queue model (fill_q{Q}: Q contracts
rest ahead of us at our price, so we fill once more than Q have traded at our price, or at the first trade through
it; public data do not show the queue, so Q = 0 / 100 / 500 / 2000 bracket it). A filled contract is valued at settlement
(no maker fee on these series; checked in series.json). While it rests, it earns the reward for each hour:
    R_day / 24 / 2 x 0.5^(ticks the best bid has moved above our price) / D
where D is the side's weighted qualifying size (contracts) at the time, which public data do not record historically.
So the script reports G = the reward per posted contract times D, and the break-even D* = G / loss: the reward beats
the fills only where the side's weighted qualifying size is under D*. lip_now.json gives today's D for comparison.
Our price measured against the best bid, not the (lower or equal) reference price: the credit is a lower bound.

Reads only. Run from the project folder:  python3 research/sweep/venue_rules/fill_vs_reward.py SERIES [N]"""
import collections
import gzip
import json
import os
import random
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
H = 24 * 3600
STEP = 24 * 3600
QUEUES = (0, 100, 500, 2000)     # contracts assumed resting ahead of us at our price (q0 = "at or through")


def trades(m, t0, t1, max_pages=40):
    path = "/historical/trades" if m.get("_hist") else "/markets/trades"
    out, cur = [], None
    for _ in range(max_pages):
        d = K.kalshi(path, ticker=m["ticker"], min_ts=int(t0), max_ts=int(t1), limit=1000, cursor=cur)
        out += d.get("trades", [])
        cur = d.get("cursor")
        if not cur or not d.get("trades"):
            break
    return sorted((K.ts(x["created_time"]), float(x["yes_price_dollars"]), float(x.get("count_fp") or 0)) for x in out)


def quotes(m, t0, t1):
    if m.get("_hist"):
        cs = K.hist_candles(m["ticker"], t0, t1, 60)
    else:
        cs = K.candles([m["ticker"]], t0, t1, 60).get(m["ticker"], [])
    q = {}
    for c in cs:
        b, a = K._px(c, "yes_bid"), K._px(c, "yes_ask")
        if b is not None and a is not None:
            q[c["end_period_ts"]] = (b, a)
    return q


def run(series, n, seed=3):
    progs = json.load(gzip.open(os.path.join(HERE, "programs.json.gz"), "rt"))
    by = collections.defaultdict(list)
    for p in progs:
        if p["incentive_type"] == "liquidity" and p.get("series_ticker") == series and p["_status"] in ("paid_out", "closed"):
            by[p["market_ticker"]].append((K.ts(p["start_date"]), K.ts(p["end_date"]),
                                           p["period_reward"] / 1e4 / max((K.ts(p["end_date"]) - K.ts(p["start_date"])) / 86400, 1 / 24)))
    ms = [m for m in K.settled(series, ttl=24 * 3600) if m["ticker"] in by and m.get("result") in ("yes", "no")]
    rnd = random.Random(seed)
    sample = rnd.sample(ms, min(n, len(ms)))
    print(f"{series}: {len(ms)} settled markets with programs; sampling {len(sample)}", flush=True)
    rows = []
    for i, m in enumerate(sample):
        close = K.ts(m["close_time"])
        win = sorted((s, min(e, close), r) for s, e, r in by[m["ticker"]] if s < close)
        if not win:
            continue
        t0, t1 = win[0][0], max(e for _, e, _ in win)
        try:
            q = quotes(m, t0 - 3600, t1)
            tr = trades(m, t0, t1 + H)
        except Exception as e:  # noqa: BLE001
            print("  skip", m["ticker"], e)
            continue
        hours = sorted(q)
        if not hours:
            continue
        yes = 1.0 if m["result"] == "yes" else 0.0

        def rate(t):
            return sum(r for s, e, r in win if s <= t < e)

        def quote(t):
            ks = [h for h in hours if h <= t]
            return q[ks[-1]] if ks else None

        first = next((h for h in hours if h >= t0), None)
        if first is None:
            continue
        t = first
        while t < t1:
            qt = quote(t)
            if qt and 0 < qt[0] < qt[1] < 1 and rate(t) > 0 and qt[1] - qt[0] <= 0.25:
                b, a = qt
                end = min(t + H, t1, close)
                for side, px in (("YES", b), ("NO", round(1 - a, 4))):
                    if side == "YES":
                        f_opt = next((x for x in tr if t < x[0] <= end and x[1] <= px + 1e-9), None)
                        f_cons = next((x for x in tr if t < x[0] <= end and x[1] < px - 1e-9), None)
                    else:
                        f_opt = next((x for x in tr if t < x[0] <= end and x[1] >= a - 1e-9), None)
                        f_cons = next((x for x in tr if t < x[0] <= end and x[1] > a + 1e-9), None)
                    win_v = yes if side == "YES" else 1 - yes

                    def credit(until):
                        g, h = 0.0, t
                        while h < until:
                            qq = quote(h)
                            best = (qq[0] if side == "YES" else 1 - qq[1]) if qq else px
                            ticks = max(0, round((best - px) / 0.01))
                            dt = min(3600, until - h)
                            g += rate(h) / 86400 * dt / 2 * 0.5 ** ticks
                            h += 3600
                        return g

                    row = dict(series=series, ticker=m["ticker"], event=m["event_ticker"], t=t, side=side, price=px,
                               win=win_v, rest_h=(end - t) / 3600,
                               fill_opt=f_opt is not None, fill_cons=f_cons is not None,
                               G_opt=credit(f_opt[0] if f_opt else end), G_cons=credit(f_cons[0] if f_cons else end),
                               G_nofill=credit(end))
                    # queue model: Q contracts rest ahead of us at our price; we fill once more than Q have traded at
                    # our price or better for the bid, or at the first trade through it (price priority)
                    at = [x for x in tr if t < x[0] <= end and (x[1] <= px + 1e-9 if side == "YES" else x[1] >= a - 1e-9)]
                    for Q in QUEUES:
                        cum, fq = 0.0, None
                        for x in at:
                            through = x[1] < px - 1e-9 if side == "YES" else x[1] > a + 1e-9
                            cum += x[2]
                            if through or cum > Q:
                                fq = x
                                break
                        row[f"fill_q{Q}"] = fq is not None
                        row[f"G_q{Q}"] = credit(fq[0] if fq else end)
                    rows.append(row)
            t += STEP
        if i % 25 == 24:
            print(f"  {i + 1} markets, {len(rows)} posted bids", flush=True)
    with open(os.path.join(HERE, f"fill_vs_reward_{series}.json"), "w") as f:
        json.dump(rows, f)
    return rows


def boot(rows, fn, n=1000, seed=5):
    g = collections.defaultdict(list)
    for r in rows:
        g[r["event"]].append(r)
    keys = list(g)
    rnd = random.Random(seed)
    v = sorted(fn([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]) for _ in range(n))
    return v[int(.05 * n)], v[int(.95 * n) - 1]


def report(series, rows, lip=None):
    lines = [f"== {series}: {len(rows)} posted one-contract bids, {len({r['ticker'] for r in rows})} markets, "
             f"{len({r['event'] for r in rows})} events"]
    if not rows:
        return "\n".join(lines)
    for mode in ("opt", "cons"):
        f = [r for r in rows if r["fill_" + mode]]
        pnl = lambda rs: sum((r["win"] - r["price"]) for r in rs if r["fill_" + mode]) / len(rs)   # $ per posted contract
        G = lambda rs: sum(r["G_" + mode] for r in rs) / len(rs)
        loss = -pnl(rows)
        lo, hi = boot(rows, pnl)
        fr = len(f) / len(rows)
        ret_f = sum(r["win"] - r["price"] for r in f) / max(sum(r["price"] for r in f), 1e-9)
        dstar = G(rows) / loss if loss > 0 else float("inf")
        bl, bh = boot(rows, lambda rs: G(rs) / max(-pnl(rs), 1e-9))
        lines.append(f"  fill = trade {'at or through' if mode == 'opt' else 'through'} the bid: filled {fr:.0%}; "
                     f"filled bids returned {100 * ret_f:+.1f}% at settlement; fills made {100 * pnl(rows):+.2f}c per posted contract "
                     f"[90%: {100 * lo:+.2f}, {100 * hi:+.2f}]")
        lines.append(f"      reward x D per posted contract G = {G(rows):.2f} $-contracts; break-even weighted size D* = {dstar:,.0f} "
                     f"contracts [90%: {bl:,.0f}, {bh:,.0f}] (reward beats fills only if the side's D is below this)")
    allfill = sum(r["win"] - r["price"] for r in rows) / sum(r["price"] for r in rows)
    lines.append(f"  if every bid had filled: {100 * allfill:+.1f}% (the usual upper bound); avg price {sum(r['price'] for r in rows) / len(rows):.3f}")
    for lo_, hi_ in ((0, .1), (.1, .35), (.35, .65), (.65, .9), (.9, 1)):
        rs = [r for r in rows if lo_ <= r["price"] < hi_]
        if len(rs) < 20:
            continue
        f = [r for r in rs if r["fill_cons"]]
        loss = -sum(r["win"] - r["price"] for r in f) / len(rs)
        G = sum(r["G_cons"] for r in rs) / len(rs)
        lines.append(f"    price {lo_:.2f}-{hi_:.2f}: n {len(rs):4}, filled (through) {len(f) / len(rs):4.0%}, fills "
                     f"{-100 * loss:+.2f}c/posted, D* {G / loss if loss > 0 else float('inf'):,.0f}")
    if lip:
        cur = [r for r in lip if r.get("series") == series and "err" not in r]
        if cur:
            Ds = sorted(r[s]["D"] for r in cur if r["both"] for s in ("yes", "no"))
            both = sum(r["both"] for r in cur)
            lines.append(f"  today's books ({len(cur)} markets sampled): both sides at target in {both}; "
                         f"weighted size D median {Ds[len(Ds) // 2] if Ds else float('nan'):,.0f} (min {Ds[0] if Ds else float('nan'):,.0f}, max {Ds[-1] if Ds else float('nan'):,.0f})")
    return "\n".join(lines)


if __name__ == "__main__":
    series = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    path = os.path.join(HERE, f"fill_vs_reward_{series}.json")
    rows = json.load(open(path)) if (len(sys.argv) > 3 and sys.argv[3] == "report") else run(series, n)
    lip, seen = [], set()
    for name in ("lip_now_series.json", "lip_now.json"):     # today's books; the per-series sample first
        lp = os.path.join(HERE, name)
        if os.path.exists(lp):
            for r in json.load(open(lp)):
                if r["ticker"] not in seen:
                    seen.add(r["ticker"])
                    lip.append(r)
    print(report(series, rows, lip or None))
