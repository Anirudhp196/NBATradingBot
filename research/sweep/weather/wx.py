"""Shared helpers for the weather sweep (research/sweep/weather/). Reads only.

- text(url, ttl): like common.get but returns the body as text (IEM CSV, NWS text products). Same shared pacing
  (common._pace, one lock file per host across every helper process), cooldown on 429/5xx, disk cache in
  research/sweep/cache (ttl None = forever, 0 = never).
- STATIONS: series -> (ICAO, IANA zone) of the station named in the market rules (CLIxxx).
- f2c / c2f, whole-degC <-> whole-degF ranges, bracket bounds, event date.
"""
import datetime as dt
import gzip
import hashlib
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
K.GAP.update({"mesonet.agron.iastate.edu": 2.0, "api.weather.gov": 0.7, "aviationweather.gov": 1.0,
              "tgftp.nws.noaa.gov": 1.0, "madis-data.ncep.noaa.gov": 2.0})

# the nine cities the earlier work used (research/weather/download.py), station as in the rules
STATIONS = {
    "KXHIGHNY": ("KNYC", "America/New_York"), "KXHIGHCHI": ("KMDW", "America/Chicago"),
    "KXHIGHMIA": ("KMIA", "America/New_York"), "KXHIGHAUS": ("KAUS", "America/Chicago"),
    "KXHIGHLAX": ("KLAX", "America/Los_Angeles"), "KXHIGHDEN": ("KDEN", "America/Denver"),
    "KXHIGHPHIL": ("KPHL", "America/New_York"), "KXHIGHTHOU": ("KHOU", "America/Chicago"),
    "KXHIGHTDAL": ("KDFW", "America/Chicago"),
}
UTC = dt.timezone.utc
MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def text(url, ttl=None, tries=7):
    key = hashlib.sha1(url.encode()).hexdigest()
    path = os.path.join(K.CACHE, key[:2], key + ".txt.gz")
    if ttl != 0 and os.path.exists(path) and (ttl is None or time.time() - os.path.getmtime(path) < ttl):
        with gzip.open(path, "rt") as f:
            return f.read()
    host = urllib.parse.urlparse(url).hostname
    err = None
    for i in range(tries):
        K._pace(host)
        req = urllib.request.Request(url, headers={"User-Agent": K.UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=90, context=K._CTX) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            body = raw.decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            err = e
            if e.code == 429 or e.code >= 500:
                K._pace(host, cooldown=5 * 2 ** i)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            err = e
            time.sleep(3 * 2 ** i)
    else:
        raise RuntimeError(f"gave up on {url}: {err}")
    if ttl != 0:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with gzip.open(path + ".tmp", "wt") as f:
            f.write(body)
        os.replace(path + ".tmp", path)
    return body


c2f = lambda c: c * 9 / 5 + 32
f2c = lambda f: (f - 32) * 5 / 9


def asos_round(x):
    """ASOS rounds half away from zero (as METAR coding does)."""
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def whole_f_for_c(c):
    """Whole degF values whose degC conversion rounds to whole degC c (the 5-minute obs carry only that)."""
    return [f for f in range(math.floor(c2f(c - 0.6)), math.ceil(c2f(c + 0.6)) + 1) if asos_round(f2c(f)) == c]


def f_from_tenths(c10):
    """The whole degF a METAR T-group (tenths degC) was converted from."""
    return asos_round(c2f(c10))


def ev_date(event_ticker):
    s = event_ticker.split("-")[1]
    return dt.date(2000 + int(s[:2]), MON[s[2:5]], int(s[5:7]))


def bounds(m):
    """Bracket as an open-closed interval in degF: a whole-degree settle value v is inside when lo < v <= hi."""
    st, f, c = m["strike_type"], m.get("floor_strike"), m.get("cap_strike")
    if st == "less":
        return (-999.0, c - 0.5)
    if st == "greater":
        return (f + 0.5, 999.0)
    return (f - 0.5, c + 0.5)


def std_offset(tz, D):
    """UTC offset of local standard time (the NWS climate day runs midnight to midnight standard time)."""
    return dt.datetime(D.year, 1, 15, tzinfo=tz).utcoffset()
