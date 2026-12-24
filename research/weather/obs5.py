"""Step 3f: same as obs.py but from ASOS 1-minute data sampled every 5 minutes (IEM archive, whole degF).
This is closer to what a fast trader sees in real time (5-minute obs feeds), though the archive itself
is not real time.  -> obs5_runmax.json"""
import csv, io, json, sys, datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from wget_ import get
from download import CITIES
from obs import std_offset, CHECK
from fetch_wx import cli

UTC = dt.timezone.utc
out = {}
for s, (st, tzn, lat, lon) in CITIES.items():
    t = get(f'https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?station={st}&vars=tmpf'
            f'&sts=2026-08-31T00:00Z&ets=2026-12-24T00:00Z&sample=5min&what=download&tz=UTC', raw=True)
    obs = []
    for r in csv.DictReader(io.StringIO(t)):
        if r['tmpf'] not in ('M', ''):
            obs.append((dt.datetime.strptime(r['valid(UTC)'], '%Y-%m-%d %H:%M').replace(tzinfo=UTC), float(r['tmpf'])))
    tz = ZoneInfo(tzn)
    clid = {r['valid']: r.get('high') for r in cli(st)['results']}
    days = {}
    byday = {}
    for o in obs:
        D = (o[0] + std_offset(tz, o[0].date())).date()
        byday.setdefault(D, []).append(o)
    for D, v in byday.items():
        if len(v) < 250:      # need most of the 288 five-minute samples
            continue
        rm = {}
        for h in CHECK:
            T = dt.datetime.combine(D, dt.time(h), tz).astimezone(UTC)
            x = [b for a, b in v if a <= T]
            rm[h] = round(max(x)) if x else None
        days[str(D)] = dict(runmax=rm, final_obs=round(max(b for a, b in v)), cli=clid.get(str(D)))
    out[s] = days
    n = [d for d in days.values() if isinstance(d['cli'], (int, float))]
    print(s, 'days', len(days), 'final 5-min max = CLI', sum(d['final_obs'] == d['cli'] for d in n), '/', len(n))
json.dump(out, open('obs5_runmax.json', 'w'))
