"""Does Kalshi follow Pinnacle late, and would buying Kalshi right after a Pinnacle move have paid?

Reads research/sweep/pinnacle_lag/data_*.jsonl (written by record.py), prints a report and saves it to analysis.txt.
Run from the project folder:  python3 research/sweep/pinnacle_lag/analyze.py [--no-results] [--list-shift S]

Pinnacle's keyless guest API is a Cloudflare copy refreshed at most every ~15 minutes per URL, so each Pinnacle
snapshot is placed at its true time `gen` (received - Age) and the game gets a fresh snapshot only every few minutes.
Kalshi is read every ~10-20 s for live games' winner books (~40-60 s pre-game, and for spread/total top of book from
the series lists, which also lag the book by seconds). Lags shorter than ~15 s cannot be seen in this data.

Markets compared (all full game):
  ML      Kalshi KX{NBA,NFL}GAME home-team book (YES = home wins) vs Pinnacle moneyline, no-vig (proportional)
  spread  Kalshi "TEAM wins by over s" vs Pinnacle spread line (main or alternate) at exactly that point, no-vig
  total   Kalshi "Over s points" vs Pinnacle total at exactly s, no-vig
Sections:
  1 coverage; 2 level gap P - K at Pinnacle's snapshot times; 3 who closes the gap: between consecutive Pinnacle
  snapshots, and at +1/5/15 min, how much of the gap Kalshi's mid and Pinnacle's price each closed (regression slope
  of the change on the gap: 1 = closes it all, 0 = does not move toward the other venue); 4 Pinnacle-move events
  (|change| >= 2 pts between consecutive snapshots): Kalshi's move over the same interval and after; the reverse
  (Kalshi moves >= 2 pts between readings: does the next Pinnacle snapshot follow?); 5 trades: buy the side Pinnacle
  moved toward on Kalshi at the ask (taker fee 0.07 p (1-p)), valued at Kalshi's mid 1/5/15 min later, at the bid
  (sell, fee again) and at settlement, with entry when the snapshot was generated ("fresh feed", what a real-time
  Pinnacle feed would allow at best) and when this recorder received it ("keyless feed"). 90% ranges resample
  (game, 30-min block) clusters. Fees: these series are quadratic_with_maker_fees (series API): taker 0.07 p(1-p),
  maker 0.0175 p(1-p), rounded up per order on the exchange (per contract here).
"""
import glob
import gzip
import json
import math
import os
import random
import statistics as st
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import common as K  # noqa: E402

TOL_ML = 45.0          # a Kalshi winner-book reading counts for a time if within this many seconds
TOL_LIST = 90.0        # spread/total list readings are sparser
MAX_PIN_GAP = 20 * 60  # consecutive Pinnacle snapshots further apart than this are not paired
MOVE = 0.02
MIN_GAP = 0.015        # section 3 uses only gaps at least this large
HORIZONS = (60, 300, 900)
OUT = []
# --list-shift S: treat spread/total list prices as S seconds older than their read time (section 2c measures how far
# the list trails the book); 0 by default
LIST_SHIFT = float(sys.argv[sys.argv.index("--list-shift") + 1]) if "--list-shift" in sys.argv else 0.0


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    OUT.append(s)


def fee(p):
    return 0.07 * p * (1 - p)


def load():
    rows = []
    for path in sorted(glob.glob(os.path.join(HERE, "data_*.jsonl")) + glob.glob(os.path.join(HERE, "data_*.jsonl.gz"))):
        op = gzip.open if path.endswith(".gz") else open
        with op(path, "rt") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return rows


def series(rows):
    """games, Kalshi series {(game, mkt): [(t, bid, ask, ask_size, bid_size, live)]}, Pinnacle snapshots per game,
    and which Kalshi ticker each (game, mkt) is."""
    games, kal, pin, tick = {}, {}, {}, {}
    for r in rows:
        if r["kind"] == "game":
            games[r["game"]] = r
    for r in rows:
        if r["kind"] != "kal" or r["game"] not in games:
            continue
        g = games[r["game"]]
        live = r.get("live")
        b = r.get("ml", {}).get(g["ml_home"])
        if b and b.get("bid") is not None and b.get("ask") is not None and b["bid"] < b["ask"]:
            kal.setdefault((r["game"], "ML"), []).append((b["t"], b["bid"], b["ask"], b["asz"], b["bsz"], live))
            tick[(r["game"], "ML")] = g["ml_home"]
        for tk, v in (r.get("spr") or {}).items():
            team, s, bid, ask, bsz, asz = v[:6]
            if bid is None or ask is None or not bid < ask:
                continue
            key = (r["game"], f"spr:{team}:{s:g}")
            kal.setdefault(key, []).append((r["spr_t"] - LIST_SHIFT, bid, ask, asz, bsz, live))
            tick[key] = tk
        for tk, v in (r.get("tot") or {}).items():
            s, bid, ask, bsz, asz = v[:5]
            if bid is None or ask is None or not bid < ask:
                continue
            key = (r["game"], f"tot:{s:g}")
            kal.setdefault(key, []).append((r["tot_t"] - LIST_SHIFT, bid, ask, asz, bsz, live))
            tick[key] = tk
    for k in kal:
        seen, out = set(), []
        for x in sorted(kal[k]):
            if round(x[0], 1) not in seen:
                seen.add(round(x[0], 1))
                out.append(x)
        kal[k] = out
    for r in rows:
        if r["kind"] != "pin" or r["game"] not in games:
            continue
        pin.setdefault(r["game"], []).append(r)
    for gm in pin:
        # the same copy read again (a restart, or two URLs refreshed at the same moment): gen is received - Age, so
        # one copy's gen can differ by ~1 s between reads; merge snapshots of one matchup within 3 s
        out = []
        for r in sorted(pin[gm], key=lambda r: (r["mid"], r["gen"])):
            if out and out[-1]["mid"] == r["mid"] and r["gen"] - out[-1]["gen"] <= 3:
                out[-1]["first_recv"] = min(out[-1]["first_recv"], r["recv"])
                continue
            out.append(dict(r, first_recv=r["recv"]))
        pin[gm] = sorted(out, key=lambda r: r["gen"])
    # tip-off: Pinnacle's start time (note rows), else the first live Pinnacle snapshot; Kalshi readings after it are live
    tip = {}
    for r in rows:
        if r["kind"] == "note" and r.get("note") == "pinnacle start" and r.get("start"):
            tip[r["game"]] = K.ts(r["start"])
    for gm, ps in pin.items():
        lv = [s["gen"] for s in ps if s["live"]]
        if lv and gm not in tip:
            tip[gm] = min(lv)
    for (gm, m), ks in kal.items():
        if gm in tip:
            kal[(gm, m)] = [x[:5] + (x[0] >= tip[gm],) for x in ks]
    return games, kal, pin, tick


def pin_p(snap, mkt, g):
    """Pinnacle's no-vig chance of YES on this Kalshi market, or None if Pinnacle has no line at that exact point."""
    if mkt == "ML":
        return snap["ml"][0] if snap.get("ml") else None
    kind, *rest = mkt.split(":")
    if kind == "spr":
        team, s = rest[0], float(rest[1])
        if team == g["home"]:
            v = snap["spr"].get(f"{-s:g}")
            return v[0] if v else None
        if team == g["away"]:
            v = snap["spr"].get(f"{s:g}")
            return 1 - v[0] if v else None
        return None
    if kind == "tot":
        v = snap["tot"].get(f"{float(rest[0]):g}")
        return v[0] if v else None
    return None


def nearest(ks, t, tol):
    """Kalshi reading nearest t within tol."""
    if not ks:
        return None
    lo, hi = 0, len(ks)
    while lo < hi:
        m = (lo + hi) // 2
        if ks[m][0] < t:
            lo = m + 1
        else:
            hi = m
    best = None
    for i in (lo - 1, lo):
        if 0 <= i < len(ks) and abs(ks[i][0] - t) <= tol and (best is None or abs(ks[i][0] - t) < abs(best[0] - t)):
            best = ks[i]
    return best


def first_after(ks, t, tol):
    for x in ks:                         # series are short enough
        if x[0] >= t:
            return x if x[0] - t <= tol else None
    return None


def mid(x):
    return (x[1] + x[2]) / 2


def cluster(game, t):
    return (game, int(t // 1800))


def boot_ratio(items, num, den, n=1000, seed=7):
    """Ratio sum(num)/sum(den) and its 90% range, resampling clusters (items carry 'cl')."""
    groups = {}
    for it in items:
        groups.setdefault(it["cl"], []).append(it)
    keys = list(groups)
    if not keys:
        return None, None, None
    tot_d = sum(den(i) for i in items)
    est = sum(num(i) for i in items) / tot_d if tot_d else None
    rnd = random.Random(seed)
    sims = []
    for _ in range(n):
        s = [i for k in rnd.choices(keys, k=len(keys)) for i in groups[k]]
        d = sum(den(i) for i in s)
        if d:
            sims.append(sum(num(i) for i in s) / d)
    sims.sort()
    if not sims:
        return est, None, None
    return est, sims[int(0.05 * len(sims))], sims[max(0, int(0.95 * len(sims)) - 1)]


def fmt(x, pct=False, nd=1):
    if x is None:
        return "  -  "
    return f"{100 * x:+.{nd}f}%" if pct else f"{x:+.{nd}f}"


def pairs_for(games, kal, pin):
    """Per (game, market): Pinnacle snapshots with a price on it, each with Kalshi's reading at gen time."""
    out = {}
    for (gm, mkt), ks in kal.items():
        g = games[gm]
        tol = TOL_ML if mkt == "ML" else TOL_LIST
        lst = []
        for s in pin.get(gm, []):
            p = pin_p(s, mkt, g)
            if p is None:
                continue
            k = nearest(ks, s["gen"], tol)
            lst.append(dict(gen=s["gen"], recv=s["first_recv"], age=s["age"], live=s["live"], p=p, k=k,
                            url=s["url"], ver=(s.get("ml") or [None] * 5)[4]))
        if lst:
            out[(gm, mkt)] = lst
    return out


def section_coverage(games, kal, pin, pairs):
    say("1. Coverage")
    for gm, g in games.items():
        ks = kal.get((gm, "ML"), [])
        gaps_k = [b[0] - a[0] for a, b in zip(ks, ks[1:])]
        live_gaps = [b[0] - a[0] for a, b in zip(ks, ks[1:]) if a[5] and b[5]]
        ps = pin.get(gm, [])
        gaps_p = [b["gen"] - a["gen"] for a, b in zip(ps, ps[1:])]
        ages = [s["age"] for s in ps]
        nmk = sum(1 for (gg, m) in pairs if gg == gm)
        say(f"  {gm} ({g['away']}@{g['home']}): Kalshi ML readings {len(ks)}"
            f" (median gap {st.median(gaps_k):.0f} s, live {st.median(live_gaps):.0f} s)" if gaps_k and live_gaps else
            f"  {gm} ({g['away']}@{g['home']}): Kalshi ML readings {len(ks)}" + (f" (median gap {st.median(gaps_k):.0f} s)" if gaps_k else ""))
        say(f"      Pinnacle snapshots {len(ps)} (live {sum(1 for s in ps if s['live'])}), median gap between them "
            f"{st.median(gaps_p) / 60:.1f} min" if gaps_p else f"      Pinnacle snapshots {len(ps)}",
            f"; received with Age <= 15 s: {sum(a <= 15 for a in ages)} of {len(ages)}; markets matched: {nmk}")
        holes = [(a[0], b[0] - a[0]) for a, b in zip(ks, ks[1:]) if b[0] - a[0] > 120]
        if holes:
            say(f"      gaps over 2 min in Kalshi readings (e.g. the Mac asleep): {len(holes)}, "
                f"{sum(h for _, h in holes) / 60:.0f} min in all, longest {max(h for _, h in holes) / 60:.0f} min at "
                f"{time.strftime('%H:%M', time.localtime(max(holes, key=lambda x: x[1])[0]))}")
        vers = [s["ml"][4] for s in ps if s.get("ml")]
        bad = sum(1 for a, b in zip(vers, vers[1:]) if b < a)
        if bad:
            say(f"      warning: Pinnacle moneyline version went backwards {bad} times when sorted by gen")


def section_levels(pairs):
    say("\n2. Level gap at Pinnacle's snapshot times (P - Kalshi mid, points; Kalshi reading within 45/90 s)")
    for label, sel in (("ML", lambda m: m == "ML"), ("spread", lambda m: m.startswith("spr")),
                       ("total", lambda m: m.startswith("tot"))):
        for phase in (False, True):
            d = [100 * (x["p"] - mid(x["k"])) for (gm, m), lst in pairs.items() if sel(m) for x in lst
                 if x["k"] and x["live"] == phase and 0.03 < x["p"] < 0.97]
            sp = [100 * (x["k"][2] - x["k"][1]) for (gm, m), lst in pairs.items() if sel(m) for x in lst
                  if x["k"] and x["live"] == phase and 0.03 < x["p"] < 0.97]
            if d:
                say(f"  {label:6} {'live' if phase else 'pre ':4}: n {len(d):4}  mean {st.mean(d):+.2f}  mean |gap| "
                    f"{st.mean(abs(v) for v in d):.2f}  median |gap| {st.median(abs(v) for v in d):.2f}  "
                    f"|gap| >= 2: {sum(abs(v) >= 2 for v in d)}  >= 4: {sum(abs(v) >= 4 for v in d)}  "
                    f"(Kalshi spread median {st.median(sp):.1f})")


def interp(ks, t, max_span):
    """Kalshi mid at t, linear between the two readings around t if they are at most max_span apart."""
    lo, hi = 0, len(ks)
    while lo < hi:
        m = (lo + hi) // 2
        if ks[m][0] < t:
            lo = m + 1
        else:
            hi = m
    if lo == 0 or lo >= len(ks):
        return None
    a, b = ks[lo - 1], ks[lo]
    if b[0] - a[0] > max_span:
        return None
    w = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0
    return mid(a) + w * (mid(b) - mid(a))


LAGS = (-120, -60, -30, -15, 0, 15, 30, 60, 120, 180, 300)


def section_lag_curve(pairs, kal):
    say("\n2b. Lag curve: mean |P(gen) - Kalshi mid(gen + L)| for shifts L (s). If Kalshi follows Pinnacle L s late, the "
        "minimum sits at L > 0;\n    at L < 0 if Kalshi leads. Kalshi interpolated between readings <= 45 s (ML) / 120 s "
        "(lists) apart; the same snapshots at every L.")
    for label, sel, span in (("ML", lambda m: m == "ML", 45), ("spread+total", lambda m: m != "ML", 120)):
        for phase in (False, True):
            rows = []
            for (gm, m), lst in pairs.items():
                if not sel(m):
                    continue
                ks = kal[(gm, m)]
                for x in lst:
                    if x["live"] != phase or not 0.03 < x["p"] < 0.97:
                        continue
                    v = [interp(ks, x["gen"] + L, span) for L in LAGS]
                    if all(y is not None for y in v):
                        rows.append((x["p"], v))
            if len(rows) < 3:
                continue
            curve = [st.mean(abs(p - v[i]) for p, v in rows) * 100 for i in range(len(LAGS))]
            best = LAGS[min(range(len(LAGS)), key=lambda i: curve[i])]
            say(f"  {label:12} {'live' if phase else 'pre '}: n {len(rows):4}  " +
                "  ".join(f"{L:+d}s {c:.2f}" for L, c in zip(LAGS, curve)) + f"   min at {best:+d} s")


def section_list_lag(rows, games, kal):
    """Kalshi's series list (used for spread/total prices) against the winner book: how stale is the list?"""
    LL = (0, 5, 10, 15, 20, 30, 45, 60, 90)
    pts = []
    for r in rows:
        if r["kind"] != "kal" or not r.get("lst") or r["game"] not in games:
            continue
        g = games[r["game"]]
        v = r["lst"].get(g["ml_home"])
        ks = kal.get((r["game"], "ML"))
        if not v or not ks or v[0] is None or v[1] is None or not v[0] < v[1]:
            continue
        b = [interp(ks, r["lst_t"] - L, 45) for L in LL]
        if all(y is not None for y in b):
            pts.append(((v[0] + v[1]) / 2, b, bool(r.get("live"))))
    say("\n2c. Staleness of Kalshi's series list (spread/total prices) vs the order book, on the winner markets: mean "
        "|list mid(t) - book mid(t - L)| (pts)")
    for phase in (False, True):
        ps = [p for p in pts if p[2] == phase]
        if len(ps) < 3:
            continue
        curve = [st.mean(abs(m - b[i]) for m, b, _ in ps) * 100 for i in range(len(LL))]
        best = LL[min(range(len(LL)), key=lambda i: curve[i])]
        say(f"  {'live' if phase else 'pre '}: n {len(ps):4}  " + "  ".join(f"{L}s {c:.2f}" for L, c in zip(LL, curve)) +
            f"   best match {best} s behind the book")


def section_gap_closing(pairs, kal):
    say("\n3. Who closes the gap. Slope of each venue's move toward the other on the gap G = P - K at a Pinnacle "
        "snapshot\n   (1 = that venue closed the whole gap, 0 = no move toward the other). Clusters: game x 30 min.")
    for label, sel in (("ML", lambda m: m == "ML"), ("spread+total", lambda m: m != "ML")):
        for phase in (False, True, None):
            # next Pinnacle snapshot
            items = []
            for (gm, m), lst in pairs.items():
                if not sel(m):
                    continue
                ks = kal[(gm, m)]
                tol = TOL_ML if m == "ML" else TOL_LIST
                for a, b in zip(lst, lst[1:]):
                    if phase is not None and (a["live"] != phase or b["live"] != phase):
                        continue
                    if b["gen"] - a["gen"] > MAX_PIN_GAP or not a["k"] or not b["k"] or not 0.03 < a["p"] < 0.97:
                        continue
                    G = a["p"] - mid(a["k"])
                    items.append(dict(cl=cluster(gm, a["gen"]), G=G, dK=mid(b["k"]) - mid(a["k"]), dP=b["p"] - a["p"],
                                      dt=b["gen"] - a["gen"]))
                    for h in HORIZONS:
                        k2 = nearest(ks, a["gen"] + h, tol)
                        items[-1][f"k{h}"] = None if k2 is None else mid(k2) - mid(a["k"])
            n_all = len(items)
            # gaps inside Kalshi's 1-cent spread (mid steps of 0.5 pt) carry no signal and make the slope explode
            # in play, where both venues move several points between snapshots
            items = [i for i in items if abs(i["G"]) >= MIN_GAP]
            if len(items) < 3:
                continue
            ph = "live" if phase else ("pre " if phase is False else "all ")
            bk = boot_ratio(items, lambda i: i["dK"] * i["G"], lambda i: i["G"] ** 2)
            bp = boot_ratio(items, lambda i: -i["dP"] * i["G"], lambda i: i["G"] ** 2)
            md = st.median(i["dt"] for i in items) / 60
            say(f"  {label:12} {ph}: {len(items):4} of {n_all} pairs with |G| >= {100 * MIN_GAP:.1f} pts (median {md:.1f} min apart)  Kalshi closes {fmt(bk[0], 1, 0)} "
                f"[{fmt(bk[1], 1, 0)}, {fmt(bk[2], 1, 0)}]  Pinnacle closes {fmt(bp[0], 1, 0)} [{fmt(bp[1], 1, 0)}, "
                f"{fmt(bp[2], 1, 0)}]")
            hs = []
            for h in HORIZONS:
                it = [i for i in items if i[f"k{h}"] is not None]
                if len(it) >= 3:
                    b = boot_ratio(it, lambda i: i[f"k{h}"] * i["G"], lambda i: i["G"] ** 2)
                    hs.append(f"+{h // 60} min {fmt(b[0], 1, 0)} [{fmt(b[1], 1, 0)}, {fmt(b[2], 1, 0)}] n {len(it)}")
            if hs:
                say(f"      Kalshi's share of the gap closed after the snapshot: " + "; ".join(hs))


def pin_events(pairs, kal):
    """Consecutive Pinnacle snapshots on one market that moved >= MOVE."""
    ev = []
    for (gm, m), lst in pairs.items():
        ks = kal[(gm, m)]
        tol = TOL_ML if m == "ML" else TOL_LIST
        for a, b in zip(lst, lst[1:]):
            if a["live"] != b["live"] or b["gen"] - a["gen"] > MAX_PIN_GAP:
                continue
            dP = b["p"] - a["p"]
            if abs(dP) < MOVE or not (0.03 < b["p"] < 0.97):
                continue
            e = dict(game=gm, mkt=m, cl=cluster(gm, b["gen"]), live=b["live"], gen=b["gen"], prev_gen=a["gen"],
                     known=max(a["recv"], b["recv"]), age=b["age"], p=b["p"], dP=dP, sgn=1 if dP > 0 else -1,
                     ka=a["k"], kb=b["k"], ks=ks, tol=tol)
            ev.append(e)
    return ev


def section_events(ev, pairs, kal):
    say(f"\n4. Pinnacle-move events (|change| >= {100 * MOVE:.0f} pts between consecutive snapshots, same phase, "
        f"<= {MAX_PIN_GAP // 60} min apart)")
    for label, sel in (("ML", lambda m: m == "ML"), ("spread+total", lambda m: m != "ML")):
        for phase in (False, True):
            es = [e for e in ev if sel(e["mkt"]) and e["live"] == phase and e["ka"] and e["kb"]]
            if not es:
                continue
            done = [(mid(e["kb"]) - mid(e["ka"])) / e["dP"] for e in es]
            gap = [100 * e["sgn"] * (e["p"] - mid(e["kb"])) for e in es]
            say(f"  {label:12} {'live' if phase else 'pre '}: {len(es)} events, median |move| "
                f"{100 * st.median(abs(e['dP']) for e in es):.1f} pts; Kalshi had already moved a median "
                f"{100 * st.median(done):.0f}% of it by the snapshot (mean {100 * st.mean(done):.0f}%); gap left in "
                f"Pinnacle's direction: median {st.median(gap):+.1f} pts")
            hs = []
            for h in HORIZONS:
                f = []
                for e in es:
                    k2 = nearest(e["ks"], e["gen"] + h, e["tol"])
                    if k2:
                        f.append(100 * e["sgn"] * (mid(k2) - mid(e["kb"])))
                if f:
                    hs.append(f"+{h // 60} min: mean {st.mean(f):+.2f}, toward {sum(v > 0 for v in f)}/{len(f)}, "
                              f"away {sum(v < 0 for v in f)}")
            if hs:
                say("      Kalshi's later move in Pinnacle's direction (pts): " + "; ".join(hs))
    # reverse: Kalshi moves, does Pinnacle follow?
    say("  Reverse (Kalshi's ML mid moves >= 2 pts between readings <= 60 s apart; Pinnacle's last snapshot before vs "
        "its first one after, <= 15 min):")
    for phase in (False, True):
        n = same = opp = flat = 0
        ratios = []
        for (gm, m), lst in pairs.items():
            if m != "ML":
                continue
            ks = kal[(gm, m)]
            for a, b in zip(ks, ks[1:]):
                if b[0] - a[0] > 60 or bool(b[5]) != phase:
                    continue
                dK = mid(b) - mid(a)
                if abs(dK) < MOVE:
                    continue
                before = [x for x in lst if x["gen"] <= a[0]]
                after = [x for x in lst if b[0] <= x["gen"] <= b[0] + 900]
                if not before or not after or a[0] - before[-1]["gen"] > 900:
                    continue
                dP = after[0]["p"] - before[-1]["p"]
                n += 1
                if abs(dP) < 0.005:
                    flat += 1
                elif dP * dK > 0:
                    same += 1
                else:
                    opp += 1
                ratios.append(dP / dK)
        if n:
            say(f"    {'live' if phase else 'pre '}: {n} Kalshi moves; Pinnacle then moved the same way {same}, the other "
                f"way {opp}, < 0.5 pt {flat}; median ratio of Pinnacle's move to Kalshi's {st.median(ratios):+.2f}")


def results_for(tickers, use_net=True):
    path = os.path.join(HERE, "results.json")
    res = json.load(open(path)) if os.path.exists(path) else {}
    need = [t for t in tickers if t not in res]
    if use_net and need:
        for i in range(0, len(need), 20):
            try:
                d = K.kalshi("/markets", ttl=0, tickers=",".join(need[i:i + 20]), limit=100)
            except Exception as e:
                say("  (results lookup failed:", repr(e)[:120], ")")
                break
            for m in d.get("markets", []):
                if m.get("result") in ("yes", "no") and m.get("status") in ("settled", "finalized", "determined"):
                    res[m["ticker"]] = 1 if m["result"] == "yes" else 0
        with open(path, "w") as f:
            json.dump(res, f)
    return res


def trade(e, ks, tol, entry_t, res_yes, edge_min=None):
    """Buy the side Pinnacle moved toward at Kalshi's ask, at the first reading at or after entry_t."""
    x = first_after(ks, entry_t, tol)
    if not x:
        return None
    t, bid, ask = x[0], x[1], x[2]
    if e["sgn"] > 0:
        price, fair, size = ask, e["p"], x[3]
    else:
        price, fair, size = 1 - bid, 1 - e["p"], x[4]
    cost = price + fee(price)
    if edge_min is not None and fair - cost < edge_min:
        return None
    if not 0.02 <= price <= 0.98:
        return None
    out = dict(cl=e["cl"], cost=cost, price=price, edge=fair - cost, size=size, wait=t - entry_t)
    for h in HORIZONS:
        y = nearest(ks, t + h, tol)
        if y:
            m = mid(y) if e["sgn"] > 0 else 1 - mid(y)
            sell = y[1] if e["sgn"] > 0 else 1 - y[2]
            out[f"mid{h}"] = m - cost
            out[f"bid{h}"] = sell - fee(sell) - cost
    if res_yes is not None:
        out["settle"] = (res_yes if e["sgn"] > 0 else 1 - res_yes) - cost
    return out


def section_trades(ev, pairs, kal, tick, games, use_net):
    say("\n5. Trades: buy on Kalshi the side Pinnacle moved toward (>= 2 pts), at the ask + taker fee; per contract")
    tickers = sorted({tick[(e["game"], e["mkt"])] for e in ev})
    res = results_for(tickers, use_net)
    say(f"  settled markets known: {sum(t in res for t in tickers)} of {len(tickers)} traded")
    gap_ev = []
    for (gm, m), lst in pairs.items():                  # every snapshot with a gap, for the gap rule
        for x in lst:
            if x["k"] and 0.03 < x["p"] < 0.97:
                G = x["p"] - mid(x["k"])
                gap_ev.append(dict(game=gm, mkt=m, cl=cluster(gm, x["gen"]), live=x["live"], gen=x["gen"],
                                   known=x["recv"], p=x["p"], sgn=1 if G > 0 else -1, ks=kal[(gm, m)],
                                   tol=TOL_ML if m == "ML" else TOL_LIST))
    rules = [("move, any price", ev, None), ("move, edge vs Pinnacle >= 0 after fee", ev, 0.0),
             ("move, edge >= 2 pts", ev, 0.02), ("gap rule: any snapshot, edge >= 2 pts", gap_ev, 0.02),
             ("gap rule: edge >= 4 pts", gap_ev, 0.04)]
    for label, sel in (("ML", lambda m: m == "ML"), ("spread+total", lambda m: m != "ML")):
        for rname, events, emin in rules:
            for timing in ("fresh feed (at gen)", "keyless feed (at receipt)"):
                for phase in (False, True):
                    trs = []
                    for e in events:
                        if not sel(e["mkt"]) or e["live"] != phase:
                            continue
                        t0 = e["gen"] if timing.startswith("fresh") else e["known"]
                        r = trade(e, e["ks"], e["tol"], t0, res.get(tick[(e["game"], e["mkt"])]), emin)
                        if r:
                            trs.append(r)
                    if not trs:
                        continue
                    parts = []
                    for key in [f"mid{h}" for h in HORIZONS] + ["bid300", "settle"]:
                        it = [r for r in trs if key in r]
                        if len(it) < 2:
                            continue
                        b = boot_ratio(it, lambda r: r[key], lambda r: r["cost"])
                        nm = {"mid60": "mid+1m", "mid300": "mid+5m", "mid900": "mid+15m", "bid300": "sell+5m",
                              "settle": "settle"}[key]
                        parts.append(f"{nm} {fmt(b[0], 1)} [{fmt(b[1], 1, 0)},{fmt(b[2], 1, 0)}] n{len(it)}")
                    say(f"  {label:12} {'live' if phase else 'pre '} | {rname:38} | {timing:25} | n {len(trs):3}, "
                        f"avg px {st.mean(r['price'] for r in trs):.2f}, median ask size "
                        f"{st.median(r['size'] or 0 for r in trs):.0f}")
                    if parts:
                        say("        return on cost: " + "; ".join(parts))


def main():
    use_net = "--no-results" not in sys.argv
    rows = load()
    games, kal, pin, tick = series(rows)
    say(f"Pinnacle vs Kalshi lag, {time.strftime('%Y-%m-%d %H:%M')} local; {len(rows)} lines; "
        f"games {len(games)}; Kalshi markets {len(kal)}")
    pairs = pairs_for(games, kal, pin)
    section_coverage(games, kal, pin, pairs)
    section_levels(pairs)
    section_lag_curve(pairs, kal)
    section_list_lag(rows, games, kal)
    section_gap_closing(pairs, kal)
    ev = pin_events(pairs, kal)
    section_events(ev, pairs, kal)
    section_trades(ev, pairs, kal, tick, games, use_net)
    say("\nCaveats: one night, five games; spread/total markets of one game move together (one Pinnacle move counts on "
        "many lines), so their n overstates independent evidence; Pinnacle's own price can lag its origin by the "
        "CDN refresh, and gen is only accurate to ~1 s; Kalshi's spread/total prices come from the series list, "
        "which lags the book; marks at the mid ignore the cost of getting out (see sell+5m).")
    with open(os.path.join(HERE, "analysis.txt"), "w") as f:
        f.write("\n".join(OUT) + "\n")


if __name__ == "__main__":
    main()
