"""Forward paper follower: copies the current top Polymarket traders on paper. Sends no orders, uses no key.

  python3 research/sweep/copy_traders/forward.py choose      # pick the wallets (forward/wallets.json)
  python3 research/sweep/copy_traders/forward.py run         # poll loop; stop with: touch research/sweep/copy_traders/forward/STOP
  python3 research/sweep/copy_traders/forward.py report      # print the paper result so far

Wallets: candidates from Polymarket's public monthly leaderboard (top 200 by PnL and by volume), re-ranked by their
own 30-day position PnL (/v2/user-pnl), top 20 that traded in the last 3 days; chosen once when the follower starts
(information available at that moment: no look-ahead). See choose().
Every POLL_S seconds each wallet's new fills (/v2/activity) are read. Same copy rule as the backtest (follow.py):
a wallet's first BUY ($20+) of a token opens a $10 paper copy at the public order book's ask at the moment we see it
(walking the book for $10; CLOB /book), plus Polymarket's taker fee for that market; the copy is sold at the book's
bid when the wallet has sold half of what it bought since, or merged/converted the market; otherwise it is valued
at settlement (/v2/tokens). Each copy also records whether Polymarket US lists the market (usmatch.py) and how many
seconds passed between the leader's fill and our detection.
Files in forward/: wallets.json, copies.jsonl (append-only: open / exit / settle rows), state.json, summary.json,
forward.log, PID, STOP.
"""
import json
import os
import sys
import time
import urllib.parse

from cfg import CLOB, DATA, GAMMA, HERE, K, STAKE
import usmatch

DIR = os.path.join(HERE, "forward")
POLL_S = 90
MIN_LEADER_USDC = 20.0
N_WALLETS = 20
SETTLE_EVERY = 1200


def fp(name):
    return os.path.join(DIR, name)


def jload(name, default):
    try:
        with open(fp(name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(name, obj):
    with open(fp(name) + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(fp(name) + ".tmp", fp(name))


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def board(sort_by, n=200):
    out, cur = [], None
    url = f"{DATA}/v2/leaderboard?time_period=month&sort_by={sort_by}&limit=50"
    while len(out) < n:
        d = K.get(f"{DATA}/v2/leaderboard?cursor={urllib.parse.quote(cur)}" if cur else url, ttl=0)
        out += d.get("data") or []
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
    return out


def choose():
    """The board's monthly figure moves with deposits and transfers (15 BTC 5-minute bots with $1-9k of lifetime
    realized PnL each showed ~$1.5M on it on 2026-12-25), so the board is only the candidate list: each candidate is
    re-ranked by the change in position PnL (realized + marked) over the last 30 days from its own PnL series, the
    measure the backtest used, and must have traded in the last 3 days."""
    import rank
    os.makedirs(DIR, exist_ok=True)
    cands = {}
    for sb in ("PNL", "VOLUME"):
        for r in board(sb):
            cands.setdefault(r["user_id"].lower(), r)
    now = int(time.time())
    scored = []
    for w, r in cands.items():
        try:
            d = K.get(f"{DATA}/v2/user-pnl?user={w}&interval=max&fidelity=1d", ttl=0)
        except Exception:
            continue
        pts = sorted((d.get("data") or {}).get("points") or [], key=lambda p: p["timestamp"])
        p30 = rank.diff(pts, now - 30 * 86400, now, "position_pnl")
        n30 = rank.diff(pts, now - 30 * 86400, now, "trade_count")
        if p30 is not None and (n30 or 0) >= 10:
            scored.append({"wallet": w, "pnl_30d": p30, "fills_30d": n30, "board_rank": r["rank"],
                           "board_pnl": r["pnl"], "name": r.get("user_name")})
    scored.sort(key=lambda x: -x["pnl_30d"])
    out = []
    for x in scored:
        a = K.get(f"{DATA}/v2/activity?user={x['wallet']}&type=TRADE&start={now - 3 * 86400}&limit=1", ttl=0)
        if a.get("data"):
            out.append(x)
        if len(out) >= N_WALLETS:
            break
    jsave("wallets.json", {"chosen_at": now, "candidates": len(cands), "scored": len(scored),
                           "rule": "monthly leaderboard top 200 by PnL and by volume, re-ranked by 30-day position PnL "
                                   "from /v2/user-pnl, 10+ fills in 30 days, traded in the last 3 days; top 20",
                           "wallets": out})
    for x in out:
        print(f"{x['wallet']} 30d {x['pnl_30d']:>14,.0f} fills {x['fills_30d']:>7} board#{x['board_rank']} {x['name']}")


_fee, _us = {}, {}


def market_info(cond):
    if cond in _fee:
        return _fee[cond]
    info = {"rate": 0.0}
    for closed in ("false", "true"):
        try:
            d = K.get(f"{GAMMA}/markets?condition_ids={cond}&closed={closed}&limit=5", ttl=0)
        except Exception:
            d = []
        if d:
            m = d[0]
            fs = m.get("feeSchedule") or {}
            ev = (m.get("events") or [{}])[0]
            info = {"rate": float(fs.get("rate") or 0) if m.get("feesEnabled") else 0.0,
                    "sports_type": m.get("sportsMarketType"), "line": m.get("line"), "question": m.get("question"),
                    "git": m.get("groupItemTitle"), "event_slug": ev.get("slug"), "event_title": ev.get("title"),
                    "category": ev.get("category")}
            break
    _fee[cond] = info
    return info


def us_listed(event_slug, title, info):
    key = (event_slug, info.get("question"))
    if key not in _us:
        try:
            _us[key] = usmatch.check(event_slug, title, info, ttl=6 * 3600)
        except Exception as e:
            _us[key] = {"event": None, "market": None, "how": f"error {e}"}
    return _us[key]


def book(tok):
    try:
        d = K.get(f"{CLOB}/book?token_id={tok}", ttl=0)
    except Exception:                      # 404: no order book (market closed or resolving)
        return [], []
    asks = sorted(((float(x["price"]), float(x["size"])) for x in d.get("asks") or []))
    bids = sorted(((float(x["price"]), float(x["size"])) for x in d.get("bids") or []), reverse=True)
    return asks, bids


def walk_buy(asks, usd):
    """Average price for $usd taken from the asks, or None if the book is too thin."""
    left, sh = usd, 0.0
    for p, s in asks:
        take = min(left, p * s)
        sh += take / p
        left -= take
        if left <= 1e-9:
            return usd / sh, sh
    return None, None


def walk_sell(bids, shares):
    left, got = shares, 0.0
    for p, s in bids:
        take = min(left, s)
        got += take * p
        left -= take
        if left <= 1e-9:
            return got / shares
    return None


def append(row):
    with open(fp("copies.jsonl"), "a") as f:
        f.write(json.dumps(row) + "\n")


def rows():
    out = []
    try:
        with open(fp("copies.jsonl")) as f:
            for line in f:
                out.append(json.loads(line))
    except OSError:
        pass
    return out


def run():
    os.makedirs(DIR, exist_ok=True)
    with open(fp("PID"), "w") as f:
        f.write(str(os.getpid()))
    ws = [x["wallet"] for x in jload("wallets.json", {}).get("wallets", [])]
    st = jload("state.json", {"last": {}, "open": {}, "seen": {}})
    now = int(time.time())
    for w in ws:
        st["last"].setdefault(w, now)
    log("start", len(ws), "wallets")
    last_settle = 0
    while not os.path.exists(fp("STOP")):
        t_loop = time.time()
        for w in ws:
            if os.path.exists(fp("STOP")):
                break
            try:
                poll(w, st)
            except Exception as e:
                log("poll fail", w, e)
        if time.time() - last_settle > SETTLE_EVERY:
            try:
                settle(st)
            except Exception as e:
                log("settle fail", e)
            last_settle = time.time()
        jsave("state.json", st)
        jsave("summary.json", summary())
        time.sleep(max(5, POLL_S - (time.time() - t_loop)))
    log("STOP file seen, exiting")
    os.remove(fp("PID"))


def poll(w, st):
    start = st["last"][w] - 120              # overlap: the feed can trail the chain by a little
    url = f"{DATA}/v2/activity?user={w}&type=TRADE,MERGE,CONVERSION&start={start}&sort_direction=ASC&limit=500"
    got, cur = [], None
    for _ in range(4):
        d = K.get(url + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""), ttl=0)
        got += d.get("data") or []
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
    seen = st["seen"].setdefault(w, [])
    seen_set = set(seen)
    det = int(time.time())
    for r in got:
        key = f"{r.get('transaction_hash')}:{r.get('token_id')}:{r.get('side')}:{r.get('size')}:{r.get('type')}"
        if key in seen_set:
            continue
        seen.append(key)
        seen_set.add(key)
        st["last"][w] = max(st["last"][w], r["timestamp"])
        handle(w, r, st, det)
    st["seen"][w] = seen[-3000:]


def handle(w, r, st, det):
    typ, tok, cond = r.get("type"), r.get("token_id"), r.get("condition_id")
    opens = st["open"]
    k = f"{w}:{tok}"
    if typ == "TRADE" and r.get("side") == "BUY":
        if k in opens:
            opens[k]["bought"] += r["size"]
            return
        if (r.get("usdc_size") or 0) < MIN_LEADER_USDC:
            return
        info = market_info(cond)
        asks, bids = book(tok)
        px, sh = walk_buy(asks, STAKE)
        us = us_listed(info.get("event_slug") or r.get("event_slug"), r.get("title"), info)
        row = {"kind": "open", "cid": f"{k}:{det}", "wallet": w, "token": tok, "cond": cond, "leader_ts": r["timestamp"], "detected": det,
               "lag_s": det - r["timestamp"], "leader_px": r["price"], "leader_usdc": r.get("usdc_size"),
               "ask": asks[0][0] if asks else None, "bid": bids[0][0] if bids else None, "px": px, "shares": sh,
               "rate": info.get("rate", 0.0), "fee": sh * info.get("rate", 0.0) * px * (1 - px) if px else None,
               "title": r.get("title"), "outcome": r.get("outcome"), "slug": r.get("slug"),
               "event": info.get("event_slug") or r.get("event_slug"), "category": info.get("category"), "us": us}
        append(row)
        if px:
            opens[k] = {"cid": row["cid"], "bought": r["size"], "sold": 0.0, "shares": sh, "cost": STAKE + row["fee"], "px": px,
                        "cond": cond, "token": tok, "opened": det, "rate": row["rate"], "us": us}
            log("open", w[:10], r.get("title", "")[:50], r.get("outcome"), f"leader {r['price']:.3f} us {px:.3f}",
                f"lag {row['lag_s']} s", "US" if us.get("market") or us.get("event") else "")
        return
    if typ == "TRADE" and r.get("side") == "SELL" and k in opens:
        o = opens[k]
        o["sold"] += r["size"]
        if o["sold"] >= 0.5 * o["bought"]:
            close(k, o, st, det, "sold", r)
        return
    if typ in ("MERGE", "CONVERSION"):
        for kk in [kk for kk, o in opens.items() if kk.startswith(w + ":") and o["cond"] == cond]:
            close(kk, opens[kk], st, det, typ.lower(), r)


def close(k, o, st, det, why, r):
    asks, bids = book(o["token"])
    px = walk_sell(bids, o["shares"])
    if px is None:
        log("no bid to sell into; held", k)
        return
    val = o["shares"] * px - o["shares"] * o["rate"] * px * (1 - px)
    append({"kind": "exit", "cid": o["cid"], "key": k, "why": why, "leader_ts": r["timestamp"], "detected": det, "px": px,
            "value": val, "pnl": val - o["cost"], "cost": o["cost"]})
    del st["open"][k]
    log("exit", k[:20], why, f"pnl {val - o['cost']:+.2f}")


def settle(st):
    toks = sorted({o["token"] for o in st["open"].values()})
    res = {}
    for i in range(0, len(toks), 50):
        d = K.get(f"{DATA}/v2/tokens?token_id={','.join(toks[i:i + 50])}", ttl=0)
        for r in d.get("data") or []:
            res[r["token_id"]] = r
    for k, o in list(st["open"].items()):
        r = res.get(o["token"]) or {}
        if r.get("resolved") and r.get("final_price") is not None:
            val = o["shares"] * r["final_price"]
            append({"kind": "settle", "cid": o["cid"], "key": k, "final": r["final_price"], "value": val, "pnl": val - o["cost"],
                    "cost": o["cost"], "at": int(time.time())})
            del st["open"][k]
            log("settle", k[:20], f"pnl {val - o['cost']:+.2f}")


def summary():
    rs = rows()
    opens = {r["cid"]: r for r in rs if r["kind"] == "open" and r.get("px")}
    done = [r for r in rs if r["kind"] in ("exit", "settle")]
    pnl = sum(r["pnl"] for r in done)
    cost = sum(r["cost"] for r in done)
    us = [r for r in done if ((opens.get(r["cid"]) or {}).get("us") or {}).get("event")]
    lags = sorted(r["lag_s"] for r in opens.values())
    return {"at": int(time.time()), "copies": len(opens), "closed": len(done), "open": len(opens) - len(done),
            "closed_pnl": round(pnl, 2), "closed_cost": round(cost, 2),
            "closed_return": round(pnl / cost, 4) if cost else None,
            "closed_us_listed": len(us), "closed_us_pnl": round(sum(r["pnl"] for r in us), 2),
            "median_lag_s": lags[len(lags) // 2] if lags else None,
            "copies_us_event": sum(1 for r in opens.values() if (r.get("us") or {}).get("event")),
            "copies_us_market": sum(1 for r in opens.values() if (r.get("us") or {}).get("market"))}


def report():
    """Summary, plus closed copies split by whether Polymarket US lists the market (rechecked with the current
    matcher: the first 8 copies, 2026-12-25 18:11-18:15 ET, were flagged with an earlier one that missed US totals)."""
    s = summary()
    rs = rows()
    opens = {r["cid"]: r for r in rs if r["kind"] == "open" and r.get("px")}
    split = {}
    for r in rs:
        if r["kind"] not in ("exit", "settle"):
            continue
        o = opens.get(r["cid"]) or {}
        info = market_info(o.get("cond")) if o.get("cond") else {}
        u = us_listed(o.get("event"), o.get("title"), info) if o else {}
        k = "US market" if u.get("market") else ("US event" if u.get("event") else "not on US / unknown")
        a = split.setdefault(k, [0, 0.0, 0.0])
        a[0] += 1
        a[1] += r["pnl"]
        a[2] += r["cost"]
    s["closed_by_us"] = {k: {"n": v[0], "pnl": round(v[1], 2), "return": round(v[1] / v[2], 4) if v[2] else None}
                         for k, v in split.items()}
    lags = sorted(r["lag_s"] for r in opens.values())
    if lags:
        s["lag_s_p10_p50_p90"] = [lags[len(lags) // 10], lags[len(lags) // 2], lags[9 * len(lags) // 10]]
    s["px_minus_leader_median"] = sorted(r["px"] - r["leader_px"] for r in opens.values())[len(opens) // 2] if opens else None
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    {"choose": choose, "run": run, "report": report}[sys.argv[1] if len(sys.argv) > 1 else "report"]()
