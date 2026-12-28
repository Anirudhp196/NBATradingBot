"""Find each Kalshi Rotten Tomatoes film's page (rottentomatoes.com/m/<slug>) through the Wayback Machine's CDX index,
and check it: the archived page's film name must match, and the score archived nearest the settlement time must be
within 2 points of Kalshi's expiration value. Saves rt_films.json. Reads only.

Run from the project folder: python3 research/sweep/entertainment/rt_slugs.py
"""
import collections
import datetime as dt
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, "research/sweep")
sys.path.insert(0, "research/sweep/entertainment")
import common as K
import wb

HERE = os.path.dirname(os.path.abspath(__file__))


def films():
    """One row per Rotten Tomatoes event: title, close time, final score, strikes."""
    path = os.path.join(HERE, "markets.json")
    if os.path.exists(path):
        with open(path) as f:
            ms = [m for m in json.load(f) if m["type"] == "Rotten Tomatoes"]
    else:                                   # before fetch_markets.py has run: the unified series only
        ms = [dict(event=m["event_ticker"], series="KXRT", title=m.get("title"), value=m.get("expiration_value"),
                   close=m["close_time"], strike=m.get("floor_strike"), result=m.get("result")) for m in K.settled("KXRT")]
    ev = collections.defaultdict(list)
    for m in ms:
        ev[m["event"]].append(m)
    out = []
    for e, l in ev.items():
        t = l[0]["title"] or ""
        name = re.sub(r"\s*(?:\(\d{4}\))?\s*(?:'s)?\s*Rotten\s*Tomatoes.*$", "", t, flags=re.I).strip(' "“”?')
        name = re.sub(r"^(What will |Will )", "", name, flags=re.I)
        # final score bounds from the results: "above k" settled yes means final > k
        ks = [(float(m["strike"]), m["result"]) for m in l if m.get("strike") is not None and m.get("result")]
        lo = max([k for k, r in ks if r == "yes"], default=None)
        hi = min([k for k, r in ks if r == "no"], default=None)
        final = None
        for v in [m.get("value") for m in l if m.get("value")]:
            if re.fullmatch(r"\s*\d+(\.\d+)?%?\s*", str(v)):
                x = int(float(str(v).strip().rstrip("%")))
                if (lo is None or x > lo) and (hi is None or x <= hi):
                    final = x
                    break
        close = max(K.ts(m["close"]) for m in l)
        out.append(dict(event=e, series=l[0]["series"], title=t, name=name, close=close, final=final, lo=lo, hi=hi, n=len(l)))
    return sorted(out, key=lambda r: r["close"])


def base_slug(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", "and")
    s = re.sub(r"['’.!?,:;]", "", s)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def norm(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("&", "and"))


def guesses(name, year):
    b = base_slug(name)
    out = [f"{b}_{year}", b, f"{b}_{year - 1}", f"{b}_{year + 1}"]
    if b.startswith("the_"):
        out += [b[4:], f"{b[4:]}_{year}"]
    return out


def listed(name, year, skip):
    """Slugs the index holds that start like the film's, for names the guesses miss."""
    b = base_slug(name)
    stem = "_".join(b.split("_")[:2])
    try:
        rs = wb.cdx("rottentomatoes.com/m/" + stem, frm=str(year - 1), prefix=True, collapse="urlkey", fl="original",
                    limit=800)
    except Exception:
        rs = []
    out = []
    for r in rs:
        m = re.search(r"rottentomatoes\.com(?::\d+)?/m/([a-z0-9_]+)", r["original"].lower())
        if m and m.group(1) not in out and m.group(1) not in skip:
            out.append(m.group(1))
    key = norm(name)
    out.sort(key=lambda s: (norm(s.replace("_", "")) .find(key[:8]) != 0, abs(len(s) - len(b))))
    return out[:8]


def captures(slug, close):
    """200-status captures of the film page from 45 days before close to 2 days after."""
    a = dt.datetime.fromtimestamp(close - 45 * 86400, dt.timezone.utc).strftime("%Y%m%d")
    b = dt.datetime.fromtimestamp(close + 2 * 86400, dt.timezone.utc).strftime("%Y%m%d")
    rs = wb.cdx(f"rottentomatoes.com/m/{slug}", frm=a, to=b, fl="timestamp,original,statuscode")
    return [r for r in rs if r["statuscode"] == "200" and re.search(rf"/m/{slug}/?(\?.*)?$", r["original"].lower())]


def check(f):
    year = dt.datetime.fromtimestamp(f["close"], dt.timezone.utc).year
    tried = []
    gs = guesses(f["name"], year)
    for phase in (0, 1):
        for slug in (gs if phase == 0 else listed(f["name"], year, set(gs))):
            caps = captures(slug, f["close"])
            tried.append((slug, len(caps)))
            if not caps:
                continue
            # capture nearest the close (prefer before it)
            caps.sort(key=lambda r: abs(wb.wb_ts(r["timestamp"]) - f["close"]) + (0 if wb.wb_ts(r["timestamp"]) <= f["close"] else 3600))
            rec = wb.snapshot(caps[0]["timestamp"], caps[0]["original"])
            nm_ok = norm(rec.get("name", "")).startswith(norm(f["name"])[:12]) or norm(f["name"]) in norm(rec.get("name", ""))
            sc = wb.score_of(rec)
            lo = -1 if f["lo"] is None else f["lo"]
            hi = 101 if f["hi"] is None else f["hi"]
            sc_ok = sc is not None and lo - 2 < sc <= hi + 2
            gap_h = abs(wb.wb_ts(caps[0]["timestamp"]) - f["close"]) / 3600
            nm_exact = norm(re.sub(r"\(\d{4}\)", "", rec.get("name", ""))) == norm(f["name"])
            if (nm_ok and sc_ok and gap_h < 36) or (nm_exact and (sc_ok or gap_h >= 36)):
                return dict(f, slug=slug, captures=len(caps), check_ts=caps[0]["timestamp"], check_score=sc,
                            check_gap_h=round(gap_h, 1), score_ok=sc_ok, tried=tried)
            tried[-1] = (slug, len(caps), rec.get("name"), sc)
    return dict(f, slug=None, tried=tried)


def main():
    fs = films()
    if len(sys.argv) > 1 and sys.argv[1] == "kxrt":          # the unified series only (2026)
        fs = [f for f in fs if f["series"] == "KXRT"]
    path = os.path.join(HERE, "rt_films.json")
    done = {}
    if os.path.exists(path):
        with open(path) as fh:
            done = {r["event"]: r for r in json.load(fh)}
    out = []
    for i, f in enumerate(fs):
        r = done.get(f["event"]) if done.get(f["event"], {}).get("slug") else None
        if r is None:
            try:
                r = check(f)
            except Exception as e:
                r = dict(f, slug=None, error=str(e))
        out.append(r)
        print(i, f["event"], f["name"][:40], f["final"], r.get("slug"), r.get("captures"), r.get("check_score"),
              "" if r.get("slug") else r.get("tried"), flush=True)
        if i % 10 == 0:
            with open(path, "w") as fh:
                json.dump(out + [d for e, d in done.items() if e not in {x["event"] for x in out}], fh)
    seen = {x["event"] for x in out}
    out += [d for e, d in done.items() if e not in seen]
    with open(path, "w") as fh:
        json.dump(out, fh, indent=0)
    print(sum(1 for r in out if r.get("slug")), "of", len(out), "films found")


if __name__ == "__main__":
    main()
