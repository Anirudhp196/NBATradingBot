"""Every Division I men's college basketball game from ESPN's public scoreboard, three seasons (see PLAN.md).

Saves data/games.json: [{id, season, date (ET YYYYMMDD), tip (unix), type (2 regular, 3 post), neutral, conf_game,
home: {id, name, loc, short, abbr, conf}, away: {...}, hs, as (scores)}], final games only. Scoreboard pages are cached
forever by research/sweep/common.py (past days do not change), so reruns are free.

Run from the project folder:  python3 research/ncaamb_ratings/pull_espn.py
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={}&groups=50&limit=500"
SEASONS = {2025: ("20241028", "20250410"), 2026: ("20251027", "20260410"), 2027: ("20261026", "20261229")}


def team(c):
    t = c["team"]
    return {"id": t.get("id"), "name": t.get("displayName"), "loc": t.get("location"), "short": t.get("shortDisplayName"),
            "abbr": t.get("abbreviation"), "conf": t.get("conferenceId")}


def main():
    out = []
    for season, (a, b) in SEASONS.items():
        d = dt.date(int(a[:4]), int(a[4:6]), int(a[6:]))
        end = dt.date(int(b[:4]), int(b[4:6]), int(b[6:]))
        n = 0
        while d <= end:
            ds = d.strftime("%Y%m%d")
            sb = K.get(URL.format(ds))
            for e in sb.get("events", []):
                st = (e.get("season") or {}).get("type")
                comp = e["competitions"][0]
                if comp["status"]["type"].get("name") != "STATUS_FINAL" or st not in (2, 3):
                    continue
                cs = {c["homeAway"]: c for c in comp["competitors"]}
                if set(cs) != {"home", "away"}:
                    continue
                try:
                    hs, as_ = int(cs["home"]["score"]), int(cs["away"]["score"])
                except (TypeError, ValueError, KeyError):
                    continue
                out.append({"id": e["id"], "season": season, "date": ds, "tip": int(K.ts(e["date"])), "type": st,
                            "neutral": bool(comp.get("neutralSite")), "conf_game": bool(comp.get("conferenceCompetition")),
                            "home": team(cs["home"]), "away": team(cs["away"]), "hs": hs, "as": as_})
                n += 1
            d += dt.timedelta(days=1)
        print(season, "games", n, flush=True)
    seen, uniq = set(), []
    for g in out:                      # a game near midnight can show on two dates
        if g["id"] not in seen:
            seen.add(g["id"])
            uniq.append(g)
    os.makedirs(DATA, exist_ok=True)
    json.dump(uniq, open(os.path.join(DATA, "games.json"), "w"))
    print("saved", len(uniq))


if __name__ == "__main__":
    main()
