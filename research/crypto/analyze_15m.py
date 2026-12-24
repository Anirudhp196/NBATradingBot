"""Kalshi 15-minute crypto up/down markets: calibration, taker and maker returns, and a spot-based fair value.

Usage: analyze_15m.py SERIES PRODUCT   e.g. analyze_15m.py KXBTC15M BTC-USD
Inputs (from dl_markets.py, dl_candles.py, dl_spot.py): data/{SERIES}_settled.json, data/{SERIES}_candles.json,
data/cb_{PRODUCT}_1m.json. Writes data/{SERIES}_rows.json (one row per market x minutes-before-close) and prints tables.

Quotes are 1-minute candle closes (the book at the end of each minute), not the live book.
Fee: Kalshi quadratic taker fee 0.07*p*(1-p) per contract, unrounded (true for orders of ~100+ contracts;
a 1-contract order pays a full cent). Makers pay nothing on these series (fee_type 'quadratic').
"""
import json, sys, math, random, datetime as dt, collections, statistics as st

SER, PROD = sys.argv[1], sys.argv[2]
KS = [14, 10, 5, 3, 2, 1]            # minutes before close
MAX_SPREAD = 0.05
FEE = lambda p: 0.07 * p * (1 - p)
ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))

ms = [m for m in json.load(open(f'data/{SER}_settled.json')) if m['result'] in ('yes', 'no')]
cand = json.load(open(f'data/{SER}_candles.json'))
cb = json.load(open(f'data/cb_{PROD}_1m.json'))
CB = {t: (o, h, l, c) for t, o, h, l, c in zip(cb['t'], cb['o'], cb['h'], cb['l'], cb['c'])}
proxy = lambda r: sum(r) / 4       # ohlc4 of a 1-min candle ~ BRTI 60 s average (MAD ~1 bp, see FINDINGS)


def sigma_1m(t, n=60):
    """Std of 1-min log returns of Coinbase closes over the n minutes ending at t (known at t)."""
    cs = [CB[t - 60 * i][3] for i in range(n, 0, -1) if (t - 60 * i) in CB]
    r = [math.log(b / a) for a, b in zip(cs, cs[1:])]
    return st.pstdev(r) if len(r) > 20 else None


# return-measurement noise between Coinbase ohlc4 and BRTI (bp sd ~2.9) is added to the model variance;
# estimated from markets closing before 2026-12-01 only, to keep the test period out of it.
errs = []
for m in ms:
    if m['close_time'] >= '2026-12-01' or not m.get('expiration_value'):
        continue
    T, O = ts(m['close_time']), ts(m['open_time'])
    if (T - 60) in CB and (O - 60) in CB:
        errs.append(math.log(float(m['expiration_value']) / m['floor_strike']) - math.log(proxy(CB[T - 60]) / proxy(CB[O - 60])))
E2 = st.pvariance(errs)

rows = []
for m in ms:
    c = cand.get(m['ticker'])
    if not c:
        continue
    T, O = ts(m['close_time']), ts(m['open_time'])
    y = 1 if m['result'] == 'yes' else 0
    byend = {r[0]: r for r in c}
    r0 = CB.get(O - 60)
    for k in KS:
        t = T - 60 * k
        q = byend.get(t)
        if not q or q[1] is None or q[2] is None:
            continue
        b, a = q[1], q[2]
        row = dict(tk=m['ticker'], day=m['close_time'][:10], k=k, y=y, b=b, a=a, ok=(0 < b < a < 1 and a - b <= MAX_SPREAD))
        # next-minute quote (what you would hit if you needed a minute to act)
        q2 = byend.get(t + 60)
        if k > 1 and q2 and q2[1] is not None and q2[2] is not None:
            row['b2'], row['a2'] = q2[1], q2[2]
        # later trades (for resting-bid fill estimates): min trade price and min ask after t
        later = [r for r in c if t < r[0] <= T]
        lows = [r[7] for r in later if r[7] is not None]
        highs = [r[8] for r in later if r[8] is not None]
        row['lo'] = min(lows) if lows else None
        row['hi'] = max(highs) if highs else None
        # fair value from spot
        s = CB.get(t - 60)
        sg = sigma_1m(t)
        if s and r0 and sg:
            x = math.log(s[3] / proxy(r0))
            var = sg * sg * (k - 1 + 1 / 3) + E2
            row['fair'] = Phi(x / math.sqrt(var))
            row['x_bp'] = 1e4 * x
            row['sig_bp'] = 1e4 * sg
        rows.append(row)
json.dump(rows, open(f'data/{SER}_rows.json', 'w'))

days = sorted({r['day'] for r in rows})
print(f'{SER}: {len(ms)} settled markets, {len(days)} days {days[0]}..{days[-1]}, YES share {sum(m["result"]=="yes" for m in ms)/len(ms):.3f}')
print(f'return-noise sd (Coinbase vs BRTI, 15-min return) {1e4*math.sqrt(E2):.2f} bp')


def boot(trades, it=2000, seed=1):
    """trades: list of (day, pnl, cost). ROI = sum pnl / sum cost; 95% range by resampling whole days."""
    if not trades:
        return None
    byd = collections.defaultdict(list)
    for d, p, cst in trades:
        byd[d].append((p, cst))
    ds = list(byd)
    rnd = random.Random(seed)
    est = sum(p for _, p, _ in trades) / sum(cst for _, _, cst in trades)
    sims = []
    for _ in range(it):
        P = C = 0.0
        for d in (rnd.choice(ds) for _ in ds):
            for p, cst in byd[d]:
                P += p; C += cst
        sims.append(P / C if C else 0)
    sims.sort()
    return est, sims[int(0.025 * it)], sims[int(0.975 * it)]


def fmt(trades):
    r = boot(trades)
    if not r:
        return 'n=0'
    n = len(trades)
    return f'n={n:5d} ROI {100*r[0]:+6.2f}% [{100*r[1]:+6.2f}, {100*r[2]:+6.2f}]'


ok = [r for r in rows if r['ok']]
print(f'\nquotes usable (two-sided, spread <= {MAX_SPREAD}): {len(ok)} of {len(rows)}')
for k in KS:
    sp = [r['a'] - r['b'] for r in ok if r['k'] == k]
    print(f'  k={k:2d} min: n={len(sp)} median spread {100*st.median(sp):.2f}c, mean {100*st.mean(sp):.2f}c')

# 1. calibration of the mid
print('\n1. Calibration of the mid (all k pooled; by k below)')
bands = [(0, .05), (.05, .15), (.15, .3), (.3, .45), (.45, .55), (.55, .7), (.7, .85), (.85, .95), (.95, 1)]
for lo, hi in bands:
    sel = [r for r in ok if lo <= (r['a'] + r['b']) / 2 < hi]
    if sel:
        mid = st.mean((r['a'] + r['b']) / 2 for r in sel); hit = st.mean(r['y'] for r in sel)
        print(f'  mid {lo:.2f}-{hi:.2f}: n={len(sel):5d} mean mid {mid:.3f} won {hit:.3f} diff {100*(hit-mid):+.1f} pts')
for k in KS:
    sel = [r for r in ok if r['k'] == k]
    br_m = st.mean(((r['a'] + r['b']) / 2 - r['y']) ** 2 for r in sel)
    fs = [r for r in sel if 'fair' in r]
    br_f = st.mean((r['fair'] - r['y']) ** 2 for r in fs)
    br_m2 = st.mean(((r['a'] + r['b']) / 2 - r['y']) ** 2 for r in fs)
    print(f'  k={k:2d}: Brier mid {br_m2:.4f} vs spot model {br_f:.4f} (n={len(fs)})')

# 2. taker returns by side price band and k
print('\n2. Taker: buy at the ask after fee, by price of the side bought (YES and NO pooled), ROI on cost')
pb = [(0.01, .10), (.10, .25), (.25, .40), (.40, .60), (.60, .75), (.75, .90), (.90, .97), (.97, .995)]
for k in KS:
    print(f'  k={k} min before close')
    for lo, hi in pb:
        tr = []
        for r in ok:
            if r['k'] != k:
                continue
            for p, win in ((r['a'], r['y']), (1 - r['b'], 1 - r['y'])):
                if lo <= p < hi:
                    tr.append((r['day'], win - p - FEE(p), p + FEE(p)))
        print(f'    {lo:.2f}-{hi:.3f}: {fmt(tr)}  won {st.mean(t[1]+t[2] for t in tr) if tr else 0:.3f}')
print('  YES side only vs NO side only (all prices 0.05-0.95):')
for k in KS:
    ty = [(r['day'], r['y'] - r['a'] - FEE(r['a']), r['a'] + FEE(r['a'])) for r in ok if r['k'] == k and .05 <= r['a'] <= .95]
    tn = [(r['day'], (1 - r['y']) - (1 - r['b']) - FEE(1 - r['b']), 1 - r['b'] + FEE(1 - r['b'])) for r in ok if r['k'] == k and .05 <= 1 - r['b'] <= .95]
    print(f'    k={k:2d}: YES {fmt(ty)} | NO {fmt(tn)}')

# 3. favourite at the end ("end-of-window snipe"): buy the side priced 0.85-0.99 at k minutes
print('\n3. Buy the favourite late (side ask in band), taker after fee')
for lo, hi in [(.80, .90), (.90, .95), (.95, .98), (.98, .995)]:
    for k in (3, 2, 1):
        tr = []
        for r in ok:
            if r['k'] != k:
                continue
            for p, win in ((r['a'], r['y']), (1 - r['b'], 1 - r['y'])):
                if lo <= p < hi:
                    tr.append((r['day'], win - p - FEE(p), p + FEE(p)))
        print(f'  ask {lo:.2f}-{hi:.3f} k={k}: {fmt(tr)}')

# 4. maker: resting bid at the best bid at time t (YES bid at b, or NO bid at 1-a), 0 fee, if filled
print('\n4. Maker: join the best bid at time t; pnl if filled (no fee). Fill proxies from later 1-min trade ranges:')
print('   "touched" = a later trade at or below our price; "through" = a later trade strictly below it (queue certainly cleared)')
for k in (14, 10, 5, 2):
    for nm in ('all', 'touched', 'through'):
        tr = []
        for r in ok:
            if r['k'] != k or r['lo'] is None:
                continue
            # YES bid at b: filled if YES traded <= b. NO bid at 1-a: filled if YES traded >= a
            for side in ('yes', 'no'):
                if side == 'yes':
                    p, win = r['b'], r['y']; touched = r['lo'] <= p + 1e-9; through = r['lo'] < p - 1e-9
                else:
                    p, win = 1 - r['a'], 1 - r['y']; touched = r['hi'] >= r['a'] - 1e-9; through = r['hi'] > r['a'] + 1e-9
                if not (.05 <= p <= .95):
                    continue
                if nm == 'touched' and not touched:
                    continue
                if nm == 'through' and not through:
                    continue
                tr.append((r['day'], win - p, p))
        print(f'  k={k:2d} {nm:8s}: {fmt(tr)}')

# 5. spot model vs market
print('\n5. Spot model fair vs Kalshi quote. Buy when fair - ask - fee >= margin (either side).')
print('   "same-minute" uses the quote at the same minute close as the spot print (optimistic: no reaction time);')
print('   "next-minute" uses the quote one minute later (pessimistic).')
for mg in (0.02, 0.05, 0.10):
    for k in (14, 10, 5, 3, 2, 1):
        for mode in ('same', 'next'):
            tr = []
            for r in ok:
                if r['k'] != k or 'fair' not in r:
                    continue
                f = r['fair']
                for side in ('yes', 'no'):
                    if side == 'yes':
                        sig = f - r['a'] - FEE(r['a']) >= mg
                    else:
                        sig = (1 - f) - (1 - r['b']) - FEE(1 - r['b']) >= mg
                    if not sig:
                        continue
                    if mode == 'same':
                        a, b = r['a'], r['b']
                    else:
                        if 'a2' not in r:
                            continue
                        a, b = r['a2'], r['b2']
                    p = a if side == 'yes' else 1 - b
                    if not (0 < p < 1):
                        continue
                    win = r['y'] if side == 'yes' else 1 - r['y']
                    tr.append((r['day'], win - p - FEE(p), p + FEE(p)))
            if mode == 'next' and k == 1:
                continue
            print(f'  margin {mg:.2f} k={k:2d} {mode}: {fmt(tr)}')
dis = [abs(r['fair'] - (r['a'] + r['b']) / 2) for r in ok if 'fair' in r]
print(f'  |fair - mid|: median {100*st.median(dis):.1f} pts, share >= 5 pts {sum(d >= .05 for d in dis)/len(dis):.3f}, >= 10 pts {sum(d >= .10 for d in dis)/len(dis):.3f} (n={len(dis)})')
