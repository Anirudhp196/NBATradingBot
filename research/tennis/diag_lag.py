"""Diagnostic: are lag-1 quotes contaminated by match start? Compare the lag-1 and lag-2 quote of the same
market and split calibration of cheap (<10c mid) quotes by whether the lag-1 candle itself carried
elevated volume (>= 1% of the event's total), a sign the match may already have begun."""
import sys, os, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import DATA

out = collections.defaultdict(list)
for ser in ['KXATPCHALLENGERMATCH', 'KXWTACHALLENGERMATCH', 'KXITFMATCH', 'KXITFWMATCH', 'KXATPMATCH', 'KXWTAMATCH']:
    ms = json.load(open(os.path.join(DATA, f'settled_{ser}.json')))
    cs = json.load(open(os.path.join(DATA, f'candles_{ser}.json')))
    ev = collections.defaultdict(list)
    for m in ms:
        ev[m['event_ticker']].append(m)
    for e, mm in ev.items():
        if len(mm) != 2 or any(m['result'] not in ('yes', 'no') for m in mm):
            continue
        vol = collections.Counter()
        for m in mm:
            for t, b, a, v in cs.get(m['ticker'], []):
                vol[t] += v
        tot = sum(vol.values())
        if not tot:
            continue
        flag = next((t for t in sorted(vol) if vol[t] >= 0.05 * tot), None)
        if flag is None:
            continue
        hot = vol.get(flag - 3600, 0) >= 0.01 * tot
        for m in mm:
            rows = cs.get(m['ticker'], [])
            q1 = [r for r in rows if r[0] <= flag - 3600]
            q2 = [r for r in rows if r[0] <= flag - 7200]
            if not q1 or not q2:
                continue
            r1, r2 = q1[-1], q2[-1]
            if not all(x is not None and 0 < x < 100 for x in (r1[1], r1[2], r2[1], r2[2])):
                continue
            if r1[2] - r1[1] > 6 or r2[2] - r2[1] > 6:
                continue
            m1, m2 = (r1[1] + r1[2]) / 200, (r2[1] + r2[2]) / 200
            y = 1.0 if m['result'] == 'yes' else 0.0
            out[('hot' if hot else 'calm')].append((m1, m2, y, ser))
for k, v in out.items():
    print(k, 'n', len(v), 'share', round(len(v) / sum(len(x) for x in out.values()), 3))
    b1 = sum((a - y) ** 2 for a, _, y, _ in v) / len(v)
    b2 = sum((b - y) ** 2 for _, b, y, _ in v) / len(v)
    big = sum(abs(a - b) > 0.10 for a, b, _, _ in v) / len(v)
    print(f"   Brier lag1 {b1:.4f} lag2 {b2:.4f}; |lag1-lag2| > 10c: {big:.1%}")
    for lo, hi in [(0, .1), (.1, .2), (.8, .9), (.9, 1)]:
        s1 = [(a, y) for a, _, y, _ in v if lo <= a < hi]
        s2 = [(b, y) for _, b, y, _ in v if lo <= b < hi]
        f = lambda s: (len(s), round(sum(p for p, _ in s) / len(s), 3), round(sum(y for _, y in s) / len(s), 3)) if s else None
        print(f"   band {lo:.1f}-{hi:.1f}: lag1 (n, mid, won) {f(s1)}   lag2 {f(s2)}")
