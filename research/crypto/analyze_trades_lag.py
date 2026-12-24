"""Kalshi trade prints of one KXBTC15M market vs the Coinbase ticker recorded at ~1 Hz at the same time.
Usage: analyze_trades_lag.py TICKER data/live_*.jsonl [cbtime]
Prints: trade-size profile, volume by minute, taker side, and the lag (s) at which per-second Kalshi trade-implied
spot distance best tracks Coinbase spot. Trades execute on the real book, so this lag is the market's, not REST's."""
import json, sys, math, statistics as st, collections
from statistics import NormalDist

N = NormalDist()
tk, live = sys.argv[1], sys.argv[2]
tr = json.load(open(f'data/trades/{tk}.json'))
recs = [json.loads(l) for l in open(live)]
recs = [r for r in recs if 'kb' in r and r['ticker'] == tk]
K = recs[0]['strike']; close = recs[0]['close']; open_ = close - 900
print(tk, 'strike', K, 'trades', len(tr), 'contracts', round(sum(t[2] for t in tr)))
sz = sorted(t[2] for t in tr)
print('trade size: median', sz[len(sz) // 2], 'p90', sz[9 * len(sz) // 10], 'share of trades < 10 contracts',
      round(sum(s < 10 for s in sz) / len(sz), 3), 'share with fractional size', round(sum(s != int(s) for s in sz) / len(sz), 3))
prem = sum(t[2] * (t[1] if t[3] == 'yes' else 1 - t[1]) for t in tr)
print(f'taker premium paid ${prem:,.0f}; taker YES share of contracts {sum(t[2] for t in tr if t[3]=="yes")/sum(t[2] for t in tr):.3f}')
bym = collections.Counter()
for t in tr:
    bym[int((t[0] - open_) // 60)] += t[2]
tot = sum(bym.values())
print('contracts by minute of window:', ' '.join(f'{m}:{100*bym[m]/tot:.0f}%' for m in sorted(bym) if 0 <= m <= 15))
ext = sum(t[2] for t in tr if t[1] <= 0.02 or t[1] >= 0.98)
print(f'share of contracts traded at <=2c or >=98c: {ext/tot:.3f}')

# per-second VWAP of yes price, 0.08-0.92 only
sec = collections.defaultdict(lambda: [0.0, 0.0])
for t in tr:
    if 0.08 <= t[1] <= 0.92:
        s = int(t[0]); sec[s][0] += t[1] * t[2]; sec[s][1] += t[2]
import datetime as dt
USE_CB_TIME = len(sys.argv) > 3 and sys.argv[3] == 'cbtime'   # time spot by Coinbase's own last-trade stamp, not our fetch time
ctime = lambda r: dt.datetime.fromisoformat(r['cb_time'][:26].replace('Z', '') + '+00:00').timestamp()
spot = sorted(((ctime(r) if USE_CB_TIME else r['t_cb']), (r['cb_bid'] + r['cb_ask']) / 2) for r in recs)
if USE_CB_TIME:
    print('Coinbase stamp minus our fetch time: median', round(st.median(ctime(r) - r['t_cb'] for r in recs), 2), 's')
t0, t1 = int(spot[0][0]) + 1, int(spot[-1][0])
grid = range(t0, t1)
sp = {}; j = 0; last = None
for g in grid:
    while j < len(spot) and spot[j][0] <= g:
        last = spot[j][1]; j += 1
    sp[g] = last
r10 = [math.log(sp[g] / sp[g - 10]) for g in list(grid)[10::10] if sp.get(g) and sp.get(g - 10)]
sig = st.pstdev(r10) / math.sqrt(10)
xk = {}
for s, (pv, c) in sec.items():
    if t0 <= s < t1 and close - s > 90:
        xk[s] = N.inv_cdf(pv / c) * sig * math.sqrt(close - s - 40)
xs = {g: math.log(sp[g] / K) for g in grid if sp.get(g)}
print('seconds with trades in 8-92c:', len(xk))


def corr(a, b):
    ma, mb = st.mean(a), st.mean(b)
    va = sum((x - ma) ** 2 for x in a); vb = sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


print('lag L: corr of 3-s changes, Kalshi trade-implied(t) vs Coinbase(t-L); level RMSE (bp)')
for L in range(-4, 11):
    a, b, e = [], [], []
    for s in xk:
        if s - 3 in xk and s - L in xs and s - 3 - L in xs:
            a.append(xk[s] - xk[s - 3]); b.append(xs[s - L] - xs[s - 3 - L])
        if s - L in xs:
            e.append((xk[s] - xs[s - L]) ** 2)
    print(f'  L={L:+3d}s: corr {corr(a, b):+.3f} (n={len(a)})  RMSE {1e4*math.sqrt(st.mean(e)):.2f} bp')

# How stale is the public REST top of book? Compare the REST mid we fetched at time t with the trade VWAP at t - L.
print('REST staleness: corr of 3-s changes, REST mid at fetch time t vs trade VWAP at t-L (both Kalshi)')
rest = {}
for r in recs:
    rest.setdefault(int(r['t_k']), (r['kb'] + r['ka']) / 2)
vw = {s: pv / c for s, (pv, c) in sec.items()}
for L in range(-2, 11):
    a, b = [], []
    for s in rest:
        if s - 3 in rest and s - L in vw and s - 3 - L in vw and 0.08 < rest[s] < 0.92:
            a.append(rest[s] - rest[s - 3]); b.append(vw[s - L] - vw[s - 3 - L])
    if len(a) > 30:
        print(f'  L={L:+3d}s: corr {corr(a, b):+.3f} (n={len(a)})')
