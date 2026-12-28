# Kalshi US game lines and NFL props: are they priced fairly before the start? (sweep: sports_lines)

Measured 2026-12-25 from Kalshi public data (reads only, no key, no orders). Scripts in this folder; every number
below is in `summary.txt`, `tables.txt` or `cuts.txt` and can be regenerated (commands at the end).

## Question

For game winner, spread and total markets (plus team totals and first halves) in NFL, NCAAF, NBA, MLB, NHL and men's
college basketball, and for NFL player props: is Kalshi's price ~24 h and ~1 h before the start close to the realised
frequency? Is there a favourite-longshot pattern? Does anything survive the fee at the size available?

## Data

- **Series** (from `research/sweep/series.json`, all `fee_multiplier` 1): game winners (`KX{NFL,NCAAF,NBA,NHL,NCAAMB,MLB}GAME`),
  spreads and totals, team totals (NFL, NCAAF, NBA), first-half spreads/totals (NFL, NCAAF, NBA, NCAAMB), NFL props
  (`KXNFLTD` touchdowns N+, `KXNFLFIRSTTD`, `KXNFLRECYDS`, `KXNFLRSHYDS`, `KXNFLPASSYDS`, `KXNFLREC`, `KXNFLPASSTDS`;
  `KXNFLANYTD` and `KXNFL2TD` had no recent settled markets), MLB game / total / spread / run in 1st inning.
- **Fees:** every GAME series and the NFL/NBA/NCAAF/NCAAMB spread and total series are `quadratic_with_maker_fees`
  (taker 0.07·p·(1−p), maker 0.0175·p·(1−p)); NHL spreads/totals, all team totals, first halves, MLB totals/spreads/RFI
  and the NFL yardage/TD props are `quadratic` (takers only). `KXNFLFIRSTTD` charges makers.
- **Recent window** (`/markets`, settled with close before 2026-12-25 05:00 UTC; games 2026-11-01 to 12-25):
  NFL 108 games, NCAAF 508, NBA 364, NHL 371, NCAAMB 2,336. All game-winner markets; spreads, totals and other ladders
  sampled **by game** (outcome-blind hash of the event code; NBA spreads/totals 50%, NCAAF 40%, NCAAMB 15%, team totals
  and first halves 25% / 15%, NFL receiving and reception props 40%, rushing 50%) because Kalshi answered about one
  candle call every 3–6 s with ten helpers sharing the IP. 85,388 markets listed 1 h or more before the start were
  pulled (971 batch candle calls). Markets listed later (in-game ladders) are excluded.
- **MLB** (season over, only in `/historical`, one candle call per market): random sample of 250 games (one game-winner
  market each), 120 totals, 60 spreads, 100 RFI, from the 2025 postseason and the 2026 season. Small: treat as a sketch.
- **Live depth:** order books read once at 18:54–19:00 ET 2026-12-25 for 72 open markets (NBA 1.1–3.6 h before tip,
  NFL 1.3 and 21.6 h, NCAAF 17–19 h, NHL 23–24 h). No NCAAMB games were within 50 h (Christmas break); the soonest
  NCAAMB favourites' books (65 h out) were empty.

### Start times (checked, not assumed)

`occurrence_datetime` = scheduled start + 3 h (game markets: `expected_expiration_time` = start + 3 h; spreads and
totals: start + 6 h). Matched every game event to ESPN's scoreboard (`espn_starts.py`):

| League | Events | Matched to ESPN | Kalshi time within 5 min of ESPN | Off |
|---|---|---|---|---|
| NFL | 108 | 108 | 104 | 4 flexed games, Kalshi 3–7 h off |
| NBA | 364 | 364 | 362 | 2 |
| NHL | 371 | 371 | 370 | 1 |
| NCAAF | 508 | 493 | **332** | a third off by 0.5–7 h, both ways (Kalshi kept a placeholder, often 20:00 UTC) |
| NCAAMB | 2,336 | 2,258 | 2,180 | mostly Kalshi 15–60 min early |
| MLB | 4,695 | 3,738 | ticker's ET time (`26OCT282000` = 20:00 ET) matched ESPN to 5 min in ~97% | |

So `research/pull_pregame.py`'s rule (start = expected expiration − 3 h) holds for NBA game markets but would put a
third of college-football "1 h before" quotes in the middle of the game. Used here: ESPN's start when matched and the
game market closed a plausible time later (e.g. NBA 120–210 min, NCAAF 150–300 min; game length close − start: NFL
median 187 min, NBA 152, NHL 163, NCAAF 205, NCAAMB 130, MLB 174); otherwise the earlier of Kalshi's time and close −
the longest plausible game. MLB: the ticker's ET time. Of all recent markets, 240,806 were dated by ESPN, 3,407 by
the fallback, 953 by Kalshi's time alone.

## Method

Sweep method (`research/sweep/common.py`): YES bid/ask of the last hourly candle ending at or before the start − h,
h = 24, 6, 1 and 0 (0 = the last full hour before the start); the candle had to end within 2 h of that time and the
market had to be listed before it. `K.legs(bid, ask, settled value, group = game, when = start, mult = 1,
maker_mult = 1 where the series charges makers)`; spread ≤ 6¢ (drops in `summary.txt`: almost none at 1 h for game
winners, which are listed 3–4 days ahead (MLB ~72 h, NCAAMB ~96 h); NBA and NCAAMB ladders are listed only ~20–30 h
ahead and at 24 h were mostly wider than 6¢ (NBA spreads: 1,106 kept, 1,520 dropped), so for ladders read 6 h as
the early horizon). Bands, returns, 90% ranges from resampling whole games, first/second half, as in `common.table`
(computed from per-game sums for speed, same definitions).
Extra per league × type: Brier of the mid, calibration of the mid by band, a favourite-longshot slope (logistic fit of
the result on logit(mid): 1 = calibrated, > 1 = favourites win more than priced), and the drift 24 h → 1 h.
Game-winner markets come in mirror pairs (team A YES ≈ team B NO), so their "all prices" returns are almost exactly
minus the spread and fee, with very narrow ranges; read the band tables for them.

## Results

### 1. Overview, 1 h before the start (`summary.txt` has 24 h, 6 h and 0 h; they look the same)

| League / type | Games | Quotes | Slope [90%] | YES taker, all prices | NO taker | Resting bids YES / NO (upper bound) |
|---|---|---|---|---|---|---|
| NFL game | 107 | 214 | 1.17 [0.79, 1.75] | −3.7% | −3.7% | +0.3 / +0.3% |
| NFL spread | 108 | 2,768 | 1.20 [0.98, 1.46] | −4.8% | −2.6% | +1.6 / 0.0% |
| NFL total | 108 | 2,043 | 1.07 [0.94, 1.27] | +1.8% | −8.2% | +5.9 / −4.7% |
| NFL team total | 54 | 1,371 | 1.05 [0.93, 1.22] | +1.2% | −7.1% | +5.9 / −3.1% |
| NFL 1st-half spread | 106 | 1,673 | 1.20 [0.99, 1.45] | −0.5% | −4.5% | +8.2 / −1.5% |
| NFL 1st-half total | 106 | 1,366 | 0.96 [0.83, 1.13] | −0.9% | −5.1% | +3.7 / −1.0% |
| NFL player props (TD, yards, receptions) | 109 | 17,542 | 1.02 [0.98, 1.07] | −4.3% | −2.9% | +4.2 / +0.5% |
| NFL first TD | 106 | 2,097 | 0.95 [0.73, 1.23] | −14.6% | −0.9% | +11.5 / +0.4% |
| NCAAF game | 502 | 1,004 | 1.05 [0.91, 1.23] | −3.6% | −3.5% | +0.3 / +0.4% |
| NCAAF spread | 197 | 4,036 | 1.00 [0.84, 1.19] | −7.5% | −1.8% | −0.7 / +1.6% |
| NCAAF total | 197 | 2,677 | 0.99 [0.87, 1.11] | −4.4% | −3.7% | +0.7 / +1.2% |
| NCAAF team total | 93 | 2,122 | 0.99 [0.89, 1.13] | −2.6% | −4.5% | +2.2 / +0.6% |
| NBA game | 364 | 728 | 0.91 [0.70, 1.09] | −3.9% | −3.8% | +0.3 / +0.4% |
| NBA spread | 169 | 5,513 | 0.89 [0.77, 1.04] | −12.0% | −0.5% | −3.5 / +2.7% |
| NBA total | 169 | 4,901 | 1.05 [0.95, 1.16] | −9.0% | +1.1% | −4.0 / +6.6% |
| NBA team total | 92 | 3,312 | 1.04 [0.95, 1.20] | −9.8% | +0.9% | −3.3 / +7.9% |
| NBA 1st-half spread / total | 91 | 1,721 / 1,717 | 0.95 / 1.13 | −5.3 / −8.1% | −3.5 / −1.2% | |
| NHL game | 371 | 742 | 1.08 [0.67, 1.48] | −4.2% | −4.1% | +0.2 / +0.2% |
| NHL spread (puck line) | 371 | 1,484 | 1.15 [0.84, 1.44] | −10.7% | −0.9% | −2.1 / +2.1% |
| NHL total | 371 | 3,234 | 1.01 [0.92, 1.10] | −2.8% | −3.4% | +1.0 / +1.6% |
| NCAAMB game | 2,024 | 4,044 | 1.02 [0.95, 1.08] | −3.3% | −3.1% | +0.4 / +0.6% |
| NCAAMB spread | 369 | 4,218 | 0.97 [0.89, 1.05] | −10.9% | −0.7% | −2.4 / +3.5% |
| NCAAMB total | 368 | 5,668 | 0.98 [0.91, 1.09] | −7.4% | −1.7% | −1.2 / +4.8% |
| NCAAMB 1st-half spread / total | 63 / 64 | 582 / 684 | 1.02 / 0.95 | −11.3 / −5.8% | −2.4 / −4.5% | |
| MLB game (sample) | 250 | 250 | 1.33 [0.73, 1.85] | −8.3% | −0.1% | −4.1 / +4.5% |
| MLB total (sample) | 118 | 118 | 0.85 [0.58, 1.25] | −15.5% | +10.0% | |
| MLB run in 1st inning (sample) | 100 | 100 | 2.1 [0.4, 4.7] | −14.1% | +5.0% | |

Median quoted spread 1¢ (game winners, NFL lines) to 2–3¢ (NBA/NCAAMB ladders, first halves). The mid is close to the
result everywhere: every slope's 90% range contains 1 at every horizon, and of 842 calibration cells (league × type
× horizon × mid band, 30+ games) 79 had a 90% range for won − mid excluding zero (9%; a two-sided 90% range does that
10% of the time by chance). The ones with the most games are NCAAMB game winners (section 3). The YES/NO
asymmetry on ladders is mostly
because YES on a ladder rung is usually the longshot side (average YES price 0.27–0.29 on NFL spreads), where the
fee and the 1¢ tick cost more per dollar; it does not by itself mean NO is underpriced: no all-price NO return is
above zero with its 90% range excluding zero at any horizon (except one 8-quote cell); at 1 h NBA total NO is
+1.1% [−5.4, +7.0] (169 games) and MLB total NO +10.0% [−2.6, +22.6] (118 games).

### 2. Favourite-longshot pattern

- Longshots lose more per dollar at the ask, as the fee and the tick predict: YES taker in the 2–10¢ band −22% to
  −64% across types (e.g. NCAAMB game −52.5% [−73.9, −28.4], NFL TD props −29.6% [−42.9, −16.0], 2,065 rungs).
  Measured against the mid, the miscalibration of the tails is small: mid < 10¢ won 1.5 points less than the mid on
  NCAAMB game winners [−2.8, −0.2], −2.0 [−4.2, +0.6] on NBA totals, about 0 on NFL props and first-TD markets.
- Buying the favourite side does not beat the fee in general. Pooled (`cuts.txt`, "Heavy favourites everywhere"),
  1 h before: spreads/totals/team totals/first halves bought at a 90–95¢ ask −1.5% [−2.5, −0.6] (7,322 quotes,
  1,153 games); at 95–99¢ −1.9% [−2.8, −1.2] (5,899, 1,066 games); NFL props at 90–95¢ −1.3% [−2.4, −0.4], 95–99¢
  −1.0% [−1.6, −0.4] (3,816 rungs, 109 games). The NFL TD ladder's NO side at 95–99¢ was −0.3% [−1.3, +0.5].
- NFL lines lean toward favourites winning more than priced (slope 1.20 on full-game and first-half spreads,
  1.17 on game winners; spread bands 0.55–0.90 won 6–10 points above the mid), but every range includes 1 and it is
  one 8-week sample of 108 games.

### 3. Screen for interesting cells

3,230 cells (league × type × horizon 24/6/1 h × 4 sides × price band); 2,454 with 30+ games. 136 had a 90% range
above zero and both halves positive, but 117 of those are resting-bid cells, which assume every bid fills (tennis and
weather showed that the bids that fill are the losing ones). 19 are taker cells; most repeat the same markets at
24, 6 and 1 h:

| Cell (taker at the ask) | Games | Price | Won | Return [90%] | Halves |
|---|---|---|---|---|---|
| **NCAAMB game winner, favourite at 95–99¢, 1 h** | 260 | 0.969 | 99.2% | **+2.2% [+1.3, +3.0]** | +1.4 / +2.9 |
| same, 6 h / 24 h | 258 / 265 | 0.969 / 0.968 | 98.8 / 99.2% | +1.8% / +2.3% | both + |
| NFL 1st-half spread YES 55–70¢, 24/6/1 h | 51–56 | 0.60 | 74–75% | +19 to +21% [+1.5…+3.8, +34] | +30 / +9 |
| NFL 1st-half spread NO 90–95¢, 6/1 h | 90–96 | 0.918 | 96–97% | +4.2 / +5.0% | both + |
| NBA team total NO 45–55¢ and 70–80¢, 6 h | 92 | 0.50 / 0.74 | 59.5 / 80.8% | +15.3 / +6.6% | both + |
| NCAAMB spread NO 70–80¢ / 80–90¢, 24 h | 32 / 35 | 0.75 / 0.85 | 90 / 93% | +17.9 / +9.0% | both + |
| NCAAMB spread NO 45–55¢, 6 h | 286 | 0.50 | 57.2% | +10.4% [+0.8, +19.3] | +1.4 / +18.7 |
| NFL team total YES 95–99¢, NCAAF team total NO 95–99¢, NBA total NO 90–95¢ (24 h) | 52 / 52 / 30 | 0.92–0.97 | 97–99% | +2.5 / +2.5 / +4.7% | both + |

1,234 taker cells with 30+ games were looked at (19 hits, 1.5%), and neighbouring horizons share their markets, so
a handful of these would turn up by chance even if nothing were mispriced. 269 cells had a 90% range below zero
(mostly longshot YES).

**NCAAMB game winners in detail** (`cuts.txt`), one market per game (the favourite's):

- 95–99¢ favourites, 1 h: 2 losses in 260 games; at the break-even win rate (0.971) the chance of 2 or fewer is 0.019
  (0.055 at 6 h: 3 losses in 258). By the market's 24 h volume tercile +3.2 / +1.8 / +1.6%; November +1.8%,
  December +2.9% (87 games). The same price band is **negative** in NCAAMB spreads/totals (−3.2% [−4.5, −1.8],
  352 games) and in every other league's lines and props (above), so it is not a general "heavy favourites are
  cheap" effect, and it is one cell among ~1,200. The 90–99¢ band as a whole: +1.1% [−0.7, +2.8] (361 games).
- 55–70¢ favourites are overpriced: 616 games, won 55.8% at 61.7¢, −11.8% [−17.2, −6.9], both halves and both months
  negative (mid 4.5 points too high [−7.2, −1.2]); concentrated in the busiest third of markets (won 49.0% at 60.8¢,
  −21.5% [−30, −12]). But the tradable mirror, buying the underdog at 30–45¢, made only +5.6% [−1.9, +13.8] (630 games),
  because the spread and fee are a larger share of the cheaper side. Fails the rule (range includes zero). Cut by
  volume after looking, the busiest third of games with a 50–70¢ favourite gave the underdog +11.3% [+1.5, +21.2] at
  1 h but +4.5% [−5.4, +14.0] at 6 h (350 games), so not stable either.

### 4. 24 h vs 1 h

Calibration, slopes and taker returns are the same at 24 h, 6 h, 1 h and the last hour (`summary.txt`). Mids move
little: from 24 h to 1 h the average move was within ±1.3 points in every league × type × price third (e.g. NFL props
favourites −0.7 [−0.8, −0.6], NCAAMB games +0.1 to +0.3), against round-trip costs of 2–32% (buy at the 24 h ask,
sell at the 1 h bid, two taker fees). No drift worth trading.

### 5. Size available today (18:54–19:00 ET, medians of the YES and NO sides)

| Market | Time to start | Spread | Contracts at the best ask / within 2¢ |
|---|---|---|---|
| NFL game (LAR @ SEA tonight, CIN @ IND tomorrow) | 1.3 / 21.6 h | 1¢ | ~500,000 / 2,600,000 (millions on the favourite side) |
| NFL spread / total | 1.3–21.6 h | 1¢ | ~8,700 / 84,000–106,000 |
| NFL TD props | 1.3–21.6 h | 1¢ | ~8,500 / 33,600 (a few hundred on some NO sides) |
| NFL receiving yards | 1.3–21.6 h | 2¢ | ~170 / 1,900 |
| NBA game (OKC @ MIN, DEN @ GSW) | 1.1 / 3.6 h | 1¢ | ~170,000 / 435,000 |
| NBA spread / total | 1.1–3.6 h | 1–2¢ | ~2,400–3,000 / 15,000–32,000 |
| NCAAF game / spread / total (bowls) | 17–19 h | 1–2¢ | 23,000 / 2,700 / 650 at best |
| NHL game / spread / total | 23–24 h | 1–2¢ | 2,900 / 3,500 / 1,150 at best |

NCAAMB was not checkable. As a proxy, the middle third of the 95–99¢ NCAAMB favourites traded 3,900–8,600 contracts
in the 24 h before tip (volume terciles in `cuts.txt`).

## Findings

1. **No edge on game lines or NFL props as a group.** The mid is calibrated within a few points in every league and
   market type, at 24 h and at 1 h; taking the ask loses about the spread plus the fee (game winners −3.1% to −4.5%;
   ladders more on the longshot side). 79 of 842 calibration cells and 19 of 1,234 taker cells stood out, about
   what chance gives. The favourite-longshot pattern is what the fee and the 1¢ tick produce, not a
   mispricing that buying the favourite captures: favourites at 90–99¢ lose 1–2% in lines and props.
2. **Can't tell: NCAAMB game winners.** Favourites at 95–99¢ returned +2.2% [+1.3, +3.0] (260 games, 2 losses,
   chance ~0.02 at break-even), and 55–70¢ favourites were overpriced by ~4.5 points (616 games) with the underdog
   side +5.6% [−1.9, +13.8]. One season's first two months, found among ~1,200 taker cells, isolated (not in NCAAMB
   spreads or other leagues), and the heavy-favourite bet risks ~97¢ to make ~2¢. Needs an out-of-sample test.
3. Kalshi's own start time is wrong for about a third of college-football games and for flexed NFL games; any
   pre-game strategy on those must take the time from elsewhere (ESPN here).
4. Resting bids look positive only under the every-bid-fills assumption (+0.2% to +0.6% on game winners, a few % on
   ladders); not tested against fills, and the tennis/weather sweeps found the filled ones lose.

## Caveats

- One season segment (Nov–Dec 2026) for the recent leagues; NFL is 108 games. MLB is a small historical sample (250
  games), so its rows (e.g. totals NO +10%, RFI NO +5%) are noise-sized.
- Ladders were sampled by game (outcome-blind), so spread/total rows rest on 92–372 games, not all of them.
- Candle bid/ask closes are hour-end snapshots; the price you could trade at that moment may differ by a tick. Fees
  are per contract unrounded; Kalshi rounds up per order (negligible above ~100 contracts, ~1¢ on a one-contract order).
- Settlement values used as paid (ties pay 0.50); markets whose players did not play (props with no result) dropped.
- The multiple-comparison count is approximate; cells at 24/6/1 h share markets, so they are not independent.

## What trading it would need

- Nothing here supports a live strategy. The one lead (NCAAMB moneylines: favourites at 95–99¢, possibly underdogs at
  30–45¢ in busy games) would first need an out-of-sample check: either last season's NCAAMB from `/historical`
  (one candle call per market; ~2,000 calls to get ~250 heavy-favourite games) or a forward paper log from late
  December through March, recording the ask and the size at the ask 1–6 h before tip. Size per game is likely a few
  hundred to a few thousand contracts at the ask (not measured live), so even if real it is worth tens of dollars
  per game, with a ~$0.97 loss per contract about once in a hundred.
- Any pre-game bot here must take start times from a schedule feed, not Kalshi's `occurrence_datetime`, for college
  football.

## Files

- `download.py` market lists → `data/{series}_markets.json`; `espn_starts.py` ESPN start times → `data/starts.json`;
  `pull_candles.py` (recent, batch candles) → `data/quotes.json`; `pull_hist.py` (MLB, `/historical`) →
  `data/hist_quotes.json`; `analyze.py` → `summary.txt` (overview, pooled blocks, screen, drift), `tables.txt` (every
  series × horizon, full band tables), `cells.json`, `quotes.csv.gz` (every kept quote); `cuts.py` → `cuts.txt`
  (NCAAMB detail, volume terciles, heavy favourites pooled, binomial checks); `depth.py` (live order books) →
  `data/depth.jsonl` (`depth.py report` reprints the medians).
- Rerun from the project folder with `/Library/Frameworks/Python.framework/Versions/3.11/bin/python3`, in this order:
  `research/sweep/sports_lines/download.py`, `espn_starts.py`, `pull_candles.py`, `pull_hist.py`, `analyze.py`,
  `cuts.py`. All Kalshi and ESPN reads go through `research/sweep/common.py` and are cached, so a rerun costs no
  requests except `depth.py`.
