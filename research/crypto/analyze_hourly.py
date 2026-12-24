"""Kalshi hourly BTC above/below (KXBTCD): calibration across strikes, taker/maker returns, spot-model comparison.
Usage: analyze_hourly.py   (needs data/KXBTCD_settled.json, data/KXBTCD_candles.json, data/cb_BTC-USD_1m.json)
Settles on the BRTI 60-second average before the hour; YES if above floor_strike. Same fee as the 15-minute series."""
import json, math, random, collections, statistics as st, datetime as dt

KS = [30, 15, 10, 5, 2, 1]
FEE = lambda p: 0.07 * p * (1 - p)
ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
ms = json.load(open('data/KXBTCD_settled.json'))
cand = json.load(open('data/KXBTCD_candles.json'))
cb = json.load(open('data/cb_BTC-USD_1m.json'))
CB = {t: (o, h, l, c) for t, o, h, l, c in zip(cb['t'], cb['o'], cb['h'], cb['l'], cb['c'])}
E2 = (2.2e-4) ** 2      # Coinbase ohlc4 vs BRTI 60 s average, level error sd ~2.2 bp (15-minute data)


def sigma_1m(t, n=60):
    cs = [CB[t - 60 * i][3] for i in range(n, 0, -1) if (t - 60 * i) in CB]
    r = [math.log(b / a) for a, b in zip(cs, cs[1:])]
    return st.pstdev(r) if len(r) > 20 else None


rows = []
for m in ms:
    c = cand.get(m['ticker'])
    if not c or m.get('strike_type') != 'greater':
        continue
    T = ts(m['close_time']); K = m['floor_strike']; y = 1 if m['result'] == 'yes' else 0
    by = {r[0]: r for r in c}
    for k in KS:
        t = T - 60 * k
        q = by.get(t)
        if not q or q[1] is None or q[2] is None or not (0 < q[1] < q[2] < 1) or q[2] - q[1] > 0.05:
            continue
        later = [r for r in c if t < r[0] <= T]
        lo = [r[5] for r in later if r[5] is not None]; hi = [r[6] for r in later if r[6] is not None]
        row = dict(tk=m['ticker'], ev=m['event_ticker'], day=m['close_time'][:10], k=k, y=y, b=q[1], a=q[2],
                   lo=min(lo) if lo else None, hi=max(hi) if hi else None)
        s = CB.get(t - 60); sg = sigma_1m(t)
        if s and sg:
            row['fair'] = Phi(math.log(s[3] / K) / math.sqrt(sg * sg * (k - 2 / 3) + E2))
        rows.append(row)
days = sorted({r['day'] for r in rows})
print(f'KXBTCD: {len(ms)} traded strikes, {len({m["event_ticker"] for m in ms})} hourly events, quotes {len(rows)}, days {days[0]}..{days[-1]} ({len(days)})')


def boot(trades, it=2000):
    if not trades:
        return 'n=0'
    byd = collections.defaultdict(list)
    for d, p, c in trades:
        byd[d].append((p, c))
    ds = list(byd); rnd = random.Random(1); sims = []
    for _ in range(it):
        P = C = 0.0
        for d in (rnd.choice(ds) for _ in ds):
            for p, c in byd[d]:
                P += p; C += c
        sims.append(P / C if C else 0)
    sims.sort()
    est = sum(t[1] for t in trades) / sum(t[2] for t in trades)
    return f'n={len(trades):5d} ROI {100*est:+6.2f}% [{100*sims[50]:+6.2f}, {100*sims[1949]:+6.2f}]'


print('\nCalibration of the mid (all k):')
for lo, hi in [(0, .03), (.03, .1), (.1, .25), (.25, .45), (.45, .55), (.55, .75), (.75, .9), (.9, .97), (.97, 1)]:
    S = [r for r in rows if lo <= (r['a'] + r['b']) / 2 < hi]
    if S:
        mid = st.mean((r['a'] + r['b']) / 2 for r in S); w = st.mean(r['y'] for r in S)
        print(f'  {lo:.2f}-{hi:.2f}: n={len(S):6d} mid {mid:.3f} won {w:.3f} ({100*(w-mid):+.1f} pts)')
for k in KS:
    S = [r for r in rows if r['k'] == k and 'fair' in r]
    if S:
        print(f'  k={k:2d}: Brier mid {st.mean(((r["a"]+r["b"])/2-r["y"])**2 for r in S):.4f} vs spot model {st.mean((r["fair"]-r["y"])**2 for r in S):.4f} (n={len(S)})')

print('\nTaker at the ask after fee, by price of the side bought (YES and NO pooled):')
for k in (30, 10, 5, 2):
    print(f'  k={k}')
    for lo, hi in [(.01, .10), (.10, .25), (.25, .40), (.40, .60), (.60, .75), (.75, .90), (.90, .97), (.97, .995)]:
        tr = []
        for r in rows:
            if r['k'] != k:
                continue
            for p, w in ((r['a'], r['y']), (1 - r['b'], 1 - r['y'])):
                if lo <= p < hi:
                    tr.append((r['day'], w - p - FEE(p), p + FEE(p)))
        print(f'    {lo:.2f}-{hi:.3f}: {boot(tr)}')

print('\nMaker: best bid at time t, filled only if a later trade printed strictly through it, held to settlement (no fee):')
for k in (30, 10, 5):
    tr = []
    for r in rows:
        if r['k'] != k or r['lo'] is None:
            continue
        if .05 <= r['b'] <= .95 and r['lo'] < r['b'] - 1e-9:
            tr.append((r['day'], r['y'] - r['b'], r['b']))
        if .05 <= 1 - r['a'] <= .95 and r['hi'] > r['a'] + 1e-9:
            tr.append((r['day'], (1 - r['y']) - (1 - r['a']), 1 - r['a']))
    print(f'  k={k:2d}: {boot(tr)}')

print('\nSpot model: buy when fair - ask - fee >= margin (same-minute quote, optimistic)')
for mg in (0.03, 0.05, 0.10):
    for k in (30, 10, 5, 2):
        tr = []
        for r in rows:
            if r['k'] != k or 'fair' not in r:
                continue
            f = r['fair']
            if f - r['a'] - FEE(r['a']) >= mg:
                tr.append((r['day'], r['y'] - r['a'] - FEE(r['a']), r['a'] + FEE(r['a'])))
            if (1 - f) - (1 - r['b']) - FEE(1 - r['b']) >= mg:
                p = 1 - r['b']; tr.append((r['day'], (1 - r['y']) - p - FEE(p), p + FEE(p)))
        print(f'  margin {mg:.2f} k={k:2d}: {boot(tr)}')
