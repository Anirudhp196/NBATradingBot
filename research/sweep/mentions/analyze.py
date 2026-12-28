"""Price-band tables for Mentions markets at fixed times around each event's scheduled start.

Run from the project folder:  python3 research/sweep/mentions/analyze.py > research/sweep/mentions/tables.txt
Needs candles.jsonl (pull_candles.py). No network.

Horizons (scheduled start S from Kalshi's /milestones; real starts are often later, so "+10 min" can still be before the
speaker begins):  S-6h, S-1h, S-5min (pre-event)  and  S+10min, S+30min, S+60min (in the event, markets still open).
Week/month-long Trump windows (trump_window) are timed from the deadline instead: D-72h and D-24h.
Quote = YES bid/ask at the end of the last 1-minute candle ending at or before the time (hourly for trump_window),
only while the market is open. Spread <= 6c unless stated. Fee: Kalshi taker 0.07*mult*p*(1-p) per contract.
"""
import collections
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K

HERE = os.path.join("research", "sweep", "mentions")
H_LIVE = [("S-6h", -6 * 3600), ("S-1h", -3600), ("S-5min", -300), ("S+10min", 600), ("S+30min", 1800), ("S+60min", 3600)]
H_WIN = [("D-72h", -72 * 3600), ("D-24h", -24 * 3600)]
BANDS = [(0.02, 0.10), (0.10, 0.20), (0.20, 0.30), (0.30, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 0.80),
         (0.80, 0.90), (0.90, 0.95), (0.95, 0.99)]
COARSE = [(0.02, 0.20), (0.20, 0.45), (0.45, 0.55), (0.55, 0.80), (0.80, 0.99)]


def load():
    rows = []
    with open(os.path.join(HERE, "candles.jsonl")) as f:
        for l in f:
            if l.strip():
                rows.append(json.loads(l))
    return rows


def quote(m, t):
    """(bid, ask, age_s, volume in the hour before t) at time t, or None if the market was not open or had no quote."""
    if not (m["open"] <= t < m["close"]):
        return None
    cs = [c for c in m["candles"] if c[0] <= t]
    if not cs:
        return None
    c = cs[-1]
    vol = sum(x[3] for x in m["candles"] if t - 3600 < x[0] <= t)
    return c[1], c[2], t - c[0], vol


def fills(m, t, bid, ask):
    """Would a resting order placed at time t have filled later (by the end of the candle window)?
    YES bid at `bid`: a later trade printed at or below it, or the YES ask came down to it.
    NO bid at 1 - `ask` (= YES offer at `ask`): a later trade printed at or above `ask`, or the YES bid rose to it.
    Also 'through' versions (a trade or quote strictly past the price), which ignore queue position less."""
    later = [c for c in m["candles"] if c[0] > t]
    e = 1e-9
    fy = any((c[4] is not None and c[3] > 0 and c[4] <= bid + e) or (c[2] is not None and 0 < c[2] <= bid + e) for c in later)
    fn = any((c[4] is not None and c[3] > 0 and c[4] >= ask - e) or (c[1] is not None and c[1] >= ask - e) for c in later)
    fy2 = any((c[4] is not None and c[3] > 0 and c[4] < bid - e) or (c[2] is not None and 0 < c[2] < bid - e) for c in later)
    fn2 = any((c[4] is not None and c[3] > 0 and c[4] > ask + e) or (c[1] is not None and c[1] > ask + e) for c in later)
    return fy, fn, fy2, fn2


def deadline(rows):
    d = collections.defaultdict(float)
    for m in rows:
        d[m["event"]] = max(d[m["event"]], m["close"])
    return d


def build(rows, max_spread=0.06):
    """{horizon: [leg rows]} and a count of quotes dropped for spread."""
    D = deadline(rows)
    out, dropped, seen = collections.defaultdict(list), collections.Counter(), collections.Counter()
    for m in rows:
        hz = H_WIN if m["group"] == "trump_window" else H_LIVE
        ref = D[m["event"]] if m["group"] == "trump_window" else m["start"]
        if ref is None:
            continue
        for name, off in hz:
            q = quote(m, ref + off)
            if not q or q[0] is None or q[1] is None:
                continue
            bid, ask, age, vol = q
            seen[name] += 1
            fy, fn, fy2, fn2 = fills(m, ref + off, bid, ask)
            legs = K.legs(bid, ask, m["result"], group=m["event"], when=ref, mult=m["mult"], max_spread=max_spread,
                          series=m["series"], grp=m["group"], word=m["word"], ticker=m["ticker"], age=age, vol=vol,
                          fill_yes=fy, fill_no=fn, thru_yes=fy2, thru_no=fn2)
            if not legs:
                dropped[name] += 1
            out[name].extend(legs)
    return out, dropped, seen


def cell(L, side, lo, hi):
    """Return after the fee for one side and price range, with its 90% range by event and the two halves."""
    t = K.table(L, side, bands=[(lo, hi)])
    return t[0] if t else None


def fmt(c):
    if not c:
        return "      -                         "
    lo, hi = c["ci90"]
    return f"{100 * c['roi']:+6.1f}% [{100 * lo:+6.1f},{100 * hi:+6.1f}] n{c['n']:5}/{c['groups']:3}ev"


def summary(legs, groups, title):
    print(title)
    print("  horizon  group          quotes events  mean mid  YES rate | YES taker 2-99c               | NO taker 2-99c                "
          "| NO taker 80-99c (YES long shots)| YES taker 2-20c               | NO maker 80-99c (upper bound)")
    for name in [h for h, _ in H_LIVE + H_WIN]:
        L = legs.get(name, [])
        for g in groups:
            sub = [r for r in L if g == "ALL" or r["grp"] == g]
            yes = [r for r in sub if r["side"] == "YES taker"]
            if len(yes) < 20:
                continue
            print(f"  {name:8} {g:13} {len(yes):6} {len({r['group'] for r in yes}):6}   {sum(r['mid'] for r in yes) / len(yes):.3f}"
                  f"    {sum(r['win'] for r in yes) / len(yes):.3f}  | {fmt(cell(sub, 'YES taker', 0.02, 0.99))} | "
                  f"{fmt(cell(sub, 'NO taker', 0.02, 0.99))} | {fmt(cell(sub, 'NO taker', 0.80, 0.99))} | "
                  f"{fmt(cell(sub, 'YES taker', 0.02, 0.20))} | {fmt(cell(sub, 'NO maker', 0.80, 0.99))}")


def scan(legs, groups, extra_bands=((0.02, 0.99), (0.02, 0.20), (0.80, 0.99))):
    """Every (horizon, group, side, band) cell; those whose 90% range excludes zero, with 30+ events and both halves on
    the same side of zero. Returns (cells looked at, passing cells)."""
    looked, good = 0, []
    for name in [h for h, _ in H_LIVE + H_WIN]:
        L = legs.get(name, [])
        for g in groups:
            sub = [r for r in L if g == "ALL" or r["grp"] == g]
            bands = list(dict.fromkeys((BANDS if g == "ALL" else COARSE) + list(extra_bands)))
            for side in ("YES taker", "NO taker", "YES maker", "NO maker"):
                for c in K.table(sub, side, bands=bands):
                    if c["groups"] < 10:
                        continue
                    looked += 1
                    lo, hi = c["ci90"]
                    if c["groups"] >= 30 and (lo > 0 or hi < 0) and c["half1"] is not None and c["half2"] is not None \
                            and (c["half1"] > 0) == (c["half2"] > 0) == (c["roi"] > 0):
                        good.append((name, g, c))
    return looked, good


def makers(legs, groups, title):
    """Resting bids counting only those that would have filled (and, apart, the ones that would not)."""
    print(title)
    print("  horizon  group         side       all bids (upper bound)                 | filled at or through            "
          "     | filled through                      | not filled (would have)")
    for name in [h for h, _ in H_LIVE + H_WIN]:
        L = legs.get(name, [])
        for g in groups:
            sub = [r for r in L if g == "ALL" or r["grp"] == g]
            for side, f, f2 in (("NO maker", "fill_no", "thru_no"), ("YES maker", "fill_yes", "thru_yes")):
                a = [r for r in sub if r["side"] == side]
                if len({r["group"] for r in a}) < 10:
                    continue
                cells = [cell(a, side, 0.02, 0.99), cell([r for r in a if r[f]], side, 0.02, 0.99),
                         cell([r for r in a if r[f2]], side, 0.02, 0.99), cell([r for r in a if not r[f]], side, 0.02, 0.99)]
                print(f"  {name:8} {g:13} {side:9}  " + " | ".join(fmt(c) for c in cells))


def calibration(legs, groups, horizons=("S-1h", "S-5min", "S+30min")):
    """YES rate minus mean mid, in points, per group and mid band, 90% range from resampling whole events."""
    import random
    print("CALIBRATION: YES rate minus mean mid (points); negative = YES overpriced. 90% range resamples events.")
    for name in horizons:
        for g in groups:
            ys = [r for r in legs.get(name, []) if r["side"] == "YES taker" and (g == "ALL" or r["grp"] == g)]
            if len({r["group"] for r in ys}) < 10:
                continue
            line = []
            for lo, hi in [(0.0, 0.2), (0.2, 0.45), (0.45, 0.55), (0.55, 0.8), (0.8, 1.0), (0.0, 1.0)]:
                b = [r for r in ys if lo <= r["mid"] < hi]
                if len(b) < 20:
                    line.append(f"{lo:.2f}-{hi:.2f}: -")
                    continue
                grp = collections.defaultdict(list)
                for r in b:
                    grp[r["group"]].append(r)
                keys = list(grp)
                rnd = random.Random(1)
                sims = []
                for _ in range(500):
                    sm = [r for k in rnd.choices(keys, k=len(keys)) for r in grp[k]]
                    sims.append(100 * (sum(r["win"] for r in sm) - sum(r["mid"] for r in sm)) / len(sm))
                sims.sort()
                d = 100 * (sum(r["win"] for r in b) - sum(r["mid"] for r in b)) / len(b)
                line.append(f"{lo:.2f}-{hi:.2f}: {d:+5.1f} [{sims[25]:+5.1f},{sims[474]:+5.1f}] n{len(b)}")
            print(f"  {name:8} {g:13} " + " | ".join(line))


def main():
    rows = load()
    print(f"{len(rows)} markets, {len({m['event'] for m in rows})} events, groups:",
          dict(collections.Counter(m["group"] for m in rows)))
    legs, dropped, seen = build(rows)
    print("quotes seen / dropped for spread > 6c:", {h: (seen[h], dropped[h]) for h in seen})
    groups = ["ALL"] + sorted({m["group"] for m in rows})
    summary(legs, groups, "SUMMARY (spread <= 6c; returns after the taker fee; 90% range from resampling whole events; n quotes / events)")
    wide, dropped_w, _ = build(rows, max_spread=0.10)
    print()
    print("quotes dropped for spread > 10c:", dict(dropped_w))
    summary({h: wide[h] for h in ("S+10min", "S+30min", "S+60min")}, groups, "SUMMARY, in-event, spread <= 10c")
    print()
    calibration(legs, groups)
    print()
    makers(legs, groups, "RESTING BIDS: return if only the bids that would have filled count (fill = a later 1-minute candle "
                         "with a trade printed at or through the price, or the other side's quote crossing it)")
    print()
    looked, good = scan(legs, groups)
    print(f"SCAN: {looked} cells with 10+ events looked at (spread <= 6c); passing (90% range excludes 0, 30+ events, "
          f"both halves agree): {len(good)}")
    for name, g, c in sorted(good, key=lambda x: (x[2]["side"], x[0], x[1])):
        print(f"  {name:8} {g:13} {c['side']:9} {c['band']}  n {c['n']:5} events {c['groups']:4}  px {c['avg_price']:.3f}"
              f"  won {c['win_rate']:.3f}  return {100 * c['roi']:+6.1f}% [{100 * c['ci90'][0]:+.1f}, {100 * c['ci90'][1]:+.1f}]"
              f"  halves {100 * c['half1']:+.1f}% / {100 * c['half2']:+.1f}%")
    print()
    print("FULL TABLES (spread <= 6c)")
    for name in [h for h, _ in H_LIVE + H_WIN]:
        L = legs.get(name, [])
        if not L:
            continue
        for g in groups:
            sub = [r for r in L if g == "ALL" or r["grp"] == g]
            if not sub:
                continue
            bands = BANDS if g == "ALL" else COARSE
            n_ev = len({r["group"] for r in sub})
            print()
            print(K.show(sub, f"=== {name}  group {g}  ({len(sub) // 4} quotes, {n_ev} events)",
                         sides=("YES taker", "NO taker", "YES maker", "NO maker"), bands=bands))


if __name__ == "__main__":
    main()
