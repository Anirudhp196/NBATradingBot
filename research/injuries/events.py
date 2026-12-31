"""Status changes in the official reports, as PLAN.md fixes them.

events() -> list of {gdate, matchup, team, player, old, new, type, T, slot, tip, mins, games, aid}
  T     = Last-Modified of the first report showing the change (epoch s)
  tip   = the report's own game time (ET), epoch s
  type  = "ruled out" | "cleared" | "doubt" | "sits->Q" | "first"
  mins  = the player's average minutes in games he played before that date (data/nba_box.json), games = how many
"""
import datetime as dt
import gzip
import json
import os
import re
import sys
import unicodedata

import report as R

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BOX = os.path.join(ROOT, "data", "nba_box.json")
ESPN_TO_NBA = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}
SITS, PLAYS, Q = {"Out", "Doubtful"}, {"Available", "Probable", None}, {"Questionable"}


def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def first_last(p):
    """'Jackson Jr., Jaren' -> 'Jaren Jackson Jr.'"""
    last, _, first = p.partition(",")
    return f"{first.strip()} {last.strip()}"


def group(s):
    return "sits" if s in SITS else "Q" if s in Q else "plays"


def kind(old, new):
    a, b = group(old), group(new)
    if a == b:
        return None
    if b == "sits":
        return "ruled out"
    if b == "plays":
        return "cleared"
    return "doubt" if a == "plays" else "sits->Q"


def minutes():
    """{(team, normalised name): [(date, minutes), ...]} from ESPN box scores."""
    out = {}
    with open(BOX) as f:
        for g in json.load(f):
            for t in g["teams"]:
                team = ESPN_TO_NBA.get(t["team"], t["team"])
                for p in t["players"]:
                    if p.get("min"):
                        out.setdefault((team, norm(p["name"])), []).append((g["date"], p["min"], p["id"]))
    return out


def reports():
    for day in sorted(os.listdir(R.STORE)):
        d = os.path.join(R.STORE, day)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json.gz"):
                with gzip.open(os.path.join(d, fn), "rt") as f:
                    rec = json.load(f)
                if rec.get("code") == 200:
                    yield rec


def tip_epoch(gdate, gtime):
    m = re.match(r"(\d{2}):(\d{2})", gtime or "")
    if not m:
        return None
    h, mi = int(m[1]), int(m[2])
    h = h + 12 if h < 12 else h            # report times are PM tips written 12-hour without AM/PM
    d = dt.datetime.strptime(gdate, "%m/%d/%Y").replace(hour=h % 24, minute=mi, tzinfo=R.ET)
    return d.timestamp()


def events():
    mins = minutes()
    state = {}          # (gdate, matchup, team, player) -> status (None = listed team, player not on it)
    seen_team = {}      # (gdate, matchup, team) -> True once submitted
    tips = {}
    out = []
    for rec in reports():
        T = rec.get("last_modified") or R.slot_epoch(rec["day"], rec["slot"])
        by_team = {}
        for r in rec["rows"]:
            k = (r["date"], r["matchup"], r["team"])
            by_team.setdefault(k, {})[r["player"]] = r["status"]
            if r.get("time"):
                tips[(r["date"], r["matchup"])] = r["time"]
        for k, players in by_team.items():
            first = k not in seen_team
            seen_team[k] = True
            known = {key[3] for key in state if key[:3] == k}
            for p in set(players) | known:
                new = players.get(p)
                key = k + (p,)
                old = state.get(key, "unlisted") if not first else "first"
                state[key] = new
                if old == "first":
                    if new is not None:
                        out.append(_ev(k, p, None, new, "first", T, rec, tips, mins))
                    continue
                old = None if old == "unlisted" else old
                t = kind(old, new)
                if t:
                    out.append(_ev(k, p, old, new, t, T, rec, tips, mins))
    return out


def _ev(k, p, old, new, t, T, rec, tips, mins):
    gdate, matchup, team = k
    abbr = R.TEAMS.get(team)
    tip = tip_epoch(gdate, tips.get((gdate, matchup)))
    iso = dt.datetime.strptime(gdate, "%m/%d/%Y").date().isoformat()
    hist = [(d, m, i) for d, m, i in mins.get((abbr, norm(first_last(p))), []) if d < iso]
    return {"gdate": iso, "matchup": matchup, "team": abbr, "player": first_last(p), "old": old, "new": new,
            "type": t, "T": T, "slot": f"{rec['day']} {rec['slot']}", "tip": tip,
            "mins": round(sum(m for _, m, _ in hist) / len(hist), 1) if hist else None, "games": len(hist),
            "aid": hist[-1][2] if hist else None}


def main_events(ev):
    """The test's events: PLAN.md's types, 24+ min in 5+ games, posted 0-8 h before tip."""
    return [e for e in ev if e["type"] in ("ruled out", "cleared", "doubt") and e["mins"] and e["mins"] >= 24
            and e["games"] >= 5 and e["tip"] and 0 <= e["tip"] - e["T"] <= 8 * 3600]


if __name__ == "__main__":
    ev = events()
    m = main_events(ev)
    import collections
    print(len(ev), "changes;", collections.Counter(e["type"] for e in ev))
    print(len(m), "in the test;", collections.Counter(e["type"] for e in m))
    for e in m[-15:]:
        print(e["slot"], e["matchup"], e["team"], e["player"], e["old"], "->", e["new"], e["type"], e["mins"],
              f"{(e['tip'] - e['T']) / 3600:.1f} h before tip")
    json.dump(ev, open(os.path.join(HERE, "data", "events.json"), "w"))
    if "-v" in sys.argv:
        unm = collections.Counter((e["team"], e["player"]) for e in ev if e["mins"] is None and e["type"] != "first")
        print("unmatched names (not in box scores):", unm.most_common(20))
