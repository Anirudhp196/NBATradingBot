"""Is a Polymarket (international) market also listed on Polymarket US, the venue the owner can trade?

Public Polymarket US data only (gateway.polymarket.us, no key). Three cases:
- sports games: the US event has the same slug (e.g. nba-det-okc-2026-12-22); the market is matched by type family,
  line and the team or player named in the question (US props are "N or more", international "O/U N - 0.5").
- crypto up/down: international btc-updown-15m-<epoch> is US btc-updown-15m-YYYY-MM-DD-HHMMz.
- anything else: US search by the event title; accepted when the titles share most of their words (rough).
Returns {"event": bool|None, "market": bool|None, "how": str, "us": slug or title}. None = could not tell.
"""
import datetime as dt
import re
import urllib.parse

from cfg import PMUS, K

SPORT = re.compile(r"^[a-z0-9]+-[a-z0-9]+-[a-z0-9]+-\d{4}-\d{2}-\d{2}")
CRYPTO = re.compile(r"^(btc|eth|sol|xrp|doge|bnb|hype)-updown-(5m|15m|1h|4h)-(\d{9,10})$")
FAMILY = {           # international sportsMarketType -> words the US type must contain
    "moneyline": ("winner",), "spreads": ("spread",), "totals": ("total",), "team_totals": ("team_total",),
    "points": ("player_points",), "rebounds": ("player_rebounds",), "assists": ("player_assists",),
    "threes": ("player_threes",), "steals": ("player_steals",), "blocks": ("player_blocks",),
    "first_half_moneyline": ("first_half_winner",), "first_half_spreads": ("first_half_spread",),
    "first_half_totals": ("first_half_total",),
}
PERIOD = ("first_half", "second_half", "quarter", "first_period", "inning", "set")


def _words(s):
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) > 2 and w not in
            {"will", "the", "win", "and", "for", "before", "after", "who", "what", "which", "than", "more", "less"}}


# Polymarket US slugs use its own team codes (CLAUDE.md section 6: gs, ny, sa, no, pho); try those when the slug misses.
ALIAS = {"gsw": ["gs"], "nyk": ["ny"], "sas": ["sa"], "nop": ["no"], "phx": ["pho"], "was": ["wsh"], "wsh": ["was"],
         "utah": ["uta"], "uta": ["utah"], "bkn": ["bk"], "lak": ["la"], "la": ["lar"], "lar": ["la"]}


def _variants(slug):
    """Other spellings of a game slug: US team codes, and the date one day earlier or later (US NFL games carry the
    US Eastern date, international ones the UTC date, so night games differ by a day)."""
    p = slug.split("-")
    if len(p) < 6 or not re.match(r"^\d{4}$", p[3]):
        return []
    try:
        day = dt.date(int(p[3]), int(p[4]), int(p[5][:2]))
    except ValueError:
        return []
    rest = p[6:]
    out = []
    for shift in (0, -1, 1):
        d = day + dt.timedelta(days=shift)
        for a in [p[1]] + ALIAS.get(p[1], []):
            for b in [p[2]] + ALIAS.get(p[2], []):
                v = "-".join([p[0], a, b, f"{d:%Y}", f"{d:%m}", f"{d:%d}"] + rest)
                if v != slug and v not in out:
                    out.append(v)
    return out


def us_event(slug, ttl=None):
    try:
        d = K.get(f"{PMUS}/v1/events?slug={urllib.parse.quote(slug)}&limit=1", ttl=ttl)
    except Exception:
        return None
    for e in d.get("events") or []:
        if e.get("slug") == slug:
            return e
    return False


def _market_match(info, ev):
    st = (info.get("sports_type") or "").lower()
    fam = FAMILY.get(st)
    if not fam:
        return None
    line = info.get("line")
    names = _words(info.get("question")) | _words(info.get("git"))
    for m in ev.get("markets") or []:
        ust = (m.get("sportsMarketType") or "").lower()
        if not all(f in ust for f in fam):
            continue
        if not st.startswith("first_half") and any(p in ust for p in PERIOD):
            continue
        if st == "totals" and "team_total" in ust:       # US names every game market basketball_team_...
            continue
        ul = m.get("line")
        if line is not None and ul is not None:
            ok = abs(abs(float(ul)) - abs(float(line))) < 1e-6 or (st in ("points", "rebounds", "assists", "threes", "steals", "blocks")
                                                                   and abs(float(ul) - (float(line) + 0.5)) < 1e-6)
            if not ok:
                continue
        if st in ("points", "rebounds", "assists", "threes", "steals", "blocks"):
            if not (names & _words(m.get("question"))):
                continue
        return m.get("slug")
    return False


def check(event_slug, title, info, ttl=None):
    s = event_slug or ""
    c = CRYPTO.match(s)
    if c:
        t = dt.datetime.fromtimestamp(int(c.group(3)), dt.timezone.utc)
        us = f"{c.group(1)}-updown-{c.group(2)}-{t:%Y-%m-%d-%H%M}z"
        e = us_event(us, ttl)
        return {"event": None if e is None else bool(e), "market": None if e is None else bool(e), "how": "crypto slug", "us": us}
    if SPORT.match(s):
        e = us_event(s, ttl)
        if e is False:
            for v in _variants(s):
                e2 = us_event(v, ttl)
                if e2:
                    e = e2
                    break
        if e is None:
            return {"event": None, "market": None, "how": "sports slug", "us": None}
        if e is False:
            return {"event": False, "market": False, "how": "sports slug", "us": None}
        mm = _market_match(info or {}, e)
        return {"event": True, "market": mm if mm is None else bool(mm), "how": "sports slug", "us": mm or s}
    q = (info or {}).get("event_title") or title or ""
    if not q:
        return {"event": None, "market": None, "how": "no title", "us": None}
    try:
        d = K.get(f"{PMUS}/v1/search?query={urllib.parse.quote(q[:80])}", ttl=ttl)
    except Exception:
        return {"event": None, "market": None, "how": "search failed", "us": None}
    a = _words(q)
    best, score = None, 0.0
    for e in (d.get("events") or [])[:10]:
        b = _words(e.get("title"))
        j = len(a & b) / len(a | b) if a | b else 0
        if j > score:
            best, score = e.get("title"), j
    ok = score >= 0.5
    return {"event": ok, "market": None, "how": f"title search ({score:.2f})", "us": best}
