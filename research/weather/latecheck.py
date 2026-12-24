"""Step 3g: robustness of the afternoon signal seen in model.py: with the 5-minute running max at local hour h,
buy YES on the bracket holding it and NO on the bracket just above it (taker, at that hour's quote).
Split by hour, by half of the sample and by city.  Also: which stations publish 5-minute obs in real time
on api.weather.gov (the IEM 1-minute archive used here is NOT real time).  -> results_latecheck.txt"""
import json, sys, collections, datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from wget_ import get
from download import CITIES
from build import ev_date, bounds
from common import fee, roi_ci, fmt

settled = json.load(open('settled.json')); hist = json.load(open('settled_hist.json'))
C = json.load(open('candles.json'))
O5 = json.load(open('obs5_runmax.json')); O1 = json.load(open('obs_runmax.json'))
OUT = []
def P(*a):
    s = ' '.join(str(x) for x in a); print(s); OUT.append(s)

trades = collections.defaultdict(list)    # key -> (date, cost, payoff)
for s, (st, tzn, lat, lon) in CITIES.items():
    tz = ZoneInfo(tzn)
    for m in settled[s] + hist[s]:
        if m['result'] not in ('yes', 'no') or m['ticker'] not in C:
            continue
        D = ev_date(m['event_ticker']); lo, hi = bounds(m); y = 1 if m['result'] == 'yes' else 0
        for h in (14, 15, 16, 17, 18):
            for src, O in (('5min', O5), ('metar', O1)):
                rm = O.get(s, {}).get(str(D), {}).get('runmax', {}).get(str(h))
                if rm is None:
                    continue
                T = int(dt.datetime.combine(D, dt.time(h), tz).timestamp())
                q = [k for k in C[m['ticker']] if k[0] <= T]
                if not q or q[-1][1] is None or q[-1][2] is None:
                    continue
                b, a = q[-1][1], q[-1][2]
                half = 'Sep-Oct' if str(D) < '2026-11-01' else 'Nov-Dec'
                if lo < rm <= hi and 0.02 <= a <= 0.98:
                    for k in ((src, h, 'YES holds', 'all'), (src, h, 'YES holds', half), (src, 16, 'YES holds', s) if h == 16 else None):
                        if k:
                            trades[k].append((str(D), a + fee(a), y))
                if lo < rm + 1 <= hi and b > 0 and 0.02 <= 1 - b <= 0.98:
                    for k in ((src, h, 'NO next-up', 'all'), (src, h, 'NO next-up', half), (src, 16, 'NO next-up', s) if h == 16 else None):
                        if k:
                            trades[k].append((str(D), 1 - b + fee(1 - b), 1 - y))
for src in ('5min', 'metar'):
    P(f'\n== running max from {src} ==')
    for leg in ('YES holds', 'NO next-up'):
        for h in (14, 15, 16, 17, 18):
            P(f"  {leg:10s} {h}:00  all {fmt(roi_ci(trades[(src, h, leg, 'all')], 500))}"
              f" | Sep-Oct {fmt(roi_ci(trades[(src, h, leg, 'Sep-Oct')], 300))} | Nov-Dec {fmt(roi_ci(trades[(src, h, leg, 'Nov-Dec')], 300))}")
P('\n== 16:00, 5-min running max, by city ==')
for s in CITIES:
    P(f"  {s:11s} YES holds {fmt(roi_ci(trades[('5min', 16, 'YES holds', s)], 300))} | NO next-up {fmt(roi_ci(trades[('5min', 16, 'NO next-up', s)], 300))}")
P('\n== real-time cadence on api.weather.gov (last 30 obs, one call each, 2026-12-24) ==')
for s, (st, *_) in CITIES.items():
    o = get(f'https://api.weather.gov/stations/K{st}/observations?limit=30', ttl=0)
    t = [dt.datetime.fromisoformat(f['properties']['timestamp']) for f in o['features']]
    gaps = sorted((t[i] - t[i + 1]).seconds // 60 for i in range(len(t) - 1))
    P(f"  K{st}: median gap {gaps[len(gaps)//2]} min")
open('results_latecheck.txt', 'w').write('\n'.join(OUT) + '\n')
