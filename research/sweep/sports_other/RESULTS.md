# Kalshi sweep: sports outside the US game lines (helper `sports_other`)

Measured 2026-12-25 from Kalshi public data only (no keys, no orders). Scripts in this folder; outputs in `data/`.

## Question

Which Kalshi sports markets outside the US league game lines, NFL/NBA player props and tennis singles winners are
least efficient? Is there a favourite-longshot pattern? How do season-long futures (30 d / 7 d / 1 d before close)
compare with single-game markets (~1 h before the start)? Is anything profitable after the taker fee
(0.07·p·(1−p) a contract) at the size the books offer?

## Verdict: no edge

Nothing in scope makes money for a taker after the fee. The one robust pattern is a strong favourite-longshot bias:
cheap YES contracts lose 10–35% of the stake, favourites lose about nothing, and no price band is reliably positive.
The two cells that looked like edges both failed an out-of-sample check.

## Data and dates

- **Universe:** every Sports series in `series.json` with lifetime volume ≥ 3·10⁷, minus the out-of-scope ones
  (`scope.py`): 212 series. Every settled market that `/markets` still serves (closes 2026-11-01 to 2026-12-25):
  238,498 markets (`inventory.py`). Esports alone is 101,918 of them (eSoccer 75,636). NCAA women's basketball is
  56,180, NHL goal-scorer props 36,336 and soccer 15,424.
- **Historical** (`/historical`, one candle call per market, `fetch_hist.py`):
  - UFC "goes the distance", 2026-01-25 to 11-01: 517 markets.
  - 2026 World Cup games: 104 matches, 312 markets.
  - WNBA 2025–2026: every 3rd game, 216 games.
  - 20 futures series: Super Bowl 2025/26, NBA, NHL and MLB champions, March Madness 2025/26, the four 2025 golf
    majors, NFL and NBA MVP, Champions League, Ballon d'Or, NBA conference winners, NFC/AFC, World Cup winner. Thirty
    events in all.
- **Sampling:** a series with more than 6,000 markets keeps a fixed hash sample of events of about 6,000 markets
  (eSoccer is 1 event in 13). Totals, spreads, props, maps, set winners and correct-score markets were fetched at
  1 h only, at most about 1,500 markets per series. NCAA women's spreads were later widened to about 7,500 for the
  out-of-sample check.
- **Size of the result:** 52,607 quotes kept in 13,376 events from 153 series (all horizons). Another 38,128 quotes
  were dropped for spread > 6¢: esports matches 11,162, NCAA women's spreads 4,514, tennis doubles 4,431, table
  tennis 3,244.

## Method

- **Start times are measured, not assumed** (`milestones.py`, `start_check.py` → `data/start_check.txt`). Kalshi's
  `/milestones` (category Sports, 80,000+ paged) gives each game's `start_date` and the event tickers it covers.
  Findings by sport (offsets are from the real start):
  - **Soccer:** `expected_expiration_time` = start + 3.00 h for 1X2 markets and + 4 or 6 h for totals and spreads,
    at the 10th, 50th and 90th percentile alike. `close_time` ≈ start + 1.9–2.2 h (the final whistle).
    `occurrence_datetime` = expected expiration.
  - **Basketball** (NCAA women, Euroleague, CBA, KBL, B League, NBL, FIBA): expected expiration = start + 3.00 h;
    close ≈ start + 2.0–2.3 h. For WNBA 2025–26 (no milestones paged) the start is taken as expected expiration
    − 3 h; its close sits 0.59 h before expected expiration, which fits.
  - **Esports:** eSoccer, eBasketball and table tennis have milestones; the start time written in the ticker (US
    Eastern, e.g. `KXCS2GAME-26DEC251000…`) equals the milestone to the minute on 3,000 of 3,000 events each.
    CS2, Dota 2, Valorant, LoL and CoD have no milestones, so the ticker time is used. For those, expected
    expiration = ticker time + 4 h (match) and + 3 h (map).
  - **eSoccer:** listed about 2.6 h before kick-off; closes 0.21 h after it (a 12-minute game).
  - **Cricket:** expected expiration = start + 4 h (T20), + 8 h (ODI) and + 120 h (Test). Close ≈ + 3.3–3.8 h,
    + 8.4 h and + 80 h.
  - **UFC:** one milestone per fight; close ≈ start + 0.8 h. Expected expiration is unreliable (median + 5 h,
    10th percentile −20 h).
  - **Boxing:** close − start runs from −4.8 h to +16 h (10th to 90th percentile), so the milestone is probably the
    card's time, not the fight's.
  - **Golf:** the milestone is the tournament start (Thursday). The winner market closes ≈ start + 80 h and the
    round-1 leader ≈ + 8.5 h. Expected expiration varies from +13 h to +396 h and cannot be used.
  - **Motorsport:** expected expiration = start + 6 h; close + 4.9 h (NASCAR) and + 6.3 h (F1). The milestone may
    be a weekend session rather than the race, so treat it as uncertain.
  - **Tennis** set winners, doubles and totals: expected expiration − start ranges from −45 h to +6 h; close ≈ start
    + 1.3–2 h.
  - **2026 World Cup games:** milestones; start + 3.00 h, close + 2.05 h.
  - **Futures:** no milestones. The World Cup winner hangs off the final's milestone, so it was forced to futures.
- **Price:** YES bid and ask of the last hourly candle ending at or before the horizon (`K.quote_at`).
  - Single events: 1 h and 24 h before the start.
  - Futures: 30 d, 7 d and 1 d before the event's close (the close of its YES market).
  - A market must have been listed a full hour before the horizon and still be open at it.
  - Recent futures are used only once the event has a YES result, because eliminated teams settle early.
- **Scoring:** `K.legs` / `K.table` per sport × market type × horizon (`analyze.py`):
  - YES and NO bought at the ask after the taker fee (series fee multiplier).
  - The resting-bid upper bound, which assumes every bid fills; maker fee 0.0175·p·(1−p) where a series charges one.
  - Spread ≤ 6¢; 90% ranges from resampling whole events; first half against second half.
  - UFC is resampled by card (`ufc_distance.py`).
  - Bands start at 2¢, so 1¢ asks appear only in the "all prices" figures.
- **Screen for "interesting":** 90% range excludes zero, both halves agree, 30+ events, and enough size at the ask
  on similar live books (`depth.py`, 2026-12-25).

## Results

### 1. By sport and market type, YES bought at the ask 1 h before the start (after the fee)

Return [90% range] (events). Mutually exclusive events (soccer 1X2, two-way matches) mirror across the buckets:
buying every outcome of every event just pays the overround.

| sport | market type | events | quotes kept / dropped | YES < 30c | YES 30-70c | YES >= 70c |
|---|---|---|---|---|---|---|
| Basketball (NCAA women) | game winner | 1914 | 3770 / 660 | -24.0% [-34, -14] (1266) | -4.6% [-6, -3] (641) | -0.3% [-2, +2] (1179) |
| Basketball (NCAA women) | spread | 427 | 1944 / 4514 | -33.7% [-49, -18] (226) | -5.6% [-13, +2] (396) | +0.1% [-5, +5] (161) |
| Basketball (WNBA, 2025-26) | game winner | 215 | 430 / 2 | +10.8% [-23, +45] (97) | -5.3% [-8, -3] (118) | -5.3% [-13, +2] (110) |
| Basketball (other leagues) | game winner | 491 | 978 / 34 | +5.2% [-18, +29] (206) | -4.0% [-6, -2] (285) | -4.3% [-9, +1] (238) |
| Boxing | fight winner | 141 | 265 / 125 | -27.2% [-62, +12] (94) | -17.1% [-24, -12] (39) | +2.8% [-2, +8] (101) |
| Cricket | match winner | 679 | 1301 / 545 | -13.2% [-36, +9] (190) | -5.4% [-7, -3] (490) | +0.5% [-4, +5] (219) |
| Esports | match winner | 2736 | 5224 / 10134 | -18.5% [-27, -9] (939) | -5.9% [-7, -5] (1762) | -0.3% [-3, +2] (1059) |
| Esports | map winner | 642 | 1170 / 2229 | -18.9% [-46, +11] (97) | -6.1% [-8, -4] (518) | -4.5% [-11, +2] (167) |
| Hockey (NHL) | goal-scorer props | 62 | 2050 / 639 | -22.3% [-32, -12] (62) | -29.9% [-52, -5] (22) | - |
| MMA (UFC) | method / round / distance | 664 | 1426 / 107 | -10.4% [-21, -0] (286) | -1.4% [-9, +7] (450) | +4.9% [-11, +21] (33) |
| MMA (UFC) | fight winner | 64 | 128 / 0 | +43.6% [-22, +118] (20) | -4.0% [-7, -1] (44) | -16.4% [-39, +3] (23) |
| Soccer | 1X2 (incl. World Cup) | 2121 | 6362 / 4 | -7.8% [-12, -3] (1988) | -4.9% [-7, -2] (1735) | -1.0% [-5, +3] (385) |
| Soccer | total goals | 823 | 4933 / 13 | -19.2% [-29, -10] (816) | -7.1% [-12, -2] (823) | -2.3% [-4, -0] (823) |
| Soccer | spread | 270 | 1045 / 43 | -19.4% [-34, -5] (265) | -4.3% [-21, +14] (122) | - |
| Soccer | correct score | 29 | 494 / 427 | -15.5% [-25, -8] (29) | - | - |
| Tennis | doubles winner | 913 | 1455 / 4196 | -35.7% [-51, -19] (373) | -4.2% [-7, -1] (465) | +1.8% [-2, +5] (354) |
| Tennis | set winner | 585 | 1152 / 610 | -11.3% [-35, +14] (131) | -5.9% [-7, -5] (450) | -0.6% [-7, +6] (182) |
| Tennis | exact score / total / spread | 98 / 87 / 88 | 870 / 50 | -15 to -7% | -15 to +3% | -8% |

Multi-runner markets have few events, so they are shown pooled over all prices:

| market | events | quotes kept / dropped | YES at the ask | NO at the ask |
|---|---|---|---|---|
| Golf winner | 13 | 1221 / 201 | -13.1% | -0.1% |
| Golf top 5/10/20 | 12 | 1123 / 84 | -20.2% [-24, -16] | -0.8% |
| Golf round leader | 11 | 969 / 494 | -27.8% | -0.5% |
| F1 / NASCAR race winner | 9 | 263 / 172 | -14.9% [-18, -12] | -0.8% |

Full band tables for every cell and horizon are in `data/tables.txt` and the summary in `data/out_analyze.txt`.
At 24 h the picture is the same (`data/out_summary_24h.md`), with wider spreads and more dropped quotes.

### 2. Favourite-longshot pattern, pooled over every single-event market in scope (YES taker, 1 h; `pooled.py`)

| YES ask | quotes | events | won | return after fee [90%] | 1st / 2nd half |
|---|---|---|---|---|---|
| 2–10¢ | 5,479 | 2,243 | 3.6% at 5.1¢ | **−33.8%** [−40.8, −26.7] | −35.6 / −31.9 |
| 10–20¢ | 4,590 | 3,365 | 12.1% at 14.4¢ | **−20.8%** [−25.8, −15.7] | −21.6 / −20.0 |
| 20–30¢ | 5,277 | 4,196 | 23.6% at 24.7¢ | −9.3% [−12.9, −5.9] | −13.6 / −5.0 |
| 30–45¢ | 6,210 | 5,214 | 36.0% | −6.4% [−8.9, −4.0] | −8.1 / −4.7 |
| 45–55¢ | 3,916 | 3,148 | 48.8% | −4.6% [−6.7, −2.6] | −2.4 / −6.8 |
| 55–70¢ | 4,902 | 4,837 | 59.6% | −5.5% [−7.3, −3.8] | −6.1 / −4.8 |
| 70–80¢ | 2,329 | 2,315 | 73.7% | −2.4% [−4.5, −0.5] | −3.0 / −1.9 |
| 80–90¢ | 1,904 | 1,884 | 84.9% | −0.5% [−2.0, +1.1] | +0.4 / −1.3 |
| 90–95¢ | 1,025 | 1,019 | 91.6% | −1.2% [−2.7, +0.2] | −3.0 / +0.7 |
| 95–99¢ | 932 | 924 | 96.7% | +0.1% [−1.0, +1.1] | +0.8 / −0.6 |

Favourites in game and match winners (YES ≥ 80¢):

- **1 h:** +0.5% [−0.6, +1.6] on 2,317 events.
- **24 h:** −0.1% [−1.6, +1.2] on 1,262 events.
- **Per sport at 1 h** (none excludes zero):
  - cricket +4.7% [−0.1, +9.5] (115)
  - esports +2.0% [−0.6, +4.5] (502)
  - boxing +2.0% (85)
  - soccer −0.4% (183)
  - NCAA women −0.3% (1,004)
  - tennis doubles +0.3% (238)
  - WNBA −8.4% (55)

The longshot loss is paid through the ask, the spread and the 1¢ tick, so fading longshots does not collect it. NO
bought at 1 − bid on golf, racing and NHL-prop longshots returns −0.1% to −2%.

### 3. How much a whole event costs: median sum of YES asks (1 h; `overround.py`)

| sum of asks | markets |
|---|---|
| 1.01 | NCAA women, WNBA, other basketball, UFC winners |
| 1.02 | soccer 1X2 (3 outcomes), boxing |
| 1.03 | cricket |
| 1.09 | esports matches |
| 1.10 | tennis doubles |
| 1.59 | table tennis (spreads so wide that 3,244 of 3,253 quotes failed the 6¢ filter) |

At 24 h the sums rise: cricket 1.28, esports 1.08, other basketball 1.09.

### 4. Futures against single games (`futures.py`, 30 events in 20 series, YES / NO bought at the ask)

| horizon | quotes kept (dropped) | events | YES, all prices | NO, all prices | YES 1–5¢ |
|---|---|---|---|---|---|
| 30 d before close | 221 (245) | 30 | −7.2% [−10.3, −4.1] | −1.5% [−2.1, −0.9] | 0 of 74 won |
| 7 d | 139 (657) | 28 | −6.4% [−12.3, −1.9] | −1.3% [−2.9, +0.1] | 0 of 65 won |
| 1 d | 113 (744) | 29 | −1.2% [−4.6, +1.8] | −4.7% [−6.7, −2.0] | 0 of 19 won |
| single games, 1 h (section 2) | 38,018 | 13,202 | −34% to +0.1% by band | | |

Futures have the same bias as single games, but the longshots are thinner and wider: most quotes fail the 6¢ filter
nearer the close. Too few events to say more; no band is significant.

### 5. Screen, and the leads that failed out of sample

- **How many cells:** 1,872 cells (sport × type × horizon × side × band); 716 have 30+ events. Of the 362 taker
  cells with 30+ events:
  - 7 pass the screen. 4 of those had no losses, so their bootstrap range is meaningless; chance alone would give
    about 9.
  - 82 are significantly negative, nearly all longshots.
- **Maker cells:** 50 of 354 look positive, but they assume every resting bid fills.
- **UFC "fight goes the distance" YES** (`ufc_distance.py`, resampled by card):
  - Nov–Dec 2026: 38 of 63 fights went the distance where the mids implied 25.2 (5 cards); YES +43% [+28, +57].
  - Jan–Oct 2026, out of sample: 187 of 472 against 187.0 implied (47 cards); YES −5.8% [−16.6, +4.8].
  - Monthly results swing from +55% to −36%. **Failed.**
- **NCAA women's spread, NO at 70–80¢** (`ncaawb_spread.py`):
  - First sample: +18.8% [+8.9, +28.0], 40 quotes in 35 games.
  - The 129 games added later: −1.1% [−9.2, +6.7]. **Failed.**
- Other cells that looked good but are not significant:
  - 2026 World Cup draws: +14.2% [−13.6, +43.1], 104 matches.
  - Non-US basketball underdogs at 20–45¢: +5.6% [−6, +19].
  - Australian NBL underdogs: +41% on 37 games, one league of six, an obvious multiple-testing candidate.

### 6. Size available (`depth.py`, 2026-12-25, up to 6 soonest live markets a series, median)

| series | spread | contracts at the best YES ask | $ within 2¢ of the ask |
|---|---|---|---|
| EPL 1X2 | 1¢ | 93,025 | $156,707 |
| EPL total goals | 1¢ | 13,454 | $37,226 |
| La Liga / Serie A 1X2 | 1–1.5¢ | 2,200–2,500 | $2,700–3,300 |
| eSoccer | 2¢ | 401 | $707 |
| CS2 match | 1.5¢ | 184 | $420 |
| Dota 2 match | 1.5¢ | 36 | $552 |
| T20 cricket | 2.5¢ | 63 | $394 |
| NCAA women game | 2¢ | 54 | $167 (2 books) |
| PGA golfer outright | 0.2¢ | 2,476 | $589 YES / $71,528 NO |

UFC, boxing, NHL props, LoL and Euroleague had no live two-sided books on 25 December. In the hourly candle at the
UFC "distance" 1 h quote, the median was 492 contracts traded.

## Findings

1. **No taker edge anywhere in scope.** Every sport and market type loses at the ask once the fee is paid.
2. **The favourite-longshot bias is strong and in every sport.** YES at 2–10¢ loses a third of the stake, at
   10–20¢ a fifth; at 80–99¢ results sit at break-even (−0.5%, −1.2%, +0.1% by band).
3. **Favourites are not a strategy.** At about break-even they offer nothing after the fee; the 24 h quotes are no
   better than the 1 h ones.
4. **Least efficient means "most expensive for a taker", not "beatable".** In order:
   - NHL goal-scorer props: YES −23.5% on all prices.
   - Golf round leader −28% and top-N −20%.
   - Soccer correct score −15.5% and soccer totals / spreads at < 30¢ about −19%.
   - Longshots in tennis doubles (−36%), NCAA women's games (−24%) and esports (−19%).
   - Esports, tennis doubles and table tennis also carry the widest spreads (sum of asks 1.09–1.59).
5. **The most efficient markets** are soccer 1X2 in the big leagues, basketball, MMA winners and EPL totals:
   1–2¢ spreads, sums of 1.01–1.02, and deep EPL books.
6. **Futures add nothing.** They behave like single games with thinner books: −7% for YES at 30 d, longshots ≤ 5¢
   0 for 158 across horizons, NO about −1.5%. Thirty events.

## Caveats

- The recent window is 53 days in November and December. WNBA, the World Cup and futures come from history, which
  is sampled.
- Spread ≤ 6¢ drops 42% of quotes, mostly in the thinnest markets (two thirds of esports match quotes). Any mispricing in those
  books is untested, but it would also be hard to trade.
- Hourly candles give the last bid and ask of the hour, not an executable price for size. The per-contract fee is not
  rounded up per order, so small orders cost more than shown.
- Outcomes inside one event are dependent and are resampled together. Soccer days are not clustered (UFC cards
  are). Cells with no losses have zero-width bootstrap ranges; `pooled.py` adds Wilson ranges.
- Start times for boxing, motorsport and tennis tournament winners are uncertain (see Method). Golf "1 h" means
  before Thursday's first round.
- Maker figures are upper bounds that ignore adverse selection. Tennis and weather showed it removes the gain.
- Hash samples of the large series: eSoccer, NCAA women's totals and spreads, NHL props, tennis set winners.

## What trading would need

- **Taker strategies:** none to recommend.
- **The single remaining lead is untested market-making** in the wide two-sided books: esports matches (sum of
  asks 1.09, no maker fee on `KXCS2GAME` / `KXDOTA2GAME` / `KXVALORANTGAME`, fee type `quadratic`), tennis doubles
  and cricket.
  - On these the resting-bid upper bound is +2% to +6%, if every bid filled.
  - Testing it needs a fill simulation from trade prints (`/markets/trades`), counting only bids a later trade
    printed at or through, as the tennis study did. Then demo-size orders.
  - Depth is a few hundred dollars per market.

## Files and how to rerun (from the project folder, Python 3.11 with certifi)

1. `scope.py`: which series are in scope.
2. `inventory.py 3e7`: recent settled markets → `data/inventory.json`.
3. `milestones.py 2026-10-25 2026-12-26`, plus the World Cup and UFC date ranges in `run_rest.sh`: start times →
   `data/milestones.json`.
4. `fetch_quotes.py 100000 $(cat data/group1.txt)`, then group 2 with `--cap 1500 --hz 1h` → `data/quotes.json`.
5. `fetch_hist.py SERIES ...` (`--every N`) → `data/inventory_hist.json`, `data/quotes_hist.json`.
6. Analysis:
   - `analyze.py` → `data/tables.txt`, `data/cells.json`, `data/out_analyze.txt`.
   - `analyze.py --grid`, `pooled.py`, `pooled.py --soccer`.
   - `overround.py`, `futures.py`, `ufc_distance.py`, `ncaawb_spread.py`, `summary_md.py 1h|24h`.
   - `start_check.py` → `data/start_check.txt`.
7. `depth.py N SERIES ...`: live order books (never cached).

Helper modules: `classify.py` (sport and market-type labels, anchors from milestones, ticker times or a fixed
offset), `common.py` (shared, in `research/sweep/`). Every request went through `common.py`'s shared pacing. Raw
candles were not cached; the compact quotes are. The `data/` folder is about 155 MB, mostly `inventory.json`.
