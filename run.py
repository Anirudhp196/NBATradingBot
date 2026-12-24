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


def crypto(sub, live=False):
    import subprocess
    from bot import crossfollow as X, crosslive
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
