"""1-minute Kalshi candles for every settled market in data/{SERIES}_settled.json.
The batch endpoint caps n_markets x minutes at 10,000, so consecutive markets are fetched in small groups.
Usage: dl_candles.py SERIES  -> data/{SERIES}_candles.json {ticker: [[end_ts, yes_bid_close, yes_ask_close, last_close, volume, yes_bid_low, yes_ask_high, price_low, price_high], ...]}"""
import json, sys, os, urllib.parse, datetime as dt
from cget import get, KALSHI

ser = sys.argv[1]
ms = [m for m in json.load(open(f'data/{ser}_settled.json')) if m['result'] in ('yes', 'no')]
ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
ms.sort(key=lambda m: m['open_time'])
outp = f'data/{ser}_candles.json'
out = json.load(open(outp)) if os.path.exists(outp) else {}
todo = [m for m in ms if m['ticker'] not in out]
f = lambda x: None if x is None else float(x)
i = 0; calls = 0
while i < len(todo):
    grp = []
    while i < len(todo):
        cand = grp + [todo[i]]
        lo = min(ts(m['open_time']) for m in cand); hi = max(ts(m['close_time']) for m in cand)
        if len(cand) * ((hi - lo) // 60 + 1) > 9500 or len(cand) > 100:
            break
        grp = cand; i += 1
    if not grp:  # single long market
        grp = [todo[i]]; i += 1
    lo = min(ts(m['open_time']) for m in grp); hi = max(ts(m['close_time']) for m in grp)
    url = f"{KALSHI}/markets/candlesticks?market_tickers={urllib.parse.quote(','.join(m['ticker'] for m in grp))}&start_ts={lo}&end_ts={hi}&period_interval=1"
    try:
        d = get(url, cache=False, gap=0.45); calls += 1
    except Exception as e:
        print('fail', grp[0]['ticker'], e); continue
    for mk in d.get('markets', []):
        rows = []
        for c in mk['candlesticks']:
            yb, ya, p = c['yes_bid'], c['yes_ask'], c['price']
            rows.append([c['end_period_ts'], f(yb.get('close_dollars')), f(ya.get('close_dollars')), f(p.get('close_dollars')),
                         f(c.get('volume_fp')), f(yb.get('low_dollars')), f(ya.get('high_dollars')), f(p.get('low_dollars')), f(p.get('high_dollars'))])
        out[mk['market_ticker']] = rows
    if calls % 20 == 0:
        json.dump(out, open(outp, 'w')); print(ser, 'calls', calls, 'markets', len(out), flush=True)
json.dump(out, open(outp, 'w'))
print(ser, 'done calls', calls, 'markets', len(out), 'of', len(ms))
