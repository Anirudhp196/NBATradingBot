#!/usr/bin/env python3
"""Entry point.

  python3 run.py                 serve the UI at http://127.0.0.1:8787
  python3 run.py build nba|nfl   build a slate and print the top picks
  python3 run.py log nba|nfl     build a slate and record its paper picks
  python3 run.py settle          settle open paper picks and print results
  python3 run.py trade ...       order execution: plan, paper, demo, live (see bot/trade/cli.py)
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
