"""Step 3h: the afternoon signal with information a free real-time feed actually gives.
api.weather.gov 5-minute obs carry whole degC (checked 2026-12-24), hourly METARs carry tenths.
Simulated real-time running max at hour h = max(METAR running max from obs.py,
lowest whole degF consistent with each 5-minute whole-degC value), 5-minute values from the IEM 1-minute
archive converted to whole degC.  Same trade as latecheck.py.  -> results_latecheck_rt.txt"""
import csv, io, json, math, sys, collections, datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from wget_ import get
from download import CITIES
from build import ev_date, bounds
from obs import std_offset
from common import fee, roi_ci, fmt

UTC = dt.timezone.utc
settled = json.load(open('settled.json')); hist = json.load(open('settled_hist.json'))
C = json.load(open('candles.json')); O1 = json.load(open('obs_runmax.json'))
HOURS = (14, 15, 16, 17)
OUT = []
def P(*a):
    s = ' '.join(str(x) for x in a); print(s); OUT.append(s)

f_lo = lambda c: math.ceil((c - 0.5) * 9 / 5 + 32 - 1e-9)     # lowest whole F that reports as c
rt = {}
for s, (st, tzn, lat, lon) in CITIES.items():
    tz = ZoneInfo(tzn)
    t = get(f'https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?station={st}&vars=tmpf'
            f'&sts=2026-08-31T00:00Z&ets=2026-12-24T00:00Z&sample=5min&what=download&tz=UTC', raw=True)
    byday = collections.defaultdict(list)
    for r in csv.DictReader(io.StringIO(t)):
        if r['tmpf'] in ('M', ''):
            continue
        ts = dt.datetime.strptime(r['valid(UTC)'], '%Y-%m-%d %H:%M').replace(tzinfo=UTC)
        cdeg = round((float(r['tmpf']) - 32) * 5 / 9)
        byday[(ts + std_offset(tz, ts.date())).date()].append((ts, f_lo(cdeg)))
    for D, v in byday.items():
        if len(v) < 250:
            continue
        for h in HOURS:
            T = dt.datetime.combine(D, dt.time(h), tz).astimezone(UTC)
            x = [b for a, b in v if a <= T]
            m1 = O1.get(s, {}).get(str(D), {}).get('runmax', {}).get(str(h))
            if x and m1 is not None:
                rt[(s, str(D), h)] = max(max(x), m1)
tr = collections.defaultdict(list)
for s, (st, tzn, lat, lon) in CITIES.items():
    tz = ZoneInfo(tzn)
    for m in settled[s] + hist[s]:
        if m['result'] not in ('yes', 'no') or m['ticker'] not in C:
            continue
        D = ev_date(m['event_ticker']); lo, hi = bounds(m); y = 1 if m['result'] == 'yes' else 0
        for h in HOURS:
            rm = rt.get((s, str(D), h))
            if rm is None:
                continue
            T = int(dt.datetime.combine(D, dt.time(h), tz).timestamp())
            q = [k for k in C[m['ticker']] if k[0] <= T]
            if not q or q[-1][1] is None or q[-1][2] is None:
                continue
            b, a = q[-1][1], q[-1][2]
            half = 'Sep-Oct' if str(D) < '2026-11-01' else 'Nov-Dec'
            if lo < rm <= hi and 0.02 <= a <= 0.98:
                for k in ('all', half):
                    tr[(h, 'YES holds', k)].append((str(D), a + fee(a), y))
            if lo < rm + 1 <= hi and b > 0 and 0.02 <= 1 - b <= 0.98:
                for k in ('all', half):
                    tr[(h, 'NO next-up', k)].append((str(D), 1 - b + fee(1 - b), 1 - y))
P('Running max a free real-time feed allows (hourly METAR tenths + 5-min whole degC), taker at the quote')
for leg in ('YES holds', 'NO next-up'):
    for h in HOURS:
        P(f"  {leg:10s} {h}:00 all {fmt(roi_ci(tr[(h, leg, 'all')], 500))} | Sep-Oct {fmt(roi_ci(tr[(h, leg, 'Sep-Oct')], 300))}"
          f" | Nov-Dec {fmt(roi_ci(tr[(h, leg, 'Nov-Dec')], 300))}")
open('results_latecheck_rt.txt', 'w').write('\n'.join(OUT) + '\n')
