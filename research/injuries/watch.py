"""Forward watcher for the injury-news test (PLAN.md): ESPN's NBA injury feed every 30 s, and each official report as
soon as it is posted. Reads only; public endpoints, no key.

ESPN keeps only each player's latest item, so its timing can only be measured going forward. Every change of a
player's status, item date or comment is appended to forward/espn_changes.jsonl with the time this watcher first saw
it; official reports go to data/reports/ (report.py) with `first_seen`.

    python3 watch.py run          # foreground
    python3 watch.py start        # detached, PID in forward/PID
    python3 watch.py stop         # writes forward/STOP
    python3 watch.py status
"""
import datetime as dt
import gzip
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.request

import certifi

import report as R

HERE = os.path.dirname(os.path.abspath(__file__))
FWD = os.path.join(HERE, "forward")
STATE = os.path.join(FWD, "espn_state.json")
CHANGES = os.path.join(FWD, "espn_changes.jsonl")
LOG = os.path.join(FWD, "loop.log")
PID = os.path.join(FWD, "PID")
STOP = os.path.join(FWD, "STOP")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ESPN_EVERY = 30
REPORT_RETRY = 20          # seconds between tries while a slot's report is not up yet
REPORT_GIVE_UP = 600       # stop trying a slot 10 min after it
_CTX = ssl.create_default_context(cafile=certifi.where())
_AID = re.compile(r"/id/(\d+)")


def log(msg):
    os.makedirs(FWD, exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


def espn():
    req = urllib.request.Request(ESPN, headers={"User-Agent": R.UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30, context=_CTX) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return json.loads(raw)


def items(d):
    """{athlete id: {name, team, status, date, short, type}} from ESPN's feed."""
    out = {}
    for t in d.get("injuries", []):
        team = t.get("displayName")
        for x in t.get("injuries", []):
            a = x.get("athlete") or {}
            aid = None
            for l in a.get("links", []):
                m = _AID.search(l.get("href", ""))
                if m:
                    aid = m.group(1)
                    break
            aid = aid or f"item{x.get('id')}"
            out[aid] = {"name": a.get("displayName"), "team": team, "status": x.get("status"), "date": x.get("date"),
                        "short": x.get("shortComment"), "type": (x.get("type") or {}).get("description"),
                        "fantasy": ((x.get("details") or {}).get("fantasyStatus") or {}).get("description")}
    return out


def diff(old, new, seen):
    rows = []
    for aid in sorted(set(old) | set(new)):
        a, b = old.get(aid), new.get(aid)
        if a == b:
            continue
        keys = ("status", "date", "short")
        if a and b and all(a.get(k) == b.get(k) for k in keys):
            continue
        rows.append({"seen": seen, "aid": aid, "name": (b or a)["name"], "team": (b or a)["team"],
                     "old": {k: a.get(k) for k in keys} if a else None,
                     "new": {k: b.get(k) for k in keys + ("type", "fantasy")} if b else None})
    return rows


def current_slot(now):
    d = dt.datetime.fromtimestamp(now, R.ET)
    m = d.hour * 60 + d.minute
    m -= m % 15
    return d.strftime("%Y-%m-%d"), f"{m // 60:02d}{m % 60:02d}"


def run():
    os.makedirs(FWD, exist_ok=True)
    if os.path.exists(STOP):
        os.remove(STOP)
    with open(PID, "w") as f:
        f.write(str(os.getpid()))
    state = json.load(open(STATE)) if os.path.exists(STATE) else None
    log(f"start pid {os.getpid()}, {'resuming' if state else 'first run: baseline only'}")
    next_espn, tries = 0.0, {}
    last_tick = time.time()
    while not os.path.exists(STOP):
        now = time.time()
        if now - last_tick > 30:
            log(f"paused {now - last_tick:.0f} s (Mac asleep?)")
        last_tick = now
        if now >= next_espn:
            next_espn = now + ESPN_EVERY
            try:
                new = items(espn())
                seen = time.time()
                if state is None:
                    log(f"baseline: {len(new)} players listed")
                else:
                    rows = diff(state, new, seen)
                    if rows:
                        with open(CHANGES, "a") as f:
                            for r in rows:
                                f.write(json.dumps(r) + "\n")
                        log(f"espn: {len(rows)} change(s): " + "; ".join(
                            f"{r['name']} {(r['old'] or {}).get('status')}->{(r['new'] or {}).get('status')}"
                            for r in rows[:6]))
                state = new
                with open(STATE + ".tmp", "w") as f:
                    json.dump(state, f)
                os.replace(STATE + ".tmp", STATE)
            except Exception as e:                       # noqa: BLE001 - keep watching through feed trouble
                log(f"espn error: {type(e).__name__}: {e}")
        day, slot = current_slot(now)
        key = (day, slot)
        have = R.load(day, slot)
        if not (have and have.get("code") == 200):
            due = R.slot_epoch(day, slot)
            last = tries.get(key, 0)
            if now >= due + 3 and now - last >= REPORT_RETRY and now <= due + REPORT_GIVE_UP:
                tries[key] = now
                try:
                    rec = R.fetch(day, slot, tries=1)
                    if rec["code"] == 200:
                        rec["first_seen"] = rec["fetched"]
                        R.save(rec)
                        lag = rec["fetched"] - (rec["last_modified"] or rec["fetched"])
                        log(f"report {day} {slot}: {len(rec['rows'])} rows, seen {lag:.1f} s after posting")
                except Exception as e:                   # noqa: BLE001
                    log(f"report {day} {slot} error: {type(e).__name__}: {e}")
            tries = {k: v for k, v in tries.items() if now - v < 3600}
        time.sleep(min(5.0, max(0.5, next_espn - time.time())))
    log("stop")
    if os.path.exists(PID):
        os.remove(PID)


def pid_alive():
    if not os.path.exists(PID):
        return None
    try:
        p = int(open(PID).read().strip())
        os.kill(p, 0)
        return p
    except (ValueError, OSError):
        return None


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "run":
        if pid_alive():
            sys.exit(f"already running (pid {pid_alive()})")
        run()
    elif cmd == "start":
        if pid_alive():
            sys.exit(f"already running (pid {pid_alive()})")
        os.makedirs(FWD, exist_ok=True)
        with open(os.path.join(FWD, "out.log"), "a") as out:
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run"], cwd=HERE, stdout=out,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        print(f"started pid {p.pid}")
    elif cmd == "stop":
        open(STOP, "w").close()
        print("stop requested")
    else:
        p = pid_alive()
        n = sum(1 for _ in open(CHANGES)) if os.path.exists(CHANGES) else 0
        print(f"running: {p or 'no'}; ESPN changes recorded: {n}")
        if os.path.exists(LOG):
            print("".join(open(LOG).readlines()[-8:]), end="")


if __name__ == "__main__":
    main(sys.argv)
