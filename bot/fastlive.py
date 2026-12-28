"""Small real-order test on the fast recorder's signals (owner's request 2026-12-24 ~22:50 ET, after depositing $10).
Owner's limits: "$0.20" a bet (~23:00 ET); "ONLY 5 FILLED ORDERS FOR A TOTAL OF $1", one order per 15-minute window,
any of the four coins (~23:15 ET). Its purpose is information, not profit: does an order sent from this Mac reach
Polymarket US before the gap closes, and how long after the signal does Polymarket's price move?

At each new paper trade the recorder calls `Live.prepare`, which works out the order (`plan`: buy the side Kalshi
favours, immediate-or-cancel, limit = best offer seen + 1 cent but with price + API fee at least 2 points under
Kalshi's chance) and saves it on the paper trade. The recorder saves the trade, then `Live.send` queues the order for
a sender thread, so the price checks never wait on the network. The sender keeps one HTTPS connection to
api.polymarket.us open (KeepAlive, warmed by a balance read every 15 s; reconnecting costs about 0.1 s from here),
times the order (signal -> sent -> reply), reads the balance right after it, journals it in
data/crypto_fast/live.jsonl (append-only; never edit by hand) and hands the result back. An order that cannot fill
at its limit is cancelled by Polymarket at once and costs nothing.

Timing: from the moment an order is queued, `Live.observe` (called by the recorder on every 0.05 s tick) traces that
market's books for `watch_s` seconds: when Polymarket's best offer for our side first changed, when no shares were
left at or under our limit (after that the order could not fill), when the gap closed and which venue's price moved
to close it. With the reply this makes the order's `timing` (on the paper trade and, with the full trace, one line in
data/crypto_fast/live_timing.jsonl), for filled and unfilled orders alike.

The $1 total holds whatever the unverified details of Polymarket's order API turn out to be:
- size: shares x the most a share could cost + the fee at the app rate (budget_fee 0.11, above the API's 0.0695)
  rounded up to the cent <= the stake. For Down the most is max(limit, 1 - limit): the docs say an order's price is
  the Up price (we send 1 - limit with BUY_SHORT); read the other way it would pay up to 1 - limit.
- spent: each order counts at that bound for what filled, and in full while its outcome is unknown (a lost reply, a
  lookup that finds nothing: such an order stays unknown and keeps counting). If the balance fell by more right after
  the order, the drop counts instead and the test stops (KILL file): the sizing assumptions were wrong.
- every order is sent once: no resend after a timeout, a server error or a connection that failed once the request
  was written (Polymarket's Idempotency-Key should make resends safe, but that is unverified as well). An unclear
  order is looked up instead.
- the cached balance minus the next order must stay above the balance at the first live start minus max_loss (or
  max_total_cost when max_loss is not set).
- max_loss (owner, 2026-12-25 ~13:50 ET: "continue to place real orders until we have exhausted the full $1", counted
  as net loss): no order unless it fits the room left by both the journal's account (`losses`: each filled or unclear
  order at `cost_est`, unsettled ones as lost, less payouts) and the balance's (start balance minus the latest read),
  less orders on the wire; a last order is sized down to the room (`min_stake` at least).

It sends only if every switch is on: config.LIVE_ENABLED, config.POLYMARKET_US_APPROVED, CROSS_PROBE["enabled"], the
recorder started with `crypto fast start --live` (which reads the balance first and refuses to start otherwise),
the keys in ~/.prop-edge/, and no data/crypto_fast/KILL or data/trade/KILL. Caps (`limits`): max_fills bets that
filled (wholly or partly, or unknown), max_total_cost dollars in all, max_orders sent, max_per_window across coins,
max_open_cost unsettled, the balance floor. Client ids come from the window and side and go out as Polymarket's
Idempotency-Key; the window's paper trade is saved before the send, so a restart cannot send for the same window
twice.
"""
import datetime as dt
import http.client
import io
import json
import math
import os
import queue
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config as C
from . import crosslive as CL
from .net import DATA, _CTX
from .trade import risk
from .trade.journal import ACTIVE, Journal
from .trade.model import Order, Result, client_id

DIR = os.path.join(DATA, "crypto_fast")
_jlock = threading.Lock()            # the sender thread and the recorder both append to the journal


def cfg():
    return C.CROSS_PROBE


def journal():
    return Journal("crypto-fast-live", path=os.path.join(DIR, "live.jsonl"))


def kill_path():
    return os.path.join(DIR, "KILL")


def timing_path():
    return os.path.join(DIR, "live_timing.jsonl")


def start_path():
    return os.path.join(DIR, "live_start.json")


def outside_path():
    return os.path.join(DIR, "outside.json")


def outside():
    """Dollars the owner took out of the account outside the test since the first live start (own bets, withdrawals):
    added back in the balance's count of the test's loss. data/crypto_fast/outside.json, a list of {t, amount, note}."""
    try:
        with open(outside_path()) as f:
            return round(sum(float(x["amount"]) for x in json.load(f)), 6)
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0


def add_outside(amount, note=""):
    try:
        with open(outside_path()) as f:
            xs = json.load(f)
    except (OSError, ValueError):
        xs = []
    xs.append({"t": round(time.time(), 1), "amount": round(float(amount), 6), "note": note})
    with open(outside_path(), "w") as f:
        json.dump(xs, f, indent=1)
    return outside()


def killed():
    return os.path.exists(kill_path()) or risk.killed()


def problems(live_flag):
    """Everything standing between the fast recorder and a real order; empty means armed (keys checked in connect)."""
    out = []
    if not live_flag:
        out.append("started without --live")
    if not C.LIVE_ENABLED:
        out.append("config.LIVE_ENABLED is False")
    if not C.POLYMARKET_US_APPROVED:
        out.append("config.POLYMARKET_US_APPROVED is False")
    if not cfg()["enabled"]:
        out.append('config.CROSS_PROBE["enabled"] is False')
    if killed():
        out.append("a kill file exists (data/crypto_fast/KILL or data/trade/KILL)")
    return out


def cents_up(x):
    return math.ceil(round(x * 100, 6)) / 100


# ---------- what an order can cost ----------
def worst_px(side, limit):
    """The most one share of this order could cost: its limit, or for Down also 1 - limit (see the module note)."""
    return limit if side in ("up", "yes") else max(limit, round(1 - limit, 4))


def fee_bound(qty, limit, L=None):
    L = L or cfg()
    rate = max(L["fee"], L.get("budget_fee", L["fee"]))
    return cents_up(qty * CL.fee(limit, rate)) if qty else 0.0


def bound(side, limit, qty, L=None):
    """Dollars `qty` shares of this order could take from the account, fee included."""
    return round(qty * worst_px(side, limit) + fee_bound(qty, limit, L), 4)


def plan(snap, side, L=None):
    """The order for this signal: {side, best, kalshi_p, limit, count, est_fee, est_cost} or with "skip".
    Same price rule as crosslive.plan; the size is fractional (qty_step) and chosen so that the bound stays within
    the stake."""
    from .crossfollow import mids, side_levels
    L = L or cfg()
    m, lv = mids(snap), side_levels(snap["pm"], side)
    if not m or not lv:
        return {"skip": "no two-sided book"}
    best = lv[0][0]
    kp = m[0] if side == "up" else 1 - m[0]
    cap = max((c / 100 for c in range(1, 100) if c / 100 + CL.fee(c / 100, L["fee"]) <= kp - L["min_edge"] + 1e-9), default=0.0)
    limit = round(min(best + L["max_slip"], cap), 2)
    out = {"side": side, "best": best, "kalshi_p": round(kp, 4), "limit": limit}
    if limit < best - 1e-9:
        return dict(out, skip=f"best offer {best:.2f} is above the {limit:.2f} cap")
    step = L["qty_step"]
    n = math.floor(L["stake"] / worst_px(side, limit) / step)
    while n > 0 and bound(side, limit, round(n * step, 2), L) > L["stake"] + 1e-9:
        n -= 1
    if n < 1:
        return dict(out, skip="the stake buys less than the smallest order")
    count = round(n * step, 2)
    return dict(out, count=count, est_fee=fee_bound(count, limit, L), est_cost=bound(side, limit, count, L))


def _raw(s):
    return (s["history"][0].get("result") or {}).get("raw") or {}


def spent(s, L=None):
    """Dollars an order may have put in: the bound on what filled, or on all of it while its outcome is unknown; or
    the balance drop seen right after it, if that was larger."""
    o = s["order"]
    qty = o["count"] if s["status"] in ACTIVE else s["filled"]
    return round(max(bound(o["side"], o["price"], qty, L), _raw(s).get("balance_drop") or 0.0), 4)


def caps_text(L=None):
    L = L or cfg()
    coins = "" if L.get("coins") is None else ", " + "/".join(c.upper() for c in L["coins"]) + " only"
    if L.get("max_loss") is not None:
        return (f"${L['stake']:.2f} bets until ${L['max_loss']:.2f} is lost in all, {L['max_per_window']} filled a "
                f"window, {L['max_fills']} filled at most{coins}")
    return (f"${L['stake']:.2f} bets, {L['max_fills']} filled at most, ${L['max_total_cost']:.2f} in all, "
            f"{L['max_per_window']} filled a window")


def cost_est(s, L=None):
    """What an order took from the balance, as near as the journal tells: a filled one at the larger of the balance
    drop seen right after it and its shares at the fill price plus the fee bound; an unclear one at its bound on all
    of it; one that filled nothing at 0."""
    o = s["order"]
    if s["status"] in ACTIVE:
        return bound(o["side"], o["price"], o["count"], L)
    if not s["filled"]:
        return 0.0
    px = s["avg_price"] or o["price"]
    return round(max(_raw(s).get("balance_drop") or 0.0, s["filled"] * px + fee_bound(s["filled"], px, L)), 4)


def losses(orders=None, L=None):
    """Net dollars lost by the journal's account: filled and unclear orders at cost_est (unsettled ones as if lost),
    less the payouts of settled ones."""
    orders = list(journal().orders().values()) if orders is None else list(orders)
    return round(sum(cost_est(s, L) for s in orders) - sum((s.get("settle") or {}).get("payout", 0.0) for s in orders), 4)


def room(inflight=(), balance=None, L=None, orders=None):
    """Dollars that may still go into orders under max_loss: the smaller of the journal's and the balance's room, less
    orders queued or on the wire. None when max_loss is not set."""
    L = L or cfg()
    if L.get("max_loss") is None:
        return None
    wire = sum(c for _, c in inflight)
    left = L["max_loss"] - losses(orders, L)
    start = start_balance()
    if balance is not None and start is not None:
        left = min(left, L["max_loss"] - (start - outside() - balance))      # the owner's own bets are not the test's
    return round(left - wire, 4)


def start_balance():
    try:
        with open(start_path()) as f:
            return json.load(f)["balance"]
    except (OSError, ValueError, KeyError):
        return None


def limits(p, close_iso, inflight=(), balance=None, L=None):
    """None if an order for plan `p` fits every cap, else the reason it does not. `inflight`: (window close, est_cost)
    of orders queued or on the wire but not yet journaled; each counts as sent, filled and paid in full. `balance`:
    the latest balance read, for the floor (not checked when None)."""
    L = L or cfg()
    orders = list(journal().orders().values())
    inflight = list(inflight)
    if len(orders) + len(inflight) >= L["max_orders"]:
        return f"{len(orders) + len(inflight)} orders sent: the cap is {L['max_orders']}"
    fills = sum(1 for s in orders if s["filled"] or s["status"] in ACTIVE) + len(inflight)
    if fills >= L["max_fills"]:
        return f"{fills} bets made: the test stops at {L['max_fills']}"
    left = room(inflight, balance, L, orders)
    if left is not None and p["est_cost"] > left + 1e-9:
        return (f"${L['max_loss'] - left:.2f} of the ${L['max_loss']:.2f} net-loss limit used or on the wire: another "
                f"${p['est_cost']:.2f} does not fit")
    # per window only orders that filled (or may have: unknown, or still on the wire) count (owner, 2026-12-25 ~00:00 ET:
    # "one order that actually gets filled. The window shouldn't be done if an order comes and it gets rejected")
    in_window = sum(1 for s in orders if s["order"]["start"] == close_iso and (s["filled"] or s["status"] in ACTIVE))
    if in_window + sum(c == close_iso for c, _ in inflight) >= L["max_per_window"]:
        n = L["max_per_window"]
        return f"{n} filled order{'s' if n > 1 else ''} already in this window (or one still being sent)"
    wire = sum(c for _, c in inflight)
    total = sum(spent(s, L) for s in orders) + wire
    if L.get("max_total_cost") is not None and total + p["est_cost"] > L["max_total_cost"] + 1e-9:
        return f"${total:.2f} bet so far: another ${p['est_cost']:.2f} would pass the ${L['max_total_cost']:.2f} total"
    held = sum(spent(s, L) for s in orders if "settle" not in s and (s["filled"] or s["status"] in ACTIVE)) + wire
    if held + p["est_cost"] > L["max_open_cost"] + 1e-9:
        return f"${held:.2f} in open positions (cap ${L['max_open_cost']:.2f})"
    floor, lim = start_balance(), (L["max_loss"] if L.get("max_loss") is not None else L["max_total_cost"])
    floor = None if floor is None else floor - outside()
    if balance is not None and floor is not None and lim is not None and balance - wire - p["est_cost"] < floor - lim - 1e-9:
        return (f"balance ${balance:.2f}: another ${p['est_cost']:.2f} could take it more than "
                f"${lim:.2f} below the ${floor:.2f} it started at")
    return None


# ---------- sending ----------
class KeepAlive:
    """A transport for PolymarketUSBroker over one kept-open HTTPS connection: takes a urllib Request, returns
    (status, body), raises urllib.error.HTTPError on 4xx/5xx like urllib. A request that failed while being written
    (the server had dropped the idle connection, so it cannot have been read in full) is sent once more on a new
    connection; one that failed after it was written, or timed out, is not: for an order that would risk a second
    order, so the caller looks it up instead."""

    def __init__(self, host, timeout, connect=None):
        self.host, self.timeout, self.conn = host, timeout, None
        self._connect = connect or (lambda: http.client.HTTPSConnection(self.host, 443, context=_CTX, timeout=self.timeout))
        self._lock = threading.Lock()

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
        self.conn = None

    def __call__(self, req):
        u = urllib.parse.urlsplit(req.full_url)
        path = u.path + ("?" + u.query if u.query else "")
        reads = req.get_method() == "GET"
        with self._lock:
            for attempt in (0, 1):
                written = False
                try:
                    if self.conn is None:
                        self.conn = self._connect()
                    self.conn.request(req.get_method(), path, body=req.data, headers=dict(req.header_items()))
                    written = True
                    r = self.conn.getresponse()
                    raw = r.read()
                    break
                except (socket.timeout, TimeoutError):
                    self.close()
                    raise
                except (http.client.HTTPException, ConnectionError, OSError):
                    self.close()
                    if attempt or (written and not reads):
                        raise
        if r.status >= 400:
            raise urllib.error.HTTPError(req.full_url, r.status, r.reason, r.headers, io.BytesIO(raw))
        return r.status, raw


def _times(d):
    """Timestamps Polymarket put on an order record (field names unverified: anything named like a time)."""
    return {k: v for k, v in (d or {}).items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)
            and re.search(r"(?i:time)|At$|Ts$", k)}


def broker(transport=None):
    """A Polymarket US broker whose place() sends the order exactly once and times it. Raises auth.CredentialError
    without keys."""
    from .trade import auth
    from .trade.polymarket_us import PolymarketError, PolymarketUSBroker

    class TimedBroker(PolymarketUSBroker):
        last_balance = None

        def balance(self):
            self.last_balance = super().balance()
            return self.last_balance

        def place(self, order):
            path = "/v1/orders"
            h = self.headers("POST", path)
            h["Idempotency-Key"] = order.client_id
            req = urllib.request.Request(self.base + path, data=json.dumps(self._order_body(order)).encode(),
                                         method="POST", headers=h)
            t0 = time.time()
            try:
                _, body = self.transport(req)                  # once: no retry loop for an order
                d = json.loads(body) if body else {}
            except urllib.error.HTTPError as e:
                raw = {"sent": round(t0, 3), "post_s": round(time.time() - t0, 3), "http": e.code}
                try:
                    text = e.read().decode(errors="replace")[:300]
                except Exception:
                    text = ""
                if 400 <= e.code < 500 and e.code != 429:
                    return Result("rejected", message=f"HTTP {e.code}: {text}", raw=raw)
                return Result("error", message=f"HTTP {e.code}: {text} (not resent; looked up later)", raw=raw)
            except Exception as e:
                return Result("error", message=f"{type(e).__name__}: {str(e)[:200]} (not resent; looked up later)",
                              raw={"sent": round(t0, 3), "post_s": round(time.time() - t0, 3)})
            t1 = time.time()
            self._last = t1
            vid = d.get("id", "")
            res, err = None, None
            for wait in (0.0, 0.3, 1.0):              # the order store can lag the reply (404 at +0.1 s, 2026-12-24)
                if wait:
                    time.sleep(wait)
                try:
                    res = self._result(self._req("GET", f"/v1/order/{vid}"), order.side)
                    break
                except PolymarketError as e:
                    err = e
                    if e.status != 404:
                        break
                except Exception as e:
                    err = e
                    break
            if res is None:                           # accepted, state unknown: reconcile looks it up
                res = Result("error", venue_order_id=vid, message=f"placed, status unknown: {err}")
            res.raw = {"sent": round(t0, 3), "post_s": round(t1 - t0, 3), "status_s": round(time.time() - t1, 3),
                       "post_reply": d, "order": res.raw}
            return res

    host = urllib.parse.urlsplit(C.POLYMARKET_US_API).hostname
    return TimedBroker(C.POLYMARKET_US_API, auth.load("polymarket_us", "prod"),
                       transport=transport or KeepAlive(host, cfg()["timeout_s"]))


def connect(live_flag, out=print):
    """A broker if every switch is on and the keys work (one balance read, which also opens the connection)."""
    why = problems(live_flag)
    if why:
        out("real orders off: " + "; ".join(why))
        return None
    try:
        b = broker()
        L = cfg()
        out(f"real orders ON ({caps_text(L)}): Polymarket US balance ${b.balance():.2f}")
        return b
    except Exception as e:
        out(f"real orders off: could not use the Polymarket US keys ({type(e).__name__}: {str(e)[:160]})")
        return None


# ---------- timing ----------
def _ts(v):
    """Seconds since 1970 from an RFC 3339 string or a number in s / ms / us / ns; None if neither."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?$", str(v).strip())
        if not m:
            return None
        t = dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
        tz = m.group(3) or "Z"
        off = 0 if tz == "Z" else (1 if tz[0] == "+" else -1) * (int(tz[1:3]) * 3600 + int(tz[-2:]) * 60)
        return t + float(m.group(2) or 0) - off
    while x > 1e11:
        x /= 1000
    return x


def _at(trace, s):
    """The traced state at s seconds after the signal: the last entry at or before it."""
    last = None
    for e in trace:
        if e[0] > s + 1e-9:
            break
        last = e
    return last


def finish(w):
    """The timing record of one watched order (see the module note); `trace` rows are
    [s after signal (tick), s after signal (Polymarket book received), best offer for our side, shares at or under
    our limit, Polymarket mid, Kalshi mid, Polymarket transactTime]."""
    rp = w.get("reply") or {}
    send_s, post_s = rp.get("signal_to_send_s"), rp.get("post_s")
    arrive = round(send_s + post_s / 2, 3) if send_s is not None and post_s is not None else None
    t = {k: w.get(k) for k in ("coin", "tk", "side", "limit", "count", "t_signal", "best0", "k0", "pm0",
                               "pm_moved_s", "past_limit_s", "gap_closed_s", "gap_closed_by", "pm_moved_pm_ts",
                               "past_limit_pm_ts")}
    t.update(status=rp.get("status"), filled=rp.get("filled"), avg_price=rp.get("avg_price"), send_s=send_s,
             post_s=post_s, reply_s=rp.get("signal_to_reply_s"), arrive_s=arrive, order_times=rp.get("order_times"),
             traced_s=w["trace"][-1][0] if w["trace"] else None)
    at = _at(w["trace"], arrive) if arrive is not None else None
    if at:
        t.update(best_at_arrive=at[2], shares_at_arrive=at[3], pm_at_arrive=at[4], k_at_arrive=at[5])
    if arrive is not None:
        t["arrived_first"] = w.get("past_limit_s") is None or arrive < w["past_limit_s"]
        t["arrived_first_by"] = "estimate"
    return pm_clock(t, w["trace"], w)


def pm_clock(t, trace, w=None):
    """Add the comparison on Polymarket's own clock: its order record's createTime against the transactTime of the
    book the signal came from (first trace row) and of the books where its price moved / ran out at our limit. Our
    estimate times a price change by when its book reached us, about 0.06 s after Polymarket made it, so where both
    times exist this one decides 'order first?'."""
    w = w or t
    times = t.get("order_times") or {}
    o = _ts(times.get("createTime")) or min([x for x in (_ts(v) for v in times.values()) if x], default=None)
    if not o:
        return t
    b0 = _ts(trace[0][6]) if trace and len(trace[0]) > 6 else None
    if b0:
        t["pm_clock_book_to_order_s"] = round(o - b0, 3)    # from the book we acted on to our order, both Polymarket's
    for key, name in (("pm_moved_pm_ts", "pm_clock_order_to_move_s"), ("past_limit_pm_ts", "pm_clock_order_to_past_limit_s")):
        x = _ts(w.get(key))
        if x:
            t[name] = round(x - o, 3)                       # > 0: Polymarket logged our order before its price moved
    if "pm_clock_order_to_past_limit_s" in t:
        t["arrived_first"], t["arrived_first_by"] = t["pm_clock_order_to_past_limit_s"] > 0, "Polymarket clock"
    elif w.get("past_limit_s") is None and t.get("traced_s") is not None:
        t["arrived_first"], t["arrived_first_by"] = True, "shares left all along"   # never ran out at our limit
    return outcome(t)


UNFILLED = ("expired", "cancelled", "canceled")


def outcome(t):
    """The fill decides 'order first?' over any clock. Orders 31, 44 and 46 (2026-12-25) were logged by Polymarket
    0.05-0.06 s before its feed's books stopped showing shares at our limit (1,292 at 77c for a 78c BTC order), yet
    expired with nothing filled ~0.002 s after they were created: its engine had already pulled those offers, and its
    public book showed them for a while longer. Such an order was not first; `pm_feed_behind_s` says how much longer
    the feed showed the shares (at least)."""
    if t.get("filled"):
        t["arrived_first"], t["arrived_first_by"] = True, "filled"
    elif t.get("status") in UNFILLED and t.get("arrived_first"):
        pc = t.get("pm_clock_order_to_past_limit_s")
        if pc is not None and pc > 0:
            t["pm_feed_behind_s"] = pc
        t["arrived_first"], t["arrived_first_by"] = False, "filled nothing"
    return t


# ---------- the recorder's real-order step ----------
class Live:
    """The fast recorder's real-order step. prepare(), send(), observe(), poll() and settle() run on the recorder's
    thread; the network calls run on a sender thread, whose results come back through poll()."""

    def __init__(self, brk, out=print):
        self.brk, self.out = brk, out
        self._q, self._done, self.halt = queue.Queue(), queue.Queue(), False
        self._inflight, self._ilock = {}, threading.Lock()     # client id -> (window close, est_cost) until journaled
        self._watch = {}                                        # client id -> price trace while it is being timed
        self._bal = getattr(brk, "last_balance", None)
        self._note_start()
        self._warned = set()
        self._last_try, self._held = {}, set()                  # coin -> time of its last order; logged holds
        self._thread = threading.Thread(target=self._run, daemon=True, name="order-sender")
        self._thread.start()

    def _note_start(self):
        if self._bal is not None and start_balance() is None:
            os.makedirs(DIR, exist_ok=True)
            with open(start_path(), "w") as f:
                json.dump({"t": round(time.time(), 1), "balance": self._bal}, f)

    def prepare(self, row, snap, now=None, side=None):
        """The Order to send for this signal, or None (skip, cap, kill file, too soon). `row` is the coin's paper trade
        in this window; `side` is given for a later gap in that window (any side), which keeps trying until an order
        in the window fills. The plan is saved on the paper trade (for a later gap only when an order goes out)."""
        now = time.time() if now is None else now
        L = cfg()
        coin = row.get("coin", "btc")
        if L.get("coins") is not None and coin not in L["coins"]:
            if (coin, "coin off") not in self._held:
                self._held.add((coin, "coin off"))
                self.out(f"real orders off for {coin.upper()} (CROSS_PROBE coins); its paper trades go on")
            return None
        retry = side is not None
        side = side or row["side"]
        if now - self._last_try.get(coin, -1e18) < L.get("min_attempt_gap_s", 0) - 1e-9:
            return None                                  # a gap flickering on and off: not an order per flicker
        with self._ilock:
            inflight = list(self._inflight.values())
        Lp = L
        left = room(inflight, self._bal, L) if self._bal is not None else None
        if left is not None and L.get("min_stake", 0.05) - 1e-9 <= left < L["stake"]:
            Lp = dict(L, stake=math.floor(left * 100 + 1e-6) / 100)   # the last bet: what is left of the limit
        p = plan(snap, side, Lp)
        if not retry:
            row["plan"] = p
        if "skip" in p:
            return None
        close = dt.datetime.fromtimestamp(row["close"], dt.timezone.utc).isoformat()
        why = ("no balance read yet" if self._bal is None else None) or limits(p, close, inflight, self._bal) \
            or ("kill file" if killed() else None)
        if why:
            p["blocked"] = why
            if (row["tk"], why) not in self._held:       # once per market and reason, not at every flicker
                self._held.add((row["tk"], why))
                self.out(f"real order held back for {row['tk']}: {why}")
            return None
        if retry:
            row["plan"] = p
        self._last_try[coin] = now
        leg = f"{row['tk']}:{side}" + (f":{int(now * 1000)}" if retry else "")    # each attempt its own client id
        return Order(venue="polymarket_us", market=row["slug"], side="yes" if side == "up" else "no",
                     price=p["limit"], count=p["count"], intent="take", client_id=client_id(CL.et_day(now), leg, "take"),
                     leg_id=leg, label=f"{coin.upper()} {side} {row['tk']}", start=close,
                     fair=p["kalshi_p"], est_fee=p["est_fee"])

    def send(self, order, row, snap=None):
        """Queue the order; `snap` is the reading it was planned from (its time is the order's signal time)."""
        from .crossfollow import mids
        est = row.get("plan", {}).get("est_cost")
        if est is None:
            est = bound(order.side, order.price, order.count)
        side = "up" if order.side == "yes" else "down"
        t_sig = snap["t"] if snap else row["t_signal"]
        m = mids(snap) if snap else None
        k0, pm0 = (round(m[0], 4), round(m[1], 4)) if m else (row.get("k_mid"), row.get("pm_mid"))
        row["live"] = {"client_id": order.client_id, "status": "sending", "limit": order.price, "count": order.count,
                       "side": side, "t_signal": t_sig}
        row["attempts"] = row.get("attempts", 0) + 1
        with self._ilock:
            self._inflight[order.client_id] = (order.start, est)
        self._watch[order.client_id] = {
            "coin": row.get("coin", "btc"), "tk": row["tk"], "side": side, "limit": order.price,
            "count": order.count, "t_signal": t_sig, "best0": row.get("plan", {}).get("best"),
            "k0": k0, "pm0": pm0, "trace": [], "last": None, "reply": None}
        self._q.put((order, t_sig))

    def observe(self, snap, now=None):
        """One tick of a coin's books (from the recorder): extends the trace of each order on that market."""
        if not self._watch:
            return
        try:
            self._observe(snap, time.time() if now is None else now)
        except Exception as e:                                 # timing is a record; never let it stop the recorder
            if "observe" not in self._warned:
                self._warned.add("observe")
                self.out(f"order timing trace failed: {type(e).__name__}: {str(e)[:120]}")

    def _observe(self, snap, now):
        from .crossfollow import mids, side_levels, signal
        L = cfg()
        for w in self._watch.values():
            ds = now - w["t_signal"]
            if w["tk"] != snap["tk"] or ds > L.get("watch_s", 3) + 1e-9:
                continue
            lv = side_levels(snap["pm"], w["side"])
            best = lv[0][0] if lv else None
            avail = round(sum(q for p, q in lv if p <= w["limit"] + 1e-9), 2)
            m = mids(snap)
            k, pmm = (round(m[0], 4), round(m[1], 4)) if m else (None, None)
            got = round(snap["t"] - snap.get("pm_age", 0) - w["t_signal"], 3)     # when that Polymarket book arrived
            state = (best, avail, k)
            if state != w["last"]:
                w["last"] = state
                if len(w["trace"]) < 400:
                    w["trace"].append([round(ds, 3), got, best, avail, pmm, k, snap.get("pm_ts")])
            if w.get("pm_moved_s") is None and best is not None and w["best0"] is not None and abs(best - w["best0"]) > 1e-9:
                w["pm_moved_s"], w["pm_moved_pm_ts"] = max(got, 0.0), snap.get("pm_ts")
            if w.get("past_limit_s") is None and avail < w["count"] - 1e-9:
                w["past_limit_s"], w["past_limit_pm_ts"] = max(got, 0.0), snap.get("pm_ts")
            if w.get("gap_closed_s") is None and signal(snap, C.CROSS_FAST) != w["side"]:
                w["gap_closed_s"] = round(ds, 3)
                if m and w["k0"] is not None and w["pm0"] is not None:
                    w["gap_closed_by"] = "Polymarket" if abs(m[1] - w["pm0"]) > abs(m[0] - w["k0"]) else "Kalshi"

    def poll(self, now=None):
        """Results since the last call: [(client_id, info)]; an order's `timing` comes once its watch is over."""
        now = time.time() if now is None else now
        out = []
        while True:
            try:
                cid, info = self._done.get_nowait()
            except queue.Empty:
                break
            w = self._watch.get(cid)
            if w is not None and w["reply"] is None and "post_s" in info:
                w["reply"] = info
            out.append((cid, info))
        for cid in list(self._watch):
            w = self._watch[cid]
            ds = now - w["t_signal"]
            if (w["reply"] is not None and ds > cfg().get("watch_s", 3)) or ds > 60:
                del self._watch[cid]
                t = finish(w)
                try:
                    os.makedirs(DIR, exist_ok=True)
                    with open(timing_path(), "a") as f:
                        f.write(json.dumps(dict(t, client_id=cid, trace=w["trace"])) + "\n")
                except OSError as e:
                    self.out(f"could not save the order timing: {e}")
                out.append((cid, {"timing": t}))
                self.out(describe(t))
        return out

    def _run(self):
        last_ping = 0.0                                        # read the balance at once if connect() did not
        last_rec = time.time()
        while not self.halt:
            try:
                order, t_sig = self._q.get(timeout=1)
            except queue.Empty:
                now = time.time()
                try:
                    if now - last_rec > 60:
                        last_rec = now
                        self.reconcile()
                    elif now - last_ping > 15 or self._bal is None:   # keeps the connection open: no handshake
                        last_ping = now
                        self._bal = self.brk.balance()
                        self._note_start()
                except Exception as e:
                    self.out(f"{time.strftime('%H:%M:%S')} order connection check failed: {type(e).__name__}: {str(e)[:120]}")
                continue
            self._send(order, t_sig)

    def _send(self, o, t_sig):
        try:
            self._send_one(o, t_sig)
        finally:
            with self._ilock:
                self._inflight.pop(o.client_id, None)

    def _send_one(self, o, t_sig):
        with _jlock:
            if o.client_id in journal().orders():
                return                                     # sent before a restart; never twice
        try:
            res = self.brk.place(o)
        except Exception as e:                             # reply lost: reconcile looks it up by market
            res = Result("error", message=f"{type(e).__name__}: {str(e)[:200]}")
        raw = dict(res.raw or {})
        raw["t_signal"] = round(t_sig, 3)
        if "sent" in raw:
            raw["signal_to_send_s"] = round(raw["sent"] - t_sig, 3)
            raw["signal_to_reply_s"] = round(raw["sent"] + raw.get("post_s", 0) - t_sig, 3)
        before = self._bal
        try:
            after = self._bal = self.brk.balance()
        except Exception:
            after = None
        raw["balance_before"], raw["balance_after"] = before, after
        if before is not None and after is not None:
            raw["balance_drop"] = round(before - after, 4)
        res.raw = raw
        with _jlock:
            journal().placed(CL.et_day(t_sig), o, res)
        qty = o.count if res.status == "error" or res.status in ACTIVE else res.filled
        b = bound(o.side, o.price, qty)
        if (raw.get("balance_drop") or 0) > b + 0.005:
            open(kill_path(), "w").close()
            self.out(f"{time.strftime('%H:%M:%S')} STOPPED: the balance fell ${raw['balance_drop']:.2f} after the "
                     f"order for {o.label}, more than the ${b:.2f} it could cost by the sizing rule; data/crypto_fast/KILL "
                     f"written, no more orders")
        info = {"client_id": o.client_id, "status": res.status, "filled": res.filled, "avg_price": res.avg_price,
                "limit": o.price, "count": o.count, "venue_order_id": res.venue_order_id, "sent": raw.get("sent"),
                "signal_to_send_s": raw.get("signal_to_send_s"), "post_s": raw.get("post_s"),
                "signal_to_reply_s": raw.get("signal_to_reply_s"), "balance_drop": raw.get("balance_drop"),
                "order_times": dict(_times(raw.get("post_reply")), **_times(raw.get("order"))) or None,
                "message": (res.message or "")[:200]}
        self._done.put((o.client_id, info))
        self.out(f"{time.strftime('%H:%M:%S')} real order {o.label}: {res.status}, {res.filled}/{o.count} at "
                 f"{res.avg_price or o.price:.2f}; reply {raw.get('signal_to_reply_s', '?')} s after the signal"
                 + (f" ({res.message[:120]})" if res.message else ""))

    def reconcile(self):
        """Look up orders whose state is unknown (a lost reply) and journal what happened. One the venue has no record
        of stays unknown, so it keeps counting in full against the caps."""
        with _jlock:
            active = journal().active()
        for cid, s in active.items():
            o = s["order"]
            res = self.brk.order_status(s["venue_order_id"]) if s["venue_order_id"] else self.brk.find(cid, o["market"])
            if res is None:
                if cid not in self._warned:
                    self._warned.add(cid)
                    self.out(f"order {o['label']}: Polymarket shows no open order or position for it; it keeps counting "
                             f"as a ${bound(o['side'], o['price'], o['count']):.2f} bet")
                continue
            with _jlock:
                journal().updated(cid, res, reason="reconcile")
            self._done.put((cid, {"client_id": cid, "status": res.status, "filled": res.filled,
                                  "avg_price": res.avg_price or o["price"]}))

    def settle(self, rows):
        return settle_live(rows)


def describe(t):
    """One line for the log: the order against the price."""
    f = lambda x: "-" if x is None else f"{x:.2f} s"
    res = f"filled {t['filled']}" if t.get("filled") else (t.get("status") or "no reply")
    return (f"{time.strftime('%H:%M:%S')} timing {t['coin'].upper()} {t['side']} at {t['limit']:.2f}: {res}; order out "
            f"{f(t.get('send_s'))}, about at Polymarket {f(t.get('arrive_s'))}, reply {f(t.get('reply_s'))} after the "
            f"gap opened; Polymarket's price moved {f(t.get('pm_moved_s'))}, no shares left at our limit "
            f"{f(t.get('past_limit_s'))}, gap closed {f(t.get('gap_closed_s'))}"
            + (f" (by {t['gap_closed_by']})" if t.get("gap_closed_by") else ""))


def settle_live(rows):
    """Journal the result of each filled order whose paper trade has settled (Kalshi's result, estimated fee)."""
    with _jlock:
        done = journal().orders()
    changed = False
    for r in rows:
        lv = r.get("live")
        if not lv or r["status"] not in ("won", "lost") or "pnl" in lv:
            continue
        s = done.get(lv["client_id"])
        if s is None or s["status"] in ACTIVE:
            continue
        px = s["avg_price"] or s["order"]["price"]
        cost = s["filled"] * px + (cents_up(s["filled"] * CL.fee(px, cfg()["fee"])) if s["filled"] else 0.0)
        # a later gap in the window may have bought the other side from the paper trade's
        won = (r["status"] == "won") == ((s["order"]["side"] == "yes") == (r["side"] == "up"))
        payout = float(s["filled"]) if won else 0.0
        if "settle" not in s and s["filled"]:
            with _jlock:
                journal().settled(lv["client_id"], "yes" if won else "no", cost, payout)
        lv.update(filled=s["filled"], avg_price=px, pnl=round(payout - cost, 2))
        changed = True
    return changed


def timings():
    """client id -> timing record (without the trace), from data/crypto_fast/live_timing.jsonl."""
    out = {}
    try:
        with open(timing_path()) as f:
            for line in f:
                if line.strip():
                    d = json.loads(line)
                    d.pop("trace", None)
                    out[d["client_id"]] = outcome(d)      # records written before outcome() existed get it here
    except (OSError, ValueError):
        pass
    return out


def summary():
    orders = journal().orders()
    tm = timings()
    vals = list(orders.values())
    filled = [s for s in vals if s["filled"]]
    settled = [s for s in vals if "settle" in s]
    times = sorted(_raw(s).get("signal_to_reply_s") for s in vals if _raw(s).get("signal_to_reply_s") is not None)
    posts = sorted(_raw(s).get("post_s") for s in vals if _raw(s).get("post_s") is not None)
    mid = lambda xs: (xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2) if xs else None
    detail = []
    for cid, s in orders.items():
        o, t = s["order"], tm.get(cid, {})
        detail.append({"client_id": cid, "label": o["label"], "coin": t.get("coin"), "side": t.get("side"),
                       "limit": o["price"], "count": o["count"], "status": s["status"], "filled": s["filled"],
                       "avg_price": s["avg_price"], "t_signal": _raw(s).get("t_signal"), "spent": spent(s),
                       "send_s": t.get("send_s", _raw(s).get("signal_to_send_s")), "post_s": _raw(s).get("post_s"),
                       "reply_s": t.get("reply_s", _raw(s).get("signal_to_reply_s")), "arrive_s": t.get("arrive_s"),
                       "pm_moved_s": t.get("pm_moved_s"), "past_limit_s": t.get("past_limit_s"),
                       "gap_closed_s": t.get("gap_closed_s"), "gap_closed_by": t.get("gap_closed_by"),
                       "arrived_first": t.get("arrived_first"), "arrived_first_by": t.get("arrived_first_by"),
                       "pm_clock_book_to_order_s": t.get("pm_clock_book_to_order_s"),
                       "pm_clock_order_to_move_s": t.get("pm_clock_order_to_move_s"),
                       "pm_clock_order_to_past_limit_s": t.get("pm_clock_order_to_past_limit_s"),
                       "pm_feed_behind_s": t.get("pm_feed_behind_s"), "settle": s.get("settle")})
    detail.sort(key=lambda d: d["t_signal"] or 0)
    L = cfg()
    return {"orders": len(vals), "max_orders": L["max_orders"], "filled": len(filled),
            "max_fills": L["max_fills"], "spent": round(sum(spent(s) for s in vals), 2),
            "max_total_cost": L["max_total_cost"], "stake": L["stake"], "max_per_window": L["max_per_window"],
            "max_loss": L.get("max_loss"), "lost": losses(vals), "room": room(orders=vals), "caps": caps_text(L),
            "unknown": sum(s["status"] in ACTIVE for s in vals),
            "rejected": sum(s["status"] == "rejected" for s in vals), "settled": len(settled),
            "won": sum(s["settle"]["payout"] > 0 for s in settled),
            "cost": round(sum(s["settle"]["cost"] for s in settled), 2),
            "pnl": round(sum(s["settle"]["pnl"] for s in settled), 2),
            "median_reply_s": mid(times), "median_post_s": mid(posts), "start_balance": start_balance(), "outside": outside(),
            "detail": detail}
