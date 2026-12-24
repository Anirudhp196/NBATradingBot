"""Step 1c: Polymarket US vs Kalshi on identical brackets, Dec 1-22, from public hourly history.
PM US /v1/price-history gives hourly longPrice / shortPrice (read here as the YES ask and the NO ask, so
YES bid = 1 - shortPrice; book-derived, no sizes).  Kalshi from candles.json.  -> results_pmus.txt"""
import json, sys, datetime as dt, collections, statistics as stt
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from wget_ import get
from download import CITIES
from build import bounds

G = 'https://gateway.polymarket.us'
CODES = {'nyc': 'KXHIGHNY', 'aus': 'KXHIGHAUS', 'mia': 'KXHIGHMIA', 'phl': 'KXHIGHPHIL', 'lax': 'KXHIGHLAX', 'mdw': 'KXHIGHCHI'}
MON = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
settled = json.load(open('settled.json'))
C = json.load(open('candles.json'))
OUT = []
def P(*a):
    s = ' '.join(str(x) for x in a); print(s); OUT.append(s)


def pm_bounds(title):
    t = title.replace('°', '').replace('F', '').strip()
    if 'or below' in t:
        return (-99.0, int(t.split()[0]) + 0.5)
    if 'or above' in t:
        return (int(t.split()[0]) - 0.5, 199.0)
    a, b = t.split(' to ')
    return (int(a) - 0.5, int(b) + 0.5)


pairs = []   # (city, date, hour_ts, pm_yes_ask, pm_yes_bid, k_bid, k_ask, y)
pmh = {}     # kalshi ticker -> [[ts, pm_yes_ask, pm_yes_bid], ...]
nmatch = ntot = 0
for code, ks in CODES.items():
    tz = ZoneInfo(CITIES[ks][1])
    km = collections.defaultdict(dict)
    for m in settled[ks]:
        km[m['event_ticker']][bounds(m)] = m
    for day in range(1, 23):
        D = dt.date(2026, 12, day)
        try:
            ev = get(f'{G}/v1/events/slug/temp-{code}high-{D}')['event']
        except Exception:
            continue
        kev = km.get(f'{ks}-{D:%y}{MON[D.month-1]}{D:%d}', {})
        for m in ev['markets']:
            ntot += 1
            b = pm_bounds(m['title'])
            k = kev.get(b)
            if not k or k['ticker'] not in C:
                continue
            nmatch += 1
            st = int(dt.datetime.combine(D - dt.timedelta(days=1), dt.time(16), tz).timestamp())
            h = get(f"{G}/v1/price-history?symbol={m['slug']}&timestamp.startTimestamp={st}"
                    f"&timestamp.endTimestamp={st + 24*3600 - 1}&fidelity=60").get('history', [])
            kc = {x[0]: x for x in C[k['ticker']]}
            pmh[k['ticker']] = [[x['timestamp'], x.get('longPrice'), None if x.get('shortPrice') is None else 1 - x['shortPrice']] for x in h]
            y = 1 if k['result'] == 'yes' else 0
            for x in h:
                # PM's hourly point at t matches the Kalshi candle that closes at t+1h (alignment check below:
                # mean |mid diff| 0.8c at +1h vs 3.4c at 0h), so the PM timestamp marks the start of its hour
                t = x['timestamp'] + 3600
                if t not in kc or x.get('longPrice') is None or x.get('shortPrice') is None:
                    continue
                kb, ka = kc[t][1], kc[t][2]
                if kb is None or ka is None:
                    continue
                pairs.append((code, str(D), t, x['longPrice'], 1 - x['shortPrice'], kb, ka, y))

P(f'PM US markets {ntot}, with an identical Kalshi bracket {nmatch}; matched hourly pairs {len(pairs)}')
fee_k = lambda p: 0.07 * p * (1 - p)
fee_pm = lambda p: 0.095 * p * (1 - p)   # feeCoefficient shown on PM US weather markets (app tier); API tier may be lower
ok = [r for r in pairs if 0 < r[4] < r[3] < 1 and 0 < r[5] < r[6] < 1]
P(f'two-sided on both venues: {len(ok)}')
d_mid = [((r[3] + r[4]) / 2 - (r[5] + r[6]) / 2) for r in ok]
P(f'PM mid - Kalshi mid: median {stt.median(d_mid)*100:+.1f}c, mean |diff| {stt.mean(abs(x) for x in d_mid)*100:.1f}c, '
  f'|diff| >= 3c in {sum(abs(x) >= 0.03 for x in d_mid)/len(d_mid):.0%}')
P(f'spread: PM median {stt.median(r[3]-r[4] for r in ok)*100:.0f}c, Kalshi median {stt.median(r[6]-r[5] for r in ok)*100:.0f}c')
# crossed books across venues: buy YES on one, NO on the other
arb = []
for r in ok:
    c1 = r[3] + fee_pm(r[3]) + (1 - r[5]) + fee_k(1 - r[5])     # YES on PM at ask, NO on Kalshi at 1-bid
    c2 = r[6] + fee_k(r[6]) + (1 - r[4]) + fee_pm(1 - r[4])     # YES on Kalshi, NO on PM
    best = min(c1, c2)
    if best < 1:
        arb.append((r, 1 - best))
P(f'hours where buying YES on one venue and NO on the other cost < $1 after both taker fees: {len(arb)} of {len(ok)}'
  + (f'; median gain {stt.median(g for _, g in arb)*100:.1f}c, distinct markets {len(set((r[0], r[1]) for r, _ in arb))} city-days' if arb else ''))
json.dump(pairs, open('pmus_pairs.json', 'w')); json.dump(pmh, open('pmus_hist.json', 'w'))
if arb:
    tz_of = {c: ZoneInfo(CITIES[k][1]) for c, k in CODES.items()}
    byh = collections.Counter()
    for r, g in arb:
        h = dt.datetime.fromtimestamp(r[2], tz_of[r[0]])
        byh['D-1' if str(h.date()) < r[1] else ('D before 12' if h.hour < 12 else 'D 12+')] += 1
    tot = collections.Counter()
    for r in ok:
        h = dt.datetime.fromtimestamp(r[2], tz_of[r[0]])
        tot['D-1' if str(h.date()) < r[1] else ('D before 12' if h.hour < 12 else 'D 12+')] += 1
    P('  crossed hours by local time: ' + ', '.join(f"{k} {byh[k]}/{tot[k]}" for k in ['D-1', 'D before 12', 'D 12+']))
    g = sorted(x for _, x in arb)
    P(f'  gain quartiles {g[len(g)//4]*100:.1f}c / {g[len(g)//2]*100:.1f}c / {g[3*len(g)//4]*100:.1f}c; gains >= 5c: {sum(x >= 0.05 for x in g)}')
    keys = collections.Counter((r[0], r[1], round(r[3], 2), round(r[4], 2)) for r, _ in arb)
    run = collections.defaultdict(list)
    for r, _ in arb:
        run[(r[0], r[1], r[3] + r[4])].append(r[2])
    # did the cross pay?  side bought on PM vs outcome
    res = []
    for r, gain in arb:
        c1 = r[3] + fee_pm(r[3]) + (1 - r[5]) + fee_k(1 - r[5])
        res.append(('PM YES + Kalshi NO' if c1 < 1 else 'Kalshi YES + PM NO'))
    P('  directions: ' + str(collections.Counter(res)))
# timestamp alignment check: PM history shifted by k hours against Kalshi candle closes
for k in (-2, -1, 0, 1, 2):
    d = []
    for tk, hs in pmh.items():
        kc = {x[0]: x for x in C[tk]}
        for t, a, b in hs:
            x = kc.get(t + k * 3600)   # raw PM timestamps here
            if x and a is not None and b is not None and x[1] and x[2] and 0 < b < a < 1 and 0 < x[1] < x[2] < 1:
                d.append(abs((a + b) / 2 - (x[1] + x[2]) / 2))
    P(f'  PM point at t vs Kalshi candle closing at t{k:+d}h: mean |mid diff| {stt.mean(d)*100:.2f}c (n={len(d)})')
# which venue's mid is closer to the outcome
bk = stt.mean(((r[5] + r[6]) / 2 - r[7]) ** 2 for r in ok)
bp = stt.mean(((r[3] + r[4]) / 2 - r[7]) ** 2 for r in ok)
P(f'Brier on the same hours: Kalshi mid {bk:.4f}, PM US mid {bp:.4f}')
open('results_pmus.txt', 'w').write('\n'.join(OUT) + '\n')
