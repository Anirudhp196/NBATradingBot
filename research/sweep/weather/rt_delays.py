"""Part 1 summary: resolution and publication delay of each free feed (from poll_rt.py / poll_dsm.py logs and the IEM
archives fetched by fetch_obs.py), and what the settlement rounding implies. Output: rt_delays.txt
Run after the pollers: python3 research/sweep/weather/rt_delays.py
"""
import collections
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def main():
    L = []
    rows = [json.loads(x) for x in open(os.path.join(wx.HERE, "rt_poll.jsonl"))]
    i = [k for k, r in enumerate(rows) if r["src"] == "_baseline_done"][0]
    t0, t1 = rows[i]["seen"], max(r["seen"] for r in rows)
    new = rows[i + 1:]
    L.append(f"Polled {time.strftime('%Y-%m-%d %H:%M', time.gmtime(t0))} to {time.strftime('%H:%M', time.gmtime(t1))} UTC, "
             f"every 60 s (MADIS 120 s, IEM 300 s), nine stations. Delay = first seen - observation time, minutes; "
             f"first-seen is late by up to one poll interval.")
    d = collections.defaultdict(list)
    for r in new:
        d[r["src"]].append((r["seen"] - r["obs"]) / 60)
    L.append(f"  {'feed':18s}    n    min   p25  median   p75   max")
    for k, v in sorted(d.items()):
        L.append(f"  {k:18s} {len(v):4d} {min(v):6.1f} {pct(v, .25):5.1f} {pct(v, .5):7.1f} {pct(v, .75):5.1f} {max(v):5.1f}")
    rc = [(r["receipt"] - r["obs"]) / 60 for r in rows if r["src"] == "awc" and r.get("receipt")]
    if rc:
        L.append(f"  aviationweather.gov's own receiptTime - obs: n={len(rc)} median {pct(rc, .5):.1f} min, max {max(rc):.1f}")
    # resolution of the values seen
    L.append("")
    L.append("Resolution of the values each feed carried while polled:")
    for src in sorted({r["src"] for r in rows if r["src"] != "_baseline_done"}):
        vals = []
        for r in rows:
            if r["src"] == src and r["value"] not in (None, "M"):
                try:
                    vals.append(float(r["value"]))
                except ValueError:
                    pass
        if not vals:
            continue
        if src.startswith("iem"):
            frac = sum(abs(v - round(v)) > 1e-6 for v in vals)
            L.append(f"  {src:18s} n={len(vals):5d} values in degF; non-whole degF {frac}")
        else:
            tenths = sum(abs(v * 10 - round(v * 10)) < 1e-3 and abs(v - round(v)) > 1e-3 for v in vals)
            L.append(f"  {src:18s} n={len(vals):5d} degC; with a non-zero tenths digit: {tenths} ({tenths / len(vals):.0%})")
    # DSM / CLI products
    p = [json.loads(x) for x in open(os.path.join(wx.HERE, "rt_dsm.jsonl"))] if os.path.exists(os.path.join(wx.HERE, "rt_dsm.jsonl")) else []
    newp = [r for r in p if not r["baseline"]]
    L.append("")
    L.append(f"DSM/CLI products first seen while polling (IEM AFOS list, api.weather.gov for NYC): {len(newp)}")
    for r in newp:
        L.append(f"  {r['src']:4s} {r['id'][:40]:40s} issued {time.strftime('%H:%M', time.gmtime(r['issued']))} seen +{(r['seen'] - r['issued']) / 60:.1f} min")
    fp = os.path.join(wx.HERE, "rt_dsm_fast.jsonl")
    fast = [json.loads(x) for x in open(fp)] if os.path.exists(fp) else []
    L.append(f"10-second polls of IEM's AFOS list (poll_dsm_fast.py): {len(fast)} new products")
    for r in fast:
        L.append(f"  {r['pil']:7s} {r['id'][:40]:40s} issued {time.strftime('%H:%M', time.gmtime(r['issued']))} UTC, "
                 f"first seen +{r['lag_s']:.0f} s (poll every {r['every']:.0f} s)")
    # archives
    M = json.load(open(os.path.join(wx.HERE, "obs_metar.json")))
    L.append("")
    L.append("Archive checks (IEM asos.py, Aug 31 - Dec 25):")
    import csv, io, re
    for icao, obs in M.items():
        st = icao[1:]
        u = (f"https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?station={st}&data=tmpf&data=metar&year1=2026&month1=8"
             f"&day1=31&year2=2026&month2=12&day2=26&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M&trace=T&direct=no"
             f"&report_type=1&report_type=3&report_type=4")          # the same (cached) request fetch_obs.py made
        five_digits = collections.Counter()
        for r in csv.DictReader(io.StringIO(wx.text(u))):
            if "MADISHF" in r["metar"]:
                tg = re.search(r" T[01](\d{3})", r["metar"])
                five_digits["no T-group" if not tg else ("tenths 0" if tg.group(1)[-1] == "0" else "tenths 1-9")] += 1
        met = [o for o in obs if o["kind"] == "metar" and o["c10"] is not None]
        off = [abs(wx.c2f(o["c10"]) - round(wx.c2f(o["c10"]))) for o in met]
        near = sum(x <= 0.1 for x in off)
        L.append(f"  {icao}: METAR/SPECI with T-group {len(met)}, {near / len(met):.2%} convert to within 0.1 F of a whole degF "
                 f"(ASOS works in whole degF); 5-minute obs {sum(five_digits.values())}: {dict(five_digits)}")
    one = json.load(open(os.path.join(wx.HERE, "obs_1min.json")))
    last = max(max(t for t, f in v) for v in one.values() if v)
    L.append(f"  IEM ASOS 1-minute archive: latest minute {time.strftime('%Y-%m-%d %H:%M', time.gmtime(last))} UTC when fetched "
             f"(2026-12-25 ~22:55 UTC): published about 3 days late, so not a real-time feed")
    # rounding: how many whole degC values map to one or two whole degF
    two = [c for c in range(-20, 45) if len(wx.whole_f_for_c(c)) == 2]
    L.append("")
    L.append(f"Whole degC -> whole degF: {len(two)} of 65 values (-20..44 C) map to two degF values, the rest to one; e.g. "
             f"16 C -> {wx.whole_f_for_c(16)}, 20 C -> {wx.whole_f_for_c(20)}")
    open(os.path.join(wx.HERE, "rt_delays.txt"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
