"""Forward sample (PLAN.md): ESPN's injury feed against the official report, and Kalshi's prices at ESPN's time.

    python3 forward_report.py

For each official-report event in the test (events.main_events) since the watcher started, the first ESPN change for
the same player within 12 h before to 2 h after it: how much earlier ESPN showed it, and Kalshi's moves measured
from ESPN's time instead of the report's (analyze.measure with T = ESPN's first sighting).
"""
import json
import os
import statistics as st

import analyze as A
import events as E
import report as R

HERE = os.path.dirname(os.path.abspath(__file__))
CHANGES = os.path.join(HERE, "forward", "espn_changes.jsonl")


def espn_changes():
    if not os.path.exists(CHANGES):
        return []
    with open(CHANGES) as f:
        return [json.loads(l) for l in f if l.strip()]


def main():
    ch = espn_changes()
    if not ch:
        print("no ESPN changes recorded yet")
        return
    start = min(c["seen"] for c in ch)
    ev = [e for e in E.main_events(E.events()) if e["T"] >= start]
    by = {}
    for c in ch:
        team = R.TEAMS.get(c["team"])
        by.setdefault((team, E.norm(c["name"] or "")), []).append(c)
    rows = []
    for e in ev:
        cs = [c for c in by.get((e["team"], E.norm(e["player"])), []) if -12 * 3600 <= c["seen"] - e["T"] <= 2 * 3600]
        rows.append({**e, "espn": cs[0] if cs else None, "lead_s": (e["T"] - cs[0]["seen"]) if cs else None})
    m = [r for r in rows if r["espn"]]
    print(f"ESPN changes recorded: {len(ch)} since {A.dt.datetime.fromtimestamp(start, R.ET):%Y-%m-%d %H:%M} ET")
    print(f"official-report events in the test since then: {len(ev)}; with an ESPN change for the player: {len(m)}")
    if m:
        leads = [r["lead_s"] / 60 for r in m]
        print(f"ESPN ahead of the report by a median {st.median(leads):.1f} min (ahead in "
              f"{sum(x > 0 for x in leads)} of {len(leads)})")
        mk = A.markets()
        espn_ev = [{**r, "T": r["espn"]["seen"]} for r in m]
        cands = A.fetch(espn_ev, mk)
        out = []
        for e in espn_ev:
            t = A.event_ticker(e["gdate"], e["matchup"]) + "-" + e["team"]
            if t in cands:
                out.append(A.measure(e, cands[t], mk[t].get("result")))
        A.table([r for r in out if r.get("after") is not None], "Measured from ESPN's first sighting")
        for r in m:
            print(f"  {r['gdate']} {r['team']} {r['player']}: {r['old']} -> {r['new']} ({r['type']}); "
                  f"ESPN {r['lead_s'] / 60:+.1f} min vs report: {(r['espn']['new'] or {}).get('short', '')[:100]}")


if __name__ == "__main__":
    main()
