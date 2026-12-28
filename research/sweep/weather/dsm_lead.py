"""Part 2d: the one lead from timing.py, checked for robustness. When an afternoon DSM or preliminary CLI reports a
maximum above what the other free feeds had shown (their lower bound, with their publication delays), buy YES on the
bracket holding that maximum at the ask in the issue minute or one minute later. Nov 2 - Dec 24 2026, nine cities,
1-minute candles (quotes carried forward), fee 0.07 p(1-p), 0.02 <= ask <= 0.98, 90% ranges resample whole days.
Splits: halves by date, product, city, price. Reads timing_rows.json (run timing.py first). Output: results_dsm_lead.txt
"""
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402
import afternoon_rt as A  # noqa: E402

OFFS = {"issue minute": -2, "issue + 1 min": -1, "issue + 2 min": 0, "issue + 3 min": 1}


def legs(rows, off):
    out = []
    for r in rows:
        if off in r["q"]:
            ask = r["q"][off][1]
            if 0.02 <= ask <= 0.98:
                out.append((r["date"], ask + A.fee(ask), r["y"], r))
    return out


def fmt(tr, reps=1000):
    return A.fmt(A.roi_ci([(d, c, y) for d, c, y, _ in tr], reps))


def main():
    rows = json.load(open(os.path.join(wx.HERE, "timing_rows.json")))["dsm"]
    for r in rows:
        r["q"] = {int(k): v for k, v in r["q"].items()}
    new = [r for r in rows if r["new"]]
    dates = sorted({r["date"] for r in new})
    cut = dates[len(dates) // 2]
    L = [__doc__.strip().split("\n")[0], "", f"DSM/CLI publications 13:00-21:00 local: {len(rows)}; with new information: {len(new)} "
         f"on {len(dates)} days; halves split at {cut}", ""]
    for lab, off in OFFS.items():
        tr = legs(new, off)
        L.append(f"Buy at the ask, {lab}: {fmt(tr)}")
        L.append(f"   first half  {fmt([x for x in tr if x[0] < cut], 500)}")
        L.append(f"   second half {fmt([x for x in tr if x[0] >= cut], 500)}")
        kinds = collections.defaultdict(list)
        for x in tr:
            kinds[x[3]["kind"].split()[0]].append(x)
        for k, v in sorted(kinds.items()):
            L.append(f"   {k:4s}        {fmt(v, 500)}")
        bands = collections.defaultdict(list)
        for x in tr:
            p = x[3]["q"][off][1]
            bands["ask < 0.70" if p < 0.70 else "0.70-0.90" if p < 0.90 else "0.90-0.98"].append(x)
        for k in ("ask < 0.70", "0.70-0.90", "0.90-0.98"):
            if bands[k]:
                L.append(f"   {k:10s}  {fmt(bands[k], 500)}")
        L.append("")
    L.append("By city, issue + 1 min:")
    tr = legs(new, -1)
    by = collections.defaultdict(list)
    for x in tr:
        by[x[3]["series"]].append(x)
    for s in wx.STATIONS:
        if by[s]:
            L.append(f"   {s:11s} {fmt(by[s], 300)}")
    L.append("")
    L.append("Price path of these brackets (median YES bid / ask at minutes from publication = issue + 2):")
    for off in (-15, -5, -2, -1, 0, 1, 2, 5):
        b = sorted(r["q"][off][0] for r in new if off in r["q"])
        a = sorted(r["q"][off][1] for r in new if off in r["q"])
        if b:
            L.append(f"   {off:+3d}: bid {b[len(b) // 2]:.2f} ask {a[len(a) // 2]:.2f} (n={len(b)}; asks <= 0.98: {sum(x <= 0.98 for x in a)})")
    open(os.path.join(wx.HERE, "results_dsm_lead.txt"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
