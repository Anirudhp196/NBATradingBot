"""Side check: KXRAIN ("Where will it rain daily", the most-traded weather series) - calibration and
taker/maker returns at fixed times, live window only (batch candles).  -> results_rain.txt"""
import json, sys, urllib.parse, collections, datetime as dt, random
sys.path.insert(0, '.')
from wget_ import kalshi
from common import roi_ci, fmt, fee

ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
ms, cur = [], ''
while True:
    d = kalshi('/markets?series_ticker=KXRAIN&status=settled&limit=1000' + (f'&cursor={cur}' if cur else ''))
    ms += d.get('markets', []); cur = d.get('cursor')
    if not cur or not d.get('markets'):
        break
ms = [m for m in ms if m.get('result') in ('yes', 'no')]
byev = collections.defaultdict(list)
for m in ms:
    byev[m['event_ticker']].append(m)
rows = []
for ev, mm in sorted(byev.items()):
    for i in range(0, len(mm), 100):
        ch = mm[i:i + 100]
        st = min(ts(m['open_time']) for m in ch); en = max(ts(m['close_time']) for m in ch)
        r = kalshi(f"/markets/candlesticks?market_tickers={urllib.parse.quote(','.join(m['ticker'] for m in ch))}"
                   f"&start_ts={st}&end_ts={en}&period_interval=60")
        cl = {m['ticker']: m for m in ch}
        for x in r.get('markets', []):
            m = cl[x['market_ticker']]
            cs = [c for c in x['candlesticks'] if c['yes_bid'].get('close_dollars') and c['yes_ask'].get('close_dollars')]
            close = ts(m['close_time'])
            for lab, hrs in [('24h before close', 24), ('12h before close', 12), ('6h before close', 6)]:
                q = [c for c in cs if c['end_period_ts'] <= close - hrs * 3600]
                if not q:
                    continue
                b = float(q[-1]['yes_bid']['close_dollars']); a = float(q[-1]['yes_ask']['close_dollars'])
                if 0 < b < a < 1 and a - b <= 0.06:
                    rows.append((lab, ev.split('-')[1], b, a, 1 if m['result'] == 'yes' else 0))
OUT = [f'KXRAIN settled markets {len(ms)}, events {len(byev)}, quote rows {len(rows)}']
for lab in ['24h before close', '12h before close', '6h before close']:
    rs = [r for r in rows if r[0] == lab]
    OUT.append(f'\n{lab}: n={len(rs)}')
    for lo, hi in [(0, .1), (.1, .3), (.3, .5), (.5, .7), (.7, .9), (.9, 1)]:
        x = [r for r in rs if lo <= (r[2] + r[3]) / 2 < hi]
        if len(x) >= 20:
            OUT.append(f"  mid {lo*100:.0f}-{hi*100:.0f}: won {sum(r[4] for r in x)/len(x)*100:.0f}% at {sum((r[2]+r[3])/2 for r in x)/len(x)*100:.0f} (n={len(x)})")
    yt = [(r[1], r[3] + fee(r[3]), r[4]) for r in rs if 0.02 <= r[3] <= 0.98]
    nt = [(r[1], 1 - r[2] + fee(1 - r[2]), 1 - r[4]) for r in rs if 0.02 <= 1 - r[2] <= 0.98]
    ym = [(r[1], r[2], r[4]) for r in rs if 0.02 <= r[2] <= 0.98]
    nm = [(r[1], 1 - r[3], 1 - r[4]) for r in rs if 0.02 <= 1 - r[3] <= 0.98]
    OUT.append(f'  YES taker {fmt(roi_ci(yt, 400))}\n  NO taker  {fmt(roi_ci(nt, 400))}\n'
               f'  YES bid, assumed filled {fmt(roi_ci(ym, 400))}\n  NO bid, assumed filled  {fmt(roi_ci(nm, 400))}')
print('\n'.join(OUT)); open('results_rain.txt', 'w').write('\n'.join(OUT) + '\n')
