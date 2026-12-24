"""Polite cached GET helper for the weather research (Kalshi, Open-Meteo, NWS, IEM).

Cache key = sha1(url). Kalshi calls are spaced >= 0.45 s and back off on 429/5xx.
"""
import gzip, hashlib, http.client, json, os, ssl, time, urllib.error, urllib.request
import certifi

CTX = ssl.create_default_context(cafile=certifi.where())
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, 'cache')
os.makedirs(CACHE, exist_ok=True)
KBASE = 'https://api.elections.kalshi.com/trade-api/v2'
_last = {}
GAP = {'api.elections.kalshi.com': 0.45, 'api.open-meteo.com': 0.3,
       'historical-forecast-api.open-meteo.com': 0.3, 'previous-runs-api.open-meteo.com': 0.3,
       'archive-api.open-meteo.com': 0.3, 'ensemble-api.open-meteo.com': 0.3,
       'mesonet.agron.iastate.edu': 0.5, 'api.weather.gov': 0.5}


def _host(url):
    return url.split('/')[2]


def get(url, ttl=None, raw=False, gz_name=False):
    """ttl=None: cache forever. ttl=0: no cache."""
    key = hashlib.sha1(url.encode()).hexdigest()
    path = os.path.join(CACHE, key + '.json.gz')
    if ttl != 0 and os.path.exists(path):
        if ttl is None or time.time() - os.path.getmtime(path) < ttl:
            with gzip.open(path, 'rb') as f:
                b = f.read()
            return b.decode() if raw else json.loads(b)
    h = _host(url)
    for attempt in range(8):
        gap = GAP.get(h, 0.5)
        wait = _last.get(h, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[h] = time.time()
        req = urllib.request.Request(url, headers={'User-Agent': 'research-client/1.0',
                                                   'Accept': 'application/json, */*',
                                                   'Accept-Encoding': 'gzip'})
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                b = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    b = gzip.decompress(b)
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(60, 2 * 2 ** attempt))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException, ConnectionError):
            time.sleep(min(60, 2 * 2 ** attempt))
            continue
    else:
        raise RuntimeError('gave up: ' + url)
    if ttl != 0:
        with gzip.open(path, 'wb') as f:
            f.write(b)
    return b.decode() if raw else json.loads(b)


def kalshi(path, ttl=None):
    return get(KBASE + path, ttl=ttl)
