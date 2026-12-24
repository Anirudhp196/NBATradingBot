"""Step 2a': settled daily-high markets older than Kalshi's historical cutoff (/historical/markets) -> settled_hist.json"""
import json, sys, datetime as dt
sys.path.insert(0, '.')
from wget_ import kalshi
from download import CITIES, KEEP

live = json.load(open('settled.json'))
START = dt.date(2026, 9, 1)
out = {}
for s in CITIES:
    have = {m['ticker'] for m in live[s]}
    ms, cur = [], ''
    for _ in range(30):
        d = kalshi(f'/historical/markets?series_ticker={s}&limit=1000' + (f'&cursor={cur}' if cur else ''))
        batch = d.get('markets', [])
        ms += batch
        cur = d.get('cursor')
        if not cur or not batch:
            break
        if min(m['close_time'][:10] for m in batch) < '2026-08-25':
            break
    keep = [{k: m.get(k) for k in KEEP} for m in ms
            if m['ticker'] not in have and m.get('result') in ('yes', 'no') and m['close_time'][:10] >= str(START)]
    out[s] = keep
    days = sorted(set(m['close_time'][:10] for m in keep))
    print(s, len(keep), 'markets', days[:1], days[-1:], len(days))
json.dump(out, open('settled_hist.json', 'w'))
