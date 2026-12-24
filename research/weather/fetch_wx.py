"""Step 3a: free weather data from the Iowa Environmental Mesonet (IEM), cached in cache/.
 - NBM text bulletin NBS (runs 00/06/12/18Z as issued; TXN = daytime max, XND = its standard deviation)
 - NWS Daily Climate Report (CLI) values as parsed by IEM
 - ASOS METARs (routine + specials) with raw text, for the late-day analysis"""
import csv, io, json, sys
sys.path.insert(0, '.')
from wget_ import get
from download import CITIES

IEM = 'https://mesonet.agron.iastate.edu'


def nbs(st, sts='2026-08-28T00:00Z', ets='2026-12-24T00:00Z'):
    t = get(f'{IEM}/cgi-bin/request/mos.py?station=K{st}&model=NBS&sts={sts}&ets={ets}&format=csv', raw=True)
    return list(csv.DictReader(io.StringIO(t)))


def cli(st):
    return get(f'{IEM}/json/cli.py?station=K{st}&year=2026')


def asos(st):
    u = (f'{IEM}/cgi-bin/request/asos.py?station={st}&data=tmpf&data=metar&year1=2026&month1=8&day1=31'
         f'&year2=2026&month2=12&day2=24&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M&trace=T&direct=no'
         f'&report_type=3&report_type=4')
    t = get(u, raw=True)
    return list(csv.DictReader(io.StringIO(t)))


if __name__ == '__main__':
    for s, (st, tz, lat, lon) in CITIES.items():
        a = nbs(st); c = cli(st); o = asos(st)
        print(s, st, 'nbs rows', len(a), 'cli days', len(c.get('results', [])), 'metars', len(o))
