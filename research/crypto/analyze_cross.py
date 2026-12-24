"""Polymarket US vs Kalshi on the same 15-minute BTC up/down contract (both settle on the CF Benchmarks BRTI
60-second average before the close vs before the open; Polymarket US 'priceToBeat' = Kalshi floor_strike).
Usage: analyze_cross.py   (needs data/pmus_btc15m.json, data/KXBTC15M_settled.json, data/KXBTC15M_candles.json)
Polymarket US history is book-derived per minute: long = cost of Up, short = cost of Down; no sizes.
Results come from Kalshi (same rule). Fees: Kalshi 0.07 p(1-p); Polymarket US taker 0.11 p(1-p) (app tier)
or 0.0695 p(1-p) (API, before the temporary 70% rebate)."""
import json, datetime as dt, statistics as st, collections, random

ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
FK = lambda p: 0.07 * p * (1 - p)
FP = {'app': lambda p: 0.11 * p * (1 - p), 'api': lambda p: 0.0695 * p * (1 - p)}
pm = json.load(open('data/pmus_btc15m.json'))
ks = {ts(m['close_time']): m for m in json.load(open('data/KXBTC15M_settled.json')) if m['result'] in ('yes', 'no')}
kc = json.load(open('data/KXBTC15M_candles.json'))

# alignment: which offset makes Polymarket's minute stamp line up with Kalshi's candle end?
def pairs(off):
    out = []
    for slug, v in pm.items():
        m = ks.get(v['end'])
        if not m or not v['hist'] or m['ticker'] not in kc:
            continue
        kq = {r[0]: r for r in kc[m['ticker']]}
        for t, lg, sh in v['hist']:
            if lg is None or sh is None:
                continue
            q = kq.get(t + off)
            if not q or q[1] is None or q[2] is None or not (0 < q[1] < q[2] < 1):
                continue
            out.append(dict(tk=m['ticker'], day=m['close_time'][:10], k=(v['end'] - (t + off)) // 60, y=1 if m['result'] == 'yes' else 0,
                            pl=lg, ps=sh, kb=q[1], ka=q[2]))
    return out

for off in (-60, 0, 60):
    P = [r for r in pairs(off) if 1 <= r['k'] <= 14 and 0.05 < r['pl'] < 0.95]
    if P:
        d = st.median(abs((r['pl'] + 1 - r['ps']) / 2 - (r['kb'] + r['ka']) / 2) for r in P)
        print(f'offset {off:+d}s: n={len(P)} median |PM mid - Kalshi mid| {100*d:.2f} pts')
OFF = min((-60, 0, 60), key=lambda o: st.median([abs((r['pl'] + 1 - r['ps']) / 2 - (r['kb'] + r['ka']) / 2)
                                                for r in pairs(o) if 1 <= r['k'] <= 14 and 0.05 < r['pl'] < 0.95] or [9]))
R = [r for r in pairs(OFF) if 1 <= r['k'] <= 14]
print(f'using offset {OFF}s (Polymarket stamp t = the minute starting at t); {len(R)} market-minutes, {len({r["day"] for r in R})} days')
sp = [r['pl'] + r['ps'] - 1 for r in R if 0.05 < r['pl'] < 0.95]
print(f'Polymarket US spread (long + short - 1): median {100*st.median(sp):.1f}c, mean {100*st.mean(sp):.2f}c')
ksp = [r['ka'] - r['kb'] for r in R if 0.05 < r['pl'] < 0.95]
print(f'Kalshi spread same minutes: median {100*st.median(ksp):.1f}c, mean {100*st.mean(ksp):.2f}c')


def boot(trades, it=2000):
    byd = collections.defaultdict(list)
    for d, p, c in trades:
        byd[d].append((p, c))
    ds = list(byd); rnd = random.Random(1); sims = []
    for _ in range(it):
        P = C = 0.0
        for d in (rnd.choice(ds) for _ in ds):
            for p, c in byd[d]:
                P += p; C += c
        sims.append(P / C)
    sims.sort()
    est = sum(t[1] for t in trades) / sum(t[2] for t in trades)
    return f'n={len(trades):5d} ROI {100*est:+6.2f}% [{100*sims[50]:+6.2f}, {100*sims[1949]:+6.2f}]'


# 1. cross-venue gaps: buy Up on one venue and Down on the other; payoff exactly $1
print('\n1. Cross-venue locks (buy Up on one venue + Down on the other at the minute quotes)')
for tier in ('gross', 'api', 'app'):
    cnt = 0; gains = []
    for r in R:
        best = None
        for c in (r['pl'] + (1 - r['kb']), r['ka'] + r['ps']):
            pass
        # Up on PM, Down on Kalshi
        cU = r['pl'] + (1 - r['kb']); cD = r['ka'] + r['ps']
        if tier != 'gross':
            cU += FP[tier](r['pl']) + FK(1 - r['kb']); cD += FK(r['ka']) + FP[tier](r['ps'])
        g = 1 - min(cU, cD)
        if g > 0:
            cnt += 1; gains.append(g)
    print(f'  {tier:5s}: minutes with a positive lock {cnt} of {len(R)} ({100*cnt/len(R):.1f}%); '
          f'median gain {100*st.median(gains) if gains else 0:.2f}c, share >= 2c {sum(g >= .02 for g in gains)/len(R)*100:.2f}% of minutes')
# persistence: does a >= 1c (after app fees) lock still exist in the next minute?
idx = {(r['day'], r['k'], r['pl'], r['kb']): r for r in R}

# 2. Polymarket US taker returns (its own fee), by price band of the side bought
print('\n2. Polymarket US taker at its ask (book-derived minute quotes), after fee; result from Kalshi (same rule)')
bands = [(.05, .25), (.25, .40), (.40, .60), (.60, .75), (.75, .90), (.90, .97), (.97, .995)]
for tier in ('app', 'api'):
    for lo, hi in bands:
        tr = []
        for r in R:
            for p, w in ((r['pl'], r['y']), (r['ps'], 1 - r['y'])):
                if lo <= p < hi:
                    tr.append((r['day'], w - p - FP[tier](p), p + FP[tier](p)))
        if tr:
            print(f'  {tier} {lo:.2f}-{hi:.3f}: {boot(tr)}')

# 3. which venue's mid is better calibrated where they disagree?
print('\n3. Where the mids disagree by >= 3 pts: realised frequency vs each mid')
for lo in (0.03, 0.05):
    hiK = [r for r in R if (r['kb'] + r['ka']) / 2 - (r['pl'] + 1 - r['ps']) / 2 >= lo]
    hiP = [r for r in R if (r['pl'] + 1 - r['ps']) / 2 - (r['kb'] + r['ka']) / 2 >= lo]
    for nm, S in (('Kalshi higher', hiK), ('PM higher', hiP)):
        if S:
            print(f'  >= {lo:.2f} {nm}: n={len(S)} won {st.mean(r["y"] for r in S):.3f}, Kalshi mid {st.mean((r["kb"]+r["ka"])/2 for r in S):.3f}, '
                  f'PM mid {st.mean((r["pl"]+1-r["ps"])/2 for r in S):.3f}')

# 4. Use Kalshi as the reference and trade on Polymarket US when its mid is off by >= m (taker on PM, app fee).
#    'same' = PM quote of the same minute; 'next' = PM quote one minute later (does the gap survive a minute?).
print('\n4. Follow Kalshi: buy on Polymarket US the side Kalshi favours when the mids differ by >= m (PM taker, app fee)')
nxt = {(r['tk'], r['k']): r for r in R}
for m in (0.02, 0.03, 0.05, 0.08):
    for mode in ('same', 'next'):
        tr = []; still = 0
        for r in R:
            km = (r['kb'] + r['ka']) / 2; pmm = (r['pl'] + 1 - r['ps']) / 2
            g = km - pmm
            if abs(g) < m or r['k'] < 2:
                continue
            q = r if mode == 'same' else nxt.get((r['tk'], r['k'] - 1))
            if not q:
                continue
            if mode == 'next' and abs((q['kb'] + q['ka']) / 2 - (q['pl'] + 1 - q['ps']) / 2) >= m:
                still += 1
            p, w = (q['pl'], r['y']) if g > 0 else (q['ps'], 1 - r['y'])
            if 0 < p < 1:
                tr.append((r['day'], w - p - FP['app'](p), p + FP['app'](p)))
        extra = f'; gap still >= m a minute later in {still} ({100*still/len(tr):.0f}%)' if mode == 'next' and tr else ''
        print(f'  m={m:.2f} {mode}: {boot(tr) if tr else "n=0"}{extra}')
