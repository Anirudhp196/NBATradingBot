"""python3 run.py trade <command> [mode] [--live] [--every MIN] [--venues kalshi,polymarket_us]

  plan                 show the orders a cycle would send now; sends and records nothing
  paper                one cycle against the simulated broker (data/trade/paper.jsonl)
  demo                 one cycle on Kalshi's demo exchange (mock money; needs a demo key)
  live --live          one cycle with real money (also needs config.LIVE_ENABLED = True)
  loop MODE --every N  repeat cycles every N minutes until the last game tips off;
                       each cycle also writes a price snapshot for closing-line value
  loop MODE ... --start-before M --log-before N
                       sleep until M minutes before the first tip (default 180), and log
                       the day's practice picks N minutes before it (default 45)
  status [MODE]        today's orders and committed money
  settle [MODE]        score filled orders from Kalshi results (run.py settle does all modes)
  check demo|live      authenticated read-only call: balance and resting orders per venue
  cancel-all MODE      cancel every resting order this bot placed
  kill / unkill        create / remove data/trade/KILL (stops new orders, cancels resting)

--venues overrides config.TRADING["venues"]; each order goes to whichever listed venue
is cheaper after fees. Polymarket US has no demo exchange, so demo is Kalshi only.
"""
import datetime as dt
import json
import os
import sys
import time

from .. import config as C
from .. import ledger, pipeline
from . import auth
from . import plan as P
from . import risk, runner
from . import settle as S
from .journal import Journal
from .paper import PaperBroker


def _venues(argv):
    if "--venues" in argv:
        v = tuple(x.strip() for x in argv[argv.index("--venues") + 1].split(",") if x.strip())
        bad = [x for x in v if x not in C.VENUE_FEES]
        if bad:
            sys.exit(f"unknown venue(s) {bad}; known: {list(C.VENUE_FEES)}")
        return v
    return C.TRADING["venues"]


def _brokers(mode, slate, journal, argv, sends=True):
    """sends=False for reads and cancels, which stay allowed with live trading switched off."""
    venues = _venues(argv)
    if mode in ("plan", "paper"):
        return PaperBroker({l["id"]: l for l in slate["legs"]} if slate else {}, journal.orders())
    from .kalshi import KalshiBroker                # only real venues need keys and signing
    if mode == "demo":
        return {"kalshi": KalshiBroker(C.KALSHI_DEMO, auth.load("kalshi", "demo"))}
    if mode != "live":
        sys.exit(f"unknown mode {mode!r}; use plan, paper, demo or live")
    if sends and (not C.LIVE_ENABLED or "--live" not in argv):
        sys.exit("Live trading needs config.LIVE_ENABLED = True and the --live flag. Nothing was sent.")
    out = {}
    if "kalshi" in venues:
        out["kalshi"] = KalshiBroker(C.KALSHI_PROD, auth.load("kalshi", "prod"), live=True)
    if "polymarket_us" in venues:
        if sends and not C.POLYMARKET_US_APPROVED:
            sys.exit("Live Polymarket US orders are switched off until the owner decides to trade there: "
                     "set config.POLYMARKET_US_APPROVED = True. Nothing was sent.")
        from .polymarket_us import PolymarketUSBroker
        out["polymarket_us"] = PolymarketUSBroker(C.POLYMARKET_US_API, auth.load("polymarket_us", "prod"))
    return out


def _cycle(mode, argv):
    slate = pipeline.build("nba")
    ledger.snapshot(slate)
    journal = Journal(mode, path=os.devnull if mode == "plan" else None)   # plan starts from an empty book
    cfg = dict(C.TRADING, venues=_venues(argv) if mode != "demo" else ("kalshi",))
    rep = runner.cycle(slate, _brokers(mode, slate, journal, argv), journal, cfg=cfg, dry=(mode == "plan"))
    print(runner.describe(rep))
    return slate


def settle_all(modes=("paper", "demo", "live")):
    """Score every journal that exists. Paper resting bids past expiry are closed out first."""
    out = {}
    for mode in modes:
        j = Journal(mode)
        if not os.path.exists(j.path):
            continue
        if mode == "paper":
            runner.reconcile(PaperBroker({}, j.orders()), j, {"updated": [], "errors": []})
        n = S.settle(j)
        out[mode] = {"newly_settled": n, **S.summary(j)}
    return out


def _tips():
    """Start times of games not yet started, from the scoreboard (cheap; no slate build)."""
    from .. import espn
    now = time.time()
    return sorted(t for t in (dt.datetime.fromisoformat(g["start"]).timestamp()
                              for g in espn.slate(C.SPORTS["nba"]) if g["state"] == "pre") if t > now)


def _sleep(seconds):
    """Wait by the wall clock in steps of at most 60 s: one long time.sleep stops counting while the Mac
    sleeps, so a 30-minute wait could end hours late and miss the logging time."""
    end = time.time() + seconds
    while (left := end - time.time()) > 0:
        time.sleep(min(60, left))


def _loop(mode, argv):
    every = float(argv[argv.index("--every") + 1]) if "--every" in argv else 10
    start_before = float(argv[argv.index("--start-before") + 1]) if "--start-before" in argv else 180
    log_before = float(argv[argv.index("--log-before") + 1]) if "--log-before" in argv else C.PAPER_LOG_BEFORE_MIN
    while True:
        tips = _tips()
        if not tips:
            print("no games left to start today; loop finished")
            return
        wait = tips[0] - start_before * 60 - time.time()
        if wait > 0:                      # nothing worth recording yet; re-check the schedule every 30 min
            print(f"{dt.datetime.now():%H:%M} first tip {dt.datetime.fromtimestamp(tips[0]):%H:%M}; "
                  f"cycles start {start_before:.0f} min before it")
            _sleep(min(wait, 1800))
            continue
        slate = _cycle(mode, argv)
        if time.time() >= tips[0] - log_before * 60:
            added = ledger.log_slate(slate)
            if added:
                print(f"logged {len(added)} practice picks for {P.trade_day(time.time())}")
            try:                                  # disciplined parlays: once a day, both venues
                from .. import safe
                got = safe.log()
                if got:
                    print(f"logged {sum(bool(e['legs']) for e in got)} disciplined parlays")
            except Exception as e:
                print(f"disciplined parlays not logged: {type(e).__name__}: {e}")
            try:                                  # the owner's matchup parlays: once a day
                from .. import matchup
                got = matchup.log()
                if got:
                    print(f"logged the matchup check: {sum(r['kind'] == 'leg' for r in got)} legs, "
                          f"{sum(r['kind'] == 'parlay' for r in got)} parlay")
            except Exception as e:
                print(f"matchup parlays not logged: {type(e).__name__}: {e}")
        sys.stdout.flush()
        _sleep(every * 60)


def _status(mode):
    j = Journal(mode)
    day = P.trade_day(time.time())
    rows = [s for s in j.orders().values() if s["day"] == day]
    print(f"{mode}: {len(rows)} orders today ({day})")
    for s in rows:
        o = s["order"]
        print(f"  {s['status']:<15} {o['intent']:<5} {o['label']:<44} {o['venue']:<13} {o['side'].upper():<3} "
              f"{s['filled']:>3}/{o['count']:<3} @ {o['price']:.2f}  {o['game']}"
              + (f"  {s['settle']['outcome']}: {s['settle']['pnl']:+.2f}" if "settle" in s else ""))
    b = j.book(day)
    print(f"  committed ${b.day_cost:.2f} of ${C.TRADING['max_day_cost']:.2f} day limit"
          + "".join(f"; {g} ${v:.2f}" for g, v in b.game_cost.items() if v))
    if risk.killed():
        print("  KILL SWITCH IS ON")


def main(argv):
    try:
        _main(argv)
    except auth.CredentialError as e:
        sys.exit(f"Credentials: {e}")


def _main(argv):
    cmd = argv[0] if argv else "help"
    mode = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else "paper"
    if cmd in ("plan", "paper", "demo", "live"):
        _cycle(cmd, argv)
    elif cmd == "loop":
        _loop(mode, argv)
    elif cmd == "settle":
        print(json.dumps(settle_all((mode,) if len(argv) > 1 else ("paper", "demo", "live")), indent=1))
    elif cmd == "status":
        _status(mode)
    elif cmd == "check":
        brokers = _brokers(mode, None, Journal(mode), argv, sends=False)
        for venue, b in (brokers.items() if isinstance(brokers, dict) else [("paper", brokers)]):
            bal = b.balance()
            print(f"{mode} {venue}: balance " + (f"${bal:.2f}" if bal is not None else "n/a"))
            for o in b.open_orders():
                print(f"  resting {o['market']} {o['side']} {o['remaining']} @ {o['price']:.2f}  ({o['client_id']})")
    elif cmd == "cancel-all":
        j = Journal(mode)
        for o, r in runner.cancel_all(_brokers(mode, None, j, argv, sends=False), j):
            print(f"  {o['label']:<44} {r.status} {r.message}")
    elif cmd == "kill":
        os.makedirs(os.path.dirname(risk.KILL), exist_ok=True)
        with open(risk.KILL, "w") as f:
            f.write(dt.datetime.now().isoformat())
        print(f"kill switch on: {risk.KILL}. Run a cycle or cancel-all to pull resting orders.")
    elif cmd == "unkill":
        if os.path.exists(risk.KILL):
            os.remove(risk.KILL)
        print("kill switch off")
    else:
        print(__doc__)
