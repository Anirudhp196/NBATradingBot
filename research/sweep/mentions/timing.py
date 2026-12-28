"""How does Kalshi's scheduled start compare with when the event actually got going, and how much trades around it?

Run from the project folder:  python3 research/sweep/mentions/timing.py > research/sweep/mentions/timing.txt
Needs candles.jsonl. No network.

"First word" of an event = the earliest minute, among its sampled markets, at which a YES bid reached 95c+ having been
85c or lower within the 5 minutes before (a jump, i.e. the word was just said). Only 4 markets an event were sampled
(all of them for recent events), so this is a late bound on the real start.
Volume: contracts traded per market in windows around the scheduled start S.
"""
import collections
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze as A


def first_jump(m):
    cs = m["candles"]
    for i, c in enumerate(cs):
        if c[1] is not None and c[1] >= 0.95:
            prev = [x[1] for x in cs[max(0, i - 10):i] if x[0] >= c[0] - 300 and x[1] is not None]
            if prev and min(prev) <= 0.85:
                return c[0]
    return None


def main():
    rows = [m for m in A.load() if m["group"] != "trump_window" and m["start"]]
    ev = collections.defaultdict(list)
    for m in rows:
        ev[m["event"]].append(m)
    lag = collections.defaultdict(list)
    for e, ms in ev.items():
        ts = [t for t in (first_jump(m) for m in ms) if t]
        if ts:
            lag[ms[0]["group"]].append((min(ts) - ms[0]["start"]) / 60)
    print("Minutes from the scheduled start to the first sampled word said (events with one)")
    print("  group          events  before S   median   p25    p75")
    for g, v in sorted(lag.items()):
        q = st.quantiles(v, n=4) if len(v) > 3 else [float("nan")] * 3
        print(f"  {g:13} {len(v):6}   {100 * sum(1 for x in v if x < 0) / len(v):5.0f}%  {st.median(v):7.1f} {q[0]:6.1f} {q[2]:6.1f}")
    print()
    print("Contracts traded per market (median / mean) in windows around the scheduled start S")
    wins = [("S-24h..S-1h", -86400, -3600), ("S-1h..S", -3600, 0), ("S..S+1h", 0, 3600), ("S+1h..S+3h", 3600, 3 * 3600)]
    print("  group          markets  " + "  ".join(f"{w[0]:>18}" for w in wins))
    byg = collections.defaultdict(list)
    for m in rows:
        byg[m["group"]].append(m)
    for g, ms in sorted(byg.items()):
        cells = []
        for _, a, b in wins:
            v = [sum(c[3] for c in m["candles"] if m["start"] + a < c[0] <= m["start"] + b) for m in ms]
            cells.append(f"{st.median(v):8.0f} / {st.mean(v):7.0f}")
        print(f"  {g:13} {len(ms):7}  " + "  ".join(f"{c:>18}" for c in cells))


if __name__ == "__main__":
    main()
