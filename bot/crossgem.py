"""Three venues side by side on the 15-minute crypto windows: Kalshi, Polymarket US and Gemini (owner's request
2026-12-25 ~16:40 ET: "add Gemini, and see if there are any possible arbitrage opportunities", and whether the
follow-Kalshi rule works between Gemini and Polymarket or Gemini and Kalshi: "is there enough liquidity for this to be
possible?"). Reads only. Gemini's market data is public (no account, no key); Kalshi's and Polymarket's books come from
the fast recorder's read-only feed classes (bot/crossfast.py) on connections of their own. Nothing here can send an
order.

Gemini (developer.gemini.com/prediction-markets, read 2026-12-25): event {COIN}15M{YYMMDDHHmm} (its close, UTC) with
one contract GEMI-{COIN}15M{...}-UP, YES = Up, 0.01 price and quantity steps. Its strike is the Lukka index
(LS-LRRR-XBTUSD etc.) at the window's start and it settles on Lukka at the close; Kalshi and Polymarket use CF
Benchmarks (60 one-second prices averaged). On 2026-12-25 16:15-16:30 ET the strikes were $49,434.96 (Gemini) and
$49,431.50 (Kalshi): the venues can settle differently when a coin ends within a few dollars of its start, the risk in
any cross-venue "arbitrage" with Gemini. WebSocket wss://ws.gemini.com, public streams {sym}@bookTicker (best bid and
ask with sizes, real time, E = Gemini's event time in ns) and {sym}@depth10@100ms (top 10 levels every 0.1 s, which
also serves as a heartbeat). Taker fee 0.07 x C x p x (1 - p) for contracts listed since 2026-03-18 (Kalshi 0.07,
Polymarket US API 0.0695); makers 0 until 2026-12-31.

Venues are k (Kalshi), p (Polymarket US), g (Gemini). Files in data/crypto_gem/:
- snapshots_YYYYMMDD.jsonl: one a second per coin: each venue's top 3 levels (YES space), which books were current,
  their ages, and Polymarket's and Gemini's feed delay (arrival minus the venue's own time stamp).
- gaps.jsonl: each stretch in which a pair of venues' mids sat `min_gap` 5+ pts apart (60-840 s left, both spreads
  <= 3c, both books current): its length, which venue moved to close it, and both sides' best offers (with sizes) on
  both venues and all three mids at the start and 0.1 / 0.25 / 0.5 / 1 / 2 / 5 s later.
- arbs.jsonl: each stretch in which buying Up on one venue and Down on another cost under $1 a pair after both taker
  fees (both books current): its length, the edge at the start and its best, the shares at the top of both legs, and
  the shares and dollars a buyer could have locked in walking the top 3 levels.
- windows.json: each window's tickers and strikes. `report()` reads results from the venues when it runs (cached in
  results.json).
"""
import collections
import datetime as dt
import json
import os
import socket
import threading
import time

from . import config as C
from . import crossfast as F
from . import crossfollow as X
from .net import DATA, get_json

DIR = os.path.join(DATA, "crypto_gem")
STOP = os.path.join(DIR, "STOP")
PIDFILE = os.path.join(DIR, "PID")
GAPS = os.path.join(DIR, "gaps.jsonl")
ARBS = os.path.join(DIR, "arbs.jsonl")
WINDOWS = os.path.join(DIR, "windows.json")
RESULTS = os.path.join(DIR, "results.json")
GEM_API = "https://api.gemini.com"
G_WS_HOST, G_WS_PATH = "ws.gemini.com", "/"
VENUES = ("k", "p", "g")
NAMES = {"k": "Kalshi", "p": "Polymarket", "g": "Gemini"}
PAIRS = (("k", "p"), ("k", "g"), ("g", "p"))


def cfg():
    return C.CROSS_GEM


def _iso(s):
    """Seconds since 1970 from an RFC 3339 time with any number of decimals (Polymarket's transactTime has 9)."""
    if not s:
        return None
    try:
        head, _, frac = str(s).rstrip("Z").partition(".")
        t = dt.datetime.strptime(head, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
        return t + (float("0." + frac) if frac else 0.0)
    except ValueError:
        return None


def fee(v, p):
    return cfg()["fees"][v] * p * (1 - p)


# ---------- Gemini: discovery and the public WebSocket ----------
def gem_event(coin, close):
    """The Gemini contract for the 15-minute window closing at `close`: {sym, strike} (strike None until Gemini has
    captured it), or None if Gemini lists no such window."""
    tag = dt.datetime.fromtimestamp(close, dt.timezone.utc).strftime("%y%m%d%H%M")
    try:
        e = get_json(f"{GEM_API}/v1/prediction-markets/events/{coin.upper()}15M{tag}", tries=2)
    except Exception:
        return None
    for c in e.get("contracts") or []:
        if c.get("instrumentSymbol"):
            s = (c.get("strike") or {}).get("value")
            return {"sym": c["instrumentSymbol"].upper(), "strike": float(s) if s else None,
                    "source": c.get("source") or e.get("source")}
    return None


def _g_connect():
    from .ws import WebSocket
    return WebSocket(G_WS_HOST, G_WS_PATH)


class GeminiFeed(threading.Thread):
    """Gemini's public book of each wanted contract: the best bid and ask (bookTicker, real time) over the top levels
    (depth10@100ms, every 0.1 s). book(sym) = (time the best prices last changed, {bids, offers} in YES space, top 3),
    or None without a current book. Reconnects with backoff. Subscribes to market data only; no key, no account."""

    def __init__(self, out=print, connect=None):
        super().__init__(daemon=True, name="gemini-feed")
        self.out, self._connect = out, connect or _g_connect
        self.connected, self.last_msg, self.halt = False, 0.0, False
        self._want, self._subs, self._lock, self._n = set(), set(), threading.Lock(), 0
        self.top, self.depth = {}, {}           # sym -> (t changed, bid, bid size, ask, ask size, E s); (t, bids, asks)
        self.lags = collections.deque(maxlen=500)   # arrival minus Gemini's event time, for changes of the best prices
        self.lag_at = 0.0                           # arrival of the latest of them

    def watch(self, syms):
        with self._lock:
            self._want = {s.upper() for s in syms}

    def book(self, sym, now=None, n=3):
        now = time.time() if now is None else now
        sym = sym.upper()
        d, t = self.depth.get(sym), self.top.get(sym)
        if not self.connected or now - self.last_msg > 5 or not t or not d or now - d[0] > 2:
            return None
        _, bid, bsz, ask, asz, _ = t
        bids = ([[bid, bsz]] if bid is not None else []) + [l for l in d[1] if bid is not None and l[0] < bid - 1e-9]
        offers = ([[ask, asz]] if ask is not None else []) + [l for l in d[2] if ask is not None and l[0] > ask + 1e-9]
        return t[0], {"bids": bids[:n], "offers": offers[:n]}

    def handle(self, text, now=None):
        now = time.time() if now is None else now
        self.last_msg = now
        try:
            d = json.loads(text)
        except ValueError:
            return
        num = lambda x: float(x) if x not in (None, "") else None
        if "s" in d and "b" in d and "a" in d:                       # bookTicker
            sym = d["s"].upper()
            bid, ask = num(d.get("b")), num(d.get("a"))
            new = (bid, num(d.get("B")) or 0.0, ask, num(d.get("A")) or 0.0)
            old = self.top.get(sym)
            e = (d.get("E") or 0) / 1e9
            if old is None or old[1:5] != new:
                if old is not None and e:
                    self.lags.append(round(now - e, 4))
                    self.lag_at = now
                self.top[sym] = (now,) + new + (e,)
        elif "symbol" in d and "bids" in d:                          # depth10@100ms
            lv = lambda xs: [[float(p), float(q)] for p, q in xs]
            self.depth[d["symbol"].upper()] = (now, lv(d.get("bids") or []), lv(d.get("asks") or []))
        elif d.get("status") not in (None, 200):
            self.out(f"{time.strftime('%H:%M:%S')} gemini feed: {str(d)[:200]}")

    def _sync(self, ws):
        with self._lock:
            want = set(self._want)
        drop, add = self._subs - want, want - self._subs
        streams = lambda ss: [f"{s}@{k}" for s in sorted(ss) for k in ("bookTicker", "depth10@100ms")]
        if drop:
            self._n += 1
            ws.send(json.dumps({"method": "UNSUBSCRIBE", "params": streams(drop), "id": self._n}))
            for s in drop:
                self.top.pop(s, None)
                self.depth.pop(s, None)
        if add:
            self._n += 1
            ws.send(json.dumps({"method": "SUBSCRIBE", "params": streams(add), "id": self._n}))
        self._subs = (self._subs - drop) | add

    def run(self):
        backoff = 1
        while not self.halt:
            ws = None
            try:
                ws = self._connect()
                ws.settimeout(1)
                self._subs, self.connected, backoff = set(), True, 1
                self.last_msg = last_ping = time.time()
                self.out(f"{time.strftime('%H:%M:%S')} gemini feed connected")
                while not self.halt:
                    self._sync(ws)
                    if time.time() - last_ping > 20:
                        ws.ping()
                        last_ping = time.time()
                    try:
                        msg = ws.recv()
                    except (socket.timeout, TimeoutError):
                        if time.time() - self.last_msg > 10:      # depth10@100ms speaks ten times a second
                            raise ConnectionError("no message for 10 s")
                        continue
                    if msg is not None:
                        self.handle(msg)
            except Exception as e:
                if not self.halt:
                    self.out(f"{time.strftime('%H:%M:%S')} gemini feed dropped ({type(e).__name__}: {str(e)[:120]}); "
                             f"reconnecting in {backoff} s")
            finally:
                self.connected = False
                self.top.clear()
                self.depth.clear()
                if ws:
                    ws.close()
            if not self.halt:
                time.sleep(backoff)
                backoff = min(60, backoff * 2)


# ---------- prices from a book in YES space ----------
def quote(b):
    """{bid, bid_sz, ask, ask_sz, mid, spread} from a {bids, offers} book; missing sides are None."""
    bid = b["bids"][0] if b and b["bids"] else None
    ask = b["offers"][0] if b and b["offers"] else None
    q = {"bid": bid[0] if bid else None, "bid_sz": bid[1] if bid else 0.0,
         "ask": ask[0] if ask else None, "ask_sz": ask[1] if ask else 0.0}
    both = bid is not None and ask is not None
    q["mid"] = round((bid[0] + ask[0]) / 2, 4) if both else None
    q["spread"] = round(ask[0] - bid[0], 4) if both else None
    return q


def arb(up_book, a, down_book, b):
    """Buy Up on venue a (its YES offers) and Down on venue b (1 - its YES bids), taker fees on both legs.
    Returns (edge per pair at the top, shares at the top, shares and dollars locked walking both books while each
    further pair still costs under $1)."""
    ups = [list(x) for x in (up_book or {}).get("offers") or []]
    downs = [[round(1 - p, 4), q] for p, q in (down_book or {}).get("bids") or []]
    if not ups or not downs:
        return None
    edge = lambda u, d: 1 - (u + fee(a, u) + d + fee(b, d))
    top_edge, top_sz = round(edge(ups[0][0], downs[0][0]), 4), min(ups[0][1], downs[0][1])
    shares = dollars = 0.0
    i = j = 0
    while i < len(ups) and j < len(downs):
        e = edge(ups[i][0], downs[j][0])
        if e <= 0:
            break
        q = min(ups[i][1], downs[j][1])
        shares, dollars = shares + q, dollars + q * e
        ups[i][1] -= q
        downs[j][1] -= q
        i += ups[i][1] <= 1e-9
        j += downs[j][1] <= 1e-9
    return top_edge, round(top_sz, 2), round(shares, 2), round(dollars, 4)


# ---------- the recorder ----------
def loop_pid():
    try:
        with open(PIDFILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    import subprocess
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return pid if "crypto" in cmd and "gem" in cmd else None


def _append(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj, separators=(",", ":")) + "\n")


def load_windows(path=None):
    try:
        with open(path or WINDOWS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


def run(max_seconds=None, out=print, kal=None, feed=None, kfeed=None, gfeed=None):
    os.makedirs(DIR, exist_ok=True)
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    feeds = (feed or F.PolymarketFeed(out), kfeed or F.KalshiFeed(out), gfeed or GeminiFeed(out))
    try:
        _loop(max_seconds, out, kal or F.ReadOnlyKalshi(), *feeds)
    finally:
        for f in feeds:
            f.halt = True
        try:
            with open(PIDFILE) as f:
                if f.read().strip() == str(os.getpid()):
                    os.remove(PIDFILE)
        except OSError:
            pass


def _loop(max_seconds, out, kal, feed, kfeed, gfeed):
    L = cfg()
    for f in (feed, kfeed, gfeed):
        if not f.is_alive():
            f.start()
    coins = list(C.CROSS_FAST["coins"])
    wins, next_look, last_snap = {}, {c: 0.0 for c in coins}, {c: 0.0 for c in coins}
    windows = load_windows()
    gaps, arbs, caps = {}, {}, []          # open gap and arb stretches; gap records waiting for their later prices
    last_day, fails = None, {c: 0 for c in coins}
    t_end = (time.time() + max_seconds) if max_seconds else None
    out(f"crypto gem: {', '.join(c.upper() for c in coins)} on Kalshi, Polymarket and Gemini every {L['tick_s']} s, "
        f"reads only; touch {STOP} to stop")

    behind, behind_since = {}, time.time()      # books refused because their feed ran late, by venue

    def books_now(win, now, resumed):
        out_b, cur = {}, {}
        k, p = kfeed.levels(win["tk"], now=now), feed.book(win["slug"], now)
        g = gfeed.book(win["gsym"], now) if win.get("gsym") else None
        g_lags = getattr(gfeed, "lags", None)
        for v, fd, bk in (("k", kfeed, k), ("p", feed, p), ("g", gfeed, g)):
            last = getattr(fd, "last_msg", 0.0)
            ok = bk is not None and fd.connected and last >= resumed and now - last <= L["fresh_s"]
            if v == "k" and ok:
                ok = now - bk[0] <= L["max_k_age_s"]
            if ok:          # a feed running late shows old prices that still look current (2026-12-28)
                d = (F.feed_delay(kfeed, win["tk"], now) if v == "k" else F.feed_delay(feed, win["slug"], now)
                     if v == "p" else (g_lags[-1] if g_lags and now - getattr(gfeed, "lag_at", now)
                                       <= L.get("delay_hold_s", 5.0) else None))
                if d is not None and d > L["max_delay_s"]:
                    ok = False
                    behind[v] = behind.get(v, 0) + 1
            out_b[v] = bk
            cur[v] = ok
        return out_b, cur

    def end_gap(key, rec, q, why, now):
        a, b = key[1]
        rec.update(t1=round(now, 3), dur=round(now - rec["t0"], 3), why=why,
                   a1=q[a]["mid"] if q.get(a) else None, b1=q[b]["mid"] if q.get(b) else None)
        if rec["a1"] is not None and rec["b1"] is not None:
            rec["closed_by"] = a if abs(rec["a1"] - rec["a0"]) > abs(rec["b1"] - rec["b0"]) else b
        rec["ended"] = True

    last_tick, resumed = time.time(), 0.0
    while not os.path.exists(STOP) and (t_end is None or time.time() < t_end):
        tick = time.time()
        if tick - behind_since >= 600:
            if behind:
                names = {"k": "Kalshi", "p": "Polymarket", "g": "Gemini"}
                out(f"{time.strftime('%H:%M:%S')} last 10 min: books refused because their feed ran over "
                    f"{L['max_delay_s']} s behind: " + ", ".join(f"{names[v]} {n}" for v, n in sorted(behind.items())))
                behind.clear()
            behind_since = tick
        if tick - last_tick > L["stall_s"]:
            resumed = tick
            out(f"{time.strftime('%H:%M:%S')} loop paused {tick - last_tick:.1f} s (Mac asleep?)")
        last_tick = tick
        for coin in coins:
            try:
                now = time.time()
                win = wins.get(coin)
                if (win is None or now >= win["close"]) and now >= next_look[coin]:
                    next_look[coin] = now + 2.0
                    win = F.window(kal, coin, now)
                    if win:
                        g = gem_event(coin, win["close"])
                        win["gsym"] = g["sym"] if g else None
                        if win["tk"] not in windows:
                            windows[win["tk"]] = {"coin": coin, "close": win["close"], "slug": win["slug"],
                                                  "k_strike": win.get("strike"), "gsym": win["gsym"],
                                                  "g_strike": g["strike"] if g else None}
                            _save_json(WINDOWS, windows)
                    wins[coin] = win
                    cur_w = [w for w in wins.values() if w]
                    feed.watch(w["slug"] for w in cur_w)
                    kfeed.watch(w["tk"] for w in cur_w)
                    gfeed.watch(w["gsym"] for w in cur_w if w.get("gsym"))
                    fails[coin] = 0
                if not win or now >= win["close"]:
                    for key in [k for k in list(gaps) + list(arbs) if k[0] == coin]:
                        if key in gaps:
                            end_gap(key, gaps.pop(key), {}, "window", now)
                        else:
                            r = arbs.pop(key)
                            _append(ARBS, dict(r, t1=round(now, 3), dur=round(now - r["t0"], 3), why="window"))
                    continue
                left = win["close"] - now
                bk, cur = books_now(win, now, resumed)
                q = {v: quote(bk[v][1]) if bk[v] else None for v in VENUES}
                mids = {v: q[v]["mid"] if q[v] and cur[v] else None for v in VENUES}

                if now - last_snap[coin] >= L["every_s"]:
                    last_snap[coin] = now
                    day = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y%m%d")
                    if day != last_day:
                        X._compress_old(day, DIR)
                        last_day = day
                    pts = _iso(getattr(feed, "ts", {}).get(win["slug"]))
                    p_lag = (bk["p"][0] - pts) if bk["p"] and pts else None
                    _append(os.path.join(DIR, f"snapshots_{day}.jsonl"), {
                        "t": round(now, 2), "coin": coin, "tk": win["tk"], "left": round(left, 1),
                        "cur": "".join(v for v in VENUES if cur[v]),
                        "age": {v: round(now - bk[v][0], 2) if bk[v] else None for v in VENUES},
                        **{v: bk[v][1] if bk[v] else None for v in VENUES},
                        "p_lag": round(p_lag, 3) if p_lag is not None else None,
                        "k_lag": F.feed_delay(kfeed, win["tk"], now),
                        "g_lag": gfeed.lags[-1] if getattr(gfeed, "lags", None) else None})

                # gaps between each pair of mids
                for a, b in PAIRS:
                    key = (coin, (a, b))
                    ok = (mids[a] is not None and mids[b] is not None and q[a]["spread"] <= L["max_spread"]
                          and q[b]["spread"] <= L["max_spread"] and L["min_left_s"] <= left <= L["max_left_s"])
                    side = None
                    if ok and abs(mids[a] - mids[b]) >= L["min_gap"] - 1e-9:
                        side = a if mids[a] > mids[b] else b                  # the venue with the higher Up price
                    rec = gaps.get(key)
                    if rec and (side != rec["high"] or win["tk"] != rec["tk"]):
                        why = "gap" if ok else "rule"
                        end_gap(key, gaps.pop(key), q if ok else {}, why, now)
                        rec = None
                    if side and not rec:
                        rec = {"coin": coin, "tk": win["tk"], "pair": a + b, "high": side, "t0": round(now, 3),
                               "left_s": round(left), "a0": mids[a], "b0": mids[b], "caps": {}, "ended": False}
                        gaps[key] = rec
                        caps.append(rec)
                for rec in [r for r in caps if r["tk"] == win["tk"]]:
                    ds = now - rec["t0"]
                    for d in L["delays_s"]:
                        if str(d) not in rec["caps"] and ds >= d - 1e-9:
                            rec["caps"][str(d)] = {"s": round(ds, 3), **{v: {
                                "mid": mids[v], "up": q[v]["ask"], "up_sz": q[v]["ask_sz"],
                                "down": round(1 - q[v]["bid"], 4) if q[v]["bid"] is not None else None,
                                "down_sz": q[v]["bid_sz"]} if q[v] and cur[v] else None for v in VENUES}}
                    if rec["ended"] and len(rec["caps"]) == len(L["delays_s"]):
                        caps.remove(rec)
                        rec.pop("ended")
                        _append(GAPS, rec)

                # arbitrage: Up on one venue, Down on another, under $1 a pair after both fees
                for a in VENUES:
                    for b in VENUES:
                        if a == b:
                            continue
                        key = (coin, a + b)
                        r = arb(bk[a][1], a, bk[b][1], b) if cur[a] and cur[b] and left > 0 else None
                        hit = r is not None and r[0] > 0
                        rec = arbs.get(key)
                        if rec and (not hit or win["tk"] != rec["tk"]):
                            _append(ARBS, dict(arbs.pop(key), t1=round(now, 3), dur=round(now - rec["t0"], 3),
                                               why="closed" if r is not None else "book"))
                            rec = None
                        if hit and not rec:
                            arbs[key] = {"coin": coin, "tk": win["tk"], "up_on": a, "down_on": b, "t0": round(now, 3),
                                         "left_s": round(left), "edge0": r[0], "top_sz0": r[1], "shares0": r[2],
                                         "dollars0": r[3], "max_edge": r[0], "max_dollars": r[3],
                                         "up": bk[a][1]["offers"][0][0], "down": round(1 - bk[b][1]["bids"][0][0], 4),
                                         "mids": {v: mids[v] for v in VENUES}}
                        elif hit:
                            rec["max_edge"] = max(rec["max_edge"], r[0])
                            rec["max_dollars"] = max(rec["max_dollars"], r[3])
                # gap stretches whose window ended before their later prices came in
                for rec in [r for r in caps if r["tk"] != win["tk"] and r["coin"] == coin]:
                    caps.remove(rec)
                    rec.pop("ended", None)
                    _append(GAPS, rec)
            except Exception as e:
                fails[coin] += 1
                if fails[coin] <= 3 or fails[coin] % 200 == 0:
                    out(f"{time.strftime('%H:%M:%S')} {coin.upper()} skipped a check ({fails[coin]}): "
                        f"{type(e).__name__}: {str(e)[:160]}")
                next_look[coin] = time.time() + min(60, 2 * fails[coin])
        time.sleep(max(0.0, L["tick_s"] - (time.time() - tick)))
    now = time.time()                       # stretches still open at a stop are kept, cut short ("stop")
    for key in list(gaps):
        end_gap(key, gaps.pop(key), {}, "stop", now)
    for rec in caps:
        rec.pop("ended", None)
        _append(GAPS, rec)
    for key in list(arbs):
        r = arbs.pop(key)
        _append(ARBS, dict(r, t1=round(now, 3), dur=round(now - r["t0"], 3), why="stop"))
    out("crypto gem: stopped")
