"""Step 3: tables for the three questions (no network). Reads quotes.json.gz and markets.json.gz, writes results.txt
and summary.json in research/sweep/long_dated/.

(a) favourite-longshot by horizon (1 h, 1 d, 7 d, 30 d before close) and category: K.show tables (YES / NO taken at the
    ask after the fee; resting bids as the every-bid-fills upper bound) and calibration against the mid.
(b) near-certain yield: either side's ask 90-99c (bid at least 1c, so 99c is the top) at 1 d / 3 d / 7 d / 30 d before close, held to settlement: return per
    dollar after the fee, how often it fails, return per year of capital tied up (quote time to settlement_ts), and the
    excess over 4 % a year simple interest.
(c) data-release series (CPI, jobs, GDP, Fed, gas, ...) at 1 d and 1 h before close (they close a minute before the
    release): calibration and taker returns by family.

Timing classes (per series, from the listing; see timing_classes): "fixed" = closes at a time set in advance (data
releases, daily approval, deadlines); "event" = every market of an event closes together when it resolves (elections
when called: a known night; who-will-be-named markets: an unknown day); "trigger" = YES markets close early when the
event happens (by-date and threshold markets). Only "fixed" (and elections among "event") give horizons one could
trade on a schedule. In "trigger" series "close minus h" is h before the news for YES markets but h before the
deadline for NO markets, which flatters cheap YES; in news-timed "event" series it is h before an announcement
nobody could time.
"""
import gzip
import json
import math
import os
import random
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_STALE = {"1h": 48 * 3600, "1d": 48 * 3600, "3d": 3 * 86400, "7d": 7 * 86400, "30d": 7 * 86400}
HSEC = {"1h": 3600, "1d": 86400, "3d": 3 * 86400, "7d": 7 * 86400, "30d": 30 * 86400}
COARSE = [(0.02, 0.20), (0.20, 0.45), (0.45, 0.55), (0.55, 0.80), (0.80, 0.90), (0.90, 0.99)]
CATS = ["Elections", "Politics", "Economics", "Science and Technology", "Companies", "Health", "World", "Social",
        "Transportation"]
FAMILIES = [
    ("Fed decision / rate", lambda s: s in ("KXFEDDECISION", "KXFED")),
    ("Other central banks", lambda s: s.startswith("KXCBDECISION")),
    ("CPI / inflation", lambda s: s in ("KXCPIYOY", "KXCPI", "KXCPICORE", "KXCPICOREYOY", "KXECONSTATCPIYOY",
                                        "KXECONSTATCPI", "KXECONSTATCORECPIYOY", "KXECONSTATCPICORE", "KXUSGASCPI",
                                        "KXPCECORE", "KXEGGS")),
    ("Jobs (payrolls, U-3, claims)", lambda s: s in ("KXPAYROLLS", "KXU3", "KXJOBLESSCLAIMS", "KXECONSTATU3", "KXUE")),
    ("GDP", lambda s: s == "KXGDP"),
    ("Gas / diesel (AAA, daily-weekly-monthly)", lambda s: s.startswith("KXAAAGAS") or s.startswith("KXDIESEL")
     or s == "KXGAS"),
    ("Mortgage rates", lambda s: s in ("KX30YMORTW", "KXFRM")),
    ("TSA / MTA counts", lambda s: s in ("KXTSAW", "KXTSA", "KXMTA")),
    ("Trump approval (RCP, daily)", lambda s: s == "KXTRUMPAPPROVE"),
]


def family(s):
    for name, f in FAMILIES:
        if f(s):
            return name
    return None


def load():
    with gzip.open(os.path.join(HERE, "quotes.json.gz"), "rt") as f:
        qs = json.load(f)
    with gzip.open(os.path.join(HERE, "markets.json.gz"), "rt") as f:
        ms = json.load(f)
    return qs, ms


def _odd(t):
    return t[17:19] != "00" or "." in t


def timing_classes(ms):
    """Per series: "fixed" if under 10 % of its markets closed at an odd second (Kalshi closes scheduled markets on the
    minute and triggered ones when the outcome is known); "trigger" if the odd closes are mostly YES markets (the market
    closes early when the event happens: by-date and threshold markets); else "event" (all markets of an event close
    together when it resolves: elections when called, who-will-be-named markets when announced)."""
    tot, odd, yes, oy = Counter(), Counter(), Counter(), Counter()
    for m in ms:
        if m.get("result") not in ("yes", "no") or not m.get("close_time"):
            continue
        s = m["series"]
        tot[s] += 1
        yes[s] += m["result"] == "yes"
        if _odd(m["close_time"]):
            odd[s] += 1
            oy[s] += m["result"] == "yes"
    cls = {}
    for s in tot:
        share = odd[s] / tot[s]
        if share < 0.10:
            cls[s] = "fixed"
        elif odd[s] >= 3 and oy[s] / odd[s] - yes[s] / tot[s] > 0.2:
            cls[s] = "trigger"
        else:
            cls[s] = "event"
    return cls, odd, tot


def rows_for(qs, h, cls, pred=lambda m: True):
    out = []
    for m in qs:
        if not pred(m):
            continue
        q = m["q"].get(h)
        if not q:
            continue
        bid, ask, end = q
        t = m["_close"] - HSEC[h]
        if h not in ("1h", "1d"):
            t = t - ((t - 5 * 3600) % 86400)
        if t - end > MAX_STALE[h]:
            continue
        yes = 1 if m["result"] == "yes" else 0
        mk = m["mult"] if (m.get("fee_type") or "").endswith("maker_fees") else 0.0
        settle = K.ts(m["settlement_ts"]) if m.get("settlement_ts") else m["_close"]
        out.extend(K.legs(bid, ask, yes, group=m["event_ticker"], when=m["_close"], mult=m["mult"] or 0.0,
                          maker_mult=mk, series=m["series"], cat=m["category"], cls=cls.get(m["series"], "fixed"),
                          t=t, settle=settle, ticker=m["ticker"]))
    return out


def quote_count(qs, h, pred=lambda m: True):
    """Quotes found at h, and how many the spread filter (or a missing side) drops."""
    n = kept = 0
    for m in qs:
        if not pred(m) or not m["q"].get(h):
            continue
        bid, ask, end = m["q"][h]
        n += 1
        if bid is not None and ask is not None and 0 < bid < ask < 1 and ask - bid <= 0.06 + 1e-9:
            kept += 1
    return n, kept


def boot(groups, stat, n=1000, seed=7):
    keys = list(groups)
    rnd = random.Random(seed)
    sims = []
    for _ in range(n):
        s = [r for k in rnd.choices(keys, k=len(keys)) for r in groups[k]]
        v = stat(s)
        if v is not None:
            sims.append(v)
    sims.sort()
    if not sims:
        return None
    return sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1]


def calib(rows, bands=K.BANDS):
    """Win rate against the mid, per mid band (YES side, one row per quote), 90 % range by event."""
    rs = [r for r in rows if r["side"] == "YES taker"]
    out = []
    for lo, hi in bands:
        b = [r for r in rs if lo <= r["mid"] < hi]
        if len(b) < 5:
            continue
        g = defaultdict(list)
        for r in b:
            g[r["group"]].append(r)
        st = lambda s: sum(r["win"] - r["mid"] for r in s) / len(s) if s else None
        ci = boot(g, st)
        out.append(dict(band=f"{lo:.2f}-{hi:.2f}", n=len(b), events=len(g),
                        mid=sum(r["mid"] for r in b) / len(b), won=sum(r["win"] for r in b) / len(b),
                        diff=st(b), ci=ci))
    return out


def show_calib(rows, title, bands=K.BANDS):
    lines = [f"  {title}: win rate against the mid (YES), 90% range from resampling events",
             "    mid band     n  events  avg mid   won     won-mid   90% range"]
    for r in calib(rows, bands):
        ci = r["ci"]
        lines.append(f"    {r['band']} {r['n']:6} {r['events']:6}   {r['mid']:.3f}  {100 * r['won']:5.1f}%  "
                     f"{100 * r['diff']:+6.1f} pt  [{100 * ci[0]:+5.1f}, {100 * ci[1]:+5.1f}]")
    return "\n".join(lines)


def _logit(p):
    p = min(max(p, 0.005), 0.995)
    return math.log(p / (1 - p))


def logit_fit(rs):
    """Logistic regression of the outcome on logit(mid): (a, b). b > 1 = longshots overpriced and favourites
    underpriced (favourite-longshot bias); b < 1 = prices too extreme; b = 1, a = 0 = calibrated."""
    xs = [_logit(r["mid"]) for r in rs]
    ys = [r["win"] for r in rs]
    a, b = 0.0, 1.0
    for _ in range(25):
        ga = gb = haa = hab = hbb = 0.0
        for x, y in zip(xs, ys):
            z = a + b * x
            p = 1 / (1 + math.exp(-z)) if z > -30 else 0.0
            w = p * (1 - p)
            ga += y - p
            gb += (y - p) * x
            haa += w
            hab += w * x
            hbb += w * x * x
        det = haa * hbb - hab * hab
        if det <= 1e-12:
            return None
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a, b = a + da, b + db
        if abs(da) + abs(db) < 1e-7:
            break
    return a, b


def slope(rows, reps=300):
    rs = [r for r in rows if r["side"] == "YES taker"]
    if len(rs) < 30 or len({r["win"] for r in rs}) < 2:
        return None
    fit = logit_fit(rs)
    if not fit:
        return None
    g = defaultdict(list)
    for r in rs:
        g[r["group"]].append(r)
    ci = boot(g, lambda s: (logit_fit(s) or (None, None))[1] if len({r["win"] for r in s}) > 1 else None, n=reps)
    return dict(a=fit[0], b=fit[1], ci=ci, n=len(rs), events=len(g))


def fmt_slope(s):
    if not s:
        return "  calibration slope: too few"
    ci = s["ci"] or (float("nan"), float("nan"))
    return (f"  calibration slope b {s['b']:.2f} [{ci[0]:.2f}, {ci[1]:.2f}], intercept {s['a']:+.2f} (n {s['n']}, "
            f"{s['events']} events; b > 1 = longshots overpriced / favourites underpriced)")


def brier(rows):
    rs = [r for r in rows if r["side"] == "YES taker"]
    if not rs:
        return None
    return sum((r["mid"] - r["win"]) ** 2 for r in rs) / len(rs), len(rs)


def yield_stats(rows, lo=0.90, hi=0.99, rate=0.04):
    """Near-certain side bought at the ask: per dollar, per year of capital, failures, excess over simple interest."""
    rs = [r for r in rows if r["side"] in ("YES taker", "NO taker") and lo <= r["price"] < hi]
    if not rs:
        return None
    g = defaultdict(list)
    for r in rs:
        r["years"] = max(r["settle"] - r["t"], 3600) / (365.25 * 86400)
        g[r["group"]].append(r)
    roi = lambda s: (sum(r["win"] - r["cost"] for r in s) / sum(r["cost"] for r in s)) if s else None
    ann = lambda s: (sum(r["win"] - r["cost"] for r in s) / sum(r["cost"] * r["years"] for r in s)) if s else None
    exc = lambda s: (sum(r["win"] - r["cost"] - r["cost"] * rate * r["years"] for r in s) / sum(r["cost"] for r in s)) if s else None
    gd = defaultdict(list)
    for r in rs:
        gd[int(r["when"] // 86400)].append(r)
    fails = [r for r in rs if not r["win"]]
    yrs = sorted(r["years"] for r in rs)
    ws = sorted(r["when"] for r in rs)
    cut = ws[len(ws) // 2]
    return dict(n=len(rs), events=len(g), avg_price=sum(r["price"] for r in rs) / len(rs),
                fail_rate=len(fails) / len(rs), implied_fail=1 - sum(r["price"] for r in rs) / len(rs),
                fail_events=len({r["group"] for r in fails}), roi=roi(rs), roi_ci=boot(g, roi),
                days=len(gd), roi_ci_day=boot(gd, roi),
                ann=ann(rs), ann_ci=boot(g, ann), excess=exc(rs), excess_ci=boot(g, exc),
                breakeven_fail=1 - sum(r["cost"] for r in rs) / len(rs),
                fail_days=len({int(r["when"] // 86400) for r in fails}),
                fail_hi_events=wilson_hi(len({r["group"] for r in fails}), len(g)),
                fail_hi_days=wilson_hi(len({int(r["when"] // 86400) for r in fails}), len(gd)),
                median_days=365.25 * yrs[len(yrs) // 2], h1=roi([r for r in rs if r["when"] < cut]),
                h2=roi([r for r in rs if r["when"] >= cut]))


def wilson_hi(k, n, z=1.2816):
    """One-sided 90 % upper bound on a rate with k of n (Wilson score)."""
    if n == 0:
        return None
    ph = k / n
    return min(1.0, (ph + z * z / (2 * n) + z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))) / (1 + z * z / n))


def fmt_yield(y):
    if not y:
        return "    (none)"
    p = lambda x: "  -  " if x is None else f"{100 * x:+6.1f}%"
    ci = lambda c: "[   -  ,   -  ]" if not c else f"[{p(c[0])}, {p(c[1])}]"
    return (f"    n {y['n']:5}  events {y['events']:4}  avg px {y['avg_price']:.3f}  failed {100 * y['fail_rate']:.1f}% "
            f"(price implied {100 * y['implied_fail']:.1f}%, {y['fail_events']} events)  median hold {y['median_days']:.1f} d\n"
            f"      return {p(y['roi'])} {ci(y['roi_ci'])} (by close day, {y['days']} days: {ci(y['roi_ci_day'])})  per year of capital {p(y['ann'])} {ci(y['ann_ci'])}  "
            f"over 4%/yr interest {p(y['excess'])} {ci(y['excess_ci'])}  halves {p(y['h1'])} / {p(y['h2'])}\n"
            f"      break-even failure rate {100 * y['breakeven_fail']:.1f}%; events with a failure {y['fail_events']} of "
            f"{y['events']} (90% upper {100 * y['fail_hi_events']:.1f}%), close days with one {y['fail_days']} of "
            f"{y['days']} (90% upper {100 * y['fail_hi_days']:.1f}%)")


def side_ret(rows, lo, hi, key="group"):
    """Buy whichever side's ask is in [lo, hi) (taker, fee): n, events, avg price, won, return, 90 % range."""
    rs = [r for r in rows if r["side"] in ("YES taker", "NO taker") and lo <= r["price"] < hi]
    if not rs:
        return None
    g = defaultdict(list)
    for r in rs:
        g[r[key] if key != "day" else int(r["when"] // 86400)].append(r)
    roi = lambda s: (sum(r["win"] - r["cost"] for r in s) / sum(r["cost"] for r in s)) if s else None
    ws = sorted(r["when"] for r in rs)
    cut = ws[len(ws) // 2]
    return dict(n=len(rs), events=len(g), px=sum(r["price"] for r in rs) / len(rs),
                won=sum(r["win"] for r in rs) / len(rs), roi=roi(rs), ci=boot(g, roi),
                h1=roi([r for r in rs if r["when"] < cut]), h2=roi([r for r in rs if r["when"] >= cut]))


def compact(rows, label, key="group"):
    """One line: quotes, events, calibration slope, longshots (2-20c) and favourites (80-99c) bought at the ask."""
    rs = [r for r in rows if r["side"] == "YES taker"]
    if len({r["group"] for r in rs}) < 10:
        return None
    nev = len({r["group"] for r in rs})
    if key == "day":
        rows = [dict(r, group=int(r["when"] // 86400)) for r in rows]
        label = f"{label} ({len({int(r['when'] // 86400) for r in rs})} days)"
    sl = slope(rows, reps=200)
    p = lambda x: "   -  " if x is None else f"{100 * x:+5.1f}%"

    def part(d):
        if not d:
            return " " * 44
        ci = d["ci"] or (None, None)
        return f"n {d['n']:5} px {d['px']:.2f} won {100 * d['won']:5.1f}% {p(d['roi'])} [{p(ci[0])},{p(ci[1])}] h {p(d['h1'])}/{p(d['h2'])}"
    slt = "   -              " if not sl or not sl["ci"] else f"{sl['b']:4.2f} [{sl['ci'][0]:4.2f},{sl['ci'][1]:4.2f}]"
    return (f"  {label:34} {len(rs):6} {nev:5}  {slt}  LONG {part(side_ret(rows, 0.02, 0.20, key))}"
            f"  FAV {part(side_ret(rows, 0.80, 1.0, key))}")


COMPACT_HEAD = ("  label                              quotes events slope b [90%]      longshots: either side at 2-20c, "
                "taker after fee                       favourites: either side at 80-99c")


def interesting(rows, label, found):
    """Cells meeting the bar: 90 % range excludes zero, both halves agree in sign, 30+ events."""
    for side in ("YES taker", "NO taker", "YES maker", "NO maker"):
        for r in K.table(rows, side):
            found["looked"] += 1
            ci = r["ci90"]
            if not ci or r["groups"] < 30 or r["half1"] is None or r["half2"] is None:
                continue
            if (ci[0] > 0 and r["half1"] > 0 and r["half2"] > 0) or (ci[1] < 0 and r["half1"] < 0 and r["half2"] < 0):
                found["cells"].append(dict(label=label, **r))


def main():
    qs, ms = load()
    for m in qs:
        m["_close"] = K.ts(m["close_time"])
    cls, odd, tot = timing_classes(ms)
    out = []
    P = out.append
    summary = {}
    found = {"looked": 0, "cells": []}

    # unusual results
    res = Counter(m.get("result") for m in ms)
    P(f"Markets listed: {len(ms)} in {len({m['series'] for m in ms})} series; result values {dict(res)}")
    oddres = [m for m in ms if m.get("result") not in ("yes", "no")]
    P(f"Markets with a result other than yes/no: {len(oddres)}")
    for s, n in Counter(m["series"] for m in oddres).most_common(15):
        ex = next(m for m in oddres if m["series"] == s)
        P(f"   {s:26} {n:5}  e.g. {ex['ticker']} result={ex.get('result')!r} status={ex.get('status')} "
          f"value={ex.get('settlement_value_dollars')}")
    scal = Counter(m.get("market_type") for m in ms)
    P(f"Market types: {dict(scal)}")
    P(f"Quoted markets: {len(qs)} ({sum(1 for m in qs if m['hist'])} historical, sampled; "
      f"{sum(1 for m in qs if not m['hist'])} recent, all)")
    P("Series timing classes: " + ", ".join(f"{c} {sum(1 for v in cls.values() if v == c)}" for c in ("fixed", "event", "trigger")))
    for c in ("event", "trigger"):
        top = sorted((s for s in cls if cls[s] == c), key=lambda s: -tot[s])[:20]
        P(f"   {c}: " + ", ".join(f"{s}({tot[s]})" for s in top))
    P("")

    # compact summary
    P("=" * 100)
    P("SUMMARY (a): per horizon and timing class; slope b from a logistic fit of the outcome on logit(mid), 90% range by event")
    P(COMPACT_HEAD)
    for h in ("1h", "1d", "7d", "30d"):
        rows = rows_for(qs, h, cls)
        for c in ("fixed", "event", "trigger"):
            rc = [r for r in rows if r["cls"] == c]
            line = compact(rc, f"{h} {c} all categories")
            if line:
                P(line)
            for cat in CATS:
                line = compact([r for r in rc if r["cat"] == cat], f"{h} {c} {cat}")
                if line:
                    P(line)
        ev = [r for r in rows if r["cls"] == "event" and r["cat"] == "Elections"]
        line = compact(ev, f"{h} event Elections, by close day", key="day")
        if line:
            P(line)
    P("")
    P("SUMMARY (c): data-release families (90% ranges resample whole release days: one CPI print moves every CPI market)")
    P(COMPACT_HEAD)
    for name, f in FAMILIES:
        for h in ("1d", "1h"):
            rows = rows_for(qs, h, cls, lambda m, f=f: f(m["series"]))
            line = compact(rows, f"{h} {name[:30]}", key="day")
            if line:
                P(line)
    P("")

    # (a) favourite-longshot
    P("=" * 100)
    P("(a) FAVOURITE-LONGSHOT by horizon (quote = last hourly candle before close - h; 3d/7d/30d at the daily boundary)")
    for h in ("1h", "1d", "7d", "30d"):
        n, kept = quote_count(qs, h)
        rows = rows_for(qs, h, cls)
        P("-" * 100)
        P(f"[{h}] quotes found {n}, kept with spread <= 6c {kept} ({100 * kept / max(n, 1):.0f}%); events "
          f"{len({r['group'] for r in rows})}")
        for c in ("fixed", "event", "trigger"):
            rc = [r for r in rows if r["cls"] == c]
            if not rc:
                continue
            b = brier(rc)
            P(K.show(rc, title=f"  ALL CATEGORIES, {c}-date series, {h} before close (Brier of mid {b[0]:.4f}, n {b[1]})",
                     sides=("YES taker", "NO taker", "YES maker", "NO maker")))
            P(show_calib(rc, f"ALL, {c}, {h}"))
            sl = slope(rc)
            P(fmt_slope(sl))
            interesting(rc, f"ALL {c} {h}", found)
            summary.setdefault("a", {}).setdefault(h, {})[c] = dict(
                yes=K.table(rc, "YES taker"), no=K.table(rc, "NO taker"), calib=calib(rc), brier=b, slope=sl)
        for cat in CATS:
            rc = [r for r in rows if r["cat"] == cat]
            if len({r["group"] for r in rc}) < 10:
                continue
            for c in ("fixed", "event", "trigger"):
                rcc = [r for r in rc if r["cls"] == c]
                if len({r["group"] for r in rcc}) < 10:
                    continue
                P(K.show(rcc, title=f"  {cat}, {c} series, {h} before close ({len(rcc) // 4} quotes, "
                                    f"{len({r['group'] for r in rcc})} events)", sides=("YES taker", "NO taker")))
                interesting(rcc, f"{cat} {c} {h}", found)

    # (b) near-certain yield
    P("=" * 100)
    P("(b) NEAR-CERTAIN YIELD: the side whose ask is 90-99c, bought at the ask (fee), held to settlement")
    for h in ("1d", "3d", "7d", "30d"):
        rows = rows_for(qs, h, cls)
        P("-" * 100)
        for c in ("fixed", "event", "trigger", None):
            rc = [r for r in rows if c is None or r["cls"] == c]
            for lo, hi in ((0.90, 1.0), (0.90, 0.95), (0.95, 0.98), (0.98, 1.0)):
                y = yield_stats(rc, lo, hi)
                P(f"  [{h}] {c or 'all'} series, ask {lo:.2f}-{hi:.2f}:")
                P(fmt_yield(y))
                if y and lo == 0.90 and hi == 1.0:
                    summary.setdefault("b", {}).setdefault(h, {})[c or "all"] = y
        for cat in CATS:
            for c in ("fixed", "event", "trigger"):
                rc = [r for r in rows if r["cat"] == cat and r["cls"] == c]
                y = yield_stats(rc, 0.90, 1.0)
                if y and y["events"] >= 10:
                    P(f"  [{h}] {cat}, {c} series, ask 0.90-1.00:")
                    P(fmt_yield(y))
        # the 2026 midterms dominate the election quotes: show the rest without them
        mo = lambda r: time.strftime("%Y-%m", time.gmtime(r["when"]))
        for lab, rc in (("non-election markets", [r for r in rows if r["cat"] != "Elections"]),
                        ("everything except elections closing 2026-11",
                         [r for r in rows if not (r["cat"] == "Elections" and mo(r) == "2026-11")])):
            for lo, hi in ((0.90, 1.0), (0.95, 0.98)):
                y = yield_stats(rc, lo, hi)
                if y:
                    P(f"  [{h}] {lab}, ask {lo:.2f}-{hi:.2f}:")
                    P(fmt_yield(y))
        # elections by close month (one election night is one draw, not hundreds)
        el = [r for r in rows if r["cat"] == "Elections"]
        first = {}
        for r in el:
            k = (r["series"], time.strftime("%Y-%m", time.gmtime(r["when"])))
            first[k] = min(first.get(k, r["when"]), r["when"])
        pre = [r for r in el if r["t"] < first[(r["series"], time.strftime("%Y-%m", time.gmtime(r["when"])))] - 4 * 3600]
        post = [r for r in el if r not in pre]
        for lab, rc in (("before the series' first call that month (pre-vote)", pre), ("after it (counting)", post)):
            y = yield_stats(rc, 0.90, 1.0)
            if y:
                P(f"  [{h}] Elections, quote {lab}, ask 0.90-1.00:")
                P(fmt_yield(y))
        months = Counter(time.strftime("%Y-%m", time.gmtime(r["when"])) for r in el if r["side"] == "YES taker")
        P(f"  [{h}] Elections by close month (quotes): " + ", ".join(f"{k} {v}" for k, v in sorted(months.items())))
        for mo in sorted(months):
            rc = [r for r in el if time.strftime("%Y-%m", time.gmtime(r["when"])) == mo]
            y = yield_stats(rc, 0.90, 1.0)
            if y and y["n"] >= 10:
                P(f"  [{h}] Elections closing {mo}, ask 0.90-1.00:")
                P(fmt_yield(y))

    # (c) data releases
    P("=" * 100)
    P("(c) DATA-RELEASE SERIES (close a minute before the release; AAA gas closes 23:59 ET the night before)")
    for name, f in FAMILIES:
        P("-" * 100)
        pred = lambda m, f=f: f(m["series"])
        ser = sorted({m["series"] for m in qs if f(m["series"])})
        P(f"{name}: series {', '.join(ser)}")
        for h in ("1d", "1h", "7d"):
            n, kept = quote_count(qs, h, pred)
            rows = rows_for(qs, h, cls, pred)
            if len({r["group"] for r in rows}) < 8:
                continue
            b = brier(rows)
            P(K.show(rows, title=f"  {name}, {h} before close: quotes {n}, kept {kept}; events "
                                 f"{len({r['group'] for r in rows})}; Brier of mid {b[0]:.4f}",
                     sides=("YES taker", "NO taker", "YES maker", "NO maker"), bands=COARSE))
            P(show_calib(rows, f"{name}, {h}", bands=COARSE))
            sl = slope(rows)
            P(fmt_slope(sl))
            interesting(rows, f"DATA {name} {h}", found)
            summary.setdefault("c", {}).setdefault(name, {})[h] = dict(
                yes=K.table(rows, "YES taker", COARSE), no=K.table(rows, "NO taker", COARSE),
                calib=calib(rows, COARSE), brier=b, slope=sl,
                quotes=n, kept=kept, events=len({r["group"] for r in rows}))

    P("=" * 100)
    P(f"CELLS LOOKED AT: {found['looked']}; meeting the bar (90% range excludes zero, both halves same sign, 30+ events): "
      f"{len(found['cells'])}")
    for c in sorted(found["cells"], key=lambda c: -abs(c["roi"])):
        P(f"  {c['label']:45} {c['side']:9} {c['band']} n {c['n']:5} ev {c['groups']:4} px {c['avg_price']:.3f} "
          f"won {100 * c['win_rate']:.1f}% ret {100 * c['roi']:+.1f}% [{100 * c['ci90'][0]:+.1f}, {100 * c['ci90'][1]:+.1f}] "
          f"halves {100 * c['half1']:+.1f} / {100 * c['half2']:+.1f}")
    summary["cells"] = found
    with open(os.path.join(HERE, "results.txt"), "w") as fo:
        fo.write("\n".join(out) + "\n")
    with open(os.path.join(HERE, "summary.json"), "w") as fo:
        json.dump(summary, fo, indent=1, default=str)
    print("\n".join(out))


if __name__ == "__main__":
    main()
