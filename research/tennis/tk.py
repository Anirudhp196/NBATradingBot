"""Shared helpers for the tennis research: polite cached GETs (Kalshi, Polymarket US, others).
Cache lives in data/cache/ (JSON only). Never disables TLS verification."""
import json, os, ssl, time, gzip, hashlib, urllib.request, urllib.error
import certifi

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
CACHE = os.path.join(DATA, 'cache')
os.makedirs(CACHE, exist_ok=True)
CTX = ssl.create_default_context(cafile=certifi.where())
KALSHI = 'https://api.elections.kalshi.com/trade-api/v2'
PMUS = 'https://gateway.polymarket.us'
_last = {}


def get(url, ttl=3600, gap=0.4, headers=None, raw=False):
    """GET JSON with a disk cache (ttl seconds; None = forever), a per-host gap, and 429/5xx backoff."""
    key = hashlib.sha1(url.encode()).hexdigest()
    path = os.path.join(CACHE, key + ('.txt' if raw else '.json'))
    if os.path.exists(path) and (ttl is None or time.time() - os.path.getmtime(path) < ttl):
        with open(path) as f:
            return f.read() if raw else json.load(f)
    host = url.split('/')[2]
    wait = gap - (time.time() - _last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    h = {'User-Agent': 'research-client/1.0', 'Accept': 'application/json', 'Accept-Encoding': 'gzip'}
    h.update(headers or {})
    for attempt in range(6):
        try:
            _last[host] = time.time()
            r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40, context=CTX)
            body = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                body = gzip.decompress(body)
            txt = body.decode('utf-8', 'replace')
            data = txt if raw else json.loads(txt)
            with open(path, 'w') as f:
                f.write(txt)
            return data
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 5:
                time.sleep(2 + 3 * attempt)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(2 + 2 * attempt)
                continue
            raise


def kalshi_paged(path, key, params='', maxpages=50, ttl=3600):
    out, cur = [], ''
    for _ in range(maxpages):
        url = f"{KALSHI}{path}?{params}" + (f"&cursor={cur}" if cur else '')
        d = get(url, ttl=ttl)
        out += d.get(key, [])
        cur = d.get('cursor')
        if not cur:
            break
    return out


def fee(p, k=0.07):
    return k * p * (1 - p)
