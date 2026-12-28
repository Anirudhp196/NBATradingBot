"""Tomatometer readings archived by the Wayback Machine for each film in rt_films.json: every capture of the film's
main page (query-string variants included; the /reviews pages carry no score in their HTML) in the 10 days before Kalshi's close, thinned (see plan). Saves rt_captures.json ({event: [reading, ...]}). Reads only.

Run from the project folder: python3 research/sweep/entertainment/rt_captures.py
"""
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, "research/sweep/entertainment")
import common as K
import wb

HERE = os.path.dirname(os.path.abspath(__file__))


def plan(caps, close, cap=8):
    """At most one capture per 12 h in the last 10 days before close (reviews are mostly out by then; earlier
    captures are usually before the review embargo lifts), then at most `cap` of them spread evenly in time (each
    page read takes 2-7 s from the archive)."""
    keep, last = [], {}
    for r in sorted(caps, key=lambda r: r["timestamp"]):
        t = wb.wb_ts(r["timestamp"])
        if t > close:
            continue
        if close - t > 10 * 86400:
            continue
        step = 12 * 3600
        b = int(t // step)
        if last.get(step) == b:
            continue
        last[step] = b
        keep.append(r)
    if len(keep) > cap:
        idx = sorted({round(i * (len(keep) - 1) / (cap - 1)) for i in range(cap)})
        keep = [keep[i] for i in idx]
    return keep


def main():
    with open(os.path.join(HERE, "rt_films.json")) as f:
        films = [r for r in json.load(f) if r.get("slug")]
    films.sort(key=lambda r: (r["series"] != "KXRT", -r["close"]))     # the unified series first
    if len(sys.argv) > 1 and sys.argv[1] == "kxrt":
        films = [r for r in films if r["series"] == "KXRT"]
    path = os.path.join(HERE, "rt_captures.json")
    out = {}
    if os.path.exists(path):
        with open(path) as f:
            out = json.load(f)
    for i, fm in enumerate(films):
        slug, close = fm["slug"], fm["close"]
        a = dt.datetime.fromtimestamp(close - 45 * 86400, dt.timezone.utc).strftime("%Y%m%d")
        b = dt.datetime.fromtimestamp(close + 2 * 86400, dt.timezone.utc).strftime("%Y%m%d")
        rs = wb.cdx(f"rottentomatoes.com/m/{slug}", frm=a, to=b, prefix=True, fl="timestamp,original,statuscode")
        pat = rf"/m/{slug}/?$"
        caps = [r for r in rs if r["statuscode"] == "200" and re.search(pat, r["original"].lower().split("?")[0])]
        todo = plan(caps, close)
        recs = []
        for r in todo:
            try:
                rec = wb.snapshot(r["timestamp"], r["original"])
            except Exception as e:
                print("fail", r, e)
                continue
            recs.append({k: rec.get(k) for k in ("ts", "url", "score", "liked", "not_liked", "reviews", "ld_score",
                                                 "ld_reviews", "name", "release", "date_created")})
        out[fm["event"]] = recs
        print(i, fm["event"], slug, len(caps), "captures,", len(todo), "read", flush=True)
        if i % 5 == 0:
            with open(path + ".tmp", "w") as f:
                json.dump(out, f)
            os.replace(path + ".tmp", path)
    with open(path + ".tmp", "w") as f:
        json.dump(out, f)
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()
