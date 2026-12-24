"""Step 2a: settled daily-high markets for several cities, compact fields only -> settled.json"""
import json, sys, datetime as dt
sys.path.insert(0, '.')
from wget_ import kalshi

CITIES = {  # series: (station code in rules, IANA tz, lat, lon of the CLI station)
    'KXHIGHNY':   ('NYC', 'America/New_York',    40.7789, -73.9692),   # Central Park
    'KXHIGHCHI':  ('MDW', 'America/Chicago',     41.7861, -87.7522),   # Midway
    'KXHIGHMIA':  ('MIA', 'America/New_York',    25.7881, -80.3169),
    'KXHIGHAUS':  ('AUS', 'America/Chicago',     30.1831, -97.6799),   # Bergstrom
    'KXHIGHLAX':  ('LAX', 'America/Los_Angeles', 33.9381, -118.3889),
    'KXHIGHDEN':  ('DEN', 'America/Denver',      39.8466, -104.6562),
    'KXHIGHPHIL': ('PHL', 'America/New_York',    39.8733, -75.2267),
    'KXHIGHTHOU': ('HOU', 'America/Chicago',     29.6375, -95.2825),   # Hobby
    'KXHIGHTDAL': ('DFW', 'America/Chicago',     32.8975, -97.0219),
}
START = int(dt.datetime(2026, 9, 1, tzinfo=dt.timezone.utc).timestamp())
KEEP = ['ticker', 'event_ticker', 'strike_type', 'floor_strike', 'cap_strike', 'result', 'open_time',
        'close_time', 'volume_fp', 'expiration_value', 'settlement_ts', 'yes_sub_title']

if __name__ == '__main__':
    out = {}
    for s in CITIES:
        ms, cur = [], ''
        while True:
            d = kalshi(f'/markets?series_ticker={s}&status=settled&limit=1000&min_close_ts={START}'
                       + (f'&cursor={cur}' if cur else ''))
            ms += d.get('markets', [])
            cur = d.get('cursor')
            if not cur or not d.get('markets'):
                break
        out[s] = [{k: m.get(k) for k in KEEP} for m in ms]
        evs = sorted(set(m['event_ticker'] for m in ms))
        print(s, len(ms), 'markets', len(evs), 'events', evs[:1], evs[-1:])
    json.dump(out, open('settled.json', 'w'))
