"""Hourly candles from listing to close for every settled market in data/settled_{SERIES}.json.
Stores compact rows [end_ts, yes_bid_cents, yes_ask_cents, volume] -> data/candles_{SERIES}.json.
Raw responses are not cached (too large); the compact file is resumable."""
import sys, os, json, time, urllib.parse
import datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import get, KALSHI, DATA


def ts(s):
    return int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())


def cents(x):
    try:
        return int(round(float(x) * 100))
    except (TypeError, ValueError):
        return None


def main():
    for ser in sys.argv[1:]:
        ms = [m for m in json.load(open(os.path.join(DATA, f'settled_{ser}.json')))]
        path = os.path.join(DATA, f'candles_{ser}.json')
        out = json.load(open(path)) if os.path.exists(path) else {}
        todo = sorted((m for m in ms if m['ticker'] not in out), key=lambda m: ts(m['close_time']))
        calls = 0
        t0 = time.time()
        i = 0
        while i < len(todo):
            chunk = [todo[i]]
            # keep the shared window to <= 40 h so responses stay small
            while i + len(chunk) < len(todo) and len(chunk) < 100:
                nxt = todo[i + len(chunk)]
                lo = min(ts(m['open_time']) for m in chunk + [nxt])
                hi = max(ts(m['close_time']) for m in chunk + [nxt])
                if hi - lo > 40 * 3600 and len(chunk) >= 10:
                    break
                chunk.append(nxt)
            i += len(chunk)
            lo = min(ts(m['open_time']) for m in chunk) - 3600
            hi = max(ts(m['close_time']) for m in chunk) + 3600
            hi = min(hi, lo + 5000 * 3600)
            byt = {m['ticker']: m for m in chunk}
            url = (f"{KALSHI}/markets/candlesticks?market_tickers={urllib.parse.quote(','.join(byt))}"
                   f"&start_ts={lo}&end_ts={hi}&period_interval=60")
            try:
                d = get(url, ttl=0, gap=0.45)
                # ttl=0 still writes the cache file; remove it to keep the folder small
            except Exception as e:
                print('fail', e, flush=True)
                time.sleep(5)
                continue
            calls += 1
            for mk in d.get('markets', []):
                m = byt.get(mk['market_ticker'])
                if not m:
                    continue
                o, c = ts(m['open_time']) - 3600, ts(m['close_time']) + 3600
                rows = []
                for x in mk.get('candlesticks', []):
                    e = x['end_period_ts']
                    if o <= e <= c:
                        rows.append([e, cents(x['yes_bid'].get('close_dollars')), cents(x['yes_ask'].get('close_dollars')),
                                     int(float(x.get('volume_fp') or 0))])
                out[m['ticker']] = rows
            for t in byt:
                out.setdefault(t, [])
            if calls % 20 == 0:
                json.dump(out, open(path, 'w'))
                print(ser, calls, 'calls', len(out), 'markets', round(time.time() - t0), 's', flush=True)
        json.dump(out, open(path, 'w'))
        print(ser, 'done', len(out), 'markets', calls, 'calls', flush=True)
        # drop raw candle responses from the cache
        cdir = os.path.join(DATA, 'cache')
        for f in os.listdir(cdir):
            p = os.path.join(cdir, f)
            if os.path.getsize(p) > 200_000:
                os.remove(p)


if __name__ == '__main__':
    main()
