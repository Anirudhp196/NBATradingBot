"""Polymarket US next to Kalshi on the same official-report events, from the sports-lines recorder's best-price log
(data/lines/moves_*.jsonl, NBA winner markets, since 2026-12-28 00:29 ET). Found-after-looking extra, not in PLAN.md.

    python3 pm_check.py
"""
import gzip, json, os, glob, statistics as st
import analyze as A, events as E

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LINES = os.path.join(ROOT, "data", "lines")
OFF = [-300, -60, 0, 10, 30, 60, 300]


def moves(ids):
    out = {i: [] for i in ids}
    for f in sorted(glob.glob(os.path.join(LINES, "moves_*.jsonl*"))):
        op = gzip.open if f.endswith(".gz") else open
        with op(f, "rt") as fh:
            for l in fh:
                try:
                    r = json.loads(l)
                except ValueError:
                    continue
                if r.get("id") in out:
                    out[r["id"]].append(r)
    for v in out.values():
        v.sort(key=lambda r: r["t"])
    return out


def at(rows, t, key):
    last = None
    for r in rows:
        if r["t"] > t:
            break
        last = r
    if not last or not last.get(key):
        return None
    b, a = last[key][0], last[key][1]
    return None if b is None or a is None or a - b > 0.06 else (b + a) / 2


def main():
    pairs = json.load(open(os.path.join(LINES, "pairs.json")))
    ml = {p["k"]: p for p in pairs.values() if p.get("kind") == "ml" and p.get("league") == "nba"}
    ev = [e for e in E.main_events(E.events()) if e["T"] >= 1798435800]
    want = {}
    for e in ev:
        evt = A.event_ticker(e["gdate"], e["matchup"])
        for team, sgn in ((e["team"], 1), (next(t for t in e["matchup"].split("@") if t != e["team"]), -1)):
            p = ml.get(f"{evt}-{team}")
            if p:
                want[id(e)] = (p["id"], sgn)
                break
    mv = moves({v[0] for v in want.values()})
    print(f"{len(ev)} test events since 2026-12-28 00:30 ET, {len(want)} with an NBA winner pair recorded")
    rows = []
    for e in ev:
        if id(e) not in want:
            continue
        pid, sgn = want[id(e)]
        s = (1 if e["type"] == "cleared" else -1) * sgn
        k = {o: at(mv[pid], e["T"] + o, "k") for o in OFF}
        p = {o: at(mv[pid], e["T"] + o, "p") for o in OFF}
        if None in (k[-60], k[300], p[-60], p[300]):
            continue
        rows.append((e, {o: None if k[o] is None else s * (k[o] - k[-60]) for o in OFF},
                     {o: None if p[o] is None else s * (p[o] - p[-60]) for o in OFF}))
    print(f"{len(rows)} with both books current\n")
    print("move toward the news from T-60 s (pts), mean across events:  Kalshi | Polymarket US")
    for o in OFF[2:]:
        kk = [r[1][o] for r in rows if r[1][o] is not None]
        pp = [r[2][o] for r in rows if r[2][o] is not None]
        print(f"  T{o:+4d} s: {100 * sum(kk) / len(kk):+.2f} | {100 * sum(pp) / len(pp):+.2f}   (n {len(kk)}, {len(pp)})")
    big = [r for r in rows if abs(r[1][300]) >= 0.02]
    print(f"\nevents where Kalshi moved 2+ pts by T+5 min: {len(big)}")
    for e, k, p in big:
        print(f"  {e['slot']} {e['team']} {e['player']} {e['type']}: Kalshi " +
              " ".join(f"{100 * (k[o] or 0):+.0f}" for o in OFF[2:]) + " | PM " +
              " ".join(f"{100 * (p[o] or 0):+.0f}" for o in OFF[2:]))


main()
