"""Wayback Machine reads for Rotten Tomatoes pages: CDX listings (JSON, through common.get) and archived pages (HTML,
paced through common._pace on the same shared lock, >= 1 s apart). Only the score fields are kept on disk
(wb_cache/), not the pages. Reads only."""
import gzip
import hashlib
import html as H
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "research/sweep")
import common as K

HOST = "web.archive.org"
K.GAP[HOST] = 1.0
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "wb_cache")


def cdx(url, frm=None, to=None, prefix=False, collapse=None, fl="timestamp,original,statuscode", ttl=None, limit=None):
    q = f"https://{HOST}/cdx/search/cdx?url={url}&output=json&fl={fl}"
    if prefix:
        q += "&matchType=prefix"
    if frm:
        q += f"&from={frm}"
    if to:
        q += f"&to={to}"
    if collapse:
        q += f"&collapse={collapse}"
    if limit:
        q += f"&limit={limit}"
    d = K.get(q, ttl=ttl)
    if not d:
        return []
    head = d[0]
    return [dict(zip(head, r)) for r in d[1:]]


def _fetch(url, tries=5):
    err = None
    for i in range(tries):
        K._pace(HOST)
        req = urllib.request.Request(url, headers={"User-Agent": K.UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=60, context=K._CTX) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            err = e
            if e.code == 429 or e.code >= 500:
                K._pace(HOST, cooldown=5 * 2 ** i)
                continue
            if e.code == 404:
                return None
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            err = e
            time.sleep(3 * 2 ** i)
    raise RuntimeError(f"gave up on {url}: {err}")


def _obj(text, key):
    """The JSON object that follows "key":{ in text (balanced braces), parsed, or None."""
    i = text.find(f'"{key}":{{')
    if i < 0:
        return None
    j = text.index("{", i)
    depth = 0
    for k in range(j, min(len(text), j + 5000)):
        c = text[k]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[j:k + 1])
                except ValueError:
                    return None
    return None


def parse(text):
    """Tomatometer fields from one archived page: score, liked / not liked, review count, film name and date."""
    out = {}
    cs = _obj(text, "criticsScore")
    if cs:
        out["score"] = cs.get("score") or (cs.get("scorePercent") or "").rstrip("%") or None   # "score" dropped ~Nov 2026
        out["liked"] = cs.get("likedCount")
        out["not_liked"] = cs.get("notLikedCount")
        out["reviews"] = cs.get("reviewCount")
        out["certified"] = cs.get("certified")
    m = re.search(r'"aggregateRating":\{[^}]*"name":"Tomatometer"[^}]*\}', text)
    if m:
        try:
            ar = json.loads(m.group(0)[len('"aggregateRating":'):])
            out["ld_score"] = ar.get("ratingValue")
            out["ld_reviews"] = ar.get("reviewCount")
        except ValueError:
            pass
    if out.get("liked") is None:    # 2024 page format
        ta = _obj(text, "tomatometerScoreAll")
        if ta:
            out["liked"], out["not_liked"] = ta.get("likedCount"), ta.get("notLikedCount")
            out["reviews"] = ta.get("reviewCount") or out.get("reviews")
            if out.get("score") in (None, "") and ta.get("value") is not None:
                out["score"] = str(ta.get("value"))
    if "score" not in out:          # older page formats
        m = re.search(r'tomatometerscore="(\d*)"', text)
        if m:
            out["score"] = m.group(1) or None
        m = re.search(r'"tomatometerAllCritics":\{[^}]*\}', text)
        if m:
            out["old_all"] = m.group(0)[:400]
    m = re.search(r'<script type="application/ld\+json">\s*(\{.*?\})\s*</script>', text, re.S)
    if m:
        try:
            ld = json.loads(m.group(1))
            out["name"] = H.unescape(ld.get("name") or "")
            out["date_created"] = ld.get("dateCreated")
        except ValueError:
            pass
    if "name" not in out:
        m = re.search(r"<title>(.*?)</title>", text, re.S)
        if m:
            out["name"] = H.unescape(m.group(1).strip())[:200]
    m = re.search(r'"releaseDate[A-Za-z]*":"([^"]+)"', text)
    if m:
        out["release"] = m.group(1)[:60]
    m = re.search(r'"(?:theaterReleaseDate|releaseDateText)":"([^"]+)"', text)
    if m:
        out["release_text"] = m.group(1)[:60]
    return out


def snapshot(timestamp, original):
    """Parsed score fields of one capture (cached on disk; the page itself is not kept)."""
    key = hashlib.sha1(f"{timestamp} {original}".encode()).hexdigest()
    path = os.path.join(CACHE, key[:2], key + ".json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    text = _fetch(f"https://{HOST}/web/{timestamp}id_/{original}")
    rec = dict(ts=timestamp, url=original, ok=text is not None, size=len(text or ""))
    if text:
        rec.update(parse(text))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(rec, f)
    os.replace(path + ".tmp", path)
    return rec


def score_of(rec):
    """The Tomatometer of a parsed capture: the page's score, else the structured-data rating, else liked share."""
    for k in ("score", "ld_score"):
        v = rec.get(k)
        if v not in (None, ""):
            try:
                return int(float(str(v).rstrip("%")))
            except ValueError:
                pass
    a, b = rec.get("liked"), rec.get("not_liked")
    if a is not None and b is not None and a + b > 0:
        return int(round(100 * a / (a + b)))      # rounding rule unverified; used only when the page shows no score
    return None


def wb_ts(s):
    import datetime as dt
    return dt.datetime.strptime(s, "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc).timestamp()
