"""Part 1b: how soon is a DSM / afternoon CLI text product readable from a free source after it is issued?
Polls every 60 s for --minutes: IEM's AFOS list for DSM/CLI of the given stations (today's and tomorrow's UTC date),
and api.weather.gov's DSM/CLI lists for NYC (the only one of the nine it carries). Appends first-seen rows to
rt_dsm.jsonl: product id, issued (from the id / issuanceTime), first seen. Reads only.
Run: python3 research/sweep/weather/poll_dsm.py --minutes 90 --st DFW LAX
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

OUT = os.path.join(wx.HERE, "rt_dsm.jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=90)
    ap.add_argument("--st", nargs="+", default=["DFW", "LAX"])
    a = ap.parse_args()
    seen = set()
    if os.path.exists(OUT):
        seen = {json.loads(x)["id"] for x in open(OUT)}
    first = True
    end = time.time() + 60 * a.minutes
    while time.time() < end:
        t0 = time.time()
        rows = []
        dates = sorted({dt.datetime.now(wx.UTC).date(), (dt.datetime.now(wx.UTC) + dt.timedelta(hours=1)).date()})
        for st in a.st:
            for kind in ("DSM", "CLI"):
                for D in dates:
                    try:
                        d = json.loads(wx.text(f"https://mesonet.agron.iastate.edu/api/1/nws/afos/list.json?pil={kind}{st}&date={D}", ttl=0))
                        for r in d.get("data", []):
                            rows.append(("iem", r["product_id"], wx.K.ts(r["entered"].replace(" ", "T") + ("" if "+" in r["entered"] or "Z" in r["entered"] else "+00:00"))))
                    except Exception as e:
                        print(time.strftime("%H:%M:%S"), st, kind, repr(e)[:150], flush=True)
        for kind in ("DSM", "CLI"):
            try:
                d = json.loads(wx.text(f"https://api.weather.gov/products/types/{kind}/locations/NYC", ttl=0))
                for x in d.get("@graph", [])[:3]:
                    rows.append(("nws", x["id"], wx.K.ts(x["issuanceTime"])))
            except Exception as e:
                print(time.strftime("%H:%M:%S"), "nws", kind, repr(e)[:150], flush=True)
        now = time.time()
        with open(OUT, "a") as f:
            for src, pid, issued in rows:
                if pid in seen:
                    continue
                seen.add(pid)
                f.write(json.dumps(dict(src=src, id=pid, issued=issued, seen=round(now, 1), baseline=first)) + "\n")
        first = False
        time.sleep(max(0, 60 - (time.time() - t0)))


if __name__ == "__main__":
    main()
