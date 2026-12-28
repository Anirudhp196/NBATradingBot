#!/usr/bin/env python3
"""Entry point.

  python3 run.py                 serve the UI at http://127.0.0.1:8787
  python3 run.py build nba|nfl   build a slate and print the top picks
  python3 run.py log nba|nfl     build a slate and record its paper picks
  python3 run.py settle          settle open paper picks and print results
  python3 run.py trade ...       order execution: plan, paper, demo, live (see bot/trade/cli.py)
  python3 run.py safe [log|settle]     disciplined 2-leg parlays (no argument: tonight's preview)
  python3 run.py matchup [log|settle]  the owner's matchup parlays (no argument: tonight's check)
  python3 run.py crypto start|stop|status   crypto paper test (Polymarket US following Kalshi), runs detached
  python3 run.py crypto start --live        the same plus real Polymarket US orders, if every switch is on
  python3 run.py crypto check|kill|unkill   check keys and balance (no orders) / stop or allow real orders
  python3 run.py crypto late                late-window side track (last 5-3 min), rebuilt from the snapshots
  python3 run.py crypto fast start|stop|status   fast recorder: live feeds on both venues, checked every 0.05 s (reads only)
  python3 run.py crypto fast start --live   the same plus the real-order test ($0.20 bets, 5, $1 total), if every switch is on
  python3 run.py crypto fast kill|unkill    stop or allow the fast recorder's real orders
  python3 run.py crypto fast sim            the simulated orders (the real test's rule on paper, while the recorder runs without --live)
  python3 run.py crypto gem start|stop|status|run   Kalshi, Polymarket and Gemini side by side: gaps, arbitrage, depth (reads only)
  python3 run.py leads start|stop|status|run   paper tests of the sweep's leads: Rotten Tomatoes NO, Trump mentions NO,
                                               college basketball favourites (Kalshi reads only, no orders)
  python3 run.py lines start|stop|status|run|list   sports lines on Kalshi and Polymarket US: who moves first, and paper buys
                                               of Polymarket prices left behind (reads only, no orders)
"""
import json
import os
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from bot import config, ledger, pipeline

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8787
_cache, _lock = {}, threading.Lock()


def get_slate(sport, refresh=False):
    with _lock:
        hit = _cache.get(sport)
        if hit and not refresh and time.time() - hit[0] < 120:
            return hit[1]
        slate = pipeline.build(sport)
        ledger.snapshot(slate)
        _cache[sport] = (time.time(), slate)
        return slate


def sim_view():
    """The simulated orders (bot/fastsim.py) for the fast tab; None before the first try."""
    from bot import fastsim
    rows = fastsim.load()
    return dict(fastsim.summary(rows), recent=rows[-30:], config=config.CROSS_SIM) if rows else None


def gem_view():
    """Three venues (bot/crossgem.py + bot/gemreport.py) for the fast tab. The report reads every snapshot and asks the
    venues for new results, so it is rebuilt at most once a minute."""
    from bot import crossgem as G, gemreport
    with _lock:
        hit = _cache.get("gem")
        if hit and time.time() - hit[0] < 60:
            return hit[1]
    body = {"running": bool(G.loop_pid()), "report": gemreport.build(), "history": gemreport.history(),
            "config": config.CROSS_GEM}
    with _lock:
        _cache["gem"] = (time.time(), body)
    return body


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json", code=200):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _route(self, method):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        sport = q.get("sport", ["nba"])[0]
        if sport not in config.SPORTS:
            return self._send({"error": "unknown sport"}, code=400)
        try:
            if u.path == "/" and method == "GET":
                with open(os.path.join(ROOT, "web", "index.html"), "rb") as f:
                    return self._send(f.read(), "text/html; charset=utf-8")
            if u.path == "/api/slate" and method == "GET":
                return self._send(get_slate(sport, "refresh" in q))
            if u.path == "/api/ledger" and method == "GET" and "preview" in q:
                return self._send({"preview": ledger.picks(get_slate(sport))})
            if u.path == "/api/ledger" and method == "GET":
                from bot.trade import cli
                warning, orders = None, {}
                try:
                    rows = ledger.settle()
                    orders = cli.settle_all(("paper",)).get("paper", {})
                except Exception as e:              # Kalshi unreachable: still show what is logged
                    rows, warning = ledger.load(), f"Could not check Kalshi for results ({type(e).__name__}); showing the saved ledger."
                return self._send({"rows": rows, "summary": ledger.summary(rows), "bankroll": config.PAPER_BANKROLL,
                                   "orders": orders, "warning": warning})
            if u.path == "/api/research" and method == "GET":
                with open(os.path.join(ROOT, "research", "findings.json"), "rb") as f:
                    return self._send(f.read())
            if u.path == "/api/safe" and method == "GET":
                from bot import safe
                if "preview" in q:
                    built, notes = safe.build()
                    return self._send({"preview": built, "notes": notes})
                warning = None
                try:
                    rows = safe.settle()
                except Exception as e:              # ESPN unreachable: still show what is logged
                    rows, warning = safe.load(), f"Could not check ESPN for results ({type(e).__name__})."
                return self._send({"rows": rows, "summary": safe.summary(rows), "config": config.SAFE, "warning": warning})
            if u.path == "/api/matchup" and method == "GET":
                from bot import matchup
                if "preview" in q:
                    return self._send({"preview": matchup.build()})
                warning = None
                try:
                    rows = matchup.settle()
                except Exception as e:
                    rows, warning = matchup.safe.load(matchup.PATH), f"Could not check ESPN for results ({type(e).__name__})."
                return self._send({"rows": rows, "summary": matchup.summary(rows), "config": config.MATCHUP, "warning": warning})
            if u.path == "/api/crypto" and method == "GET":
                from bot import crossfollow as X
                snap = X.latest_snapshot()
                running = bool(X.loop_pid())                       # the process, not the last read: see loop_pid
                rows = X.load(X.PATH) if running else X.settle()   # the loop settles while it runs
                from bot import crosslive
                live = {"on": running and os.path.exists(os.path.join(X.DIR, "LIVE")), "off_because": crosslive.problems(True),
                        "summary": crosslive.summary(), "config": config.CROSS_LIVE}
                return self._send({"rows": rows[-200:], "summary": X.summary(rows), "config": config.CROSS,
                                   "latest": snap, "latest_by_coin": X.latest_by_coin(), "running": running, "live": live})
            if u.path == "/api/crypto_fast" and method == "GET":
                from bot import crossfast as F, crossfollow as X
                running = bool(F.loop_pid())
                rows = F.load(F.PATH) if running else X.settle(F.PATH)   # the loop settles while it runs
                from bot import fastlive
                live = {"on": running and os.path.exists(os.path.join(F.DIR, "LIVE")), "off_because": fastlive.problems(True),
                        "summary": fastlive.summary(), "config": config.CROSS_PROBE}
                return self._send({"rows": rows[-200:], "summary": X.summary(rows, F.CFG), "config": F.CFG,
                                   "latest": F.latest_snapshot(), "latest_by_coin": F.latest_by_coin(),
                                   "running": running, "compare": F.compare(rows, X.load(X.PATH)),
                                   "episodes": F.episode_summary(F.episodes()), "live": live, "sim": sim_view()})
            if u.path == "/api/crypto_gem" and method == "GET":
                return self._send(gem_view())
            if u.path == "/api/lines" and method == "GET":
                from bot import linelag
                return self._send(linelag.view())
            if u.path == "/api/safe/log" and method == "POST":
                from bot import safe
                return self._send({"added": safe.log()})
            if u.path == "/api/log" and method == "POST":
                return self._send({"added": len(ledger.log_slate(get_slate(sport)))})
            self._send({"error": "not found"}, code=404)
        except Exception as e:
            self._send({"error": f"{type(e).__name__}: {e}"}, code=500)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")


def show(slate):
    by_id = {l["id"]: l for l in slate["legs"]}
    print(f"{slate['label']} slate — {slate['summary']}")
    for title, key in (("Best-value parlays", "value"), ("Most likely to hit", "hit")):
        print(f"\n{title}:")
        for p in [p for p in slate["parlays"][key] if not p["same_game"]][:5]:
            print(f"  hit {p['p']:.0%}  price {p['price']:.2f}  return after fees {p['roi']:+.1%}")
            for i in p["legs"]:
                l = by_id[i]
                print(f"      {l['label']:<42} {l['price']:.2f} (fair {l['fair']:.2f})  {l['game']}")


def _group(entries):
    out = {}
    for e in entries:
        if e["legs"]:
            out.setdefault(e["venue"], []).append(e)
    return out


def show_safe(built):
    for venue, entries in built.items():
        print(f"\n{venue}: {len(entries)} parlays")
        for e in entries:
            print(f"  price {e['price']:.3f} + fee {e['fee_per_contract'] * 100:.1f}c   pays {1 / (e['price'] + e['fee_per_contract']):.3f}x")
            for l in e["legs"]:
                q = f" (best ask {l['quoted']:.2f})" if l.get("quoted") and l["quoted"] != l["price"] else ""
                print(f"      {l['label']:<38} {l['price']:.3f}{q}  {l['game']}")


def show_matchup(b):
    for r in b["checked"]:
        who = f"{r.get('player', '-')} ({r['team']} vs {r['opp']})"
        facts = f"usage {r['usage']}%, {r.get('pos') or '?'}, opp. defence #{r.get('def_rank') or '?'} worst" if r.get("player") else ""
        verdict = (f"LEG {r['line']}+ PRA at {r['price']:.2f} (season {r['season_hit']:.0%}"
                   + (f", h2h {r['h2h_hit']:.0%}" if r.get("h2h_hit") is not None else ", no h2h games") + ")") if r.get("leg") else r.get("why")
        print(f"  {who:40s} {facts:44s} {verdict}")
    for n in b["notes"]:
        print("  note:", n)
    if b["parlay"]:
        price = 1
        for l in b["parlay"]:
            price *= l["price"]
        print(f"\nParlay ({len(b['parlay'])} legs, price {price:.3f}):")
        for l in b["parlay"]:
            print(f"      {l['label']:<38} {l['price']:.3f}  {l['game']}")
    else:
        print(f"\nNo parlay: {len(b['legs'])} leg(s) qualified, 2 needed.")


def crypto_fast(sub, live=False):
    """The fast recorder (bot/crossfast.py): live feeds on both venues, paper only and reads only, unless started
    with --live and every switch is on, when bot/fastlive.py sends the real-order test (config.CROSS_PROBE; fastlive.caps_text)."""
    import subprocess
    from bot import crossfast as F, crossfollow as X
    os.makedirs(F.DIR, exist_ok=True)
    pid = F.loop_pid()
    live_file = os.path.join(F.DIR, "LIVE")
    if sub in ("run", "start") and pid:
        print(f"already running (process {pid}); stop it first with: python3 run.py crypto fast stop")
        return
    if sub == "run":
        if os.path.exists(F.STOP):
            os.remove(F.STOP)
        if os.path.exists(live_file):
            os.remove(live_file)
        say = lambda s: print(s, flush=True)
        lv = None
        if live:
            from bot import fastlive
            brk = fastlive.connect(True, out=say)
            if brk is not None:
                lv = fastlive.Live(brk, out=say)
                open(live_file, "w").close()
        elif config.CROSS_SIM["enabled"]:                  # paper: the real test's orders simulated, nothing sent
            from bot import fastsim
            lv = fastsim.Sim(out=say)
        try:
            F.run(out=say, live=lv)
        finally:
            if os.path.exists(live_file):
                os.remove(live_file)
    elif sub == "start":
        if live:
            from bot import fastlive
            if fastlive.connect(True) is None:          # say why here, before detaching, and start nothing
                print("Not started. Fix the above, or start the paper recorder alone with: python3 run.py crypto fast start")
                return
        if os.path.exists(F.STOP):
            os.remove(F.STOP)
        log = open(os.path.join(F.DIR, "loop.log"), "a")
        p = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "crypto", "fast", "run"] + (["--live"] if live else []),
                             cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        from bot import fastlive
        paper = "paper only, reads only" + (", simulated orders on" if config.CROSS_SIM["enabled"] else "")
        print(f"started (process {p.pid}, {'REAL ORDERS ON: ' + fastlive.caps_text() if live else paper}); log "
              "data/crypto_fast/loop.log; stop with: python3 run.py crypto fast stop")
    elif sub == "stop":
        open(F.STOP, "w").close()
        print("stop requested; the fast recorder exits within a few seconds")
    elif sub == "outside":                             # money the owner took out outside the test (own bets): not the test's loss
        from bot import fastlive
        if len(sys.argv) > 4:
            total = fastlive.add_outside(float(sys.argv[4]), " ".join(sys.argv[5:]))
            print(f"recorded ${float(sys.argv[4]):.6f}; outside the test in all: ${total:.6f}")
        else:
            print(f"outside the test in all: ${fastlive.outside():.6f} (add: python3 run.py crypto fast outside AMOUNT [note])")
    elif sub == "sim":
        from bot import fastsim
        print(fastsim.report())
    elif sub in ("kill", "unkill"):
        from bot import fastlive
        if sub == "kill":
            open(fastlive.kill_path(), "w").close()
            print("kill file written: the fast recorder sends no more real orders (paper recording continues)")
        elif os.path.exists(fastlive.kill_path()):
            os.remove(fastlive.kill_path())
            print("kill file removed")
    else:
        snap = F.latest_snapshot()
        print(f"running (process {pid})" if pid else "not running",
              "- last read", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(snap["t"])) if snap else "never")
        rows = F.load(F.PATH)
        s = X.summary(rows, F.CFG)
        print(f"signals {s['signals']}, settled {s['settled']}, open {s['open']} (paper, $10, app fee)")
        for d, v in s["by_delay"].items():
            if v["n"]:
                extra = f", Kalshi-expected {v['app']['exp_roi']:+.1%}" if d == "0" else ""
                print(f"  bought {d:>2} s after the signal: {v['n']} trades, {v['won']} won, "
                      f"${v['app']['pnl']:+.2f}, {v['app']['roi']:+.1%}{extra}")
        es = F.episode_summary(F.episodes())
        for name, v in [("all coins", es["all"])] + [(c.upper(), v) for c, v in es["by_coin"].items()]:
            if v["n"]:
                print(f"  gaps ({name}): {v['n']}, median {v['median_s']:.2f} s, lasted 0.25 s+ {v['over']['0.25']:.0%}, "
                      f"1 s+ {v['over']['1']:.0%}" + (f"; Polymarket moved more to close {v['by_pm']:.0%} of {v['closed']}"
                                                      if v["closed"] else ""))
        from bot import fastlive
        why = fastlive.problems(os.path.exists(live_file))
        ls = fastlive.summary()
        print(f"real orders (test: {ls['caps']}; unfilled orders cost nothing):", "ON" if pid and os.path.exists(live_file) else "off (" + "; ".join(why) + ")")
        if ls["orders"]:
            used = (f"${ls['lost']:.2f} of ${ls['max_loss']:.2f} lost by the journal's count (unsettled bets as lost), "
                    f"${ls['room']:.2f} left" if ls.get("max_loss") is not None else
                    f"${ls['spent']:.2f} of ${ls['max_total_cost']:.2f} bet (counted at the most each could cost)")
            print(f"  {ls['filled']} filled, {used}; {ls['orders']} orders sent, {ls['rejected']} rejected, "
                  f"{ls['unknown']} unclear; reply a median {ls['median_reply_s']} s after the signal (order call "
                  f"{ls['median_post_s']} s); {ls['settled']} settled, {ls['won']} won, ${ls['pnl']:+.2f}")
            s_ = lambda x: "  -  " if x is None else f"{x:5.2f}"
            print("  time      coin side  limit  result       out  ~at PM  reply | PM moved  none left  gap closed  first?")
            for d in ls["detail"]:
                t = time.strftime("%H:%M:%S", time.localtime(d["t_signal"])) if d["t_signal"] else "?"
                res = f"filled {d['filled']}" if d["filled"] else d["status"]
                first = {True: "yes", False: "no"}.get(d["arrived_first"], "-")
                pc = d.get("pm_clock_order_to_past_limit_s")
                if d.get("pm_feed_behind_s") is not None:   # logged before the feed's price moved, yet found no shares
                    first += f" (filled nothing; Polymarket's feed showed the shares {d['pm_feed_behind_s']:.3f} s longer)"
                elif pc is not None:                   # Polymarket's own clock: its order time vs its book times
                    first += f" ({abs(pc):.3f} s {'early' if pc > 0 else 'late'}, Polymarket clock)"
                print(f"  {t}  {(d['coin'] or '?').upper():4} {(d['side'] or '?'):5} {d['limit']:.2f}  {res:11} "
                      f"{s_(d['send_s'])} {s_(d['arrive_s'])} {s_(d['reply_s'])} | {s_(d['pm_moved_s'])}     "
                      f"{s_(d['past_limit_s'])}      {s_(d['gap_closed_s'])}  {first}"
                      + (f"  settled ${d['settle']['pnl']:+.2f}" if d.get("settle") else ""))
            print("  (seconds after the gap opened; '~at PM' = sent + half the round trip; 'none left' = no shares at or "
                  "under our limit any more; first? = order there before that: a fill says yes, an order that filled nothing says no, "
                  "otherwise judged on Polymarket's clock when its order record has a time)")
        from bot import fastsim
        if fastsim.load():
            print(fastsim.report())
        cmp = F.compare(rows, X.load(X.PATH))
        if cmp["windows"]:
            sl, fa = cmp["slow"], cmp["fast"]
            print(f"  same {cmp['windows']} windows, 5 s recorder (cached Polymarket prices): ${sl['pnl']:+.2f} "
                  f"({sl['roi']:+.1%}) vs fast: ${fa['pnl']:+.2f} ({fa['roi']:+.1%})")
        if cmp["since"]:
            o = cmp["only_slow_settled"]
            print(f"  windows where only the 5 s recorder saw a gap: {cmp['only_slow']}"
                  + (f" ({o['n']} settled, ${o['pnl']:+.2f})" if o["n"] else "") + f"; only the fast one: {cmp['only_fast']}")


def crypto_gem(sub):
    """Three venues side by side (bot/crossgem.py): reads only, no orders, no Gemini account."""
    import subprocess
    from bot import crossgem as G
    os.makedirs(G.DIR, exist_ok=True)
    pid = G.loop_pid()
    if sub in ("run", "start") and pid:
        print(f"already running (process {pid}); stop it first with: python3 run.py crypto gem stop")
    elif sub == "run":
        if os.path.exists(G.STOP):
            os.remove(G.STOP)
        G.run(out=lambda s: print(s, flush=True))
    elif sub == "start":
        if os.path.exists(G.STOP):
            os.remove(G.STOP)
        log = open(os.path.join(G.DIR, "loop.log"), "a")
        p = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "crypto", "gem", "run"], cwd=ROOT,
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        print(f"started (process {p.pid}, reads only); log data/crypto_gem/loop.log; stop with: python3 run.py crypto gem stop")
    elif sub == "stop":
        open(G.STOP, "w").close()
        print("stop requested; the three-venue recorder exits within a few seconds")
    else:
        from bot import gemreport
        print(f"running (process {pid})" if pid else "not running")
        print(gemreport.text(gemreport.build()))


def leads_cmd(sub):
    """Paper forward tests of the 2026-12-25 sweep's leads (bot/leads.py): Kalshi public data only, no orders."""
    import subprocess
    from bot import leads as LD
    os.makedirs(LD.DIR, exist_ok=True)
    pid = LD.loop_pid()
    if sub in ("run", "start") and pid:
        print(f"already running (process {pid}); stop it first with: python3 run.py leads stop")
    elif sub == "run":
        if os.path.exists(LD.STOP):
            os.remove(LD.STOP)
        LD.run(out=lambda s: print(time.strftime("%m-%d %H:%M:%S"), s, flush=True))
    elif sub == "start":
        if os.path.exists(LD.STOP):
            os.remove(LD.STOP)
        log = open(os.path.join(LD.DIR, "loop.log"), "a")
        p = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "leads", "run"], cwd=ROOT,
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        print(f"started (process {p.pid}, reads only); log data/leads/loop.log; stop with: python3 run.py leads stop")
    elif sub == "stop":
        open(LD.STOP, "w").close()
        print("stop requested; the leads recorder exits within a few seconds")
    else:
        print(f"running (process {pid})" if pid else "not running")
        print(LD.text(LD.load()))


def lines_cmd(sub):
    """Sports lines, Kalshi against Polymarket US (bot/linelag.py): reads only, paper buys only."""
    import subprocess
    from bot import linelag as LL
    os.makedirs(LL.DIR, exist_ok=True)
    pid = LL.loop_pid()
    if sub in ("run", "start") and pid:
        print(f"already running (process {pid}); stop it first with: python3 run.py lines stop")
    elif sub == "run":
        if os.path.exists(LL.STOP):
            os.remove(LL.STOP)
        LL.run(out=lambda s: print(time.strftime("%m-%d"), s, flush=True))
    elif sub == "start":
        if os.path.exists(LL.STOP):
            os.remove(LL.STOP)
        log = open(os.path.join(LL.DIR, "loop.log"), "a")
        p = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "lines", "run"], cwd=ROOT,
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        print(f"started (process {p.pid}, reads only); log data/lines/loop.log; stop with: python3 run.py lines stop")
    elif sub == "stop":
        open(LL.STOP, "w").close()
        print("stop requested; the lines recorder exits within a few seconds")
    elif sub == "list":
        pairs, notes = LL.listing()
        for lg, v in notes.items():
            print(f"{lg}: {v['matched']} of {v['pm_games']} Polymarket games matched (Kalshi lists {v['k_games']}), {v['pairs']} lines")
        for p in sorted(pairs.values(), key=lambda p: (p["start"], p["game"], p["kind"])):
            print(f"  {time.strftime('%m-%d %H:%M', time.localtime(p['start']))} {p['title'][:44]:<44} {p['kind']:<6} "
                  f"{p['label'][:34]:<34} {p['k']:<38} {'flip' if p['flip'] else ''}")
    else:
        print(f"running (process {pid})" if pid else "not running")
        print(LL.text())


def crypto(sub, live=False):
    import subprocess
    from bot import crossfollow as X, crosslive
    if sub == "gem":
        return crypto_gem(sys.argv[3] if len(sys.argv) > 3 else "status")
    if sub == "fast":
        return crypto_fast(sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "--live" else "status", live=live)
    os.makedirs(X.DIR, exist_ok=True)
    pid = X.loop_pid()
    if sub in ("run", "start", "settle") and pid:        # one writer of follow.json at a time
        print(f"already running (process {pid}); stop it first with: python3 run.py crypto stop")
        return
    if sub == "run":                                   # foreground; `start` runs this detached
        if os.path.exists(X.STOP):
            os.remove(X.STOP)
        X.run(out=lambda s: print(s, flush=True), live=live)
    elif sub == "start":
        snap = X.latest_snapshot()
        if snap and time.time() - snap["t"] < 30:      # a loop started before the PID file existed
            print("already running (last read", time.strftime("%H:%M:%S", time.localtime(snap["t"])) + ")")
            return
        if live and crosslive.connect(True) is None:   # say why here, before detaching, and start nothing
            print("Not started. Fix the above, or start the paper test alone with: python3 run.py crypto start")
            return
        if os.path.exists(X.STOP):
            os.remove(X.STOP)
        log = open(os.path.join(X.DIR, "loop.log"), "a")
        p = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "crypto", "run"] + (["--live"] if live else []),
                             cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        print(f"started (process {p.pid}{', REAL ORDERS ON' if live else ', paper only'}); log data/crypto/loop.log; "
              "stop with: python3 run.py crypto stop")
    elif sub == "stop":
        open(X.STOP, "w").close()
        print("stop requested; the loop exits within a few seconds")
    elif sub == "settle":
        print(json.dumps(X.summary(X.settle()), indent=1))
    elif sub == "late":                                # side track, rebuilt from the snapshots; writes only late.json/.txt
        from bot import crosslate
        text = crosslate.report(crosslate.run(), X.load(X.PATH))
        with open(crosslate.REPORT, "w") as f:
            f.write(text + "\n")
        print(text + f"\n\n(saved to {os.path.relpath(crosslate.REPORT, ROOT)})")
    elif sub == "check":                               # reads only: switches, keys, balance, positions; sends nothing
        why = crosslive.problems(True)
        print("switches:", "all on" if not why else "; ".join(why))
        try:
            b = crosslive.broker()
            print(f"Polymarket US keys work: balance ${b.balance():.2f}; positions: {json.dumps(b.positions())[:400]}")
        except Exception as e:
            print(f"Polymarket US keys: {type(e).__name__}: {str(e)[:200]}")
    elif sub in ("kill", "unkill"):                    # stops new real orders at once; the paper test carries on
        if sub == "kill":
            open(crosslive.kill_path(), "w").close()
            print(f"kill switch on ({crosslive.kill_path()}): no new real crypto orders")
        elif os.path.exists(crosslive.kill_path()):
            os.remove(crosslive.kill_path())
            print("kill switch off")
    else:
        snap = X.latest_snapshot()
        print(f"running (process {pid})" if pid else "not running",
              "- last read", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(snap["t"])) if snap else "never")
        why = crosslive.problems(True)
        print("real orders:", "switches all on (still needs start --live)" if not why else "off (" + "; ".join(why) + ")",
              "| journal:", json.dumps(crosslive.summary()))
        print(json.dumps(X.summary(X.load(X.PATH)), indent=1))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    sport = sys.argv[2] if len(sys.argv) > 2 else "nba"
    if cmd == "build":
        show(pipeline.build(sport))
    elif cmd == "log":
        slate = pipeline.build(sport)
        ledger.snapshot(slate)
        print(f"logged {len(ledger.log_slate(slate))} paper picks")
    elif cmd == "settle":
        from bot.trade import cli
        print("Practice picks:")
        print(json.dumps(ledger.summary(ledger.settle()), indent=1))
        print("Practice orders:")
        print(json.dumps(cli.settle_all(), indent=1))
        from bot import safe
        print("Disciplined parlays:")
        print(json.dumps(safe.summary(safe.settle()), indent=1))
        from bot import matchup
        print("Matchup parlays:")
        print(json.dumps(matchup.summary(matchup.settle()), indent=1))
    elif cmd == "safe":
        from bot import safe
        sub = sys.argv[2] if len(sys.argv) > 2 else "show"
        if sub == "log":
            added = safe.log()
            print(f"logged {len(added)} rows")
            show_safe(_group(added))
        elif sub == "settle":
            print(json.dumps(safe.summary(safe.settle()), indent=1))
        else:
            built, notes = safe.build()
            print(f"{notes.get('eligible_players', 0)} players meet the recipe in {notes.get('games', 0)} games; "
                  f"left out: {', '.join(notes.get('skipped_games', [])) or 'none'}")
            for e in notes.get("errors", []):
                print("  error:", e)
            show_safe(built)
    elif cmd == "matchup":
        from bot import matchup
        sub = sys.argv[2] if len(sys.argv) > 2 else "show"
        if sub == "settle":
            print(json.dumps(matchup.summary(matchup.settle()), indent=1))
            return
        if sub == "log":
            rows = matchup.log()
            if not rows:
                print("already logged today")
                return
            b = {"checked": rows[0]["checked"], "notes": rows[0]["notes"],
                 "parlay": next((r["legs"] for r in rows if r["kind"] == "parlay"), []),
                 "legs": [r["legs"][0] for r in rows if r["kind"] == "leg"]}
        else:
            b = matchup.build()
        show_matchup(b)
    elif cmd == "crypto":
        crypto(sys.argv[2] if len(sys.argv) > 2 else "status", live="--live" in sys.argv)
    elif cmd == "leads":
        leads_cmd(sys.argv[2] if len(sys.argv) > 2 else "status")
    elif cmd == "lines":
        lines_cmd(sys.argv[2] if len(sys.argv) > 2 else "status")
    elif cmd == "trade":
        from bot.trade import cli
        cli.main(sys.argv[2:])
    else:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        print(f"Serving http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
        threading.Timer(0.8, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
        srv.serve_forever()


if __name__ == "__main__":
    main()
