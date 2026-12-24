"""Step 2b: hourly candles for every settled daily-high market -> candles.json
Live window (batch endpoint, 100 tickers/call) for markets in settled.json;
markets settled before the historical cutoff via /historical/markets/{t}/candlesticks (one per call).
Stored per ticker: [end_ts, bid_close, ask_close, bid_low, ask_low, trade_low, trade_high, volume]."""
import json, os, sys, urllib.parse, datetime as dt, collections
sys.path.insert(0, '.')
from wget_ import kalshi

ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
f = lambda x: None if x is None else float(x)


def compact(cs):
    # live endpoint names fields close_dollars/volume_fp; the historical one close/volume
    g = lambda d, k: d.get(k + '_dollars', d.get(k))
    out = []
    for c in cs:
        out.append([c['end_period_ts'], f(g(c['yes_bid'], 'close')), f(g(c['yes_ask'], 'close')),
                    f(g(c['yes_bid'], 'low')), f(g(c['yes_ask'], 'low')),
                    f(g(c['price'], 'low')), f(g(c['price'], 'high')), f(c.get('volume_fp', c.get('volume')))])
    return out


def main(which):
    out = json.load(open('candles.json')) if os.path.exists('candles.json') else {}
    if which == 'live':
        d = json.load(open('settled.json'))
        byday = collections.defaultdict(list)
        for s, ms in d.items():
            for m in ms:
                if m['ticker'] not in out:
                    byday[m['event_ticker'].split('-')[1]].append(m)
        for day, ms in sorted(byday.items()):
            for i in range(0, len(ms), 100):
                ch = ms[i:i + 100]
                st = min(ts(m['open_time']) for m in ch) - 3600
                en = max(ts(m['close_time']) for m in ch) + 3600
                r = kalshi(f"/markets/candlesticks?market_tickers={urllib.parse.quote(','.join(m['ticker'] for m in ch))}"
                           f"&start_ts={st}&end_ts={en}&period_interval=60")
                for x in r.get('markets', []):
                    out[x['market_ticker']] = compact(x['candlesticks'])
            print(day, len(ms), flush=True)
    else:
        d = json.load(open('settled_hist.json'))
        n = 0
        for s, ms in d.items():
            for m in ms:
                if m['ticker'] in out:
                    continue
                st = ts(m['open_time']) - 3600; en = ts(m['close_time']) + 3600
                r = kalshi(f"/historical/markets/{m['ticker']}/candlesticks?start_ts={st}&end_ts={en}&period_interval=60")
                out[m['ticker']] = compact(r.get('candlesticks', []))
                n += 1
                if n % 200 == 0:
                    print(s, n, flush=True)
                    json.dump(out, open('candles.json', 'w'))
    json.dump(out, open('candles.json', 'w'))
    print('tickers with candles', len(out))


if __name__ == '__main__':
    main(sys.argv[1])
