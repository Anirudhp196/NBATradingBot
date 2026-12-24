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

# Real-money orders for the crypto test (bot/crosslive.py; owner's request 2026-12-24, built switched off).
# An order goes out only with LIVE_ENABLED, POLYMARKET_US_APPROVED and "enabled" here all True, the loop
# started with `run.py crypto start --live`, Polymarket US keys in ~/.prop-edge/, and no kill file
# (data/crypto/KILL or data/trade/KILL). Otherwise each signal records the order it would have sent.
CROSS_LIVE = {
    "enabled": False,
    "stake": 5.00,              # dollars per order, fee included (the paper test uses $10)
    "max_slip": 0.01,           # pay at most 1c above the best offer seen at the signal
    "min_edge": 0.02,           # and keep price + fee at least 2 points under Kalshi's chance for that side
    "fee": 0.0695,              # Polymarket US API taker rate; the 70% rebate on it ends 2026-12-31
    "max_per_window": 2,        # orders per 15-minute window across all coins: the coins move together
    "max_day_cost": 50.00,      # dollars sent per ET day, fees included
    "max_day_loss": 25.00,      # no new orders that ET day once settled losses reach this
    "max_open_cost": 20.00,     # dollars in unsettled positions at once
    "max_orders_per_day": 40,
    "timeout_s": 5,             # an order call slower than this is recorded as unknown and looked up later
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
LIVE_ENABLED = False                 # owner's switch for real money; see bot/trade/__init__.py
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
POLYMARKET_US_APPROVED = False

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
