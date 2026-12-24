"""Record ~1 Hz: Kalshi KXBTC15M order book (public REST), Polymarket US book (top 3 levels) for the same 15-minute window, Coinbase ticker.
Usage: live_cross.py SECONDS OUTFILE. Purpose: cross-venue gaps with sizes, their persistence in seconds, and
whether the Kalshi /orderbook endpoint is fresher than /markets."""
import json, sys, time, datetime as dt
from cget import get, KALSHI

dur = float(sys.argv[1]); out = open(sys.argv[2], 'a')
t_end = time.time() + dur
tk = None; close = 0; n = 0
while time.time() < t_end:
    now = time.time()
    try:
        if tk is None or now > close - 1:
            ms = sorted(get(KALSHI + '/markets?series_ticker=KXBTC15M&status=open&limit=5', cache=False, gap=0.45)['markets'], key=lambda m: m['close_time'])
            m = ms[0]; tk = m['ticker']; strike = m['floor_strike']
            close = dt.datetime.fromisoformat(m['close_time'].replace('Z', '+00:00')).timestamp()
            start = dt.datetime.fromtimestamp(close - 900, dt.timezone.utc)
            slug = f"cpc-btc-updown-15m-{start.strftime('%Y-%m-%d-%H%M').lower()}z"
        a = time.time(); ob = get(KALSHI + f'/markets/{tk}/orderbook?depth=5', cache=False, gap=0.45)['orderbook_fp']; b = time.time()
        pb = get(f'https://gateway.polymarket.us/v1/markets/{slug}/book', cache=False, gap=0.2)['marketData']; c = time.time()
        top = lambda side: [(float(x['px']['value']), float(x['qty'])) for x in (pb.get(side) or [])[:3]]
        cb = get('https://api.exchange.coinbase.com/products/BTC-USD/ticker', cache=False, gap=0.2); d = time.time()
        out.write(json.dumps(dict(tk=tk, slug=slug, strike=strike, close=close, t_k=(a + b) / 2, k_ob=ob, t_p=(b + c) / 2,
                                  p=dict(bids=top('bids'), offers=top('offers')),
                                  t_cb=(c + d) / 2, cb_mid=(float(cb['bid']) + float(cb['ask'])) / 2, cb_time=cb['time'])) + '\n')
        out.flush(); n += 1
    except Exception as e:
        out.write(json.dumps(dict(t=time.time(), err=str(e)[:200])) + '\n'); out.flush(); time.sleep(3)
    el = time.time() - now
    if el < 1.0:
        time.sleep(1.0 - el)
print('records', n)
