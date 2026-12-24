"""How fast does the Kalshi KXBTC15M quote (public REST, polled ~1 Hz from a home connection) follow Coinbase spot?
Usage: analyze_live.py data/live_20261223.jsonl
Method: put both series on a 1-second grid (last value carried forward), convert the Kalshi mid into the spot
distance from strike it implies, and cross-correlate 1-second changes of that with 1-second changes of
log(Coinbase mid / strike) at lags -5..+15 s. Also: after a >= 3 bp spot move within 2 s, how many seconds until
the Kalshi mid has made half of the move it makes over the next 20 s."""
import json, sys, math, statistics as st
from statistics import NormalDist

N = NormalDist()
recs = [json.loads(l) for l in open(sys.argv[1])]
recs = [r for r in recs if 'kb' in r]
print('records', len(recs), 'span min', round((recs[-1]['t_k'] - recs[0]['t_k']) / 60, 1),
      'median Kalshi REST round trip', round(st.median(r['rtt_k'] for r in recs), 3), 's')
# realised 1-s sigma from the Coinbase samples, per minute scale
cs = [(r['t_cb'], (r['cb_bid'] + r['cb_ask']) / 2) for r in recs]
t0 = int(recs[0]['t_k']) + 1; t1 = int(recs[-1]['t_k'])
grid = list(range(t0, t1))


def ffill(pairs):
    out = {}; j = 0; last = None
    pairs = sorted(pairs)
    for g in grid:
        while j < len(pairs) and pairs[j][0] <= g:
            last = pairs[j][1]; j += 1
        out[g] = last
    return out


spot = ffill(cs)
km = ffill([(r['t_k'], ((r['kb'] + r['ka']) / 2, r['strike'], r['close'], r['kb'], r['ka'])) for r in recs])
# sigma per sqrt(second) from 10-s spot returns
r10 = [math.log(spot[g] / spot[g - 10]) for g in grid[10::10] if spot.get(g) and spot.get(g - 10)]
sig_s = st.pstdev(r10) / math.sqrt(10)
print(f'spot sigma {1e4*sig_s*math.sqrt(60):.2f} bp per sqrt(min) over the recording')

xs, xk = {}, {}
for g in grid:
    k = km.get(g); s = spot.get(g)
    if not k or not s:
        continue
    mid, K, close, b, a = k
    tau = close - g
    if tau < 90 or not (0.05 < mid < 0.95):
        continue
    eff = max(tau - 40, 1)          # last 60 s are averaged: ~ tau - 2/3 min of variance
    xs[g] = math.log(s / K)
    xk[g] = N.inv_cdf(mid) * sig_s * math.sqrt(eff)
keys = [g for g in grid if g in xs and g - 1 in xs and g in xk and g - 1 in xk]
print('usable seconds', len(keys))


def corr(a, b):
    ma, mb = st.mean(a), st.mean(b)
    va = sum((x - ma) ** 2 for x in a); vb = sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb) if va and vb else float('nan')


print('lag L (s): corr( d Kalshi-implied(t), d spot(t-L) )   [positive L = Kalshi behind spot]')
best = None
for L in range(-5, 16):
    a, b = [], []
    for g in keys:
        h = g - L
        if h in xs and h - 1 in xs:
            a.append(xk[g] - xk[g - 1]); b.append(xs[h] - xs[h - 1])
    c = corr(a, b)
    best = max(best or (c, L), (c, L))
    print(f'  L={L:+3d}: {c:+.3f}  (n={len(a)})')
print('peak at L =', best[1], 's')

# event study: spot jumps
ev = []
gs = sorted(xs)
for g in gs:
    if g - 2 not in xs or g + 20 not in xk or g - 2 not in xk:
        continue
    move = xs[g] - xs[g - 2]
    if abs(move) < 3e-4:
        continue
    if ev and g - ev[-1][0] < 20:
        continue
    total = xk[g + 20] - xk[g - 2]
    if total * move <= 0:
        ev.append((g, None)); continue
    half = None
    for d in range(-2, 21):
        if (xk[g + d] - xk[g - 2]) / total >= 0.5 if g + d in xk else False:
            half = d; break
    ev.append((g, half))
hs = [h for _, h in ev if h is not None]
print(f'spot moves >= 3 bp within 2 s: {len(ev)}; Kalshi followed in {len(hs)}; seconds to half of its 20-s response:',
      f'median {st.median(hs) if hs else None}, values {sorted(hs)}')
