"""Step 3e: a second free forecast, Open-Meteo Previous Runs API (value predicted ~24 h before each valid hour).
Climate-day max = max of hourly 2 m temperature over midnight-midnight local standard time.
-> om_max.json {series: {date: {model: max_F}}}"""
import json, sys, datetime as dt, collections
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from wget_ import get
from download import CITIES
from obs import std_offset

MODELS = ['ecmwf_ifs025', 'gfs_seamless', 'best_match']
out = {}
for s, (st, tzn, lat, lon) in CITIES.items():
    u = (f'https://previous-runs-api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}'
         f'&hourly=temperature_2m_previous_day1&start_date=2026-08-31&end_date=2026-12-23'
         f'&temperature_unit=fahrenheit&timezone=GMT&models={",".join(MODELS)}')
    d = get(u)
    h = d['hourly']
    tz = ZoneInfo(tzn)
    off = std_offset(tz, dt.date(2026, 12, 1))
    per = collections.defaultdict(lambda: collections.defaultdict(list))
    for i, t in enumerate(h['time']):
        lst = dt.datetime.fromisoformat(t) + off      # GMT -> local standard time
        for m in MODELS:
            k = f'temperature_2m_previous_day1_{m}'
            v = h.get(k, [None] * len(h['time']))[i]
            if v is not None:
                per[str(lst.date())][m].append(v)
    out[s] = {D: {m: max(v) for m, v in ms.items() if len(v) >= 22} for D, ms in per.items()}
    print(s, len(out[s]), list(h.keys())[:5])
json.dump(out, open('om_max.json', 'w'))
