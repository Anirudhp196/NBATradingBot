"""Hourly YES bid/ask candles for the markets in markets.json, saved compactly to candles.json.gz
({ticker: [[end_ts, bid, ask, volume], ...]}). Rotten Tomatoes: every market, its whole life (up to 60 days before
close), for the archive comparison. Other types: every recent market (batch calls) and a sample of older ones (one
call each), the last 8 days before close. Markets that never traded are skipped. Reads only, through common.py.

Run from the project folder: python3 research/sweep/entertainment/fetch_candles.py PHASE [max_hist_per_type]
PHASE: rt (the unified KXRT series), other (every other type), other2 (more older markets of the other types),
rtold (the older one-series-per-film RT markets).
"""
import collections
import gzip
import json
import os
import random
import sys

sys.path.insert(0, "research/sweep")
import common as K

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "candles.json.gz")              # Rotten Tomatoes phases
OUT_OTHER = os.path.join(HERE, "candles_other.json.gz")  # every other type
LOOK = 8 * 86400
LOOK_RT = 60 * 86400


def compact(cs):
    out = []
    for c in cs:
        b, a = K._px(c, "yes_bid"), K._px(c, "yes_ask")
        v = c.get("volume_fp", c.get("volume"))
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = 0.0
        out.append([c["end_period_ts"], b, a, v])
    return out


def main():
    phase = sys.argv[1]
    max_hist = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    with open(os.path.join(HERE, "markets.json")) as f:
        ms = [m for m in json.load(f) if m["volume"] > 0]
    sel = {"rt": lambda m: m["series"] == "KXRT",
           "rtold": lambda m: m["type"] == "Rotten Tomatoes" and m["series"] != "KXRT",
           "other": lambda m: m["type"] != "Rotten Tomatoes"}[phase]
    ms = [m for m in ms if sel(m)]
    have = {}
    if os.path.exists(OUT):
        with gzip.open(OUT, "rt") as f:
            have = json.load(f)
    rnd = random.Random(11)
    recent = collections.defaultdict(list)
    hist = []
    by_type_hist = collections.defaultdict(list)
    for m in ms:
        if m["ticker"] in have:
            continue
        if m["hist"]:
            by_type_hist[m["type"]].append(m)
        else:
            recent[m["event"]].append(m)
    # Rotten Tomatoes: strikes nearest each film's final score first (they carry the information; far strikes sit
    # at 1 or 99 cents), since old markets cost one call each
    ctr = {}
    for m in ms:
        if m["type"] == "Rotten Tomatoes" and m.get("strike") is not None:
            lo, hi = ctr.get(m["event"], (-1.0, 101.0))
            k = float(m["strike"])
            ctr[m["event"]] = (max(lo, k), hi) if m["result"] == "yes" else (lo, min(hi, k))
    for t, l in by_type_hist.items():
        if t == "Rotten Tomatoes":
            dist = lambda m: abs(float(m["strike"]) - sum(ctr[m["event"]]) / 2) if m.get("strike") is not None else 99
            hist += sorted(l, key=lambda m: (dist(m) > 12, dist(m) > 25, m["event"], dist(m)))
            continue
        evs = sorted({m["event"] for m in l})
        rnd.shuffle(evs)
        keep, n = set(), 0
        for e in evs:                       # whole events, until the cap
            k = sum(1 for m in l if m["event"] == e)
            if n + k > max_hist and n:
                break
            keep.add(e)
            n += k
        hist += [m for m in l if m["event"] in keep]
    print(len(recent), "recent events,", sum(len(v) for v in recent.values()), "markets;", len(hist), "historical markets")
    done = 0
    for e, l in recent.items():
        look = LOOK_RT if l[0]["type"] == "Rotten Tomatoes" else LOOK
        closes = [K.ts(m["close"]) for m in l]
        opens = [K.ts(m["open"]) for m in l if m.get("open")]
        a = max(min(closes) - look, min(opens) if opens else 0)
        b = max(closes)
        # the batch call refuses (400) when tickers x hours is large: keep each call under ~5,000 candles
        per = max(1, min(100, int(5000 // max(1, (b - a) / 3600))))
        tks = [m["ticker"] for m in l]
        d = {}
        try:
            for i in range(0, len(tks), per):
                d.update(K.candles(tks[i:i + per], a, b))
        except Exception as ex:
            print("fail", e, ex)
            continue
        for m in l:
            have[m["ticker"]] = compact(d.get(m["ticker"], []))
        done += 1
        if done % 50 == 0:
            print("recent", done, flush=True)
            _save(have)
    for i, m in enumerate(hist):
        look = LOOK_RT if m["type"] == "Rotten Tomatoes" else LOOK
        c = K.ts(m["close"])
        a = max(c - look, K.ts(m["open"]) if m.get("open") else 0)
        try:
            have[m["ticker"]] = compact(K.hist_candles(m["ticker"], a, c))
        except Exception as ex:
            print("fail", m["ticker"], ex)
        if i % 100 == 0:
            print("hist", i, "of", len(hist), flush=True)
            _save(have)
    _save(have)
    print(len(have), "markets with candles")


def other(max_recent=500, max_hist=30):
    """Every type but Rotten Tomatoes: a sample of whole events per type (up to max_recent recent markets, fetched
    in packed batch calls, and max_hist older markets, one call each), the last 8 days before close."""
    with open(os.path.join(HERE, "markets.json")) as f:
        ms = [m for m in json.load(f) if m["volume"] > 0 and m["type"] != "Rotten Tomatoes"]
    have = {}
    if os.path.exists(OUT_OTHER):
        with gzip.open(OUT_OTHER, "rt") as f:
            have = json.load(f)
    rnd = random.Random(11)
    pick_recent, pick_hist = [], []
    for typ in sorted({m["type"] for m in ms}):
        for hist, cap, dest in ((False, max_recent, pick_recent), (True, max_hist, pick_hist)):
            l = [m for m in ms if m["type"] == typ and m["hist"] == hist]
            evs = sorted({m["event"] for m in l})
            rnd.shuffle(evs)
            n = 0
            for e in evs:
                k = [m for m in l if m["event"] == e]
                if n + len(k) > cap and n:
                    break
                dest += k
                n += len(k)
    pick_recent = [m for m in pick_recent if m["ticker"] not in have]
    pick_hist = [m for m in pick_hist if m["ticker"] not in have]
    print(len(pick_recent), "recent markets,", len(pick_hist), "historical markets to fetch", flush=True)
    # pack recent markets with nearby close times into one call (<= 5,000 candles, <= 100 tickers)
    pick_recent.sort(key=lambda m: K.ts(m["close"]))
    calls, cur = [], []
    for m in pick_recent:
        c = K.ts(m["close"])
        if cur:
            a = min(K.ts(x["close"]) for x in cur) - LOOK
            hours = (c - a) / 3600
            if len(cur) + 1 > 100 or (len(cur) + 1) * hours > 5000 or c - K.ts(cur[0]["close"]) > 3 * 86400:
                calls.append(cur)
                cur = []
        cur.append(m)
    if cur:
        calls.append(cur)
    print(len(calls), "batch calls", flush=True)
    for i, l in enumerate(calls):
        a = min(K.ts(m["close"]) for m in l) - LOOK
        b = max(K.ts(m["close"]) for m in l)
        try:
            d = K.candles([m["ticker"] for m in l], a, b)
        except Exception as ex:
            print("fail", l[0]["event"], len(l), ex)
            continue
        for m in l:
            have[m["ticker"]] = compact(d.get(m["ticker"], []))
        if i % 25 == 0:
            print("batch", i, "of", len(calls), flush=True)
            _save(have, OUT_OTHER)
    _save(have, OUT_OTHER)
    for i, m in enumerate(pick_hist):
        c = K.ts(m["close"])
        a = max(c - LOOK, K.ts(m["open"]) if m.get("open") else 0)
        try:
            have[m["ticker"]] = compact(K.hist_candles(m["ticker"], a, c))
        except Exception as ex:
            print("fail", m["ticker"], ex)
        if i % 50 == 0:
            print("hist", i, "of", len(pick_hist), flush=True)
            _save(have, OUT_OTHER)
    _save(have, OUT_OTHER)


def other2(per_type=80, min_vol=5000):
    """A second, larger sample of older markets for every type but Rotten Tomatoes: markets that traded at least
    min_vol contracts (the rest rarely had a two-sided quote), whole events, up to per_type markets a type."""
    with open(os.path.join(HERE, "markets.json")) as f:
        ms = [m for m in json.load(f) if m["hist"] and m["volume"] >= min_vol and m["type"] != "Rotten Tomatoes"]
    have = {}
    if os.path.exists(OUT_OTHER):
        with gzip.open(OUT_OTHER, "rt") as f:
            have = json.load(f)
    rnd = random.Random(23)
    pick = []
    for typ in sorted({m["type"] for m in ms}):
        l = [m for m in ms if m["type"] == typ and m["ticker"] not in have]
        evs = sorted({m["event"] for m in l})
        rnd.shuffle(evs)
        n = 0
        for e in evs:
            k = [m for m in l if m["event"] == e]
            if n + len(k) > per_type and n:
                continue                    # skip events too big for what is left, try smaller ones
            pick += k
            n += len(k)
            if n >= per_type:
                break
    print(len(pick), "older markets to fetch", flush=True)
    for i, m in enumerate(pick):
        c = K.ts(m["close"])
        a = max(c - LOOK, K.ts(m["open"]) if m.get("open") else 0)
        try:
            have[m["ticker"]] = compact(K.hist_candles(m["ticker"], a, c))
        except Exception as ex:
            print("fail", m["ticker"], ex)
        if i % 50 == 0:
            print("hist", i, "of", len(pick), flush=True)
            _save(have, OUT_OTHER)
    _save(have, OUT_OTHER)


def _save(have, out=OUT):
    with gzip.open(out + ".tmp", "wt") as f:
        json.dump(have, f)
    os.replace(out + ".tmp", out)


def load_all():
    """Every candle file, merged."""
    out = {}
    for p in (OUT, OUT_OTHER):
        if os.path.exists(p):
            with gzip.open(p, "rt") as f:
                out.update(json.load(f))
    return out


if __name__ == "__main__":
    if sys.argv[1] == "other":
        other(*(int(x) for x in sys.argv[2:]))
    elif sys.argv[1] == "other2":
        other2(*(int(x) for x in sys.argv[2:]))
    else:
        main()
