"""Part 1c: seconds from a DSM's issue (WMO header) time to the first moment IEM's free AFOS list shows it.
Polls https://mesonet.agron.iastate.edu/api/1/nws/afos/list.json?pil=DSM<stn>&date=<UTC date> every --every seconds
between --start and --end (UTC HH:MM, today or after midnight), appends first sightings to rt_dsm_fast.jsonl. Reads only.
Run: python3 research/sweep/weather/poll_dsm_fast.py --pil DSMDFW --start 00:03 --end 00:15 --every 10
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

OUT = os.path.join(wx.HERE, "rt_dsm_fast.jsonl")


def when(hhmm):
    now = dt.datetime.now(wx.UTC)
    t = now.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
    if t < now - dt.timedelta(hours=6):
        t += dt.timedelta(days=1)
    return t.timestamp()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pil", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--every", type=float, default=10)
    a = ap.parse_args()
    t0, t1 = when(a.start), when(a.end)
    time.sleep(max(0, t0 - time.time()))
    seen = None
    while time.time() < t1:
        D = dt.datetime.now(wx.UTC).date()
        try:
            d = json.loads(wx.text(f"https://mesonet.agron.iastate.edu/api/1/nws/afos/list.json?pil={a.pil}&date={D}", ttl=0))
            ids = {r["product_id"]: r["entered"] for r in d.get("data", [])}
        except Exception as e:
            print(time.strftime("%H:%M:%S"), repr(e)[:150], flush=True)
            ids = None
        now = time.time()
        if ids is not None:
            if seen is None:
                seen = set(ids)
            for pid, ent in ids.items():
                if pid not in seen:
                    seen.add(pid)
                    issued = wx.K.ts(ent)
                    with open(OUT, "a") as f:
                        f.write(json.dumps(dict(pil=a.pil, id=pid, issued=issued, seen=round(now, 1),
                                                lag_s=round(now - issued, 1), every=a.every)) + "\n")
        time.sleep(max(0, a.every - (time.time() - now)))


if __name__ == "__main__":
    main()
