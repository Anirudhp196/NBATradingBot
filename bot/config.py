"""All tunable numbers and the sport / market mappings live here."""

# Kalshi fees per contract, as a multiple of price * (1 - price).
TAKER_FEE = 0.07      # general taker schedule
MAKER_FEE = 0.0       # player-prop series are "quadratic" (taker-only); game lines charge 0.0175, combos 0.035

MIN_EDGE = 0.02       # minimum expected profit per contract (after fees) to call a leg a bet;
                      # fair values carry roughly +/-2 points of error, so anything smaller is noise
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
# Polymarket US's participant agreement (s. I.19) requires conformance tests and written approval
# before API use in live production. Set True only once the owner has that approval.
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
