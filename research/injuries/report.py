"""The NBA's official injury report (a PDF every 15 minutes): fetch one, keep its S3 Last-Modified time, parse its rows.

Reads only. The PDF's text comes from bin/pdftext (PDFKit, compiled from pdftext.swift: `swiftc -O pdftext.swift -o
bin/pdftext`), because the standard library cannot read PDFs and nothing else is installed.

Stored one file per report: data/reports/YYYY-MM-DD/HHMM.json.gz (24-hour ET slot time) with
{slot, url, code, last_modified, fetched, length, header, rows, not_submitted, unparsed}; rows are
{date, time, matchup, team, player, status, reason}.
"""
import datetime as dt
import email.utils
import gzip
import json
import os
import re
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

import certifi

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "data", "reports")
PDFTEXT = os.path.join(HERE, "bin", "pdftext")
UA = "research-client/1.0"
ET = ZoneInfo("America/New_York")
_CTX = ssl.create_default_context(cafile=certifi.where())

TEAMS = {
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE", "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET", "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "LA Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NOP", "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS", "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA", "Washington Wizards": "WAS",
}
STATUSES = ("Out", "Doubtful", "Questionable", "Probable", "Available")
_TEAM_RE = "|".join(re.escape(t) for t in sorted(TEAMS, key=len, reverse=True))
_LEAD = re.compile(r"^(?:(?P<date>\d{2}/\d{2}/\d{4})\s+)?(?:(?P<time>\d{2}:\d{2}\s+\(ET\))\s+)?"
                   r"(?:(?P<matchup>[A-Z]{2,3}@[A-Z]{2,3})\s+)?(?:(?P<team>" + _TEAM_RE + r")\s*)?(?P<rest>.*)$")
_PLAYER = re.compile(r"^(?P<player>[^,]+,\s*[^,]+?)\s+(?P<status>" + "|".join(STATUSES) + r")(?:\s+(?P<reason>.*))?$")
_SKIP = re.compile(r"^(Injury Report:|Game Date\s+Game Time|Page \d+ of \d+|\f)")


def slot_url(day, hhmm):
    """day 'YYYY-MM-DD', hhmm 24-hour 'HHMM' (ET) -> the report's URL."""
    h, m = int(hhmm[:2]), int(hhmm[2:])
    h12 = h % 12 or 12
    return (f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{day}_{h12:02d}_{m:02d}"
            f"{'AM' if h < 12 else 'PM'}.pdf")


def slots(day, first="0000", last="2345"):
    out, t = [], int(first[:2]) * 60 + int(first[2:])
    end = int(last[:2]) * 60 + int(last[2:])
    while t <= end:
        out.append(f"{t // 60:02d}{t % 60:02d}")
        t += 15
    return out


def slot_epoch(day, hhmm):
    d = dt.datetime.strptime(day + hhmm, "%Y-%m-%d%H%M").replace(tzinfo=ET)
    return d.timestamp()


def path(day, hhmm):
    return os.path.join(STORE, day, hhmm + ".json.gz")


def load(day, hhmm):
    p = path(day, hhmm)
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt") as f:
        return json.load(f)


def save(rec):
    p = path(rec["day"], rec["slot"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with gzip.open(p + ".tmp", "wt") as f:
        json.dump(rec, f)
    os.replace(p + ".tmp", p)


def text(pdf_bytes):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf_bytes)
        f.flush()
        r = subprocess.run([PDFTEXT, f.name], capture_output=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"pdftext failed ({r.returncode})")
    return r.stdout.decode("utf-8", "replace")


def parse(txt):
    """Rows of one report. Wrapped reason lines are joined to the row above; anything else unread goes to unparsed."""
    rows, not_sub, unparsed, header = [], [], [], None
    cur = {"date": None, "time": None, "matchup": None, "team": None}
    for raw in txt.splitlines():
        line = raw.strip().replace(" ", " ")
        if not line:
            continue
        if line.startswith("Injury Report:"):
            header = header or line[len("Injury Report:"):].strip()
            continue
        if _SKIP.match(line):
            continue
        m = _LEAD.match(line)
        g = m.groupdict()
        lead = any(g[k] for k in ("date", "time", "matchup", "team"))
        for k in ("date", "time", "matchup", "team"):
            if g[k]:
                cur[k] = g[k]
                if k == "matchup":
                    cur["team"] = g["team"]
        rest = g["rest"].strip()
        if rest.upper().startswith("NOT YET SUBMITTED"):
            not_sub.append({"date": cur["date"], "matchup": cur["matchup"], "team": cur["team"]})
            continue
        p = _PLAYER.match(rest)
        if p and cur["team"]:
            rows.append({**cur, "player": p["player"].strip(), "status": p["status"],
                         "reason": (p["reason"] or "").strip()})
        elif not lead and rows:
            rows[-1]["reason"] = (rows[-1]["reason"] + " " + line).strip()
        elif rest or lead:
            unparsed.append(line)
    return {"header": header, "rows": rows, "not_submitted": not_sub, "unparsed": unparsed}


def fetch(day, hhmm, tries=4):
    """GET one report; returns the stored record (code 404 = not posted). Network errors retry with backoff."""
    url = slot_url(day, hhmm)
    err = None
    for i in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=40, context=_CTX) as r:
                body = r.read()
                lm = r.headers.get("Last-Modified")
            rec = {"day": day, "slot": hhmm, "url": url, "code": 200, "fetched": time.time(), "length": len(body),
                   "last_modified": email.utils.parsedate_to_datetime(lm).timestamp() if lm else None}
            rec.update(parse(text(body)))
            return rec
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return {"day": day, "slot": hhmm, "url": url, "code": e.code, "fetched": time.time()}
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            err = e
        time.sleep(2 * 2 ** i)
    raise RuntimeError(f"gave up on {url}: {err}")
