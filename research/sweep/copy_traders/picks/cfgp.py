"""Settings for the picks backtest (owner's request 2026-12-28: copy the top 10-20 traders by monthly profit, or by
all-time profit, and only the best of their trades). Paper only: public Polymarket reads, no key, no order.

Periods: each start date T0 has its own leaders, chosen only from what was known before T0, and its own follow window
[T0, T1). All rules below were fixed on 2026-12-28 before any follow-window result was looked at.

Usage: imported by the other scripts in this folder; run them from the project folder with the python.org 3.11 interpreter.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))           # research/sweep/copy_traders (cfg, follow, usmatch, analyze)
from cfg import CLOB, DATA, GAMMA, PMUS, K, pages, ts   # noqa: E402,F401
K.GAP["data-api.polymarket.com"] = 0.15     # ~7 requests a second across this study's processes (a 429 pauses all)
K.GAP["gateway.polymarket.us"] = 0.15       # Polymarket US documents 25 REST requests a second per IP

import http.client  # noqa: E402
import time  # noqa: E402

_get = K.get


def _get_retry(url, ttl=None, tries=6):
    """common.get retries 429/5xx and network errors but not a reply cut short (http.client.IncompleteRead) or a
    truncated body; retry those here, in this study's processes only (common.py is shared with running recorders)."""
    err = None
    for i in range(5):
        try:
            return _get(url, ttl=ttl, tries=tries)
        except (http.client.HTTPException, ValueError) as e:
            err = e
            time.sleep(2 * 2 ** i)
    raise RuntimeError(f"gave up on {url}: {err}")


K.get = _get_retry

RAW = os.path.join(os.path.dirname(HERE), "data", "picks")   # git-ignored (research/sweep/*/data/)
os.makedirs(RAW, exist_ok=True)

# (label, T0, T1): monthly re-selection, follow windows that do not overlap; the last one ends 2026-12-22 so most of
# its markets have settled by the valuation time
PERIODS = [("2026-09", ts("2026-09-01T00:00:00"), ts("2026-09-29T00:00:00")),
           ("2026-10", ts("2026-10-01T00:00:00"), ts("2026-10-29T00:00:00")),
           ("2026-11", ts("2026-11-01T00:00:00"), ts("2026-11-29T00:00:00")),
           ("2026-12", ts("2026-12-01T00:00:00"), ts("2026-12-22T00:00:00"))]
SEL_DAYS = 30                       # selection window: the 30 days before T0
VALUE_AT = ts("2026-12-28T22:00:00")   # fixed "now": activity read to here, unresolved copies marked here
DELAYS = (60, 300)                  # copy this many seconds after the leader's fill (live follower's median lag: 226 s)
STAKE = 10.0
N_TOP = 20                          # top 20 (and its first 10)
MIN_POOL_USDC = 5000                # as rank.py: $5k+ of $200+ fills in the period's pool markets
MIN_FILLS, MIN_VOL = 10, 1000       # as select_leaders.py: 10+ fills and $1,000+ traded in the selection window

# "best trades" filters, fixed before looking (2026-12-28)
CONVICTION_Q = 0.75                 # a: the buy's USDC is at or above the leader's own 75th percentile of buys before T0
CONVICTION_MIN_BUYS = 20            #    (needs 20+ buys of $20+ before T0, else the filter passes nothing)
CONSENSUS_S = 24 * 3600             # b: a 2nd different wallet of the group bought the same outcome within 24 h
PRICE_BAND = (0.20, 0.85)           # d: leader's price 20-85 cents
MM_FILLS = 3000                     # e: market-maker-like = over 3,000 fills in the 30 days before T0, or
MM_BOTH = 0.20                      #    buying both outcomes of the same market in over 20% of the markets it bought
US_FEE = 0.0695                     # f: Polymarket US API taker rate

# pricing sample per leader and period (stratified so the filtered subsets keep enough copies; each copy carries
# weight = signals in its stratum / copies priced from it)
SAMPLE_A = 80                       # stratum A: signals passing conviction or (specialist and price band)
SAMPLE_B = 60                       # stratum B: the rest
SAMPLE_CONS = 250                   # consensus signals per group and period


def tag(t0):
    return next(p[0] for p in PERIODS if p[1] == t0)


def rpath(*p):
    return os.path.join(RAW, *p)


def hpath(*p):
    return os.path.join(HERE, *p)


def load(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p) as f:
        return json.load(f)


def save(p, obj):
    with open(p + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(p + ".tmp", p)
