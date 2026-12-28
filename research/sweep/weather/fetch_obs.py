"""Part 2 inputs: what the free feeds published, Aug 31 - Dec 25 2026, for the nine stations (IEM archives, free, no key).

  - DSM (ASOS Daily Summary Message: max/min so far in whole degF with their times, as of a stated LST hour) and CLI
    (NWS Daily Climate Report, incl. the afternoon preliminary one) text products with IEM's entered (UTC) time,
    from IEM's AFOS archive. Parsed into obs_products.json.
  - METAR/SPECI (T-group = tenths degC, exact degF) and the 5-minute ASOS-HFM obs (whole degC) from IEM asos.py
    (report types 3/4 and 1). Parsed into obs_metar.json.
  - The ASOS 1-minute archive (whole degF; published days late, so it is the hindsight truth, not a feed),
    for the timing test. Parsed into obs_1min.json.
Run: python3 research/sweep/weather/fetch_obs.py   (reads only; ~40 requests to IEM, cached)
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wx  # noqa: E402

IEM = "https://mesonet.agron.iastate.edu"
SD, ED = "2026-08-31", "2026-12-26"


def products(pil):
    t = wx.text(f"{IEM}/cgi-bin/afos/retrieve.py?pil={pil}&fmt=html&limit=9999&sdate={SD}&edate={ED}")
    out = []
    for e, body in re.findall(r"e=(\d{12})\">Permalink</a> for following product: <br /><pre>(.*?)</pre>", t, re.S):
        out.append((dt.datetime.strptime(e, "%Y%m%d%H%M").replace(tzinfo=wx.UTC).timestamp(), body))
    return out


def tnum(s):
    return -int(s[1:]) if s.startswith("M") else int(s)


def parse_dsm(st, entered, body):
    m = re.search(rf"{st} DS (?:(\d{{4}}) )?(\d\d)/(\d\d) (M?\d+?)(\d{{4}})/ (M?\d+?)(\d{{4}})//", body)
    if not m:
        return None
    hhmm, dd, mm, tx, txt, tn, tnt = m.groups()
    return dict(kind="DSM", entered=entered, valid_lst=hhmm, day=int(dd), month=int(mm), max=tnum(tx), max_time=txt,
                min=tnum(tn), final=hhmm is None)


def parse_cli(entered, body):
    m = re.search(r"SUMMARY FOR (\w+) (\d+) (\d{4})\.\.\.", body)
    mx = re.search(r"\n\s+MAXIMUM\s+(-?\d+|MM)", body)
    if not m or not mx:
        return None
    valid = re.search(r"VALID (?:TODAY )?AS OF (\d{4}) ([AP]M)", body)
    date = dt.datetime.strptime(f"{m.group(1)[:3]} {m.group(2)} {m.group(3)}", "%b %d %Y").date()
    return dict(kind="CLI", entered=entered, date=str(date), max=None if mx.group(1) == "MM" else int(mx.group(1)),
                valid=" ".join(valid.groups()) if valid else None, final=valid is None)


def main():
    prod, met, one = {}, {}, {}
    for series, (icao, tzn) in wx.STATIONS.items():
        st = icao[1:]
        rows = []
        for entered, body in products("DSM" + st):
            r = parse_dsm(icao, entered, body)
            if r:
                rows.append(r)
        for entered, body in products("CLI" + st):
            r = parse_cli(entered, body)
            if r:
                rows.append(r)
        prod[icao] = rows
        u = (f"{IEM}/cgi-bin/request/asos.py?station={st}&data=tmpf&data=metar&year1=2026&month1=8&day1=31&year2=2026"
             f"&month2=12&day2=26&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M&trace=T&direct=no"
             f"&report_type=1&report_type=3&report_type=4")
        obs = []
        for r in csv.DictReader(io.StringIO(wx.text(u))):
            ts = dt.datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=wx.UTC).timestamp()
            raw = r["metar"]
            body = raw.split(" RMK")[0]
            tg = re.search(r" T([01])(\d{3})([01])(\d{3})", raw)
            c10 = None if not tg else (-1 if tg.group(1) == "1" else 1) * int(tg.group(2)) / 10
            whole = re.search(r" (M?\d\d)/(M?\d\d)?(?: |$)", body)
            cw = None if not whole else (-int(whole.group(1)[1:]) if whole.group(1).startswith("M") else int(whole.group(1)))
            six = re.search(r" 1([01])(\d{3})(?: |$)", raw.split("RMK")[-1]) if "RMK" in raw else None
            five = "MADISHF" in raw
            obs.append(dict(t=ts, kind="5min" if five else "metar", c10=None if five else c10, cw=cw,
                            max6=None if (five or not six) else (-1 if six.group(1) == "1" else 1) * int(six.group(2)) / 10))
        met[icao] = obs
        u = (f"{IEM}/cgi-bin/request/asos1min.py?station={st}&vars=tmpf&sts=2026-10-25T00:00Z&ets=2026-12-26T00:00Z"
             f"&sample=1min&what=download&tz=UTC")
        v = []
        for r in csv.DictReader(io.StringIO(wx.text(u))):
            if r["tmpf"] not in ("M", ""):
                v.append((dt.datetime.strptime(r["valid(UTC)"], "%Y-%m-%d %H:%M").replace(tzinfo=wx.UTC).timestamp(),
                          float(r["tmpf"])))
        one[icao] = v
        print(series, icao, "products", len(rows), "dsm", sum(r["kind"] == "DSM" for r in rows), "obs", len(obs),
              "5min", sum(o["kind"] == "5min" for o in obs), "1min", len(v), flush=True)
    json.dump(prod, open(os.path.join(wx.HERE, "obs_products.json"), "w"))
    json.dump(met, open(os.path.join(wx.HERE, "obs_metar.json"), "w"))
    json.dump(one, open(os.path.join(wx.HERE, "obs_1min.json"), "w"))


if __name__ == "__main__":
    main()
