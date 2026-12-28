"""Presidential transcripts from govinfo's Daily Compilation of Presidential Documents (free, official, no key).

Run from the project folder:  python3 research/sweep/mentions/pull_dcpd.py [YEAR ...]   (default 2025 2026)
Output: research/sweep/mentions/dcpd.jsonl.gz, one document a line: id, date (YYYY-MM-DD), title, kind, words,
text (the President's words only where the document labels speakers; the subject index at the end is cut off).
Raw pages are cached in research/sweep/mentions/dcpd_cache/ so a rerun costs no requests.

Pacing: common._pace on www.govinfo.gov (0.5 s between requests across processes), User-Agent research-client/1.0.
"""
import datetime as dt
import gzip
import html
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, "research/sweep")
import common as K

HERE = os.path.join("research", "sweep", "mentions")
CACHE = os.path.join(HERE, "dcpd_cache")
HOST = "www.govinfo.gov"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def fetch(url, key):
    path = os.path.join(CACHE, key + ".gz")
    if os.path.exists(path):
        with gzip.open(path, "rt") as f:
            return f.read()
    for i in range(5):
        K._pace(HOST)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": K.UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=40, context=K._CTX) as r:
                b = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    b = gzip.decompress(b)
            t = b.decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429 or e.code >= 500:
                K._pace(HOST, cooldown=5 * 2 ** i)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError):
            K._pace(HOST, cooldown=5 * 2 ** i)
    else:
        return None
    os.makedirs(CACHE, exist_ok=True)
    with gzip.open(path, "wt") as f:
        f.write(t)
    return t


def kind(title):
    t = title.lower()
    for k, pat in (("rally", r"rally|telerally|campaign"), ("interview", r"interview"),
                   ("press", r"news conference|press conference|exchange with reporters|press gaggle|gaggle"),
                   ("address", r"address|state of the union"), ("roundtable", r"roundtable|round table|meeting with|cabinet meeting"),
                   ("remarks", r"remarks")):
        if re.search(pat, t):
            return k
    return "other"


def parse(raw):
    txt = re.sub(r"<style.*?</style>", " ", raw, flags=re.S)
    txt = html.unescape(re.sub(r"<[^>]+>", " ", txt))
    txt = re.sub(r"\s+", " ", txt).strip()
    m = re.search(r"Administration of Donald J\. Trump, (\d{4}) (.*?) ((?:%s) \d{1,2}, \d{4}) " % MONTHS, txt)
    if not m:
        return None
    title, date = m.group(2).strip(), dt.datetime.strptime(m.group(3), "%B %d, %Y").date().isoformat()
    body = txt[m.end():]
    for mark in (" Categories:", " N OTE :", " NOTE:"):
        cut = body.rfind(mark)
        if cut > 0:
            body = body[:cut]
    if "The President." in body:
        # keep the President's turns: from each "The President." to the next speaker label
        parts = re.split(r"(The President\.|\bQ\.|(?<=[.?!\]] )[A-Z][a-z]+(?: [A-Z][a-z.]+){0,3}\. (?=[A-Z]))", body)
        keep, on = [], False
        for p in parts:
            if p is None:
                continue
            if p == "The President.":
                on = True
            elif p == "Q." or re.fullmatch(r"[A-Z][a-z]+(?: [A-Z][a-z.]+){0,3}\. ", p or ""):
                on = False
            elif on:
                keep.append(p)
        body = " ".join(keep)
    return dict(date=date, title=title, kind=kind(title), words=len(body.split()), text=body)


def main():
    years = sys.argv[1:] or ["2025", "2026"]
    out = []
    for y in years:
        sm = fetch(f"https://{HOST}/sitemap/DCPD_{y}_sitemap.xml", f"sitemap_{y}")
        ids = sorted(set(re.findall(r"details/(DCPD-%s\d{5})<" % y, sm or "")))
        print(y, len(ids), "documents", flush=True)
        for i, pid in enumerate(ids):
            raw = fetch(f"https://{HOST}/content/pkg/{pid}/html/{pid}.htm", pid)
            d = parse(raw) if raw else None
            if d:
                d["id"] = pid
                out.append(d)
            if (i + 1) % 200 == 0:
                print(" ", i + 1, flush=True)
    with gzip.open(os.path.join(HERE, "dcpd.jsonl.gz"), "wt") as f:
        for d in out:
            f.write(json.dumps(d) + "\n")
    print(len(out), "parsed")


if __name__ == "__main__":
    main()
