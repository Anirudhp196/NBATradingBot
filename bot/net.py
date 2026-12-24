"""HTTP helper: verified TLS, retry with backoff, optional on-disk cache."""
import gzip, hashlib, json, os, ssl, time, urllib.error, urllib.request

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # system certificates
    _CTX = ssl.create_default_context()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
CACHE = os.path.join(DATA, "cache")
UA = "research-client/1.0"   # ESPN rejects user agents containing "bot"


def get_json(url, ttl=0, tries=4):
    """GET a JSON document. ttl > 0 caches the response on disk for that many seconds."""
    path = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + ".json")
    if ttl and os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path) as f:
            return json.load(f)
    data = json.loads(_fetch(url, "application/json", tries))
    if ttl:
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f)
    return data


def get_text(url, ttl=0, tries=4):
    """GET a text page (HTML), cached like get_json."""
    path = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + ".txt")
    if ttl and os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path, encoding="utf-8") as f:
            return f.read()
    text = _fetch(url, "text/html", tries).decode("utf-8", "replace")
    if ttl:
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    return text


def _fetch(url, accept, tries):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=30, context=_CTX) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            return raw
        except urllib.error.HTTPError as e:
            err = e
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(1.5 * (i + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            err = e
            time.sleep(1.5 * (i + 1))
    raise err
