"""Kalshi public trade prints for one market (all pages). Usage: dl_trades.py TICKER [max_pages]
-> data/trades/{TICKER}.json [[created_ts_float, yes_price, count, taker_side], ...] sorted by time."""
import json, sys, os, datetime as dt
from cget import get, KALSHI

tk = sys.argv[1]; maxp = int(sys.argv[2]) if len(sys.argv) > 2 else 400
os.makedirs('data/trades', exist_ok=True)
rows = []; cur = ''
for i in range(maxp):
    d = get(f'{KALSHI}/markets/trades?ticker={tk}&limit=1000' + (f'&cursor={cur}' if cur else ''), cache=False, gap=0.6)
    for t in d.get('trades', []):
        ts = dt.datetime.fromisoformat(t['created_time'].replace('Z', '+00:00')).timestamp()
        rows.append([ts, float(t['yes_price_dollars']), float(t['count_fp']), t['taker_side']])
    cur = d.get('cursor')
    if not cur or not d.get('trades'):
        break
rows.sort()
json.dump(rows, open(f'data/trades/{tk}.json', 'w'))
print(tk, 'pages', i + 1, 'trades', len(rows), 'contracts', round(sum(r[2] for r in rows)), 'complete' if not cur else 'TRUNCATED')
