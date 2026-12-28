"""Rotten Tomatoes markets in detail: calibration of the mid and two trades by horizon before close, for the
unified KXRT series (2026) and, as an out-of-sample check, the older one-series-per-film markets (2024-2025).

  fade:  buy NO (at 1 - YES bid, taker fee) on every strike whose YES mid is 45-80c  (YES looked overpriced 7 days out)
  fav:   buy whichever side costs 90-99c at the ask (taker fee)                        (favourites won almost always)

90% ranges resample whole films. Writes rt_horizons.txt.
Run from the project folder: python3 research/sweep/entertainment/rt_horizons.py
"""
import collections
import json
import math
import os
import random
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, "research/sweep/entertainment")
import common as K
import fetch_candles
from std_table import quote

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = [1, 2, 3, 4, 5, 6, 7, 8, 10, 14]


def boot(rows, n=1000, seed=9):
    g = collections.defaultdict(list)
    for r in rows:
        g[r["event"]].append(r)
    keys = list(g)
    rnd = random.Random(seed)
    f = lambda s: (sum(r["win"] for r in s) - sum(r["cost"] for r in s)) / sum(r["cost"] for r in s)
    sims = sorted(f([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]) for _ in range(n))
    return f(rows), sims[int(0.05 * n)], sims[int(0.95 * n) - 1], len(keys)


def halves(rows):
    ws = sorted(r["close"] for r in rows)
    cut = ws[len(ws) // 2]
    f = lambda s: (sum(r["win"] for r in s) - sum(r["cost"] for r in s)) / sum(r["cost"] for r in s) if s else None
    return f([r for r in rows if r["close"] < cut]), f([r for r in rows if r["close"] >= cut])


def implied_median(pts):
    """Score at which the ladder's P(final > k) crosses 0.5 (linear between neighbouring strikes, after pooling
    adjacent violators so P falls with k); None if the ladder never crosses 0.5."""
    pts = sorted(pts)
    blocks = [[k, p, 1] for k, p in pts]           # pool adjacent violators (P must not rise with k)
    i = 0
    while i < len(blocks) - 1:
        if blocks[i][1] < blocks[i + 1][1]:
            a, b = blocks[i], blocks[i + 1]
            w = a[2] + b[2]
            blocks[i] = [(a[0] * a[2] + b[0] * b[2]) / w, (a[1] * a[2] + b[1] * b[2]) / w, w]
            del blocks[i + 1]
            i = max(0, i - 1)
        else:
            i += 1
    for (k1, p1, _), (k2, p2, _) in zip(blocks, blocks[1:]):
        if p1 >= 0.5 >= p2 and p1 > p2:
            return k1 + (p1 - 0.5) / (p1 - p2) * (k2 - k1) + 0.5     # "above k" = final >= k + 1
    return None


def finals(ms):
    """Final score per film: Kalshi's expiration value when it is a number inside the bounds the results give,
    else the middle of those bounds."""
    import re
    ev = collections.defaultdict(list)
    for m in ms:
        ev[m["event"]].append(m)
    out = {}
    for e, l in ev.items():
        ks = [(float(m["strike"]), m["result"]) for m in l if m.get("strike") is not None]
        lo = max([k for k, r in ks if r == "yes"], default=None)
        hi = min([k for k, r in ks if r == "no"], default=None)
        v = None
        for m in l:
            x = str(m.get("value") or "")
            if re.fullmatch(r"\s*\d+(\.\d+)?%?\s*", x):
                x = float(x.strip().rstrip("%"))
                if (lo is None or x > lo) and (hi is None or x <= hi):
                    v = x
                    break
        if v is None and lo is not None and hi is not None:
            v = (lo + hi) / 2 + 0.5
        out[e] = v
    return out


def main():
    with open(os.path.join(HERE, "markets.json")) as f:
        ms = [m for m in json.load(f) if m["type"] == "Rotten Tomatoes"]
    cand = fetch_candles.load_all()
    ref = collections.defaultdict(float)
    for m in ms:
        ref[m["event"]] = max(ref[m["event"]], K.ts(m["close"]))
    out = []
    P = lambda *a: out.append(" ".join(str(x) for x in a))
    pc = lambda x: "   -  " if x is None else f"{100 * x:+6.1f}%"
    for label, sel in (("KXRT unified series, 2026", lambda m: m["series"] == "KXRT"),
                       ("older one-series-per-film markets, 2024-2025", lambda m: m["series"] != "KXRT")):
        sub = [m for m in ms if sel(m) and m["ticker"] in cand]
        P(f"\n=== {label}: {len({m['event'] for m in sub})} films, {len(sub)} markets with candles ===")
        P("Calibration of the mid (spread <= 6c): won / mid by mid band, at each horizon (films in brackets)")
        bands = [(0.02, 0.2), (0.2, 0.45), (0.45, 0.55), (0.55, 0.8), (0.8, 0.98)]
        P("  days  " + "  ".join(f"{a:.2f}-{b:.2f}        " for a, b in bands))
        fade, fav = {}, {}
        for h in HZ:
            cells = collections.defaultdict(list)
            fr, fv = [], []
            for m in sub:
                t = ref[m["event"]] - h * 86400
                if (m.get("open") and K.ts(m["open"]) > t) or K.ts(m["close"]) <= t:
                    continue
                q = quote(cand[m["ticker"]], t)
                if not q or q[0] is None or q[1] is None or not (0 < q[0] < q[1] < 1) or q[1] - q[0] > 0.06 + 1e-9:
                    continue
                bid, ask = q
                mid = (bid + ask) / 2
                y = 1 if m["result"] == "yes" else 0
                for a, b in bands:
                    if a <= mid < b:
                        cells[(a, b)].append((y, mid, m["event"]))
                if 0.45 <= mid < 0.80:
                    px = 1 - bid
                    fr.append(dict(event=m["event"], close=ref[m["event"]], win=1 - y, cost=px + K.taker_fee(px), px=px, mid=mid))
                for side, px, win in (("YES", ask, y), ("NO", 1 - bid, 1 - y)):
                    if 0.90 <= px < 0.99:
                        fv.append(dict(event=m["event"], close=ref[m["event"]], win=win, cost=px + K.taker_fee(px), px=px))
            row = []
            for a, b in bands:
                c = cells[(a, b)]
                row.append(f"{sum(x[0] for x in c) / len(c):.2f}/{sum(x[1] for x in c) / len(c):.2f} n{len(c):<4}({len({x[2] for x in c})})" if c else " " * 20)
            P(f"  {h:>4}  " + "  ".join(row))
            fade[h], fav[h] = fr, fv
        P("\nfade: buy NO on strikes whose YES mid is 45-80c (taker at 1 - bid)")
        P("  days  quotes films  NO won  avg NO px   return   90% range          1st half  2nd half")
        for h in HZ:
            r = fade[h]
            if len(r) >= 5:
                v, lo, hi, nf = boot(r)
                h1, h2 = halves(r)
                P(f"  {h:>4}  {len(r):6} {nf:5}  {sum(x['win'] for x in r) / len(r):6.1%}   {sum(x['px'] for x in r) / len(r):.3f}   "
                  f"{pc(v)}  [{pc(lo)}, {pc(hi)}]  {pc(h1)}  {pc(h2)}")
        P("\nfav: buy the side priced 90-99c at the ask (taker)")
        P("  days  quotes films  losses  avg px   return   90% range          1st half  2nd half  loss rate to break even / 95% upper bound on the loss rate (films)")
        for h in HZ:
            r = fav[h]
            if len(r) >= 5:
                v, lo, hi, nf = boot(r)
                h1, h2 = halves(r)
                losses = sum(1 - x["win"] for x in r)
                be = 1 - sum(x["cost"] for x in r) / len(r)
                # exact one-sided 95% bound on a per-film loss rate from films with at least one loss
                lf = len({x["event"] for x in r if not x["win"]})
                ub = 1 - 0.05 ** (1 / nf) if lf == 0 else None
                P(f"  {h:>4}  {len(r):6} {nf:5}  {losses:6}   {sum(x['px'] for x in r) / len(r):.3f}  {pc(v)}  [{pc(lo)}, {pc(hi)}]  "
                  f"{pc(h1)}  {pc(h2)}   {be:.3f} / {'%.3f' % ub if ub is not None else f'{lf} films lost'}")
        # the ladder's implied median against the final score, one number per film
        fin = finals(sub)
        P("\nLadder's implied median score minus the final score (one value per film; spread <= 10c)")
        P("  days  films  mean    90% range        median  share above final")
        for h in HZ:
            gaps = []
            byev = collections.defaultdict(list)
            for m in sub:
                t = ref[m["event"]] - h * 86400
                if (m.get("open") and K.ts(m["open"]) > t) or K.ts(m["close"]) <= t or m.get("strike") is None:
                    continue
                q = quote(cand[m["ticker"]], t)
                if not q or q[0] is None or q[1] is None or not (0 <= q[0] < q[1] <= 1) or q[1] - q[0] > 0.10 + 1e-9:
                    continue
                byev[m["event"]].append((float(m["strike"]), (q[0] + q[1]) / 2))
            for e, pts in byev.items():
                md = implied_median(pts)
                if md is not None and fin.get(e) is not None:
                    gaps.append(md - fin[e])
            if len(gaps) >= 5:
                rnd = random.Random(4)
                sims = sorted(sum(rnd.choices(gaps, k=len(gaps))) / len(gaps) for _ in range(2000))
                gs = sorted(gaps)
                P(f"  {h:>4}  {len(gaps):5}  {sum(gaps) / len(gaps):+5.1f}  [{sims[100]:+5.1f}, {sims[1899]:+5.1f}]   {gs[len(gs) // 2]:+5.1f}"
                  f"   {sum(g > 0 for g in gaps) / len(gaps):.0%}")
        # films behind the 7-day fade
        r = fade.get(7, [])
        g = collections.defaultdict(list)
        for x in r:
            g[x["event"]].append(x)
        contrib = sorted(((sum(x["win"] - x["cost"] for x in l), e, len(l)) for e, l in g.items()), reverse=True)
        if contrib:
            tot = sum(c[0] for c in contrib)
            P(f"\n7-day fade by film: {len(contrib)} films, total {tot:+.2f} per contract-set; best 5: "
              + ", ".join(f"{e} {v:+.2f} ({n})" for v, e, n in contrib[:5]) + "; worst 5: "
              + ", ".join(f"{e} {v:+.2f} ({n})" for v, e, n in contrib[-5:]))
            P(f"  without the 5 best films: {sum(c[0] for c in contrib[5:]):+.2f}; films positive: "
              f"{sum(c[0] > 0 for c in contrib)} of {len(contrib)}")
    # pooled over both sets, by close year, for the pre-review fade
    import datetime as dt
    sub = [m for m in ms if m["ticker"] in cand]
    yr = lambda e: dt.datetime.fromtimestamp(ref[e], dt.timezone.utc).year
    P("\n=== fade pooled over all films, by horizon and by close year (buy NO on YES mid 45-80c) ===")
    P("  days  set      quotes films  NO won  avg NO px   return   90% range          1st half  2nd half")
    for h in (5, 6, 7, 8, 10):
        rows = []
        for m in sub:
            t = ref[m["event"]] - h * 86400
            if (m.get("open") and K.ts(m["open"]) > t) or K.ts(m["close"]) <= t:
                continue
            q = quote(cand[m["ticker"]], t)
            if not q or q[0] is None or q[1] is None or not (0 < q[0] < q[1] < 1) or q[1] - q[0] > 0.06 + 1e-9:
                continue
            mid = (q[0] + q[1]) / 2
            if 0.45 <= mid < 0.80:
                px = 1 - q[0]
                rows.append(dict(event=m["event"], close=ref[m["event"]], win=0 if m["result"] == "yes" else 1,
                                 cost=px + K.taker_fee(px), px=px, year=yr(m["event"])))
        for lab, rs in [("all", rows)] + [(str(y), [r for r in rows if r["year"] == y]) for y in sorted({r["year"] for r in rows})]:
            if len(rs) >= 10:
                v, lo, hi, nf = boot(rs)
                h1, h2 = halves(rs)
                P(f"  {h:>4}  {lab:6}  {len(rs):6} {nf:5}  {sum(x['win'] for x in rs) / len(rs):6.1%}   {sum(x['px'] for x in rs) / len(rs):.3f}   "
                  f"{pc(v)}  [{pc(lo)}, {pc(hi)}]  {pc(h1)}  {pc(h2)}")
    # sensitivity of the fade to the band (chosen after looking at 2026) and per-film results
    P("\n=== fade sensitivity, all films pooled: return [90% range] by YES-mid band and horizon ===")
    bands = [(0.30, 0.70), (0.40, 0.80), (0.45, 0.80), (0.50, 0.90), (0.55, 0.85), (0.20, 0.45), (0.80, 0.95)]
    P("  band       " + "".join(f"{h} d{'':22}" for h in (6, 7, 8)))
    for a, b in bands:
        cells = []
        for h in (6, 7, 8):
            rows = []
            for m in sub:
                t = ref[m["event"]] - h * 86400
                if (m.get("open") and K.ts(m["open"]) > t) or K.ts(m["close"]) <= t:
                    continue
                q = quote(cand[m["ticker"]], t)
                if not q or q[0] is None or q[1] is None or not (0 < q[0] < q[1] < 1) or q[1] - q[0] > 0.06 + 1e-9:
                    continue
                if a <= (q[0] + q[1]) / 2 < b:
                    px = 1 - q[0]
                    rows.append(dict(event=m["event"], close=ref[m["event"]], win=0 if m["result"] == "yes" else 1,
                                     cost=px + K.taker_fee(px)))
            if len(rows) >= 10:
                v, lo, hi, nf = boot(rows)
                cells.append(f"{pc(v)} [{pc(lo)},{pc(hi)}] f{nf:<3}")
            else:
                cells.append(" " * 27)
        P(f"  {a:.2f}-{b:.2f}  " + "  ".join(cells))
    # one equal-weight result per film at 7 days (each film's strikes averaged), to show the skew
    rows = collections.defaultdict(list)
    for m in sub:
        t = ref[m["event"]] - 7 * 86400
        if (m.get("open") and K.ts(m["open"]) > t) or K.ts(m["close"]) <= t:
            continue
        q = quote(cand[m["ticker"]], t)
        if not q or q[0] is None or q[1] is None or not (0 < q[0] < q[1] < 1) or q[1] - q[0] > 0.06 + 1e-9:
            continue
        if 0.45 <= (q[0] + q[1]) / 2 < 0.80:
            px = 1 - q[0]
            rows[m["event"]].append(((0 if m["result"] == "yes" else 1) - px - K.taker_fee(px)) / (px + K.taker_fee(px)))
    per = sorted(sum(v) / len(v) for v in rows.values())
    if per:
        P(f"\n7-day fade, one equal-weight return per film ({len(per)} films): mean {pc(sum(per) / len(per))}, median {pc(per[len(per) // 2])},"
          f" films with a profit {sum(x > 0 for x in per)} ({sum(x > 0 for x in per) / len(per):.0%}), lost everything {sum(x <= -0.99 for x in per)},"
          f" doubled or better {sum(x >= 1 for x in per)}")
    text = "\n".join(out)
    with open(os.path.join(HERE, "rt_horizons.txt"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
