"""Which Kalshi Sports series are in this helper's scope (sports_other), with a coarse sport / market-type label.

Out of scope (other helpers): US league game lines (NFL, NCAAF, NBA, MLB, NHL, men's college basketball: game, spread,
total and their halves / quarters / innings / team totals), NFL and NBA player props, tennis singles match winners."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import common as K

US = ("KXNFL", "KXNCAAF", "KXNBA", "KXMLB", "KXNHL", "KXNCAAMB")
GAMELINE = re.compile(r"(GAME|SPREAD|TOTAL|1H|2H|1Q|2Q|3Q|4Q|TEAMTOTAL|F5|RFI|WINNER|F3|F7|1P|2P|3P|OT|EXTRAINN|SERIESGAME)")
NFL_NBA_PROPS = re.compile(r"^KX(NFL|NBA)(PTS|REB|AST|3PT|PRA|STL|BLK|TD|FIRSTTD|ANYTD|RECYDS|REC|RSHYDS|PASSYDS|PASSTDS|"
                           r"PASSATT|PASSCOMP|INT|SACK|RSHATT|LONGREC|LONGRUSH|LONGPASS|KICK|FG|XP|DD|TD|PR|PA|RA|FIRSTBASKET|"
                           r"FIRST|TOP|PLAYER|BLKSTL|TO|PREPACK|MVE)")
AWARD = re.compile(r"(MVP|OY$|OTY$|ROY|DPOY|CYYOUNG|CY$)")
TENNIS_SINGLES = {"KXATPMATCH", "KXWTAMATCH", "KXATPCHALLENGERMATCH", "KXWTACHALLENGERMATCH", "KXITFMATCH", "KXITFWMATCH",
                  "KXDAVISCUPMATCH", "KXBJKCUPMATCH", "KXUNITEDCUPMATCH"}
FUTURES_FREQ = {"annual"}


EXTRA_OUT = {"KXNFL2TD": "NFL/NBA player prop", "KXNBA2D": "NFL/NBA player prop", "KXNBA3D": "NFL/NBA player prop",
             "KXNFLRRYDS": "NFL/NBA player prop", "KXNFLESCALATORRECYDS": "NFL/NBA player prop",
             "KXNFLFFPTS": "NFL/NBA player prop", "KXNFLTEAMFIRSTTD": "US league game line",
             "KXNFLTEAMYDS": "US league game line", "KXNFLTEAMSACK": "US league game line",
             "KXNFLWINMARGIN": "US league game line", "KXNBAWINMARGIN": "US league game line",
             "KXNFLTIE": "US league game line", "KXNFLMATCHUP": "US league game line"}


def out_of_scope(s):
    t = s["ticker"]
    if t in EXTRA_OUT:
        return EXTRA_OUT[t]
    if t in TENNIS_SINGLES:
        return "tennis singles match winner"
    if t.startswith(US):
        rest = t[len(next(p for p in US if t.startswith(p))):]
        if NFL_NBA_PROPS.match(t):
            return "NFL/NBA player prop"
        if rest.startswith(("SUMMER", "SB", "PREPACK", "MVE")):
            return None if rest.startswith(("SUMMER", "SB")) else "parlay pack"
        if AWARD.search(rest):
            return None
        if GAMELINE.search(rest) and not rest.startswith(("SERIES", "MVP", "ROY", "DPOY", "COY", "SMOY", "MIP")):
            return "US league game line"
    if "MVE" in t or "PREPACK" in t or "SGP" in t:
        return "parlay pack"
    return None


def scope(min_volume=5e6):
    rows = []
    for s in K.series_list():
        if s.get("category") != "Sports" or (s.get("volume") or 0) < min_volume:
            continue
        if out_of_scope(s):
            continue
        rows.append(s)
    rows.sort(key=lambda s: -(s.get("volume") or 0))
    return rows


if __name__ == "__main__":
    mv = float(sys.argv[1]) if len(sys.argv) > 1 else 5e6
    r = scope(mv)
    print(len(r), "series, volume", f"{sum(s['volume'] for s in r):,.0f}")
    for s in r:
        print(f"{s['ticker']:28} {s['volume']:>14,.0f} {s['frequency']:8} {','.join(s.get('tags') or [])[:20]:20} {s['title'][:55]}")
