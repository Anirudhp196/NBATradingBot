"""Market types for the Entertainment / Culture / Social sweep: ticker-prefix rules over research/sweep/series.json."""
import re
import sys

sys.path.insert(0, "research/sweep")
import common as K

# (type, regex on the series ticker); first match wins
RULES = [
    ("Rotten Tomatoes", r"^KXRT"),
    ("Metacritic", r"^KXMC$|^KXMETACRITIC"),
    ("Oscars", r"^KXOSCAR"),
    ("Grammys", r"^KXGRAM"),
    ("Golden Globes", r"^KXGG"),
    ("Emmys", r"^KXEMMY"),
    ("Other awards", r"^KX(CRITICS|SAG|BAFTA|GAMEAWARDS|VMA|AMA|BET|BRIT|TONY|CMA|ACM|MTV|PEOPLESCHOICE|BOOK|BOOKER|NOBEL|PULITZER|ANNIE|CANNES|VENICE|BERLIN)"),
    ("TIME Person of the Year", r"^KX(TIME|RANKLISTTIMEMAG)"),
    ("Super Bowl / halftime", r"^KX(FIRSTSUPERBOWLSONG|PERFORMSUPERBOWL|SBGUESTS|SBSETLISTS|SUPERBOWLHEADLINE|HALFTIMESHOW|SBPERFORM|SBADS|SBAD|SB[A-Z]*)"),
    ("Spotify charts", r"^KX(SPOTIFY|TOPARTIST|TOPMONTHLY|RANKLISTSONGSPOT|ARTISTSTREAMS|TOPALBUMSPOTIFY)"),
    ("Billboard charts", r"^KX(TOPSONG|TOPALBUM|RANKLIST1SONG|RANKLISTSONGTOP10|RANKLISTBB|BB|BILLBOARD|SONGSONCHART|TOP10BILLBOARD|TOPBBSPOTS|SONGCHART|1ALBUM|WEEKSNUM1|SWIFTWEEKSNUM1)"),
    ("Album sales", r"^KX(ALBUMSALES|ALBUMEQUIV|PUREALBUMS)"),
    ("YouTube views", r"^KXYT"),
    ("Netflix rankings", r"^KXNETFLIX"),
    ("App store rank", r"^KXAPPRANK"),
    ("Google search rank", r"^KXRANKLISTGOOGLE"),
    ("Reality TV winners/eliminations", r"^KX(SURVIVOR|LIUSA|LOVEISLAND|DWTS|DANCINGWITHTHESTARS|BIGBROTHER|TRAITORS|MRBEASTGAMES|BACHELOR|AMERICANIDOL|THEVOICE|DRAGRACE|MASTERCHEF)"),
    ("Eurovision / pageants", r"^KX(EUROVISION|MISSUNIVERSE|MISSAMERICA)"),
]


def kind(ticker):
    for name, rx in RULES:
        if re.search(rx, ticker):
            return name
    return "Other"


def scope():
    """Series in scope: category Entertainment, Culture or Social."""
    return [s for s in K.series_list() if s.get("category") in ("Entertainment", "Culture", "Social")]


if __name__ == "__main__":
    import collections
    v, n = collections.Counter(), collections.Counter()
    top = collections.defaultdict(list)
    for s in scope():
        k = kind(s["ticker"])
        v[k] += s["volume"] or 0
        n[k] += 1
        top[k].append((s["volume"] or 0, s["ticker"]))
    tot = sum(v.values())
    for k, x in v.most_common():
        t = sorted(top[k], reverse=True)[:6]
        print(f"{k:34} {n[k]:5} series  ${x / 1e6:8.1f}M  {100 * x / tot:5.1f}%   " + ", ".join(f"{b}" for a, b in t))
