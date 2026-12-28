"""Hourly candles for the recent settled markets (data/{series}_markets.json from download.py) around each game's start.

Start time (see espn_starts.py): ESPN's scheduled start when the event was matched there and the game market closed a
plausible time after it (GAME_MIN..GAME_MAX minutes); otherwise the earlier of Kalshi's own time (occurrence_datetime
- 3 h, which matched ESPN for NFL/NBA/NHL but not for a third of college football games) and the game market's close
minus GAME_MAX. MLB tickers carry the scheduled ET start (e.g. 26OCT282000 = 20:00 ET), used first. Markets opened
less than an hour before the start (in-game listings) are skipped.

Saves data/quotes.json: {ticker: {"start": ts, "q": {hours_before: [bid, ask, candle_end]}, "vol": contracts traded
in the 24 h before the start}} for hours_before in OFFSETS. Candles cached on disk by common.py, so reruns are free.

Run from the project folder:  python3 research/sweep/sports_lines/pull_candles.py
"""
import json
import os
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402
from download import DATA, RECENT  # noqa: E402

OFFSETS = [0, 1, 3, 6, 12, 24]
# Kalshi answered about one candle call every 6 s on 2026-12-25 with ten helpers sharing the IP, so the big ladders
# are sampled by game: a game is kept when hash(event) % 100 < PCT (outcome-blind; the same games across a league's
# series). Tiers are pulled in order so a partial run still has the most useful markets.
PCT = {"KXNBASPREAD": 50, "KXNBATOTAL": 50, "KXNCAAFSPREAD": 40, "KXNCAAFTOTAL": 40, "KXNCAAMBSPREAD": 15,
       "KXNCAAMBTOTAL": 15, "KXNFLRECYDS": 40, "KXNFLRSHYDS": 50, "KXNFLREC": 40, "KXNBATEAMTOTAL": 25,
       "KXNCAAFTEAMTOTAL": 25, "KXNCAAF1HSPREAD": 25, "KXNCAAF1HTOTAL": 25, "KXNBA1HSPREAD": 25, "KXNBA1HTOTAL": 25,
       "KXNCAAMB1HSPREAD": 15, "KXNCAAMB1HTOTAL": 15, "KXNFLTEAMTOTAL": 50}
TIER = {"GAME": 0, "SPREAD": 1, "TOTAL": 1, "TD": 2, "FIRSTTD": 2, "RECYDS": 2, "RSHYDS": 2, "PASSYDS": 2, "REC": 2,
        "PASSTDS": 2}
SPAN = 6 * 3600          # starts grouped into one candle call when within 6 h of each other
H = 3600


GAME_MIN = {"NFL": 150, "NBA": 120, "NHL": 140, "NCAAF": 150, "NCAAMB": 95, "MLB": 120}   # close - start, minutes
GAME_MAX = {"NFL": 260, "NBA": 210, "NHL": 210, "NCAAF": 300, "NCAAMB": 200, "MLB": 330}
_STARTS = None
STATS = {}


def league(series):
    for lg in ("NCAAMB", "NCAAF", "NFL", "NBA", "NHL", "MLB"):
        if series.startswith("KX" + lg):
            return lg
    return None


def mlb_ticker_start(suffix):
    """26OCT282000MILTB -> 2026-10-28 20:00 US Eastern (DST to the first Sunday of November)."""
    import datetime as dt
    try:
        d = dt.datetime.strptime(suffix[:11], "%y%b%d%H%M")
    except ValueError:
        return None
    nov1 = dt.datetime(d.year, 11, 1)
    dst_end = nov1 + dt.timedelta(days=(6 - nov1.weekday()) % 7)
    dst_start = dt.datetime(d.year, 3, 8) + dt.timedelta(days=(6 - dt.datetime(d.year, 3, 8).weekday()) % 7)
    off = 4 if dst_start <= d < dst_end else 5
    return int(d.replace(tzinfo=dt.timezone.utc).timestamp()) + off * H


def start_of(m):
    """(start ts, how it was found) for a market."""
    global _STARTS
    if _STARTS is None:
        p = os.path.join(DATA, "starts.json")
        _STARTS = json.load(open(p)) if os.path.exists(p) else {}
    ts = [K.ts(m[k]) for k in ("occurrence_datetime", "expected_expiration_time") if m.get(k)]
    kal = int(min(ts)) - 3 * H if ts else None
    suffix = m["event_ticker"].split("-", 1)[1]
    lg = league(m["ticker"])
    e = _STARTS.get(suffix, {})
    close = e.get("close")
    if lg == "MLB":
        t = mlb_ticker_start(suffix)
        if t and (not close or GAME_MIN[lg] * 60 <= close - t <= GAME_MAX[lg] * 60):
            return t, "ticker"
    if e.get("espn") and close and GAME_MIN[lg] * 60 <= close - e["espn"] <= GAME_MAX[lg] * 60:
        return e["espn"], "espn"
    if close and kal:
        return min(kal, close - GAME_MAX[lg] * 60), "fallback"
    return kal, "kalshi only"


def settled_value(m):
    try:
        v = float(m.get("settlement_value_dollars"))
    except (TypeError, ValueError):
        v = None
    if m.get("result") == "yes":
        return 1.0 if v is None else v
    if m.get("result") == "no":
        return 0.0 if v is None else v
    return None


def keep(series, event_suffix):
    import hashlib
    return int(hashlib.sha1(event_suffix.encode()).hexdigest(), 16) % 100 < PCT.get(series, 100)


def tier(series):
    return TIER.get(series[2 + len(league(series)):], 3)


def markets():
    out = []
    for s in RECENT:
        p = os.path.join(DATA, f"{s}_markets.json")
        if not os.path.exists(p):
            continue
        for m in json.load(open(p)):
            st, how = start_of(m)
            if st is None or settled_value(m) is None or not m.get("open_time"):
                continue
            STATS[how] = STATS.get(how, 0) + 1
            if K.ts(m["open_time"]) > st - H or not keep(s, m["event_ticker"].split("-", 1)[1]):
                continue
            out.append((tier(s), st, m["ticker"]))
    return out


def main():
    ms = sorted(markets())
    path = os.path.join(DATA, "quotes.json")
    quotes = json.load(open(path)) if os.path.exists(path) else {}
    todo = [x for x in ms if x[2] not in quotes]
    print(f"{len(ms)} sampled markets opened 1 h+ before the start; {len(todo)} to pull; start from {STATS}", flush=True)
    chunks = []
    for t in sorted({x[0] for x in todo}):
        cur = []
        for _, st, tk in (x for x in todo if x[0] == t):
            if cur and (len(cur) == 100 or st - cur[0][0] > SPAN):
                chunks.append(cur)
                cur = []
            cur.append((st, tk))
        if cur:
            chunks.append(cur)
        print(f"  tier {t}: {sum(1 for x in todo if x[0] == t)} markets", flush=True)
    t0 = time.time()
    for i, ch in enumerate(chunks):
        lo, hi = ch[0][0] - 26 * H, ch[-1][0]
        cs = K.candles([tk for _, tk in ch], lo, hi, 60)
        for st, tk in ch:
            c = cs.get(tk, [])
            q = {}
            for h in OFFSETS:
                r = K.quote_at(c, st - h * H)
                if r and r[2] > st - h * H - 2 * H:      # a candle within 2 h of the time asked
                    q[h] = r
            vol = sum(float(x.get("volume_fp") or x.get("volume") or 0) for x in c
                      if st - 24 * H < x["end_period_ts"] <= st)
            quotes[tk] = {"start": st, "q": q, "vol": vol}
        if i % 20 == 0 or i == len(chunks) - 1:
            json.dump(quotes, open(path + ".tmp", "w"))
            os.replace(path + ".tmp", path)
            print(f"  {i + 1}/{len(chunks)} calls, {time.time() - t0:.0f} s", flush=True)
    json.dump(quotes, open(path + ".tmp", "w"))
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()
