"""Step 3c: when is the daily high effectively known?  Running max from METARs (hourly + specials,
T-group tenths degC and 6-hour max groups 1sTTT) through the climate day (midnight-midnight local
STANDARD time, per the NWS CLI), compared with the final settled value.  -> obs_runmax.json"""
import json, re, sys, datetime as dt, collections
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from download import CITIES
from fetch_wx import asos, cli

UTC = dt.timezone.utc
CHECK = [10, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22]   # local wall-clock hours on day D
c2f = lambda c: c * 9 / 5 + 32


def std_offset(tz, D):
    # standard-time UTC offset for the zone (January offset)
    return dt.datetime(D.year, 1, 15, tzinfo=tz).utcoffset()


def parse(o):
    t = dt.datetime.strptime(o['valid'], '%Y-%m-%d %H:%M').replace(tzinfo=UTC)
    vals = []
    if o['tmpf'] not in ('M', ''):
        vals.append(('t', t, float(o['tmpf'])))
    m = re.search(r'\s1([01])(\d{3})\b', o['metar'].split('RMK')[-1]) if 'RMK' in o['metar'] else None
    if m:
        c = int(m.group(2)) / 10 * (-1 if m.group(1) == '1' else 1)
        vals.append(('6h', t, c2f(c)))
    return vals


def runmax_table():
    out = {}
    for s, (st, tzn, lat, lon) in CITIES.items():
        tz = ZoneInfo(tzn)
        obs = []
        for o in asos(st):
            obs += parse(o)
        obs.sort(key=lambda x: x[1])
        clid = {r['valid']: r.get('high') for r in cli(st)['results']}
        days = {}
        for D in sorted({(x[1] + std_offset(tz, x[1].date())).date() for x in obs}):
            off = std_offset(tz, D)
            start = dt.datetime.combine(D, dt.time(0), UTC) - off      # 00:00 LST in UTC
            end = start + dt.timedelta(days=1)
            # 6h groups at time t cover (t-6h, t]; keep only those whose window lies inside the climate day
            win = [x for x in obs if start < x[1] <= end and (x[0] == 't' or x[1] - dt.timedelta(hours=6) >= start - dt.timedelta(minutes=10))]
            if len(win) < 18:
                continue
            rm = {}
            for h in CHECK:
                T = dt.datetime.combine(D, dt.time(h), tz).astimezone(UTC)
                v = [x[2] for x in win if x[1] <= T]
                rm[h] = round(max(v)) if v else None
            v = [x[2] for x in win]
            vt = [x[2] for x in win if x[0] == 't']
            days[str(D)] = dict(runmax=rm, final_obs=round(max(v)), final_hourly=round(max(vt)) if vt else None,
                                cli=clid.get(str(D)))
        out[s] = days
    json.dump(out, open('obs_runmax.json', 'w'))
    return out


if __name__ == '__main__':
    out = runmax_table()
    settled = json.load(open('settled.json')); hist = json.load(open('settled_hist.json'))
    print('city      days  obs=CLI  hourly=CLI  Kalshi=CLI(n)')
    agg = collections.Counter()
    for s, days in out.items():
        kv = {}
        for m in settled[s] + hist[s]:
            try:
                kv[m['event_ticker']] = float(m['expiration_value'])
            except (TypeError, ValueError):
                pass   # a few markets carry the bracket label instead of the number
        from build import ev_date
        kd = {str(ev_date(e)): v for e, v in kv.items()}
        n = sum(1 for d in days.values() if isinstance(d['cli'], (int, float)))
        a = sum(1 for d in days.values() if isinstance(d['cli'], (int, float)) and d['final_obs'] == d['cli'])
        b = sum(1 for d in days.values() if isinstance(d['cli'], (int, float)) and d['final_hourly'] == d['cli'])
        kk = [(kd[D], d['cli']) for D, d in days.items() if D in kd and isinstance(d['cli'], (int, float))]
        k = sum(1 for x, y in kk if x == y)
        diffs = collections.Counter(x - y for x, y in kk if x != y)
        lag = collections.Counter(d['final_obs'] - d['cli'] for d in days.values() if isinstance(d['cli'], (int, float)))
        print(f"{s:11s} {n:4d}  {a/n:6.1%}  {b/n:8.1%}   {k}/{len(kk)} {dict(diffs)}  obs-CLI {dict(lag)}")
        agg['n'] += n; agg['a'] += a; agg['b'] += b; agg['k'] += k; agg['kn'] += len(kk)
    print('all', agg)
