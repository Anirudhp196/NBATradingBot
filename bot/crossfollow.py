"""Paper test (owner's request, 2026-12-24): buy on Polymarket US the side Kalshi favours when
their prices for the same 15-minute up/down contract disagree. BTC from the start; ETH, SOL and
XRP from 2026-12-24 13:30 ET (config.CROSS["coins"]; trades saved before then have no "coin" and are BTC).

Both venues settle each coin on the same rule: the CF Benchmarks index's 60-second average before
the close vs before the open (Polymarket US's BTC strike matched Kalshi's to the cent, research/crypto). On minute
price history, buying on Polymarket US the side Kalshi favoured when the two mids differed by 5+
points returned +24% [+5, +41] (n = 102, 24 days); a minute later +17% [-1, +35]. Two venues'
minute histories can be out of step by up to a minute, and that alone could produce such a result,
so this test reads both live books within about a second of each other and prices each paper trade
from Polymarket's book at the signal and again after realistic delays.

`run.py crypto` loops: every CROSS["every_s"] seconds, for each coin, read Kalshi's order book and Polymarket
US's book for the current window, append a compact snapshot, open at most one paper trade a coin and window when
the rule fires, fill it for the same side at each delay in CROSS["delays_s"], and settle it from
Kalshi's result after the window closes. No order is sent anywhere; reads are public, no key.

Files (data/crypto/): snapshots_YYYYMMDD.jsonl (UTC day), follow.json (paper trades), STOP (if
present the loop exits), loop.log (when started detached).
"""
import datetime as dt
import gzip
import json
import os
import shutil
import subprocess
import time

from . import config as C
from .kalshi import BASE as KALSHI
from .net import DATA, get_json
from .safe import load, save

DIR = os.path.join(DATA, "crypto")
PATH = os.path.join(DIR, "follow.json")
STOP = os.path.join(DIR, "STOP")
PM = C.POLYMARKET_US_GATEWAY


# ---------- books ----------
def kalshi_top(book):
    """Kalshi order book -> best YES bid/ask with sizes. Levels are bids sorted from the lowest
    price up (so `depth=N` would return the N worst); YES ask = 1 - best NO bid."""
    yes = [(float(p), float(q)) for p, q in book.get("yes_dollars") or []]
    no = [(float(p), float(q)) for p, q in book.get("no_dollars") or []]
    if not yes or not no:
        return None
    b, a = max(yes), max(no)
    return {"bid": b[0], "bid_sz": b[1], "ask": round(1 - a[0], 4), "ask_sz": a[1]}


def pm_top(book, n=5):
    """Polymarket US book (YES = Up) -> top n bids (highest first) and offers (lowest first)."""
    px = lambda lv: [(float(x["px"]["value"]), float(x["qty"])) for x in lv or []]
    return {"bids": sorted(px(book.get("bids")), reverse=True)[:n], "offers": sorted(px(book.get("offers")))[:n]}


def side_levels(pm, side):
    """Prices and sizes to buy `side` ('up' or 'down'), cheapest first. Down = selling Up's bids."""
    if side == "up":
        return [tuple(x) for x in pm["offers"]]
    return [(round(1 - p, 4), q) for p, q in pm["bids"]]


def fee(p, rate):
    return rate * p * (1 - p)


def fill(levels, stake, rate):
    """Walk the book for `stake` dollars including the fee. Returns {price, shares, cost} or None."""
    left, shares, paid = stake, 0.0, 0.0
    for p, q in levels:
        unit = p + fee(p, rate)
        take = min(q, left / unit)
        shares, paid, left = shares + take, paid + take * p, left - take * unit
        if left <= 1e-9:
            break
    if shares <= 0:
        return None
    return {"price": round(paid / shares, 4), "shares": round(shares, 4), "cost": round(stake - left, 4),
            "full": left <= 1e-6}


# ---------- the rule ----------
def mids(snap):
    k, pm = snap["k"], snap["pm"]
    if not k or not pm["bids"] or not pm["offers"]:
        return None
    return (k["bid"] + k["ask"]) / 2, (pm["bids"][0][0] + pm["offers"][0][0]) / 2


def signal(snap, cfg=None):
    """'up', 'down' or None for one snapshot, by the rule in config.CROSS."""
    X = cfg or C.CROSS
    m = mids(snap)
    if m is None:
        return None
    k, pm = snap["k"], snap["pm"]
    left = snap["close"] - snap["t"]
    if not (X["min_left_s"] < left < X["max_left_s"]):
        return None
    if k["ask"] - k["bid"] > X["max_spread"] + 1e-9 or pm["offers"][0][0] - pm["bids"][0][0] > X["max_spread"] + 1e-9:
        return None
    gap = m[0] - m[1]
    if abs(gap) < X["min_gap"] - 1e-9:
        return None
    side = "up" if gap > 0 else "down"
    best = side_levels(pm, side)[0]
    return side if best[1] >= X["min_depth"] else None


# ---------- trades ----------
def open_trade(snap, side, cfg=None):
    X = cfg or C.CROSS
    km, pmm = mids(snap)
    return {"id": snap["tk"], "tk": snap["tk"], "coin": coin_of(snap), "slug": snap["slug"], "close": snap["close"], "strike": snap.get("strike"),
            "t_signal": snap["t"], "side": side, "k_mid": round(km, 4), "pm_mid": round(pmm, 4),
            "gap": round(km - pmm, 4), "left_s": round(snap["close"] - snap["t"]), "fills": {}, "gap_after": {},
            "status": "open", "stake": X["stake"]}


def add_fills(trade, snap, cfg=None):
    """Fill each delay this snapshot reaches, for the trade's side, from this snapshot's Polymarket book."""
    X = cfg or C.CROSS
    changed = False
    for d in X["delays_s"]:
        key = str(d)
        if key in trade["fills"] or snap["t"] < trade["t_signal"] + d - X.get("early_s", 0.5) - 1e-6:
            continue
        slack = min(X["fill_slack_s"], max(X.get("min_slack_s", 3.0), d / 2))   # so a "5 s" fill is not really a 10 s one
        if snap["tk"] != trade["tk"] or snap["t"] >= trade["close"] or snap["t"] > trade["t_signal"] + d + slack:
            trade["fills"][key] = None                       # window over, or no snapshot near this delay
        else:
            f = fill(side_levels(snap["pm"], trade["side"]), trade["stake"], X["pm_fee_app"])
            if f:
                f["t"] = round(snap["t"], 1)
            trade["fills"][key] = f
            m = mids(snap)
            if m:
                trade["gap_after"][key] = round(m[0] - m[1], 4)
        changed = True
    return changed


def score(trade, up_won):
    """P&L per delay at the app and API fee rates. One contract pays $1."""
    X = C.CROSS
    won = up_won == (trade["side"] == "up")
    trade["won"] = won
    trade["pnl"] = {}
    for key, f in trade["fills"].items():
        if not f:
            continue
        out = {}
        for name, rate in (("app", X["pm_fee_app"]), ("api", X["pm_fee_api"])):
            cost = f["shares"] * (f["price"] + fee(f["price"], rate))
            out[name] = round((f["shares"] if won else 0.0) - cost, 4)
            out[name + "_cost"] = round(cost, 4)
        trade["pnl"][key] = out
    trade["status"] = "won" if won else "lost"


def settle_rows(rows, fetch=None, now=None):
    """Score, in place, trades whose window closed 2+ minutes ago, from Kalshi's result."""
    now = now or time.time()
    due = [r for r in rows if r["status"] == "open" and r["close"] < now - 120]
    if not due:
        return False
    res = (fetch or _kalshi_results)([r["tk"] for r in due])
    changed = False
    for r in due:
        if res.get(r["tk"]) in ("yes", "no"):
            score(r, res[r["tk"]] == "yes")
            changed = True
    return changed


def settle(path=PATH, fetch=None, now=None):
    """Settle the saved trades. Only for when the loop is not running: the loop is the file's writer."""
    rows = load(path)
    if settle_rows(rows, fetch, now):
        save(rows, path)
    return rows


def _kalshi_results(tickers):
    out = {}
    for i in range(0, len(tickers), 20):
        d = get_json(f"{KALSHI}/markets?tickers={','.join(tickers[i:i + 20])}", tries=2)
        out.update({m["ticker"]: m.get("result") for m in d.get("markets", [])})
    return out


def coin_of(r):
    """A trade's or snapshot's coin; rows saved before multi-coin recording are BTC."""
    if r.get("coin"):
        return r["coin"]
    series = r.get("tk", "").split("-")[0]
    return next((c for c, (s, _) in C.CROSS["coins"].items() if s == series), "btc")


def summary(rows, cfg=None):
    out = _by_delay(rows, cfg)
    out["by_coin"] = {c: _by_delay([r for r in rows if coin_of(r) == c], cfg) for c in C.CROSS["coins"]}
    return out


def _by_delay(rows, cfg=None):
    X = cfg or C.CROSS
    done = [r for r in rows if r["status"] in ("won", "lost")]
    out = {"signals": len(rows), "settled": len(done), "open": sum(r["status"] == "open" for r in rows), "by_delay": {}}
    for d in X["delays_s"]:
        key = str(d)
        fs = [r for r in done if r["pnl"].get(key)]
        s = {"n": len(fs), "won": sum(r["won"] for r in fs)}
        for name in ("app", "api"):
            cost = sum(r["pnl"][key][name + "_cost"] for r in fs)
            pnl = sum(r["pnl"][key][name] for r in fs)
            s[name] = {"pnl": round(pnl, 2), "staked": round(cost, 2), "roi": round(pnl / cost, 4) if cost else None}
        if key == "0":
            # What Kalshi's price at the signal said these buys were worth: far less noisy than won/lost
            # over a few trades (Kalshi's mid was within 1.5 points of results in research/crypto).
            kp = lambda r: r["k_mid"] if r["side"] == "up" else 1 - r["k_mid"]
            for name in ("app", "api"):
                cost = s[name]["staked"]
                exp = sum(r["fills"][key]["shares"] * kp(r) - r["pnl"][key][name + "_cost"] for r in fs)
                s[name]["exp_roi"] = round(exp / cost, 4) if cost else None
        s["avg_price"] = round(sum(r["fills"][key]["price"] for r in fs) / len(fs), 4) if fs else None
        s["hit_rate"] = round(s["won"] / len(fs), 4) if fs else None
        still = [r for r in rows if key in r["gap_after"]]
        s["gap_held"] = (round(sum(abs(r["gap_after"][key]) >= X["min_gap"] - 1e-9 and (r["gap_after"][key] > 0) == (r["side"] == "up")
                                   for r in still) / len(still), 4) if still else None)
        out["by_delay"][key] = s
    return out


# ---------- the loop ----------
def _window(coin, now):
    series, slug = C.CROSS["coins"][coin]
    ms = get_json(f"{KALSHI}/markets?series_ticker={series}&status=open&limit=10", tries=2)["markets"]
    ms = [m for m in ms if _ts(m["close_time"]) > now]
    if not ms:
        return None
    m = min(ms, key=lambda m: m["close_time"])
    close = _ts(m["close_time"])
    start = dt.datetime.fromtimestamp(close - 900, dt.timezone.utc)
    return {"coin": coin, "tk": m["ticker"], "close": close, "strike": m.get("floor_strike"),
            "slug": slug.format(start=start.strftime("%Y-%m-%d-%H%M").lower())}


def _ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def snapshot(win):
    """Both books, read back to back. Raises on a failed read (the loop skips that sample)."""
    a = time.time()
    k = kalshi_top(get_json(f"{KALSHI}/markets/{win['tk']}/orderbook", tries=1)["orderbook_fp"])
    b = time.time()
    pm = pm_top(get_json(f"{PM}/v1/markets/{win['slug']}/book", tries=1).get("marketData", {}), n=3)
    c = time.time()
    return dict(win, t=round((a + c) / 2, 2), lat_k=round(b - a, 2), lat_pm=round(c - b, 2), k=k, pm=pm)


def loop_pid():
    """The recorder's process id if one is running, else None. Checks the process itself, not the age of
    the last snapshot: right after the Mac wakes the last snapshot is old while the loop is still alive, and
    on 2026-12-24 that let `crypto start` launch a second loop (two writers of follow.json)."""
    try:
        with open(os.path.join(DIR, "PID")) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return pid if "crypto" in cmd and "run" in cmd else None


def run(max_seconds=None, out=print, live=False):
    """Record and paper-trade until STOP exists (or for max_seconds). Holds data/crypto/PID while running.
    live=True (run.py crypto start --live) also sends real orders if every switch in bot/crosslive.py is on."""
    os.makedirs(DIR, exist_ok=True)
    pidfile = os.path.join(DIR, "PID")
    with open(pidfile, "w") as f:
        f.write(str(os.getpid()))
    try:
        _loop(max_seconds, out, live)
    finally:
        try:
            with open(pidfile) as f:
                mine = f.read().strip() == str(os.getpid())
            if mine:
                os.remove(pidfile)
                if os.path.exists(os.path.join(DIR, "LIVE")):
                    os.remove(os.path.join(DIR, "LIVE"))
        except OSError:
            pass


def _loop(max_seconds, out, live=False):
    from . import crosslive
    X = C.CROSS
    brk = crosslive.connect(live, out)           # None unless every live switch is on and the keys work
    if brk:
        with open(os.path.join(DIR, "LIVE"), "w") as f:     # tells the UI real orders are on
            f.write(str(os.getpid()))
    rows = load(PATH)
    pending = [r for r in rows if r["status"] == "open" and len(r["fills"]) < len(X["delays_s"])]
    seen = {r["tk"] for r in rows}
    coins = list(X["coins"])
    wins, fails, pause_until = {}, {c: 0 for c in coins}, {c: 0.0 for c in coins}
    last_settle, last_day, waiting = 0.0, None, set()
    t_end = (time.time() + max_seconds) if max_seconds else None
    out(f"crypto follow: {', '.join(c.upper() for c in coins)} every {X['every_s']} s; touch {STOP} to stop")
    while not os.path.exists(STOP) and (t_end is None or time.time() < t_end):
        tick = time.time()
        for i, coin in enumerate(coins):
            # Spread the coins across the interval: back-to-back unauthenticated Kalshi reads draw 429s.
            time.sleep(max(0.0, tick + i * X["every_s"] / len(coins) - time.time()))
            if time.time() < pause_until[coin]:
                continue
            win = wins.get(coin)
            try:
                if win is None or time.time() >= win["close"]:
                    win = wins[coin] = _window(coin, time.time())
                if not win:
                    continue
                snap = snapshot(win)
                day = dt.datetime.fromtimestamp(snap["t"], dt.timezone.utc).strftime("%Y%m%d")
                if day != last_day:
                    _compress_old(day)
                    last_day = day
                keep = {k: snap[k] for k in ("t", "coin", "tk", "close", "lat_k", "lat_pm", "k", "pm")}
                with open(os.path.join(DIR, f"snapshots_{day}.jsonl"), "a") as f:
                    f.write(json.dumps(keep, separators=(",", ":")) + "\n")
                changed = False
                for r in [r for r in pending if coin_of(r) == coin]:   # another coin's snapshot would end its fills
                    changed |= add_fills(r, snap)
                    if len(r["fills"]) == len(X["delays_s"]):
                        pending.remove(r)
                side = signal(snap)
                if side and (not X["one_per_window"] or snap["tk"] not in seen):
                    r = open_trade(snap, side)
                    add_fills(r, snap)
                    rows.append(r)
                    pending.append(r)
                    seen.add(snap["tk"])
                    save(rows, PATH)                 # before any real order, so a restart cannot resend this window
                    changed = True
                    f0 = r["fills"].get("0")
                    out(f"{time.strftime('%H:%M:%S')} signal {r['tk']} buy {side.upper()} on Polymarket: Kalshi {r['k_mid']:.3f} "
                        f"vs Polymarket {r['pm_mid']:.3f}, {r['left_s']} s left" + (f", filled {f0['price']:.2f}" if f0 else ""))
                    try:
                        crosslive.act(r, snap, brk, out=out)
                    except Exception as e:           # the paper test carries on whatever the live step does
                        out(f"live step failed: {type(e).__name__}: {str(e)[:160]}")
                if changed:
                    save(rows, PATH)
                fails[coin] = 0
            except Exception as e:
                if getattr(e, "code", None) == 404 and win:
                    # Polymarket lists each window late (still missing 62 s in, 2026-12-24). Keep reading every
                    # every_s instead of backing off, or the first minutes (where most gaps appear) get skipped.
                    if win["tk"] not in waiting:
                        out(f"{time.strftime('%H:%M:%S')} waiting for Polymarket to list {win['slug']}")
                        waiting.add(win["tk"])
                else:
                    fails[coin] += 1
                    out(f"{time.strftime('%H:%M:%S')} {coin.upper()} skipped a sample: {type(e).__name__}: {str(e)[:120]}")
                    if fails[coin] >= 3:                     # back off this coin when a venue keeps failing
                        pause_until[coin] = time.time() + min(60, 5 * fails[coin])
        if time.time() - last_settle > 60:
            try:
                if settle_rows(rows):
                    save(rows, PATH)
            except Exception as e:
                out(f"settle failed: {type(e).__name__}")
            try:
                if brk:
                    crosslive.reconcile(brk, rows)
                if crosslive.settle_live(rows):
                    save(rows, PATH)
            except Exception as e:
                out(f"live settle failed: {type(e).__name__}: {str(e)[:120]}")
            last_settle = time.time()
        time.sleep(max(0.0, X["every_s"] - (time.time() - tick)))
    out("crypto follow: stopped")


def _compress_old(today, folder=None):
    """Gzip earlier days' snapshot files (about 4 MB a day raw, a fifth of that compressed)."""
    folder = folder or DIR
    for f in os.listdir(folder):
        if f.startswith("snapshots_") and f.endswith(".jsonl") and f < f"snapshots_{today}.jsonl":
            src = os.path.join(folder, f)
            with open(src, "rb") as a, gzip.open(src + ".gz", "wb") as b:
                shutil.copyfileobj(a, b)
            os.remove(src)


def latest_snapshot():
    """The newest snapshot line, for the UI's status line."""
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


def latest_by_coin(folder=None):
    """The newest snapshot of each coin, from the tail of today's file (for the UI's status line)."""
    folder = folder or DIR
    files = sorted(f for f in os.listdir(folder) if f.startswith("snapshots_") and f.endswith(".jsonl")) if os.path.isdir(folder) else []
    if not files:
        return {}
    with open(os.path.join(folder, files[-1]), "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 32768))
        lines = f.read().decode(errors="replace").strip().splitlines()[1:]   # the first may be cut
    out = {}
    for line in lines:
        try:
            s = json.loads(line)
        except ValueError:
            continue
        out[coin_of(s)] = s
    return {c: out[c] for c in C.CROSS["coins"] if c in out}
