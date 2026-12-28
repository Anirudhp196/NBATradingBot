"""Scheduled start times from ESPN for every Kalshi game event in the sample, and how Kalshi's own times compare.

Kalshi's occurrence_datetime is start + 3 h; it matched ESPN to the minute for NFL, NBA and NHL games, but for
college football about a third of games were off by 0.5 to 7 h (Kalshi kept a placeholder time), so a fixed rule
would put some "1 h before" quotes in the middle of a game. This script matches each Kalshi game event to ESPN's
scoreboard (same ET date +-1, both teams matched by name or by the exact abbreviation pair in the ticker) and saves
data/starts.json: {event suffix (e.g. 26NOV07CLEMSYR): {"espn": ts or None, "kalshi": occurrence - 3 h, "close":
game market close_time}}. pull_candles.py uses ESPN's time when matched, else min(Kalshi's, close - DMAX[league]).

Run from the project folder:  python3 research/sweep/sports_lines/espn_starts.py
"""
import collections
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402
from download import DATA  # noqa: E402

E = "https://site.api.espn.com/apis/site/v2/sports/"
LEAGUES = {"KXNFLGAME": ("football/nfl", [""]), "KXNBAGAME": ("basketball/nba", [""]),
           "KXNHLGAME": ("hockey/nhl", [""]),
           "KXNCAAFGAME": ("football/college-football", ["&groups=80&limit=300", "&groups=81&limit=300"]),
           "KXNCAAMBGAME": ("basketball/mens-college-basketball", ["&groups=50&limit=500"]),
           "KXMLBGAME": ("baseball/mlb", [""])}
ALIAS = {"GSW": "GS", "WAS": "WSH", "NYK": "NY", "SAS": "SA", "NOP": "NO", "UTA": "UTAH", "JAC": "JAX",
         "CWS": "CHW", "AZ": "ARI", "LA": "LAR"}
H = 3600


def norm(s):
    s = (s or "").lower().replace("st.", "state").replace("&", "and")
    s = re.sub(r"[.\-()'’]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def ab_forms(a):
    a = a.upper()
    return {a, ALIAS.get(a, a)} | {k for k, v in ALIAS.items() if v == a}


def kalshi_start(m):
    ts = [K.ts(m[k]) for k in ("occurrence_datetime", "expected_expiration_time") if m.get(k)]
    return int(min(ts)) - 3 * H if ts else None


def et_date(t):
    return dt.datetime.fromtimestamp(t - 5 * H, dt.timezone.utc)


def main():
    path = os.path.join(DATA, "starts.json")
    out = json.load(open(path)) if os.path.exists(path) else {}
    for series, (lpath, extras) in LEAGUES.items():
        p = os.path.join(DATA, f"{series}_markets.json")
        if not os.path.exists(p):
            print(series, "no market file")
            continue
        evs = collections.defaultdict(list)
        for m in json.load(open(p)):
            evs[m["event_ticker"]].append(m)
        dates = set()
        for mm in evs.values():
            st = kalshi_start(mm[0])
            if st:
                for d in (-1, 0, 1):
                    dates.add((et_date(st) + dt.timedelta(days=d)).strftime("%Y%m%d"))
        games = collections.defaultdict(list)          # ET date -> [(start, [names], [abbrs])]
        for d in sorted(dates):
            for ex in extras:
                try:
                    sb = K.get(E + lpath + "/scoreboard?dates=" + d + ex)
                except Exception as e:                  # ESPN is unofficial; a missing day only loses matches
                    print("  espn", d, e)
                    continue
                for e in sb.get("events", []):
                    comp = e["competitions"][0]
                    names, abbrs = [], []
                    for c in comp["competitors"]:
                        t = c["team"]
                        names.append({norm(t.get(k)) for k in ("location", "shortDisplayName", "displayName", "name")} - {""})
                        abbrs.append(ab_forms(t.get("abbreviation", "")))
                    games[d].append((int(K.ts(e["date"])), names, abbrs))
        n = matched = exact = 0
        offs = collections.Counter()
        tick_offs = collections.Counter()
        for ev, mm in evs.items():
            st = kalshi_start(mm[0])
            if not st:
                continue
            n += 1
            suffix = ev.split("-", 1)[1]
            code = suffix[7:]
            if series == "KXMLBGAME":
                code = code[4:]
            kn = {norm(m.get("yes_sub_title")) for m in mm} - {""}
            best = None
            for d in (-1, 0, 1):
                for gst, names, abbrs in games.get((et_date(st) + dt.timedelta(days=d)).strftime("%Y%m%d"), []):
                    by_name = len(kn) == 2 and all(any(k in nm for nm in names) for k in kn)
                    by_abbr = any(a + b == code for a in abbrs[0] for b in abbrs[1]) or \
                        any(b + a == code for a in abbrs[0] for b in abbrs[1])
                    if by_name or by_abbr:
                        if best is None or abs(gst - st) < abs(best - st):
                            best = gst
            closes = [K.ts(m["close_time"]) for m in mm if m.get("close_time")]
            out[suffix] = {"league": series, "espn": best, "kalshi": st, "close": int(max(closes)) if closes else None}
            if series == "KXMLBGAME":
                from pull_candles import mlb_ticker_start
                out[suffix]["ticker"] = mlb_ticker_start(suffix)
                if best is not None and out[suffix]["ticker"]:
                    tick_offs[round((out[suffix]["ticker"] - best) / 60)] += 1
            if best is not None:
                matched += 1
                offs[round((st - best) / 60)] += 1
                exact += abs(st - best) <= 300
        print(f"{series:14} events {n:5}  matched to ESPN {matched:5}  Kalshi time within 5 min {exact:5}  "
              f"(Kalshi minus ESPN, minutes: {dict(offs.most_common(6))})", flush=True)
        if tick_offs:
            print(f"{'':14} MLB ticker time minus ESPN, minutes: {dict(tick_offs.most_common(8))}")
    json.dump(out, open(path, "w"))
    # game length: game-market close minus ESPN start, where Kalshi and ESPN agree
    for lg in LEAGUES:
        d = sorted((v["close"] - v["espn"]) / 60 for v in out.values()
                   if v["league"] == lg and v["espn"] and v["close"] and abs((v.get("ticker") or v["kalshi"]) - v["espn"]) <= 300)
        if d:
            q = lambda f: round(d[min(len(d) - 1, int(f * len(d)))])
            print(f"{lg:14} close - start, minutes: n {len(d)}  min {round(d[0])}  p5 {q(.05)}  median {q(.5)}  "
                  f"p95 {q(.95)}  p99 {q(.99)}  max {round(d[-1])}")


if __name__ == "__main__":
    main()
