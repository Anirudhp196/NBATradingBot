"""Shared tools for the Kalshi category sweep (owner's request 2026-12-25: measure every Kalshi category the way the NBA
props, tennis and weather were measured). Every helper process uses the same polite request pacing, disk cache and
scoring, so the categories can be compared.

- get(url): public GET with User-Agent research-client/1.0, certifi TLS, gzip. All processes on this machine share one
  pace per host through a lock file (Kalshi: one request every 0.15 s in total), and a 429 pauses every process.
  Responses are cached on disk forever unless ttl is given (settled markets do not change).
- kalshi(path, **params), settled(series, min_close_ts, max_close_ts) (recent + historical), candles(tickers, start_ts,
  end_ts, period) for recent markets (100 a call), hist_candles(ticker, ...) for older ones (one a call).
- quote_at(cands, t): the YES bid and ask of the last candle ending at or before t.
- legs(...) / table(...) / show(...): price bands, win rate against price, return after the fee, 90% ranges from
  resampling whole groups (events or days), and the first-half / second-half split.

Reads only. Never sends an order, never uses a key. Run scripts from the project folder: sys.path must reach research/sweep.
"""
import fcntl
import gzip
import hashlib
import json
import math
import os
import random
import ssl
import time
import urllib.parse
import urllib.request

import certifi

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
UA = "research-client/1.0"
GAP = {"api.elections.kalshi.com": 0.15}         # seconds between requests to a host, across all processes
DEFAULT_GAP = 0.5
_CTX = ssl.create_default_context(cafile=certifi.where())
BANDS = [(0.02, 0.10), (0.10, 0.20), (0.20, 0.30), (0.30, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 0.80),
         (0.80, 0.90), (0.90, 0.95), (0.95, 0.99)]


def _pace(host, cooldown=0.0):
    """Wait for this host's turn (shared by every process through a lock file); cooldown > 0 pauses everyone."""
    os.makedirs(CACHE, exist_ok=True)
    gap = GAP.get(host, DEFAULT_GAP)
    with open(os.path.join(CACHE, f".pace_{host}"), "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            parts = (f.read().split() + ["0", "0"])[:2]
            last, until = float(parts[0]), float(parts[1])
            now = time.time()
            if cooldown:
                until = max(until, now + cooldown)
            else:
                wait = max(last + gap - now, until - now, 0)
                if wait:
                    time.sleep(wait)
                last = time.time()
            f.seek(0)
            f.truncate()
            f.write(f"{last} {until}")
            f.flush()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def get(url, ttl=None, tries=6):
    """JSON from a public URL. ttl None = cache forever (settled data); ttl 0 = never cache."""
    key = hashlib.sha1(url.encode()).hexdigest()
    path = os.path.join(CACHE, key[:2], key + ".json.gz")
    if ttl != 0 and os.path.exists(path) and (ttl is None or time.time() - os.path.getmtime(path) < ttl):
        with gzip.open(path, "rt") as f:
            return json.load(f)
    host = urllib.parse.urlparse(url).hostname
    err = None
    for i in range(tries):
        _pace(host)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=40, context=_CTX) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            data = json.loads(raw)
            break
        except urllib.error.HTTPError as e:
            err = e
            if e.code == 429 or e.code >= 500:
                _pace(host, cooldown=2 * 2 ** i)          # everyone waits
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            err = e
            time.sleep(2 * 2 ** i)
    else:
        raise RuntimeError(f"gave up on {url}: {err}")
    if ttl != 0:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with gzip.open(path + ".tmp", "wt") as f:
            json.dump(data, f)
        os.replace(path + ".tmp", path)
    return data


def kalshi(path, ttl=None, **params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    return get(KALSHI + path + ("?" + q if q else ""), ttl=ttl)


def series_list():
    """Every Kalshi series with category, fee type and lifetime volume (research/sweep/series.json, 2026-12-25)."""
    with open(os.path.join(HERE, "series.json")) as f:
        return json.load(f)


def settled(series, min_close_ts=None, max_close_ts=None, ttl=None, hist=True):
    """All settled markets of a series (paged, cached per page). Kalshi's /markets keeps only recent settled markets
    (about 55 days on 2026-12-25); older ones are served by /historical/markets, merged in when hist is True (each
    market then carries "_hist": True, and its candles come from hist_candles, one market per call)."""
    out, seen = [], set()
    for path, extra in (("/markets", {"status": "settled", "min_close_ts": min_close_ts, "max_close_ts": max_close_ts}),
                        ("/historical/markets", {})):
        if path.startswith("/historical") and not hist:
            continue
        cur = None
        while True:
            d = kalshi(path, ttl=ttl, series_ticker=series, limit=1000, cursor=cur, **extra)
            for m in d.get("markets", []):
                if m["ticker"] in seen:
                    continue
                if path.startswith("/historical"):
                    c = ts(m["close_time"]) if m.get("close_time") else None
                    if c is None or (min_close_ts and c < min_close_ts) or (max_close_ts and c > max_close_ts):
                        continue
                    m["_hist"] = True
                seen.add(m["ticker"])
                out.append(m)
            cur = d.get("cursor")
            if not cur or not d.get("markets"):
                break
    return out


def hist_candles(ticker, start_ts, end_ts, period=60, ttl=None):
    """Candles of one market settled before the historical cutoff (fields close / volume, not close_dollars)."""
    d = kalshi(f"/historical/markets/{ticker}/candlesticks", ttl=ttl, start_ts=int(start_ts), end_ts=int(end_ts),
               period_interval=period)
    return d.get("candlesticks", [])


def candles(tickers, start_ts, end_ts, period=60, ttl=None):
    """{ticker: [candle, ...]} for up to 100 tickers sharing one time range (period in minutes: 1, 60 or 1440)."""
    out = {}
    tickers = list(tickers)
    for i in range(0, len(tickers), 100):
        d = kalshi("/markets/candlesticks", ttl=ttl, market_tickers=",".join(tickers[i:i + 100]),
                   start_ts=int(start_ts), end_ts=int(end_ts), period_interval=period)
        for m in d.get("markets", []):
            out[m["market_ticker"]] = m.get("candlesticks", [])
    return out


def _px(c, side):
    d = c.get(side) or {}
    v = d.get("close_dollars", d.get("close"))
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def quote_at(cands, t):
    """(bid, ask, candle end) of the last candle ending at or before t, or None."""
    cs = [c for c in cands or [] if c.get("end_period_ts", 0) <= t]
    if not cs:
        return None
    c = cs[-1]
    return _px(c, "yes_bid"), _px(c, "yes_ask"), c["end_period_ts"]


def ts(s):
    import datetime as dt
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def taker_fee(p, mult=1.0):
    """Kalshi quadratic taker fee per contract (rounded up per order on the exchange; per contract here)."""
    return 0.07 * mult * p * (1 - p)


def legs(bid, ask, yes, group, when=None, mult=1.0, maker_mult=0.0, max_spread=0.06, **extra):
    """The four ways to trade one quote: YES and NO taken at the ask, YES and NO resting at the bid (assumes every
    resting order fills: an upper bound, ignores who you trade with). yes = 1 if the market settled yes."""
    if bid is None or ask is None or not (0 < bid < ask < 1) or ask - bid > max_spread + 1e-9:
        return []
    base = dict(group=group, when=when, mid=(bid + ask) / 2, spread=round(ask - bid, 4), **extra)
    mk = lambda p: maker_mult and 0.0175 * maker_mult * p * (1 - p) / 0.25 * 0.25   # maker fee where a series charges one
    return [dict(base, side="YES taker", price=ask, cost=ask + taker_fee(ask, mult), win=yes),
            dict(base, side="NO taker", price=1 - bid, cost=1 - bid + taker_fee(1 - bid, mult), win=1 - yes),
            dict(base, side="YES maker", price=bid, cost=bid + (mk(bid) or 0), win=yes),
            dict(base, side="NO maker", price=1 - ask, cost=1 - ask + (mk(1 - ask) or 0), win=1 - yes)]


def _roi(rows):
    c = sum(r["cost"] for r in rows)
    return (sum(r["win"] for r in rows) - c) / c if c else None


def table(rows, side, bands=BANDS, boot=1000, seed=7):
    """Per price band for one side: n, groups, average price, win rate, return after the fee (per dollar), its 90%
    range from resampling whole groups, and the return in the first and second half of the sample by `when`."""
    rs = [r for r in rows if r["side"] == side]
    out = []
    rnd = random.Random(seed)
    for lo, hi in bands:
        b = [r for r in rs if lo <= r["price"] < hi]
        if not b:
            continue
        groups = {}
        for r in b:
            groups.setdefault(r["group"], []).append(r)
        keys = list(groups)
        sims = []
        for _ in range(boot):
            s = [r for k in rnd.choices(keys, k=len(keys)) for r in groups[k]]
            v = _roi(s)
            if v is not None:
                sims.append(v)
        sims.sort()
        lo90 = sims[int(0.05 * len(sims))] if sims else None
        hi90 = sims[int(0.95 * len(sims)) - 1] if sims else None
        ws = sorted(r["when"] for r in b if r.get("when") is not None)
        h1 = h2 = None
        if len(ws) >= 20:
            cut = ws[len(ws) // 2]
            h1 = _roi([r for r in b if r.get("when") is not None and r["when"] < cut])
            h2 = _roi([r for r in b if r.get("when") is not None and r["when"] >= cut])
        out.append(dict(side=side, band=f"{lo:.2f}-{hi:.2f}", n=len(b), groups=len(keys),
                        avg_price=round(sum(r["price"] for r in b) / len(b), 4),
                        win_rate=round(sum(r["win"] for r in b) / len(b), 4), roi=round(_roi(b), 4),
                        ci90=(round(lo90, 4), round(hi90, 4)) if sims else None,
                        half1=None if h1 is None else round(h1, 4), half2=None if h2 is None else round(h2, 4)))
    return out


def show(rows, title="", sides=("YES taker", "NO taker", "YES maker", "NO maker"), bands=BANDS):
    """Text tables for every side (the maker rows assume every resting order fills: an upper bound)."""
    lines = [title] if title else []
    for side in sides:
        t = table(rows, side, bands)
        if not t:
            continue
        lines.append(f"  {side}{'  (assumes every resting order fills: upper bound)' if 'maker' in side else '  (after the taker fee)'}")
        lines.append("    band        n  groups  avg px   won    return   90% range          1st half  2nd half")
        for r in t:
            ci = r["ci90"]
            f = lambda x: "    -  " if x is None else f"{100 * x:+6.1f}%"
            lines.append(f"    {r['band']}  {r['n']:6} {r['groups']:6}  {r['avg_price']:.3f}  {100 * r['win_rate']:5.1f}%  {f(r['roi'])}"
                         f"  [{f(ci[0]) if ci else ''}, {f(ci[1]) if ci else ''}]  {f(r['half1'])}  {f(r['half2'])}")
    return "\n".join(lines)
