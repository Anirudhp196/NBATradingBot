"""Sport and market-type labels for in-scope series, and each market's anchor time (event start from Kalshi's
milestones, or the event's close for season-long futures)."""
import json, os, re, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import common as K

DATA = os.path.join(HERE, "data")
SERIES = {s["ticker"]: s for s in K.series_list()}

# market type from the series ticker, most specific first
TYPES = [
    (r"(1H|2H|1Q|1P|HALF)", "half/period line"),
    (r"(CORRECTSCORE|SCORE$|1HSCORE|EXACT)", "correct/exact score"),
    (r"(BTTS)", "both teams score"),
    (r"(TCORNERS|CORNERS|CARDS)", "corners/cards"),
    (r"(TEAMTOTAL)", "team total"),
    (r"(SPREAD|HANDICAP|GSPREAD)", "spread"),
    (r"(TOTAL|GTOTAL|TOTALMAPS|MAPS$)", "total"),
    (r"(FIRSTGOAL|GOAL$|GOALSCORER|SOA|AST$|PTS$|HR$|KS$|HIT$|TB$|HRR$|RBI$|SB$|OUTS$|FIRSTTD)", "player prop"),
    (r"(MOV|DISTANCE|VICROUND|METHOD|ROUND)", "fight method/round"),
    (r"(R1LEAD|R2LEAD|R3LEAD|TOP5|TOP10|TOP20|TOP40|MAKECUT|CUT|H2H|MATCHUP|PODIUM|POLE|FASTEST|TOP3|TOP6)", "placing/other"),
    (r"(ADVANCE|SERIES$|QUALIFY)", "advance/series"),
    (r"(SETWINNER|MAP$|MAPWINNER)", "set/map winner"),
    (r"(GAME$|MATCH$|FIGHT$|BOUT|RACE$|GAMEWINNER|WINNER$|^KXBOXING$)", "game/match winner"),
]


# Every basketball and soccer game-winner series with milestones has expected_expiration_time = start + 3.00 h at its
# 10th, 50th and 90th percentile (data/start_check.txt); used for older seasons that predate the milestones paged here.
FIXED_OFFSET = {"KXWNBAGAME": 3 * 3600, "KXWCGAME": 3 * 3600}
# outrights whose event ticker is also listed on one game's milestone (the World Cup winner sits on the final's)
FORCE_FUTURE = {"KXMENWORLDCUP"}
TICKER_TIME = ("KXCS2", "KXDOTA2", "KXVALORANT", "KXLOL", "KXCOD", "KXESOCCER", "KXEBASKETBALL", "KXLIGAPRO", "KXR6",
               "KXOW", "KXRL", "KXAPEX", "KXHALO", "KXSC2")


def sport(series):
    s = SERIES.get(series, {})
    tags = s.get("tags") or []
    sp = tags[0] if tags else "Other"
    if series.startswith(("KXWNBA",)):
        return "Basketball (WNBA)"
    if series.startswith("KXNCAAWB") or series == "KXWMARMAD":
        return "Basketball (NCAA women)"
    if sp == "Basketball":
        return "Basketball (other)"
    return sp


SPECIAL = {"KXPGATOUR": "tournament winner", "KXDPWORLDTOUR": "tournament winner", "KXLIVTOUR": "tournament winner",
           "KXATP": "tournament winner", "KXWTA": "tournament winner", "KXBOXING": "game/match winner",
           "KXF1RACE": "race winner", "KXNASCARRACE": "race winner", "KXINDYCARRACE": "race winner",
           "KXPGAR1LEAD": "round leader", "KXPGAR2LEAD": "round leader", "KXPGAR3LEAD": "round leader",
           "KXPGATOP5": "top-N finish", "KXPGATOP10": "top-N finish", "KXPGATOP20": "top-N finish",
           "KXITFDOUBLES": "doubles match winner", "KXITFWDOUBLES": "doubles match winner",
           "KXATPDOUBLES": "doubles match winner", "KXWTADOUBLES": "doubles match winner",
           "KXATPCHALLENGERDOUBLES": "doubles match winner", "KXNEXTTEAMNFL": "future/award/outright",
           "KXMENWORLDCUP": "tournament winner"}


def mtype(series, kind):
    if kind == "future":
        return "future/award/outright"
    if series in SPECIAL:
        return SPECIAL[series]
    rest = series[2:]
    for pat, name in TYPES:
        if re.search(pat, rest):
            return name
    return "other"


_TT = re.compile(r"-(\d\d)([A-Z]{3})(\d\d)(\d{4})")
_MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def ticker_time(event_ticker):
    """Scheduled start written in the event ticker (YYMONDDHHMM, US Eastern time), e.g. KXCS2GAME-26DEC251000YOUNEM.
    It equals the milestone start_date exactly on eSoccer, eBasketball and table tennis (3,000 events each, median
    difference 0); esports titles without milestones (CS2, Dota 2, Valorant, LoL, CoD) carry it too."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    x = _TT.search(event_ticker)
    if not x:
        return None
    y, mo, d, hm = x.groups()
    if mo not in _MON or int(hm[:2]) > 23 or int(hm[2:]) > 59:
        return None
    try:
        return dt.datetime(2000 + int(y), _MON[mo], int(d), int(hm[:2]), int(hm[2:]),
                           tzinfo=ZoneInfo("America/New_York")).timestamp()
    except ValueError:
        return None


def load(hist=True):
    """Recent inventory, plus the historical series fetched by fetch_hist.py (World Cup, futures, WNBA, UFC)."""
    inv = json.load(open(os.path.join(DATA, "inventory.json")))
    hp = os.path.join(DATA, "inventory_hist.json")
    if hist and os.path.exists(hp):
        for ser, ms in json.load(open(hp)).items():
            have = {m["ticker"] for m in inv.get(ser, [])}
            inv.setdefault(ser, []).extend(m for m in ms if m["ticker"] not in have)
    mil = json.load(open(os.path.join(DATA, "milestones.json"))) if os.path.exists(os.path.join(DATA, "milestones.json")) else {}
    return inv, mil


def anchors(inv, mil):
    """For each market: kind ('event' or 'future'), anchor ts, how the anchor was found. Events: the milestone's
    start_date, else (esports) the start time in the ticker. Markets whose event has no milestone: the series' median (expected_expiration_time - start) offset
    when at least 5 of its events matched a milestone; otherwise futures if they were listed 20+ days, else skipped."""
    out = {}
    offsets = {}
    for ser, ms in inv.items():
        offs = []
        for m in ms:
            e = mil.get(m["event_ticker"])
            if e and e[0] and m.get("expected_expiration_time"):
                offs.append(K.ts(m["expected_expiration_time"]) - e[0])
        offsets[ser] = statistics.median(offs) if len(offs) >= 5 else None
    for ser, ms in inv.items():
        # event close for futures: close of the YES market of the event, else the latest close
        ev_close = {}
        for m in ms:
            c = min(K.ts(m["close_time"]), K.ts(m["settlement_ts"])) if m.get("settlement_ts") else K.ts(m["close_time"])
            r = ev_close.setdefault(m["event_ticker"], [None, 0])
            if m["result"] == "yes":
                r[0] = c if r[0] is None else min(r[0], c)
            r[1] = max(r[1], c)
        for m in ms:
            life = K.ts(m["close_time"]) - K.ts(m["open_time"])
            e = mil.get(m["event_ticker"])
            freq = SERIES.get(ser, {}).get("frequency")
            tt = ticker_time(m["event_ticker"]) if ser.startswith(TICKER_TIME) else None
            if ser in FORCE_FUTURE:
                yc, lc = ev_close[m["event_ticker"]]
                out[m["ticker"]] = ("future", yc or lc, "event close")
            elif e and e[0]:
                out[m["ticker"]] = ("event", e[0], "milestone")
            elif tt:
                out[m["ticker"]] = ("event", tt, "ticker time")
            elif ser in FIXED_OFFSET and m.get("expected_expiration_time"):
                out[m["ticker"]] = ("event", K.ts(m["expected_expiration_time"]) - FIXED_OFFSET[ser], "fixed offset")
            elif freq == "annual" or (life > 20 * 86400 and offsets.get(ser) is None):
                yc, lc = ev_close[m["event_ticker"]]
                out[m["ticker"]] = ("future", yc or lc, "event close")
            elif offsets.get(ser) is not None and m.get("expected_expiration_time"):
                out[m["ticker"]] = ("event", K.ts(m["expected_expiration_time"]) - offsets[ser], "series offset")
    return out, offsets
