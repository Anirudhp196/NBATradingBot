"""Part 2b: how fast does Kalshi's price react to what the free feeds publish? (Nov 2 - Dec 24 2026, nine cities,
Kalshi 1-minute candles from fetch_kalshi.py, quotes carried forward between candles.)

A. Bracket deaths. A bracket below the final high dies when the running high passes its top. For each death between
   10:00 and 21:00 local:
     t_true  first minute of the ASOS 1-minute archive (published days later; shifted -2 min, which lines it up with
             the METARs) with a value above the bracket (hindsight; the archive is noisier than the settlement basis)
     t_pub   first moment a free feed proved it: an exact METAR/SPECI/6-hour max or a DSM/CLI above the bracket, or a
             5-minute whole-degC obs whose lowest possible degF is above it, each at its publication time
     t_k     first minute the bracket's YES ask was <= 3c and stayed <= 5c thereafter (the market treats it as dead)
   Reported: t_k - t_pub and t_k - t_true, and the YES mid at fixed offsets around t_pub.
B. Afternoon DSMs / preliminary CLIs (exact whole-degF max so far): the bracket holding that max. YES mid and ask at
   offsets from the publication time, split by whether the product told something new (its max above the lower bound the
   other feeds had given by then). And the return of buying that bracket's YES at the ask 1, 2, 5 and 15 minutes after
   publication vs 15 minutes before (fee 0.07 p(1-p), 0.02 <= ask <= 0.98; 90% ranges resample whole days).
   "Publication" = IEM's entry (issue) time + DELAY["dsm"] (2 min), so offset -2 is the issue minute itself.
Output: results_timing.txt
"""
import bisect
import collections
import datetime as dt
import json
import os
import random
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402
import afternoon_rt as A  # noqa: E402

DELAY = A.DELAY
fee = A.fee


class Quotes:
    def __init__(self, cs):
        cs = [c for c in cs if c[1] is not None and c[2] is not None]
        self.t = [c[0] for c in cs]
        self.c = cs

    def at(self, t):
        i = bisect.bisect_right(self.t, t) - 1
        return None if i < 0 else self.c[i]


def pub_events(Md, P, icao, tz, D):
    """[(publish_ts, kind, lower_bound_degF)] of everything the free feeds published for climate day D."""
    start = (dt.datetime.combine(D, dt.time(0), wx.UTC) - wx.std_offset(tz, D)).timestamp()
    ev = []
    for o in Md:
        if not (start < o["t"] <= start + 86400):
            continue
        if o["kind"] == "metar":
            if o["c10"] is not None:
                ev.append((o["t"] + DELAY["metar"], "metar", wx.f_from_tenths(o["c10"]), wx.f_from_tenths(o["c10"])))
            if o.get("max6") is not None and o["t"] - 6 * 3600 >= start - 600:
                v = wx.f_from_tenths(o["max6"])
                ev.append((o["t"] + DELAY["metar"], "max6", v, v))
        elif o["kind"] == "5min" and o["cw"] is not None:
            fs = wx.whole_f_for_c(o["cw"])
            ev.append((o["t"] + DELAY["5min"], "5min", min(fs), max(fs)))
    for r in P:
        if r["kind"] == "DSM" and not r["final"] and r["max"] is not None:
            yr = 2026 if r["month"] >= 6 else 2027
            if dt.date(yr, r["month"], r["day"]) == D:
                ev.append((r["entered"] + DELAY["dsm"], "DSM " + r["valid_lst"], r["max"], r["max"]))
        elif r["kind"] == "CLI" and not r["final"] and r["max"] is not None and r["date"] == str(D) and r["entered"] > start + 10 * 3600:
            ev.append((r["entered"] + DELAY["cli"], "CLI " + (r["valid"] or ""), r["max"], r["max"]))
    ev.sort()
    return ev


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def roi_ci(tr, reps=1000, seed=7):
    return A.roi_ci(tr, reps, seed)


def main():
    mk = json.load(open(os.path.join(wx.HERE, "k_markets.json")))
    k1 = json.load(open(os.path.join(wx.HERE, "k1min.json")))
    M = json.load(open(os.path.join(wx.HERE, "obs_metar.json")))
    P = json.load(open(os.path.join(wx.HERE, "obs_products.json")))
    O1 = json.load(open(os.path.join(wx.HERE, "obs_1min.json")))
    deaths, dsm = [], []
    QS = {}
    for series, (icao, tzn) in wx.STATIONS.items():
        if series not in mk:
            continue
        tz = ZoneInfo(tzn)
        Md = A.by_day(M[icao], tz)
        one = sorted((int(t) - 120, f) for t, f in O1[icao])
        ot = [t for t, f in one]
        byev = collections.defaultdict(list)
        for m in mk[series]:
            if m["ticker"] in k1:
                byev[m["event_ticker"]].append(m)
        for evt, ms in byev.items():
            D = wx.ev_date(evt)
            a = dt.datetime.combine(D, dt.time(10), tz).timestamp()
            b = dt.datetime.combine(D, dt.time(21), tz).timestamp()
            ev = pub_events(Md.get(D, []), P[icao], icao, tz, D)
            Q = {m["ticker"]: Quotes(k1[m["ticker"]]) for m in ms}
            QS.update(Q)
            final = None
            try:
                final = float(ms[0]["expiration_value"])
            except (TypeError, ValueError):
                pass
            # lower bound known by 10:00
            L10 = max([e[2] for e in ev if e[0] <= a] or [-999])
            for m in ms:
                lo, hi = wx.bounds(m)
                if m["result"] != "no" or final is None or hi >= final or hi < L10 or hi < -900:
                    continue
                # a bracket (or a 'less' tail) that died during the day
                tp = next((e for e in ev if e[2] > hi and a <= e[0] <= b), None)
                # first reading that made the crossing possible (its upper degF candidate above the bracket), by its
                # observation time (what a zero-delay copy of the 5-minute feed would have shown) and by its publication
                tm = next((e for e in ev if e[3] > hi and a <= e[0] <= b), None)
                tm_obs = None
                if tm:
                    tm_obs = tm[0] - (DELAY["5min"] if tm[1] == "5min" else DELAY["metar"] if tm[1] in ("metar", "max6") else DELAY["dsm"])
                i = bisect.bisect_left(ot, a)
                tt = next((t for t, f in one[i:bisect.bisect_right(ot, b)] if round(f) > hi), None)
                qq = Q[m["ticker"]]
                tk = None
                for c in qq.c:
                    if c[0] < a - 3600 or c[0] > b:
                        continue
                    if c[2] <= 0.03 and all(x[2] <= 0.05 for x in qq.c if c[0] <= x[0] <= b):
                        tk = c[0] - 60       # the candle's minute began 60 s before its end
                        break
                row = dict(series=series, date=str(D), ticker=m["ticker"], hi=hi, t_pub=tp[0] if tp else None,
                           pub_kind=tp[1] if tp else None, t_true=tt, t_k=tk,
                           t_maybe=tm[0] if tm else None, t_maybe_obs=tm_obs,
                           maybe_kind=tm[1].split()[0] if tm else None)
                if tp:
                    row["mid"] = {}
                    for off in (-30, -15, -10, -5, -2, 0, 2, 5, 10, 15, 30):
                        c = qq.at(tp[0] + 60 * off)
                        if c:
                            row["mid"][off] = (c[1] + c[2]) / 2
                if tt:
                    row["mid_true"] = {}
                    for off in (-30, -15, -10, -5, -3, -1, 0, 1, 2, 3, 5, 10, 15, 20, 30, 45, 60):
                        c = qq.at(tt + 60 * off)
                        if c:
                            row["mid_true"][off] = (c[1] + c[2]) / 2
                deaths.append(row)
            # B: afternoon DSM / CLI
            for e in ev:
                if not (e[1].startswith("DSM") or e[1].startswith("CLI")):
                    continue
                if not (a + 3 * 3600 <= e[0] <= b):          # 13:00 - 21:00 local
                    continue
                before = max([x[2] for x in ev if x[0] < e[0] - 1] or [-999])
                m = next((m for m in ms if wx.bounds(m)[0] < e[2] <= wx.bounds(m)[1]), None)
                if not m:
                    continue
                qq = Q[m["ticker"]]
                row = dict(series=series, date=str(D), kind=e[1], t=e[0], max=e[2], before=before, new=e[2] > before,
                           y=1 if m["result"] == "yes" else 0, q={})
                for off in (-15, -5, -2, -1, 0, 1, 2, 5, 15, 30):
                    c = qq.at(e[0] + 60 * off)
                    if c:
                        row["q"][off] = (c[1], c[2])
                dsm.append(row)
    L = ["Kalshi reaction to the free feeds (Nov 2 - Dec 24 2026). Delays (s): " + str(DELAY), ""]
    L.append(f"A. Bracket deaths during 10:00-21:00 local: {len(deaths)}")
    have = [d for d in deaths if d["t_pub"] and d["t_k"]]
    L.append(f"   with a free-feed proof and a Kalshi death time: {len(have)}")
    dif = [(d["t_k"] - d["t_pub"]) / 60 for d in have]
    L.append("   t_k - t_pub (min): p10 {:.0f} p25 {:.0f} median {:.0f} p75 {:.0f} p90 {:.0f}; Kalshi first in {:.0%}"
             .format(q(dif, .1), q(dif, .25), q(dif, .5), q(dif, .75), q(dif, .9), sum(x < 0 for x in dif) / len(dif)) if dif else "   none")
    kinds = collections.Counter(d["pub_kind"].split()[0] for d in have)
    L.append(f"   first proof came from: {dict(kinds)}")
    ht = [d for d in have if d["t_true"]]
    dif2 = [(d["t_k"] - d["t_true"]) / 60 for d in ht]
    dif3 = [(d["t_pub"] - d["t_true"]) / 60 for d in ht]
    if dif2:
        L.append("   t_k - t_true (min): p10 {:.0f} p25 {:.0f} median {:.0f} p75 {:.0f} p90 {:.0f} (n={})".format(
            q(dif2, .1), q(dif2, .25), q(dif2, .5), q(dif2, .75), q(dif2, .9), len(dif2)))
        L.append("   t_pub - t_true (min): p10 {:.0f} p25 {:.0f} median {:.0f} p75 {:.0f} p90 {:.0f}".format(
            q(dif3, .1), q(dif3, .25), q(dif3, .5), q(dif3, .75), q(dif3, .9)))
    for kind in ("metar", "max6", "5min", "DSM", "CLI"):
        sub = [d for d in have if d["pub_kind"].split()[0] == kind]
        if len(sub) >= 5:
            x = [(d["t_k"] - d["t_pub"]) / 60 for d in sub]
            L.append(f"   proof by {kind:5s} n={len(sub):3d}: t_k - t_pub median {q(x, .5):.0f} min, p25 {q(x, .25):.0f}, p75 {q(x, .75):.0f}")
    L.append("   median YES mid of the dying bracket at minutes from t_pub:")
    for off in (-30, -15, -10, -5, -2, 0, 2, 5, 10, 15, 30):
        v = [d["mid"][off] for d in have if off in d.get("mid", {})]
        if v:
            L.append(f"     {off:+4d}: {q(v, .5):.3f}  (p75 {q(v, .75):.3f}, n={len(v)})")
    # contested deaths: the bracket was still alive (mid >= 0.15) 15 minutes before the archive shows the crossing
    con = [d for d in have if d.get("mid_true") and d["mid_true"].get(-15, 0) >= 0.15]
    L.append("")
    L.append(f"A2. Contested deaths (YES mid >= 0.15 fifteen minutes before the 1-minute archive shows the crossing): n={len(con)}")
    if con:
        L.append("   median YES mid at minutes from the true crossing (t_true):")
        for off in (-30, -15, -10, -5, -3, -1, 0, 1, 2, 3, 5, 10, 15, 20, 30, 45, 60):
            v = [d["mid_true"][off] for d in con if off in d["mid_true"]]
            if v:
                L.append(f"     {off:+4d}: {q(v, .5):.3f}  (p25 {q(v, .25):.3f}, p75 {q(v, .75):.3f})")
        x = [(d["t_k"] - d["t_true"]) / 60 for d in con]
        y = [(d["t_pub"] - d["t_true"]) / 60 for d in con]
        L.append("   t_k - t_true (min): p25 {:.0f} median {:.0f} p75 {:.0f}; t_pub - t_true: p25 {:.0f} median {:.0f} p75 {:.0f}; "
                 "Kalshi dead before the first free proof in {:.0%}".format(q(x, .25), q(x, .5), q(x, .75), q(y, .25), q(y, .5), q(y, .75),
                                                                    sum(d["t_k"] < d["t_pub"] for d in con) / len(con)))
        L.append("   first proof came from: " + str(dict(collections.Counter(d["pub_kind"].split()[0] for d in con))))
        cm = [d for d in con if d.get("t_maybe_obs")]
        z = [(d["t_maybe_obs"] - d["t_true"]) / 60 for d in cm]
        w = [(d["t_k"] - d["t_maybe_obs"]) / 60 for d in cm]
        L.append("   first reading that made it possible (upper degF candidate above the bracket): obs time - t_true p25 {:.0f} median {:.0f} p75 {:.0f};"
                 " t_k - that obs time p25 {:.0f} median {:.0f} p75 {:.0f} (n={})".format(q(z, .25), q(z, .5), q(z, .75), q(w, .25), q(w, .5), q(w, .75), len(cm)))
        L.append("   median YES mid at minutes from that reading's observation time (its free publication: 5-min obs ~+11 min"
                 " on MADIS, ~+18 on api.weather.gov; METAR ~+3 to +4):")
        for kind in ("5min", "metar", "all"):
            sub = [d for d in cm if kind == "all" or d["maybe_kind"] == kind]
            if len(sub) < 5:
                continue
            L.append(f"   - first possible from {kind} (n={len(sub)}):")
            for off in (-10, -5, -4, -3, -2, -1, 0, 1, 2, 4, 6, 10, 15, 20, 30):
                v = []
                for d in sub:
                    c = QS[d["ticker"]].at(d["t_maybe_obs"] + 60 * off)
                    if c:
                        v.append((c[1] + c[2]) / 2)
                if v:
                    L.append(f"     {off:+4d}: {q(v, .5):.3f}  (p25 {q(v, .25):.3f}, p75 {q(v, .75):.3f}, n={len(v)})")
    L.append("")
    L.append(f"B. Afternoon DSM/CLI publications (13:00-21:00 local) with a quote: {len(dsm)}; told something new: {sum(r['new'] for r in dsm)}")
    for new in (True, False):
        sub = [r for r in dsm if r["new"] == new]
        if not sub:
            continue
        L.append(f"   {'new information' if new else 'nothing new'} (n={len(sub)}, bracket won {sum(r['y'] for r in sub) / len(sub):.0%}): median YES mid at minutes from publication")
        for off in (-15, -5, -2, -1, 0, 1, 2, 5, 15, 30):
            v = [(r["q"][off][0] + r["q"][off][1]) / 2 for r in sub if off in r["q"]]
            if v:
                L.append(f"     {off:+4d}: {q(v, .5):.3f}  mean {sum(v) / len(v):.3f}")
        for off in (-15, -5, -2, -1, 0, 1, 2, 5, 15):
            tr = []
            for r in sub:
                if off in r["q"]:
                    ask = r["q"][off][1]
                    if 0.02 <= ask <= 0.98:
                        tr.append((r["date"], ask + fee(ask), r["y"]))
            L.append(f"     buy YES at the ask {off:+3d} min ({'issue' if off == -2 else 'issue +' + str(off + 2)} min): {A.fmt(roi_ci(tr))}"
                     if off >= -2 else f"     buy YES at the ask {off:+3d} min: {A.fmt(roi_ci(tr))}")
    json.dump(dict(deaths=deaths, dsm=dsm), open(os.path.join(wx.HERE, "timing_rows.json"), "w"))
    open(os.path.join(wx.HERE, "results_timing.txt"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
