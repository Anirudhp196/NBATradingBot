"""Kalshi hourly BTC above/below (KXBTCD): settled markets that traded, and 1-minute candles over their last 35 minutes.
Usage: dl_hourly.py MIN_CLOSE_ISO [MIN_VOLUME]   -> data/KXBTCD_settled.json, data/KXBTCD_candles.json
Only strikes with at least MIN_VOLUME contracts traded (default 2000) are kept; the far tails never trade."""
import json, sys, os, urllib.parse, datetime as dt, collections
from cget import get, KALSHI

min_close = sys.argv[1]; minvol = float(sys.argv[2]) if len(sys.argv) > 2 else 2000
ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
q = f'{KALSHI}/markets?series_ticker=KXBTCD&status=settled&limit=1000&min_close_ts={ts(min_close + "T00:00:00Z")}'
ms = []; cur = ''
for i in range(300):
    d = get(q + (f'&cursor={cur}' if cur else ''), cache=False, gap=0.9)
    for m in d.get('markets', []):
        if m.get('result') in ('yes', 'no') and float(m.get('volume_fp') or 0) >= minvol:
            ms.append({k: m.get(k) for k in ('ticker', 'event_ticker', 'open_time', 'close_time', 'floor_strike', 'strike_type',
                                             'result', 'volume_fp', 'expiration_value')})
    cur = d.get('cursor')
    if not cur or not d.get('markets'):
        break
json.dump(ms, open('data/KXBTCD_settled.json', 'w'))
print('settled markets kept', len(ms), 'events', len({m['event_ticker'] for m in ms}), flush=True)
outp = 'data/KXBTCD_candles.json'
out = json.load(open(outp)) if os.path.exists(outp) else {}
f = lambda x: None if x is None else float(x)
byclose = collections.defaultdict(list)
for m in ms:
    if m['ticker'] not in out:
        byclose[ts(m['close_time'])].append(m['ticker'])
calls = 0
for T, tks in sorted(byclose.items()):
    for i in range(0, len(tks), 100):
        grp = tks[i:i + 100]
        n = len(grp)
        span = min(35, 9500 // n)
        url = f"{KALSHI}/markets/candlesticks?market_tickers={urllib.parse.quote(','.join(grp))}&start_ts={T - 60 * span}&end_ts={T}&period_interval=1"
        try:
            d = get(url, cache=False, gap=0.9); calls += 1
        except Exception as e:
            print('fail', grp[0], e); continue
        for mk in d.get('markets', []):
            out[mk['market_ticker']] = [[c['end_period_ts'], f(c['yes_bid'].get('close_dollars')), f(c['yes_ask'].get('close_dollars')),
                                         f(c['price'].get('close_dollars')), f(c.get('volume_fp')), f(c['price'].get('low_dollars')),
                                         f(c['price'].get('high_dollars'))] for c in mk['candlesticks']]
    if calls % 50 == 0:
        json.dump(out, open(outp, 'w'))
json.dump(out, open(outp, 'w'))
print('candles for', len(out), 'markets, calls', calls)
