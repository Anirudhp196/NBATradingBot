"""Finance sweep analysis of one Kalshi series (2026-12-25): price bands, near-certain strikes, realistic resting bids,
and a volatility model from the underlying's own recent prices, scored against Kalshi's price on the same quotes.

Usage (from the project folder; needs fetch.py and underlying.py output):
  python3 research/sweep/finance/analyze.py SERIES UNDERLYING MODE H1,H2,...
    MODE 15m     one up/down market per 15-minute window (strike = the opening price)
    MODE strike  many strikes per event (above / below / between), settled on the underlying at the close
    H            horizons in minutes before close (the quote is the last 1-minute candle ending at or before then)
Writes research/sweep/finance/out/SERIES.txt and SERIES.json.

Method notes
- Quote: YES bid / ask of the last 1-minute candle ending at or before close - H, within the market's life (and, for
  MODE strike, within the downloaded span before close). Spread <= 6 cents (common.legs); drops are counted.
- Bootstrap groups are whole ET trading days (all strikes and windows of a day move together), not single events.
- Model: lognormal, no drift. sigma per minute from the last 2 hours of returns between consecutive bars before the
  quote (overnight gaps skipped); tau = minutes to close. UNDERLYING NAME uses 5-minute bars (60 days); NAME:1m uses
  Yahoo 1-minute bars (last ~29 days only; output SERIES_1m.*, whose price tables duplicate the main run's). MODE 15m: P(up) =
  Phi(ln(S_t / S_open) / (sigma sqrt(tau))) with S from the free 5-minute bars (so only horizons on a 5-minute grid).
  MODE strike: S_t is shifted by the median (settlement value - bar close at the close) of the previous 5 settled
  events (the level gap between the free source and Kalshi's settlement source); P(above K) = Phi(ln(S_t/K)/(sigma
  sqrt(tau))). The free sources are proxies (futures for spot commodities, Coinbase for CF Benchmarks indices).
- Realistic resting bid: a YES bid at the quote's bid counts as filled only if a later trade before close printed
  strictly below it (1 cent or more); a NO bid (= selling YES at the ask) only if a later trade printed strictly
  above the ask. Filled bids held to settlement, no fee (makers pay none on these series). Unfilled = no trade.
"""
import gzip
import json
import math
import os
import random
import statistics as st
import sys
import datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K  # noqa: E402
from fetch import et_hour, load  # noqa: E402

DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "out")
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
SIG_MIN = 120      # trailing volatility window, minutes


def et_day(t):
    u = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    h = et_hour(t)
    off = (u.hour - h) % 24
    return (u - dt.timedelta(hours=off)).strftime("%Y-%m-%d")


def load_u(name):
    """NAME = 5-minute bars (bar end -> close); NAME:1m = Yahoo 1-minute bars (last ~29 days only)."""
    if name.endswith(":1m"):
        with gzip.open(os.path.join(DATA, f"u_{name[:-3]}_1m.json.gz"), "rt") as fh:
            d = json.load(fh)
        return {t + 60: c for t, c in zip(d["t"], d["c"])}, 60
    with gzip.open(os.path.join(DATA, f"u_{name}_5m.json.gz"), "rt") as fh:
        d = json.load(fh)
    return {t: c for t, c in zip(d["t"], d["c"]) if t % 300 == 0}, 300


class Under:
    def __init__(self, name):
        self.p, self.res = load_u(name)
        self.ts = sorted(self.p)
        self.n = SIG_MIN * 60 // self.res          # bars in the trailing volatility window

    def at(self, t):
        return self.p.get(t)

    def covers(self, t):
        return bool(self.ts) and self.ts[0] + 3 * 86400 <= t <= self.ts[-1]

    def sigma(self, t):
        """Per-minute sd of log returns from the last SIG_MIN minutes of consecutive bars ending at or before t."""
        import bisect
        i = bisect.bisect_right(self.ts, t) - 1
        rs = []
        while i > 0 and len(rs) < self.n:
            a, b = self.ts[i - 1], self.ts[i]
            if b - a == self.res:
                rs.append(math.log(self.p[b] / self.p[a]))
            i -= 1
            if t - self.ts[i] > 5 * 86400:
                break
        if len(rs) < self.n // 2:
            return None
        return st.pstdev(rs) / math.sqrt(self.res / 60) or None


def quote(cands, t, lo):
    """(bid, ask) of the last candle ending in [lo, t]."""
    best = None
    for c in cands:
        if lo <= c[0] <= t:
            best = c
        elif c[0] > t:
            break
    return (best[1], best[2]) if best else None


def later_trades(cands, t, T, close_only=False):
    """Lowest and highest trade after t (minute lows/highs; close_only: each minute's last trade only, the only
    trade price KXGOLD15M's download kept, so that series can be compared with the others)."""
    lows, highs = [], []
    for c in cands:
        if t < c[0] <= T and c[4] and c[3] is not None:
            lo = c[5] if len(c) > 5 and c[5] is not None and not close_only else c[3]
            hi = c[6] if len(c) > 6 and c[6] is not None and not close_only else c[3]
            lows.append(lo)
            highs.append(hi)
    return (min(lows) if lows else None), (max(highs) if highs else None)


def boot_mean(vals_by_group, it=1000, seed=3):
    keys = list(vals_by_group)
    rnd = random.Random(seed)
    sims = []
    for _ in range(it):
        s = n = 0.0
        for k in rnd.choices(keys, k=len(keys)):
            v = vals_by_group[k]
            s += sum(v)
            n += len(v)
        if n:
            sims.append(s / n)
    sims.sort()
    return sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1]


def roi_ci(trades, it=1000, seed=5):
    """trades: list of (group, cost, payout). Return on cost and its 90% range resampling groups."""
    if not trades:
        return None
    g = defaultdict(list)
    for k, c, p in trades:
        g[k].append((c, p))
    keys = list(g)
    tot = lambda rows: (sum(p for c, p in rows) - sum(c for c, p in rows)) / sum(c for c, p in rows)
    rnd = random.Random(seed)
    sims = sorted(tot([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]) for _ in range(it))
    allr = [r for k in keys for r in g[k]]
    return dict(n=len(allr), groups=len(keys), roi=tot(allr), ci=(sims[int(0.05 * it)], sims[int(0.95 * it) - 1]))


def fmt_roi(r):
    if not r:
        return "n=0"
    return f"n={r['n']:5} days={r['groups']:3} return {100 * r['roi']:+6.1f}% [{100 * r['ci'][0]:+6.1f}, {100 * r['ci'][1]:+6.1f}]"


def model_p(m, t, U, mode, basis):
    tau = (m["c"] - t) / 60
    sg = U.sigma(t)
    s_t = U.at(t)
    if sg is None or s_t is None or tau <= 0:
        return None
    sd = sg * math.sqrt(tau)
    if mode == "15m":
        s_o = U.at(m["o"])
        if s_o is None:
            return None
        return Phi(math.log(s_t / s_o) / sd)
    if basis is None:
        return None
    s = s_t + basis
    if s <= 0:
        return None
    above = lambda k: Phi(math.log(s / k) / sd)
    stype = m["st"]
    if stype in ("greater", "greater_or_equal") and m["fl"]:
        return above(m["fl"])
    if stype in ("less", "less_or_equal") and m["cap"]:
        return 1 - above(m["cap"])
    if stype == "between" and m["fl"] and m["cap"]:
        return above(m["fl"]) - above(m["cap"])
    return None


def main():
    series, uname, mode, hs = sys.argv[1], sys.argv[2], sys.argv[3], [int(h) for h in sys.argv[4].split(",")]
    ms = load(os.path.join(DATA, f"{series}_markets.json.gz"), [])
    cand = load(os.path.join(DATA, f"{series}_c1.json.gz"), {})
    U = Under(uname)
    meta = {s["ticker"]: s for s in K.series_list()}.get(series, {})
    mult = meta.get("fee_multiplier") or 1
    ms = [m for m in ms if m["t"] in cand]
    span_lo = {}
    if mode == "strike":
        maxh = max(hs)
        for m in ms:
            span_lo[m["t"]] = m["c"] - 60 * (maxh + 15)
    # basis per event from the previous 5 settled events (strike mode)
    basis = {}
    if mode == "strike":
        ev = {}
        for m in ms:
            if m["x"] is not None:
                ev.setdefault(m["e"], (m["c"], m["x"]))
        evs = sorted(ev.items(), key=lambda kv: kv[1][0])
        hist = []
        for e, (c, x) in evs:
            basis[e] = st.median(hist[-5:]) if len(hist) >= 3 else None
            u = U.at(c)
            if u is not None:
                hist.append(x - u)
    days = sorted({et_day(m["c"]) for m in ms})
    lines = [f"{series} ({meta.get('title', '')}), mode {mode}, underlying {uname}, fee multiplier {mult}",
             f"settled markets with candles {len(ms)}, events {len({m['e'] for m in ms})}, ET days {len(days)} "
             f"({days[0] if days else '-'} .. {days[-1] if days else '-'})", ""]
    summary = dict(series=series, mode=mode, underlying=uname, markets=len(ms), events=len({m['e'] for m in ms}),
                   days=len(days), first=days[0] if days else None, last=days[-1] if days else None, horizons={})
    for h in hs:
        rows, mrows, maker, model_tr, maker_c = [], [], [], [], []
        drop_none = drop_spread = 0
        for m in ms:
            t = m["c"] - 60 * h
            lo = max(m["o"], span_lo.get(m["t"], m["o"]))
            q = quote(cand[m["t"]], t, lo)
            if not q or q[0] is None or q[1] is None:
                drop_none += 1
                continue
            b, a = q
            day = et_day(m["c"])
            lg = K.legs(b, a, m["y"], group=day, when=m["c"], mult=mult, ev=m["e"])
            if not lg:
                drop_spread += 1
                continue
            rows += lg
            mid = (a + b) / 2
            p = model_p(m, t, U, mode, basis.get(m["e"]))
            if p is not None:
                mrows.append(dict(day=day, y=m["y"], mid=mid, p=p, b=b, a=a, ev=m["e"]))
                fy = 0.07 * mult * a * (1 - a)
                fn = 0.07 * mult * (1 - b) * b
                if p - a - fy >= 0.03:
                    model_tr.append((day, a + fy, m["y"]))
                elif (1 - p) - (1 - b) - fn >= 0.03:
                    model_tr.append((day, 1 - b + fn, 1 - m["y"]))
            lo_t, hi_t = later_trades(cand[m["t"]], t, m["c"])
            if lo_t is not None and lo_t <= b - 0.01 + 1e-9:
                maker.append(("YES", day, b, m["y"], b))
            if hi_t is not None and hi_t >= a + 0.01 - 1e-9:
                maker.append(("NO", day, 1 - a, 1 - m["y"], 1 - a))
            lo_c, hi_c = later_trades(cand[m["t"]], t, m["c"], close_only=True)
            if lo_c is not None and lo_c <= b - 0.01 + 1e-9:
                maker_c.append((day, b, m["y"]))
            if hi_c is not None and hi_c >= a + 0.01 - 1e-9:
                maker_c.append((day, 1 - a, 1 - m["y"]))
        nq = len(rows) // 4
        lines.append(f"===== {h} min before close: quotes kept {nq}, no quote in span {drop_none}, spread > 6c {drop_spread}")
        # YES and NO pooled by the price of the side bought: in a sample where the underlying fell (most of
        # Nov-Dec 2026), every YES-above position loses; pooling both sides is closer to neutral on direction
        pooled = [dict(r, side="YES+NO taker" if "taker" in r["side"] else "YES+NO maker") for r in rows]
        lines.append(K.show(rows))
        lines.append(K.show(pooled, sides=("YES+NO taker", "YES+NO maker")))
        hs_sum = dict(quotes=nq, no_quote=drop_none, wide=drop_spread, cells=[],
                      yes_rate=sum(r["win"] for r in rows if r["side"] == "YES taker") / max(1, nq))
        allr = rows + pooled
        for side in ("YES taker", "NO taker", "YES+NO taker", "YES maker", "NO maker", "YES+NO maker"):
            for r in K.table(allr, side):
                lo_, hi_ = (float(x) for x in r["band"].split("-"))
                r["events"] = len({x["ev"] for x in allr if x["side"] == side and lo_ <= x["price"] < hi_})
                hs_sum["cells"].append(r)
        # near-certain: the side priced 95-99 cents, taker
        nc = [r for r in rows if r["side"] in ("YES taker", "NO taker") and 0.95 <= r["price"] < 0.995]
        if nc:
            tr = [(r["group"], r["cost"], r["win"]) for r in nc]
            res = roi_ci(tr)
            wr = sum(r["win"] for r in nc) / len(nc)
            ap = sum(r["price"] for r in nc) / len(nc)
            lines.append(f"  near-certain side, ask 95-99.5c, taker: won {100 * wr:.2f}% at avg ask {100 * ap:.2f}c; {fmt_roi(res)}")
            hs_sum["near_certain"] = dict(n=len(nc), won=wr, avg_price=ap, **{k: res[k] for k in ("roi", "ci", "groups")})
        # realistic resting bids
        for side in ("YES", "NO"):
            tr = [(d, c, w) for s, d, c, w, px in maker if s == side]
            lines.append(f"  resting {side} bid, filled only if a later trade printed through it: {fmt_roi(roi_ci(tr))}")
            hs_sum[f"maker_real_{side}"] = roi_ci(tr)
        both = [(d, c, w) for s, d, c, w, px in maker]
        hs_sum["maker_real"] = roi_ci(both)
        lines.append(f"  resting bids both sides, printed through: {fmt_roi(hs_sum['maker_real'])}")
        hs_sum["maker_real_close"] = roi_ci(maker_c)
        lines.append(f"  same, judged on each minute's last trade only: {fmt_roi(hs_sum['maker_real_close'])}")
        # model vs Kalshi
        if mrows:
            g = defaultdict(list)
            for r in mrows:
                g[r["day"]].append((r["p"] - r["y"]) ** 2 - (r["mid"] - r["y"]) ** 2)
            bk = sum((r["mid"] - r["y"]) ** 2 for r in mrows) / len(mrows)
            bm = sum((r["p"] - r["y"]) ** 2 for r in mrows) / len(mrows)
            ci = boot_mean(g)
            lines.append(f"  Brier on the same {len(mrows)} quotes ({len(g)} days): Kalshi mid {bk:.4f}, model {bm:.4f}, "
                         f"model - Kalshi {bm - bk:+.4f} [{ci[0]:+.4f}, {ci[1]:+.4f}] (positive = Kalshi closer)")
            dis = [r for r in mrows if abs(r["p"] - r["mid"]) >= 0.05]
            if dis:
                kc = sum(abs(r["mid"] - r["y"]) < abs(r["p"] - r["y"]) for r in dis)
                lines.append(f"  where they differ by 5+ pts ({len(dis)}): Kalshi nearer the result {kc} times, model {len(dis) - kc}")
            res = roi_ci(model_tr)
            lines.append(f"  buy the side the model rates 3+ pts above ask + fee: {fmt_roi(res)}")
            hs_sum["brier"] = dict(n=len(mrows), days=len(g), kalshi=bk, model=bm, diff=bm - bk, ci=ci,
                                   differ5=len(dis), kalshi_nearer=kc if dis else None)
            hs_sum["model_trade"] = res
        lines.append("")
        summary["horizons"][h] = hs_sum
    if mode == "15m":
        # does the previous window's move predict this one? (Kalshi's own settlement values only)
        bys = sorted((m for m in load(os.path.join(DATA, f"{series}_markets.json.gz"), []) if m["x"] is not None and m["fl"]),
                     key=lambda m: m["c"])
        prev = None
        cnt = defaultdict(lambda: [0, 0])
        for m in bys:
            if prev and prev["c"] == m["o"]:
                key = "after up" if prev["x"] > prev["fl"] else ("after down" if prev["x"] < prev["fl"] else "after flat")
                cnt[key][0] += m["y"]
                cnt[key][1] += 1
            prev = m
        flat = sum(1 for m in bys if m["x"] == m["fl"])
        lines.append(f"Previous window's move (from Kalshi settlement values; {len(bys)} windows, settled exactly at the "
                     f"opening price {flat}, which counts as up):")
        for k, (u, n) in sorted(cnt.items()):
            lines.append(f"  {k}: up {u} of {n} ({100 * u / n:.1f}%)")
        summary["momentum"] = {k: v for k, v in cnt.items()}
        summary["flat_settles"] = flat
        summary["up_rate"] = sum(m["y"] for m in bys) / len(bys) if bys else None
    os.makedirs(OUT, exist_ok=True)
    tag = series + ("_1m" if uname.endswith(":1m") else "")
    with open(os.path.join(OUT, f"{tag}.txt"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(OUT, f"{tag}.json"), "w") as fh:
        json.dump(summary, fh, indent=1, default=str)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
