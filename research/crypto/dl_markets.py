"""Download settled Kalshi markets for a series (paginated), keep compact fields. Usage: dl_markets.py SERIES [min_close_iso]"""
import json, sys, os, datetime as dt
from cget import get, KALSHI

ser = sys.argv[1]
min_close = sys.argv[2] if len(sys.argv) > 2 else None
KEEP = ['ticker', 'event_ticker', 'open_time', 'close_time', 'expected_expiration_time', 'strike_type', 'floor_strike',
        'cap_strike', 'result', 'volume_fp', 'open_interest_fp', 'expiration_value', 'settlement_value_dollars',
        'last_price_dollars', 'yes_bid_dollars', 'yes_ask_dollars', 'price_level_structure']
out = []
cur = ''
q = f'{KALSHI}/markets?series_ticker={ser}&status=settled&limit=1000'
if min_close:
    q += '&min_close_ts=' + str(int(dt.datetime.fromisoformat(min_close).replace(tzinfo=dt.timezone.utc).timestamp()))
for i in range(200):
    d = get(q + (f'&cursor={cur}' if cur else ''), cache=False, gap=0.45)
    ms = d.get('markets', [])
    out += [{k: m.get(k) for k in KEEP} for m in ms]
    cur = d.get('cursor')
    if not cur or not ms:
        break
os.makedirs('data', exist_ok=True)
json.dump(out, open(f'data/{ser}_settled.json', 'w'))
cl = sorted(m['close_time'] for m in out)
print(ser, len(out), cl[0] if cl else None, cl[-1] if cl else None)
