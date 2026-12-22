# Prop Edge — sports prop research for Kalshi (paper-trading stage)

Prices every NBA player-prop "N or more" market on Kalshi against a sportsbook's
ladder with the bookmaker margin removed, flags the legs Kalshi sells for less than
that fair value, builds 2–3 leg parlays from them, and paper-trades the picks.
No orders are placed and no account is needed yet.

    python3 run.py                # UI at http://127.0.0.1:8787
    python3 run.py build nba      # print tonight's parlays in the terminal
    python3 run.py log nba        # record tonight's paper picks (also a button in the UI)
    python3 run.py settle         # settle paper picks from Kalshi results

Python 3.11, standard library plus `certifi`. No API keys.

## The idea, and the evidence behind it

The starting idea was "parlay 2–3 high-probability alternate lines chosen by matchup
research". The research (Research tab, and `research/`) says that as stated it does not
have an edge, and points at what does:

1. **High-probability lines are priced about right.** 12,267 Kalshi NBA points markets,
   57 game days: buying YES at 65–99¢ at the pre-game ask returned −0.4% to −1.0%
   after fees (95% ranges span zero). Buying NO at those prices returned −2% to −5%.
   A high hit rate and a profit are different things.
2. **The same lines bought with a resting bid returned about +3%** in the best case
   (every order filled). Prop series charge no fee on resting orders. Real fills will
   be worse than that because the orders that fill are disproportionately the bad ones.
3. **Short parlays on Kalshi cost about the product of their legs** (45 live cross-game
   combos: 2% above leg mids, 2% below leg asks). A 2–3 leg parlay multiplies whatever
   edge its legs have; it creates none. Published data puts the markup far higher on
   long and longshot parlays.
4. **Outside studies agree**: sports prices on these venues are close to calibrated;
   takers lose and liquidity providers earn roughly 1–2%; two independent hobby
   backtests found matchup and defence-vs-position research added nothing over the
   sportsbook line; copying leaderboard wallets mostly copies luck.

So the strategy is: **treat the sportsbook ladder as fair value, buy a Kalshi leg only
when it is cheaper than that by more than the fee, prefer resting bids, parlay only
legs that each pass, and prove it on paper before using money.**

## What the code does

| File | Role |
|---|---|
| `bot/config.py` | Every threshold, fee rate and sport/market mapping |
| `bot/kalshi.py` | Public market data: prop ladders, settled results |
| `bot/espn.py` | Schedule, rosters and injuries, game logs, DraftKings prop prices (unofficial endpoints) |
| `bot/fair.py` | De-vig: two-sided main line directly; one-sided milestone ladder by subtracting the vig measured at the main line |
| `bot/edge.py` | Fee, expected value, resting-bid price, Kelly stake, parlay construction |
| `bot/pipeline.py` | Joins the above into one slate JSON (`data/slates/`) |
| `bot/ledger.py` | Paper picks, settlement, per-strategy results, price snapshots (`data/snapshots/`) |
| `run.py`, `web/index.html` | Local server and single-page UI |
| `research/` | Scripts and results for the calibration backtest |

Rules (all in `config.py`): bet candidate = ask at least 2¢ under fair after the
0.07·p·(1−p) taker fee, two-sided quote, 25+ contracts, player has a two-sided
sportsbook line. Resting bid = fair − 2¢. Parlay legs need fair ≥ 60%. Stake =
quarter Kelly, capped at 3% of bankroll.

The ledger logs three strategies per slate so they can be compared: single legs that
pass, best-value parlays, and most-likely-to-hit parlays (the original habit, as baseline).

## Known limits — read before trusting a number

- **One reference book.** Fair value is DraftKings via ESPN's feed. A flagged leg means
  DraftKings and Kalshi disagree; it may be Kalshi lagging (edge) or the feed being stale
  (no edge). ESPN's `lastUpdated` field is not reliable.
- **Vig model is fitted on one slate** (589 rungs, 2026-12-22). Refit from `data/snapshots/`.
- **NFL is not priced.** ESPN lists NFL prop lines without prices. Needs a paid feed.
- **Same-game correlation is not modelled.** Same-game parlays are shown but flagged.
- **Parlay prices are estimates** (product of leg asks). Real combo prices come from a
  request-for-quote auction and need an authenticated account.
- **Backtest covers points props only**, hourly candles, tip-off inferred from expiry time.

## Next steps, in order

1. **Run the paper test nightly** (`log` before the first tip, `settle` next morning) for
   a few weeks. Add a scheduled snapshot every 10–15 minutes until tip so closing prices exist.
2. **Add closing-line value** to the ledger: entry price vs the last snapshot before tip,
   and vs the closing fair value. This shows edge in ~50–100 picks; profit needs several hundred.
3. **Add a second reference** and require agreement: Pinnacle's guest endpoint
   (`guest.api.arcadia.pinnacle.com/0.1/leagues/487/...`, NBA props, unofficial) or
   The Odds API ($30/month, `player_points_alternate` etc., also covers NFL).
4. **Extend the backtest** to rebounds, assists, threes and NFL yardage with the scripts in `research/`.
5. **Poll for news gaps**: the NBA injury report PDF updates every 15 minutes
   (`ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMPM.pdf`); re-price
   on every change and log how long Kalshi takes to move.
6. **Only then, execution** — resting limit orders first, small size, on Kalshi's demo
   environment (`external-api.demo.kalshi.co`) before production.

## Execution reference (for step 6)

- **Kalshi**: REST `https://external-api.kalshi.com/trade-api/v2`; auth headers
  `KALSHI-ACCESS-KEY / -TIMESTAMP / -SIGNATURE` (Ed25519 or RSA-PSS over
  `timestamp + METHOD + path`); orders `POST /portfolio/events/orders`. Combos: create the
  combo market with `POST /multivariate_event_collections/{collection}` (collection
  `KXMVESPORTSMULTIGAMEEXTENDED-R`), then `POST /communications/rfqs`, then accept a quote.
  Fees per series via `GET /series/{ticker}` (`fee_type`): props taker-only; game lines add
  a 0.0175 maker fee; combos 0.07 taker / 0.035 maker. Basic tier ≈ 20 reads/s, 10 writes/s.
- **Polymarket US** (the only Polymarket a US resident can trade): public data
  `https://gateway.polymarket.us`, trading `https://api.polymarket.us`, Ed25519 keys from a
  verified account, same "N+" ladders, no sandbox. The international site blocks new US positions.
- The Kalshi developer agreement limits API use to your own trading and prohibits
  redistributing its data.

## Other markets worth a look later

Ranked by the evidence found, for a small account:
resting orders on niche sports and weather markets (wider gaps, fewer professional
makers, free forecast data); Kalshi's liquidity incentive payments for resting orders;
selling over-bought YES in "mentions" and entertainment markets (largest measured gap,
real insider risk — tiny size). Avoid: crypto 5–15 minute markets (latency race),
long or longshot parlays, paid signal bots, copying leaderboard wallets.
# NBATradingBot
