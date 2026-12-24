# Prop Edge — sports prop research for Kalshi (paper-trading stage)

Prices every NBA player-prop "N or more" market on Kalshi against a sportsbook's
ladder with the bookmaker margin removed, flags the legs Kalshi sells for less than
that fair value, builds 2–3 leg parlays from them, and paper-trades the picks.
Order execution for Kalshi and Polymarket US is built and tested offline but switched
off: it runs in paper mode until you connect an account (see "Placing real orders").

    python3 run.py                # UI at http://127.0.0.1:8787
    python3 run.py build nba      # print tonight's parlays in the terminal
    python3 run.py log nba        # record tonight's paper picks by hand (the loop does it)
    python3 run.py settle         # next morning: score practice picks and practice orders

    python3 run.py trade loop paper --every 10   # leave running on game days: records prices,
                                  # practises orders, logs picks 45 min before the first tip
    python3 run.py trade plan     # orders a cycle would send right now (sends nothing)
    python3 run.py safe           # tonight's disciplined 2-leg parlays (safe log records them)
    python3 run.py matchup        # tonight's check of the matchup rule (matchup log records it)
    python3 run.py crypto start   # crypto paper test in the background (crypto stop / crypto status)

Python 3.11, standard library plus `certifi`; real venues also need `cryptography`.
Tests: `python3 -m unittest discover -s tests`.

## The idea, and the evidence behind it

The starting idea was "parlay 2–3 high-probability alternate lines chosen by matchup
research". The research (`research/` and `research/findings.json`) says that as stated it does not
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
5. **First night scored (2026-12-22, one night only):** across 633 Kalshi rungs, DraftKings'
   de-vigged price predicted results no better than Kalshi's own mid (Brier 0.1686 vs
   0.1681), and where the two disagreed by 3+ points the results sat closer to Kalshi.
   That leans against "Kalshi lags the sportsbook" but settles nothing yet
   (`research/score_slate.py 20261222`).
6. **Usage × defence-vs-position × hit-rate rule** (`research/backtest_matchup.py`, 4,991
   Kalshi PRA rungs, 55 nights): Kalshi rarely lists a line low enough for a star to have
   cleared it 90% of the time. On the lines it does list, season and head-to-head hit rates
   added nothing beyond the price. Top-usage players did worse the better the opponent
   defended their position (−23% against the top 5), but that is not yet a profitable rule.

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
| `bot/polymarket_us.py` | Polymarket US public prices, matched to each Kalshi leg |
| `bot/trade/` | Order execution: plan, risk limits, journal, paper / Kalshi / Polymarket US brokers |
| `run.py`, `web/index.html` | Local server and single-page UI |
| `research/` | Scripts and results for the calibration backtest; `score_slate.py` scores one night's snapshots |

Rules (all in `config.py`): bet candidate = ask at least 2¢ under fair after the
0.07·p·(1−p) taker fee, ask 45¢ or more (cheaper legs lost 5–18% at the ask over the
season; the floor also blocks resting bids), two-sided quote, 25+ contracts, player has a two-sided sportsbook line. Resting bid = fair − 2¢. Parlay legs need fair ≥ 60%. Stake =
quarter Kelly, capped at 3% of bankroll.

The ledger logs three strategies per slate so they can be compared: single legs that
pass, best-value parlays, and most-likely-to-hit parlays (the original habit, as baseline).
A separate track, **disciplined 2-leg parlays** (`bot/safe.py`), applies the owner's
high-probability habit strictly: overs priced 90–98¢ on starters playing 28+ minutes, no
back-to-backs, no game spread of 10+, no injury tag, two legs from different games, up to
three a night, logged for Kalshi and Polymarket US lines side by side and scored from box
scores. On Kalshi history it was about break-even; its tab in the UI shows whether it pays.

A second track, **matchup parlays** (`bot/matchup.py`), tests the owner's original rule as
stated: each team's top-usage player against one of the 5 defences allowing the most PRA to
his position, on the highest Polymarket US PRA line he cleared in 90%+ of season and
head-to-head games, 2–3 legs a parlay. Most nights will have 0–1 qualifying legs, so every
leg is also tracked on its own.

A **crypto paper test** (`bot/crossfollow.py`) watches the 15-minute "up or down" markets for BTC, ETH,
SOL and XRP, listed on both Kalshi and Polymarket US with the same rule. When their prices differ by 5+
points it paper-buys the side Kalshi favours on Polymarket, priced at the signal and 5, 10, 30 and 60 s later.
Research on minute history suggested +24% (102 cases), possibly a timing artefact; the live test
decides. Tennis, weather and the rest of crypto showed no edge (CLAUDE.md §3). A real-money step
(`bot/crosslive.py`) is built but off: with every switch on and keys in `~/.prop-edge/`,
`python3 run.py crypto start --live` sends $5 immediate-or-cancel buys on Polymarket US at each signal,
with per-window and daily caps; `crypto check` tests the keys, `crypto kill` stops real orders.

The UI has one tab per strategy you bet: Disciplined parlays, Matchup parlays, DraftKings
parlays (best-value), Single legs and Crypto (paper test). The most-likely baseline parlays, practice orders and the
research are still logged and scored, just not shown; `run.py settle` prints them.

Each strategy takes a player at most once (two rungs on one player win or lose together),
and singles are capped at 3 per game and 12 per day. Picks are logged once a day, 45
minutes before the first tip, so they use near-final prices.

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

1. **Run the paper test nightly** for a few weeks: `trade loop paper --every 10` on game
   days (snapshots every 10 minutes until tip, picks logged 45 minutes before the first
   game), `settle` the next morning.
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

## Placing real orders (built, switched off)

`bot/trade/` turns the slate into orders and runs the same cycle in every mode:
reconcile open orders → cancel stale bids → plan → check limits → send → write the journal.

- **take** legs (bet rule passed): limit order at the ask, immediate-or-cancel.
- **rest** legs: post-only bid at fair − 2¢ that expires 5 minutes before tip (prop
  markets keep trading in-game, where a forgotten bid gets picked off).
- Each order goes to whichever enabled venue is cheaper after fees
  (`TRADING["venues"]`, Kalshi only by default).
- Limits in `config.TRADING`: $5 per order, $50 per day, $20 per game, one leg per
  player, 25 orders per day, no orders inside 15 minutes of tip, no orders from prices
  older than 3 minutes. A lost network reply is never resent; the next cycle looks the
  order up instead. `trade kill` stops everything.

Going live, in order (each step is yours to take):

1. Kalshi demo account at demo.kalshi.co → API key → save as `~/.prop-edge/kalshi-demo.json`
   (format in `bot/trade/auth.py`; keys are refused if stored inside this folder).
2. `trade check demo`, then a few nights of `trade loop demo --every 10` next to paper.
3. Fund exchange shard 3 on Kalshi (NBA markets; API orders do not move money between
   shards), create a real key with location attestation, set small limits.
4. `LIVE_ENABLED = True` in `config.py`, then `trade live --live`.
5. Polymarket US: identity-verified account, then an API key from polymarket.us/developer
   (no approval step for retail accounts, per its docs, read 2026-12-24), then
   `POLYMARKET_US_APPROVED = True`. It has no demo.

## Other markets worth a look later

Ranked by the evidence found, for a small account:
resting orders on niche sports and weather markets (wider gaps, fewer professional
makers, free forecast data); Kalshi's liquidity incentive payments for resting orders;
selling over-bought YES in "mentions" and entertainment markets (largest measured gap,
real insider risk — tiny size). Avoid: crypto 5–15 minute markets (latency race),
long or longshot parlays, paid signal bots, copying leaderboard wallets.
# NBATradingBot
