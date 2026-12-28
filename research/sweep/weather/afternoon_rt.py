"""Part 2a: the afternoon test (buy YES on the bracket holding the day's running high at local hour h, taker at that hour's
quote), rerun with only what free real-time feeds had published by h, each with its measured publication delay.

Same markets, quotes and fee as research/weather/latecheck.py: the nine daily-high series, Sep 1 - Dec 23 2026, the
close of the last hourly candle ending at or before h (research/weather/candles.json, read only), YES at the ask if
0.02 <= ask <= 0.98, fee 0.07 p(1-p). Ranges are 90%, resampling whole days.

Information sets (running max over the climate day, midnight to midnight local standard time):
  arch     hindsight: ASOS 1-minute archive sampled every 5 min (research/weather/obs5_runmax.json; published days later)
  metar    hourly METAR/SPECI T-group (exact degF) + 6-hour max groups, published obs + DELAY["metar"]
  metar+5  metar + the 5-minute ASOS-HFM obs (whole degC = two possible whole degF), published obs + DELAY["5min"]
  all      metar+5 + DSM (exact whole-degF max so far, as of a stated LST hour) + afternoon CLI, published entered + delay
L = lower bound of the running max, U = upper bound (they differ only through the whole-degC 5-minute obs).
Variants: "lower" = bracket holding L (what the earlier real-time test did); "pinned" = only when L and U share a bracket;
"dsm published" = "lower" on city-hours where an afternoon DSM (valid 12:00 LST or later) or the 4 PM CLI was already out.
Output: results_afternoon_rt.txt
"""
import collections
import datetime as dt
import json
import os
import random
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

W = os.path.join(wx.HERE, "..", "..", "weather")
DELAY = {"metar": 5 * 60, "5min": 12 * 60, "dsm": 2 * 60, "cli": 2 * 60}     # seconds; measured in rt_delays.txt
HOURS = (14, 15, 16, 17)
fee = lambda p: 0.07 * p * (1 - p)


def load():
    S = json.load(open(os.path.join(W, "settled.json")))
    H = json.load(open(os.path.join(W, "settled_hist.json")))
    C = json.load(open(os.path.join(W, "candles.json")))
    O5 = json.load(open(os.path.join(W, "obs5_runmax.json")))
    M = json.load(open(os.path.join(wx.HERE, "obs_metar.json")))
    P = json.load(open(os.path.join(wx.HERE, "obs_products.json")))
    return S, H, C, O5, M, P


def by_day(M, tz):
    """obs indexed by climate date (an obs at exactly midnight LST belongs to the day it ends)."""
    out = collections.defaultdict(list)
    for o in M:
        u = dt.datetime.fromtimestamp(o["t"] - 1, wx.UTC)
        out[(u + wx.std_offset(tz, u.date())).date()].append(o)
    return out


def info_sets(icao, tz, D, T, M, P, delay=DELAY):
    """{set: (L, U)} of the running max known at UTC time T (None if nothing yet). M: obs of climate day D."""
    start = dt.datetime.combine(D, dt.time(0), wx.UTC) - wx.std_offset(tz, D)
    s0, s1 = start.timestamp(), start.timestamp() + 86400
    ex, lo5, hi5 = [], [], []
    for o in M:
        t = o["t"]
        if not (s0 < t <= s1):
            continue
        if o["kind"] == "metar" and t + delay["metar"] <= T:
            if o["c10"] is not None:
                ex.append(wx.f_from_tenths(o["c10"]))
            elif o["cw"] is not None:
                fs = wx.whole_f_for_c(o["cw"])
                lo5.append(min(fs)); hi5.append(max(fs))
            if o.get("max6") is not None and t - 6 * 3600 >= s0 - 600:
                ex.append(wx.f_from_tenths(o["max6"]))
        elif o["kind"] == "5min" and o["cw"] is not None and t + delay["5min"] <= T:
            fs = wx.whole_f_for_c(o["cw"])
            lo5.append(min(fs)); hi5.append(max(fs))
    prod, pm = [], False
    for r in P:
        if r["kind"] == "DSM" and not r["final"] and r["max"] is not None:
            yr = 2026 if r["month"] >= 6 else 2027
            if dt.date(yr, r["month"], r["day"]) == D and r["entered"] + delay["dsm"] <= T:
                prod.append(r["max"])
                pm = pm or int(r["valid_lst"]) >= 1200
        elif r["kind"] == "CLI" and not r["final"] and r["max"] is not None and r["date"] == str(D):
            if r["entered"] + delay["cli"] <= T and r["entered"] > s0 + 10 * 3600:   # skip the morning CLI (yesterday's)
                prod.append(r["max"])
                pm = True
    out = {}
    if ex:
        out["metar"] = (max(ex), max(ex))
    if ex or lo5:
        out["metar+5"] = (max(ex + lo5), max(ex + hi5))
    if ex or lo5 or prod:
        L = max(ex + lo5 + prod)
        U = max(ex + hi5 + prod)
        out["all"] = (L, max(U, L))
        out["dsm_seen"] = bool(prod)
        out["dsm_pm"] = pm
    return out


def roi_ci(tr, reps=1000, seed=7):
    if not tr:
        return None
    rnd = random.Random(seed)
    byd = collections.defaultdict(list)
    for d, c, p in tr:
        byd[d].append((c, p))
    days = list(byd)
    f = lambda xs: sum(p - c for c, p in xs) / sum(c for c, p in xs)
    allx = [x for d in days for x in byd[d]]
    bs = sorted(f([x for d in rnd.choices(days, k=len(days)) for x in byd[d]]) for _ in range(reps))
    return len(allx), len(days), f(allx), bs[int(0.05 * reps)], bs[int(0.95 * reps) - 1], sum(p for c, p in allx) / len(allx), sum(c for c, p in allx) / len(allx)


def fmt(r):
    if not r:
        return "n=0"
    n, nd, x, lo, hi, w, c = r
    return f"n={n:4d} days={nd:3d} won {100 * w:4.0f}% cost {c:.2f} ROI {100 * x:+6.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]"


def main(delay=DELAY, tag=""):
    S, H, C, O5, M, P = load()
    tr = collections.defaultdict(list)
    agree = collections.Counter()
    for series, (icao, tzn) in wx.STATIONS.items():
        tz = ZoneInfo(tzn)
        Md = by_day(M[icao], tz)
        byev = collections.defaultdict(list)
        for m in S[series] + H[series]:
            if m["result"] in ("yes", "no") and m["ticker"] in C:
                byev[m["event_ticker"]].append(m)
        for ev, ms in byev.items():
            D = wx.ev_date(ev)
            half = "Sep-Oct" if str(D) < "2026-11-01" else "Nov-Dec"
            for h in HOURS:
                T = dt.datetime.combine(D, dt.time(h), tz).timestamp()
                sets = info_sets(icao, tz, D, T, Md.get(D, []), P[icao], delay)
                rm = O5.get(series, {}).get(str(D), {}).get("runmax", {}).get(str(h))
                if rm is not None:
                    sets["arch"] = (rm, rm)
                quotes = {}
                for m in ms:
                    q = [k for k in C[m["ticker"]] if k[0] <= T]
                    if q and q[-1][1] is not None and q[-1][2] is not None:
                        quotes[m["ticker"]] = (q[-1][1], q[-1][2])
                br = lambda v: next((m for m in ms if wx.bounds(m)[0] < v <= wx.bounds(m)[1]), None)
                if "all" in sets and "metar+5" in sets:
                    agree[(h, "all L == metar+5 L")] += sets["all"][0] == sets["metar+5"][0]
                    agree[(h, "n")] += 1
                    agree[(h, "pinned (metar+5)")] += br(sets["metar+5"][0]) is br(sets["metar+5"][1])
                    agree[(h, "pinned (all)")] += br(sets["all"][0]) is br(sets["all"][1])
                    agree[(h, "dsm seen")] += sets.get("dsm_pm", False)
                for name in ("arch", "metar", "metar+5", "all"):
                    if name not in sets:
                        continue
                    L, U = sets[name]
                    mL, mU = br(L), br(U)
                    if mL is None or mL["ticker"] not in quotes:
                        continue
                    b, a = quotes[mL["ticker"]]
                    if not 0.02 <= a <= 0.98:
                        continue
                    y = 1 if mL["result"] == "yes" else 0
                    leg = (str(D), a + fee(a), y)
                    variants = ["lower"] + (["pinned"] if mU is mL else [])
                    if name == "all" and sets.get("dsm_pm"):
                        variants.append("dsm published")
                    for v in variants:
                        for k in ("all", half, series):
                            tr[(name, v, h, k)].append(leg)
    lines = [f"Afternoon test with real-time information{tag}. Delays (s): {delay}", ""]
    for name in ("arch", "metar", "metar+5", "all"):
        for v in ("lower", "pinned", "dsm published"):
            if name == "arch" and v == "pinned":
                continue
            if not any(tr[(name, v, h, "all")] for h in HOURS):
                continue
            lines.append(f"== {name} / {v} ==")
            for h in HOURS:
                lines.append(f"  {h}:00 all {fmt(roi_ci(tr[(name, v, h, 'all')]))} | Sep-Oct {fmt(roi_ci(tr[(name, v, h, 'Sep-Oct')], 500))}"
                             f" | Nov-Dec {fmt(roi_ci(tr[(name, v, h, 'Nov-Dec')], 500))}")
    lines.append("")
    lines.append("How often the feeds pin the bracket (city-hours with both sets):")
    for h in HOURS:
        n = agree[(h, "n")]
        if n:
            lines.append(f"  {h}:00 n={n} afternoon DSM/CLI already out {agree[(h, 'dsm seen')] / n:.0%}; L with DSM == L without {agree[(h, 'all L == metar+5 L')] / n:.0%};"
                         f" bracket pinned: metar+5 {agree[(h, 'pinned (metar+5)')] / n:.0%}, all {agree[(h, 'pinned (all)')] / n:.0%}")
    lines.append("")
    lines.append("By city, 16:00, all / lower:")
    for series in wx.STATIONS:
        lines.append(f"  {series:11s} {fmt(roi_ci(tr[('all', 'lower', 16, series)], 300))}   arch {fmt(roi_ci(tr[('arch', 'lower', 16, series)], 300))}")
    return lines, tr


if __name__ == "__main__":
    lines, _ = main()
    z, _ = main({k: 0 for k in DELAY}, " (sensitivity: every feed with zero delay, the most a free feed could give)")
    lines += ["", ""] + [x for x in z if not x.startswith("  K") and not x.startswith("By city")]
    open(os.path.join(wx.HERE, "results_afternoon_rt.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
