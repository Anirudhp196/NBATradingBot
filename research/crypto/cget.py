"""Polite public-data fetcher for the crypto research: certifi TLS, disk cache, pacing, 429 backoff."""
import gzip, hashlib, json, os, ssl, time, urllib.error, urllib.request
import certifi

CTX = ssl.create_default_context(cafile=certifi.where())
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
UA = "research-client/1.0"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
_last = {}


def _pace(host, gap):
    t = _last.get(host, 0)
    d = time.time() - t
    if d < gap:
        time.sleep(gap - d)
    _last[host] = time.time()


def get(url, cache=True, gap=0.4, tries=6, headers=None):
    path = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + ".json")
    if cache and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    host = url.split("/")[2]
    err = None
    for i in range(tries):
        _pace(host, gap)
        try:
            h = {"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"}
            if headers:
                h.update(headers)
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=40, context=CTX) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            data = json.loads(raw)
            if cache:
                os.makedirs(CACHE, exist_ok=True)
                with open(path, "w") as f:
                    json.dump(data, f)
            return data
        except urllib.error.HTTPError as e:
            err = e
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2.0 * (i + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = e
            time.sleep(2.0 * (i + 1))
    raise err
