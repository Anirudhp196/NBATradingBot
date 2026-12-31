# College basketball power ratings against Kalshi: results

Owner's request 2026-12-30 ("Yes, can you start both of these to see if they are profitable"), after a video arguing
that a simple power-ratings model beats the market in low-attention college games. Plan fixed in `PLAN.md` before any
Kalshi price was compared with a rating; every training choice is recorded there with its time. The holdout was run
once, 2026-12-30 ~21:55 ET (`data/holdout.txt`). Reads only: ESPN's public scoreboard and Kalshi's public market data.

## Answer

**No edge.** Kalshi's pre-tip price was clearly more accurate than the ratings in both seasons. Once Kalshi's price is
known, the model's disagreements pointed the wrong way, and every bet rule lost money on the holdout. The video's claim
that low-attention games are softer went the other way here: Kalshi's lead over the model was largest in games between
teams outside the high-major conferences, and the bet rules lost most there.

## Data

| | 2024-25 (prior only) | 2025-26 (training) | 2026-27 to 12-29 (holdout) |
|---|---|---|---|
| ESPN final games (regular + post season) | 6,292 | 6,300 | 2,873 |
| Division I vs Division I games | 5,764 | 5,752 | 2,300 |
| Kalshi game events matched to ESPN, Division I vs Division I | | 5,003 | 2,010 |
| … with a two-sided winner quote 1 h before tip, spread ≤ 6¢ | | 4,857 | 1,798 |
| Games / markets with a spread quote (2 strikes per game nearest Kalshi's own line) | | 4,185 / 7,308 | 1,715 / 3,000 |

Kalshi's 7,406 settled KXNCAAMBGAME events matched ESPN 7,320 times (84 unmatched, mostly non-Division-I opponents and
~15 UAlbany games). Games with no two-sided quote are heavy favourites (YES bid 96–99¢, no offer). Median spread at the
quote 1¢ in every group. Taker fee 0.07 · C · p · (1 − p) rounded up per order (`fee_type` quadratic, multiplier 1).

## Model chosen on training outcomes (no prices used)

Ridge least squares on capped margins, recomputed each morning from earlier games only. Lowest log-loss on 5,752
2025-26 games out of 324 combinations: home edge 3 points, margins capped at ±25, no time decay, prior strength 3 games
toward 0.85 × last season's final rating, σ 9.60 (log-loss 0.5302; no cap 0.5333; worst 0.5729). Two settings (0.85,
no decay) sit at the edge of the grid. Because the ratings are shrunk, real margins scatter 12.0 points around them,
so the plan's spread probability with σ 9.6 is overconfident. A calibrated version (margin = 1.252 · pred − 0.28,
SD 11.8, fit on training outcomes before any price was read) is reported as a secondary result.

## H1: does the model add anything to Kalshi's price?

| | Training 2025-26 (4,857 games) | Holdout 2026-27 (1,798 games) |
|---|---|---|
| Brier, model / Kalshi mid / frozen blend | 0.1838 / 0.1787 / 0.1787 | 0.1745 / 0.1638 / 0.1636 |
| Log-loss, model / Kalshi mid | 0.5411 / 0.5272 | 0.5156 / 0.4827 |
| Brier, model minus Kalshi (90% range, resampling game days) | +0.0051 [+0.0036, +0.0068] | +0.0107 [+0.0078, +0.0137] |
| Model's weight next to Kalshi's in a logistic regression | −0.07 (fit, frozen as the blend) | −0.28 [−0.48, −0.07] (Kalshi +1.29) |

A negative weight means: given Kalshi's price, leaning toward the model's view makes the forecast worse.

**Bet rule** (buy the side where model probability − ask − fee ≥ T, ask 15–90¢, one bet per game per market type,
$10 in whole contracts at the ask). T chosen on training profit: 0.12 for all three market types.

| Market, holdout, 1 h quote | Bets | Won (Kalshi's prices expected / model expected) | Profit on cost | Return [90% range] |
|---|---|---|---|---|
| Winner, T 0.12 (chosen) | 173 | 71 (74.4 / 106.7) | −$132.75 on $1,690.75 | −7.9% [−22.4, +6.6] |
| Winner, T 0.03 / 0.05 / 0.08 (not chosen) | 735 / 545 / 358 | | | −10.6% / −12.3% / −5.1% |
| Spread as planned, T 0.12 (chosen) | 642 | 301 (304.3 / 456.9) | −$343.48 on $6,233.48 | −5.5% [−10.8, +0.3] |
| Spread as planned, T 0.03 / 0.05 / 0.08 | 1,319 / 1,158 / 912 | | | −6.2% / −6.2% / −9.0% |
| Spread calibrated (secondary), T 0.12 | 433 | 185 (197.3 / 284.7) | −$441.56 on $4,208.56 | −10.5% [−18.7, −3.2] |

The bets won about as often as Kalshi's prices implied and far less often than the model implied (winners 71 vs 74 vs
107), so the return is roughly minus the fee and spread, worse where the model's picks were wrong. On training the same
rules ran −9.3% to +8.8% for winners (the chosen T 0.12 made +8.8% on 163 bets, range −8% to +26%: noise, as the
holdout showed) and −1.3% to +0.8% for spreads. At the 5-minute quote the holdout picture is the same: Brier difference
+0.0107, winners −5.1% (182 bets), spreads −5.5% (697).

## H2: is the gap larger in low-attention games?

| Holdout, 1 h quote | Winner bets, T 0.12 | Spread bets as planned, T 0.12 | Spread calibrated, T 0.12 |
|---|---|---|---|
| Both teams high-major | 26, +19.8% [−9.7, +48.2] | 63, +4.0% [−12.0, +21.1] | 45, +3.7% |
| One high-major | 19, −8.0% [−67.6, +53.8] | 253, −3.2% [−15.5, +8.8] | 141, −5.1% |
| Neither high-major | 128, −13.4% [−30.8, +4.1] | 326, −9.2% [−16.0, −2.1] | 247, −16.2% [−26.8, −6.6] |
| Lowest Kalshi-volume third (under 2,830 contracts in the 6 h before tip) | 43, −17.5% [−53.0, +21.1] | | |
| Middle / highest volume third | 58, −5.7% / 72, −3.8% | | |

Brier, model minus Kalshi, by group (descriptive, not a pre-registered test): holdout neither high-major +0.0132
(1,224 games), both +0.0094 (206), one +0.0035 (368, mostly lopsided games); lowest volume third +0.0122, highest
+0.0110. Training: +0.0043 to +0.0061 in every group. Kalshi was ahead of the model in every group in both seasons.
H2 is not supported: the low-attention games are where the model did worst against Kalshi.

## Found after looking (not tests)

- The small positive groups (both-high-major winners +19.8% on 26 bets, spreads +4.0% on 63) run against H2 and rest
  on a few dozen bets.
- Holdout spread bets priced 45–55¢ made +7.1% [−0.5, +15.7] (356 bets) while 30–45¢ lost −21.6% and 55–70¢ −15.7%;
  this split was not tested on training and is most likely noise around a losing rule.

## Caveats

- One simple model: margins only, no tempo, efficiency, injuries or lineups. A stronger public model (KenPom-style)
  might close some of the gap, but Kalshi's price already seems to carry such ratings and more.
- The holdout is November–December, when last season's prior weighs most and early-season ratings are noisy; the
  model was also behind Kalshi through the whole of 2025-26.
- Quotes are the top of book at the end of a 1-minute candle; depth was not checked, and $10 orders are assumed to fill
  at the ask. Any depth or slippage would only make the returns worse.
- Two grid settings sit at the edge; extending the grid would not change the conclusion (the best and worst of 324
  combinations differ by 0.04 in log-loss, while the model trails Kalshi by 0.03 on training and 0.033 on the holdout).
- Nothing here suggests a forward paper test: no holdout return had a 90% range above zero.

## Files (in `research/ncaamb_ratings/`; raw data in `data/`, git-ignored)

`PLAN.md` (pre-registration and dated training choices), `pull_espn.py` → `data/games.json`, `pull_kalshi.py`
(`markets`, `match`, `winner`, `spread`) → `data/k_GAME.json`, `k_SPREAD.json`, `matched.json`, `q_winner.json`,
`spread_chosen.json`, `q_spread.json`; `ratings.py` (the model); `tune.py` → `data/tune.json`, `data/chosen.json`;
`evaluate.py train` → `data/train.txt`, `data/train_choice.json`; `evaluate.py holdout` → `data/holdout.txt` (refuses
to run again once that file exists). Kalshi and ESPN responses are cached in `research/sweep/cache/`, so reruns are
offline. Run everything from the project folder with the framework Python.
