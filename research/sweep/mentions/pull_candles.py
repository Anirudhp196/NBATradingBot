"""1-minute candles around each sampled mention event (reads only, through research/sweep/common.py).

Run from the project folder:  python3 research/sweep/mentions/pull_candles.py
Needs markets.json.gz, events.json.gz (pull_markets.py) and milestones.json.gz (pull_milestones.py).
Output: research/sweep/mentions/candles.jsonl (one market a line; rerunnable, skips markets already saved; every
response is also cached on disk by common.get, so a rerun costs no requests).

Sample: every recent market of an event with a scheduled start (batch candles, cheap), plus, for markets settled before
Kalshi's historical cutoff (one request each), up to EVENTS[group] random events per group and up to PER_EVENT random
markets in each. Window: 25 h before the scheduled start to 5 h after it (1-minute candles; at most ~5,000 a call),
cut to the market's open and close. Long-window series (trump_window: "this week / this month") get hourly candles
over the market's whole life instead.
"""
import gzip
import hashlib
import json
import os
import random
import re
import sys
import urllib.error

sys.path.insert(0, "research/sweep")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as K
from groups import group

HERE = os.path.join("research", "sweep", "mentions")
OUT = os.path.join(HERE, "candles.jsonl")
EVENTS = {"trump_live": 140, "sports": 100, "politicians": 70, "tv_news": 50, "briefings": 40, "entertainment": 40,
          "earnings": 60, "trump_window": 20}
PER_EVENT = 3          # the first 224 historical markets fetched used 4 an event (random.sample keeps the same first picks)
BEFORE, AFTER = 25 * 3600, 5 * 3600
SEED = 11


def load(name):
    with gzip.open(os.path.join(HERE, name), "rt") as f:
        return json.load(f)


def compact(cs):
    out = []
    for c in cs:
        out.append([c["end_period_ts"], K._px(c, "yes_bid"), K._px(c, "yes_ask"),
                    float(c.get("volume_fp") or c.get("volume") or 0),
                    _price(c), float(c.get("open_interest_fp") or c.get("open_interest") or 0)])
    return out


def _price(c):
    p = c.get("price") or {}
    v = p.get("close_dollars", p.get("close"))
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def window(m, S, hourly):
    if hourly:
        return m["open"] - 3600, m["close"] + 3600, 60
    a, b = max(m["open"] - 60, S - BEFORE), min(m["close"] + 60, S + AFTER)
    if b - a > 4990 * 60:
        a = b - 4990 * 60
    return a, b, 1


def main():
    M, E, ML = load("markets.json.gz"), load("events.json.gz"), load("milestones.json.gz")
    done = set()
    if os.path.exists(OUT):
        with open(OUT) as f:
            done = {json.loads(l)["ticker"] for l in f if l.strip()}
    by = {}
    for m in M:
        if re.search(r"does not qualify|not qualify", m["word"] or "", re.I):
            continue
        by.setdefault(m["event"], []).append(m)
    pick = []          # (event, [markets], hist)
    per_group = {}
    # deterministic order by a hash of the ticker, so adding series later does not change which events were chosen
    evs = sorted(by, key=lambda e: hashlib.sha1(f"{SEED}:{e}".encode()).hexdigest())
    for e in evs:
        g = group(E[e]["series"])
        if g == "other" or (g != "trump_window" and not (ML.get(e) or {}).get("start")):
            continue
        ms = by[e]
        rec = [m for m in ms if not m["hist"]]
        hist = [m for m in ms if m["hist"]]
        if rec:
            pick.append((e, rec, False))
        if hist and per_group.get(g, 0) < EVENTS.get(g, 0):
            per_group[g] = per_group.get(g, 0) + 1
            rnd = random.Random(f"{SEED}:{e}")
            chosen = rnd.sample(sorted(hist, key=lambda m: m["ticker"]), min(PER_EVENT, len(hist)))
            chosen += [m for m in hist if m["ticker"] in done and m not in chosen]     # keep what an earlier run saved
            pick.append((e, chosen, True))
    n_req = sum(len(ms) for _, ms, h in pick if h)
    print("events", len(pick), "historical markets to fetch", n_req, "groups", per_group, flush=True)
    # interleave: recent batches first (cheap), then historical in the shuffled order
    pick.sort(key=lambda x: x[2])
    f = open(OUT, "a")
    n = 0
    for e, ms, hist in pick:
        S = (ML.get(e) or {}).get("start")
        g = group(E[e]["series"])
        hourly = g == "trump_window"
        todo = [m for m in ms if m["ticker"] not in done]
        if not todo:
            continue
        got = {}
        if hist:
            for m in todo:
                a, b, p = window(m, S, hourly)
                try:
                    got[m["ticker"]] = K.hist_candles(m["ticker"], a, b, p)
                except urllib.error.HTTPError as ex:
                    print("skip", m["ticker"], ex.code, flush=True)
                    got[m["ticker"]] = None
        else:
            spans = [window(m, S, hourly) for m in todo]
            a, b, p = min(s[0] for s in spans), max(s[1] for s in spans), spans[0][2]
            per = max(1, int(9900 // max(1, (b - a) / (60 * p))))
            tk = [m["ticker"] for m in todo]
            for i in range(0, len(tk), per):
                try:
                    got.update(K.candles(tk[i:i + per], a, b, p))
                except urllib.error.HTTPError as ex:
                    print("skip batch", e, ex.code, flush=True)
        for m in todo:
            cs = got.get(m["ticker"])
            if cs is None:
                continue
            f.write(json.dumps(dict(ticker=m["ticker"], event=e, series=m["series"], group=g, word=m["word"],
                                    result=m["result"], mult=m["mult"], open=m["open"], close=m["close"],
                                    start=S, end=(ML.get(e) or {}).get("end"), hist=m["hist"], period=1 if not hourly else 60,
                                    candles=compact(cs))) + "\n")
            done.add(m["ticker"])
            n += 1
        f.flush()
        if n and n % 100 < len(todo):
            print(n, "markets saved", flush=True)
    f.close()
    print("done", n)


if __name__ == "__main__":
    main()
