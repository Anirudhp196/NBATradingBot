"""Analyse live_cross.py recordings: Kalshi vs Polymarket US quotes on the same BTC 15-minute window, ~1 Hz.
Usage: analyze_live_cross.py data/live_cross_*.jsonl [TICKER ...]   (TICKERs with data/trades/{TICKER}.json: also
tests whether Kalshi's /orderbook endpoint is fresher than /markets by lagging it against trade prints)."""
import json, sys, statistics as st, collections, math

FK = lambda p: 0.07 * p * (1 - p)
FP = lambda p: 0.11 * p * (1 - p)
R = []
for l in open(sys.argv[1]):
    r = json.loads(l)
    if 'k_ob' not in r:
        continue
    y = r['k_ob'].get('yes_dollars') or []; n = r['k_ob'].get('no_dollars') or []
    pb, po = r['p']['bids'], r['p']['offers']
    if not y or not n or not pb or not po:
        continue
    by = max(y, key=lambda x: float(x[0])); bn = max(n, key=lambda x: float(x[0]))
    r.update(kb=float(by[0]), kbs=float(by[1]), ka=1 - float(bn[0]), kas=float(bn[1]),
             pbid=pb[0][0], pbs=pb[0][1], pask=po[0][0], pas=po[0][1])
    r['tau'] = r['close'] - r['t_k']
    R.append(r)
print('paired samples', len(R), 'windows', len({r['tk'] for r in R}), 'span min', round((R[-1]['t_k'] - R[0]['t_k']) / 60, 1))
S = [r for r in R if r['tau'] > 60 and 0.05 < r['kb'] < 0.95]
print('Kalshi spread median', round(st.median(r['ka'] - r['kb'] for r in S), 3), '| PM US spread median', round(st.median(r['pask'] - r['pbid'] for r in S), 3))
print('size at touch (contracts) Kalshi bid/ask median', round(st.median(r['kbs'] for r in S)), round(st.median(r['kas'] for r in S)),
      '| PM US bid/ask median', round(st.median(r['pbs'] for r in S)), round(st.median(r['pas'] for r in S)))
g = [((r['ka'] + r['kb']) - (r['pask'] + r['pbid'])) / 2 for r in S]
print(f'Kalshi mid - PM mid: median {100*st.median(g):+.2f} pts, mean |gap| {100*st.mean(abs(x) for x in g):.2f}, '
      f'share |gap| >= 2 pts {sum(abs(x) >= .02 for x in g)/len(g):.3f}, >= 3 pts {sum(abs(x) >= .03 for x in g)/len(g):.3f}, >= 5 pts {sum(abs(x) >= .05 for x in g)/len(g):.3f}')
# locks: buy Up on one venue and Down on the other, after taker fees (PM app tier)
locks = []
for r in S:
    c1 = r['pask'] + FP(r['pask']) + (1 - r['kb']) + FK(1 - r['kb']); s1 = min(r['pas'], r['kbs'])
    c2 = r['ka'] + FK(r['ka']) + (1 - r['pbid']) + FP(1 - r['pbid']); s2 = min(r['kas'], r['pbs'])
    for c, s in ((c1, s1), (c2, s2)):
        if c < 1:
            locks.append((1 - c, s, r['t_k']))
print(f'after-fee locks at the touch: {len(locks)} of {len(S)} samples; '
      + (f'median gain {100*st.median(x[0] for x in locks):.2f}c on median {st.median(x[1] for x in locks):.0f} contracts' if locks else ''))
# persistence of |gap| >= 3 pts, in consecutive samples
runs = []; cur = 0
for x in g:
    if abs(x) >= 0.03:
        cur += 1
    elif cur:
        runs.append(cur); cur = 0
if cur:
    runs.append(cur)
print('runs of |gap| >= 3 pts (samples ~1 s apart):', sorted(runs))
# who leads? corr of 3-s changes of Kalshi mid(t) vs PM mid(t-L) on a 1-s grid
km = {int(r['t_k']): (r['ka'] + r['kb']) / 2 for r in S}
pm = {int(r['t_p']): (r['pask'] + r['pbid']) / 2 for r in S}


def corr(a, b):
    ma, mb = st.mean(a), st.mean(b)
    va = sum((x - ma) ** 2 for x in a); vb = sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb) if va and vb else float('nan')


print('lead/lag: corr of 3-s changes, PM mid(t) vs Kalshi mid(t-L)  [positive L = PM behind Kalshi]')
for L in range(-4, 9):
    a, b = [], []
    for t in pm:
        if t - 3 in pm and t - L in km and t - 3 - L in km:
            a.append(pm[t] - pm[t - 3]); b.append(km[t - L] - km[t - 3 - L])
    if len(a) > 30:
        print(f'  L={L:+3d}s: {corr(a, b):+.3f} (n={len(a)})')
# Kalshi /orderbook freshness against trades
for tk in sys.argv[2:]:
    tr = json.load(open(f'data/trades/{tk}.json'))
    sec = collections.defaultdict(lambda: [0.0, 0.0])
    for t in tr:
        if 0.08 <= t[1] <= 0.92:
            sec[int(t[0])][0] += t[1] * t[2]; sec[int(t[0])][1] += t[2]
    vw = {s: a / c for s, (a, c) in sec.items()}
    ob = {int(r['t_k']): (r['ka'] + r['kb']) / 2 for r in R if r['tk'] == tk and 0.08 < r['kb'] < 0.92}
    print(f'{tk}: /orderbook mid at fetch time t vs trade VWAP at t-L')
    for L in range(-2, 9):
        a, b = [], []
        for s in ob:
            if s - 3 in ob and s - L in vw and s - 3 - L in vw:
                a.append(ob[s] - ob[s - 3]); b.append(vw[s - L] - vw[s - 3 - L])
        if len(a) > 30:
            print(f'  L={L:+3d}s: {corr(a, b):+.3f} (n={len(a)})')
