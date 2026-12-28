"""Part 1: how fast and how fine do the free real-time feeds report the settlement stations' temperature?

Polls, for the nine stations the earlier work used, every 60 s for --minutes (default 150):
  - aviationweather.gov METAR JSON (hourly + specials; has its own receiptTime)       1 call a cycle
  - api.weather.gov /stations/{id}/observations (hourly METAR + 5-minute ASOS-HFM)    9 calls a cycle
  - tgftp.nws.noaa.gov latest METAR text                                              9 calls a cycle
  - MADIS public XML (madisPublic1, no login; METAR + ASOS-HFM 5-minute)               9 calls every 2nd cycle
  - IEM asos.py (report types 1 = MADIS 5-minute, 3/4 = METAR/SPECI), today            1 call every 5th cycle
and appends the first time each (source, station, observation time) was seen to rt_poll.jsonl, with its value.
Delay = first seen - observation time (an upper bound off by up to the poll interval).
Run: python3 research/sweep/weather/poll_rt.py --minutes 150   (reads only)
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

OUT = os.path.join(wx.HERE, "rt_poll.jsonl")
IDS = [s for s, _ in wx.STATIONS.values()]
seen = set()


def iso(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def emit(src, st, obs_ts, value, now, **extra):
    k = (src, st, int(obs_ts))
    if k in seen:
        return
    seen.add(k)
    with open(OUT, "a") as f:
        f.write(json.dumps(dict(src=src, st=st, obs=int(obs_ts), seen=round(now, 1), value=value, **extra)) + "\n")


def awc(now):
    d = json.loads(wx.text(f"https://aviationweather.gov/api/data/metar?ids={','.join(IDS)}&format=json&hours=2", ttl=0))
    for x in d:
        emit("awc", x["icaoId"], x["obsTime"], x.get("temp"), now, receipt=iso(x["receiptTime"]) if x.get("receiptTime") else None,
             raw=x.get("rawOb"))


def nws(now, st):
    d = json.loads(wx.text(f"https://api.weather.gov/stations/{st}/observations?limit=4", ttl=0))
    for f in d.get("features", []):
        p = f["properties"]
        emit("nws:" + (p.get("provider") or "?"), st, iso(p["timestamp"]), (p.get("temperature") or {}).get("value"), now)


def tgftp(now, st):
    t = wx.text(f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{st}.TXT", ttl=0)
    lines = t.strip().split("\n")
    if len(lines) >= 2:
        ts = dt.datetime.strptime(lines[0].strip(), "%Y/%m/%d %H:%M").replace(tzinfo=wx.UTC).timestamp()
        m = re.search(r" T([01])(\d{3})", lines[1])
        emit("tgftp", st, ts, (-1 if m and m.group(1) == "1" else 1) * int(m.group(2)) / 10 if m else None, now, raw=lines[1])


def madis(now, st):
    u = ("https://madis-data.ncep.noaa.gov/madisPublic1/cgi-bin/madisXmlPublicDir?rdr=&time=0&minbck=-59&minfwd=0&recwin=4"
         f"&dfltrsel=0&state=&latll=0.0&lonll=0.0&latur=90.0&lonur=0.0&stanam={st}&stasel=1&pvdrsel=0&varsel=1&qctype=0"
         "&qcsel=0&xml=1&csvmiss=0&nvars=T")
    t = wx.text(u, ttl=0)
    for sid, ob, prov, v in re.findall(r'shef_id="(\w+)".*?ObTime="([\d\-T:]+)" provider="([\w\-]+)" data_value="([\d.\-]+)"', t):
        emit("madis:" + prov, st, iso(ob + ":00+00:00"), round(float(v) - 273.15, 2), now)


def iem(now):
    d = dt.datetime.now(wx.UTC).date()
    e = d + dt.timedelta(days=1)
    q = "&".join(f"station={s[1:]}" for s in IDS)
    u = (f"https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?{q}&data=tmpf&data=metar&year1={d.year}&month1={d.month}"
         f"&day1={d.day}&year2={e.year}&month2={e.month}&day2={e.day}&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M"
         f"&trace=T&direct=no&report_type=1&report_type=3&report_type=4&_={int(now)}")
    for r in csv.DictReader(io.StringIO(wx.text(u, ttl=0))):
        ts = dt.datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=wx.UTC).timestamp()
        kind = "5min" if "MADISHF" in r["metar"] else "metar"
        emit("iem:" + kind, "K" + r["station"], ts, r["tmpf"], now, raw=r["metar"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=150)
    a = ap.parse_args()
    if os.path.exists(OUT):
        for line in open(OUT):
            r = json.loads(line)
            seen.add((r["src"], r["st"], r["obs"]))
    first = not seen
    end = time.time() + 60 * a.minutes
    cyc = 0
    while time.time() < end:
        t0 = time.time()
        jobs = [("awc", awc, ())] + [("nws", nws, (s,)) for s in IDS] + [("tgftp", tgftp, (s,)) for s in IDS]
        if cyc % 2 == 0:
            jobs += [("madis", madis, (s,)) for s in IDS]
        if cyc % 5 == 0:
            jobs += [("iem", iem, ())]
        for name, fn, args in jobs:
            try:
                fn(time.time(), *args)
            except Exception as e:  # a feed failing must not stop the others
                print(time.strftime("%H:%M:%S"), name, args, repr(e)[:200], flush=True)
        cyc += 1
        if first and cyc == 1:
            # the first pass only learns what was already published; mark it so delays skip it
            with open(OUT, "a") as f:
                f.write(json.dumps(dict(src="_baseline_done", st="", obs=0, seen=time.time(), value=None)) + "\n")
        time.sleep(max(0, 60 - (time.time() - t0)))


if __name__ == "__main__":
    main()
