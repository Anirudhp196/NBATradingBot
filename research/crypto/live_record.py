"""Record ~1 Hz Kalshi KXBTC15M top-of-book (REST, unauthenticated) next to the Coinbase BTC-USD ticker.
Every 10 s also the Kalshi order book (depth 10). Usage: live_record.py SECONDS OUTFILE
Purpose: measure how fast the Kalshi quote follows spot as seen from a home connection."""
import json, sys, time
from cget import get, KALSHI

dur = float(sys.argv[1]); out = open(sys.argv[2], 'a')
t_end = time.time() + dur
ticker = None; tick_close = 0; last_ob = 0; n = 0
while time.time() < t_end:
    now = time.time()
    try:
        if ticker is None or now > tick_close - 1:
            d = get(KALSHI + '/markets?series_ticker=KXBTC15M&status=open&limit=5', cache=False, gap=0.45)
            ms = sorted(d['markets'], key=lambda m: m['close_time'])
            if ms:
                import datetime as dt
                ticker = ms[0]['ticker']; strike = ms[0]['floor_strike']
                tick_close = dt.datetime.fromisoformat(ms[0]['close_time'].replace('Z', '+00:00')).timestamp()
        t0 = time.time()
        cb = get('https://api.exchange.coinbase.com/products/BTC-USD/ticker', cache=False, gap=0.2)
        t1 = time.time()
        m = get(KALSHI + f'/markets/{ticker}', cache=False, gap=0.45)['market']
        t2 = time.time()
        rec = dict(t_cb=(t0 + t1) / 2, cb_bid=float(cb['bid']), cb_ask=float(cb['ask']), cb_px=float(cb['price']), cb_time=cb['time'],
                   t_k=(t1 + t2) / 2, ticker=ticker, strike=strike, close=tick_close,
                   kb=float(m['yes_bid_dollars']), ka=float(m['yes_ask_dollars']),
                   kbs=float(m['yes_bid_size_fp']), kas=float(m['yes_ask_size_fp']), klast=float(m['last_price_dollars'] or 0),
                   kvol=float(m['volume_fp'] or 0), rtt_k=t2 - t1)
        if t2 - last_ob > 10:
            ob = get(KALSHI + f'/markets/{ticker}/orderbook?depth=10', cache=False, gap=0.45)
            rec['ob'] = ob.get('orderbook_fp'); last_ob = time.time()
        out.write(json.dumps(rec) + '\n'); out.flush(); n += 1
    except Exception as e:
        out.write(json.dumps(dict(t=time.time(), err=str(e))) + '\n'); out.flush(); time.sleep(3)
    dt_ = time.time() - now
    if dt_ < 1.0:
        time.sleep(1.0 - dt_)
print('records', n)
