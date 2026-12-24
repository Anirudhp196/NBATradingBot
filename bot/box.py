"""NBA box scores from ESPN: this season's games (player minutes, starts, schedule) and one
game's final line for settling picks.

The bot keeps its own copy in data/nba_box.json and adds finished nights before it logs
picks. research/pull_box.py uses the same code for the research copy."""
import datetime as dt
import json
import os
import time

from .net import DATA, get_json

SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
PATH = os.path.join(DATA, "nba_box.json")
SEASON_START = dt.date(2026, 10, 20)


def num(v):                                          # ESPN writes "--" for no value
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def shots(s):                                        # "10-20" -> (10, 20)
    a, _, b = (s or "").partition("-")
    return int(num(a)), int(num(b))


def odds(d):
    """DraftKings line ESPN keeps on the game page: favourite, points, total."""
    for p in d.get("pickcenter") or []:
        det = (p.get("details") or "").split()
        if len(det) == 2:
            try:
                return {"fav": det[0], "spread": abs(float(det[1])), "total": p.get("overUnder")}
            except ValueError:
                pass
        if (p.get("details") or "").upper() in ("EVEN", "PK"):
            return {"fav": None, "spread": 0.0, "total": p.get("overUnder")}
    return None


def parse(d, event_id, date, start):
    comp = d["header"]["competitions"][0]
    home = next(c for c in comp["competitors"] if c["homeAway"] == "home")["team"]["abbreviation"]
    teams = []
    for side in d.get("boxscore", {}).get("players", []):
        st = side["statistics"][0]
        ix = {n: i for i, n in enumerate(st["names"])}
        tot = st.get("totals") or [""] * len(ix)
        players = []
        for a in st["athletes"]:
            if a.get("didNotPlay") or not a.get("stats"):
                continue
            s = a["stats"]
            mins = num(s[ix["MIN"]])
            if mins <= 0:
                continue
            players.append({"id": a["athlete"]["id"], "name": a["athlete"]["displayName"],
                            "pos": a["athlete"].get("position", {}).get("abbreviation", ""),
                            "starter": a.get("starter", False), "min": mins,
                            "pts": int(num(s[ix["PTS"]])), "reb": int(num(s[ix["REB"]])), "ast": int(num(s[ix["AST"]])),
                            "tpm": shots(s[ix["3PT"]])[0], "stl": int(num(s[ix["STL"]])), "blk": int(num(s[ix["BLK"]])),
                            "fga": shots(s[ix["FG"]])[1], "fta": shots(s[ix["FT"]])[1], "tov": int(num(s[ix["TO"]]))})
        teams.append({"team": side["team"]["abbreviation"], "home": side["team"]["abbreviation"] == home,
                      "fga": shots(tot[ix["FG"]])[1], "fta": shots(tot[ix["FT"]])[1], "tov": int(num(tot[ix["TO"]])),
                      "team_min": round(sum(p["min"] for p in players)), "players": players})
    final = comp.get("status", {}).get("type", {}).get("completed", False)
    return {"id": event_id, "date": date, "start": start, "teams": teams, "odds": odds(d), "final": final}


def game(event_id):
    """One game's box score, fetched fresh (used to settle picks)."""
    d = get_json(f"{SITE}/summary?event={event_id}")
    comp = d["header"]["competitions"][0]
    return parse(d, event_id, "", comp.get("date", ""))


def load(path=PATH):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)


def update(path=PATH, start=None, end=None, pause=0.3):
    """Add every finished regular-season game from the day after the newest saved one
    (or `start`) through yesterday (or `end`). Returns the number added."""
    games = load(path)
    have = {g["id"] for g in games}
    if start is None:
        start = dt.date.fromisoformat(max(g["date"] for g in games)) + dt.timedelta(days=1) if games else SEASON_START
    end = end or dt.date.today() - dt.timedelta(days=1)
    day, added = start, 0
    while day <= end:
        sb = get_json(f"{SITE}/scoreboard?dates={day:%Y%m%d}")
        for e in sb.get("events", []):
            if e["season"]["type"] != 2 or e["status"]["type"]["name"] != "STATUS_FINAL" or e["id"] in have:
                continue
            d = get_json(f"{SITE}/summary?event={e['id']}")
            games.append(parse(d, e["id"], f"{day:%Y-%m-%d}", e["date"]))
            have.add(e["id"])
            added += 1
            time.sleep(pause)
        day += dt.timedelta(days=1)
        time.sleep(pause)
    if added:
        games.sort(key=lambda g: g["start"])
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(games, f)
        os.replace(tmp, path)
    return added


def form(games, before):
    """ESPN athlete id -> season form from games dated before `before` (YYYY-MM-DD)."""
    out = {}
    for g in games:
        if g["date"] >= before:
            continue
        for t in g["teams"]:
            for p in t["players"]:
                f = out.setdefault(p["id"], {"name": p["name"], "n": 0, "min": 0.0, "starts": 0})
                f["n"] += 1
                f["min"] += p["min"]
                f["starts"] += bool(p["starter"])
                f["team"] = t["team"]
    for f in out.values():
        f["mpg"] = f["min"] / f["n"]
        f["start_share"] = f["starts"] / f["n"]
    return out
