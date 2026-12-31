# College basketball power ratings against Kalshi: pre-registered plan

Written 2026-12-30 ~19:15 ET, before any Kalshi price was compared with a rating or an outcome (owner's go
2026-12-30: "Yes, can you start both of these to see if they are profitable", after a video arguing that simple power
ratings beat the market in low-attention college games). Choices made later on the training data are appended below
with their date. The holdout is evaluated once, after every training choice is recorded here.

## Hypotheses

- **H1.** A margin-based power rating built from public scores carries information that Kalshi's pre-tip price lacks
  in men's college basketball (Division I).
- **H2** (the video's claim). Any such gap is larger in low-attention games: games where neither team is in a
  high-major conference, and games in the lowest Kalshi-volume tercile.

## Data (facts checked 2026-12-30)

- ESPN men's college basketball scoreboard, `.../mens-college-basketball/scoreboard?dates=YYYYMMDD&groups=50&limit=500`:
  final scores, home/away, `neutralSite`, each team's `conferenceId`, scheduled start. Regular season and postseason
  only (`season.type` 2 and 3; exhibitions dropped). Seasons 2024-25 (prior ratings only), 2025-26 (training) and
  2026-27 to 2026-12-29 (holdout).
- Division I teams: those carrying a Division I conference id on ESPN that season; every other opponent is pooled into
  one "non-Division-I" team.
- High-major conferences: ACC, Big East, Big Ten, Big 12, SEC. ESPN's groups endpoint has no power-conference grouping,
  so no other conference was added (the 2026-27 Pac-12 is treated as not high-major).
- Kalshi KXNCAAMBGAME (winner) and KXNCAAMBSPREAD (spread), settled, from `/historical/markets` and `/markets`
  (public, no key). Counted 2026-12-30: KXNCAAMBGAME has about 5,280 games closing Nov 2025 to Apr 2026 and the
  2026-27 games so far, so the split below is the first one planned (train 2025-26, holdout 2026-27).
- Kalshi events matched to ESPN games by ET date (±1 day) and both team names, or the abbreviation pair in the ticker
  (as `research/sweep/sports_lines/espn_starts.py` does). Tip = ESPN's scheduled start.
- Quotes: 1-minute candles of each market from 6 h before tip to tip; quote = the YES bid and ask of the last candle
  ending at or before 1 h before tip (primary) and 5 min before tip (secondary). A quote counts only if
  0 < bid < ask < 1 and ask − bid ≤ 6¢.
- Winner market: the home team's market (ESPN's home; on neutral courts ESPN's listed home). Buying the away side =
  NO on that market at 1 − bid. If the home team's market is missing, the away team's market, flipped.
- Spread markets: per game, the 2 strikes whose home-margin threshold is nearest the line implied by Kalshi's own
  winner mid at the 1 h quote (line = 11 · Φ⁻¹(home mid); 11 is a fixed constant used only to choose strikes, never
  tuned). "Team X wins by over L" = home margin > L if X is home, home margin < −L if X is away. Buying NO at 1 − bid.
- Kalshi volume (for H2): contracts traded in the home market in the 6 h before tip (sum of 1-minute candle volume).
  Terciles cut within the holdout's games that have a quote.

## Model (form fixed)

- Weighted ridge least squares: margin_home = r_home − r_away + h · (not neutral) + error.
- Margins capped at ±C before fitting. Game weight halves every λ days (age measured from the rating date).
- Ridge prior: each team's rating is pulled toward ρ × its final rating last season, with strength κ (in units of
  full-weight games). Teams with no rating last season start at 0. The pooled non-Division-I team is one team.
- Ratings recomputed each morning (ET) from games before that date only. Solved by Gauss-Seidel sweeps, warm-started
  from the previous day, to a tolerance checked against a full solve.
- Win probability Φ(pred / σ). Spread: P(home margin > L) = Φ((pred − L) / σ), the same σ.
- Last season's final ratings for the prior come from the same parameters run over that season (2024-25 with no prior,
  for 2025-26; 2025-26 for 2026-27).

## Tuning on training (2025-26) only

- Grid: h ∈ {2, 3, 4}, C ∈ {15, 20, 25, none}, λ ∈ {30, 60, ∞} days, κ ∈ {1, 3, 6}, ρ ∈ {0.5, 0.7, 0.85}
  (324 combinations). σ for each by maximum likelihood of the win outcomes (log-loss minimised over σ).
- Chosen combination: lowest log-loss on the outcomes of all 2025-26 Division I vs Division I games (Kalshi-listed or
  not). No betting return is used for this.
- The only parameter tuned on returns: the bet threshold T ∈ {0.03, 0.05, 0.08, 0.12}, separately for winner and spread
  markets, by the highest total profit on the 2025-26 Kalshi games (1 h quote; ties to the larger T).
- Blend: logistic regression of the outcome on logit(Kalshi mid) and logit(model) fit on the 2025-26 Kalshi games;
  its coefficients are frozen for the holdout's blend Brier.

## Measures on the holdout (2026-27 games to 2026-12-29), evaluated once

1. Brier and log-loss of the model, of Kalshi's mid and of the frozen blend, on the same games. Logistic regression of
   the outcome on logit(Kalshi mid) and logit(model) fit on the holdout: the model's weight with a 90% range from
   resampling game days (2,000 resamples).
2. Bet rule: buy the side where model probability − ask − fee ≥ T, ask 15–90¢, at most one bet per game per market
   type (the larger edge). $10 a bet in whole contracts at the ask, Kalshi taker fee 0.07 · C · p · (1 − p) rounded up
   to the cent per order. Return = profit / cost, 90% range from resampling game days. Split by tier (both / one /
   neither team high-major), Kalshi-volume tercile and price band (15–30, 30–45, 45–55, 55–70, 70–90¢).
3. The same for the spread markets.
4. Secondary: the same at the 5-minute quote; the bet rule at every T in the grid (reported, not chosen).

## What would count

- H1 supported only if the model's weight in the holdout regression has a 90% range above zero **and** the bet rule's
  return has a 90% range above zero. H2 supported only if the low-attention split's return is above the others' and
  its own range is above zero. Anything else found by splitting the holdout further is "found after looking".

## Choices recorded on training

(appended below as they are made)

### 2026-12-30 ~20:30 ET, before any price was used (data facts and one scope choice)

- ESPN: 6,292 / 6,300 / 2,873 final games in 2024-25 / 2025-26 / 2026-27 (to 12-29). Division I = 31 conferences in
  2024-25 and 2025-26 by the 6-game test; for 2026-27, before conference play, a conference also counts if it holds a
  team that was Division I the season before (32 conferences, 365 teams). Non-Division-I opponents pooled (~350 schools).
- Kalshi: 7,406 settled game events; 7,320 matched to ESPN games (abbreviations or names; 84 unmatched, mostly
  non-Division-I opponents and ~15 UAlbany games whose names differ). 2 left out where Kalshi's result disagreed with
  ESPN's score.
- **Scope choice:** the Kalshi comparison uses Division I vs Division I games only (training 5,003, holdout 2,010
  matched), because the model rates every non-Division-I opponent as one pooled team. Made before any price was read.
- Ratings solved to 0.005 points (warm-started Gauss-Seidel; a solve to 1e-7 moved no prediction by more than 0.005).

### 2026-12-30 ~20:45 ET, tuning result (outcomes only; no price read yet)

- Grid run (`tune.py`, `data/tune.json`): lowest log-loss on 5,752 Division I games of 2025-26 =
  **h 3, C 25, λ none (no decay), κ 3, ρ 0.85, σ 9.595** (log-loss 0.5302; next best h 2 at 0.5303; no cap at best
  0.5333; worst combination 0.5729). ρ 0.85 and "no decay" are at the edge of the grid. Saved as `data/chosen.json`.
- Found while checking: the margin residual around these predictions has SD 11.97, larger than σ 9.6, because the
  ratings are shrunk (OLS on training: margin = 1.252 · pred − 0.281, residual SD 11.83). The plan's spread
  probability Φ((pred − L)/σ) with σ 9.6 is therefore too confident far from the predicted margin. **Primary spread
  result stays as pre-registered**; a **secondary** spread version uses the calibrated margin,
  P(home margin > L) = Φ((1.252 · pred − 0.281 − L) / 11.83), fit on training outcomes only, decided before any price was
  read. Its threshold T is tuned on training returns like the primary one.

### 2026-12-30 ~21:50 ET, training choices on Kalshi prices (2025-26 only; `evaluate.py train`, `data/train.txt`)

- 4,857 training games with a two-sided winner quote 1 h before tip (heavy favourites with no YES offer, 96–99¢ bid /
  $1 ask, have no valid quote and are left out); 4,185 games with spread quotes (7,308 markets).
- Bet thresholds by highest training profit: **T winner 0.12, T spread 0.12, T spread (calibrated) 0.12** (all four
  winner thresholds below 0.12 lost money on training; 0.12 made +8.8% on 163 bets, 90% range −8% to +26%).
- Frozen blend: logit P = −0.0161 + 1.0683 · logit(Kalshi mid) − 0.0687 · logit(model).
- Nothing else is chosen from here on. Next step: `evaluate.py holdout`, once.

### 2026-12-30 ~21:55 ET, holdout evaluated once (`evaluate.py holdout`, `data/holdout.txt`)

Results in `RESULTS.md`. No choice was changed after this run.
