"""Step 2: real event start times. Kalshi's /milestones (category Sports) carries start_date for each game / match /
race / fight and the event tickers it covers. Pages every Sports milestone starting from a date (default 2026-10-20)
to the end of the list and writes data/milestones.json: {event_ticker: [start_ts, end_ts or null, type, league]}.
Usage: python3 research/sweep/sports_other/milestones.py [YYYY-MM-DD] [YYYY-MM-DD stop] [milestone type]"""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K

OUT = os.path.join(HERE, "data", "milestones.json")


def main():
    start = (sys.argv[1] if len(sys.argv) > 1 else "2026-10-20") + "T00:00:00Z"
    stop = K.ts((sys.argv[2] if len(sys.argv) > 2 else "2026-12-26") + "T00:00:00Z")
    mtype = sys.argv[3] if len(sys.argv) > 3 else None
    out = json.load(open(OUT)) if os.path.exists(OUT) else {}
    cur, n, pages, t0 = None, 0, 0, time.time()
    while True:
        # ttl: pages of past events do not change; cache them (a rerun reuses them)
        d = K.kalshi("/milestones", limit=500, category="Sports", minimum_start_date=start, cursor=cur, type=mtype)
        pages += 1
        ms = d.get("milestones", [])
        last = None
        for m in ms:
            s = K.ts(m["start_date"]) if m.get("start_date") else None
            e = K.ts(m["end_date"]) if m.get("end_date") else None
            last = s or last
            det = m.get("details") or {}
            for et in set((m.get("primary_event_tickers") or []) + (m.get("related_event_tickers") or [])):
                out[et] = [s, e, m.get("type"), det.get("league")]
            n += 1
        cur = d.get("cursor")
        if pages % 20 == 0:
            json.dump(out, open(OUT, "w"))
            print(pages, "pages", n, "milestones", len(out), "events", time.strftime("%Y-%m-%d", time.gmtime(last or 0)),
                  round(time.time() - t0), "s", flush=True)
        if not cur or not ms or (last and last > stop):
            break
    json.dump(out, open(OUT, "w"))
    print("done", pages, "pages", n, "milestones", len(out), "events")


if __name__ == "__main__":
    main()
