"""All tunable numbers and the sport / market mappings live here."""

# Kalshi fees per contract, as a multiple of price * (1 - price).
TAKER_FEE = 0.07      # general taker schedule
MAKER_FEE = 0.0       # player-prop series are "quadratic" (taker-only); game lines charge 0.0175, combos 0.035

MIN_EDGE = 0.02       # minimum expected profit per contract (after fees) to call a leg a bet;
                      # fair values carry roughly +/-2 points of error, so anything smaller is noise
MIN_BET_PRICE = 0.45  # no buys (taken or resting) when the ask is below this (owner's rule, 2026-12-23; 30c first, then 45c). Over the
                      # season, legs bought at the Kalshi ask lost 7-18% under 30c, 13% at 30-35c and 5-12% at
                      # 35-45c; above 45c the floor stops mattering (all legs 45-99c -2.6%, 50-99c -2.7%).
                      # Pricier legs also swing less, so the paper test needs fewer picks to read.
MAKER_MARGIN = 0.02   # resting bids are placed this far below fair value
MIN_SIZE = 25         # contracts available at the quoted price for a leg to be usable
MAX_SPREAD = 0.05     # skip rungs whose bid/ask spread is wider than this
PARLAY_MIN_P = 0.60   # legs below this fair probability never enter a parlay
PARLAY_POOL = 28      # how many of the best legs are combined into parlays

PAPER_BANKROLL = 500.0
KELLY_FRACTION = 0.25
MAX_STAKE_PCT = 0.03
# Practice-pick logging (bot/ledger.py). On 2026-12-22 two rungs on one player lost together
# and 6 of 8 singles sat in one game, so each strategy now holds a player once.
PAPER_MAX_SINGLES = 12
PAPER_MAX_SINGLES_PER_GAME = 3
PAPER_LOG_BEFORE_MIN = 45        # `trade loop` logs the day's picks this long before the first tip

# Disciplined high-probability parlays (owner's recipe, 2026-12-23; bot/safe.py). The filters are
# the least-bad cut of research/high_prob.py: overs priced 90-98c on starters, no blowout
# spread, not a back-to-back. That cut came out about break-even on Kalshi history, so this
# is a forward test of whether it can pay, not a known edge.
SAFE = {
    "stats": ("PTS", "REB", "AST", "3PM", "PRA"),
    "min_price": 0.90, "max_price": 0.98,   # each leg's ask; overs (YES) only, unders were reliably overpriced
    "max_spread_c": 0.06,                   # leg's bid-ask spread
    "min_games": 8, "min_start_share": 0.8, "min_mpg": 28.0,
    "max_game_spread": 10.0,                # sportsbook spread; bigger games risk starters sitting late
    "skip_back_to_back": True, "skip_injury_tag": True,
    "legs": 2, "parlays_per_night": 3,      # per venue; each player used once, legs from different games
    # "cheapest": legs nearest 90c first. On 47 nights of Kalshi history this filter's legs at
    # 90-92c were the only band not below zero (+0.9%, range -3% to +4%), and the parlays pay
    # ~1.2x, so Polymarket's combo fee takes a smaller share. "likeliest" (97-98c legs) paid
    # 1.02-1.06x and came out -0.8% (Kalshi fee) / -3.3% (Polymarket fee).
    "pick": "cheapest",
    "stake": 10.0,                          # paper dollars per parlay
    "min_minutes_to_tip": 15,
    "venues": ("kalshi", "polymarket_us"),
    "kalshi_combo_fee": 0.07,               # taker coefficient on the parlay price
    "pm_app_fee": 0.11,                     # Polymarket US app/web taker tier under $10k 30-day volume
}

# The owner's matchup parlays (second disciplined track, 2026-12-23; bot/matchup.py), his rule as
# stated in the first session. research/backtest_matchup.py found 0 such legs on Kalshi (its PRA
# ladder starts too high), no edge in the season or head-to-head hit-rate tests, and a top-usage x
# weak-defence pattern that was not stable. A forward test on Polymarket US lines, not a known edge.
MATCHUP = {
    "stat": "PRA",
    "min_games": 8, "min_mpg": 25.0,        # who can be a team's top-usage player (as in the backtest)
    "worst_defences": 5,                    # opponent among the 5 teams allowing most PRA to his position
    "min_team_games": 8,                    # team games before a defence is ranked
    "hit": 0.90,                            # share of season games, and of head-to-head games, over the line
    "last_season": 2026,                    # ESPN season id for last season's head-to-head games
    "max_price": 0.98,                      # a dearer leg adds almost nothing to the payout
    "legs_min": 2, "legs_max": 3,           # one parlay a night
    "one_per_game": False,                  # the owner's rule allows same-game legs and Polymarket combos do too;
                                            # same-game pairs of 85-98c legs won together as often as independent
                                            # ones (research/high_prob.py), so nothing to avoid
    "stake": 10.0,
    "single_fee": 0.11,                     # Polymarket US app taker tier, for each leg's as-a-single record
    "min_minutes_to_tip": 15,
    "skip_injury_tag": True,
}

# Crypto paper test (bot/crossfollow.py, owner's request 2026-12-24): buy on Polymarket US the side Kalshi
# favours when their mids for the same 15-minute up/down window differ. research/crypto found +24% on BTC
# minute history (n=102), which minute misalignment alone could produce; this records both live books.
# BTC only until 2026-12-24 13:30 ET; ETH, SOL and XRP added then at the owner's request.
CROSS = {
    # coin -> (Kalshi series, Polymarket US market name; {start} = window start, UTC, e.g. 2026-12-24-0515).
    # Each pair settles on the same CF Benchmarks index (BRTI, ETHUSD_RTI, SOLUSD_RTI, XRPUSD_RTI), 60-second
    # average before the close vs before the open (both venues' rules, read 2026-12-24). Kalshi has no
    # 5-minute markets running (its KXBTC5M series lists none), so Polymarket's 5-minute ones have no match.
    "coins": {
        "btc": ("KXBTC15M", "cpc-btc-updown-15m-{start}z"),
        "eth": ("KXETH15M", "cpceth-eth-updown-15m-{start}z"),
        "sol": ("KXSOL15M", "cpcsol-sol-updown-15m-{start}z"),
        "xrp": ("KXXRP15M", "cpcxrp-xrp-updown-15m-{start}z"),
    },
    "every_s": 5,                               # each coin read once per 5 s; coins spread across it (Kalshi 429s bursts)
    "min_gap": 0.05,                            # |Kalshi mid - Polymarket mid|, the research's threshold
    "min_left_s": 60, "max_left_s": 840,        # more than a minute left, and past the first minute
    "max_spread": 0.03,                         # both books; a wider book makes a fake gap
    "min_depth": 25,                            # shares at Polymarket's best price for the side bought
    "stake": 10.0,
    "delays_s": (0, 5, 10, 30, 60),             # reaction times: the same side bought this long after the signal
    "fill_slack_s": 15,                         # a delayed fill needs a snapshot within half its delay (3-15 s) of its time
    "pm_fee_app": 0.11, "pm_fee_api": 0.0695,   # Polymarket US taker, app tier and API (docs, 2026-12-23)
    "one_per_window": True,                     # first signal per coin per window, so trades are not repeats of one gap
}

# Fast recorder (bot/crossfast.py; owner's request 2026-12-24): the same paper rule as CROSS, read every second from
# live prices on both venues, next to the 5 s recorder. Polymarket's REST books, on the public gateway and the trading
# host alike, are Cloudflare copies up to 30 s old (Cache-Control: public, max-age=30; on 2026-12-24 a 17 s old copy
# was 8 points off the live book), so the 5 s recorder's Polymarket prices are often stale. This one reads
# Both venues' market-data WebSockets (owner's request, 2026-12-24 ~22:30 ET: "both Polymarket and Kalshi should show
# the live feed prices"): Polymarket pushes each book change within ~0.06 s, Kalshi each order-book change within a
# few ms. The rule is checked every tick_s from the books in memory. Reads only: no client here can reach an order,
# cancel or transfer endpoint. (21:11-22:45 ET 2026-12-24 Kalshi was read by signed REST once a second; those trades
# are in data/crypto_fast/follow_polled.json, with delays 0/1/2/3/5/10/30/60 s.)
CROSS_FAST = dict(CROSS, every_s=1.0,           # a routine snapshot per coin; more are written around signals
                  tick_s=0.05,
                  delays_s=(0, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),   # an order from this Mac takes roughly 0.1-0.25 s
                  min_slack_s=0.1,              # each delayed fill is priced from a snapshot taken when it falls due ...
                  early_s=0.0,                  # ... and never from one taken before
                  pm_resubscribe_s=10,          # a new window Polymarket has not listed yet sends nothing: ask again
                  k_resubscribe_s=10,           # no Kalshi book 10 s after asking: ask for a fresh one
                  # No signal (paper trade or real order) unless both books are current (2026-12-25 03:54 ET: the Mac
                  # woke from sleep with the lid shut, Polymarket's feed sent a fresh book at once, Kalshi's link was
                  # dead and its book 14.2 s old, so a 12-pt "gap" against a price Kalshi had left bought SOL Down):
                  stall_s=1.0,                  # a loop gap this long (the Mac slept or the process stalled) ...
                  fresh_s=2.0,                  # ... and then both feeds must have spoken since, and within this
                  max_k_age_s=2.0,              # Kalshi's book of that market changed within this (several times a
                                                # second normally); Polymarket's may sit still while its feed is live
                  # and neither feed may run more than this behind its venue's own timestamps (Kalshi's ts_ms,
                  # Polymarket's transactTime; crossfast.books_current). Added 2026-12-28: at busy moments our Kalshi
                  # book sat 5-20 pts from the price Kalshi was trading at for 1-4 s while it still changed several
                  # times a second, and Polymarket's feed now and then ran 1-24 s late. Normal: a few ms (Kalshi),
                  # ~0.05 s (Polymarket)
                  max_delay_s=0.5,
                  # a delay reading counts this long after it arrived, unless a newer one replaces it: a backlog
                  # delivers late messages many times a second, so it stays measured, while a quiet book whose last
                  # change came late is not held back once its link is on time again
                  delay_hold_s=5.0)

# Late-window variant, tracked on the side and not in the UI (bot/crosslate.py; owner's request 2026-12-24, "maybe
# within the last 3-5 mins", read as 300 to 180 s left, with the whole last 5 minutes down to the 60 s floor next
# to it). Same rule as CROSS otherwise; rebuilt from the recorder's snapshots, so the recorder itself is unchanged.
CROSS_LATE = {"stretches": {"last 5-3 min": (180, 300), "last 5-1 min": (60, 300)},
              # windows closing before this were backfilled from snapshots already looked at when the stretch
              # was chosen (research/crypto/time_in_window.py); only later ones are a clean forward test
              "forward_from": 1798147800}            # 2026-12-24 16:30 ET

# Real-money orders for the crypto test (bot/crosslive.py; owner's request 2026-12-24, built switched off).
# An order goes out only with LIVE_ENABLED, POLYMARKET_US_APPROVED and "enabled" here all True, the loop
# started with `run.py crypto start --live`, Polymarket US keys in ~/.prop-edge/, and no kill file
# (data/crypto/KILL or data/trade/KILL). Otherwise each signal records the order it would have sent.
CROSS_LIVE = {
    "enabled": False,
    # sizes lowered by the owner 2026-12-24 (were $5 / $50 / $25 / $20): the first live run measures real
    # fills against paper, it is not expected to profit, so keep a bad day to about $10
    "stake": 2.00,              # dollars per order, fee included (the paper test uses $10)
    "max_slip": 0.01,           # pay at most 1c above the best offer seen at the signal
    "min_edge": 0.02,           # and keep price + fee at least 2 points under Kalshi's chance for that side
    "fee": 0.0695,              # Polymarket US API taker rate; the 70% rebate on it ends 2026-12-31
    "max_per_window": 2,        # orders per 15-minute window across all coins: the coins move together
    "max_day_cost": 20.00,      # dollars sent per ET day, fees included (about 10 orders at $2)
    "max_day_loss": 10.00,      # no new orders that ET day once settled losses reach this
    "max_open_cost": 6.00,      # dollars in unsettled positions at once
    "max_orders_per_day": 40,
    "timeout_s": 5,             # an order call slower than this is recorded as unknown and looked up later
}

# $1 real-order test on the fast recorder's live-feed signals (bot/fastlive.py; owner's request 2026-12-24 ~22:50 ET,
# after depositing $10). It measures whether an order from this Mac reaches Polymarket US before a gap closes; it is
# not expected to profit. Sends only with LIVE_ENABLED, POLYMARKET_US_APPROVED and "enabled" here all True and the
# fast recorder started with `crypto fast start --live`. CROSS_LIVE (the 5 s recorder, stale prices) stays off.
# Owner's limits (2026-12-24): "$0.20" a bet, "a total of 5 bets", "ONLY BET $1 total" (~23:00 ET); "only do 1 order
# per window, but we can use all 4 coins", "ONLY DO 5 FILLED ORDERS FOR A TOTAL OF $1" (~23:15 ET). The $1 is counted
# at the most each order could cost (bot/fastlive.py module note), so it holds whatever the unverified API details are.
# That test ended at its 5th fill (2026-12-25 04:26 ET, balance $10.0069 -> $9.4019). Owner ~13:50 ET: "Can we continue
# to place real orders until we have exhausted the full $1", the $1 counted as net loss from the starting balance
# (the owner chose "Net loss" over "Money bet"), all four coins: max_loss replaces the 5 fills and the $1 bet in all.
CROSS_PROBE = {
    "enabled": False,           # on 2026-12-24 23:37 to 12-25 04:28 ET and 12-25 14:00 to 16:04 ET ($1 lost in all)
    "stake": 0.20,              # dollars per bet at most, fee included, at the worst case: ~0.36 share near 50c
    "qty_step": 0.01,           # these markets trade in 0.01-share steps (minimumTradeQty, checked 2026-12-24)
    "max_slip": 0.01,           # immediate-or-cancel at most 1c above the best offer seen at the signal
    "min_edge": 0.02,           # and price + fee at least 2 points under Kalshi's chance for that side
    "fee": 0.0695,              # Polymarket US API taker rate (the price rule)
    "budget_fee": 0.11,         # the caps assume the app rate, the higher one, rounded up to the cent
    "max_loss": 1.00,           # net dollars lost since the first live start, ever (fastlive.room): the test ends there
    "min_stake": 0.05,          # the last bet is sized down to what is left of max_loss, but not below this
    "coins": ("btc", "eth", "sol", "xrp"),   # real orders only for these: XRP off 14:20-14:35 ET 2026-12-25 ("can you
                                # disable XRP"), back on at the owner's word ("if XRP is the best coin, then turn it
                                # back on") once its paper trades proved the best of the four
    "max_fills": 30,            # a backstop only (was 5, the first test's limit)
    "max_total_cost": None,     # dollars bet in total, ever (was 1.00 in the first test; max_loss counts instead)
    "max_orders": 3000,         # orders sent in total, filled or not: only a backstop (an unfilled one costs nothing).
                                # 20 until every gap in a window could try (~00:05 ET), 100 until the owner asked to
                                # run "until 5 orders are filled" (2026-12-25 ~01:40 ET; 1 fill in the first 51);
                                # 1000 until the net-loss run (140 sent by then)
    "max_per_window": 1,        # FILLED orders per window across coins (owner, ~23:15 ET; "one order that actually
                                # gets filled", ~00:00 ET): an unfilled one leaves the window open for the next gap
    "min_attempt_gap_s": 2,     # per coin: a gap flickering on and off is not an order per flicker
    "max_open_cost": 1.00,      # dollars in unsettled positions at once
    "timeout_s": 5,             # an order call slower than this is recorded as unknown and looked up later
    "watch_s": 3,               # seconds after the signal over which each real order's market is traced
}

# Simulated real orders on the fast recorder (bot/fastsim.py; owner's request 2026-12-25 ~16:20 ET, "simulate buying
# exactly at the gap like we did with real money ... over the course of the next few days without real money"). Paper
# only, sends nothing: the real test's order (fastlive.plan with CROSS_PROBE) and rules at every gap; it runs whenever
# the fast recorder runs without --live.
CROSS_SIM = {
    "enabled": True,
    "stake": 0.20,              # as the real test, so its fills and fees compare one for one
    "decide_s": 0.2,            # filled only if the feed showed the shares at our limit from the gap to 0.2 s after it:
                                # on the 215 real orders this fills 16, 10 of the 11 real fills (fastsim module note)
    "watch_s": 1.0,             # seconds of our side's book kept per try, to re-score with another rule later
    "big_stake": 10.0,          # also what $10 at the same limit would have got from the feed's book
    "fee": 0.0695,              # Polymarket US API taker rate, rounded up to the cent per order as the real test counted
    "max_per_window": 1,        # filled tries per 15-minute window across coins, as the real test
    "min_attempt_gap_s": 2,     # per coin, as the real test
}

# Three venues side by side on the 15-minute crypto windows (bot/crossgem.py; owner's request 2026-12-25 ~16:40 ET: add
# Gemini, look for arbitrage, and check the follow-Kalshi rule between Gemini and either venue). Reads only.
CROSS_GEM = {
    "tick_s": 0.05,             # as the fast recorder
    "every_s": 1.0,             # one snapshot a second per coin
    "fresh_s": 2.0, "max_k_age_s": 2.0, "stall_s": 1.0,   # current books only, as crossfast.books_current
    "max_delay_s": 0.5,         # and no feed more than this behind its venue's timestamps (Gemini's E too)
    "delay_hold_s": 5.0,        # a reading of Gemini's delay counts this long (as CROSS_FAST)
    "min_gap": 0.05, "max_spread": 0.03, "min_left_s": 60, "max_left_s": 840,   # the fast recorder's gap rule
    "delays_s": (0, 0.1, 0.25, 0.5, 1, 2, 5),   # prices kept after each gap opens
    "fees": {"k": 0.07, "p": 0.0695, "g": 0.07},  # taker rates x p x (1 - p): Kalshi, Polymarket US API, Gemini
}

# Paper forward tests of the 2026-12-25 sweep's leads (bot/leads.py; CLAUDE.md §3 and §4). Kalshi public data only.
LEADS = {
    "stake": 10.0,              # dollars per paper buy, whole contracts
    "taker_fee": 0.07,          # x C x p x (1 - p), rounded up per order, as Kalshi charges these series
    "maker_fee": 0.0175,        # resting NO bids (mentions); Kalshi's maker rate where it charges one (unverified, so
                                # the cautious choice)
    "max_spread": 0.06,         # as every sweep backtest
    "every_s": 60,              # loop period: an entry is priced within about a minute of its time
    "list_every_s": 900,        # open events listed again every 15 minutes
    "settle_every_s": 1800,
    "late_s": 1200,             # an entry reached more than 20 min after its time (Mac asleep, loop stopped) is missed,
                                # not priced late
    "gap_s": 0.4,               # between Kalshi requests
    "rt": {"series": ["KXRT"], "before_s": 7 * 86400, "mid_lo": 0.45, "mid_hi": 0.80},
    "trump": {"series": ["KXTRUMPMENTION", "KXTRUMPMENTIONB", "KXPRESMENTION", "KXDJTJOINTSESSION"],
              "before_s": 3600, "longshot_no": 0.80},
    "ncaamb": {"series": ["KXNCAAMBGAME"], "before_s": 3600, "ask_lo": 0.95, "ask_hi": 0.99,
               "start_from_exp_s": 3 * 3600},   # Kalshi's start = expected expiration - 3 h (ESPN's to 5 min in 97%)
}

# Sports lines, Kalshi against Polymarket US (bot/linelag.py; owner's request 2026-12-28 after a video on "steam
# chasing": does one venue move first, and is a Polymarket price left behind for seconds worth buying?). Paper only,
# reads only. Polymarket US is the only venue we could trade, so a paper buy is always on Polymarket, priced against
# Kalshi's mid as the fair price.
LINES = {
    "leagues": {"cbb": "KXNCAAMB", "nba": "KXNBA"},   # Polymarket US league -> Kalshi series prefix (GAME/SPREAD/TOTAL)
    "start_from_exp_s": 3 * 3600,   # Kalshi's start = expected expiration - 3 h (matched Polymarket's to the minute)
    "match_within_s": 1200,         # a Polymarket game and a Kalshi game must start within 20 min of each other
    "ahead_s": 30 * 3600,           # watch a game from 30 h before its start ...
    "after_s": 4 * 3600,            # ... to 4 h after it
    "lines_per_type": 2,            # spreads and totals: the 2 shared lines each nearest 50c on Kalshi, plus the winner
    "max_pairs": 500,
    "list_every_s": 900, "detail_ttl_s": 3600, "settle_every_s": 1800, "settle_after_s": 3 * 3600,
    "tick_s": 0.1,
    "ping_s": 5, "alive_s": 12,     # quiet markets send nothing for minutes: our pings' answers keep a feed "alive"
    "stall_s": 1.0,                 # a loop gap this long (Mac asleep): no signal until both feeds speak again
    "max_delay_s": 0.5,             # no price from a feed running more than this behind its venue (crossfast.books_current)
    # the paper buy: Polymarket's offer, after its API taker fee, at least min_edge under Kalshi's mid
    "k_max_spread": 0.03,           # Kalshi's mid counts as a fair price only with a spread this tight
    "min_edge": 0.02, "min_px": 0.05, "max_px": 0.95, "min_shares": 5,
    "fee": 0.0695,                  # Polymarket US API taker x p x (1 - p) (its 70% rebate to 12-31 not counted)
    "stake": 10.0, "limit_up": 0.01,   # $10, immediate-or-cancel at the signal's offer + 1c
    "cooldown_s": 300,              # one paper buy per line and side per 5 minutes (quotes flicker)
    "delays_s": (0, 0.25, 0.5, 1, 2, 5, 10, 30),   # Polymarket's book for our side kept at each delay
    "worth_s": (10, 60, 300),       # Kalshi's mid for our side kept at each
    "history_s": 300,
}

# Order execution (bot/trade). Nothing here can send a real order on its own: live
# trading also needs LIVE_ENABLED = True *and* the --live flag on the command line.
TRADING = {
    "bankroll": 500.0,               # dollars committed to the bot; Kelly sizing works from this
    "max_order_cost": 5.00,          # hard cap per order, fees included
    "max_day_cost": 50.00,           # all orders placed today (filled + resting): the most a day can lose
    "max_game_cost": 20.00,          # same, per game, so one game cannot decide the day
    "max_contracts_per_market": 50,
    "max_legs_per_player": 1,        # 4+ and 6+ rebounds on one player win or lose together
    "max_orders_per_day": 25,
    "min_price": 0.05, "max_price": 0.95,
    "min_minutes_before_tip": 15,    # no new orders inside this window
    "cancel_minutes_before_tip": 5,  # resting orders expire (and are cancelled) this long before tip:
                                     # prop markets stay open in-game, where a stale bid gets picked off
    "intents": ("take", "rest"),     # take = buy at the ask now; rest = post a bid below fair value
    "max_quote_age_s": 180,          # never send orders priced from an older slate
}
LIVE_ENABLED = False                 # owner's switch for real money: was on for the fast recorder's $0.20 test only (2026-12-24
                                     # 23:37 to 12-25 04:28 ET, and 14:00 to 16:04 ET, when $1 was lost in all); sports orders
                                     # still need `trade live --live`; bot/trade/__init__.py
TRADING["venues"] = ("kalshi",)      # add "polymarket_us" to send each order to whichever venue is cheaper

# Per-venue fee coefficients on price * (1 - price); makers pay nothing on player props at either.
VENUE_FEES = {
    "kalshi": {"taker": TAKER_FEE, "maker": MAKER_FEE},
    "polymarket_us": {"taker": 0.0695, "maker": 0.0},   # API-trader rate (docs.polymarket.us/fees, 2026-12-22)
}
KALSHI_PROD = "https://external-api.kalshi.com/trade-api/v2"   # Kalshi's recommended trading host
KALSHI_DEMO = "https://external-api.demo.kalshi.co/trade-api/v2"
POLYMARKET_US_API = "https://api.polymarket.us"
POLYMARKET_US_GATEWAY = "https://gateway.polymarket.us"   # public market data, no key
POLYMARKET_QUOTES = True             # add Polymarket US prices to each slate for comparison
POLYMARKET_TTL_S = 1800              # refresh them every 30 min: ~3.5 MB per game per fetch, comparison only
# Owner's go-ahead for real Polymarket US orders. Polymarket's docs (read 2026-12-24) let any
# identity-verified retail account make API keys with no approval step; the conformance/written-
# approval clause read on 2026-12-22 (s. I.19) appears to be in the institutional participant
# agreement. Set True only when the owner decides to trade live there.
POLYMARKET_US_APPROVED = False       # was on for the fast recorder's $0.20 test (2026-12-24 23:37 to 12-25 04:28 ET, 14:00 to 16:04 ET)

# stat key -> Kalshi series, DraftKings prop names as ESPN reports them, ESPN game-log stat names
SPORTS = {
    "nba": {
        "label": "NBA", "espn": "basketball/nba", "pm_league": "nba",
        "alias": {"GS": "GSW", "WSH": "WAS", "NY": "NYK", "SA": "SAS", "NO": "NOP", "UTAH": "UTA"},
        "stats": {
            "PTS": {"label": "points", "series": "KXNBAPTS", "pm": "basketball_player_points", "ou": "Total Points",
                    "ms": "Points Milestones", "log": ["points"]},
            "REB": {"label": "rebounds", "series": "KXNBAREB", "pm": "basketball_player_rebounds", "ou": "Total Rebounds",
                    "ms": "Rebounds Milestones", "log": ["totalRebounds"]},
            "AST": {"label": "assists", "series": "KXNBAAST", "pm": "basketball_player_assists", "ou": "Total Assists",
                    "ms": "Assists Milestones", "log": ["assists"]},
            "3PM": {"label": "threes", "series": "KXNBA3PT", "pm": "basketball_player_threes", "ou": "Total 3-Point Field Goals",
                    "ms": "3-Point Field Goals Milestones",
                    "log": ["threePointFieldGoalsMade-threePointFieldGoalsAttempted"]},
            "PRA": {"label": "pts+reb+ast", "series": "KXNBAPRA", "pm": "basketball_player_points_rebounds_assists",
                    "ou": "Total Points, Rebounds, and Assists",
                    "ms": "Points + Assists + Rebounds Milestones",
                    "log": ["points", "totalRebounds", "assists"]},
        },
    },
    "nfl": {
        "label": "NFL", "espn": "football/nfl",
        "alias": {"WSH": "WAS", "JAX": "JAC"},
        "stats": {
            "REC YDS": {"label": "receiving yards", "series": "KXNFLRECYDS",
                        "ou": "Total Receiving Yards (incl. overtime)",
                        "ms": "Receiving Yards Milestones", "log": ["receivingYards"]},
            "RUSH YDS": {"label": "rushing yards", "series": "KXNFLRSHYDS",
                         "ou": "Total Rushing Yards (incl. overtime)",
                         "ms": "Rushing Yards Milestones", "log": ["rushingYards"]},
            "PASS YDS": {"label": "passing yards", "series": "KXNFLPASSYDS",
                         "ou": "Total Passing Yards (incl. overtime)",
                         "ms": "Passing Yards Milestones", "log": ["passingYards"]},
            "REC": {"label": "receptions", "series": "KXNFLREC",
                    "ou": "Total Receptions (incl. overtime)",
                    "ms": "Receptions Milestones", "log": ["receptions"]},
        },
    },
}
