"""Score Kalshi game lines and NFL props at fixed times before the start (sweep method, research/sweep/common.py).

Inputs: data/{series}_markets.json (download.py), data/quotes.json (pull_candles.py, recent markets) and
data/hist_quotes.json (pull_hist.py, sampled MLB markets from /historical). Outputs in this folder:
  tables.txt    every series x horizon: price bands, win rate, return after the fee for YES/NO taken at the ask and
                the resting-bid upper bound, 90% ranges (resampling whole games), first/second half (common.show)
  summary.txt   pooled by league x market type x horizon: calibration of the mid, favourite-longshot slope, taker
                returns; the screen for interesting cells, with how many cells were looked at
  quotes.csv.gz one line per kept quote, to re-cut without re-reading candles

The band tables use common.legs for the rows and the same statistics as common.table, computed from per-game sums so
the resampling is fast on 100k+ quotes (same 90% range definition: 5th and 95th percentile of the resampled returns).

Run from the project folder:  python3 research/sweep/sports_lines/analyze.py
"""
import collections
import gzip
import json
import math
import os
import random
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402
from download import DATA, HIST, RECENT  # noqa: E402
from pull_candles import league, settled_value  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
HORIZONS = [24, 6, 1, 0]          # hours before the start; 0 = last hourly candle ending at or before the start
SCREEN_H = (24, 6, 1)             # horizons screened for interesting cells
SERIES = {s["ticker"]: s for s in K.series_list()}
SIDES = ("YES taker", "NO taker", "YES maker", "NO maker")
TYPE = {"GAME": "game", "SPREAD": "spread", "TOTAL": "total", "TEAMTOTAL": "team total", "1HSPREAD": "1st half spread",
        "1HTOTAL": "1st half total", "RFI": "run 1st inning", "F5": "first 5 inn. winner", "F5TOTAL": "first 5 inn. total",
        "F5SPREAD": "first 5 inn. spread", "TD": "player prop", "ANYTD": "player prop", "FIRSTTD": "first TD",
        "2TD": "player prop", "RECYDS": "player prop", "RSHYDS": "player prop", "PASSYDS": "player prop",
        "REC": "player prop", "PASSTDS": "player prop"}


def mtype(series):
    rest = series[2 + len(league(series)):]
    return TYPE.get(rest, rest)


def load_quotes():
    """[(series, league, type, h, ticker, event, start, bid, ask, value, fee mult, maker mult, vol24)], drop counts."""
    quotes = {}
    for f in ("quotes.json", "hist_quotes.json"):
        p = os.path.join(DATA, f)
        if os.path.exists(p):
            quotes.update(json.load(open(p)))
    out, drops = [], collections.Counter()
    for s in RECENT + HIST:
        p = os.path.join(DATA, f"{s}_markets.json")
        if not os.path.exists(p):
            continue
        meta = SERIES.get(s, {})
        mult = float(meta.get("fee_multiplier") or 1)
        maker = 1.0 if "maker" in (meta.get("fee_type") or "") else 0.0
        lg, ty = league(s), mtype(s)
        for m in json.load(open(p)):
            q = quotes.get(m["ticker"])
            v = settled_value(m)
            if not q or v is None:
                continue
            ev = m["event_ticker"].split("-", 1)[1]
            for h in HORIZONS:
                r = q["q"].get(str(h))
                if not r:
                    drops[(s, h, "no candle")] += 1
                    continue
                bid, ask = r[0], r[1]
                if bid is None or ask is None or not (0 < bid < ask < 1):
                    drops[(s, h, "one-sided")] += 1
                    continue
                if ask - bid > 0.06 + 1e-9:
                    drops[(s, h, "spread>6c")] += 1
                    continue
                drops[(s, h, "kept")] += 1
                out.append((s, lg, ty, h, m["ticker"], ev, q["start"], bid, ask, v, mult, maker, q.get("vol", 0)))
    return out, drops


def legs(qs):
    rows = []
    for s, lg, ty, h, tk, ev, st, bid, ask, v, mult, maker, vol in qs:
        for leg in K.legs(bid, ask, v, group=ev, when=st, mult=mult, maker_mult=maker):
            leg["series"] = s
            rows.append(leg)
    return rows


def boot_ratio(groups, boot, seed=7):
    """groups: list of (num, den); 90% range of sum(num)/sum(den) over resampled groups (common.table's definition)."""
    rnd = random.Random(seed)
    n = len(groups)
    sims = []
    for _ in range(boot):
        a = b = 0.0
        for i in rnd.choices(range(n), k=n):
            a += groups[i][0]
            b += groups[i][1]
        if b:
            sims.append(a / b)
    sims.sort()
    return (sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1]) if sims else None


def roi(rs):
    c = sum(r["cost"] for r in rs)
    return (sum(r["win"] for r in rs) - c) / c if c else None


def table(rows, side, bands=K.BANDS, boot=1000):
    """Same output as common.table, from per-game sums."""
    out = []
    rs = [r for r in rows if r["side"] == side]
    for lo, hi in bands:
        b = [r for r in rs if lo <= r["price"] < hi]
        if not b:
            continue
        g = collections.defaultdict(lambda: [0.0, 0.0])
        for r in b:
            g[r["group"]][0] += r["win"] - r["cost"]
            g[r["group"]][1] += r["cost"]
        ci = boot_ratio(list(g.values()), boot)
        ws = sorted(r["when"] for r in b)
        h1 = h2 = None
        if len(ws) >= 20:
            cut = ws[len(ws) // 2]
            h1 = roi([r for r in b if r["when"] < cut])
            h2 = roi([r for r in b if r["when"] >= cut])
        out.append(dict(side=side, band=f"{lo:.2f}-{hi:.2f}", n=len(b), groups=len(g),
                        avg_price=sum(r["price"] for r in b) / len(b), win_rate=sum(r["win"] for r in b) / len(b),
                        roi=roi(b), ci90=ci, half1=h1, half2=h2))
    return out


def show(rows, title):
    f = lambda x: "    -  " if x is None else f"{100 * x:+6.1f}%"
    lines = [title]
    for side in SIDES:
        t = table(rows, side)
        if not t:
            continue
        lines.append(f"  {side}{'  (assumes every resting order fills: upper bound)' if 'maker' in side else '  (after the taker fee)'}")
        lines.append("    band        n  groups  avg px   won    return   90% range          1st half  2nd half")
        for r in t:
            ci = r["ci90"]
            lines.append(f"    {r['band']}  {r['n']:6} {r['groups']:6}  {r['avg_price']:.3f}  {100 * r['win_rate']:5.1f}%  {f(r['roi'])}"
                         f"  [{f(ci[0]) if ci else ''}, {f(ci[1]) if ci else ''}]  {f(r['half1'])}  {f(r['half2'])}")
    return "\n".join(lines)


def logistic(bins):
    """bins: {logit(mid): [n, wins]}. Fit P(win) = sigmoid(a + b x); returns b (1 = calibrated, > 1 = longshot bias)."""
    a, b = 0.0, 1.0
    for _ in range(30):
        ga = gb = haa = hab = hbb = 0.0
        for x, (n, y) in bins.items():
            pr = 1 / (1 + math.exp(-max(-30.0, min(30.0, a + b * x))))
            w = n * pr * (1 - pr)
            ga += y - n * pr
            gb += (y - n * pr) * x
            haa += w
            hab += w * x
            hbb += w * x * x
        det = haa * hbb - hab * hab
        if det <= 1e-12:
            return None
        da, db = (hbb * ga - hab * gb) / det, (haa * gb - hab * ga) / det
        a, b = a + da, b + db
        if abs(da) + abs(db) < 1e-8:
            break
    return b


def pooled(rows, title, boot=200):
    """Calibration of the mid by band, favourite-longshot slope, returns of each side over all prices."""
    yes = [r for r in rows if r["side"] == "YES taker"]
    if not yes:
        return [], None
    lines = [title]
    per = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0]))
    for r in yes:
        x = round(math.log(r["mid"] / (1 - r["mid"])), 3)
        per[r["group"]][x][0] += 1
        per[r["group"]][x][1] += r["win"]
    keys = list(per)
    b = logistic(_merge(per[g] for g in keys))
    rnd = random.Random(5)
    sims = []
    for _ in range(boot):
        v = logistic(_merge(per[k] for k in rnd.choices(keys, k=len(keys))))
        if v is not None:
            sims.append(v)
    sims.sort()
    lo, hi = (sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1]) if sims else (float("nan"),) * 2
    brier = sum((r["win"] - r["mid"]) ** 2 for r in yes) / len(yes)
    sp = sorted(r["spread"] for r in yes)
    lines.append(f"  quotes {len(yes)}, games {len(keys)}, median spread {100 * sp[len(sp) // 2]:.0f}c; Brier of the mid {brier:.4f};"
                 f" slope of win on logit(mid) {fmt(b)} [90%: {fmt(lo)}, {fmt(hi)}] (1 = calibrated, > 1 = longshots overpriced)")
    stats = dict(quotes=len(yes), games=len(keys), brier=brier, slope=b, slope_ci=(lo, hi),
                 spread=sp[len(sp) // 2])
    lines.append("    mid band      n  games   mid    won   won-mid  90% range")
    for blo, bhi in K.BANDS:
        bb = [r for r in yes if blo <= r["mid"] < bhi]
        if len(bb) < 20:
            continue
        g = collections.defaultdict(lambda: [0.0, 0.0])
        for r in bb:
            g[r["group"]][0] += r["win"] - r["mid"]
            g[r["group"]][1] += 1
        ci = boot_ratio(list(g.values()), 300)
        mid = sum(r["mid"] for r in bb) / len(bb)
        won = sum(r["win"] for r in bb) / len(bb)
        lines.append(f"    {blo:.2f}-{bhi:.2f}  {len(bb):6} {len(g):5}  {mid:.3f}  {won:.3f}  {100 * (won - mid):+5.1f}pt"
                     f"  [{100 * ci[0]:+5.1f}, {100 * ci[1]:+5.1f}]")
    for side in SIDES:
        rs = [r for r in rows if r["side"] == side]
        g = collections.defaultdict(lambda: [0.0, 0.0])
        for r in rs:
            g[r["group"]][0] += r["win"] - r["cost"]
            g[r["group"]][1] += r["cost"]
        ci = boot_ratio(list(g.values()), 300)
        lines.append(f"  {side:9} all prices: n {len(rs)}, avg price {sum(r['price'] for r in rs) / len(rs):.3f}, return "
                     f"{100 * roi(rs):+5.1f}% [90%: {100 * ci[0]:+5.1f}, {100 * ci[1]:+5.1f}]"
                     f"{'  (every bid filled: upper bound)' if 'maker' in side else ''}")
        stats[side] = roi(rs)
    # the tails: mids under 10c and over 90c, won minus mid
    for name, lo_, hi_ in (("tail_low", 0.0, 0.10), ("tail_high", 0.90, 1.0)):
        bb = [r for r in yes if lo_ <= r["mid"] < hi_]
        if len(bb) >= 20:
            g = collections.defaultdict(lambda: [0.0, 0.0])
            for r in bb:
                g[r["group"]][0] += r["win"] - r["mid"]
                g[r["group"]][1] += 1
            stats[name] = (len(bb), len(g), sum(r["win"] - r["mid"] for r in bb) / len(bb), boot_ratio(list(g.values()), 300))
    return lines, stats


def overview(stats):
    """One line per league x type x horizon."""
    f = lambda x: "  -  " if x is None else f"{100 * x:+5.1f}"
    lines = ["Overview: quotes, games, median spread, Brier of the mid, favourite-longshot slope [90%], won - mid in the tails"
             " (mid < 10c / > 90c, points [90%]), return over all prices for YES / NO taken at the ask, and resting bids (upper"
             " bound, YES / NO)",
             "  league type                 h  quotes games spr  Brier   slope [90% range]       tail <10c              tail >90c"
             "              YES tk  NO tk  YES mk  NO mk"]
    for (lg, ty, h), st in sorted(stats.items(), key=lambda x: (x[0][0], x[0][1], -x[0][2])):
        tails = []
        for name in ("tail_low", "tail_high"):
            t = st.get(name)
            tails.append(f"{t[2] * 100:+5.1f} [{t[3][0] * 100:+5.1f},{t[3][1] * 100:+5.1f}] n{t[0]:<5}" if t else f"{'-':22}")
        lines.append(f"  {lg:6} {ty:20} {h:2}  {st['quotes']:6} {st['games']:5} {100 * st['spread']:2.0f}c  {st['brier']:.4f}  "
                     f"{fmt(st['slope'])} [{fmt(st['slope_ci'][0])}, {fmt(st['slope_ci'][1])}]  {tails[0]}  {tails[1]}  "
                     f"{f(st.get('YES taker'))}  {f(st.get('NO taker'))}  {f(st.get('YES maker'))}  {f(st.get('NO maker'))}")
    return lines


def fmt(x):
    return "-" if x is None or x != x else f"{x:.3f}"


def _merge(dicts):
    out = collections.defaultdict(lambda: [0, 0.0])
    for d in dicts:
        for x, (n, y) in d.items():
            o = out[x]
            o[0] += n
            o[1] += y
    return out


def drift(qs, early, late=1):
    """Per league x type: how the mid moved from `early` to `late` hours before the start, by the early mid band, and
    the return of buying YES (or NO) at the early ask and selling at the late bid, both at the taker fee."""
    q = collections.defaultdict(dict)
    meta = {}
    for s, lg, ty, h, tk, ev, st, bid, ask, v, mult, maker, vol in qs:
        if h in (early, late):
            q[tk][h] = (bid, ask)
            meta[tk] = (lg, ty, ev, mult)
    lines = [f"Price drift from {early} h to {late} h before the start (quotes with both; mid move in points, and the"
             f" round trip bought at the {early} h ask, sold at the {late} h bid, taker fee both ways)"]
    keys = sorted({meta[tk][:2] for tk in q if early in q[tk] and late in q[tk]})
    for key in keys:
        tks = [tk for tk in q if meta[tk][:2] == key and early in q[tk] and late in q[tk]]
        if len(tks) < 50:
            continue
        lines.append(f"  {key[0]} {key[1]}: {len(tks)} markets, {len({meta[tk][2] for tk in tks})} games")
        for lo, hi in [(0.02, 0.30), (0.30, 0.70), (0.70, 0.98)]:
            b = [tk for tk in tks if lo <= sum(q[tk][early]) / 2 < hi]
            if len(b) < 20:
                continue
            g = collections.defaultdict(lambda: [0.0, 0.0])
            gy = collections.defaultdict(lambda: [0.0, 0.0])
            gn = collections.defaultdict(lambda: [0.0, 0.0])
            for tk in b:
                (b0, a0), (b1, a1) = q[tk][early], q[tk][late]
                mult = meta[tk][3]
                ev = meta[tk][2]
                g[ev][0] += (b1 + a1 - b0 - a0) / 2
                g[ev][1] += 1
                cy = a0 + K.taker_fee(a0, mult)
                gy[ev][0] += b1 - K.taker_fee(b1, mult) - cy
                gy[ev][1] += cy
                cn = 1 - b0 + K.taker_fee(1 - b0, mult)
                gn[ev][0] += (1 - a1) - K.taker_fee(1 - a1, mult) - cn
                gn[ev][1] += cn
            f = lambda d: sum(v[0] for v in d.values()) / sum(v[1] for v in d.values())
            c0, cy, cn = boot_ratio(list(g.values()), 300), boot_ratio(list(gy.values()), 300), boot_ratio(list(gn.values()), 300)
            lines.append(f"    early mid {lo:.2f}-{hi:.2f}: n {len(b):5}  mid move {100 * f(g):+5.2f}pt [{100 * c0[0]:+.2f}, {100 * c0[1]:+.2f}]"
                         f"  YES round trip {100 * f(gy):+5.1f}% [{100 * cy[0]:+.1f}, {100 * cy[1]:+.1f}]"
                         f"  NO round trip {100 * f(gn):+5.1f}% [{100 * cn[0]:+.1f}, {100 * cn[1]:+.1f}]")
    return lines


def screen_cells(rows, key):
    """All band cells for one key (every side). Returns [(key, side, table row)]."""
    return [(key, side, t) for side in SIDES for t in table(rows, side, boot=500)]


def main():
    qs, drops = load_quotes()
    with gzip.open(os.path.join(HERE, "quotes.csv.gz"), "wt") as f:
        f.write("series,league,type,hours_before,ticker,event,start_ts,yes_bid,yes_ask,settled,fee_mult,maker_mult,vol24\n")
        for q in qs:
            f.write(",".join(str(x) for x in q) + "\n")
    summary = ["Quotes kept / dropped, per series and hours before the start (kept = two-sided, spread <= 6c)"]
    for s in RECENT + HIST:
        parts = []
        for h in HORIZONS:
            k, sp = drops[(s, h, "kept")], drops[(s, h, "spread>6c")]
            if k or sp:
                parts.append(f"{h}h kept {k} / spread>6c {sp} / one-sided {drops[(s, h, 'one-sided')]}")
        if parts:
            summary.append(f"  {s:17} " + " | ".join(parts))
    summary.append("")
    by = collections.defaultdict(list)
    for q in qs:
        by[(q[1], q[2], q[3])].append(q)
    cells, stats = [], {}
    for h in HORIZONS:
        for (lg, ty, hh) in sorted(k for k in by if k[2] == h):
            rows = legs(by[(lg, ty, hh)])
            ls, st = pooled(rows, f"== {lg} {ty}, {h} h before the start ==")
            summary += ls
            if st and st["quotes"] >= 100:
                stats[(lg, ty, h)] = st
            if h in SCREEN_H:
                cells += screen_cells(rows, (lg, ty, f"{h}h"))
            print(f"{lg} {ty} {h}h done", flush=True)
        summary.append("")
    good = [c for c in cells if c[2]["ci90"] and c[2]["groups"] >= 30 and c[2]["ci90"][0] > 0
            and (c[2]["half1"] or 0) > 0 and (c[2]["half2"] or 0) > 0]
    neg = [c for c in cells if c[2]["ci90"] and c[2]["groups"] >= 30 and c[2]["ci90"][1] < 0]
    summary.append(f"Screen (league x type x horizon {SCREEN_H} h x side x price band): {len(cells)} cells looked at, "
                   f"{sum(1 for c in cells if c[2]['groups'] >= 30)} with 30+ games; {len(good)} with return > 0, 90% range "
                   f"above zero and both halves > 0; {len(neg)} with the 90% range below zero.")
    for key, side, t in good:
        summary.append(f"  {' / '.join(key)} / {side}  band {t['band']}  n {t['n']}  games {t['groups']}  price {t['avg_price']:.3f}"
                       f"  won {100 * t['win_rate']:.1f}%  return {100 * t['roi']:+.1f}% [{100 * t['ci90'][0]:+.1f}, "
                       f"{100 * t['ci90'][1]:+.1f}]  halves {100 * t['half1']:+.1f} / {100 * t['half2']:+.1f}")
    summary.append("")
    summary += drift(qs, 24)
    summary += drift(qs, 6)
    summary = overview(stats) + [""] + summary
    open(os.path.join(HERE, "summary.txt"), "w").write("\n".join(summary) + "\n")
    json.dump([[list(k), s, t] for k, s, t in cells], open(os.path.join(HERE, "cells.json"), "w"))
    out = []
    bys = collections.defaultdict(list)
    for q in qs:
        bys[(q[0], q[3])].append(q)
    for s in RECENT + HIST:
        for h in HORIZONS:
            if (s, h) in bys:
                rows = legs(bys[(s, h)])
                out.append(show(rows, f"{s} ({SERIES.get(s, {}).get('fee_type')}, fee x{SERIES.get(s, {}).get('fee_multiplier')}),"
                                      f" {h} h before the start, {len({r['group'] for r in rows})} games"))
                out.append("")
    open(os.path.join(HERE, "tables.txt"), "w").write("\n".join(out) + "\n")
    print("\n".join(summary))


if __name__ == "__main__":
    main()
