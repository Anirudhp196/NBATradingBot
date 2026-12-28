"""Follow-up: UFC "fight goes the distance" (KXUFCDISTANCE). In Nov-Dec 2026 YES at 1 h before the fight won 38 of 66
fights where the asks summed to 26.6. Test it on the earlier markets (Jan-Oct 2026, /historical) as an out-of-sample
check: per period and price band, win rate vs price, return of YES / NO bought at the ask after the fee, 90% ranges
from resampling whole cards (all fights of one date share judges, venue and news). Also by month and 1 h vs 24 h.
Usage: python3 research/sweep/sports_other/ufc_distance.py"""
import json, os, random, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import classify as C

SER = "KXUFCDISTANCE"


def rows():
    out = []
    mil = json.load(open(os.path.join(C.DATA, "milestones.json")))
    for inv_f, q_f, period in (("inventory_hist.json", "quotes_hist.json", "Jan-Oct (historical)"),
                               ("inventory.json", "quotes.json", "Nov-Dec (recent)")):
        inv = json.load(open(os.path.join(C.DATA, inv_f))).get(SER, [])
        qs = json.load(open(os.path.join(C.DATA, q_f)))
        anc, _ = C.anchors({SER: inv}, mil)
        for m in inv:
            a = anc.get(m["ticker"])
            for h, v in (qs.get(m["ticker"]) or {}).items():
                if not v or v[0] is None or v[1] is None or not (0 < v[0] < v[1] < 1) or v[1] - v[0] > 0.06:
                    continue
                card = m["event_ticker"].split("-")[1][:7]          # e.g. 26NOV14
                out.append(dict(period=period, h=h, bid=v[0], ask=v[1], yes=1 if m["result"] == "yes" else 0,
                                card=card, when=a[1] if a else 0, how=a[2] if a else None, vol=v[3]))
    return out


def roi(rs, side):
    if side == "YES":
        cost = sum(r["ask"] + K.taker_fee(r["ask"]) for r in rs)
        return (sum(r["yes"] for r in rs) - cost) / cost if cost else None
    cost = sum(1 - r["bid"] + K.taker_fee(1 - r["bid"]) for r in rs)
    return (sum(1 - r["yes"] for r in rs) - cost) / cost if cost else None


def ci(rs, side, boot=2000, seed=3):
    g = defaultdict(list)
    for r in rs:
        g[r["card"]].append(r)
    keys = list(g)
    rnd = random.Random(seed)
    sims = sorted(v for v in (roi([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]], side) for _ in range(boot))
                  if v is not None)
    return sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1]


def line(label, rs):
    if not rs:
        return f"  {label:34} -"
    y, n = roi(rs, "YES"), roi(rs, "NO")
    ylo, yhi = ci(rs, "YES")
    nlo, nhi = ci(rs, "NO")
    return (f"  {label:34} fights={len(rs):4} cards={len({r['card'] for r in rs}):3} avg ask={sum(r['ask'] for r in rs) / len(rs):.3f} "
            f"expected={sum((r['ask'] + r['bid']) / 2 for r in rs):6.1f} went distance={sum(r['yes'] for r in rs):4} "
            f"({100 * sum(r['yes'] for r in rs) / len(rs):4.1f}%)  YES {100 * y:+6.1f}% [{100 * ylo:+5.1f},{100 * yhi:+5.1f}]  "
            f"NO {100 * n:+6.1f}% [{100 * nlo:+5.1f},{100 * nhi:+5.1f}]")


def main():
    rs = rows()
    print("anchor used:", {k: sum(1 for r in rs if r["how"] == k) for k in {r["how"] for r in rs}})
    for h in ("1h", "24h"):
        print(f"\n== {SER}, {h} before the fight's start (milestone), spread <= 6c; 'expected' = sum of mids")
        for p in ("Jan-Oct (historical)", "Nov-Dec (recent)"):
            sel = [r for r in rs if r["h"] == h and r["period"] == p]
            print(line(p + " all", sel))
            for lo, hi in ((0.0, 0.30), (0.30, 0.45), (0.45, 0.60), (0.60, 1.0)):
                print(line(f"   ask {lo:.2f}-{hi:.2f}", [r for r in sel if lo <= r["ask"] < hi]))
        sel = [r for r in rs if r["h"] == h]
        print(line("both periods", sel))
        byq = defaultdict(list)
        for r in sel:
            byq[r["card"][:5]].append(r)
        print("  by month:")
        for k in sorted(byq, key=lambda c: (c[:2], ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"].index(c[2:5]))):
            print(line("   " + k, byq[k]))
    vols = sorted(r["vol"] for r in rs if r["h"] == "1h" and r["vol"] is not None)
    if vols:
        print(f"\ncontracts traded in the hourly candle at the 1 h quote: median {vols[len(vols) // 2]:.0f}, "
              f"p25 {vols[len(vols) // 4]:.0f}, p75 {vols[3 * len(vols) // 4]:.0f}")


if __name__ == "__main__":
    main()
