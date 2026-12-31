"""Download and parse every official NBA injury report of the season (every 15 minutes), resume-safe.

    python3 pull_reports.py [FIRST_DAY [LAST_DAY]]     # default 2026-10-19 .. yesterday ET (today up to now)

Only the parsed rows are kept (data/reports/), not the PDFs (~100 KB each). Three downloads at a time.
"""
import concurrent.futures as cf
import datetime as dt
import sys
import time

import report as R


def todo(first, last):
    now = time.time()
    d = dt.date.fromisoformat(first)
    while d <= dt.date.fromisoformat(last):
        day = d.isoformat()
        for s in R.slots(day):
            if R.slot_epoch(day, s) + 60 > now:
                continue
            have = R.load(day, s)
            if have and (have.get("code") == 200 or now - have.get("fetched", 0) < 6 * 3600):
                continue
            yield day, s
        d += dt.timedelta(days=1)


def one(job):
    day, s = job
    rec = R.fetch(day, s)
    R.save(rec)
    return rec


def main(argv):
    today = dt.datetime.now(R.ET).date()
    first = argv[1] if len(argv) > 1 else "2026-10-19"
    last = argv[2] if len(argv) > 2 else today.isoformat()
    jobs = list(todo(first, last))
    print(f"{len(jobs)} reports to fetch", flush=True)
    done = miss = 0
    t0 = time.time()
    with cf.ThreadPoolExecutor(3) as ex:
        for rec in ex.map(one, jobs):
            done += 1
            miss += rec["code"] != 200
            if done % 200 == 0:
                print(f"{done}/{len(jobs)} ({miss} not posted), {time.time() - t0:.0f} s, at {rec['day']} {rec['slot']}",
                      flush=True)
    print(f"done: {done} fetched, {miss} not posted, {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main(sys.argv)
