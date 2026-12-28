"""Scheduled start times for mention events from Kalshi's /milestones (start_date = scheduled start, end_date = end).

Run from the project folder:  python3 research/sweep/mentions/pull_milestones.py [category ...]
Output: research/sweep/mentions/milestones.json.gz  {event_ticker: {start, end, title, type, category}}
"""
import gzip
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K

OUT = os.path.join("research", "sweep", "mentions", "milestones.json.gz")
cats = sys.argv[1:] or ["Mentions"]
res = {}
if os.path.exists(OUT):
    with gzip.open(OUT, "rt") as f:
        res = json.load(f)
for cat in cats:
    cur, n = None, 0
    while True:
        d = K.kalshi("/milestones", ttl=86400, limit=500, category=cat, cursor=cur)
        for m in d.get("milestones", []):
            n += 1
            for e in set(m.get("related_event_tickers", []) + m.get("primary_event_tickers", [])):
                res[e] = dict(start=K.ts(m["start_date"]) if m.get("start_date") else None,
                              end=K.ts(m["end_date"]) if m.get("end_date") else None,
                              title=m.get("title"), type=m.get("type"), category=m.get("category"))
        cur = d.get("cursor")
        if not cur or not d.get("milestones"):
            break
    print(cat, n, "milestones", flush=True)
with gzip.open(OUT, "wt") as f:
    json.dump(res, f)
print(len(res), "event tickers")
