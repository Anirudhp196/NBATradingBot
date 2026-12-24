"""ESPN's public (undocumented) endpoints: schedule, rosters and injuries, game logs,
and DraftKings prop prices. No key needed; they can change without notice."""
import datetime as dt
import re
import unicodedata
from zoneinfo import ZoneInfo

from .net import get_json

SITE = "https://site.api.espn.com/apis/site/v2/sports/"
WEB = "https://site.web.api.espn.com/apis/common/v3/sports/"
CORE = "https://sports.core.api.espn.com/v2/sports/"
ET = ZoneInfo("America/New_York")


def norm(name):
    """Lower-case ASCII name without suffixes or punctuation, for matching across sources."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def _game(e):
    c = e["competitions"][0]
    odds = (c.get("odds") or [{}])[0]
    sides = {t["homeAway"]: t for t in c["competitors"]}

    def team(t):
        return {"abbr": t["team"]["abbreviation"], "id": t["team"]["id"],
                "name": t["team"].get("displayName", ""),
                "record": (t.get("records") or [{}])[0].get("summary", "")}
    start = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
    return {"id": e["id"], "short": e["shortName"], "start": e["date"],
            "start_et": start.astimezone(ET).strftime("%a %b %-d, %-I:%M %p ET"),
            "date_code": start.astimezone(ET).strftime("%y%b%d").upper(),
            "state": c["status"]["type"]["state"],
            "away": team(sides["away"]), "home": team(sides["home"]),
            "spread": odds.get("details", ""), "total": odds.get("overUnder")}


def slate(sport_cfg, date=None):
    """Upcoming games: one day for the NBA, the current week for the NFL."""
    path = sport_cfg["espn"]
    if "nfl" in path:
        d = get_json(f"{SITE}{path}/scoreboard", ttl=120)
        games = [_game(e) for e in d["events"]]
        if not any(g["state"] == "pre" for g in games):
            wk = d["week"]["number"] + 1
            d = get_json(f"{SITE}{path}/scoreboard?week={wk}&seasontype=2&dates={d['season']['year']}", ttl=120)
            games = [_game(e) for e in d["events"]]
        return games
    day = date or dt.datetime.now(ET).strftime("%Y%m%d")
    d = get_json(f"{SITE}{path}/scoreboard?dates={day}", ttl=120)
    return [_game(e) for e in d["events"]]


def roster(sport_cfg, team_id):
    """athlete id -> {name, pos, injury} for one team."""
    d = get_json(f"{SITE}{sport_cfg['espn']}/teams/{team_id}/roster", ttl=600)
    athletes = d.get("athletes", [])
    if athletes and "items" in athletes[0]:          # NFL groups players by unit
        athletes = [a for grp in athletes for a in grp.get("items", [])]
    out = {}
    for a in athletes:
        inj = (a.get("injuries") or [{}])[0].get("status", "")
        out[a["id"]] = {"name": a["displayName"], "pos": a.get("position", {}).get("abbreviation", ""),
                        "injury": inj}
    return out


def props(sport_cfg, event_id):
    """All DraftKings prop prices ESPN carries for one game."""
    items, page = [], 1
    while True:
        d = get_json(f"{CORE}{sport_cfg['espn'].replace('/', '/leagues/')}/events/{event_id}"
                     f"/competitions/{event_id}/odds/100/propBets?limit=1000&page={page}", ttl=60)
        items += d.get("items", [])
        if page >= d.get("pageCount", 1):
            return items
        page += 1


def gamelog(sport_cfg, athlete_id, season=None):
    """Regular-season games, newest first: [{date, opp, stats{name: float}}]. This season unless
    `season` (ESPN's id: the year the season ends) is given; past seasons are cached a week."""
    url = f"{WEB}{sport_cfg['espn']}/athletes/{athlete_id}/gamelog" + (f"?season={season}" if season else "")
    d = get_json(url, ttl=7 * 86400 if season else 3600)
    names, meta, games = d.get("names", []), d.get("events", {}), []
    for st in d.get("seasonTypes", []):
        if "Regular" not in st.get("displayName", ""):
            continue
        for cat in st.get("categories", []):
            for ev in cat.get("events", []):
                stats = {}
                for n, v in zip(names, ev.get("stats", [])):
                    try:
                        stats[n] = float(str(v).split("-")[0])   # "3-7" -> 3 made
                    except ValueError:
                        stats[n] = 0.0
                m = meta.get(ev["eventId"], {})
                games.append({"date": m.get("gameDate", ""), "stats": stats,
                              "opp": (m.get("atVs", "") + " " + m.get("opponent", {}).get("abbreviation", "")).strip()})
        break                                        # newest season only
    games.sort(key=lambda g: g["date"], reverse=True)
    return games
