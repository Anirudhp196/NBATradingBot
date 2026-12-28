"""Paper forward tests of the three leads the 2026-12-25 sweep left (CLAUDE.md §3, research/sweep/). Reads Kalshi's
public market data only, with no key; nothing in this module can send an order (tested).

  rt      Rotten Tomatoes (KXRT): 7 days before the event's close, NO at the ask on every strike whose YES mid is
          45-80c (research/sweep/entertainment: +33% over 163 films, +27% on the 2024-25 films held out).
  trump   Trump live-event mentions: 1 h before the milestone's scheduled start, NO at the ask on every word, and a
          resting NO bid at the best NO bid beside it (research/sweep/mentions: +6.8% at the ask over 127 events).
  ncaamb  College basketball game winners (KXNCAAMBGAME): 1 h before Kalshi's start (expected expiration - 3 h), YES at
          the ask on a 95-99c favourite (research/sweep/sports_lines: +2.2% over 260 games).

Each buy is $10 in whole contracts, walked through the book at that moment, with Kalshi's taker fee 0.07·C·p·(1−p)
rounded up per order; the contracts at the best ask and within 2c are kept, so the size on offer is measured too.
Spread at most 6c, as in the backtests. Settled from Kalshi's result. An entry the loop reaches more than `late_s`
after its time (Mac asleep, loop stopped) is recorded as missed, not priced late. Files in data/leads/: state.json
(events and trades), loop.log, PID, STOP."""
import datetime as dt
import json
import math
import os
import random
import statistics as st
import time
import urllib.parse

from . import config as C
from .net import get_json

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DIR = os.path.join(DATA, "leads")
STATE = os.path.join(DIR, "state.json")
STOP = os.path.join(DIR, "STOP")
PIDFILE = os.path.join(DIR, "PID")
LEADS = ("rt", "trump", "ncaamb")
NAMES = {"rt": "Rotten Tomatoes NO, 7 days out", "trump": "Trump mentions NO, 1 h before",
         "ncaamb": "College basketball 95-99c favourites, 1 h before"}


def cfg():
    return C.LEADS


def ts(s):
    if not s:
        return None
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


class Reader:
    """GETs from Kalshi's public API, at least `gap` seconds apart. Reads only."""

    def __init__(self, gap=None):
        self.gap = cfg()["gap_s"] if gap is None else gap
        self.last = 0.0

    def __call__(self, path, **params):
        q = {k: v for k, v in params.items() if v is not None}
        url = KALSHI + path + ("?" + urllib.parse.urlencode(q) if q else "")
        wait = self.last + self.gap - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            return get_json(url, ttl=0)
        finally:
            self.last = time.time()


# --- prices -----------------------------------------------------------------------------------------------------

def book(ob):
    """Best YES bid and ask from Kalshi's order book (resting bids per side, each at its own side's price)."""
    o = (ob or {}).get("orderbook_fp") or (ob or {}).get("orderbook") or {}
    yes = [(float(p), float(z)) for p, z in (o.get("yes_dollars") or o.get("yes") or []) if float(z) > 0]
    no = [(float(p), float(z)) for p, z in (o.get("no_dollars") or o.get("no") or []) if float(z) > 0]
    yb = max(yes)[0] if yes else None
    nb = max(no)[0] if no else None
    return {"yes": yes, "no": no, "yes_bid": yb, "yes_ask": round(1 - nb, 4) if nb is not None else None}


def asks(b, side):
    """Offers to buy `side`, cheapest first: a YES offer is a NO bid at 1 - p, and the other way round."""
    lv = b["no"] if side == "yes" else b["yes"]
    return sorted((round(1 - p, 4), z) for p, z in lv)


def fee(rate, n, p):
    """Kalshi's fee for an order of n contracts at p: rate·n·p·(1−p), rounded up to the cent."""
    return math.ceil(round(rate * n * p * (1 - p) * 100, 6)) / 100 if n else 0.0


def buy(b, side, stake=None, rate=None):
    """A taker buy of `side` for about `stake` dollars in whole contracts, walking the book."""
    L = cfg()
    stake = L["stake"] if stake is None else stake
    rate = L["taker_fee"] if rate is None else rate
    a = asks(b, side)
    if not a:
        return None
    top = a[0][0]
    want = int(stake // top) if top > 0 else 0
    got, cost = 0, 0.0
    for p, z in a:
        k = min(want - got, int(z))
        if k <= 0:
            continue
        got += k
        cost += k * p
        if got >= want:
            break
    avg = cost / got if got else None
    return {"price": top, "at_ask": round(sum(z for p, z in a if p <= top + 1e-9), 2),
            "within_2c": round(sum(z for p, z in a if p <= top + 0.02 + 1e-9), 2),
            "contracts": got, "short": want - got, "avg": round(avg, 4) if avg else None,
            "cost": round(cost, 4), "fee": fee(rate, got, avg) if got else 0.0}


def quote(b):
    if b["yes_bid"] is None or b["yes_ask"] is None:
        return None
    return {"yes_bid": b["yes_bid"], "yes_ask": b["yes_ask"], "mid": round((b["yes_bid"] + b["yes_ask"]) / 2, 4),
            "spread": round(b["yes_ask"] - b["yes_bid"], 4)}


# --- the three rules --------------------------------------------------------------------------------------------

def choose(lead, quotes):
    """Which markets of an event to buy, and which side. quotes: {ticker: quote or None}. Returns [(ticker, side)]."""
    L = cfg()
    ok = {t: q for t, q in quotes.items() if q and q["spread"] <= L["max_spread"] + 1e-9}
    if lead == "rt":
        R = L["rt"]
        return [(t, "no") for t, q in sorted(ok.items()) if R["mid_lo"] - 1e-9 <= q["mid"] <= R["mid_hi"] + 1e-9]
    if lead == "trump":
        return [(t, "no") for t in sorted(ok)]
    if lead == "ncaamb":
        R = L["ncaamb"]
        fav = [(q["yes_ask"], t) for t, q in ok.items() if R["ask_lo"] - 1e-9 <= q["yes_ask"] <= R["ask_hi"] + 1e-9]
        return [(max(fav)[1], "yes")] if fav else []
    raise ValueError(lead)


# --- state ------------------------------------------------------------------------------------------------------

def load(path=None):
    try:
        with open(path or STATE) as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s.setdefault("events", {})
    s.setdefault("trades", [])
    return s


def save(s, path=None):
    path = path or STATE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=0, separators=(",", ":"))
    os.replace(tmp, path)


def _markets(get, **params):
    out, cur = [], None
    for _ in range(20):
        d = get("/markets", limit=1000, cursor=cur, **params)
        out += d.get("markets", [])
        cur = d.get("cursor")
        if not cur or not d.get("markets"):
            break
    return out


def _start(lead, ev, ms, get, known):
    """When the event happens: rt the event's last close, trump the milestone's start, ncaamb expected expiration − 3 h."""
    L = cfg()
    if lead == "rt":
        return max(ts(m["close_time"]) for m in ms)
    if lead == "ncaamb":
        return min(ts(m["expected_expiration_time"]) for m in ms) - L["ncaamb"]["start_from_exp_s"]
    d = get("/milestones", related_event_ticker=ev, limit=5)
    for m in d.get("milestones", []):
        if m.get("start_date") and ev in (m.get("related_event_tickers", []) + m.get("primary_event_tickers", [])):
            return ts(m["start_date"])
    return known


def refresh(s, get, now, out=print):
    """List open events of each lead; add new ones with their entry time, and move pending ones if their time moved."""
    L = cfg()
    added = 0
    for lead in LEADS:
        R = L[lead]
        ms = []
        for ser in R["series"]:
            ms += _markets(get, series_ticker=ser, status="open")
        by = {}
        for m in ms:
            by.setdefault(m["event_ticker"], []).append(m)
        for ev, xs in by.items():
            e = s["events"].get(ev)
            if e and e["status"] != "pending":
                continue
            when = _start(lead, ev, xs, get, (e or {}).get("start"))
            if when is None:
                if not e:
                    s["events"][ev] = {"lead": lead, "event": ev, "start": None, "entry_at": None, "status": "pending",
                                       "why": "no scheduled start yet", "seen": now, "title": xs[0].get("title")}
                continue
            entry = when - R["before_s"]
            if not e:
                e = s["events"][ev] = {"lead": lead, "event": ev, "seen": now, "status": "pending",
                                       "title": xs[0].get("title")}
                added += 1
                if now - entry > L["late_s"]:
                    opened = min((ts(m.get("open_time")) or now) for m in xs)
                    e.update(status="missed", why="listed after its entry time" if opened > entry
                             else "its entry time passed before this test started")
            e.update(start=when, entry_at=entry, markets=len(xs))
            if e["status"] == "pending":
                e.pop("why", None)
    if added:
        out(f"{added} new events")
    return added


def due(s, now):
    return [e for e in s["events"].values() if e["status"] == "pending" and e.get("entry_at") and now >= e["entry_at"]]


def enter(s, e, get, now, out=print):
    """Price the event's open markets now and record the lead's paper buys."""
    L = cfg()
    if now - e["entry_at"] > L["late_s"]:
        e.update(status="missed", why=f"reached {now - e['entry_at']:.0f} s after its entry time (Mac asleep or loop stopped)")
        out(f"{e['lead']} {e['event']}: missed ({e['why']})")
        return []
    ms = _markets(get, event_ticker=e["event"], status="open")
    books, quotes, info = {}, {}, {m["ticker"]: m for m in ms}
    for m in ms:
        books[m["ticker"]] = b = book(get(f"/markets/{m['ticker']}/orderbook"))
        quotes[m["ticker"]] = quote(b)
    picks = choose(e["lead"], quotes)
    rows = []
    for t, side in picks:
        b, q, m = books[t], quotes[t], info[t]
        f = buy(b, side)
        if not f or not f["contracts"]:
            continue
        r = {"id": f"{e['lead']}:{t}:{side}", "lead": e["lead"], "event": e["event"], "ticker": t, "side": side,
             "label": m.get("yes_sub_title") or m.get("subtitle"), "t": round(now, 1), "entry_at": e["entry_at"],
             "late_s": round(now - e["entry_at"], 1), "start": e.get("start"), "close": ts(m.get("close_time")),
             **q, **f}
        if e["lead"] == "trump":
            r["longshot"] = f["price"] >= L["trump"]["longshot_no"] - 1e-9
            rp = round(1 - q["yes_ask"], 4)                       # best NO bid
            n = int(L["stake"] // rp) if rp > 0 else 0
            r["rest"] = {"px": rp, "contracts": n, "cost": round(n * rp, 4), "fee": fee(L["maker_fee"], n, rp)}
        rows.append(r)
    have = {x["id"] for x in s["trades"]}
    rows = [r for r in rows if r["id"] not in have]
    s["trades"] += rows
    e.update(status="entered", entered_at=round(now, 1), quoted=sum(1 for q in quotes.values() if q), markets=len(ms),
             trades=len(rows))
    out(f"{e['lead']} {e['event']} ({e.get('title') or ''}): {len(rows)} paper buys of {len(ms)} markets, "
        f"{now - e['entry_at']:.0f} s after the entry time")
    return rows


def _through(get, r, upto):
    """Did a later trade print strictly above the YES ask we saw (so a NO bid at 1 − that ask was passed)?"""
    a = r["yes_ask"]
    cur, touched = None, False
    for _ in range(10):
        d = get("/markets/trades", ticker=r["ticker"], min_ts=int(r["t"]), max_ts=int(upto) if upto else None,
                limit=1000, cursor=cur)
        for x in d.get("trades", []):
            p = float(x.get("yes_price_dollars") or 0)
            if p > a + 1e-9:
                return "through"
            touched = touched or p >= a - 1e-9
        cur = d.get("cursor")
        if not cur or not d.get("trades"):
            break
    return "touched" if touched else "no"


def settle(s, get, now, out=print):
    """Score trades whose markets Kalshi has settled."""
    open_ = [r for r in s["trades"] if r.get("result") is None]
    n = 0
    for i in range(0, len(open_), 20):
        chunk = open_[i:i + 20]
        d = get("/markets", tickers=",".join(r["ticker"] for r in chunk))
        got = {m["ticker"]: m for m in d.get("markets", [])}
        for r in chunk:
            m = got.get(r["ticker"])
            if not m or m.get("status") not in ("settled", "finalized") or m.get("settlement_value_dollars") in (None, ""):
                continue
            v = float(m["settlement_value_dollars"])              # what a YES contract paid
            pay = r["contracts"] * (v if r["side"] == "yes" else 1 - v)
            r.update(result=m.get("result") or f"{v:.2f}", value=v, payout=round(pay, 4),
                     pnl=round(pay - r["cost"] - r["fee"], 4), settled_at=round(now, 1))
            if r.get("rest"):
                fill = _through(get, r, ts(m.get("close_time")))
                k = r["rest"]
                k["fill"] = fill
                if fill == "through":
                    kp = k["contracts"] * (1 - v)
                    k["pnl"] = round(kp - k["cost"] - k["fee"], 4)
            n += 1
    if n:
        out(f"settled {n} paper buys")
    return n


# --- report -----------------------------------------------------------------------------------------------------

def _boot(rows, key="pnl", cost="cost", fee_="fee", reps=1000, seed=7):
    """90% range of the return, resampling whole events."""
    by = {}
    for r in rows:
        by.setdefault(r["event"], []).append(r)
    evs = list(by)
    if len(evs) < 5:
        return None
    rnd = random.Random(seed)
    out = []
    for _ in range(reps):
        pick = [by[rnd.choice(evs)] for _ in evs]
        c = sum(x[cost] + x[fee_] for g in pick for x in g)
        if c:
            out.append(sum(x[key] for g in pick for x in g) / c)
    out.sort()
    return [round(out[int(0.05 * len(out))], 4), round(out[int(0.95 * len(out)) - 1], 4)] if out else None


def _block(rows):
    done = [r for r in rows if r.get("pnl") is not None]
    c = sum(r["cost"] + r["fee"] for r in done)
    return {"trades": len(rows), "events": len({r["event"] for r in rows}), "settled": len(done),
            "won": sum(1 for r in done if r["payout"] > 0),
            "priced_to_win": round(sum(r["price"] for r in done), 2),
            "mid_expected": round(sum(r["mid"] if r["side"] == "yes" else 1 - r["mid"] for r in done), 2),
            "cost": round(c, 2), "pnl": round(sum(r["pnl"] for r in done), 2),
            "roi": round(sum(r["pnl"] for r in done) / c, 4) if c else None, "range90": _boot(done),
            "median_within_2c": st.median([r["within_2c"] for r in rows]) if rows else None,
            "short": sum(1 for r in rows if r.get("short"))}


def summary(s, now=None):
    now = now or time.time()
    out = {}
    for lead in LEADS:
        evs = [e for e in s["events"].values() if e["lead"] == lead]
        rows = [r for r in s["trades"] if r["lead"] == lead]
        nxt = sorted(e["entry_at"] for e in evs if e["status"] == "pending" and e.get("entry_at"))
        b = {"events_seen": len(evs), "entered": sum(1 for e in evs if e["status"] == "entered"),
             "missed": sum(1 for e in evs if e["status"] == "missed"),
             "pending": sum(1 for e in evs if e["status"] == "pending"),
             "next_entry": nxt[0] if nxt else None, "all": _block(rows)}
        if lead == "trump":
            b["longshots"] = _block([r for r in rows if r.get("longshot")])
            rest = [r for r in rows if (r.get("rest") or {}).get("fill")]
            filled = [r for r in rest if r["rest"]["fill"] == "through"]
            c = sum(r["rest"]["cost"] + r["rest"]["fee"] for r in filled)
            b["resting"] = {"checked": len(rest), "filled_through": len(filled),
                            "pnl": round(sum(r["rest"]["pnl"] for r in filled), 2),
                            "roi": round(sum(r["rest"]["pnl"] for r in filled) / c, 4) if c else None}
        out[lead] = b
    return out


def _et(t):
    return dt.datetime.fromtimestamp(t, dt.timezone(dt.timedelta(hours=-5))).strftime("%m-%d %H:%M ET") if t else "-"


def text(s, now=None):
    sm = summary(s, now)
    lines = []
    for lead in LEADS:
        b = sm[lead]
        a = b["all"]
        lines.append(f"{NAMES[lead]}: {b['entered']} events entered, {b['missed']} missed, {b['pending']} waiting "
                     f"(next entry {_et(b['next_entry'])})")
        if a["trades"]:
            rng = f" [90%: {a['range90'][0]:+.0%}, {a['range90'][1]:+.0%}]" if a["range90"] else ""
            roi = f"{a['roi']:+.1%}" if a["roi"] is not None else "-"
            lines.append(f"  {a['trades']} paper buys in {a['events']} events; settled {a['settled']}: won {a['won']} "
                         f"(priced to win {a['priced_to_win']}), ${a['pnl']:+.2f} on ${a['cost']:.2f}, {roi}{rng}; "
                         f"median {a['median_within_2c']} contracts within 2c of the ask")
        if lead == "trump" and a["trades"]:
            ls, rs = b["longshots"], b["resting"]
            lines.append(f"  words priced NO 80c+: {ls['trades']} buys, settled {ls['settled']}, ${ls['pnl']:+.2f}"
                         + (f", {ls['roi']:+.1%}" if ls["roi"] is not None else ""))
            lines.append(f"  resting NO bids: {rs['filled_through']} of {rs['checked']} passed by a later trade, "
                         f"${rs['pnl']:+.2f}" + (f", {rs['roi']:+.1%}" if rs["roi"] is not None else ""))
    return "\n".join(lines)


# --- loop -------------------------------------------------------------------------------------------------------

def loop_pid():
    try:
        with open(PIDFILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    import subprocess
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return pid if "leads" in cmd else None


def run(max_seconds=None, out=print, get=None, clock=time.time, sleep=time.sleep, path=None):
    L = cfg()
    get = get or Reader()
    os.makedirs(os.path.dirname(path or STATE), exist_ok=True)
    if path is None:
        with open(PIDFILE, "w") as f:
            f.write(str(os.getpid()))
    s = load(path)
    t0 = clock()
    last_list = last_settle = -1e18
    out(f"leads: started; {len(s['events'])} events and {len(s['trades'])} paper buys on file")
    try:
        while not os.path.exists(STOP):
            now = clock()
            if max_seconds is not None and now - t0 >= max_seconds:
                break
            changed = False
            if now - last_list >= L["list_every_s"]:
                try:
                    refresh(s, get, now, out)
                    last_list = now
                except Exception as x:                       # Kalshi down or refusing: try again in 2 minutes
                    out(f"listing failed: {x!r}")
                    last_list = now - L["list_every_s"] + 120
                changed = True
            for e in due(s, now):
                try:
                    enter(s, e, get, clock(), out)
                except Exception as x:
                    out(f"{e['lead']} {e['event']}: pricing failed: {x!r}")
                changed = True
            if now - last_settle >= L["settle_every_s"]:
                try:
                    settle(s, get, now, out)
                    last_settle = now
                except Exception as x:
                    out(f"settle failed: {x!r}")
                    last_settle = now - L["settle_every_s"] + 300
                changed = True
            if changed:
                save(s, path)
            for _ in range(int(L["every_s"])):              # a STOP file is seen within a second
                if os.path.exists(STOP):
                    break
                sleep(1)
    finally:
        save(s, path)
        if path is None and os.path.exists(PIDFILE):
            os.remove(PIDFILE)
        out("leads: stopped")
    return s
