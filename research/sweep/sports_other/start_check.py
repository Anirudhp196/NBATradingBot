"""How Kalshi's market times relate to the real event start (milestone start_date), per series: hours from start to
expected_expiration_time, close_time, occurrence_datetime and open_time. Writes data/start_check.txt."""
import json, os, statistics, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import classify as C


def q(xs):
    xs = sorted(xs)
    return f"{xs[len(xs) // 10]:7.2f} {statistics.median(xs):7.2f} {xs[9 * len(xs) // 10]:7.2f}"


def main():
    inv, mil = C.load()
    anc, offsets = C.anchors(inv, mil)
    lines = [f"{'series':24} {'sport':18} {'events':>6} {'matched':>7}   hours from start (p10 / median / p90) to:",
             f"{'':24} {'':18} {'':6} {'':7}   {'expected_expiration':^23} {'close_time':^23} {'occurrence':^23} {'open_time':^23}"]
    kinds = defaultdict(lambda: defaultdict(int))
    for ser, ms in sorted(inv.items(), key=lambda x: (C.sport(x[0]), -len(x[1]))):
        for m in ms:
            a = anc.get(m["ticker"])
            kinds[ser][(a[0], a[2]) if a else ("none", "")] += 1
        ev = {}
        for m in ms:
            ev.setdefault(m["event_ticker"], m)
        d = defaultdict(list)
        for et, m in ev.items():
            e = mil.get(et)
            if not e or not e[0]:
                continue
            s = e[0]
            for k in ("expected_expiration_time", "close_time", "occurrence_datetime", "open_time"):
                if m.get(k):
                    d[k].append((K.ts(m[k]) - s) / 3600)
        if not ev:
            continue
        n = len(d["close_time"])
        cols = "  ".join(q(d[k]) if d[k] else " " * 23 for k in ("expected_expiration_time", "close_time",
                                                                  "occurrence_datetime", "open_time"))
        lines.append(f"{ser:24} {C.sport(ser)[:18]:18} {len(ev):6} {n:7}   {cols}")
    lines.append("\nanchor used per series (kind, how): market counts")
    for ser, k in kinds.items():
        lines.append(f"  {ser:24} " + ", ".join(f"{a}/{b}: {v}" for (a, b), v in k.items()))
    open(os.path.join(C.DATA, "start_check.txt"), "w").write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
