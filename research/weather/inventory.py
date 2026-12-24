"""Step 1: inventory of Kalshi daily temperature series (open markets, volume, spread, depth)."""
import json, sys, time
sys.path.insert(0, '.')
from wget_ import kalshi

ser = kalshi('/series?category=Climate%20and%20Weather', ttl=86400)['series']
daily = [x for x in ser if x.get('frequency') == 'daily']
rows = []
for x in sorted(daily, key=lambda x: x['ticker']):
    t = x['ticker']
    d = kalshi(f'/markets?series_ticker={t}&status=open&limit=1000', ttl=3600)
    ms = d.get('markets', [])
    if not ms:
        rows.append({'series': t, 'title': x['title'], 'open': 0})
        continue
    ev = {}
    for m in ms:
        ev.setdefault(m['event_ticker'], []).append(m)
    vol24 = sum(float(m.get('volume_24h_fp') or m.get('volume_24h') or 0) for m in ms)
    vol = sum(float(m.get('volume_fp') or m.get('volume') or 0) for m in ms)
    oi = sum(float(m.get('open_interest_fp') or m.get('open_interest') or 0) for m in ms)
    spreads = []
    depth = []
    for m in ms:
        b = float(m.get('yes_bid_dollars') or 0); a = float(m.get('yes_ask_dollars') or 0)
        if 0 < b and a < 1 and a > b:
            spreads.append(a - b)
            depth.append(min(float(m.get('yes_bid_size_fp') or 0), float(m.get('yes_ask_size_fp') or 0)))
    spreads.sort(); depth.sort()
    rows.append({'series': t, 'title': x['title'], 'open': len(ms), 'events': sorted(ev),
                 'vol24': vol24, 'vol': vol, 'oi': oi,
                 'med_spread': spreads[len(spreads)//2] if spreads else None,
                 'med_touch_depth': depth[len(depth)//2] if depth else None,
                 'n_quoted': len(spreads),
                 'sources': [z['name'] for z in x.get('settlement_sources', [])]})
json.dump(rows, open('inventory.json', 'w'), indent=1)
for r in sorted(rows, key=lambda r: -r.get('vol', 0)):
    if r['open']:
        print(f"{r['series']:14s} open={r['open']:3d} ev={len(r['events'])} vol={r['vol']:>10.0f} vol24={r['vol24']:>9.0f} oi={r['oi']:>9.0f} spr={r['med_spread']} depth={r['med_touch_depth']} | {r['title']}")
print('no open markets:', [r['series'] for r in rows if not r['open']])
