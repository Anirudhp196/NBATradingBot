# Agent context — Prop Edge (Kalshi / Polymarket sports prop bot)

Read this before changing anything. It records the owner's goal, what was built on
2026-12-22 and 12-23, the evidence behind the strategy, every external endpoint with its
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

- `python3 run.py` serves a UI at http://127.0.0.1:8787 with **one tab per strategy the
  owner bets** (owner's request, 2026-12-23: the earlier six tabs were too cluttered):
  Disciplined parlays (`#disciplined`, default), Matchup parlays (`#matchup`, the owner's
  rule, below), DraftKings parlays (`#dk`, the `edge-parlay` strategy), Single legs
  (`#singles`, `edge-singles`) and Crypto (paper test) (`#crypto`, below; refreshes every 20 s). The Matchup tab also lists how every team's top-usage player
  was checked that night and why he did or did not qualify. Each tab shows a
  one-paragraph rule, tonight's picks (the logged ones, or a preview at current prices
  until the loop logs them 45 minutes before the first tip), the record and past nights.
  Single legs is a table; clicking a leg opens its detail (fair value, book line, last ten
  games). Not shown, on purpose, but still logged and settled in the backend: the
  `hit-rate-parlay` baseline, practice orders, the full market list, games/injuries and
  research (use the CLI, `data/` and `research/`). The UI has no log button; logging is the
  loop's job. The old UI is in git history (commit 73a21e0) if a view is wanted back.
- **Disciplined 2-leg parlays** (owner's request, 2026-12-23; `bot/safe.py`, rule in §4): logged
  each night for Kalshi lines and Polymarket US lines side by side, scored from ESPN box
  scores, shown in the Disciplined parlays tab (tonight per venue, record, past nights). `trade loop paper` logs them with the other picks; `run.py safe` previews,
  `safe log` records, `settle` scores them. First night 2026-12-23, logged at 18:15 ET by a
  one-off background job (the loop running that night predates the code). Verified: 12 offline
  tests, tonight's preview on both venues, the API and headless screenshots of the tab.
- **The UI is NBA-only** (owner's request, 2026-12-22): the NFL toggle was removed until
  NFL has a priced feed. The server and CLI still accept `nfl`.
- `python3 run.py build nba` prints the top parlays; `log nba` records paper picks;
  `settle` scores both practice picks (ledger) and practice orders (`data/trade/paper.jsonl`)
  from Kalshi results; `trade …` is the execution CLI (`trade` alone lists its commands).
- The pipeline priced about 1,227 legs (887 tradable); 8 passed the bet rule and 33
  qualified for a resting bid. The average tradable leg was worth 6.5% less than its
  cost after fees.
- **Crypto paper test** (owner's request, 2026-12-24; `bot/crossfollow.py`, rule in §4): a separate
  detached recorder, `run.py crypto start|stop|status`, reads Kalshi's and Polymarket US's books for the
  current 15-minute up/down window every 5 s (BTC; ETH, SOL, XRP added 13:30 ET 2026-12-24) and paper-buys
  on Polymarket the side Kalshi favours
  when the mids differ by 5+ points. Started 2026-12-24 00:25 ET (process 98947 then); it runs until
  `crypto stop` or a reboot, and pauses while the Mac sleeps (it slept on battery 00:37–01:08 ET the first
  night, so delayed fills in those windows are missing). Restarted 02:19 ET (process 4586) so that a 404 from
  a window Polymarket has not listed yet (still missing up to 62 s after a window opened) no longer
  triggers the failure back-off. Verified: 6 offline tests, a 40 s live trial (one signal: Kalshi 94¢ vs
  Polymarket 87.5¢; Polymarket reached 95¢ ten seconds later), the API and a headless screenshot.
  First two hours: a signal in all 9 windows (the backtest implied 3–4 a day); 8 of them came 1–2 minutes
  into the window, soon after Polymarket listed it, with Polymarket's mid at 44–56¢ in 6 of the 8; 7 settled,
  5 won, +$12.84 on $70 at the signal price (app fee). Too few to mean anything.
  To 12:50 ET 12-24 (the Mac slept about 03:00–12:40, so those hours have 2–4% of their readings): 31
  signals, 30 settled, 20 won (Kalshi's prices expected 18.7), +$80.81 on $300 at the signal (app fee).
  One 08:25 trade from a single reading during a brief wake (Kalshi 53.5 vs Polymarket 16.5, bought at
  17¢) made +$43.90; without it +12.7%. Gaps 5–8 pts: 18 trades, −$0.56, bought-both-sides +1.4%;
  8+ pts: 12 trades, +$81.36, both sides +9.4% and positive in all 12 (Kalshi fee assumed 0.07, legs at
  the snapshot's prices). 28% of readings with 60–840 s left showed a 5+ pt gap, not only window starts.
  From about 12:55 to 13:24 ET 2026-12-24 two recorders ran at once: the owner's `crypto start` after the Mac
  woke passed the old "last read under 30 s ago" check. Both recorded the same two BTC signals at the same
  fills; follow.json kept one row each (checked), and those minutes' snapshot lines are doubled. `start`,
  `run` and `settle` now refuse while `data/crypto/PID` names a live recorder (`crossfollow.loop_pid`).
  Restarted 13:27 ET (process 13990) with four coins and a 5 s fill, and 13:50 ET (process 16162, paper only)
  with the real-money step built in and switched off (§4); no key exists and nothing has been sent.
  The Crypto tab shows profit by coin, all time from each coin's first trade (trades, won–lost, profit, return, Kalshi's
  expected return, return if bought 5/10/30/60 s later; owner's request 2026-12-24) and a coin filter for the
  reaction-time table and the signals. The numbers come from the server's `summary()`, so a UI server started before
  that change shows a "restart it" notice and no coin buttons (the owner's 13:04 server did: the filter seemed broken).
  First two windows with four coins (13:30–14:00 ET): 7 settled, 1 won where Kalshi's prices expected 3.0, −$50.67;
  the coins mostly bought the same side together (3 Ups lost in the 13:30 window), so they are not independent trades.
- **Other markets researched 2026-12-24** (three sub-agents; scripts and results in `research/tennis/`,
  `research/weather/`, `research/crypto/`; their write-ups were not saved as files): see §3.
- **2026-12-22 results** (settled 2026-12-23; `settle` verified on real results): the 14
  practice picks lost $15.96 on $120. Singles won 5 of 8 (expected 5.4), −$6.99; best-value
  parlays 1 of 3, −$5.43; baseline parlays 2 of 3, −$3.54. Two rungs on Caleb Martin lost
  together (−$17.51), and the largest stake (83¢ leg, $15) lost. The 8 practice orders
  placed an hour later by the same rule made +$12.82; the 3 resting bids never filled.
  One night: noise. What it changed is in §3 and §4.
- **2026-12-23 results** (settled 2026-12-24 12:49 ET): disciplined parlays Kalshi 1 of 3 (−$17.82),
  Polymarket US 2 of 3 (−$7.14); 9 of 11 distinct legs hit. Misses: Jokic 15+ points (14 in 30 minutes;
  DEN, the underdog, won by 22; the leg was on both venues' lists, so it lost two parlays) and Garland 1+
  threes (played 8 minutes, reason not checked). Matchup parlay won (+$0.92), its two singles +$1.18.
  edge-singles 4 of 12 (fair expected 7.2), −$47.40; edge-parlay 0 of 3, −$15; hit-rate-parlay 3 of 3,
  +$2.19. The 12 practice orders sent before the floor (9–27¢, incl. Jokic under 15 points) won 4 (fair
  expected 2.6), +$55.52 on $48.48. One night.
- The 15 picks logged at 2:24 AM on 2026-12-23 (17 h before tip) were removed at the
  owner's request; backup in `data/ledger.backup-2026-12-23.json`. Picks are now logged
  by `trade loop paper` 45 minutes before the first tip.
- **2026-12-23 slate:** the loop started at 02:49 ET had died with its session by 15:14;
  it was restarted at 15:14 ET, then at 17:40 and 17:46 ET for the price floor, detached
  (`nohup`, log `data/loop.log`), so it survives the agent session; it also logs the
  disciplined parlays. Practice orders sent before 17:40 (up to the $50 day limit) predate
  the floor. If no 2026-12-23 rows are in `data/ledger.json` and `data/safe_parlays.json`
  after tip, it did not run.

Not working or not verified:

- **NFL is not priced.** ESPN's feed lists NFL prop lines with no prices, so
  `fair.build_ladders` returns nothing and the slate has zero legs (a warning is shown).
- The UI was checked only by headless screenshots (all three tabs on the 2026-12-23 slate,
  and a 520px-wide view). Clicking a leg to expand it was not exercised in a real browser.
- Tests: `tests/` (unittest, 75 tests, no network) cover the crypto paper test's books, rule, delayed fills and scoring, matchup-parlay line and parlay choice, usage and defence ranks, disciplined-parlay choice, fees and settlement, order planning, risk limits,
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

Own measurements (scripts and numbers in `research/`; `/api/research` still serves `findings.json`, no longer shown in the UI):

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
| Bet-rule legs, 1 contract each, at first / last snapshot | won 7 of 13 (fair expected 7.7), −3.9%; 8 of 17 (8.5), −0.4%; 90% ranges about ±45% | 2026-12-22 |

**Owner's matchup rule** (proposed 2026-12-23; `research/backtest_matchup.py`, 4,991 quoted
Kalshi PRA rungs of 25+ mpg players, 2026-10-26 to 12-22, last hourly quote before tip,
spread ≤ 6¢, taker at the ask; usage % and defence-vs-position rebuilt as of each morning
from ESPN box scores with Basketball-Reference positions):

| Finding | Number |
|---|---|
| Rule as stated (team's top-usage player, bottom-5 position defence, alt PRA line cleared in ≥ 90% of season and h2h games) | 0 legs: Kalshi's PRA ladder starts above a star's 90% line on 94% of nights (median 5 PRA above) |
| Lines cleared in ≥ 90% of season games, any 25+ mpg player | history 94%, hit 83%, ask 79%; ROI +3.5% [−3.6%, +9.7%], n = 165 |
| Season hit rate minus ask, five buckets | no relation to results; lines with history ≥ ask + 20 pts hit 44% at a 47% ask |
| Head-to-head (this + last season, median 3 games) | none: cleared in every h2h game (2+) → hit 64.0% at a 64.3% ask |
| Team top-usage player by opponent's position defence | bottom 5 +2.1%, 6–10 +0.9%, middle −9.2%, top 5 −22.5% [−42%, −2%]; same order in both halves of the sample; not seen across all players |
| Top-usage + bottom-10 defence + history ≥ ask + 10 pts | +19.9% [−7%, +42%], n = 66, but −1.6% through November and +30% in December: found after looking, not stable |

Usage % from box scores matches Basketball-Reference to a median 0.2 points (211 players).

**High-probability legs and parlays** (`research/high_prob.py`, output in
`research/high_prob_results.txt`; 93,542 legs, both sides, PTS/REB/AST/3PM/PRA, 47 nights
2026-11-04 to 12-22, last hourly quote before tip, spread ≤ 6¢, taker at the ask):

| Finding | Number |
|---|---|
| YES 80–99¢ by 5¢ band | −0.2% to −1.4%; every 95% range spans zero (e.g. 90–95¢: won 91.1% at 91.7%) |
| NO 80–99¢ | −2.0% to −3.2%, ranges exclude zero (95–99¢: won 94.5% at 96.7%) |
| Why 85–98¢ legs lose | ordinary variance: 6% of losses came with < 75% of usual minutes vs 8% of wins. Worse than average: back-to-back (−3.4%), < 28 mpg (−2.7%), non-starters, 10+ spreads; none of the splits is profitable |
| Cross-game parlays, YES legs 90–98¢ | 2/3/4 legs: won 89/84/80% at 91/87/84%: −2.8/−4.8/−6.3% |
| Same, starters, spread < 10, not back-to-back | −0.7% [−5%, +4%] / −2.6% / −6.2% |
| Parlays of unders 90–98¢ | −3.3/−6.0/−8.7% |
| Same-game pairs of 85–98¢ legs | win together as often as independent legs (teammates' overs 84.9% vs 84.5%): no correlation to exploit or avoid |

Parlay price assumed = product of leg asks with one taker fee; Polymarket combos are
priced on their own book with a different fee formula, not measured.

**Hit streaks** (`research/streaks.py`, output `research/streaks_results.txt`; 101,924 legs,
52 nights; streak = consecutive games played before the date clearing the exact line, a
missed game neither extends nor breaks it): longer streaks win more but are priced up by
the same amount, so won − price sits 0 to −2 points in every price band (streak 10+ at
85–98¢: won 92.0% at 93.1%, −1.6%; YES streak 5+ at 70–85¢: +0.5% [−2.0%, +2.7%], the best
of 49 cuts). Fading streaks loses (−14% on the < 70¢ side). Streak parlays: 5+ at 85–98¢
2 legs −1.7%, 3 legs −2.7%; 10+ any price −3.8% / −5.9%. Same-game streak pairs win together
exactly as often as independent legs (teammates 83.6% vs 83.6%).

**Other markets** (2026-12-24, sub-agents, measured from Kalshi public data; spot-checked against their
output files by the main session; outside sources not re-read):

| Market | Finding | Sample |
|---|---|---|
| Tennis (ATP/WTA/Challenger/ITF match winners) | 98–99% of volume is in-play; pre-match taker 70–98¢ −0.6% to −0.9%, < 30¢ −14% to −23%; mid within 2 pts; Kalshi within ~1¢ of Pinnacle de-vigged | ~11,000 matches, 2026-10-27 to 12-23 |
| Tennis resting bids | +2–3% if every bid filled; bids a later trade printed at or through lost −2.8% / −7.3%; unfilled ones would have won +4.7% (adverse selection) | 1,200 Challenger/ITF bids |
| Weather daily highs (9 cities) | YES at ask −7% to −9% (2–10¢ brackets −32% to −45%), NO −2% to −4%; market-implied forecast error 1.15°F vs NBM 1.73°F; model-vs-market trades −10% to −15%; resting bids +2–5% assumed filled, −1% to −8% counting printed-through fills | 1,026 city-days, Sep–Dec 2026 |
| Weather afternoon | buying the bracket holding the running high at 3–4 PM: +9% [+3, +13] with 1-minute ASOS archive data, but about 0 with free real-time feeds (whole °C) | 456 / 301 days |
| Crypto 15-minute up/down (Kalshi) | mid within 1.5 pts; taker −2% to −5%; resting bids −2% to −4%; a spot-price model predicted worse than Kalshi; Kalshi moves ~1 s ahead of Coinbase prints | ~3,240 windows per coin, 35 days |
| Polymarket US following Kalshi (BTC 15m) | buy on Polymarket the side Kalshi favours when mids differ 5+ pts: +24% [+5, +41] same minute, +17% [−1, +35] a minute later; the minute alignment of the two histories moved the median gap 10 / 7 / 1 pts, so it may be an artefact. Being tested live (`bot/crossfollow.py`) | n = 102, 24 days |
| Same, by time in the window (`research/crypto/time_in_window.py`, live 5 s readings replayed, first qualifying reading in each stretch, $10 walked book, app fee) | minutes 1-3 / 3-6 / 6-9 / 9-12 / 12-14: −18% / −3% / −1% / +13% / −16%, every 90% range spans zero (about ±30 pts); no stretch better. Wins 99 of 183 vs 108 Kalshi's prices expected and 93 Polymarket's: BTC 66 vs 65.8 / 57.2 (Kalshi right), ETH+SOL+XRP 33 vs 42.2 / 35.9 (Polymarket right or worse; 8 windows, one afternoon) | 79 settled windows, 41 close times, 2026-12-24 00:30–15:30 ET; stretches and coins overlap |
| Same, per coin: book quality and who closes a gap (`research/crypto/coin_quality.py`) | Polymarket shares at its best price, median: BTC 251, ETH 16, SOL 8, XRP 10; Polymarket spread 1¢ (XRP 3¢); rule fires on 31 / 20 / 11 / 6% of readings. In the 30 s after a qualifying reading Polymarket's mid moved 9–13 pts toward Kalshi's and Kalshi's ~0 toward Polymarket's on all four coins: Kalshi leads on each | readings since 13:30 ET 2026-12-24, 8–9 windows per coin; readings within a window are autocorrelated |

The 2026-12-22 rows come from `research/score_slate.py 20261222` (rerun 2026-12-23,
same numbers); run it on each new night's snapshots. They are one night and do not
settle anything, but they lean against the premise that Kalshi lags DraftKings.
Snapshots then covered only 3:49–5 PM ET, so there was no closing price; scheduled
snapshots (`trade loop`) fix that.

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
- **Price floor:** no buy, taken or resting, on a leg whose ask is under 45¢
  (`MIN_BET_PRICE`; owner's rule, 2026-12-23: 30¢ at 17:40 ET, raised to 45¢ at 17:46 ET
  after the finer bands below). Applies to singles and practice orders on both venues.
  Season legs at the Kalshi ask (`research/high_prob.py` legs, both sides): 2–10¢ −18%,
  10–20¢ −10% (NO −22%), 20–30¢ −7% (NO −14%), 30–35¢ −13%, 35–45¢ YES −5%, NO −9 to −12%,
  45–50¢ −2 to −3%; everything at or above a 45¢ floor −2.6% [−3.2, −2.2], above 50¢ −2.7%,
  so raising it further changes nothing measurable. Pricier legs also swing less, so the
  test needs fewer picks. These are base rates for all legs, not the DraftKings-flagged
  ones (no historical DraftKings prices to test those). Before the floor, 9 of 2026-12-23's
  12 previewed singles were 8–27¢; at 45¢ 55 legs still passed and all 12 slots filled.
- **Bet candidate:** ask ≥ the floor, `fair − ask − 0.07·ask·(1−ask) ≥ 0.02`, two-sided
  quote, spread ≤ 5¢, ≥ 25 contracts at the ask, and the player has a two-sided main line.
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
    `trade loop paper` (or `run.py log nba` by hand). The UI has no log button.
- **Disciplined 2-leg parlays** (`bot/safe.py`, `config.SAFE`; the owner's high-probability
  habit made strict, 2026-12-23). Overs only; each leg's ask 90–98¢ with a spread ≤ 6¢; the
  player has 8+ games, started ≥ 80% of them, averages 28+ minutes, has no injury tag; his
  team is not on the second night of a back-to-back; the game spread is under 10. Two legs
  from different games, one leg per player, legs nearest 90¢ first (`pick`), up to 3 parlays
  a night per venue, $10 paper each, stats PTS/REB/AST/3PM/PRA. Kalshi legs at the ask;
  Polymarket legs priced from the book for ~12 contracts (its best ask is often a dust order)
  and include lines Kalshi does not list. Parlay price = product of legs; fee Kalshi
  0.07·p·(1−p), Polymarket the combo formula at the 0.11 app tier. Scored from ESPN box
  scores; a player who does not play voids the parlay. Backtest (`research/high_prob.py`
  section 5, 47 nights, 120 parlays): nearest-90¢ +6.7% (Kalshi fee) / +3.7% (Polymarket),
  but the same legs one by one were only +0.9% [−3%, +4%] and the first half was negative,
  so treat it as about break-even; likeliest-first −0.8% / −3.3% and pays only 1.02–1.06×.
- **Matchup parlays** (`bot/matchup.py`, `config.MATCHUP`; owner's request 2026-12-23, his
  first-session rule as stated, as a second track next to the disciplined parlays). Each
  team's top-usage player (usage % from this season's box scores, players with 8+ games and
  25+ mpg); his opponent among the 5 teams allowing the most PRA per game to his position
  (Basketball-Reference positions, `data/positions.json`, refetched at most once a day); the
  highest Polymarket US PRA line he cleared in ≥ 90% of season games and ≥ 90% of games against
  that opponent this season and last (ESPN `gamelog?season=2026`; with no such games, the
  season test alone, shown as "no games vs"); priced from the book for ~14 contracts, at most
  98¢; no injury tag. 2–3 legs (highest season hit rate first; same-game legs allowed, as in his
  rule and on Polymarket combos, `one_per_game: False`) make one $10 parlay a night with the
  Polymarket combo fee; fewer than 2 legs, no parlay. Every qualifying
  leg is also recorded as a $10 single at the 0.11 app fee (`kind: "leg"`), and each night's
  check of all 30 teams is stored (`kind: "night"`). Scored by `safe.settle`. The backtest
  (`research/backtest_matchup.py`, §3) found 0 such legs on Kalshi and no stable edge; this is
  a forward test. First night 2026-12-23 (logged 18:24 ET): Norman Powell 15+ PRA (98¢) and
  Giannis Antetokounmpo 35+ PRA (90¢), both CHI @ MIA. The code then still required one leg per
  game, so no parlay was logged; at 18:25 the rule was corrected and the parlay (price 0.882,
  pays 1.09×) was added from the logged legs, with a `note` saying so.

- **Crypto paper test** (`bot/crossfollow.py`, `config.CROSS`; owner's request 2026-12-24). Every 5 s, for
  each coin in `CROSS["coins"]` (BTC, ETH, SOL, XRP; the last three since 13:30 ET 2026-12-24, spread across
  the 5 s so Kalshi's reads are ~1.25 s apart): Kalshi `KX{COIN}15M` order book (full book; levels are sorted
  lowest first, so the best is the last) and the Polymarket US book (`cpc-btc-updown-15m-…`,
  `cpceth-eth-updown-15m-…`, `cpcsol-sol-…`, `cpcxrp-xrp-…`, window start UTC). Each pair settles on the same
  CF Benchmarks index (60 one-second prices before the open and the close, averaged; Polymarket rounds the
  average to 2–5 decimals). Signal: |Kalshi mid − Polymarket mid|
  ≥ 5 pts, 60–840 s left, both spreads ≤ 3¢, ≥ 25 shares at Polymarket's best price for the side Kalshi
  favours (Down = 1 − Up bid). First signal per coin per window only. $10 paper bought by walking Polymarket's
  book at the signal and again 5 (since 13:27 ET 2026-12-24), 10, 30 and 60 s later for the same side (a fill
  needs a snapshot within half its delay, 3–15 s, of its time; before 13:27 it was 15 s for every delay), so
  the record shows how fast one would have to act. Fees: Polymarket app taker
  0.11·p·(1−p) and API 0.0695 reported side by side. Settled from Kalshi's result (same rule). Snapshots
  ~270 bytes, about 16 MB a day for four coins, gzipped after the UTC day ends. Kalshi runs no 5-minute crypto
  markets (series `KXBTC5M` exists, lists none), so Polymarket US's 5-minute ones have nothing to compare with.
- **Crypto real orders** (`bot/crosslive.py`, `config.CROSS_LIVE`; owner's request 2026-12-24; built, off). At each
  paper signal the loop saves on the trade the order a live bot would send (`plan`): an immediate-or-cancel
  limit buy of the same side on Polymarket US, limit = best offer + 1¢, but never so high that price + API fee
  (0.0695) is within 2 points of Kalshi's chance for that side (else `skip`); $5 a trade in whole shares.
  It sends only if every switch is on: `LIVE_ENABLED`, `POLYMARKET_US_APPROVED`, `CROSS_LIVE["enabled"]`, the
  loop started with `crypto start --live` (which first checks the keys with one balance read and refuses to
  start otherwise), keys in `~/.prop-edge/polymarket_us-prod.json`, and no `data/crypto/KILL` or
  `data/trade/KILL`. Caps before each send: 2 orders per 15-minute window across all coins (they move
  together), $50 sent per ET day, no new orders that day after −$25 settled, $20 open, 40 orders a day.
  Orders go to `data/crypto/live.jsonl` (append-only; never edit by hand), client id from window and side,
  sent as the Idempotency-Key; the paper trade is saved before the send, so a restart cannot resend a window.
  Lost replies are looked up every minute; filled orders settle from Kalshi's result with an estimated fee.
  Not yet run against a real account: confirm the UNVERIFIED items in §7 with one tiny order first. The
  owner will supply Polymarket US (and later Kalshi) keys when ready; a Kalshi key is not used by this step
  (it would allow Kalshi's live feed instead of 5 s polling, not built).

## 5. Code map

| Path | Role |
|---|---|
| `run.py` | CLI and stdlib HTTP server (port 8787). Routes: `/`, `/api/slate?sport=&refresh=1`, `/api/ledger`, `/api/ledger?preview=1` (tonight's picks as `ledger.picks` would choose them, unsaved), `/api/research`, `POST /api/log?sport=`. Slate cached 120 s in memory. `/api/ledger` settles first; if Kalshi is unreachable it returns the saved ledger with a `warning`; it also returns `orders` (paper practice-order summary from `bot/trade/settle.py`). Disciplined parlays: `GET /api/safe` (settles, then rows + summary + config), `/api/safe?preview=1`, `POST /api/safe/log`. Matchup parlays: `GET /api/matchup` (settles), `/api/matchup?preview=1`. Crypto: `GET /api/crypto` (rows, summary with `by_coin`, latest snapshot, `latest_by_coin`, `running` from the PID file, `live` {on, off_because, summary, config}; settles only when the loop is not running, because the loop is the file's writer). CLI: `serve` (default), `build`, `log`, `settle` (also scores disciplined parlays), `trade`, `safe [log|settle]` (no argument previews tonight's), `matchup [log|settle]` (no argument prints tonight's check of every team), `crypto start|stop|status|settle|run` (`start` launches `run` detached; `start --live` / `run --live` add real orders if every switch is on), `crypto check` (switches, keys, balance, positions; sends nothing), `crypto kill|unkill`. |
| `bot/config.py` | All thresholds, fee rates, and per-sport mappings (Kalshi series ↔ DraftKings prop names ↔ ESPN game-log stat names ↔ team-abbreviation aliases). |
| `bot/net.py` | `get_json(url, ttl)`: certifi TLS context, gzip, retry on 429/5xx, disk cache in `data/cache/`. |
| `bot/kalshi.py` | `markets(series)`, `rungs(series)` (flattened prop rungs), `results(tickers)`. |
| `bot/espn.py` | `slate`, `roster` (with injuries), `props` (DraftKings via ESPN), `gamelog`, `norm` (name matching). |
| `bot/fair.py` | `build_ladders(items, stats_cfg)`, `fair_at(ladder, k)`. |
| `bot/edge.py` | `fee`, `price_leg`, `maker_bid`, `kelly_stake`, `build_parlays`. |
| `bot/pipeline.py` | `build(sport)` → slate dict, also written to `data/slates/{sport}_latest.json`. |
| `bot/box.py` | ESPN box scores: `update` (adds finished nights to `data/nba_box.json`), `form` (minutes, starts by athlete id as of a date), `game` (one game's final line, for settling). `research/pull_box.py` uses it for the research copy. |
| `bot/safe.py` | Disciplined 2-leg parlays: `players_tonight`, `kalshi_legs`, `pm_legs`, `pm_depth`, `choose`, `build`, `log`, `settle`, `summary`, fee formulas. File `data/safe_parlays.json`. |
| `bot/matchup.py` | Matchup parlays: `positions` / `parse_bref`, `season_facts` (usage, top-usage player per team, defence rank by position), `last_season_vs`, `pick_line`, `choose`, `build`, `entries`, `log`, `settle` (via `safe.settle`), `summary`. File `data/matchup_parlays.json`. |
| `bot/crossfollow.py` | Crypto paper test: `kalshi_top`, `pm_top`, `side_levels`, `fill`, `signal`, `open_trade`, `add_fills`, `score`, `settle_rows` / `settle`, `coin_of`, `summary` (with `by_coin`; at delay 0 also `exp_roi`, the return Kalshi's price at the signal implied), `loop_pid`, `run` (the loop), `latest_snapshot`, `latest_by_coin`. Files `data/crypto/snapshots_YYYYMMDD.jsonl[.gz]`, `follow.json`, `loop.log`, `STOP`, `PID`, `LIVE` (present while real orders are on). |
| `bot/crosslive.py` | Crypto real orders, off by default: `plan`, `limits`, `problems`, `broker`, `connect`, `act`, `reconcile`, `settle_live`, `summary`. Reuses `bot/trade` (`Order`, `Journal`, `PolymarketUSBroker`, `auth`). Files `data/crypto/live.jsonl`, `KILL`. |
| `bot/ledger.py` | `snapshot`, `picks` (the choice, per-player and per-game limits, no saving), `log_slate` (`picks` + save, once per day), `settle`, `summary`. Files: `data/ledger.json`, `data/snapshots/{sport}_{YYYYMMDD}.jsonl`. |
| `bot/polymarket_us.py` | Public Polymarket US data: `events`, `find_event` (by start time + team), `ladder`, `quote` (name match with surname+initial fallback). |
| `bot/trade/` | Execution. `model` (Order, Result, Broker interface, `taker_fee` rounded up per order), `plan` (slate → orders, venue routing), `risk` (limits, kill switch `data/trade/KILL`), `journal` (append-only `data/trade/{mode}.jsonl`), `paper`, `kalshi`, `polymarket_us`, `auth` (keys from `~/.prop-edge/`, signing), `runner` (`reconcile`, `cycle`), `settle` (score filled orders), `cli` (incl. `loop`). |
| `tests/` | `python3 -m unittest discover -s tests` (75 tests). `test_crossfollow.py` covers the crypto paper test, `test_crosslive.py` its real-order step (fake broker). `test_safe.py` covers the disciplined parlays, `test_matchup.py` the matchup parlays. `test_trade.py` and `test_paper.py` (pick limits, order settlement) are stdlib only; `test_venues.py` needs `cryptography`. |
| `web/index.html` | Single-file UI, vanilla JS, no build step. Five tabs; reads `/api/safe`, `/api/matchup`, `/api/crypto`, `/api/ledger` (and their `?preview=1`), `/api/slate` for leg detail and the first tip. |
| `research/` | `kget.py`, `download_settled.py`, `pull_pregame.py`, `calib2.py`, `findings.json`. Run from inside the folder: download → pull → calib2, each with a series ticker. `score_slate.py YYYYMMDD` (run from anywhere) scores one night's snapshots against results. `pull_box.py` saves every ESPN box score this season to `nba_box.json` (re-run adds new nights; `--odds` backfills the DraftKings spread/total ESPN keeps on each game page); `streaks.py` tests hit streaks the same way; `high_prob.py` tests near-certain legs and parlays across all five stats (needs `{series}_settled.json`/`_pregame.json` for KXNBAPTS/REB/AST/3PT/PRA); `backtest_matchup.py` (needs `nba_box.json`, `KXNBAPRA_settled.json`/`_pregame.json`, `bref_advanced_2027.json`; caches last-season ESPN logs in `prev_logs/`) tests the usage × defence-vs-position × hit-rate rule. `compare_polymarket.py` (run from the project folder while the slate is fresh) compares tonight's Polymarket US ladders, prices and depth with Kalshi's. Downloaded data files there are large (settled file ~40 MB) and there is no `.gitignore`. |
| `data/` (not code) | `ledger.json` (practice picks), `ledger.backup-2026-12-23.json`, `snapshots/{sport}_{YYYYMMDD}.jsonl` (every leg at every build; the input for closing-line value and vig refits), `slates/`, `cache/` (HTTP cache, safe to delete), `trade/{mode}.jsonl` (order journal; never edit by hand, it is how resends are prevented), `trade/KILL` (kill switch, if present), `safe_parlays.json` (disciplined parlays and results), `matchup_parlays.json` (matchup parlays, legs and nightly checks), `positions.json` (Basketball-Reference positions), `loop.log` and `server.log` (detached loop and UI server output), `nba_box.json` (season box scores the parlays use; started as a copy of `research/nba_box.json`). |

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

- `GET /markets/{ticker}/orderbook` returns resting bids only (`yes_dollars`, `no_dollars`, `[price, size]`
  strings) sorted from the **lowest** price up, so `depth=N` gives the N worst levels; YES ask = 1 − best NO
  bid. On 15-minute crypto markets it ran a few seconds ahead of the market's own `yes_bid/ask` fields, and
  prices there are in 0.1¢ ticks.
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
- **Compared with Kalshi on 2026-12-23** (`research/compare_polymarket.py`, 15 games): Polymarket
  US lists almost every Kalshi rung plus more (PRA 766 lines vs 485; PTS 870 vs 662), starts
  PRA ladders lower on 70% of players (median 5 lower), and has steals/blocks for many more
  players plus quarter/half spreads and totals, team totals, race-to-points, double-doubles.
  The line a 25+ mpg player cleared in 90% of games is listed for 43% of players there
  (PRA) vs 9% on Kalshi. Headline asks differ by ±1–3¢ either way, but the best ask is often
  a dust order (< 1 contract on 12 of 40 sampled); buying 25 contracts cost the same as
  Kalshi's ask (median 0¢, cheaper on 1 of 33, dearer on 13).
- Fees (docs.polymarket.us/fees, read 2026-12-23): app/web takers 0.11·p·(1−p) under $10k
  30-day volume (0.10 / 0.09 / 0.0695 at higher tiers; 0.0695 for an account's first 7 days);
  API takers 0.0695 with 70% rebated until 2026-12-31; makers 0 at tier 1. Combos (2–10
  legs, same-game allowed, traded on an order book) have their own fee formula.
- Crypto up/down markets: events by tag, `GET /v1/events?tagSlug={bitcoin|ethereum|solana|xrp}-{5m|15m}&active=true`;
  market names differ by coin (`cpc-btc-updown-15m-…` but `cpceth-eth-updown-15m-…`), so guessing from the BTC
  name 404s. One market: `GET /v1/market/slug/{slug}` (note: `market`, singular), with the rule in `description`.
  A new 15-minute window's book can 404 for a minute or more after the window opens.
- Public price history: `GET /v1/price-history?symbol={slug}&timestamp.startTimestamp=&
  timestamp.endTimestamp=&fidelity=60` (hourly book-derived `longPrice`/`shortPrice`, max
  24 h per call, not trades). No public trade prints. Past games' events stay served; NBA
  props created after 2026-12-19 settle after stat corrections, so use ESPN box scores for
  results.
- Each game's event fetch is ~3.5 MB, so the per-game ladder is cached
  `POLYMARKET_TTL_S` = 1800 s; Polymarket prices can be up to 30 minutes old next to Kalshi's.
  Set `POLYMARKET_QUOTES = False` to skip them. A failure adds a slate warning, nothing more.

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
- **API access (rechecked 2026-12-24):** the docs (`api-reference/authentication.md`,
  `getting-started/quickstart.md`) let any identity-verified retail account create keys in the
  developer portal, with no approval or conformance step; `trader-guide/onboarding.md` says
  individual traders skip the institutional onboarding. The conformance-and-written-approval
  clause read on 2026-12-22 (participant agreement s. I.19) is most likely in the institutional
  participant agreement, which is only downloadable inside that portal; the retail terms
  (polymarket.us/tos) render client-side and were not read. Higher rate limits for automated
  systems: email support. `config.POLYMARKET_US_APPROVED` now just means the owner has
  switched live Polymarket orders on.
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
| Stats | ESPN game logs — in use (last season: `gamelog?season=2026`). ESPN box scores `…/summary?event=` carry FGA/FTA/TOV/MIN, enough for usage % (`research/pull_box.py`). Basketball-Reference advanced page (PG/SG/SF/PF/C, USG%) responds; one fetch per day, they ask ≤ 20 requests/min. Defence vs position: Hashtag Basketball and FantasyPros pages respond (today only, HTML); ESPN positions are only G/F/C. `stats.nba.com` timed out again 2026-12-23 with browser headers; `cdn.nba.com` 403; balldontlie needs a key. nflverse releases for NFL | — |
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
   closing fair value. Show it in the strategy tabs.
4. **Second free reference** for NBA: Pinnacle guest API main lines; require agreement
   within ~2 points before a leg is a bet candidate.
5. **Refit the vig curve** from accumulated snapshots instead of one slate.
6. **Extend the backtest** to rebounds, assists, threes, PRA (scripts in `research/`).
7. **Resting-bid simulation:** from snapshots and trade prints, estimate fill rate and
   post-fill performance. The paper broker counts a bid filled only when a later
   snapshot shows the ask at or below it (no queue position, no trade prints), so its
   fill rate is a rough guide; 0 of 3 filled on 2026-12-22.
8. **Injury-report polling** and time-to-reprice logging.
9. **NFL** — blocked on a priced feed; needs the owner's decision on a paid source.
10. **Execution** — code done and tested offline (`bot/trade/`). Going live still needs the
    owner, in this order: demo key → `trade check demo` → `trade demo` cycles and compare
    with paper → confirm the UNVERIFIED fields in §7 → fund shard 3 → real key with small
    limits → `LIVE_ENABLED = True` → `trade live --live`. Polymarket US needs a verified
    account, a key and `POLYMARKET_US_APPROVED = True`. Start with resting limit orders and small size.
    Crypto (owner's plan, 2026-12-24): paper to ~100 trades with the Mac awake → owner verifies a Polymarket US
    account, deposits a small amount, saves the key in `~/.prop-edge/` → `crypto check` → one tiny order to
    confirm the §7 UNVERIFIED fields → `CROSS_LIVE["enabled"]`, `LIVE_ENABLED`, `POLYMARKET_US_APPROVED` → stop the
    paper loop, `crypto start --live` at $5 a trade for a week, comparing real fills with paper.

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
