"""Sports lines on Kalshi and Polymarket US side by side (owner's request 2026-12-28, after a video on "steam chasing":
one venue moves a line and the other takes a few seconds to follow; does the slow price pay?).

What it watches: college basketball and NBA games listed on both venues, from 30 h before the start to 4 h after:
the game winner and, for spreads and totals, the lines both venues list with the same number (the 2 of each nearest
50c on Kalshi). Both books are held live, from the same WebSocket feeds as the fast crypto recorder (Kalshi's
orderbook_delta channel and Polymarket US's market-data channel), and checked every 0.1 s.

Prices are compared in Polymarket's terms: its YES ("long") side of a market. Kalshi's matching market is either the
same proposition (winner; total over; the long team's spread) or its opposite (Polymarket "away +12.5" is Kalshi
"home wins by over 12.5" lost), in which case Kalshi's book is flipped.

The paper buy (only Polymarket US is tradable for the owner; Kalshi is a price source): when Polymarket's offer for a
side, plus its API taker fee, sits at least 2 points under Kalshi's mid for that side, with Kalshi's spread at most
3c and at least 5 shares on offer. One per line and side per 5 minutes. Each records Polymarket's book for that side
at the signal and 0.25 to 30 s later (an immediate-or-cancel $10 order at the signal's offer + 1c is filled from it),
Kalshi's mid 10 s, 1 min and 5 min later (what the shares were worth then), what each venue did in the 5 s / 30 s /
2 min before (did Kalshi move and Polymarket not: the "steam" case), and, from Kalshi's result, whether it won.
Every stretch in which the rule held is kept too (how long it lasted, which venue moved to end it).

Reads only. The feeds can send only market-data subscriptions (crossfast's classes); REST is public GETs; nothing here
imports order code (tested). Files in data/lines/: pairs.json (every pair watched, with its mapping), trades.json
(paper buys), episodes.jsonl, moves_YYYYMMDD.jsonl (each change of either venue's best prices on a pair, gzipped
after the UTC day), loop.log, PID, STOP.
"""
import collections
import datetime as dt
import difflib
import json
import os
import random
import re
import subprocess
import threading
import time
from statistics import median

from . import config as C
from . import crossfast as F
from . import crossfollow as X
from .kalshi import BASE as KALSHI
from .net import DATA, get_json

DIR = os.path.join(DATA, "lines")
STOP = os.path.join(DIR, "STOP")
PIDFILE = os.path.join(DIR, "PID")
PAIRS = os.path.join(DIR, "pairs.json")
TRADES = os.path.join(DIR, "trades.json")
EPISODES = os.path.join(DIR, "episodes.jsonl")
LATEST = os.path.join(DIR, "latest.json")
LOG = os.path.join(DIR, "loop.log")
PM = C.POLYMARKET_US_GATEWAY
ML, SPREAD, TOTAL = "basketball_team_full_game_winner", "basketball_team_full_game_spread", "basketball_team_full_game_total"
try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:                                   # no tz database: Eastern standard time (the season's winter months)
    ET = dt.timezone(dt.timedelta(hours=-5))


def cfg():
    return C.LINES


def _ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def fee(p, rate=None):
    return (cfg()["fee"] if rate is None else rate) * p * (1 - p)


# ---------- matching the two venues' games and lines ----------
def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("'", "").replace("\u2019", "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def name_score(a, b):
    """1 for the same name; 0.95 when one is the other plus words ("new orleans pelicans" / "new orleans");
    else difflib's ratio."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a.startswith(b + " ") or b.startswith(a + " "):
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


def team_score(pm_team, k_name):
    return max([name_score(pm_team.get(f), k_name) for f in ("name", "safeName") if pm_team.get(f)] or [0.0])


def _kmid(m):
    try:
        b, a = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 0)
    except ValueError:
        return None
    return round((b + a) / 2, 4) if b > 0 and a > 0 else None


def _k_markets(series):
    out, cur = [], None
    for _ in range(20):
        d = get_json(f"{KALSHI}/markets?series_ticker={series}&status=open&limit=1000" + (f"&cursor={cur}" if cur else ""),
                     ttl=cfg()["list_every_s"] - 60)
        out += d.get("markets", [])
        cur = d.get("cursor")
        if not cur:
            return out
        time.sleep(0.4)
    return out


def kalshi_games(prefix, L=None):
    """Kalshi's open games of a league: {event suffix: {start, teams {code: {name, tk, mid}}, spread [...], total [...]}}.
    The game, spread and total events of one game share the suffix (KXNBAGAME-26DEC28GSWPHX, KXNBASPREAD-26DEC28GSWPHX)."""
    L = L or cfg()
    games = {}
    for m in _k_markets(prefix + "GAME"):
        suf = m["event_ticker"].split("-", 1)[1]
        g = games.setdefault(suf, {"suf": suf, "start": _ts(m["expected_expiration_time"]) - L["start_from_exp_s"],
                                   "teams": {}, "spread": [], "total": []})
        g["teams"][m["ticker"].rsplit("-", 1)[1]] = {"name": m.get("yes_sub_title") or "", "tk": m["ticker"], "mid": _kmid(m)}
    for kind in ("spread", "total"):
        time.sleep(0.4)
        for m in _k_markets(prefix + kind.upper()):
            g = games.get(m["event_ticker"].split("-", 1)[1])
            if g is None or m.get("floor_strike") is None:
                continue
            row = {"tk": m["ticker"], "line": float(m["floor_strike"]), "mid": _kmid(m)}
            if kind == "spread":                     # ...-TTU60: "Texas Tech wins by over 59.5"
                row["team"] = re.sub(r"\d+$", "", m["ticker"].rsplit("-", 1)[1])
            g[kind].append(row)
    return games


def pm_events(league, L=None):
    L = L or cfg()
    out = []
    for off in range(0, 2000, 50):
        evs = get_json(f"{PM}/v2/leagues/{league}/events?limit=50&offset={off}", ttl=L["list_every_s"] - 60).get("events", [])
        out += evs
        if len(evs) < 50:
            break
        time.sleep(0.2)
    return out


def _sides(m):
    ss = m.get("marketSides") or []
    return next((s for s in ss if s.get("long")), None), next((s for s in ss if not s.get("long")), None)


def match_games(pm_evs, kgames, L=None):
    """[(Polymarket event, its winner market, Kalshi game, Kalshi code of Polymarket's long team, the other code)].
    Same start within match_within_s, then the team pairing with the best name score; taken only when the best game
    scores 0.5+ on average with one team at 0.8+, and beats the next game at that time by 0.15+."""
    L = L or cfg()
    out, used = [], set()
    for e in pm_evs:
        ml = next((m for m in e.get("markets") or [] if m.get("sportsMarketType") == ML and not m.get("closed")), None)
        if not ml or not e.get("startTime"):
            continue
        lo, sh = _sides(ml)
        if not lo or not sh or not lo.get("team") or not sh.get("team"):
            continue
        st, cands = _ts(e["startTime"]), []
        for g in kgames.values():
            if abs(g["start"] - st) > L["match_within_s"] or len(g["teams"]) != 2:
                continue
            (c1, t1), (c2, t2) = g["teams"].items()
            a = (team_score(lo["team"], t1["name"]), team_score(sh["team"], t2["name"]))
            b = (team_score(lo["team"], t2["name"]), team_score(sh["team"], t1["name"]))
            s, codes = (a, (c1, c2)) if sum(a) >= sum(b) else (b, (c2, c1))
            cands.append((sum(s) / 2, max(s), g, codes))
        cands.sort(key=lambda c: -c[0])
        if not cands or cands[0][0] < 0.5 or cands[0][1] < 0.8:
            continue
        if len(cands) > 1 and cands[1][0] > cands[0][0] - 0.15:
            continue
        g = cands[0][2]
        if g["suf"] in used:
            continue
        used.add(g["suf"])
        out.append((e, ml, g, *cands[0][3]))
    return out


def pairs_for(league, e, ml, g, long_code, short_code, detail, L=None):
    """The pairs of one matched game: the winner, then up to lines_per_type spreads and totals that both venues list
    at the same number, those with Kalshi's mid nearest 50c first. flip: Polymarket's long side is Kalshi's NO."""
    L = L or cfg()
    st = _ts(e["startTime"])
    lo, _ = _sides(ml)
    base = {"game": e["slug"], "league": league, "start": st, "title": e.get("title") or e["slug"]}
    _, sh = _sides(ml)
    out = [dict(base, id=f"{e['slug']}:ml", kind="ml", k=g["teams"][long_code]["tk"], pm=ml["slug"], flip=False,
                label=f"{lo['team'].get('name')} to win", label_short=f"{sh['team'].get('name')} to win", line=None,
                kmid=g["teams"][long_code]["mid"])]
    names = {norm(lo["team"].get("name")): long_code}
    names[norm(sh["team"].get("name"))] = short_code
    found = {"spread": [], "total": []}
    for m in detail or []:
        if m.get("closed") or m.get("line") is None:
            continue
        mlo, msh = _sides(m)
        if not mlo:
            continue
        line = float(m["line"])
        if m.get("sportsMarketType") == SPREAD:
            code = names.get(norm((mlo.get("team") or {}).get("name")))
            if not code:
                continue
            # Polymarket: the long team covers `line`. Kalshi: `team` wins by over its line.
            for ks in g["spread"]:
                if ks["team"] == code and abs(line + ks["line"]) < 1e-6:
                    flip = False                     # long team -L = long team wins by over L
                elif ks["team"] != code and ks["team"] in g["teams"] and abs(line - ks["line"]) < 1e-6:
                    flip = True                      # long team +L = the other team does not win by over L
                else:
                    continue
                found["spread"].append(dict(base, id=f"{m['slug']}", kind="spread", k=ks["tk"], pm=m["slug"], flip=flip,
                                            label=f"{mlo['team'].get('name')} {mlo.get('description')}",
                                            label_short=f"{((msh or {}).get('team') or {}).get('name')} {(msh or {}).get('description')}",
                                            line=line, kmid=ks["mid"]))
        elif m.get("sportsMarketType") == TOTAL and norm(mlo.get("description")) == "over":
            for kt in g["total"]:
                if abs(line - kt["line"]) < 1e-6:
                    found["total"].append(dict(base, id=m["slug"], kind="total", k=kt["tk"], pm=m["slug"], flip=False,
                                               label=f"Over {line:g}", label_short=f"Under {line:g}", line=line,
                                               kmid=kt["mid"]))
    for kind in ("spread", "total"):
        rows = [r for r in found[kind] if r["kmid"] is not None]
        rows.sort(key=lambda r: abs(r["kmid"] - 0.5))
        seen = set()
        for r in rows:
            if r["id"] not in seen and len(seen) < L["lines_per_type"]:
                seen.add(r["id"])
                out.append(r)
    return out


def listing(now=None, out=print, L=None):
    """Every pair to watch now: {id: pair}, plus counts for the log."""
    L = L or cfg()
    now = time.time() if now is None else now
    pairs, notes = {}, {}
    for league, prefix in L["leagues"].items():
        kg = kalshi_games(prefix, L)
        evs = [e for e in pm_events(league, L)
               if e.get("startTime") and -L["after_s"] <= _ts(e["startTime"]) - now <= L["ahead_s"]]
        matched = match_games(evs, {k: g for k, g in kg.items() if -L["after_s"] <= g["start"] - now <= L["ahead_s"]}, L)
        n_pairs = 0
        for e, ml, g, lc, sc in matched:
            detail = None
            if g["spread"] or g["total"]:
                try:
                    d = get_json(f"{PM}/v1/events/slug/{e['slug']}", ttl=L["detail_ttl_s"])
                    detail = d.get("event", d).get("markets") or []
                except Exception as ex:
                    out(f"{time.strftime('%H:%M:%S')} lines: no detail for {e['slug']} ({type(ex).__name__})")
                time.sleep(0.1)
            for p in pairs_for(league, e, ml, g, lc, sc, detail, L):
                if len(pairs) < L["max_pairs"]:
                    pairs[p["id"]] = p
                    n_pairs += 1
        notes[league] = {"pm_games": len(evs), "k_games": sum(1 for g in kg.values() if -L["after_s"] <= g["start"] - now <= L["ahead_s"]),
                         "matched": len(matched), "pairs": n_pairs}
    return pairs, notes


# ---------- prices ----------
def quote(p, kb, pb):
    """Both books in Polymarket's long terms, or None. kb = KalshiFeed.top(), pb = PolymarketFeed.book()."""
    if not kb or not kb[1] or not pb:
        return None
    k = kb[1]
    if p["flip"]:
        kbid, kask, kbs, kas = round(1 - k["ask"], 4), round(1 - k["bid"], 4), k["ask_sz"], k["bid_sz"]
    else:
        kbid, kask, kbs, kas = k["bid"], k["ask"], k["bid_sz"], k["ask_sz"]
    lv = pb[1]
    pbid = lv["bids"][0] if lv["bids"] else (None, 0)
    pask = lv["offers"][0] if lv["offers"] else (None, 0)
    pmid = round((pbid[0] + pask[0]) / 2, 4) if pbid[0] is not None and pask[0] is not None else None
    return {"kb": kbid, "ka": kask, "kbs": kbs, "kas": kas, "kmid": round((kbid + kask) / 2, 4),
            "ksp": round(kask - kbid, 4), "pb": pbid[0], "pbs": pbid[1], "pa": pask[0], "pas": pask[1], "pmid": pmid,
            "lv": lv, "kt": kb[0], "pt": pb[0]}


def side_view(q, side):
    """(price to buy `side` on Polymarket, shares there, Kalshi's mid for that side, Polymarket's levels for it)."""
    if side == "long":
        return q["pa"], q["pas"], q["kmid"], X.side_levels(q["lv"], "up")
    px = round(1 - q["pb"], 4) if q["pb"] is not None else None
    return px, q["pbs"], round(1 - q["kmid"], 4), X.side_levels(q["lv"], "down")


def edge(q, side, L=None):
    """Kalshi's mid for the side minus Polymarket's offer and its fee, when the rule's other conditions hold."""
    L = L or cfg()
    px, sz, fair, _ = side_view(q, side)
    if px is None or q["ksp"] > L["k_max_spread"] + 1e-9 or not (L["min_px"] <= px <= L["max_px"]) or sz < L["min_shares"]:
        return None
    return round(fair - px - fee(px, L["fee"]), 4)


def fill(trade, d, L=None):
    """A $10 immediate-or-cancel buy at the signal's offer + limit_up, filled from Polymarket's book `d` s after the
    signal: {price, shares, cost, full} or None (book missing or nothing at the limit)."""
    L = L or cfg()
    c = (trade.get("caps") or {}).get(str(d))
    if not c or not c.get("lv"):
        return None
    lim = trade["px0"] + L["limit_up"] + 1e-9
    return X.fill([(p, q) for p, q in c["lv"] if p <= lim], L["stake"], L["fee"])


# ---------- the loop ----------
class PMFeed(F.PolymarketFeed):
    """crossfast's Polymarket feed with many markets per subscription: Polymarket refuses more than about 10
    subscriptions on one connection ("max subscriptions per connection reached", 2026-12-28), so slugs go out in
    groups of `batch`. A group is dropped once none of its slugs is wanted; when new slugs would need more than
    max_subs groups, or a slug still has no book 2 min after asking (at most every 10 min), every group is asked
    afresh. A slug that has had no book through two such rounds is given up and logged once."""
    ping_s, pong_alive = 5, True
    batch, max_subs, missing_s, rebuild_s = 100, 8, 120, 600

    def __init__(self, out=print, connect=None):
        super().__init__(out, connect)
        self._rebuilt, self._sub_t, self._tries, self.dead = 0.0, {}, {}, set()

    def _sync(self, ws, now=None):
        now = time.time() if now is None else now
        with self._lock:
            want = set(self._want) - self.dead
        for rid, (slugs, t) in list(self._subs.items()):
            if not slugs & want:                             # every game in it is over
                ws.send(json.dumps({"unsubscribe": {"requestId": rid}}))
                del self._subs[rid]
                for sl in slugs:
                    self.books.pop(sl, None)
                    self.delays.pop(sl, None)
                    self._sub_t.pop(sl, None)
        have = {sl for slugs, _ in self._subs.values() for sl in slugs}
        new = sorted(want - have)
        missing = [sl for sl in want & have if sl not in self.books and now - self._sub_t.get(sl, now) > self.missing_s]
        groups = -(-len(new) // self.batch)
        if (new and len(self._subs) + groups > self.max_subs) or (missing and now - self._rebuilt > self.rebuild_s):
            for sl in missing:
                self._tries[sl] = self._tries.get(sl, 0) + 1
                if self._tries[sl] > 2:
                    self.dead.add(sl)
                    self.out(f"{time.strftime('%H:%M:%S')} polymarket feed: no book for {sl}; given up")
            for rid in list(self._subs):
                ws.send(json.dumps({"unsubscribe": {"requestId": rid}}))
            self._subs, self._rebuilt = {}, now
            self.books.clear()
            self.delays.clear()
            new = sorted(want - self.dead)
        for i in range(0, len(new), self.batch):
            self._n += 1
            rid, part = f"md-{self._n}", new[i:i + self.batch]
            ws.send(json.dumps({"subscribe": {"requestId": rid, "subscriptionType": "SUBSCRIPTION_TYPE_MARKET_DATA",
                                              "marketSlugs": part}}))
            self._subs[rid] = (frozenset(part), now)
            for sl in part:
                self._sub_t[sl] = now


class KFeed(F.KalshiFeed):
    ping_s, pong_alive = 5, True


def loop_pid():
    try:
        with open(PIDFILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return pid if "lines" in cmd else None


def _append(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj, separators=(",", ":")) + "\n")


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


def load(path=None, default=None):
    try:
        with open(path or TRADES) as f:
            return json.load(f)
    except (OSError, ValueError):
        return [] if default is None else default


def results(tickers):
    out = {}
    tickers = sorted(set(tickers))
    for i in range(0, len(tickers), 20):
        d = get_json(f"{KALSHI}/markets?tickers={','.join(tickers[i:i + 20])}", tries=2)
        out.update({m["ticker"]: m.get("result") for m in d.get("markets", [])})
        time.sleep(0.4)
    return out


def settle(trades, fetch=None, now=None, L=None):
    """Mark trades whose game should be over: won (bool) from Kalshi's result of the paired market. Returns how many."""
    L = L or cfg()
    now = time.time() if now is None else now
    due = [t for t in trades if t.get("won") is None and now > t["start"] + L["settle_after_s"]]
    if not due:
        return 0
    res = (fetch or results)([t["k"] for t in due])
    n = 0
    for t in due:
        r = res.get(t["k"])
        if r not in ("yes", "no"):
            continue
        long_won = (r == "yes") != t["flip"]
        t["won"] = long_won if t["side"] == "long" else not long_won
        t["result"] = r
        n += 1
    return n


def run(max_seconds=None, out=print, feed=None, kfeed=None, lister=None):
    os.makedirs(DIR, exist_ok=True)
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    feeds = (feed or PMFeed(out), kfeed or KFeed(out))
    try:
        _loop(max_seconds, out, *feeds, lister or listing)
    finally:
        for f in feeds:
            f.halt = True
        try:
            with open(PIDFILE) as f:
                if f.read().strip() == str(os.getpid()):
                    os.remove(PIDFILE)
        except OSError:
            pass


def _move(hist, now, back, i):
    """Change of entry i (1 = Kalshi's mid, 2 = Polymarket's mid) over the last `back` seconds, or None."""
    if not hist or hist[-1][i] is None:
        return None
    then = next((h for h in reversed(hist) if h[0] <= now - back), None)
    if then is None or then[i] is None:
        return None
    return round(hist[-1][i] - then[i], 4)


def _loop(max_seconds, out, feed, kfeed, lister):
    L = cfg()
    for f in (feed, kfeed):
        if not f.is_alive():
            f.start()
    all_pairs = load(PAIRS, {})
    trades = load(TRADES, [])
    pairs, watched = {}, {}
    job, next_list, next_settle, next_watch = None, 0.0, time.time() + 60, 0.0
    hist = collections.defaultdict(collections.deque)         # pair -> (t, kalshi mid, polymarket mid) on each change
    last_px = {}                                              # pair -> best prices last written to moves
    eps, pending, last_trade = {}, [], {}
    last_day, fails, next_latest = None, 0, 0.0
    t_end = (time.time() + max_seconds) if max_seconds else None
    out(f"lines: Kalshi and Polymarket US, {', '.join(L['leagues'])}, every {L['tick_s']} s, paper only, reads only; "
        f"touch {STOP} to stop")

    def current(fd, now, resumed):
        last = getattr(fd, "last_msg", 0.0)
        return fd.connected and last >= resumed and now - last <= L["alive_s"]

    behind, behind_since = {}, time.time()     # line checks without a price because a feed ran late, by venue

    def end_ep(key, q, why, now):
        e = eps.pop(key)
        pid, side = key
        e.update(t1=round(now, 2), dur=round(now - e["t0"], 2), why=why)
        if q:
            px, _, fair, _ = side_view(q, side)
            e.update(px1=px, fair1=fair)
            if px is not None:
                e["closed_by"] = "pm" if abs(px - e["px0"]) > abs(fair - e["fair0"]) else "k"
        _append(EPISODES, e)

    last_tick, resumed = time.time(), 0.0
    while not os.path.exists(STOP) and (t_end is None or time.time() < t_end):
        tick = time.time()
        if tick - behind_since >= 600:
            if behind:
                out(f"{time.strftime('%H:%M:%S')} lines: last 10 min, {sum(behind.values())} line checks without a price "
                    f"because a feed ran over {L['max_delay_s']} s behind (" +
                    ", ".join(f"{v} {n}" for v, n in sorted(behind.items())) + ")")
                behind.clear()
            behind_since = tick
        if tick - last_tick > L["stall_s"]:
            resumed = tick
            out(f"{time.strftime('%H:%M:%S')} loop paused {tick - last_tick:.1f} s (Mac asleep?)")
        last_tick = tick
        try:
            # listing in a thread: Kalshi's and Polymarket's game lists and each game's lines take tens of seconds
            if job is None and tick >= next_list:
                job = {"done": False}

                def work(j=job):
                    try:
                        j["pairs"], j["notes"] = lister(time.time(), out, L)
                    except Exception as ex:
                        j["error"] = ex
                    j["done"] = True
                threading.Thread(target=work, daemon=True, name="lines-listing").start()
            if job is not None and job["done"]:
                if "error" in job:
                    out(f"{time.strftime('%H:%M:%S')} lines: listing failed ({type(job['error']).__name__}: "
                        f"{str(job['error'])[:160]}); trying again in 2 min")
                    next_list = tick + 120
                else:
                    pairs = job["pairs"]
                    for pid, p in pairs.items():
                        all_pairs[pid] = {k: v for k, v in p.items() if k != "kmid"}
                    _save(PAIRS, all_pairs)
                    n = job["notes"]
                    out(f"{time.strftime('%H:%M:%S')} lines: " + "; ".join(
                        f"{lg} {v['matched']} of {v['pm_games']} Polymarket games matched (Kalshi lists {v['k_games']}), "
                        f"{v['pairs']} lines" for lg, v in n.items()))
                    next_list, next_watch = tick + L["list_every_s"], 0.0
                job = None
            if tick >= next_watch:
                next_watch = tick + 1.0
                now = tick
                new = {pid: p for pid, p in pairs.items() if -L["after_s"] <= p["start"] - now <= L["ahead_s"]}
                if set(new) != set(watched):
                    for key in [k for k in eps if k[0] not in new]:
                        end_ep(key, None, "dropped", now)
                    watched = new
                    feed.watch(p["pm"] for p in watched.values())
                    kfeed.watch(p["k"] for p in watched.values())

            now = time.time()
            ok_p, ok_k = current(feed, now, resumed), current(kfeed, now, resumed)
            day = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y%m%d")
            if day != last_day:
                _compress_moves(day)
                last_day = day
            moves = os.path.join(DIR, f"moves_{day}.jsonl")
            snap = {} if now >= next_latest else None
            for pid, p in watched.items():
                # a feed running late shows old prices that still look current (2026-12-28, crypto recorders)
                late = [v for v, fd, key in (("kalshi", kfeed, p["k"]), ("polymarket", feed, p["pm"]))
                        if (F.feed_delay(fd, key, now) or 0) > L["max_delay_s"]]
                for v in late:
                    behind[v] = behind.get(v, 0) + 1
                q = quote(p, kfeed.top(p["k"], now), feed.book(p["pm"], now)) if ok_p and ok_k and not late else None
                if snap is not None:
                    snap[pid] = {k: q[k] for k in ("kb", "ka", "kmid", "ksp", "pb", "pa", "pmid", "pas", "pbs")} if q else None
                if q:
                    px = (q["kb"], q["ka"], q["pb"], q["pa"])
                    if last_px.get(pid) != px:
                        last_px[pid] = px
                        _append(moves, {"t": round(now, 2), "id": pid, "k": [q["kb"], q["ka"], q["kbs"], q["kas"]],
                                        "p": [q["pb"], q["pa"], q["pbs"], q["pas"]], "ka": round(now - q["kt"], 2),
                                        "pts": getattr(feed, "ts", {}).get(p["pm"])})
                        h = hist[pid]
                        h.append((now, q["kmid"], q["pmid"]))
                        while h and h[0][0] < now - L["history_s"]:
                            h.popleft()
                for side in ("long", "short"):
                    key = (pid, side)
                    e = edge(q, side, L) if q else None
                    hit = e is not None and e >= L["min_edge"] - 1e-9
                    if key in eps and not hit:
                        end_ep(key, q, "gap" if q else "book", now)
                    elif key in eps:
                        eps[key]["max_edge"] = max(eps[key]["max_edge"], e)
                    elif hit:
                        px, sz, fair, lv = side_view(q, side)
                        h = hist[pid]
                        sign = 1 if side == "long" else -1
                        mv = {f"{v}_{b}": (lambda m: round(sign * m, 4) if m is not None else None)(_move(h, now, b, i))
                              for v, i in (("k", 1), ("pm", 2)) for b in (5, 30, 120)}
                        eps[key] = {"id": pid, "side": side, "t0": round(now, 2), "edge0": e, "max_edge": e,
                                    "px0": px, "fair0": fair, **mv}
                        if now - last_trade.get(key, -1e18) >= L["cooldown_s"]:
                            last_trade[key] = now
                            local = dt.datetime.fromtimestamp(now, ET)
                            pending.append({
                                "tid": f"{pid}:{side}:{int(now * 1000)}", "id": pid, "game": p["game"], "title": p["title"],
                                "league": p["league"], "kind": p["kind"], "label": p["label"], "line": p["line"],
                                "k": p["k"], "pm": p["pm"], "flip": p["flip"], "start": p["start"], "side": side,
                                "bought": p["label"] if side == "long" else p.get("label_short") or f"against {p['label']}",
                                "t0": round(now, 3), "phase": "live" if now >= p["start"] else "pre",
                                "hour_et": local.hour, "edge0": e, "px0": px, "sz0": sz, "fair0": fair,
                                "ksp": q["ksp"], "k_age": round(now - q["kt"], 2), "pm_age": round(now - q["pt"], 2),
                                **mv, "caps": {}, "worth": {}, "won": None})
                # later prices for this pair's open paper buys
                for t in [t for t in pending if t["id"] == pid]:
                    ds = now - t["t0"]
                    for d in L["delays_s"]:
                        if str(d) not in t["caps"] and ds >= d - 1e-9:
                            if q:
                                px, sz, fair, lv = side_view(q, t["side"])
                                t["caps"][str(d)] = {"s": round(ds, 3), "lv": [list(x) for x in lv[:3]], "fair": fair}
                            else:
                                t["caps"][str(d)] = {"s": round(ds, 3), "lv": None, "fair": None}
                    for w in L["worth_s"]:
                        if str(w) not in t["worth"] and ds >= w - 1e-9:
                            t["worth"][str(w)] = side_view(q, t["side"])[2] if q else None
            if snap is not None:                   # for the UI: is it running, are both feeds up, what are the prices
                next_latest = now + 10
                _save(LATEST, {"t": round(now, 1), "pm_ok": ok_p, "k_ok": ok_k, "pm_connected": feed.connected,
                               "k_connected": kfeed.connected, "watched": len(watched), "pairs": snap,
                               "open_trades": len(pending), "open_stretches": len(eps)})
            done = [t for t in pending if len(t["caps"]) == len(L["delays_s"]) and len(t["worth"]) == len(L["worth_s"])]
            gone = [t for t in pending if t["id"] not in watched and t not in done]
            if done or gone:
                for t in gone:
                    for d in L["delays_s"]:
                        t["caps"].setdefault(str(d), {"s": None, "lv": None, "fair": None})
                    for w in L["worth_s"]:
                        t["worth"].setdefault(str(w), None)
                for t in done + gone:
                    pending.remove(t)
                    trades.append(t)
                _save(TRADES, trades)
            if now >= next_settle:
                next_settle = now + L["settle_every_s"]
                try:
                    if settle(trades, now=now, L=L):
                        _save(TRADES, trades)
                except Exception as ex:
                    out(f"{time.strftime('%H:%M:%S')} lines: settling failed ({type(ex).__name__}: {str(ex)[:120]})")
            fails = 0
        except Exception as ex:
            fails += 1
            if fails <= 3 or fails % 600 == 0:
                out(f"{time.strftime('%H:%M:%S')} lines: skipped a check ({fails}): {type(ex).__name__}: {str(ex)[:160]}")
        time.sleep(max(0.0, L["tick_s"] - (time.time() - tick)))
    now = time.time()                       # stretches still open at a stop are kept, cut short ("stop")
    for key in list(eps):
        end_ep(key, None, "stop", now)
    if pending:                             # paper buys still collecting later prices: kept with what they have
        for t in pending:
            t["cut"] = True
            for d in L["delays_s"]:
                t["caps"].setdefault(str(d), {"s": None, "lv": None, "fair": None})
            for w in L["worth_s"]:
                t["worth"].setdefault(str(w), None)
        trades += pending
        _save(TRADES, trades)
    out("lines: stopped")


def _compress_moves(today):
    import gzip
    import shutil
    for f in os.listdir(DIR):
        if f.startswith("moves_") and f.endswith(".jsonl") and f < f"moves_{today}.jsonl":
            src = os.path.join(DIR, f)
            with open(src, "rb") as a, gzip.open(src + ".gz", "wb") as b:
                shutil.copyfileobj(a, b)
            os.remove(src)


# ---------- report ----------
def _pnl(t, d, L, by="settled"):
    """(cost, value) of the $10 order filled `d` s after the signal, valued at the result or Kalshi's later mid."""
    f = fill(t, d, L)
    if not f:
        return None
    if by == "settled":
        if t.get("won") is None:
            return None
        return f["cost"], f["shares"] * (1.0 if t["won"] else 0.0)
    v = (t.get("worth") or {}).get(by)
    return (f["cost"], f["shares"] * v) if v is not None else None


def _range(rows, n=1000, seed=7):
    """90% range of total value / total cost, resampling whole games."""
    by = collections.defaultdict(list)
    for g, c, v in rows:
        by[g].append((c, v))
    games = list(by.values())
    if len(games) < 2:
        return None
    rnd, outs = random.Random(seed), []
    for _ in range(n):
        s = [rnd.choice(games) for _ in games]
        c = sum(x[0] for g in s for x in g)
        outs.append(sum(x[1] for g in s for x in g) / c - 1 if c else 0)
    outs.sort()
    return round(outs[int(0.05 * n)], 4), round(outs[int(0.95 * n) - 1], 4)


def _block(trades, d, L):
    """Fills at delay d: how many filled, money in, return at Kalshi's mid 1 min later, and at settlement."""
    f = [(t, fill(t, d, L)) for t in trades]
    filled = [(t, x) for t, x in f if x]
    out = {"n": len(trades), "filled": len(filled), "cost": round(sum(x["cost"] for _, x in filled), 2)}
    for by in ("60", "settled"):
        rows = [(t["game"], *r) for t, _ in filled for r in [_pnl(t, d, L, by)] if r]
        c = sum(r[1] for r in rows)
        out[by] = {"n": len(rows), "roi": round(sum(r[2] for r in rows) / c - 1, 4) if c else None,
                   "pnl": round(sum(r[2] - r[1] for r in rows), 2), "range": _range(rows)}
    if any(t.get("won") is not None for t, _ in filled):
        s = [t for t, _ in filled if t.get("won") is not None]
        out["won"], out["exp"] = sum(1 for t in s if t["won"]), round(sum(t["fair0"] for t in s), 1)
    return out


def summary(trades=None, episodes_path=None, L=None):
    L = L or cfg()
    trades = load() if trades is None else trades
    out = {"trades": len(trades), "settled": sum(1 for t in trades if t.get("won") is not None),
           "games": len({t["game"] for t in trades}),
           "by_delay": {str(d): _block(trades, d, L) for d in L["delays_s"] if d <= 5}}
    steam = lambda t: (t.get("k_30") or 0) >= 0.02 and abs(t.get("pm_30") or 0) < 0.01
    groups = {
        "steam (Kalshi moved 2+ pts toward the side in the 30 s before, Polymarket under 1)": [t for t in trades if steam(t)],
        "the rest": [t for t in trades if not steam(t)],
        "before the start": [t for t in trades if t["phase"] == "pre"],
        "in play": [t for t in trades if t["phase"] == "live"],
        "overnight 0-8 ET": [t for t in trades if t["hour_et"] < 8],
        "day 8-17 ET": [t for t in trades if 8 <= t["hour_et"] < 17],
        "evening 17-24 ET": [t for t in trades if t["hour_et"] >= 17],
        "edge 2-3 pts": [t for t in trades if t["edge0"] < 0.03],
        "edge 3-5 pts": [t for t in trades if 0.03 <= t["edge0"] < 0.05],
        "edge 5+ pts": [t for t in trades if t["edge0"] >= 0.05],
        **{f"{lg} {k}": [t for t in trades if t["league"] == lg and t["kind"] == k]
           for lg in L["leagues"] for k in ("ml", "spread", "total")},
    }
    out["groups"] = {k: _block(v, 0.5, L) for k, v in groups.items() if v}
    eps = []
    try:
        with open(episodes_path or EPISODES) as f:
            eps = [json.loads(x) for x in f]
    except OSError:
        pass
    if eps:
        durs = [e["dur"] for e in eps if e.get("why") == "gap"]
        out["episodes"] = {"n": len(eps), "ended_by_prices": len(durs),
                           "median_s": round(median(durs), 2) if durs else None,
                           **{f"{s}s+": round(sum(1 for x in durs if x >= s) / len(durs), 3) if durs else None
                              for s in (0.5, 1, 5, 30)},
                           "closed_by_pm": sum(1 for e in eps if e.get("closed_by") == "pm"),
                           "closed_by_k": sum(1 for e in eps if e.get("closed_by") == "k")}
    return out


def text(s=None, pairs=None):
    s = s or summary()
    pairs = load(PAIRS, {}) if pairs is None else pairs
    pct = lambda v: f"{v:+.1%}" if v is not None else "-"
    rng = lambda r: f"[{r[0]:+.0%}, {r[1]:+.0%}]" if r else ""
    lines = [f"Sports lines, Kalshi vs Polymarket US (paper): {len(pairs)} lines watched so far; {s['trades']} paper buys "
             f"in {s['games']} games, {s['settled']} settled"]
    if s.get("episodes"):
        e = s["episodes"]
        lines.append(f"Stretches where Polymarket sat 2+ pts under Kalshi after its fee: {e['n']}; median {e['median_s']} s; "
                     f"lasting 1 s+ {e['1s+']:.0%}, 5 s+ {e['5s+']:.0%}, 30 s+ {e['30s+']:.0%}; ended by Polymarket moving "
                     f"{e['closed_by_pm']}, by Kalshi {e['closed_by_k']}" if e["median_s"] is not None else
                     f"Stretches: {e['n']}, none ended yet by a price move")
    lines.append("$10 order at the signal's offer + 1c, arriving after:")
    lines.append(f"  {'delay':>6} {'filled':>9} {'$ in':>8} {'at Kalshi 1 min later':>24} {'settled':>22}")
    for d, b in s["by_delay"].items():
        st = b["settled"]
        w = f" won {b['won']} vs {b['exp']}" if "won" in b else ""
        lines.append(f"  {d + ' s':>6} {b['filled']:>4} of {b['n']:<4}{b['cost']:>8.0f} {pct(b['60']['roi']):>9} "
                     f"{rng(b['60']['range']):>14} {pct(st['roi']):>8} {rng(st['range']):>13}{w}")
    if s.get("groups"):
        lines.append("By kind of signal (order arriving 0.5 s after):")
        for k, b in s["groups"].items():
            lines.append(f"  {k:<84} {b['filled']:>4} of {b['n']:<4} 1 min {pct(b['60']['roi']):>7}  "
                         f"settled {pct(b['settled']['roi']):>7} (n {b['settled']['n']})")
    return "\n".join(lines)


# ---------- the UI's view (run.py /api/lines) ----------
def _compact(t, L):
    fills = {}
    for d in L["delays_s"]:
        if d > 5:
            continue
        f = fill(t, d, L)
        fills[str(d)] = round(f["cost"] / L["stake"], 2) if f else (0.0 if (t["caps"].get(str(d)) or {}).get("lv") else None)
    f = fill(t, 0.5, L)
    pnl = round(f["shares"] * (1.0 if t["won"] else 0.0) - f["cost"], 2) if f and t.get("won") is not None else None
    w = (t.get("worth") or {}).get("60")
    f = fill(t, 0, L)                       # worth: the shares at the signal's price, was it really cheap?
    return {"t0": t["t0"], "title": t["title"], "league": t["league"], "kind": t["kind"],
            "bought": t.get("bought") or (t["label"] if t["side"] == "long" else f"against {t['label']}"),
            "px0": t["px0"], "fair0": t["fair0"], "edge0": t["edge0"], "phase": t["phase"], "start": t["start"],
            "steam": (t.get("k_30") or 0) >= 0.02 and abs(t.get("pm_30") or 0) < 0.01, "fills": fills,
            "worth60": w, "worth60_roi": round(f["shares"] * w / f["cost"] - 1, 4) if f and w is not None and f["cost"] else None,
            "won": t.get("won"), "pnl": pnl}


def _log_tail(n=40):
    try:
        with open(LOG, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 20000))
            rows = f.read().decode("utf-8", "replace").splitlines()[-n:]
    except OSError:
        return []
    return rows


def view(now=None, L=None):
    """Everything the Sports lines tab shows. Settles here only while the loop is stopped (the loop owns the file)."""
    L = L or cfg()
    now = time.time() if now is None else now
    pid = loop_pid()
    trades, warning = load(), None
    if not pid:
        try:
            if settle(trades, now=now, L=L):
                _save(TRADES, trades)
        except Exception as ex:
            warning = f"Could not check Kalshi for results ({type(ex).__name__})."
    pairs, lat = load(PAIRS, {}), load(LATEST, {})
    prices = lat.get("pairs") or {}
    games = collections.OrderedDict()
    for p in sorted(pairs.values(), key=lambda p: (p["start"], p["game"])):
        if not (-L["after_s"] <= p["start"] - now <= L["ahead_s"]) or p["id"] not in prices:
            continue
        g = games.setdefault(p["game"], {"title": p["title"], "league": p["league"], "start": p["start"], "lines": []})
        g["lines"].append({"kind": p["kind"], "label": p["label"], "now": prices.get(p["id"])})
    log = _log_tail()
    listed = next((x for x in reversed(log) if "Polymarket games matched" in x), None)
    problems = [x for x in log[-12:] if any(w in x for w in ("failed", "skipped", "dropped", "error", "given up"))]
    return {"running": bool(pid), "summary": summary(trades, L=L), "latest": {k: v for k, v in lat.items() if k != "pairs"},
            "games": list(games.values()), "recent": [_compact(t, L) for t in trades[-40:]][::-1], "listed": listed,
            "problems": problems, "warning": warning,
            "config": {k: L[k] for k in ("min_edge", "k_max_spread", "min_px", "max_px", "min_shares", "fee", "stake",
                                         "limit_up", "cooldown_s", "delays_s", "ahead_s", "after_s", "lines_per_type")}}
