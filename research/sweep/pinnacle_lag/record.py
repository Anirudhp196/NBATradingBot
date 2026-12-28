"""Pinnacle vs Kalshi lag recorder (research helper pinnacle_lag, 2026-12-25 Christmas NBA + NFL slate).

Question: when Pinnacle moves its line, does Kalshi follow late, and would buying on Kalshi right after a Pinnacle move
have paid? This records both venues side by side for tonight's games; analyze.py answers the question.

Pinnacle (guest.api.arcadia.pinnacle.com, unofficial, no key): every keyless endpoint is a Cloudflare-cached copy,
`Cache-Control: public, max-age=905`, so a copy can be up to ~15 minutes old (uncached lookups such as /matchups/{id}
answer 401 without a key; no key is used here). Each copy is stamped with its true time, `gen` = time received - `Age`,
and each URL is read again only when its copy expires (and never more often than every 10 s), so Pinnacle sees about
one request per URL per 15 minutes. Several natural URLs carry the same game (league straight markets, the sport's live
straight markets, the matchup's related straight markets), each with its own cache phase, so a game gets a fresh
Pinnacle snapshot every few minutes. Kalshi (public REST, via research/sweep/common.py pacing): the game-winner order
books every ~12 s, spread and total top of book from the series market lists.

Output: research/sweep/pinnacle_lag/data_YYYYMMDD.jsonl (ET date), one JSON line per reading per game:
  {"kind": "kal", "game", "t", "ml": {ticker: {"t", "bid", "bsz", "ask", "asz", "bids", "asks"}},
   "lst": {ticker: [bid, ask, bid_size, ask_size, last, volume]}, "lst_t",
   "spr": {ticker: [team, strike, bid, ask, bid_size, ask_size, volume]}, "tot": {ticker: [strike, bid, ask, ...]}}
  {"kind": "pin", "game", "url", "mid" (Pinnacle matchup id), "live", "recv", "age", "gen", "max_age", "date",
   "lastmod", "ml": [p_home_novig, price_home, price_away, limit, version],
   "spr": {home_points: [p_home_novig, price_home, price_away, alt]}, "tot": {points: [p_over_novig, po, pu, alt]}}
  {"kind": "game", ...} once per game (teams, tickers, start), {"kind": "note", ...} for events.

Stops by itself when every game's Kalshi winner markets have left the open list (3 cycles in a row), at 02:00 ET, on a
STOP file in this folder, or if Pinnacle starts refusing (403/429 three times). Reads only; never sends an order.
Run from the project folder: python3 research/sweep/pinnacle_lag/record.py [--minutes N]
"""
import datetime as dt
import email.utils
import gzip
import json
import os
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import common as K  # noqa: E402

PIN_HOST = "guest.api.arcadia.pinnacle.com"
PIN = f"https://{PIN_HOST}/0.1"
K.GAP[PIN_HOST] = 2.0                      # at least 2 s between Pinnacle requests, across all processes
MIN_URL_GAP = 10.0                         # never read one Pinnacle URL more often than this
ET = ZoneInfo("America/New_York")
KAL_EVERY = 12.0                           # seconds between Kalshi cycles
STOP_FILE = os.path.join(HERE, "STOP")

NBA = {"ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets", "CHA": "Charlotte Hornets",
       "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers", "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets",
       "DET": "Detroit Pistons", "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
       "LAC": "Los Angeles Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies", "MIA": "Miami Heat",
       "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves", "NOP": "New Orleans Pelicans",
       "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder", "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers",
       "PHX": "Phoenix Suns", "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs",
       "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards"}
NFL = {"ARI": "Arizona Cardinals", "ATL": "Atlanta Falcons", "BAL": "Baltimore Ravens", "BUF": "Buffalo Bills",
       "CAR": "Carolina Panthers", "CHI": "Chicago Bears", "CIN": "Cincinnati Bengals", "CLE": "Cleveland Browns",
       "DAL": "Dallas Cowboys", "DEN": "Denver Broncos", "DET": "Detroit Lions", "GB": "Green Bay Packers",
       "HOU": "Houston Texans", "IND": "Indianapolis Colts", "JAC": "Jacksonville Jaguars",
       "KC": "Kansas City Chiefs", "LV": "Las Vegas Raiders", "LAC": "Los Angeles Chargers",
       "LAR": "Los Angeles Rams", "MIA": "Miami Dolphins", "MIN": "Minnesota Vikings", "NE": "New England Patriots",
       "NO": "New Orleans Saints", "NYG": "New York Giants", "NYJ": "New York Jets", "PHI": "Philadelphia Eagles",
       "PIT": "Pittsburgh Steelers", "SF": "San Francisco 49ers", "SEA": "Seattle Seahawks",
       "TB": "Tampa Bay Buccaneers", "TEN": "Tennessee Titans", "WAS": "Washington Commanders"}
SPORTS = {
    "nba": dict(teams=NBA, game="KXNBAGAME", spread="KXNBASPREAD", total="KXNBATOTAL", league=487, sport=4),
    "nfl": dict(teams=NFL, game="KXNFLGAME", spread="KXNFLSPREAD", total="KXNFLTOTAL", league=889, sport=15),
}

_wlock = threading.Lock()
_out = None
stop_evt = threading.Event()
state = dict(games={}, idmap={}, pin_urls={}, refusals=0, stats=dict(pin_reads=0, pin_new=0, pin_fresh=0, kal_cycles=0,
                                                                         kal_errors=0, pin_errors=0))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def write(rec):
    with _wlock:
        _out.write(json.dumps(rec, separators=(",", ":")) + "\n")
        _out.flush()


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- games (from Kalshi's winner markets)

def discover(day):
    """Tonight's games: Kalshi winner events dated `day` (e.g. 26DEC25) in each sport."""
    games = {}
    for sport, cfg in SPORTS.items():
        d = K.kalshi("/markets", ttl=0, series_ticker=cfg["game"], status="open", limit=1000)
        evs = {}
        for m in d.get("markets", []):
            if m["event_ticker"].split("-")[1].startswith(day):
                evs.setdefault(m["event_ticker"], []).append(m)
        for ev, ms in evs.items():
            if len(ms) != 2:
                continue
            ab = [m["ticker"].rsplit("-", 1)[1] for m in ms]
            rest = ev.split("-")[1][len(day):]
            if rest == ab[0] + ab[1]:
                away, home = ab
            elif rest == ab[1] + ab[0]:
                home, away = ab
            else:
                log("cannot split", ev, ab)
                continue
            if home not in cfg["teams"] or away not in cfg["teams"]:
                log("unknown team", ev, home, away)
                continue
            suffix = ev.split("-", 1)[1]
            games[ev] = dict(game=ev, sport=sport, home=home, away=away, home_name=cfg["teams"][home],
                             away_name=cfg["teams"][away], ml_home=f"{ev}-{home}", ml_away=f"{ev}-{away}",
                             spread_event=f"{cfg['spread']}-{suffix}", total_event=f"{cfg['total']}-{suffix}",
                             occurrence=ms[0].get("occurrence_datetime"), exp=ms[0].get("expected_expiration_time"),
                             missing=0, done=False, start=None)
    return games


# ---------------------------------------------------------------- Pinnacle

def american_dec(a):
    a = float(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def novig(a, b):
    ia, ib = 1 / american_dec(a), 1 / american_dec(b)
    return ia / (ia + ib)


def pin_fetch(path):
    """(data, headers) from Pinnacle; pacing shared through common.py's lock file."""
    K._pace(PIN_HOST)
    req = urllib.request.Request(PIN + path, headers={"User-Agent": K.UA, "Accept": "application/json",
                                                      "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30, context=K._CTX) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw), {k.lower(): v for k, v in r.headers.items()}


def map_matchups(mus):
    """Matchup ids of tonight's games (pre-game and live), by team names and start date."""
    new = 0
    by_names = {(g["home_name"], g["away_name"]): g for g in state["games"].values()}
    for u in mus:
        if u.get("type") != "matchup" or u.get("units") not in (None, "Regular"):
            continue
        parts = {p.get("alignment"): p.get("name") for p in u.get("participants", [])}
        g = by_names.get((parts.get("home"), parts.get("away")))
        if not g:
            continue
        st = u.get("startTime")
        if st:
            sdt = dt.datetime.fromisoformat(st.replace("Z", "+00:00"))
            if abs(sdt.timestamp() - time.time()) > 14 * 3600:
                continue                                    # same teams on another day
            if not u.get("parentId") and not g["start"]:
                g["start"] = st
        if u["id"] not in state["idmap"]:
            state["idmap"][u["id"]] = dict(game=g["game"], live=bool(u.get("parentId")) or bool(u.get("isLive")),
                                           parent=u.get("parentId"))
            new += 1
            log("mapped Pinnacle matchup", u["id"], g["game"], "live" if state["idmap"][u["id"]]["live"] else "pre",
                "parent", u.get("parentId"))
            add_url(f"/matchups/{u['id']}/markets/related/straight", "st")
    return new


def parse_straight(mks):
    """{matchupId: {"ml", "spr", "tot"}} for mapped matchups, full game (period 0) only."""
    out = {}
    unknown = set()
    for m in mks:
        mid = m.get("matchupId")
        if m.get("period") != 0:
            continue
        if mid not in state["idmap"]:
            unknown.add(mid)
            continue
        if m.get("status") not in (None, "open"):
            continue
        pr = {p.get("designation"): p for p in m.get("prices", [])}
        o = out.setdefault(mid, {"ml": None, "spr": {}, "tot": {}})
        alt = 1 if m.get("isAlternate") else 0
        try:
            if m["type"] == "moneyline" and "home" in pr and "away" in pr and "draw" not in pr:
                lim = (m.get("limits") or [{}])[0].get("amount")
                o["ml"] = [round(novig(pr["home"]["price"], pr["away"]["price"]), 5), pr["home"]["price"],
                           pr["away"]["price"], lim, m.get("version")]
            elif m["type"] == "spread" and "home" in pr and "away" in pr:
                h = float(pr["home"]["points"])
                o["spr"][f"{h:g}"] = [round(novig(pr["home"]["price"], pr["away"]["price"]), 5), pr["home"]["price"],
                                      pr["away"]["price"], alt]
            elif m["type"] == "total" and "over" in pr and "under" in pr:
                t = float(pr["over"]["points"])
                o["tot"][f"{t:g}"] = [round(novig(pr["over"]["price"], pr["under"]["price"]), 5), pr["over"]["price"],
                                      pr["under"]["price"], alt]
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    return out, unknown


def add_url(path, kind):
    if path not in state["pin_urls"]:
        state["pin_urls"][path] = dict(kind=kind, next=0.0, last=0.0, gen=None, fails=0, empties=0, dead=False)


def pin_loop():
    for s, cfg in SPORTS.items():
        if any(g["sport"] == s for g in state["games"].values()):
            add_url(f"/leagues/{cfg['league']}/matchups", "mu")
            add_url(f"/sports/{cfg['sport']}/matchups/live", "mu")
            add_url(f"/leagues/{cfg['league']}/markets/straight", "st")
            add_url(f"/sports/{cfg['sport']}/markets/live/straight", "st")
    while not stop_evt.is_set():
        now = time.time()
        live_urls = {p: u for p, u in state["pin_urls"].items() if not u["dead"]}
        if not live_urls:
            stop_evt.wait(5)
            continue
        # matchup lists first so new live matchups map before their markets are read
        path, u = min(live_urls.items(), key=lambda kv: (kv[1]["next"], kv[1]["kind"] != "mu"))
        if u["next"] > now:
            stop_evt.wait(min(2.0, u["next"] - now))
            continue
        try:
            data, h = pin_fetch(path)
        except urllib.error.HTTPError as e:
            state["stats"]["pin_errors"] += 1
            u["last"] = time.time()
            if e.code in (403, 429):
                state["refusals"] += 1
                log("Pinnacle refused", e.code, path, "refusals", state["refusals"])
                write(dict(kind="note", t=time.time(), note=f"pinnacle {e.code} on {path}"))
                if state["refusals"] >= 3:
                    log("Pinnacle refused 3 times: stopping")
                    write(dict(kind="note", t=time.time(), note="pinnacle refused 3 times, recorder stopped"))
                    stop_evt.set()
                    break
                for v in state["pin_urls"].values():
                    v["next"] = max(v["next"], time.time() + 300 * state["refusals"])
            elif e.code in (401, 404) and u["kind"] == "st" and path.startswith("/matchups/"):
                u["dead"] = True
                log("dropping", path, e.code)
            else:
                u["fails"] += 1
                u["next"] = time.time() + min(900, 30 * 2 ** u["fails"])
                log("Pinnacle error", e.code, path)
                if e.code in (401, 404) and u["fails"] >= 3:
                    u["dead"] = True                      # this URL refuses keyless reads: leave it alone
                    log("dropping (refused 3 times)", path)
                    if not any(not v["dead"] for v in state["pin_urls"].values() if v["kind"] == "st"):
                        log("every Pinnacle market URL refuses: stopping")
                        write(dict(kind="note", t=time.time(), note="pinnacle market URLs all refuse, stopped"))
                        stop_evt.set()
                        break
            continue
        except Exception as e:  # network, JSON
            state["stats"]["pin_errors"] += 1
            u["fails"] += 1
            u["last"] = time.time()
            u["next"] = time.time() + min(900, 30 * 2 ** u["fails"])
            log("Pinnacle error", repr(e)[:200], path)
            continue
        recv = time.time()
        u["fails"] = 0
        state["stats"]["pin_reads"] += 1
        age = int(h.get("age") or 0)
        max_age = 900
        for part in (h.get("cache-control") or "").split(","):
            part = part.strip()
            if part.startswith("max-age="):
                try:
                    max_age = int(part.split("=")[1])
                except ValueError:
                    pass
        date_srv = h.get("date")
        try:
            date_ts = email.utils.parsedate_to_datetime(date_srv).timestamp() if date_srv else None
        except (TypeError, ValueError):
            date_ts = None
        gen = recv - age
        u["last"] = recv
        u["next"] = max(recv + MIN_URL_GAP, recv + (max_age - age) + 1.0)
        if age <= 15:
            state["stats"]["pin_fresh"] += 1
        same = u["gen"] is not None and abs(u["gen"] - gen) < 2.5
        u["gen"] = gen
        if same:
            continue
        state["stats"]["pin_new"] += 1
        if u["kind"] == "mu":
            map_matchups(data if isinstance(data, list) else [])
            continue
        if not isinstance(data, list):
            continue
        parsed, unknown = parse_straight(data)
        if path.startswith("/matchups/") and not parsed:
            u["empties"] += 1
            if u["empties"] >= 2:
                u["dead"] = True
                log("dropping (no markets twice)", path)
        for mid, o in parsed.items():
            info = state["idmap"][mid]
            g = state["games"].get(info["game"])
            if not g or g["done"]:
                continue
            write(dict(kind="pin", game=info["game"], url=path, mid=mid, live=info["live"], recv=round(recv, 3),
                       age=age, gen=round(gen, 3), max_age=max_age, date=date_ts, lastmod=h.get("last-modified"),
                       cf=h.get("cf-cache-status"), ml=o["ml"], spr=o["spr"], tot=o["tot"]))


# ---------------------------------------------------------------- Kalshi

def book(ticker):
    t0 = time.time()
    ob = K.kalshi(f"/markets/{ticker}/orderbook", ttl=0)
    b = ob.get("orderbook_fp") or ob.get("orderbook") or {}
    yes = b.get("yes_dollars") or []
    no = b.get("no_dollars") or []
    bids = [[float(p), float(s)] for p, s in reversed(yes[-3:])]
    asks = [[round(1 - float(p), 4), float(s)] for p, s in reversed(no[-3:])]
    # stamped on arrival: the request waits its turn in common.py's shared pacing (often 1-3 s) and the HTTP round trip
    # itself takes ~0.06 s, so the arrival time is the closer one
    return dict(t=round(time.time(), 3), wait=round(time.time() - t0, 2), bid=bids[0][0] if bids else None, bsz=bids[0][1] if bids else None,
                ask=asks[0][0] if asks else None, asz=asks[0][1] if asks else None, bids=bids, asks=asks)


def series_open(series):
    t0 = time.time()
    d = K.kalshi("/markets", ttl=0, series_ticker=series, status="open", limit=1000)
    return d.get("markets", []), round(time.time(), 3)


def is_live(g):
    if any(v["game"] == g["game"] and v["live"] for v in state["idmap"].values()):
        return True
    if g.get("start"):
        st = dt.datetime.fromisoformat(g["start"].replace("Z", "+00:00")).timestamp()
        return time.time() >= st - 300
    return False


def kal_cycle(n):
    """One Kalshi pass. The pacing in common.py is shared by ten helpers, so each request waits its turn (~1-3 s):
    live games' winner books every cycle, pre-game books and spread/total lists every 3rd (on different cycles),
    winner lists (for the finish check and a list-vs-book comparison) every 6th. Only the home team's winner book is read: the away
    side is bought as NO on it (NO ask = 1 - YES bid)."""
    games = [g for g in state["games"].values() if not g["done"]]
    sports = sorted({g["sport"] for g in games})
    lists = {}
    keys = (["spread", "total"] if n % 3 == 0 else []) + (["game"] if n % 6 == 1 else [])
    for s in sports:
        for key in keys:
            ser = SPORTS[s][key]
            try:
                lists[ser] = series_open(ser)
            except Exception as e:
                state["stats"]["kal_errors"] += 1
                log("Kalshi list error", ser, repr(e)[:200])
    for g in games:
        cfg = SPORTS[g["sport"]]
        live = is_live(g)
        rec = dict(kind="kal", game=g["game"], t=round(time.time(), 3), live=live, ml={})
        if live or n % 3 == 1:
            tk = g["ml_home"]
            try:
                rec["ml"][tk] = book(tk)
            except Exception as e:
                state["stats"]["kal_errors"] += 1
                log("Kalshi book error", tk, repr(e)[:200])
        gl = lists.get(cfg["game"])
        if gl is not None:
            ms, lt = gl
            ours = {m["ticker"]: m for m in ms if m["event_ticker"] == g["game"]}
            rec["lst_t"] = lt
            rec["lst"] = {tk: [fnum(m.get("yes_bid_dollars")), fnum(m.get("yes_ask_dollars")),
                               fnum(m.get("yes_bid_size_fp")), fnum(m.get("yes_ask_size_fp")),
                               fnum(m.get("last_price_dollars")), fnum(m.get("volume_fp"))] for tk, m in ours.items()}
            if g["ml_home"] in ours or g["ml_away"] in ours:
                g["missing"] = 0
            else:
                g["missing"] += 1
                if g["missing"] >= 3:
                    g["done"] = True
                    log("game finished (winner markets left the open list):", g["game"])
                    write(dict(kind="note", t=time.time(), game=g["game"], note="finished"))
        for key, field in (("spread", "spr"), ("total", "tot")):
            sl = lists.get(cfg[key])
            if sl is None:
                continue
            ms, lt = sl
            ev = g["spread_event"] if key == "spread" else g["total_event"]
            d = {}
            for m in ms:
                if m["event_ticker"] != ev:
                    continue
                bid, ask = fnum(m.get("yes_bid_dollars")), fnum(m.get("yes_ask_dollars"))
                if bid is None or ask is None or (bid <= 0.01 and ask <= 0.03) or (bid >= 0.97 and ask >= 0.99):
                    continue                                  # dead lines: nothing to learn
                row = [fnum(m.get("floor_strike")), bid, ask, fnum(m.get("yes_bid_size_fp")),
                       fnum(m.get("yes_ask_size_fp")), fnum(m.get("volume_fp"))]
                if key == "spread":
                    team = m["ticker"].rsplit("-", 1)[1].rstrip("0123456789")
                    row = [team] + row
                d[m["ticker"]] = row
            rec[field] = d
            rec[field + "_t"] = lt
        if rec["ml"] or len(rec) > 6:
            write(rec)


def kal_loop():
    n = 0
    while not stop_evt.is_set():
        t0 = time.time()
        try:
            kal_cycle(n)
            n += 1
            state["stats"]["kal_cycles"] += 1
        except Exception:
            state["stats"]["kal_errors"] += 1
            log("Kalshi cycle error", traceback.format_exc()[-400:])
        if all(g["done"] for g in state["games"].values()):
            log("all games finished")
            write(dict(kind="note", t=time.time(), note="all games finished"))
            stop_evt.set()
            break
        stop_evt.wait(max(1.0, KAL_EVERY - (time.time() - t0)))


# ---------------------------------------------------------------- main

def main():
    global _out
    minutes = None
    if "--minutes" in sys.argv:
        minutes = float(sys.argv[sys.argv.index("--minutes") + 1])
    now_et = dt.datetime.now(ET)
    # the slate's ET date (before 06:00 ET it is still last night's slate)
    slate = (now_et - dt.timedelta(hours=6)).date()
    day = slate.strftime("%y%b%d").upper()
    hard_stop = dt.datetime.combine(slate + dt.timedelta(days=1), dt.time(2, 0), ET).timestamp()
    if minutes:
        hard_stop = min(hard_stop, time.time() + 60 * minutes)
    path = os.path.join(HERE, f"data_{slate.strftime('%Y%m%d')}.jsonl")
    _out = open(path, "a")
    with open(os.path.join(HERE, "record.pid"), "w") as f:
        f.write(str(os.getpid()))
    state["games"] = discover(day)
    log("slate", day, "games:", ", ".join(f"{g['game']} ({g['away']}@{g['home']})" for g in state["games"].values()))
    log("writing", path, "hard stop", dt.datetime.fromtimestamp(hard_stop, ET).strftime("%Y-%m-%d %H:%M ET"))
    for g in state["games"].values():
        write(dict(kind="game", t=time.time(), **{k: v for k, v in g.items() if k not in ("missing", "done")}))
    if not state["games"]:
        log("no games tonight")
        return
    threads = [threading.Thread(target=pin_loop, daemon=True, name="pin"),
               threading.Thread(target=kal_loop, daemon=True, name="kal")]
    for th in threads:
        th.start()
    last_stat = time.time()
    while not stop_evt.is_set():
        if os.path.exists(STOP_FILE):
            log("STOP file found")
            write(dict(kind="note", t=time.time(), note="STOP file"))
            stop_evt.set()
            break
        if time.time() >= hard_stop:
            log("hard stop time reached")
            write(dict(kind="note", t=time.time(), note="hard stop"))
            stop_evt.set()
            break
        if time.time() - last_stat > 300:
            last_stat = time.time()
            st = state["stats"]
            fresh = {p: round(time.time() - u["gen"]) for p, u in state["pin_urls"].items() if u["gen"] and not u["dead"]}
            log("stats", json.dumps(st), "active games", sum(not g["done"] for g in state["games"].values()),
                "pin copy ages", json.dumps(fresh))
            for g in state["games"].values():
                if g.get("start") and "start_logged" not in g:
                    g["start_logged"] = True
                    write(dict(kind="note", t=time.time(), game=g["game"], note="pinnacle start", start=g["start"]))
        stop_evt.wait(2)
    for th in threads:
        th.join(timeout=60)
    log("stopped; stats", json.dumps(state["stats"]))
    _out.close()


if __name__ == "__main__":
    main()
