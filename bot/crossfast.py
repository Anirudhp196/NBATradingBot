"""Fast recorder for the crypto paper test (owner's request, 2026-12-24): the same rule as bot/crossfollow.py,
checked continuously from live prices on both venues, run next to the 5 s recorder so the two can be compared.

Why: Polymarket US serves its REST order books (gateway.polymarket.us and api.polymarket.us alike) through a
Cloudflare cache, `Cache-Control: public, max-age=30`, so the 5 s recorder's Polymarket prices are copies up to
30 s old while Kalshi's are live. Measured 2026-12-24 ~21:05 ET on BTC: the live book changed its top prices 48
times in 45 s while the cached copy changed about 3 times in 90 s, and a 17 s old copy sat 8 points from the live
book. Many of the 5 s recorder's gaps can therefore be Polymarket's real price having moved already.

Here (both venues on live feeds since about 22:45 ET 2026-12-24; before that Kalshi was polled once a second):
  Polymarket: the market-data WebSocket (wss://api.polymarket.us/v1/ws/markets, signed with the owner's key),
    full book pushed on every change, about 0.06 s after Polymarket's own timestamp. Kept in a background thread.
  Kalshi: the orderbook_delta channel of its WebSocket (wss://external-api-ws.kalshi.com/trade-api/ws/v2, signed
    with the owner's key): a full book on subscribing, then every change, a few ms after Kalshi's timestamp (about
    1,000 changes a second on a busy BTC window). Kept in a second thread.
  REST is used only to find each coin's current Kalshi ticker (a signed GET of /markets once a window).
  The rule is checked every tick_s (0.05 s) from the books in memory, so a gap is seen about as soon as it exists.
Reads only. ReadOnlyKalshi can send nothing but GETs under /markets; the Polymarket feed sends nothing but
subscribe/unsubscribe messages and the Kalshi feed nothing but order-book subscription commands (KalshiFeed.send
refuses anything else), so no order, cancel or transfer can leave this module. Reads carry no fee on either venue.
The one exception is opt-in: run.py can hand run() a bot.fastlive.Live (the $1 real-order test, only with
`crypto fast start --live` and every switch on), whose prepare/send/poll/settle the loop calls at each new trade.
Without --live run.py hands it a bot.fastsim.Sim instead: the same calls, simulated, nothing sent.

Files (data/crypto_fast/): snapshots_YYYYMMDD.jsonl (UTC day; one per coin a second, plus one whenever the rule
starts or stops firing and one when each delayed fill falls due; gzipped once the day ends), follow.json (paper
trades, same fields as data/crypto/follow.json), episodes.jsonl (every stretch in which the rule fired: how long
it lasted and which venue's price moved to end it), PID, STOP, loop.log. follow_polled.json holds the trades
recorded while Kalshi was polled once a second. Snapshot fields as the 5 s recorder's, plus pm_age and k_age:
seconds since that venue last changed that book (pushed on change, so a large value means no change, not a stale
copy, while the feed is connected).
"""
import datetime as dt
import json
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from statistics import median

from . import config as C
from . import crossfollow as X
from .net import DATA, _CTX
from .safe import load, save

DIR = os.path.join(DATA, "crypto_fast")
PATH = os.path.join(DIR, "follow.json")
STOP = os.path.join(DIR, "STOP")
PIDFILE = os.path.join(DIR, "PID")
EPISODES = os.path.join(DIR, "episodes.jsonl")
CFG = C.CROSS_FAST
PM_WS_HOST, PM_WS_PATH = "api.polymarket.us", "/v1/ws/markets"
K_WS_HOST, K_WS_PATH = "external-api-ws.kalshi.com", "/trade-api/ws/v2"


# ---------- Kalshi: signed market-data reads only ----------
def _get_json(req, timeout=5):
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
        return json.loads(r.read() or b"{}")


class ReadOnlyKalshi:
    """Signed GETs of Kalshi market data. The only method is get(), the method is always GET, and paths
    outside /markets are refused, so orders (/portfolio/...) cannot be reached from here."""

    def __init__(self, creds=None, key=None, transport=None, base=C.KALSHI_PROD):
        from .trade import auth
        self._auth = auth
        creds = creds or auth.load("kalshi", "prod")
        self.key_id = creds.key_id
        self.key = key or auth.private_key(creds)
        self.base = base.rstrip("/")
        self.prefix = urllib.parse.urlparse(self.base).path          # "/trade-api/v2"
        self.transport = transport or _get_json

    def get(self, path, params=None):
        if not (path == "/markets" or path.startswith("/markets/")):
            raise ValueError(f"read-only Kalshi client: {path} is not market data")
        ts = str(int(time.time() * 1000))
        headers = {"KALSHI-ACCESS-KEY": self.key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
                   "KALSHI-ACCESS-SIGNATURE": self._auth.sign(self.key, (ts + "GET" + self.prefix + path).encode()),
                   "Accept": "application/json", "User-Agent": "prop-edge/0.1"}
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        return self.transport(urllib.request.Request(url, method="GET", headers=headers))


def window(kal, coin, now):
    """The coin's current 15-minute window: Kalshi ticker, close time and Polymarket slug."""
    series, slug = CFG["coins"][coin]
    ms = kal.get("/markets", {"series_ticker": series, "status": "open", "limit": 10})["markets"]
    ms = [m for m in ms if X._ts(m["close_time"]) > now]
    if not ms:
        return None
    m = min(ms, key=lambda m: m["close_time"])
    close = X._ts(m["close_time"])
    start = dt.datetime.fromtimestamp(close - 900, dt.timezone.utc)
    return {"coin": coin, "tk": m["ticker"], "close": close, "strike": m.get("floor_strike"),
            "slug": slug.format(start=start.strftime("%Y-%m-%d-%H%M").lower())}


# ---------- Polymarket: the market-data WebSocket ----------
def iso_s(s):
    """Seconds since 1970 from an RFC 3339 time with any number of decimals (Polymarket's transactTime has 9)."""
    if not s:
        return None
    try:
        head, _, frac = str(s).rstrip("Z").partition(".")
        t = dt.datetime.strptime(head, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
        return t + (float("0." + frac) if frac else 0.0)
    except ValueError:
        return None


def _pm_connect():
    from .trade import auth
    from .ws import WebSocket
    creds = auth.load("polymarket_us", "prod")
    key = auth.private_key(creds)
    ts = str(int(time.time() * 1000))
    return WebSocket(PM_WS_HOST, PM_WS_PATH, {
        "X-PM-Access-Key": creds.key_id, "X-PM-Timestamp": ts,
        "X-PM-Signature": auth.sign(key, (ts + "GET" + PM_WS_PATH).encode())})


class PolymarketFeed(threading.Thread):
    """Keeps a market-data subscription for each wanted slug and the latest book of each:
    books[slug] = (time received, crossfollow.pm_top(...) of it). Reconnects with backoff."""
    ping_s = 20                 # our keep-alive ping
    pong_alive = False          # True: a pong (or any frame) counts as the feed speaking, for quiet markets (bot/linelag.py)

    def __init__(self, out=print, connect=None):
        super().__init__(daemon=True, name="polymarket-feed")
        self.books, self.connected, self.last_msg, self.halt = {}, False, 0.0, False
        self.ts = {}                    # slug -> transactTime of its latest book
        # how late the feed runs (2026-12-28: a book can arrive seconds after Polymarket's transactTime and still look
        # current): slug -> (arrival minus transactTime, arrival) of its latest change, and the same for the latest
        # change of any book on this connection
        self.delays, self.last_delay = {}, None
        self.out, self._connect = out, connect or _pm_connect
        self._want, self._lock = set(), threading.Lock()
        self._subs = {}                 # slug -> (request id, time subscribed)
        self._n = 0

    def watch(self, slugs):
        with self._lock:
            self._want = set(slugs)

    def book(self, slug, now=None):
        # with four live markets the feed pushes several messages a second; 15 s of silence means a dead link
        if not self.connected or (time.time() if now is None else now) - self.last_msg > 15:
            return None
        return self.books.get(slug)

    def delay(self, slug, now=None):
        """How far behind Polymarket this book may be, in s: the larger of the delay of its latest change and of the
        latest change of any book on the connection (a late link delays them all), each while under delay_hold_s old;
        None when neither is. The first book after subscribing is not a change (its transactTime can be minutes old
        on a quiet market)."""
        return _held((self.delays.get(slug), self.last_delay), now)

    def handle(self, text, now=None):
        now = time.time() if now is None else now
        self.last_msg = now
        try:
            d = json.loads(text)
        except ValueError:
            return
        md = d.get("marketData")
        if md and md.get("marketSlug"):
            slug, tt = md["marketSlug"], md.get("transactTime")
            changed = slug in self.books and tt and tt != self.ts.get(slug)
            self.books[slug] = (now, X.pm_top(md, n=3))
            self.ts[slug] = tt                                       # Polymarket's clock, for timing real orders
            t = iso_s(tt) if changed else None
            if t is not None:
                self.delays[slug] = self.last_delay = (round(now - t, 4), now)
        elif d.get("error"):
            self.out(f"{time.strftime('%H:%M:%S')} polymarket feed error: {str(d)[:200]}")

    def _sync(self, ws, now=None):
        now = time.time() if now is None else now
        with self._lock:
            want = set(self._want)
        for slug in list(self._subs):
            if slug not in want:                              # window over
                ws.send(json.dumps({"unsubscribe": {"requestId": self._subs.pop(slug)[0]}}))
                self.books.pop(slug, None)
                self.delays.pop(slug, None)
        for slug in want:
            sub = self._subs.get(slug)
            # Polymarket lists each window late and a subscription to an unlisted slug stays silent: ask again
            if sub is None or (slug not in self.books and now - sub[1] > CFG["pm_resubscribe_s"]):
                if sub:
                    ws.send(json.dumps({"unsubscribe": {"requestId": sub[0]}}))
                self._n += 1
                rid = f"md-{self._n}"
                ws.send(json.dumps({"subscribe": {"requestId": rid, "subscriptionType": "SUBSCRIPTION_TYPE_MARKET_DATA",
                                                  "marketSlugs": [slug]}}))
                self._subs[slug] = (rid, now)

    def run(self):
        backoff = 1
        while not self.halt:
            ws = None
            try:
                ws = self._connect()
                ws.settimeout(1)
                self._subs, self.connected, backoff = {}, True, 1
                self.last_msg = last_ping = time.time()
                self.out(f"{time.strftime('%H:%M:%S')} polymarket feed connected")
                while not self.halt:
                    self._sync(ws)
                    if time.time() - last_ping > self.ping_s:
                        ws.ping()
                        last_ping = time.time()
                    try:
                        msg = ws.recv()
                    except (socket.timeout, TimeoutError):
                        if self.pong_alive:
                            self.last_msg = max(self.last_msg, getattr(ws, "last_frame", 0.0))
                        if time.time() - self.last_msg > 30:          # a link can die without a close frame
                            raise ConnectionError("no message for 30 s")
                        continue
                    self.handle(msg)
            except Exception as e:
                if not self.halt:
                    self.out(f"{time.strftime('%H:%M:%S')} polymarket feed dropped ({type(e).__name__}: {str(e)[:120]}); "
                             f"reconnecting in {backoff} s")
            finally:
                self.connected = False
                self.books.clear()                            # a book from before a drop is not current
                self.delays.clear()
                self.last_delay = None
                if ws:
                    ws.close()
            if not self.halt:
                time.sleep(backoff)
                backoff = min(60, backoff * 2)


# ---------- Kalshi: the orderbook_delta WebSocket ----------
def _k_connect():
    from .trade import auth
    from .ws import WebSocket
    creds = auth.load("kalshi", "prod")
    key = auth.private_key(creds)
    ts = str(int(time.time() * 1000))
    return WebSocket(K_WS_HOST, K_WS_PATH, {
        "KALSHI-ACCESS-KEY": creds.key_id, "KALSHI-ACCESS-TIMESTAMP": ts,
        "KALSHI-ACCESS-SIGNATURE": auth.sign(key, (ts + "GET" + K_WS_PATH).encode())})


class KalshiFeed(threading.Thread):
    """Kalshi's order book for each wanted ticker, kept from the orderbook_delta channel: a full book (resting YES
    bids and NO bids, each at its own side's price, as in the REST order book) on subscribing, then each change.
    top(ticker) = (time of the last change, {bid, bid_sz, ask, ask_sz} as crossfollow.kalshi_top gives it, or None
    while one side is empty, as near the close when the outcome is all but certain); None with no current book.
    Sends only order-book subscription commands (send refuses anything else). Reconnects with backoff; a skipped
    sequence number means a missed change, so it reconnects and starts from fresh books."""
    CMDS = ("subscribe", "update_subscription", "unsubscribe")
    ping_s, pong_alive = 20, False      # as PolymarketFeed

    def __init__(self, out=print, connect=None):
        super().__init__(daemon=True, name="kalshi-feed")
        self.connected, self.last_msg, self.halt = False, 0.0, False
        self.out, self._connect = out, connect or _k_connect
        self._want, self._lock = set(), threading.Lock()
        self._books = {}                # ticker -> {"yes": {price: size}, "no": {price: size}, "t": last change,
                                        #            "d": (arrival minus Kalshi's ts_ms, arrival) of that change}
        self.last_delay = None          # the same for the latest change of any market on this connection
        self._asked = {}                # ticker -> time its book was asked for
        self._sid, self._seq, self._n = None, None, 0

    def watch(self, tickers):
        with self._lock:
            self._want = set(tickers)

    def send(self, ws, msg):
        chans = msg.get("params", {}).get("channels", ["orderbook_delta"])
        if msg.get("cmd") not in self.CMDS or chans != ["orderbook_delta"]:
            raise ValueError(f"read-only Kalshi feed: {msg.get('cmd')} {chans} is not an order-book subscription")
        self._n += 1
        ws.send(json.dumps(dict(msg, id=self._n)))

    def top(self, ticker, now=None):
        # ~1,000 changes a second on a busy window, and Kalshi pings after 10 s without one: 15 s of silence is a dead link
        if not self.connected or (time.time() if now is None else now) - self.last_msg > 15:
            return None
        with self._lock:
            b = self._books.get(ticker)
            if not b:
                return None
            if not b["yes"] or not b["no"]:
                return b["t"], None
            by, bn = max(b["yes"]), max(b["no"])
            return b["t"], {"bid": by, "bid_sz": round(b["yes"][by], 2), "ask": round(1 - bn, 4), "ask_sz": round(b["no"][bn], 2)}

    def delay(self, ticker, now=None):
        """How far behind Kalshi this book may be, in s: the larger of the delay of its latest change and of the latest
        change of any market on the connection, each the arrival time minus the change's ts_ms and each while under
        delay_hold_s old; None when neither is. At busy moments the feed can run seconds late (2026-12-28: our book sat 5-20 pts from the price
        Kalshi was trading at for 1-4 s), and a late book still changes often enough to look current."""
        with self._lock:
            b = self._books.get(ticker)
            rs = ((b or {}).get("d"), self.last_delay)
        return _held(rs, now)

    def levels(self, ticker, n=3, now=None):
        """(time of the last change, {bids, offers}) in YES space like Polymarket's book: the n best YES bids (highest
        first) and YES offers (1 - each NO bid, lowest first); None with no current book (bot/crossgem.py)."""
        if not self.connected or (time.time() if now is None else now) - self.last_msg > 15:
            return None
        with self._lock:
            b = self._books.get(ticker)
            if not b:
                return None
            bids = sorted(b["yes"].items(), reverse=True)[:n]
            offers = sorted(b["no"].items(), reverse=True)[:n]
            return b["t"], {"bids": [[p, round(q, 2)] for p, q in bids],
                            "offers": [[round(1 - p, 4), round(q, 2)] for p, q in offers]}

    def handle(self, text, now=None):
        now = time.time() if now is None else now
        self.last_msg = now
        try:
            d = json.loads(text)
        except ValueError:
            return
        kind, m = d.get("type"), d.get("msg") or {}
        if "seq" in d and self._sid is not None and d.get("sid") == self._sid:
            if self._seq is not None and d["seq"] != self._seq + 1:
                raise ConnectionError(f"Kalshi feed skipped from message {self._seq} to {d['seq']}")
            self._seq = d["seq"]
        if kind == "orderbook_delta":
            p, side = round(float(m["price_dollars"]), 4), m.get("side")
            with self._lock:
                b = self._books.get(m.get("market_ticker"))
                if b is None or side not in ("yes", "no"):
                    return
                q = b[side].get(p, 0.0) + float(m["delta_fp"])
                if q > 1e-6:
                    b[side][p] = q
                else:
                    b[side].pop(p, None)
                b["t"] = now
                if m.get("ts_ms"):
                    b["d"] = self.last_delay = (round(now - float(m["ts_ms"]) / 1000, 4), now)
        elif kind == "orderbook_snapshot":
            lv = lambda key: {round(float(p), 4): float(q) for p, q in m.get(key) or [] if float(q) > 1e-6}
            yes, no, tk = lv("yes_dollars_fp"), lv("no_dollars_fp"), m.get("market_ticker")
            with self._lock:
                if not yes and not no:
                    self._books.pop(tk, None)        # Kalshi sends an empty book when a market is settled, then stops
                elif tk in self._want:
                    self._books[tk] = {"yes": yes, "no": no, "t": now}
        elif kind == "subscribed":
            self._sid, self._seq = m.get("sid"), None
        elif kind == "error":
            self.out(f"{time.strftime('%H:%M:%S')} kalshi feed error: {str(m)[:200]}")
            if m.get("code") == 27:                  # subscribing too fast: ask again later
                self._asked = {tk: t - CFG["k_resubscribe_s"] + 2 for tk, t in self._asked.items()}
            else:
                raise ConnectionError(f"Kalshi feed error {m.get('code')}")
        elif kind == "unsubscribed" and d.get("sid") == self._sid:
            self._sid = None

    def _sync(self, ws, now=None):
        now = time.time() if now is None else now
        with self._lock:
            want = set(self._want)
            for tk in [tk for tk in self._books if tk not in want]:      # window over
                del self._books[tk]
            have = set(self._books)
        self._asked = {tk: t for tk, t in self._asked.items() if tk in want}
        due = sorted(tk for tk in want - have if now - self._asked.get(tk, -1e9) > CFG["k_resubscribe_s"])
        if not due:
            return
        fresh = [tk for tk in due if tk not in self._asked]
        again = [tk for tk in due if tk in self._asked]          # asked before and still no book
        if self._sid is None:
            if any(now - t < CFG["k_resubscribe_s"] for t in self._asked.values()):
                return                                           # the first subscription has not been answered yet
            self.send(ws, {"cmd": "subscribe", "params": {"channels": ["orderbook_delta"], "market_tickers": due}})
        else:
            if fresh:
                self.send(ws, {"cmd": "update_subscription",
                               "params": {"sids": [self._sid], "market_tickers": fresh, "action": "add_markets"}})
            if again:
                self.send(ws, {"cmd": "update_subscription",
                               "params": {"sids": [self._sid], "market_tickers": again, "action": "get_snapshot"}})
        for tk in due:
            self._asked[tk] = now

    def run(self):
        backoff = 1
        while not self.halt:
            ws = None
            try:
                ws = self._connect()
                ws.settimeout(1)
                with self._lock:
                    self._books.clear()
                self._asked, self._sid, self._seq, self.last_delay = {}, None, None, None
                self.connected, backoff = True, 1
                self.last_msg = last_ping = last_sync = time.time()
                self.out(f"{time.strftime('%H:%M:%S')} kalshi feed connected")
                while not self.halt:
                    if time.time() - last_sync > 0.2:              # not after each of ~1,000 messages a second
                        self._sync(ws)
                        last_sync = time.time()
                    if time.time() - last_ping > self.ping_s:
                        ws.ping()
                        last_ping = time.time()
                    try:
                        msg = ws.recv()
                    except (socket.timeout, TimeoutError):
                        if self.pong_alive:
                            self.last_msg = max(self.last_msg, getattr(ws, "last_frame", 0.0))
                        if time.time() - self.last_msg > 30:
                            raise ConnectionError("no message for 30 s")
                        continue
                    self.handle(msg)
            except Exception as e:
                if not self.halt:
                    self.out(f"{time.strftime('%H:%M:%S')} kalshi feed dropped ({type(e).__name__}: {str(e)[:120]}); "
                             f"reconnecting in {backoff} s")
            finally:
                self.connected = False
                with self._lock:
                    self._books.clear()
                if ws:
                    ws.close()
            if not self.halt:
                time.sleep(backoff)
                backoff = min(60, backoff * 2)


# ---------- the loop ----------
def loop_pid():
    try:
        with open(PIDFILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return pid if "crypto" in cmd and "fast" in cmd else None


def run(max_seconds=None, out=print, kal=None, feed=None, kfeed=None, live=None):
    """The recorder. `live` is None (paper only, the default), a bot.fastsim.Sim (simulated orders, paper) or a
    bot.fastlive.Live, which run.py builds only for `crypto fast start --live` with every switch on; this module never
    imports order code itself."""
    os.makedirs(DIR, exist_ok=True)
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    feed = feed or PolymarketFeed(out)
    kfeed = kfeed or KalshiFeed(out)
    try:
        _loop(max_seconds, out, kal or ReadOnlyKalshi(), feed, kfeed, live)
    finally:
        feed.halt = kfeed.halt = True
        if live:
            live.halt = True
        try:
            with open(PIDFILE) as f:
                if f.read().strip() == str(os.getpid()):
                    os.remove(PIDFILE)
        except OSError:
            pass


def _append(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj, separators=(",", ":")) + "\n")


def _episode_end(ep, snap, why, now=None):
    """Close one stretch of consecutive ticks in which the rule fired for a coin: from its first tick to the first
    tick it did not (why: 'gap' = the gap fell under min_gap, 'rule' = another condition stopped it, 'no book',
    'window'), with both venues' mids at each end."""
    m = X.mids(snap) if snap else None
    t1 = snap["t"] if snap else round(time.time() if now is None else now, 2)
    return dict(ep, t1=t1, dur=round(t1 - ep["t0"], 3), why=why, k1=round(m[0], 4) if m else None,
                pm1=round(m[1], 4) if m else None, gap1=round(m[0] - m[1], 4) if m else None)


def _held(readings, now=None, cfg=None):
    """The largest of (delay, arrival) readings that arrived under delay_hold_s ago, else None. Without the hold, a
    quiet book whose last change happened to come late stayed refused until it changed again (2026-12-28)."""
    now = time.time() if now is None else now
    hold = (cfg or CFG).get("delay_hold_s", 5.0)
    ds = [r[0] for r in readings if r is not None and now - r[1] <= hold]
    return max(ds) if ds else None


def feed_delay(fd, key, now=None):
    """fd.delay(key, now) for a feed that measures it (both feed classes here), else None."""
    f = getattr(fd, "delay", None)
    return f(key, now=now) if callable(f) else None


def books_current(snap, feed, kfeed, now, resumed=0.0, cfg=None, behind=None):
    """Both books are fit to act on: each feed has spoken since the loop last resumed from a pause and within
    fresh_s, neither feed runs more than max_delay_s behind its venue's own timestamps (Kalshi's ts_ms, Polymarket's
    transactTime), and Kalshi's book of this market changed within max_k_age_s. A book alone can look current while
    its link is dead (after the Mac sleeps, a socket can stay 'connected' with nothing arriving) or while its feed
    is delivering seconds late. `behind`, a dict, counts the refusals for a late feed by venue."""
    c = cfg or CFG
    fresh = c.get("fresh_s", 2.0)
    for f in (feed, kfeed):
        last = getattr(f, "last_msg", now)
        if last < resumed or now - last > fresh:
            return False
    for venue, f, key in (("kalshi", kfeed, snap.get("tk")), ("polymarket", feed, snap.get("slug"))):
        d = feed_delay(f, key, now)
        if d is not None and d > c.get("max_delay_s", 0.5):
            if behind is not None:
                behind[venue] = behind.get(venue, 0) + 1
            return False
    return snap.get("k_age") is not None and snap["k_age"] <= c.get("max_k_age_s", 2.0)


def _loop(max_seconds, out, kal, feed, kfeed, live=None):
    for f in (feed, kfeed):
        if not f.is_alive():
            f.start()
    rows = load(PATH)
    pending = [r for r in rows if r["status"] == "open" and len(r["fills"]) < len(CFG["delays_s"])]
    seen = {r["tk"] for r in rows}
    coins = list(CFG["coins"])
    wins, eps, fails = {}, {}, {c: 0 for c in coins}
    next_look, last_snap = {c: 0.0 for c in coins}, {c: 0.0 for c in coins}
    last_settle, last_day, waiting = 0.0, None, {}     # (venue, ticker) -> first time its book was missing
    t_end = (time.time() + max_seconds) if max_seconds else None
    out(f"crypto fast: {', '.join(c.upper() for c in coins)} checked every {CFG['tick_s']} s from Kalshi's and "
        f"Polymarket's live feeds, {getattr(live, 'name', 'with the real-order test on') if live else 'paper only'}; "
        f"touch {STOP} to stop")

    def snapshot(snap):
        nonlocal last_day
        day = dt.datetime.fromtimestamp(snap["t"], dt.timezone.utc).strftime("%Y%m%d")
        if day != last_day:
            X._compress_old(day, DIR)
            last_day = day
        _append(os.path.join(DIR, f"snapshots_{day}.jsonl"),
                {k: snap[k] for k in ("t", "coin", "tk", "close", "k_age", "pm_age", "k_lag", "pm_lag", "k", "pm")})

    last_tick, resumed = time.time(), 0.0
    behind, behind_since = {}, time.time()                  # checks refused because a feed ran late, by venue
    while not os.path.exists(STOP) and (t_end is None or time.time() < t_end):
        tick = time.time()
        if tick - behind_since >= 600:
            if behind:
                out(f"{time.strftime('%H:%M:%S')} last 10 min: {sum(behind.values())} checks skipped because a feed ran "
                    f"over {CFG.get('max_delay_s', 0.5)} s behind its venue (" +
                    ", ".join(f"{v} {n}" for v, n in sorted(behind.items())) + ")")
            behind, behind_since = {}, tick
        if tick - last_tick > CFG.get("stall_s", 1.0):        # asleep or stalled: books from before may be dead
            resumed = tick
            out(f"{time.strftime('%H:%M:%S')} loop paused {tick - last_tick:.1f} s (Mac asleep?): no signals until "
                f"both feeds speak again")
        last_tick = tick
        for coin in coins:
            try:
                now = time.time()
                win = wins.get(coin)
                if (win is None or now >= win["close"]) and now >= next_look[coin]:
                    next_look[coin] = now + 1.0                  # the next window can take a moment to be listed
                    win = wins[coin] = window(kal, coin, now)
                    current = [w for w in wins.values() if w]
                    feed.watch(w["slug"] for w in current)
                    kfeed.watch(w["tk"] for w in current)
                    fails[coin] = 0
                open_now = bool(win) and now < win["close"]
                b = feed.book(win["slug"]) if open_now else None
                kb = kfeed.top(win["tk"]) if open_now else None
                if b is None or kb is None:
                    if coin in eps:
                        _append(EPISODES, _episode_end(eps.pop(coin), None, "no book" if open_now else "window", now))
                    for venue, ok, fd, name in (("Polymarket", b, feed, "slug"), ("Kalshi", kb, kfeed, "tk")):
                        if open_now and ok is None:
                            first = waiting.setdefault((venue, win["tk"]), now)
                            if fd.connected and first and now - first > 20:   # once, past the usual listing lag
                                out(f"{time.strftime('%H:%M:%S')} still waiting for {venue}'s book of {win[name]}")
                                waiting[(venue, win["tk"])] = 0
                    continue
                (k_t, k), (p_t, pm) = kb, b
                snap = dict(win, t=round(now, 2), k_age=round(now - k_t, 2), pm_age=round(now - p_t, 2), k=k, pm=pm,
                            k_lag=feed_delay(kfeed, win["tk"], now), pm_lag=feed_delay(feed, win["slug"], now),
                            pm_ts=getattr(feed, "ts", {}).get(win["slug"]))      # not written to the snapshot files
                side = X.signal(snap, CFG) if books_current(snap, feed, kfeed, now, resumed, behind=behind) else None
                m = X.mids(snap)
                write = now - last_snap[coin] >= CFG["every_s"]
                ep = eps.get(coin)
                if ep and (side != ep["side"] or snap["tk"] != ep["tk"]):
                    why = "gap" if m and abs(m[0] - m[1]) < CFG["min_gap"] - 1e-9 else "rule"
                    _append(EPISODES, _episode_end(eps.pop(coin), snap, why))
                    ep, write = None, True
                started = bool(side) and not ep                  # the rule starts firing on this reading
                if started:
                    eps[coin] = {"coin": coin, "tk": snap["tk"], "side": side, "t0": snap["t"],
                                 "left_s": round(snap["close"] - snap["t"]), "k0": round(m[0], 4), "pm0": round(m[1], 4),
                                 "gap0": round(m[0] - m[1], 4), "max_gap": round(abs(m[0] - m[1]), 4), "ticks": 1}
                    write = True
                elif ep:
                    ep["max_gap"] = max(ep["max_gap"], round(abs(m[0] - m[1]), 4))
                    ep["ticks"] += 1
                due = [r for r in pending if X.coin_of(r) == coin and (r["tk"] != snap["tk"] or any(
                       str(d) not in r["fills"] and snap["t"] >= r["t_signal"] + d - 1e-6 for d in CFG["delays_s"]))]
                new = side and (not CFG["one_per_window"] or snap["tk"] not in seen)
                if write or due or new:
                    snapshot(snap)
                    last_snap[coin] = now
                changed = False
                for r in due:
                    changed |= X.add_fills(r, snap, CFG)
                    if len(r["fills"]) == len(CFG["delays_s"]):
                        pending.remove(r)
                if new:
                    r = X.open_trade(snap, side, CFG)
                    X.add_fills(r, snap, CFG)
                    rows.append(r)
                    pending.append(r)
                    seen.add(snap["tk"])
                    changed = True
                    order = live.prepare(r, snap, now) if live else None
                    if order:
                        save(rows, PATH)                     # before the send: a restart cannot send for this window again
                        live.send(order, r, snap)
                    f0 = r["fills"].get("0")
                    out(f"{time.strftime('%H:%M:%S')} signal {r['tk']} buy {side.upper()} on Polymarket: Kalshi {r['k_mid']:.3f} "
                        f"vs Polymarket {r['pm_mid']:.3f} (books last changed {snap['k_age']:.2f} / {snap['pm_age']:.2f} s ago), "
                        f"{r['left_s']} s left" + (f", filled {f0['price']:.2f}" if f0 else ""))
                elif live and started:
                    # a later gap in a window this coin already has a paper trade for: the real-order test keeps
                    # trying until an order in the window fills (owner, 2026-12-25); the paper record is unchanged
                    r = next((x for x in reversed(rows) if x["tk"] == snap["tk"]), None)
                    order = live.prepare(r, snap, now, side=side) if r is not None else None
                    if order:
                        save(rows, PATH)
                        live.send(order, r, snap)
                        changed = True
                        out(f"{time.strftime('%H:%M:%S')} later gap {r['tk']} buy {side.upper()}: Kalshi {m[0]:.3f} vs "
                            f"Polymarket {m[1]:.3f}, {round(snap['close'] - snap['t'])} s left "
                            f"({getattr(live, 'tag', 'real order')} only)")
                if live:
                    live.observe(snap, now)                  # traces the prices around each real order
                if changed:
                    save(rows, PATH)
            except Exception as e:
                fails[coin] += 1
                if fails[coin] <= 3 or fails[coin] % 200 == 0:
                    out(f"{time.strftime('%H:%M:%S')} {coin.upper()} skipped a check ({fails[coin]}): {type(e).__name__}: {str(e)[:120]}")
                next_look[coin] = time.time() + min(60, 2 * fails[coin])
        if live:
            got = live.poll()
            key = getattr(live, "key", "live")             # "sim" for simulated orders
            for cid, info in got:
                for r in rows:
                    if r.get(key, {}).get("client_id") == cid:
                        r[key].update(info)
            if got:
                save(rows, PATH)
        if time.time() - last_settle > 60:
            try:
                if X.settle_rows(rows) | (live.settle(rows) if live else False):
                    save(rows, PATH)
            except Exception as e:
                out(f"settle failed: {type(e).__name__}")
            last_settle = time.time()
        time.sleep(max(0.0, CFG["tick_s"] - (time.time() - tick)))
    out("crypto fast: stopped")


def latest_snapshot():
    files = sorted(f for f in os.listdir(DIR) if f.startswith("snapshots_") and f.endswith(".jsonl")) if os.path.isdir(DIR) else []
    if not files:
        return None
    with open(os.path.join(DIR, files[-1]), "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 4096))
        lines = f.read().decode(errors="replace").strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (ValueError, IndexError):
        return None


def latest_by_coin():
    return X.latest_by_coin(DIR)


def compare(rows, slow_rows):
    """The fast and the 5 s recorder on the windows both traded and settled, at the signal (app fee), and the
    windows only one of them saw a gap in since the fast recorder's first trade."""
    slow = {r["tk"]: r for r in slow_rows}
    done = lambda r: r["status"] in ("won", "lost") and r["pnl"].get("0")
    both = [r for r in rows if done(r) and r["tk"] in slow and done(slow[r["tk"]])]

    def tot(rs):
        pnl, cost = sum(r["pnl"]["0"]["app"] for r in rs), sum(r["pnl"]["0"]["app_cost"] for r in rs)
        return {"n": len(rs), "won": sum(r["won"] for r in rs), "pnl": round(pnl, 2), "roi": round(pnl / cost, 4) if cost else None}

    first = min((r["close"] for r in rows), default=None)
    fast_tks = {r["tk"] for r in rows}
    only_slow = [r for r in slow.values() if first and r["close"] >= first and r["tk"] not in fast_tks]
    return {"windows": len(both), "fast": tot(both), "slow": tot([slow[r["tk"]] for r in both]),
            "only_slow": len(only_slow), "only_slow_settled": tot([r for r in only_slow if done(r)]),
            "only_fast": sum(r["tk"] not in slow for r in rows), "since": first}


def episodes(path=None):
    path = path or EPISODES
    out = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def episode_summary(eps):
    """How long the rule's gaps lasted on live prices and which venue's price moved to end them, all coins and
    by coin. Moves are in points toward the other venue's mid, from the gap's first tick to its last-plus-one."""
    def one(es):
        durs = sorted(e["dur"] for e in es)
        s = {"n": len(es), "closed": 0}
        if not durs:
            return s
        s["median_s"] = round(median(durs), 3)
        s["over"] = {str(x): round(sum(d >= x - 1e-9 for d in durs) / len(durs), 4) for x in (0.1, 0.25, 0.5, 1)}
        closed = [e for e in es if e["why"] == "gap" and e.get("pm1") is not None]
        s["closed"] = len(closed)
        if closed:
            sign = lambda e: 1 if e["gap0"] > 0 else -1
            pm = [sign(e) * (e["pm1"] - e["pm0"]) for e in closed]
            k = [-sign(e) * (e["k1"] - e["k0"]) for e in closed]
            s["pm_move"], s["k_move"] = round(median(pm), 4), round(median(k), 4)
            s["by_pm"] = round(sum(a > b for a, b in zip(pm, k)) / len(closed), 4)
        return s
    return {"all": one(eps), "by_coin": {c: one([e for e in eps if e["coin"] == c]) for c in CFG["coins"]},
            "since": min((e["t0"] for e in eps), default=None)}
