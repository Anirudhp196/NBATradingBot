# Agent context — Prop Edge (Kalshi / Polymarket sports prop bot)

Read this before changing anything. It records the owner's goal, what was built on
2026-12-22, the evidence behind the strategy, every external endpoint with its
gotchas, and the ordered plan. `README.md` is the short human overview; this file is
the fuller source of truth.

## 1. Owner's goal and standing decisions

- **Goal:** an automated bot that makes consistent, low-variance profit on prediction
  markets — Kalshi and Polymarket first, others later. Start with NBA and NFL player
  props and team props.
- **Owner's current manual approach:** 2–3 leg parlays of high-probability alternate
  lines chosen by matchup research, plus tailing a few bettors. About $100 profit so far.
- **Plan agreed in the first session:** test strategies on a small sample with paper
  trades, and connect real money only after they prove profitable.
- **Decisions already made — do not revisit without the owner:**
  - Do **not** wire in The Odds API (or any paid feed) for now (decided 2026-12-22).
  - No account credentials and no real or demo orders yet. Order-execution code exists
    (`bot/trade/`, built 2026-12-22 at the owner's request so going live later is easy)
    but is switched off: `LIVE_ENABLED = False`, no keys on disk, only paper mode used.
- **Before any real-money or account-touching step, ask the owner.** That includes
  creating API keys, placing orders (even on a demo environment), and paying for data.
- The owner's machine is in the US. Polymarket's international site blocks new US
  positions; Polymarket US is the tradable venue.

## 2. Current state

Working, verified on the 2026-12-22 NBA slate (3 games):

- `python3 run.py` serves a UI at http://127.0.0.1:8787 (tabs: Top bets, Parlays, All
  markets, Games & injuries, Paper results, Research). Deep links: `#top` (default),
  `#parlays`, `#legs`, `#games`, `#paper`, `#research`. Top bets ranks the legs that pass
  the bet rule (by expected return, expected profit at the quarter-Kelly paper stake, or
  chance to win), then resting-bid candidates by return if filled, then the three
  parlays the logger would pick. Rows flag thin size, a second leg on the same player,
  injuries, and legs already in today's paper test.
- **The UI is NBA-only** (owner's request, 2026-12-22): the NFL toggle was removed until
  NFL has a priced feed. The server and CLI still accept `nfl`.
- `python3 run.py build nba` prints the top parlays; `log nba` records paper picks;
  `settle` settles them from Kalshi results.
- The pipeline priced about 1,227 legs (887 tradable); 8 passed the bet rule and 33
  qualified for a resting bid. The average tradable leg was worth 6.5% less than its
  cost after fees.
- **2026-12-22 results** (settled 2026-12-23; `settle` verified on real results): the 14
  practice picks lost $15.96 on $120. Singles won 5 of 8 (expected 5.4), −$6.99; best-value
  parlays 1 of 3, −$5.43; baseline parlays 2 of 3, −$3.54. Two rungs on Caleb Martin lost
  together (−$17.51), and the largest stake (83¢ leg, $15) lost. The 8 practice orders
  placed an hour later by the same rule made +$12.82; the 3 resting bids never filled.
  One night: noise. What it changed is in §3 and §4.
- The 15 picks logged at 2:24 AM on 2026-12-23 (17 h before tip) were removed at the
  owner's request; backup in `data/ledger.backup-2026-12-23.json`. Picks are now logged
  by `trade loop paper` 45 minutes before the first tip.

Not working or not verified:

- **NFL is not priced.** ESPN's feed lists NFL prop lines with no prices, so
  `fair.build_ladders` returns nothing and the slate has zero legs (a warning is shown).
- The UI was checked only by headless screenshots (Top bets, All markets, Paper, and a
  520px-wide mobile view). Clicking, sorting and expanding rows were not exercised in a
  real browser.
- Tests: `tests/` (unittest, 39 tests, no network) cover order planning, risk limits,
  the journal, paper cycles, practice-pick limits, order settlement, both venue clients' request format and signing, credential
  checks, Polymarket matching and venue routing. Nothing else is tested.
- **Execution layer** (`bot/trade/`, `python3 run.py trade …`): plan → risk check → send →
  journal, identical for paper, Kalshi demo and live. Verified only in paper mode and
  against fake transports. No request has been sent to an authenticated endpoint, so the
  venue clients' field names come from the docs alone (read 2026-12-22, see §7). One paper
  cycle ran on 2026-12-22 (8 takes filled, 3 resting bids) in `data/trade/paper.jsonl`;
  `run.py settle` now scores practice orders too (`bot/trade/settle.py`).
- **Polymarket US prices** are attached to every leg (`alt.polymarket_us`); 1,247 of 1,255
  legs matched on 2026-12-22. Median ask difference vs Kalshi 0¢. Shown in the UI's leg
  detail and as a tag when cheaper. Routing orders there is off by default.

## 3. Evidence (why the strategy is what it is)

Own measurements (scripts and numbers in `research/`, also shown in the Research tab):

| Finding | Number | Sample |
|---|---|---|
| Buy YES at the pre-game ask, price 65–99¢ | −0.4% to −1.0% after fees; 95% ranges span zero | 12,267 Kalshi NBA points markets, 57 game days (2026-10-27 to 12-21) |
| Buy NO at the ask, price 65–99¢ | −2.1% to −5.4% | same |
| Buy YES with a resting bid at the best bid | +2.4% to +3.6% (best case: assumes every order fills, no adverse selection) | same |
| Kalshi mid price calibration | within ~2 points of realised frequency in every band | same |
| Cross-game parlay price vs product of leg mids / asks | median +2.1% / −1.7% | 45 live combos, one 30-minute window |
| DraftKings milestone vig vs Kalshi mid | ~3.3 probability points, 2.3 on longshots, ~4 on heavy favourites | 589 rungs, one slate |
| Kalshi vs DraftKings no-vig on liquid rungs | within about 1¢ | spot check, one game |
| DraftKings fair vs Kalshi mid as a predictor | Brier 0.1686 vs 0.1681: no better | 633 YES rungs, 184 player-stats, 2026-12-22, last snapshot ~5 PM ET |
| Where they disagreed by ≥ 3 points | results sat closer to Kalshi both ways (fair above: hit 48% vs Kalshi 49%, fair 53%; fair below: hit 40% vs Kalshi 32%, fair 28%) | 31 + 25 rungs, one night, correlated within players |
| Gap closing on flagged legs, ~70 min | Kalshi ask +0.3¢, DraftKings fair −0.6¢ | 13 legs, 2026-12-22 |

The 2026-12-22 rows are one night and do not settle anything, but they lean against the
premise that Kalshi lags DraftKings. Snapshots then covered only 3:49–5 PM ET, so there
was no closing price; scheduled snapshots (`trade loop`) fix that.

Backtest method and caveats: last hourly candle ending at or before tip; tip-off
assumed to be `expected_expiration_time` − 3h; quotes with spread > 6¢ dropped;
confidence intervals resample whole game days; points props only.

Outside research (collected by sub-agents; items marked * were not independently
re-read by the main session):

- Sports prices on Kalshi/Polymarket are close to calibrated; the favourite-longshot
  bias seen in other categories is weak or absent in pre-game sports.*
- Takers lose and makers earn roughly 1–2% per trade gross; the maker edge is shrinking.*
- Two open-source NBA projects found matchup, defence-vs-position and back-to-back
  features added nothing over the sportsbook line, and that most real prop edges came
  from Kalshi lagging a sportsbook move.*
- Tailing: a 1.72M-account Polymarket study found ~3% of accounts skilled and most top
  earners lucky.*
- No published calibration study of player props existed; the table above fills that gap.
- Sources: Bürgi/Deng/Whelan (gwu.edu/~forcpgm/2026-001.pdf), Becker
  (jbecker.dev/research/prediction-market-microstructure), Bartlett/O'Hara
  (conference.nber.org/conf_papers/f243677.pdf), github.com/benakoka/sports-betting-model,
  github.com/crazyed35/NBA-Kalshi-advantage. Reddit was unreachable and YouTube yielded
  nothing usable.

**Conclusion the owner has been told:** picking likely legs wins often and still loses
about the fee. Profit has to come from buying legs below fair value, preferably with
resting orders. A flagged leg is a disagreement between two markets, not a proven edge.

## 4. Strategy rules as implemented (`bot/config.py`)

- **Fair value** of "player N+ stat": DraftKings ladder with margin removed.
  - Two-sided main line: proportional de-vig (`p_over / (p_over + p_under)`).
  - One-sided milestone rungs: subtract the vig measured at the main line (milestone
    price minus de-vigged over price, clamped 1–7 points; median of the stat or 3.3 points
    when the player has no main line), scaled down on longshots and up on favourites
    (`fair._strip`). A constant odds-ratio de-vig was tried first and produced ~100 false
    edges per slate — do not go back to it.
  - Kalshi rung not on the book's ladder: logit interpolation between neighbours; no
    extrapolation.
- **Bet candidate:** `fair − ask − 0.07·ask·(1−ask) ≥ 0.02`, two-sided quote, spread ≤ 5¢,
  ≥ 25 contracts at the ask, and the player has a two-sided main line.
- **Resting bid:** `floor(fair − 0.02)` in cents, never at or above the ask; shown when it
  would be the best bid and fair ≥ 50%.
- **Parlays:** 2–3 legs, one rung per player and stat, each leg fair ≥ 60% with a main
  line. Joint probability = product (valid across games only; same-game combos are
  flagged, not modelled). Price estimate = product of leg asks.
  - `value` list: best return after fees. `hit` list: highest probability regardless of
    price (the owner's original habit, kept as the baseline).
- **Stake:** quarter Kelly capped at 3% of a $500 paper bankroll; parlays flat 1%.
- **Paper strategies logged per slate:** `edge-singles`, `edge-parlay`, `hit-rate-parlay`.
  The test that matters is edge vs baseline over a few hundred picks.
  - Since 2026-12-23 each strategy holds a player at most once, and singles are capped at
    3 per game and 12 per day (`PAPER_MAX_SINGLES*`). 2026-12-22 picks predate this.
  - Logged once per ET day, 45 minutes before the first tip (`PAPER_LOG_BEFORE_MIN`), by
    `trade loop paper`. The UI's manual log button asks for confirmation if earlier.

## 5. Code map

| Path | Role |
|---|---|
| `run.py` | CLI and stdlib HTTP server (port 8787). Routes: `/`, `/api/slate?sport=&refresh=1`, `/api/ledger`, `/api/research`, `POST /api/log?sport=`. Slate cached 120 s in memory. `/api/ledger` settles first; if Kalshi is unreachable it returns the saved ledger with a `warning`. |
| `bot/config.py` | All thresholds, fee rates, and per-sport mappings (Kalshi series ↔ DraftKings prop names ↔ ESPN game-log stat names ↔ team-abbreviation aliases). |
| `bot/net.py` | `get_json(url, ttl)`: certifi TLS context, gzip, retry on 429/5xx, disk cache in `data/cache/`. |
| `bot/kalshi.py` | `markets(series)`, `rungs(series)` (flattened prop rungs), `results(tickers)`. |
| `bot/espn.py` | `slate`, `roster` (with injuries), `props` (DraftKings via ESPN), `gamelog`, `norm` (name matching). |
| `bot/fair.py` | `build_ladders(items, stats_cfg)`, `fair_at(ladder, k)`. |
| `bot/edge.py` | `fee`, `price_leg`, `maker_bid`, `kelly_stake`, `build_parlays`. |
| `bot/pipeline.py` | `build(sport)` → slate dict, also written to `data/slates/{sport}_latest.json`. |
| `bot/ledger.py` | `snapshot`, `log_slate` (per-player and per-game limits), `settle`, `summary`. Files: `data/ledger.json`, `data/snapshots/{sport}_{YYYYMMDD}.jsonl`. |
| `bot/polymarket_us.py` | Public Polymarket US data: `events`, `find_event` (by start time + team), `ladder`, `quote` (name match with surname+initial fallback). |
| `bot/trade/` | Execution. `model` (Order, Result, Broker interface, `taker_fee` rounded up per order), `plan` (slate → orders, venue routing), `risk` (limits, kill switch `data/trade/KILL`), `journal` (append-only `data/trade/{mode}.jsonl`), `paper`, `kalshi`, `polymarket_us`, `auth` (keys from `~/.prop-edge/`, signing), `runner` (`reconcile`, `cycle`), `settle` (score filled orders), `cli` (incl. `loop`). |
| `tests/` | `python3 -m unittest discover -s tests`. `test_trade.py` (stdlib only), `test_venues.py` (needs `cryptography`). |
| `web/index.html` | Single-file UI, vanilla JS, no build step. |
| `research/` | `kget.py`, `download_settled.py`, `pull_pregame.py`, `calib2.py`, `findings.json`. Run from inside the folder: download → pull → calib2, each with a series ticker. |

Slate leg fields: `id` (`ticker:side`), `ticker`, `side` (yes/no), `label`, `player`,
`aid` (ESPN athlete id), `team`, `injury`, `game`, `game_id`, `start`, `stat`, `k`,
`price` (ask for that side), `best_bid`, `spread`, `size`, `volume`, `fair`, `src`
(exact/interp), `edge` (fair − price), `cost`, `ev`, `roi`, `maker_bid`, `usable`,
`verdict` (bet/rest/pass), `book{line,p_over,hold}`, `hist{n,season,l10,l5,avg,avg_l5,
last,opps,min_avg,min_l5}`, `notes[]`, `alt{polymarket_us{market,price,best_bid,spread}}`.
The NO side of a rung is priced as `1 − yes_bid` on both venues.

Conventions: Python 3.11, standard library plus `certifi`; `cryptography` is imported
only by `bot/trade/auth.py` for real venues. Keys never inside the project folder. Keep
tunables in `config.py`; comments explain why, not what.

## 6. External endpoints and gotchas

**Kalshi** (reads need no auth; base used here `https://api.elections.kalshi.com/trade-api/v2`,
also `https://external-api.kalshi.com/trade-api/v2`)

- `GET /markets?series_ticker=&status=open|settled&limit=1000&cursor=`; batch lookup
  `GET /markets?tickers=a,b,c` (20 per call used).
- Prices are strings: `yes_bid_dollars`, `yes_ask_dollars`, sizes `yes_bid_size_fp`,
  `yes_ask_size_fp`. Threshold is `floor_strike` (14.5 means "15+") with
  `strike_type: "greater"`; player name is `yes_sub_title` before the colon. Settled
  markets carry `result: "yes"|"no"`.
- Tickers: event `{SERIES}-{YY}{MON}{DD}{AWAY}{HOME}` (date is the US local date), prop
  market `…-{TEAM}{INITIAL}{SURNAME}{digits}-{threshold}`.
- Prop series: NBA `KXNBAPTS`, `KXNBAREB`, `KXNBAAST`, `KXNBA3PT`, `KXNBAPRA`, `KXNBASTL`,
  `KXNBABLK`; NFL `KXNFLRECYDS`, `KXNFLREC`, `KXNFLRSHYDS`, `KXNFLPASSYDS`, `KXNFLPASSTDS`,
  `KXNFLANYTD`. Game lines: `KX{NBA|NFL}GAME`, `…SPREAD`, `…TOTAL`, `…TEAMTOTAL`. `…PROT`
  variants settle differently if a player exits early — not handled.
- History: `GET /markets/candlesticks?market_tickers=…&start_ts=&end_ts=&period_interval=60`
  (100 tickers per call worked). Recent trades: `GET /markets/trades?limit=1000&min_ts=`.
- Combos: markets in series `KXMVE…` carry `mve_selected_legs[{event_ticker,
  market_ticker, side}]`; collections at `GET /multivariate_event_collections?status=open`.
- **Rate limit:** unauthenticated bursts return 429 with no Retry-After. 0.35–0.6 s
  between calls was reliable. REST data can lag a few seconds; the WebSocket needs auth.
- `expected_expiration_time` ≈ tip-off + 3h; `close_time` is days later. There is no
  game-date filter — use the ticker date or expected expiration.

**ESPN** (undocumented, no key, may change)

- **A User-Agent containing "bot" gets HTTP 403.** `net.py` sends `research-client/1.0`.
- Scoreboard: `site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=YYYYMMDD`.
  NFL: the default scoreboard can show last week; use `?week=N&seasontype=2&dates=YYYY`
  (date ranges return 400). Carries DraftKings spread/total only.
- Roster with injuries: `…/teams/{teamId}/roster` (NFL nests players under position
  groups with `items`).
- Game log: `site.web.api.espn.com/apis/common/v3/sports/{sport}/{league}/athletes/{id}/gamelog`
  — use `names` (unique) not `labels`; shooting stats are "made-attempted" strings.
- Props (DraftKings): `sports.core.api.espn.com/v2/sports/{sport}/leagues/{league}/events/{id}/competitions/{id}/odds/100/propBets?limit=1000&page=N`.
  Over/under pairs come as two items (over first); "… Milestones" types are the alt-line
  ladders; athlete id is inside `athlete.$ref`. `lastUpdated` is unreliable. **NFL items
  had no `odds` field on 2026-12-22.**
- Team abbreviations differ from Kalshi: NBA GS→GSW, WSH→WAS, NY→NYK, SA→SAS, NO→NOP,
  UTAH→UTA; NFL WSH→WAS, JAX→JAC.

**Polymarket international** (read-only from the US)

- `gamma-api.polymarket.com/events?slug=nba-det-okc-2026-12-22`; lists with `limit > 50`
  require `Accept-Encoding: gzip`. NBA `series_id=10345`, NFL `12185`. Fields:
  `sportsMarketType`, `line`, `bestBid`, `bestAsk`, `liquidityNum`, `feeSchedule`.
- Game lines are deep ($20k–$220k per market); player props are thin (hundreds of
  dollars, very wide spreads). Props are "O/U x.5", not "N+".
- Fee 0.05·p·(1−p), takers only.

**Polymarket US public data** (`https://gateway.polymarket.us`, no key)

- Games: `GET /v2/leagues/nba/events?limit=50` (moneyline only). All markets of one game:
  `GET /v1/events/slug/nba-{away}-{home}-{YYYY-MM-DD}` (3–4 MB, ~700 markets). Slugs use
  Polymarket abbreviations (gs, ny, sa, no, pho), so games are matched by start time.
- Player props: `sportsMarketType` `basketball_player_{points,rebounds,assists,threes,
  points_rebounds_assists}`, `line` N = "N or more" (Kalshi `floor_strike` N − 0.5),
  `metadata.playerName`, `bestBidQuote`/`bestAskQuote` `{value}` YES-dollar strings. No sizes
  there; per market `GET /v1/markets/{slug}/book` or `/bbo`. Names can differ from Kalshi
  ("Ron Holland II" vs "Ronald Holland II"). `feeCoefficient` on markets shows 0.11 (app
  tier), not the API rate.

**Python environment:** python.org builds lack system CA certificates; always pass the
certifi context (done in `net.py`). Never disable TLS verification. On the owner's Mac
the shell's `python3` can resolve to an unrelated virtualenv without `certifi`; use
`/Library/Frameworks/Python.framework/Versions/3.11/bin/python3` (has `certifi` and
`cryptography`, and is what the server runs on).

## 7. Trading reference (implemented in `bot/trade/`; not yet run against a real account)

Read from official docs and SDKs by sub-agents on 2026-12-22. Confirm the items marked
UNVERIFIED on the Kalshi demo exchange before trusting them.

**Kalshi** (docs.kalshi.com; official SDK `kalshi_python_sync` `auth.py`)
- Trading host `https://external-api.kalshi.com/trade-api/v2`; demo
  `https://external-api.demo.kalshi.co/trade-api/v2` needs its own demo.kalshi.co account
  and key. Keys: Ed25519 (default, PKCS#8 PEM) or RSA (PKCS#1). Headers `KALSHI-ACCESS-KEY`,
  `-TIMESTAMP` (ms, within 30 s), `-SIGNATURE` = base64 sign(`ts + METHOD + /trade-api/v2/path`),
  query excluded; RSA-PSS SHA-256, salt = digest length.
- **Orders (V2):** `POST /portfolio/events/orders` `{ticker, side: "bid"|"ask", count: "5",
  price: "0.6000" (YES price), time_in_force: immediate_or_cancel|good_till_canceled|
  fill_or_kill, self_trade_prevention_type, client_order_id, post_only (GTC only),
  expiration_time (unix s)}`. Buying NO at p = `ask` at 1 − p. The old `/portfolio/orders`
  write endpoints return 410 since June 2026 (reads still work). Reply 201 `{order_id,
  fill_count, remaining_count, average_fill_price}`; post-only cross → 400 `post only cross`.
- Cancel `DELETE /portfolio/events/orders/{id}?market_ticker=` (404 may mean wrong shard,
  not gone; after market close 409 `market_inactive`). Read `GET /portfolio/orders[/{id}]`
  (`status` resting|canceled|executed, `fill_count_fp`, `remaining_count_fp`,
  `yes_price_dollars`, `book_side`), `/portfolio/balance` (1 call/s), `/portfolio/positions`.
- **Before the first live order:** NBA props sit on exchange shard 3 and API orders do not
  move money between shards; fund shard 3 from the website or orders fail
  `insufficient_shard_balance`. Keys need location attestation to keep trading sports.
- Fees: prop series `fee_type: quadratic` → taker 0.07·C·p·(1−p), rounded up; makers pay 0.
  Game/spread/total series charge makers too (multiplier 0.25; 0.5 combos). Coefficients
  UNVERIFIED (fee PDF unreachable).
- Rate limits (Basic): writes 100 tokens/s, no burst (order = 10, cancel = 2); reads
  200/s. Prop markets trade in-game and close early when the threshold is hit; resting
  orders survive tip unless they expire, hence `expiration_time` before tip.
- Combos: `POST /multivariate_event_collections/{collection}` → combo ticker, then
  `POST /communications/rfqs`; 3 s confirmation window; 5,000 new combos/week. Not built.
- Terms: API for your own trading only; no redistribution; no spoofing or wash trades.

**Polymarket US** (docs.polymarket.us; official SDK `Polymarket/polymarket-us-python`)
- Keys: verified Polymarket US account (app; may need an invite code), then
  polymarket.us/developer → Key ID + base64 Ed25519 secret (shown once; first 32 bytes =
  seed). Headers `X-PM-Access-Key`, `X-PM-Timestamp` (ms), `X-PM-Signature` = base64
  Ed25519 of `ts + METHOD + path` (no query, no body). **No sandbox.**
- **Participant agreement s. I.19:** conformance tests and *written approval* before live
  API use. Unclear whether a developer-portal key counts; the owner must ask support.
  `config.POLYMARKET_US_APPROVED` blocks live Polymarket orders until then.
- Orders: `POST /v1/orders` `{marketSlug, type: ORDER_TYPE_LIMIT, price {value, currency:
  USD} (YES price), quantity, intent ORDER_INTENT_BUY_LONG|BUY_SHORT, tif
  TIME_IN_FORCE_IMMEDIATE_OR_CANCEL|GOOD_TILL_DATE, goodTillTime (UNVERIFIED: RFC 3339),
  participateDontInitiate (post-only), manualOrderIndicator AUTOMATIC}` with header
  `Idempotency-Key` (no client-id field). `GET /v1/order/{id}` (`state` ORDER_STATE_*,
  `cumQuantity`, `leavesQuantity`, `avgPx` — UNVERIFIED whether YES-side), cancel
  `POST /v1/order/{id}/cancel {marketSlug}`, open `GET /v1/orders/open`, balance
  `GET /v1/account/balances`, positions `GET /v1/portfolio/positions`.
- Fees: API takers 0.0695·C·p·(1−p) (70% rebate until 2026-12-31); makers 0. Rate limit
  20–25 requests/s (docs conflict).

## 8. Data sources evaluated

| Need | Free option (status 2026-12-22) | Paid option |
|---|---|---|
| NBA prop prices + alt ladders | ESPN `propBets` (DraftKings) — in use | The Odds API $30/mo (declined for now) |
| Sharp NBA main lines | Pinnacle guest API `guest.api.arcadia.pinnacle.com/0.1/leagues/487/matchups` and `/markets/straight` — responded with 100 NBA props, no alternates; unofficial; not integrated | TheRundown $69/mo |
| NFL prop prices | none found (ESPN has lines without prices; Pinnacle guest had no NFL player props) | The Odds API; balldontlie $39.99/league |
| Stats | ESPN game logs — in use. `stats.nba.com` timed out. nflverse releases for NFL | — |
| Injuries | ESPN roster/injuries — in use. Official NBA PDF every 15 min: `ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMPM.pdf` — not integrated | X API pay-per-read |
| Other free feeds seen responding | Bovada public JSON, Sleeper projections, PBP Stats, Open-Meteo | — |

## 9. Open questions the paper test must answer

1. Do flagged legs win more often than their price? (Is Kalshi lagging, or is the
   ESPN/DraftKings feed stale?)
2. Do they beat the closing price (closing-line value)?
3. Does `edge-parlay` beat `hit-rate-parlay` over the same slates?
4. What share of resting bids would have filled, and how did the filled ones do?

A 2–3% edge needs several hundred settled picks to separate from luck; closing-line
value shows direction in roughly 50–100.

## 10. Roadmap, in order

1. **Nightly paper loop.** Done as `trade loop paper --every 10` (sleeps until 3 h before
   the first tip, then snapshots + practice orders every 10 min, logs picks 45 min before
   the first tip, stops after the last tip) and `settle` the next morning. The loop only
   runs while something keeps it running: not yet scheduled with launchd or cron.
2. **Scheduled snapshots** — covered by the loop above while it runs.
3. **Closing-line value** in the ledger: entry price vs last pre-tip snapshot, and vs
   closing fair value. Show it in the Paper tab.
4. **Second free reference** for NBA: Pinnacle guest API main lines; require agreement
   within ~2 points before a leg is a bet candidate.
5. **Refit the vig curve** from accumulated snapshots instead of one slate.
6. **Extend the backtest** to rebounds, assists, threes, PRA (scripts in `research/`).
7. **Resting-bid simulation:** from snapshots and trade prints, estimate fill rate and
   post-fill performance.
8. **Injury-report polling** and time-to-reprice logging.
9. **NFL** — blocked on a priced feed; needs the owner's decision on a paid source.
10. **Execution** — code done and tested offline (`bot/trade/`). Going live still needs the
    owner, in this order: demo key → `trade check demo` → `trade demo` cycles and compare
    with paper → confirm the UNVERIFIED fields in §7 → fund shard 3 → real key with small
    limits → `LIVE_ENABLED = True` → `trade live --live`. Polymarket US also needs written
    approval. Start with resting limit orders and small size.

Ideas outside sports that the research rated worth a later look: resting orders in
weather and niche-sport markets, Kalshi's liquidity incentive payments, selling
over-bought YES in "mentions" markets (insider risk — tiny size). Rated as traps:
crypto 5–15 minute markets, long or longshot parlays, paid signal bots, copying
leaderboard wallets.

## 11. Ground rules for agents working here

- Report results as measured. Do not describe a flagged leg or a paper win streak as a
  proven edge; say what sample it rests on.
- Do not place orders, create accounts or keys, or add paid services without asking.
- Keep requests polite: cache, back off on 429, and never send the owner's name or
  email to an outside service.
- The ESPN and Pinnacle endpoints are unofficial. Handle their failure without
  crashing the slate (see the `warnings` list in `pipeline.build`).
- If a change alters a rule in section 4, update this file and `README.md` in the same change.
