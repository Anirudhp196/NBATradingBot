"""Coinbase Exchange public 1-minute candles. Usage: dl_spot.py PRODUCT START_ISO END_ISO
-> data/cb_{PRODUCT}_1m.json {"t": [...start ts...], "o":[], "h":[], "l":[], "c":[], "v":[]} (sorted, minutes with no trades are absent)."""
import json, sys, os, datetime as dt
from cget import get

prod, a, b = sys.argv[1], sys.argv[2], sys.argv[3]
p = lambda s: int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())
t0, t1 = p(a), p(b)
rows = {}
t = t0
while t < t1:
    e = min(t + 300 * 60, t1)
    iso = lambda x: dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    url = f'https://api.exchange.coinbase.com/products/{prod}/candles?granularity=60&start={iso(t)}&end={iso(e - 60)}'
    d = get(url, cache=(e < 1798070000), gap=0.25)   # cache only fully past windows
    for r in d:   # [time, low, high, open, close, volume]
        rows[int(r[0])] = r
    t = e
ks = sorted(rows)
out = dict(t=ks, o=[rows[k][3] for k in ks], h=[rows[k][2] for k in ks], l=[rows[k][1] for k in ks], c=[rows[k][4] for k in ks], v=[rows[k][5] for k in ks])
json.dump(out, open(f'data/cb_{prod}_1m.json', 'w'))
print(prod, len(ks), 'minutes of', (t1 - t0) // 60)
