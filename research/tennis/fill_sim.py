"""Rough fill check for resting YES bids on favourites (bid 70-98c) in Challenger/ITF markets.
Bid = best YES bid at the lag-2 pre-match quote; window = from that quote to 1 h before the hour
flagged as the start. Fill (optimistic): any trade printed at YES price <= bid. Fill (conservative):
any trade at YES price < bid (the level traded through). Uses public /markets/trades.
Sample: random N markets (default 400). Output data/fill_sim.json."""
import sys, os, json, random, collections, urllib.parse
import datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import get, KALSHI, DATA

N = int(sys.argv[1]) if len(sys.argv) > 1 else 400
random.seed(5)


def ts(s):
    return int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())


def fee(p):
    return 0.07 * p * (1 - p)


cands = []
for ser in ['KXATPCHALLENGERMATCH', 'KXWTACHALLENGERMATCH', 'KXITFMATCH', 'KXITFWMATCH']:
    ms = json.load(open(os.path.join(DATA, f'settled_{ser}.json')))
    cs = json.load(open(os.path.join(DATA, f'candles_{ser}.json')))
    ev = collections.defaultdict(list)
    for m in ms:
        ev[m['event_ticker']].append(m)
    for e, mm in ev.items():
        if len(mm) != 2:
            continue
        vol = collections.Counter()
        for m in mm:
            for t, b, a, v in cs.get(m['ticker'], []):
                vol[t] += v
        tot = sum(vol.values())
        flag = next((t for t in sorted(vol) if tot and vol[t] >= 0.05 * tot), None)
        if flag is None:
            continue
        for m in mm:
            rows = [r for r in cs.get(m['ticker'], []) if r[0] <= flag - 7200]
            if not rows:
                continue
            t, b, a, v = rows[-1]
            if b is None or a is None or not (70 <= b <= 97 and b < a and a - b <= 6):
                continue
            cands.append(dict(ticker=m['ticker'], series=ser, t=t, end=flag - 3600, b=b / 100, a=a / 100,
                              y=float(m['settlement_value_dollars']), day=dt.datetime.utcfromtimestamp(t).strftime('%Y-%m-%d')))
print('candidates', len(cands))
sample = random.sample(cands, min(N, len(cands)))
for i, c in enumerate(sample):
    url = f"{KALSHI}/markets/trades?ticker={urllib.parse.quote(c['ticker'])}&min_ts={c['t']}&max_ts={c['end']}&limit=1000"
    try:
        tr = get(url, ttl=None, gap=0.45).get('trades', [])
    except Exception as e:
        c['err'] = str(e)
        continue
    px = [(float(x.get('yes_price_dollars') or 0), float(x.get('count_fp') or 0), x.get('taker_side')) for x in tr]
    c['n_trades'] = len(px)
    c['vol_at_or_below'] = sum(q for p, q, s in px if p <= c['b'] + 1e-9)
    c['fill_opt'] = any(p <= c['b'] + 1e-9 for p, q, s in px)
    c['fill_cons'] = any(p < c['b'] - 1e-9 for p, q, s in px)
    if i % 100 == 99:
        print(i + 1, 'done', flush=True)
json.dump(sample, open(os.path.join(DATA, 'fill_sim.json'), 'w'))
ok = [c for c in sample if 'fill_opt' in c]


def roi(s):
    cost = sum(c['b'] for c in s)
    return (sum(c['y'] for c in s) - cost) / cost if cost else float('nan')


def boot(s, n=1000):
    byd = collections.defaultdict(list)
    for c in s:
        byd[c['day']].append(c)
    days = list(byd)
    v = sorted(roi([x for d in random.choices(days, k=len(days)) for x in byd[d]]) for _ in range(n))
    return v[25], v[974]


print(f"sampled {len(ok)} favourite bids (70-97c), window median {sorted((c['end']-c['t'])/3600 for c in ok)[len(ok)//2]:.1f} h")
for name, sel in [('all bids (if every one filled)', lambda c: True), ('filled, optimistic (trade <= bid)', lambda c: c['fill_opt']),
                  ('filled, conservative (trade < bid)', lambda c: c['fill_cons']), ('not filled (no trade <= bid)', lambda c: not c['fill_opt'])]:
    s = [c for c in ok if sel(c)]
    if len(s) < 20:
        print(f"  {name}: n={len(s)} (too few)")
        continue
    lo, hi = boot(s)
    print(f"  {name:36} n={len(s):4} ({len(s)/len(ok):.0%}) avg bid {sum(c['b'] for c in s)/len(s):.3f} won {sum(c['y'] for c in s)/len(s):.3f} ROI {roi(s)*100:+.1f}% [{lo*100:+.1f}, {hi*100:+.1f}]")
