# Entertainment / Culture markets on Kalshi: where (if anywhere) is there money?

Sweep helper "entertainment", 2026-12-25. Reads only: public Kalshi endpoints through `research/sweep/common.py`, the
Wayback Machine's public CDX index and archived pages (≥ 1 s apart). No orders, no keys, nothing paid.

## Question

1. The sweep's standard table for Kalshi's Entertainment, Culture and Social categories, by market type, price band
   and horizon: does buying at the ask beat the taker fee anywhere, and what does the resting-bid upper bound say?
2. The data question. These markets settle on numbers that build up in public (a film's Tomatometer as reviews
   arrive; charts from daily data). For the biggest type, Rotten Tomatoes, is there a free record of where the
   number stood at past times, and did that public number predict the result better than Kalshi's price at the
   same moment?

## Data

| Type | series fetched | settled markets | with candles | events with candles | closes |
|---|---|---|---|---|---|
| Rotten Tomatoes | 120 (all with 100k+ contracts) | 2,985 | 2,974 | 225 films | 2024-04-01 to 2026-12-21 |
| Super Bowl / halftime | 10 | 344 | 104 | 6 | 2025-02 to 2026-10 |
| Reality TV winners / eliminations | 10 | 1,818 | 156 | 12 | 2025-11 to 2026-11 |
| Oscars | 10 | 519 | 135 | 12 | 2022-03 to 2026-03 |
| Spotify charts | 10 | 19,344 | 441 | 97 | 2024-12 to 2026-12 |
| TIME Person of the Year | 4 | 172 | 152 | 7 | 2023-12 to 2026-12 |
| Netflix rankings | 10 | 7,471 | 509 | 63 | 2025-01 to 2026-12 |
| Billboard charts | 10 | 6,193 | 521 | 77 | 2024-05 to 2026-12 |
| Google search rank | 4 | 218 | 161 | 7 | 2025-12 to 2026-12 |
| Grammys | 10 | 735 | 344 | 45 | 2022-02 to 2026-11 |
| Album sales | 5 | 3,179 | 520 | 69 | 2026-02 to 2026-12 |
| Other awards (Critics Choice, SAG, BAFTA, Game Awards, VMA, Tony ...) | 9 | 1,239 | 515 | 63 | 2024-02 to 2026-12 |
| YouTube views | 9 | 13,359 | 508 | 78 | 2026-08 to 2026-12 |
| Eurovision / pageants | 7 | 447 | 227 | 9 | 2025-05 to 2026-11 |
| Emmys | 10 | 461 | 113 | 20 | 2024-01 to 2026-09 |
| Golden Globes | 10 | 619 | 460 | 58 | 2025-01 to 2026-12 |
| App store rank | 3 | 2,657 | 125 | 77 | 2024-11 to 2025-10 |
| Metacritic | 1 | 280 | 93 | 15 | 2026-03 to 2026-11 |
| Other (features, GTA 6, Met Gala, ...) | 14 | 1,204 | 493 | 15 | 2026-05 to 2026-12 |

- Series: the busiest 10 per type by lifetime volume (15 for "Other"; series under 100k contracts skipped), every
  Rotten Tomatoes series (the unified `KXRT` series since 2026-01, 102 films, plus 119 older one-series-per-film
  series, 2024-04 to 2025-12, 123 films). Types are ticker-prefix rules in `mtypes.py`. Box office has no Kalshi
  market of any size (the only series is `KXTOPMOVIE`, $94k lifetime), so it is not covered.
- Candles: hourly YES bid/ask. Rotten Tomatoes: every market that traded, its whole life up to 60 days. Other types:
  a sample of whole events (all recent markets up to 400 a type, 25 older ones, then 100 more older ones that traded
  5,000+ contracts), the last 8 days before close. The older (`/historical`) markets cost one request each, so
  the non-RT types are samples, and thin ones (see the counts above).
- Archive: Wayback Machine captures of `rottentomatoes.com/m/<slug>` for the 2026 films (101 of 102 pages found, 92
  confirmed against Kalshi's final score and used; see section 3).
- Depth: today's order books (2026-12-25 evening, Christmas Day) on open markets with mids of 10-90c (`depth.py`).

## Method

The sweep's standard method (`common.legs` / `table`): YES and NO bought at the ask after the taker fee
0.07·p·(1−p) (per contract, not rounded up per order), and the resting-bid upper bound (every bid fills, no
adverse selection). Price = last hourly candle ending at or before T − horizon, at most 24 h stale, spread ≤ 6c.
T is the event's last close (its scheduled end), not the market's own close: a market that closed early (for
example "above X views at any point", reached) is used only while it was still open, so no quote is picked with
hindsight. Horizons 1 h, 1 d, 3 d, 7 d (`std_table.py`); for Rotten Tomatoes also 1-14 days (`rt_horizons.py`).
Rotten Tomatoes markets settle on the Tomatometer at 10:00 ET on the Monday after wide release, so T is fixed in
advance. 90% ranges resample whole events (films); halves split by close time.

A cell counts as interesting only if its 90% range excludes zero, both halves agree, it has 30+ events, and it
survives the fee at the size on offer.

## 1. Standard table

Full tables: `std_table.txt` (every type, horizon, side and band, plus three pooled groups: awards, charts and
rankings, everything but Rotten Tomatoes). Cell scan (`scan_cells.py`): **2,681 cells, 373 with 30+ events, 134
pass the range-and-halves test; 63 of them positive, 54 of those are the resting-bid upper bound and 9 taker.**
The 9 positive taker cells: Rotten Tomatoes 7 d NO at 20-30c and 30-45c (section 2a); five favourite cells
(RT 1 d NO 90-95c and YES 95-99c, RT 3 d YES 95-99c, pooled awards 3 d YES 95-99c, everything-but-RT 3 d YES 95-99c)
worth +2% to +8% that lost once or never, so their ranges are degenerate (see 2b); everything-but-RT 7 d NO 95-99c,
+1.7% [+0.5, +2.5] over 134 events (the far long shots lose); and everything-but-RT 7 d YES 80-90c, +11.6% [+5, +16]
over 39 events, whose neighbour 90-95c is −4.4%. With 373 testable cells, a few such hits are expected by chance;
none of the non-RT ones is large enough per trade to matter after Kalshi rounds the fee up per order on small
orders.

Everything except Rotten Tomatoes, pooled, 1 day before close (1,808 quotes, 398 events): the usual shape.

| band | YES at ask: won / price, return [90%] | NO at ask: won / price, return [90%] |
|---|---|---|
| 2-10c | 2.1% / 3.9c, −50% [−71, −20] | 1.6% / 5.0c, −70% [−92, −44] |
| 10-20c | 9.3% / 13.3c, −34% [−59, −6] | 15.5% / 14.9c, −2% [−42, +40] |
| 45-55c | 42.9% / 49.6c, −17% [−41, +7] | 54.0% / 50.2c, +4% [−22, +31] |
| 80-90c | 76.7% / 84.9c, −11% [−22, −1] | 83.3% / 84.6c, −3% [−10, +3] |
| 90-95c | 92.5% / 92.1c, −0% [−6, +5] | 93.5% / 92.3c, +1% [−3, +4] |
| 95-99c | 98.2% / 96.7c, +1% [−1, +3] | 97.1% / 97.0c, −0% [−2, +2] |

Long shots lose heavily on both sides; favourites are about fair after the fee; nothing at the ask beats the fee in
the non-RT types, alone or pooled. The resting-bid upper bound is positive for favourites in awards and charts
(+3% to +9%), as it was in every category before it; measured elsewhere in this project (tennis, weather) that
bound vanished once only the bids a later trade printed through were counted. Single non-RT types have 3-60 events
per horizon, too few for a verdict on any one of them; Spotify, YouTube and Billboard markets are mostly one-sided
(bid 0) or wide (half or more of the quotes dropped for spread > 6c at 7 days).

Rotten Tomatoes is where the table is not flat:

| horizon | YES at ask, mid-range strikes | NO at ask, mid-range strikes |
|---|---|---|
| 7 d | 45-55c: won 34% at 49.6c, −33% [−52, −14]; 55-70c: 46% at 62c, −29% [−41, −17]; 70-80c: 54% at 74c, −29% [−40, −17] (61-113 films each, both halves negative) | 20-30c: won 45% at 25c, +70% [+37, +106]; 30-45c: 52% at 37c, +34% [+14, +56] (85-126 films, both halves positive) |
| 3 d | 45-55c: 35% at 48.5c, −31% [−62, −2]; other mid bands span zero | all mid bands span zero |
| 1 d | 95-99c: won 73 of 73 (69 films) at 96.9c, +2.9%; 90-95c 23 of 23, +7.3% | 90-95c: 32 of 32, +7.6% |

## 2. Rotten Tomatoes in detail (`rt_horizons.py`, `rt_horizons.txt`)

### 2a. Before reviews, the ladders price scores too high

The ladder's implied median (the score where P(final > k) crosses 0.5) minus the final score, one value per film:

| days before close | 2026 films (n) | mean [90%] | 2024-25 films (n) | mean [90%] |
|---|---|---|---|---|
| 1 | 100 | −0.2 [−0.4, +0.0] | 113 | −0.2 [−0.5, +0.1] |
| 3 | 101 | −0.0 [−0.5, +0.4] | 111 | −0.2 [−0.6, +0.2] |
| 5 | 97 | +0.4 [−1.0, +1.9] | 106 | +1.5 [+0.3, +2.8] |
| 7 | 95 | +3.7 [+1.6, +5.8] | 107 | +3.8 [+2.0, +5.5] |
| 10 | 93 | +4.1 [+1.8, +6.4] | 105 | +3.4 [+1.6, +5.2] |
| 14 | 84 | +5.7 [+3.0, +8.5] | 95 | +3.0 [+0.9, +5.1] |

Medians are smaller (+1.3 to +3.5 points) and 56-64% of films land below the market's middle: the error is
skewed, a minority of films scoring far below what the market expected. The archive shows why the break comes
between 7 and 5 days: for most wide releases the review embargo lifted 2-6 days before Kalshi's close (first
archived scores, e.g. Avengers: Doomsday 5.6 days out at 51% with 98 reviews, final 40; Hexed 5.9 d; The Hunger
Games 4.9 d; Clayface 4.6 d). Seven days out, the price is mostly a pre-review guess.

The trade that follows, chosen after looking at the 2026 table: **7 days before close, buy NO on every strike whose
YES mid is 45-80c** (taker, at 1 − YES bid, fee included, spread ≤ 6c).

| set | quotes | films | NO won | avg NO price | return [90%] | 1st / 2nd half |
|---|---|---|---|---|---|---|
| 2026 (where the rule was found) | 155 | 78 | 55.5% | 38.2c | +39% [+14, +62] | +28% / +49% |
| 2024-25 (held out) | 150 | 85 | 49.3% | 37.2c | +27% [+3, +52] | +32% / +22% |
| all, by close year 2024 / 2025 / 2026 | 51 / 91 / 163 | 28 / 52 / 83 | 51 / 50 / 55% | | +28% [−8, +69] / +30% [−3, +60] / +37% [+11, +60] | |
| all | 305 | 163 | 52.5% | 37.7c | +33% [+16, +51] | +27% / +40% |

Same rule at other horizons, all films: 5 d +4% [−14, +22], 6 d +20% [+3, +37], 8 d +30% [+15, +45], 10 d +24%
[+8, +40]. Other bands at 7 d: 30-70c +13% [+0, +25], 40-80c +27% [+11, +45], 50-90c +32% [+13, +50], 55-85c +39%
[+18, +58]; NO on 20-45c strikes +2% [−6, +10]. One result per film (strikes averaged): mean +35%, median +29%, 86
of 163 films profitable, 71 lost everything, 72 doubled or more. It is close to a coin flip per film that pays about
2.6 to 1, not a steady grind. The best five films supply about half the 2026 profit (Avengers: Doomsday, Verity,
Other Mommy, Super Mario Galaxy, Mutiny; 42 of 78 films positive) and about two thirds of the 2024-25 profit
(M3GAN 2.0, Snow White, The Watchers, Wolf Man, Regretting You; 47 of 85 positive).

Split by what the archive shows 7 days out (2026 films with readings; `rt_compare.txt`): **no score public yet: 49
quotes, 21 films, NO won 59% at a 37.6c mid, +47% [+2, +88]; a score already public: 22 quotes, 16 films, NO won
27% at 34.5c, −26% [−73, +26]**; status unknown (mostly 2024-25, no readings fetched): 160 quotes, 84 films, +36%
[+12, +59]. The mispricing is in the guess made before reviews; once a score is up the fade loses.

### 2b. Favourites close to settlement

Buy whichever side costs 90-99c at the ask: 1 day before close, 2026: 112 quotes, 73 films, 1 loss, +3.4% [+1.5,
+4.6]; 2024-25: 70 quotes, 55 films, 1 loss, +2.8% [+0.1, +4.5]. At 2-14 days it is −5% to +3% with most ranges
spanning zero, and 2024-25 lost at 5-6 days (−5.4% [−9, −2], −2.7%). Break-even needs fewer than ~4.2% losses;
2 losing quotes in 182 at 1 day is about 1.1%, but with this few losses one more film moves the return by ~1
point and the bootstrap range understates the risk. Small, not established; the profit per trade is 3c on 96c.

### 2c. What is on offer

Around the 7-day point, the strikes the fade buys traded a median 6,700 contracts in the surrounding 48 hours
(quartiles 3,000 and 14,000); their spread was a median 3c (1c in 27% of quotes). Today's books on open RT
markets with mids of 10-90c (`depth.py`, the 12 busiest, closes from 3 days to several weeks away): median 3,350
contracts at the best YES ask, 5,950 within 2c, about $3,600 (YES) / $4,500 (NO) within 2c, ranging from $20 to $67,000. A few hundred
dollars per strike fits on most strikes.
Not measured: the book at the 7-day point in the past (only candles are public), and whether the market moves when
someone sells 7 days out at size.

## 3. The data question: does the public Tomatometer beat Kalshi's price?

### What is free and what it gives

- **Wayback Machine (works).** The CDX index (`web.archive.org/cdx/search/cdx`) lists captures of each film's page;
  an archived page (`/web/<timestamp>id_/<url>`) holds the Tomatometer, the liked / not-liked counts and the review
  count in its structured data (three page formats seen: 2024 `tomatometerScoreAll`, 2025-26 `criticsScore` with
  `score`, and from about November 2026 `criticsScore` with only `scorePercent`; all parsed by `wb.py`). Query-string
  variants of the page (`?cmp=...`) carry the score too; `/reviews` pages do not (rendered in the browser).
  Coverage: 101 of 102 2026 films found (Cliff Booth missing), typically 10-60 captures (2 to 138) in the 45 days
  before close,
  a few a day around release for big films, one or two a week for small ones; 2024-25 films are archived as well
  (their pages were found for 62 of 71 checked). Each page read took 2-7 s, which is the binding cost (about 8-10
  pages a minute).
- **Kalshi** gives hourly candles for every market (1-minute candles exist for recent markets, not used), so the
  price side is timed to the hour.
- **Not used:** Rotten Tomatoes' own review listing (each review with a date) would let the score be rebuilt at any
  time without the archive, but it means automated reads of rottentomatoes.com, which its terms likely forbid; not
  tested. Box office has no Kalshi market worth testing; Spotify / Billboard / Netflix charts publish once a day or
  week, so there is no intraday public number to test against (not measured).

### The test (`rt_captures.py`, `rt_compare.py`, `rt_compare.txt`)

For each 2026 film, up to 8 captures in the 10 days before close (at most one per 12 h; earlier captures are mostly
before the embargo), read and parsed: **538 readings with a score from 92 films** (6 more films dropped because no
reading within 3 days of close matched Kalshi's final score, i.e. the page could not be confirmed). Each reading is
paired with every strike of that film's ladder open at the time: Kalshi's YES bid/ask from the last hourly candle
ending at or before the capture (and one hour later), and the result. Predictions compared on the same pairs:
Kalshi's mid; "naive" (1 if the current score is above the strike); and a drift model (current score plus the
final-minus-current residuals of the *other* films at a similar review count and time to close, scaled by
√(score·(100−score)); leave one film out).

How the public score moves (final minus the archived score):

| reviews at the reading | readings | films | mean | median | moved 3+ points | 5+ points |
|---|---|---|---|---|---|---|
| under 10 | 20 | 14 | −0.7 | −9.0 | 85% | 85% |
| 10-24 | 42 | 24 | −3.0 | −2.0 | 67% | 52% |
| 25-49 | 80 | 49 | −2.4 | −1.0 | 50% | 26% |
| 50-99 | 150 | 69 | −1.8 | −1.0 | 39% | 19% |
| 100-174 | 173 | 55 | −0.6 | 0.0 | 15% | 5% |
| 175+ | 73 | 24 | −0.3 | 0.0 | 5% | 0% |

Early scores run high and fall as reviews accumulate (e.g. Avengers: Doomsday 51% → 40%, The Social Reckoning 70% →
55%, Onslaught 83% → 56%). Kalshi prices that in:

| per reading, distance from the final score | readings | films | Tomatometer | Kalshi ladder median | difference [90%] | mean bias (final − x): TM / Kalshi |
|---|---|---|---|---|---|---|
| all | 456 | 92 | 3.82 | 2.45 | +1.36 [+0.71, +2.04] | −1.53 / −0.23 |
| under 50 reviews | 129 | 54 | 8.80 | 4.60 | +4.20 [+1.95, +6.38] | −2.63 / −0.22 |
| 50-99 reviews | 135 | 66 | 2.73 | 2.13 | +0.59 [+0.24, +0.95] | −1.82 / −0.42 |
| 100+ reviews | 192 | 52 | 1.24 | 1.24 | −0.00 [−0.15, +0.14] | −0.58 / −0.10 |

Probabilities on the same reading × strike pairs (spread ≤ 6c; "uncertain" = Kalshi mid 5-95c):

| predictor | Brier, all 2,400 pairs | Brier, 1,470 uncertain pairs | log loss, uncertain |
|---|---|---|---|
| Kalshi mid at the reading (candle ending up to 1 h before) | 0.0888 | 0.1364 | 0.430 |
| Kalshi mid 1 h later | 0.0848 | 0.1296 | 0.410 |
| Tomatometer, naive | 0.1631 | 0.2434 | 1.567 |
| Tomatometer + drift model | 0.1188 | 0.1700 | 0.526 |
| combined, leave-one-film-out logistic | | 0.1354 | 0.427 |

Brier(model) − Brier(Kalshi) = +0.030 [+0.018, +0.044] on all pairs, +0.034 [+0.017, +0.050] on uncertain ones:
Kalshi is better, at every review count and every time to close. The combined fit puts weight 0.94 on Kalshi's
logit and 0.25 on the model's and improves the Brier by 0.001 (not a measurable gain). Where the two disagree by
more than 15 points, results follow Kalshi: model above the mid by 15+ (359 pairs, 72 films): mid 0.36, model 0.68,
outcome 0.37; model below by 15+ (205 pairs, 51 films): mid 0.66, model 0.37, outcome 0.54. Trading on the model
(buy the side it favours by 3-15 points over ask + fee, at the price an hour after the reading; first signal per
market): −4.0% [−10, +2] at 3 points (682 trades, 92 films), −3.3% at 5, −2.3% at 10, +2.5% [−11, +15] at 15 (355
trades); no margin's range excludes zero.

**Answer:** yes, there is a free record (the Wayback Machine) good enough to measure this on ~100 films; and no, the
archived public number did not predict better than Kalshi's price at the same moment. Kalshi's traders watch the
score and also price its known downward drift; once 100+ reviews are in, the two agree to a quarter of a point.
What was not measured: sub-hour timing (whether Kalshi lags the first score by minutes when the embargo lifts):
captures are hours apart and the candles hourly; 1-minute candles exist for recent markets but captures at the
lift moment are rare. The 2024-25 films were not read from the archive (time: 2-7 s a page), only their Kalshi
prices were used.

## Findings

1. **No edge at the ask in Entertainment outside Rotten Tomatoes** (awards, charts, streaming rankings, YouTube,
   reality TV, Super Bowl, TIME): long shots lose 30-70% on both sides, favourites are about fair after the fee,
   pooled over 398 events at 1 day. Samples per single type are small (3-60 events per horizon). Resting-bid
   upper bounds are positive for favourites, as everywhere else; not a measured edge.
2. **Rotten Tomatoes, after reviews are out: Kalshi is efficient.** Its ladder median beats the live Tomatometer as
   a forecast of the final score (2.45 vs 3.82 points mean error) and its probabilities beat a drift model built on
   the archived score (Brier 0.136 vs 0.170). Trading on the public score did not make money (−4% to +3% by
   margin, no range excluding zero).
3. **Rotten Tomatoes, before reviews: the ladders are too optimistic.** Seven days before close the implied median is
   +3.7 points (2026, 95 films) and +3.8 points (2024-25, 107 films) above the final score; buying NO on strikes
   with a 45-80c YES mid returned +33% [+16, +51] over 163 films, +27% [+3, +52] on the 2024-25 films held out from
   the choice of the rule, positive in each close year, but driven by a minority of films that scored far below
   expectations (53% of films profitable, payoff about 2.6:1). Within 2026, it made money only where no score was
   public yet.
4. RT favourites 1 day before close (90-99c): 2 losing quotes in 182 over 128 films, +3% a trade; too few losses to
   separate from break-even (needs < ~4.2%).

## Caveats

- The pre-review fade was found by looking at the 2026 table (one of 2,681 cells; band and horizon chosen after
  looking). The 2024-25 films are a genuine holdout for the same rule, but the horizons overlap (6, 7, 8, 10 days
  share films and are not separate confirmations), and nearby bands were tried afterwards. Effective sample is the
  number of films (163), and the result rests on how many flops a year brings; a year of few critical flops would
  lose.
- Films are resampled as independent; films released the same weekend may share sentiment (not checked).
- Prices are hourly candle closes; fills at those prices and the book at the 7-day point in the past are not known
  (candles only). The fee is per contract, not rounded up per order.
- The 2024-25 RT markets are one series per film (tickers `KXRT<FILM>` / `RT<FILM>`); their ladders have fewer
  strikes, so the 7-day fade has about as many quotes (150) from more films (85) than 2026 (155 from 78).
- Wayback: of the 98 2026 films with a scored reading, 6 were dropped because no reading within 3 days of close
  confirmed the page against Kalshi's final score (3 more had no scored reading in the window, one page was never
  found); captures are irregular (some films have 1-3 readings), and readings are not evenly spread over films.
- The drift model is simple; a better one might close part of the Brier gap, but Kalshi's mid already absorbs the
  public score (where they disagree, outcomes side with Kalshi), so a reversal is unlikely.
- Not covered: box office (no Kalshi market of size), Spotify/Netflix/Billboard leading indicators (FlixPatrol,
  kworb, daily charts; not measured), and other types' resting-order fills.

## What trading it would need

The only lead is the pre-review fade on Rotten Tomatoes. To trade it: for each film with a Kalshi RT ladder, 7 days
before the scheduled close (the Monday 10:00 ET one week before the settling Monday, normally before the review
embargo lifts), check that no Tomatometer is shown yet (the split in 2a, small, says the mispricing is only there),
then buy NO on every strike whose YES mid is 45-80c, about
the same dollar amount per film, and hold to settlement. Kalshi alone (public market data plus an account; no
other feed); about 60 qualifying films a year, ~2 strikes each; books held a few thousand dollars within 2c on most mid
strikes today. Before any money: a forward paper test over the next ~30-40 films (two to three months of releases)
logging the 7-day quote, the embargo status and the result, because the payoff is lumpy and a few flops decide each
season. Knowing the embargo time (often announced by studios or visible as the page's first score) would sharpen the
entry; it was not tested.

## Files (all in `research/sweep/entertainment/`; run from the project folder)

| file | what |
|---|---|
| `mtypes.py` | market types by ticker prefix |
| `fetch_markets.py` → `markets.json` (33 MB) | settled markets of the chosen series |
| `fetch_candles.py rt \| rtold \| other \| other2` → `candles.json.gz`, `candles_other.json.gz` | hourly candles (phases share the sweep's Kalshi pace; run one at a time) |
| `std_table.py` → `std_table.txt`, `std_cells.json`; `scan_cells.py` | the standard table and the cell scan |
| `rt_horizons.py` → `rt_horizons.txt` | RT calibration by horizon, implied median, the fade, favourites, by year and band |
| `wb.py` | Wayback reads (CDX through `common.get`; pages paced through `common._pace`, ≥ 1 s), page parser |
| `rt_slugs.py [kxrt]` → `rt_films.json` | each film's RT page, checked against Kalshi's final score |
| `rt_captures.py [kxrt]` → `rt_captures.json`, `wb_cache/` | archived readings (parsed fields only, no pages kept) |
| `rt_compare.py` → `rt_compare.txt`, `rt_pairs.json` | public score vs Kalshi, drift, the 7-day fade by embargo status |
| `depth.py` → `depth.json` | today's books on open markets |
| `*.log` | run logs |
