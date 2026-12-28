"""Part 2c (exploratory): can the free feeds alone settle the whole-degC ambiguity that the hindsight archive settles?

In the afternoon test the hindsight edge sits in the city-hours where the feeds leave the running max in one of two
brackets (a 5-minute whole-degC reading that converts to two degF values on either side of a bracket edge). Here, for
those city-hours only, the number of 5-minute readings (published by h) that could be the higher value, k, is used as
a real-time hint: many readings at that degC make it likelier that at least one was the higher degF. Reported: buying
the lower bracket (L) or the upper one (U) at the ask, by k, and what the hindsight archive said.
Same quotes, fee, 90% day-resampled ranges as afternoon_rt.py. Output: results_ambiguity.txt
"""
import collections
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402
import afternoon_rt as A  # noqa: E402

HOURS = (14, 15, 16, 17)


def main():
    S, H, C, O5, M, P = A.load()
    tr = collections.defaultdict(list)
    arch = collections.Counter()
    for series, (icao, tzn) in wx.STATIONS.items():
        tz = ZoneInfo(tzn)
        Md = A.by_day(M[icao], tz)
        byev = collections.defaultdict(list)
        for m in S[series] + H[series]:
            if m["result"] in ("yes", "no") and m["ticker"] in C:
                byev[m["event_ticker"]].append(m)
        for ev, ms in byev.items():
            D = wx.ev_date(ev)
            half = "Sep-Oct" if str(D) < "2026-11-01" else "Nov-Dec"
            br = lambda v: next((m for m in ms if wx.bounds(m)[0] < v <= wx.bounds(m)[1]), None)
            for h in HOURS:
                T = dt.datetime.combine(D, dt.time(h), tz).timestamp()
                s = A.info_sets(icao, tz, D, T, Md.get(D, []), P[icao])
                if "all" not in s:
                    continue
                L, U = s["all"]
                bL, bU = br(L), br(U)
                if bL is None or bU is None or bL is bU:
                    continue
                k = 0
                for o in Md.get(D, []):
                    if o["kind"] == "5min" and o["cw"] is not None and o["t"] + A.DELAY["5min"] <= T:
                        if max(wx.whole_f_for_c(o["cw"])) >= U:
                            k += 1
                kb = "1" if k <= 1 else "2" if k == 2 else "3-4" if k <= 4 else "5+"
                rm = O5.get(series, {}).get(str(D), {}).get("runmax", {}).get(str(h))
                if rm is not None:
                    arch[(kb, "archive in U bracket" if br(rm) is bU else "archive in L bracket" if br(rm) is bL else "other")] += 1
                for name, m in (("L", bL), ("U", bU)):
                    qs = [x for x in C[m["ticker"]] if x[0] <= T]
                    if not qs or qs[-1][2] is None:
                        continue
                    a = qs[-1][2]
                    if not 0.02 <= a <= 0.98:
                        continue
                    y = 1 if m["result"] == "yes" else 0
                    for key in ("all", half):
                        tr[(name, kb, key)].append((str(D), a + A.fee(a), y))
                        tr[(name, "any", key)].append((str(D), a + A.fee(a), y))
    out = [__doc__.strip().split("\n")[0], ""]
    for kb in ("any", "1", "2", "3-4", "5+"):
        for name in ("L", "U"):
            out.append(f"  k={kb:4s} buy {name}: {A.fmt(A.roi_ci(tr[(name, kb, 'all')]))} | Sep-Oct {A.fmt(A.roi_ci(tr[(name, kb, 'Sep-Oct')], 500))}"
                       f" | Nov-Dec {A.fmt(A.roi_ci(tr[(name, kb, 'Nov-Dec')], 500))}")
    out.append("")
    out.append("Where the hindsight archive put the running max, by k:")
    for kb in ("1", "2", "3-4", "5+"):
        n = sum(v for (a, b), v in arch.items() if a == kb)
        if n:
            out.append(f"  k={kb:4s} n={n:4d} " + ", ".join(f"{b} {arch[(kb, b)] / n:.0%}" for b in ("archive in L bracket", "archive in U bracket", "other")))
    open(os.path.join(wx.HERE, "results_ambiguity.txt"), "w").write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
