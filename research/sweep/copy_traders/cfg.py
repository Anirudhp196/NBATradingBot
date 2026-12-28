"""Shared settings for the copy-traders paper study (owner's request 2026-12-25: "copy the top traders on Polymarket").

Reads only: public Polymarket endpoints (Data API v2, Gamma, CLOB public book) and Polymarket US public market data.
Never places an order, never uses a key. Run from the project folder with the python.org 3.11 interpreter.
"""
import datetime as dt
import json
import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))           # research/sweep
import common as K                                  # noqa: E402

DATA = "https://data-api.polymarket.com"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
PMUS = "https://gateway.polymarket.us"
for h in ("data-api.polymarket.com", "gamma-api.polymarket.com", "clob.polymarket.com", "gateway.polymarket.us"):
    K.GAP[h] = 0.3

def ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

# No look-ahead: leaders are chosen from what was known before T0, then followed from T0 to T1.
T0 = ts("2026-11-13T00:00:00")          # six weeks before the study date (2026-12-25)
SEL_START = T0 - 30 * 86400             # selection window: the 30 days before T0
T1 = ts("2026-12-18T00:00:00")          # follow window: five weeks; copies are held to settlement (valued 2026-12-25)
VALUE_AT = ts("2026-12-25T18:00:00")    # fixed "now" for valuation and fetch windows (keeps the cache stable)
DELAYS = (30, 300)                      # copy this many seconds after the leader's fill
STAKE = 10.0                            # flat $10 per copy


def path(*p):
    return os.path.join(HERE, *p)


def load(name, default=None):
    p = path(name)
    if not os.path.exists(p):
        return default
    with open(p) as f:
        return json.load(f)


def save(name, obj):
    p = path(name)
    with open(p + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(p + ".tmp", p)


def pages(url, ttl=None, max_pages=None):
    """Follow Data API v2 cursors; yields rows."""
    sep = "&" if "?" in url else "?"
    cur, n = None, 0
    while True:
        d = K.get(url + (f"{sep}cursor={urllib.parse.quote(cur)}" if cur else ""), ttl=ttl)
        for r in d.get("data") or []:
            yield r
        n += 1
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or (max_pages and n >= max_pages):
            return
