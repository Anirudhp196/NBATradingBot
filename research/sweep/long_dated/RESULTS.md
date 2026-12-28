# Long-dated categories on Kalshi: favourite-longshot, near-certain yield, data releases

Sweep helper `long_dated`, 2026-12-25. Reads only (public endpoints through `research/sweep/common.py`); no orders,
no keys. Categories: Politics, Elections, Economics, World, Health, Science and Technology, Companies,
Transportation, Social.

**Verdict:** no edge outside elections. For elections I can't tell yet: the one positive result rests on a single
election (the 2026 midterms). Data-release markets are about fair a day and an hour before the release.

## Questions

- **(a) Favourite-longshot.** At 1 h, 1 d, 7 d and 30 d before close, are cheap outcomes overpriced and expensive
  ones underpriced? By how much after the fee?
- **(b) Near-certain yield.** If you buy the 90–99¢ side days or weeks before close and hold it to settlement, what
  do you earn per dollar and per year of capital? How often does it fail? Does it beat the fee and ~4 %/yr
  interest?
- **(c) Data releases** (Fed, CPI, jobs, GDP, AAA gas and others). Is Kalshi's price fair the day before and the
  hour before the release?

## Data

- **Series.** I took the busiest series in each category by lifetime volume (`research/sweep/series.json`):
  Elections 60, Politics 60, Economics 22, Science and Technology 17, Companies 9, Health 6, World 6, Social 5,
  Transportation 4. I added 30 data-release series (`collect_markets.py`).
- **Markets.** 192 of these series had settled markets: 37,692 in all, closing 2021-07-12 to 2026-12-25. Of
  these, 32,962 are binary, settled yes/no, and traded at least once. I dropped 4,721 that never traded.
- **Quoted sample: 7,599 markets.**
  - 4,934 recent markets (closed after the 2026-11-11 historical cutoff). This is every one of them, except that
    no series contributes more than 500 and no event more than 40, drawn as whole events at random.
  - 2,665 historical markets, sampled because each needs its own request:
    - whole events at random, 3 markets from each series;
    - a second pass of up to 12 a series in the long-dated categories;
    - 2–3 mid-ladder strikes from every historical release of KXCPI, KXPAYROLLS, KXGDP, KXU3, KXJOBLESSCLAIMS,
      KXCPIYOY and KXFED (the ladder is fixed before the release, so this does not look at the outcome);
    - 480 markets from the 2026 primaries (KXVOTEPRIMARY, KXPRIMARYMOV).
- **Request budget.** Ten helpers shared about 3 requests a second from this IP, with frequent 429 pauses. That
  is why the historical side is a sample.
- **Elections are effectively one cycle.** The 2024 general-election markets (e.g. `SENATETX-24-R`) closed at
  certification on 2025-01-03, two months after the vote. Their "before close" quotes come after the result,
  have no bid, and drop out. So 547 of the 607 usable election quotes at 1 d are from the 2026 midterms
  (closing Nov 2026). The rest are 2026 primaries, runoffs and a few December races.
- **Usable quotes by category at 1 d** (YES side; 1 h / 7 d / 30 d similar):

| Category | Usable quotes |
|---|---:|
| Economics | 1,012 |
| Elections | 607 |
| Politics | 539 |
| Science and Technology | 244 |
| Transportation | 23 |
| World | 20 |
| Companies | 17 |
| Health | 11 |
| Social | 7 |

  The last five are too small to test on their own; they appear only inside the pooled rows.

## Method

- **Quote.** The YES bid and ask of the last hourly candle ending at or before `close_time − h`.
  - For 3 d, 7 d and 30 d the candle is the last one at or before the 05:00 UTC daily boundary. Recent markets use
    daily candles, historical ones hourly; this rule quotes both alike.
  - Candles exist only when something changed, so a quote can be old. The cap is 48 h at 1 h and 1 d, 3 d at the
    3 d horizon, 7 d beyond.
- **Tables.** `K.legs` → `K.table` / `K.show`:
  - YES and NO bought at the ask, with the taker fee 0.07·mult·p(1−p) per contract. The exchange rounds the fee up
    per order, which matters on 1–2-contract orders at 99¢.
  - Resting bids at the bid, assuming every one fills (an upper bound).
  - Spread ≤ 6¢ and a bid of at least 1¢. Quotes kept: 26 % at 1 h, 40 % at 1 d, 49 % at 7 d, 60 % at 30 d. Most
    drops are markets at 0/1¢ or 99/100¢, which have nothing to buy on one side.
- **90 % ranges.** These resample whole events. For elections and data releases I also resample whole close days,
  because one CPI print or one election night moves every market at once. The halves split the sample by close
  time.
- **Calibration slope b.** A logistic fit of the outcome on logit(mid), with a 90 % range by event.
  - b > 1 means longshots are overpriced and favourites underpriced.
  - b = 1 means calibrated.
- **Timing classes,** per series (`analyze.timing_classes`):
  - **fixed** (63 series, 4,992 quoted markets): closes at a time set in advance. Data releases, daily approval,
    deadline markets.
  - **event** (113 series, 2,429): all markets of an event close together when it resolves. Elections close when
    called; who-will-be-named markets close when announced.
  - **trigger** (16 series, 178): YES markets close early when the event happens (by-date and threshold markets).

  Only "fixed", and elections within "event", give horizons you could trade on a schedule. In "trigger" series,
  "close − h" means h before the news for YES markets but h before the deadline for NO markets. That flatters
  cheap YES, so those rows are not tradable as measured; they are also small.
- **Near-certain yield (b).** Either side's ask is 90–99¢ (the bid must be ≥ 1¢, so 99¢ is the top), held to
  `settlement_ts`.
  - Per year = profit ÷ Σ(cost × years held).
  - "Over 4 %/yr" subtracts simple interest on the cost for the holding time.
  - Failure bounds are one-sided 90 % Wilson bounds over events and over close days.

## (a) Favourite-longshot

- **Longshots** = buy whichever side costs 2–20¢.
- **Favourites** = buy whichever side costs 80–99¢.
- Both are taker trades after the fee; 90 % ranges in brackets.

| h | class | quotes | events | slope b [90%] | longshots return | favourites return |
|---|---|---:|---:|---|---|---|
| 1 h | fixed | 1,245 | 531 | 1.02 [0.92, 1.13] | −17 % [−38, +4] | −1.7 % [−3.3, −0.2] |
| 1 d | fixed | 1,540 | 539 | 1.04 [0.95, 1.16] | −29 % [−48, −8] | −1.0 % [−2.6, +0.4] |
| 7 d | fixed | 835 | 318 | 1.11 [0.99, 1.32] | −29 % [−54, −0] | −0.2 % [−2.5, +2.0] |
| 30 d | fixed | 484 | 203 | 1.19 [1.01, 1.39] | −50 % [−73, −25] | +0.5 % [−2.3, +2.9] |
| 1 h | event | 618 | 300 | 1.56 [1.39, 2.10] | −88 % [−100, −76] | +1.0 % [+0.4, +1.5] |
| 1 d | event | 865 | 401 | 1.26 [1.14, 1.47] | −54 % [−74, −33] | +0.7 % [−0.3, +1.7] |
| 7 d | event | 991 | 444 | 1.20 [1.10, 1.34] | −58 % [−74, −41] | +0.8 % [−0.2, +1.8] |
| 30 d | event | 1,004 | 427 | 1.13 [1.03, 1.25] | −42 % [−61, −24] | −0.5 % [−2.0, +1.0] |
| 1 d | Elections | 606 | 307 | 2.01; by close day [1.24, 2.42] | −95 % (1 of 415 won) | +2.2 %; by close day [−0.3, +2.5] |
| 7 d | Elections | 693 | 333 | 1.44; by close day [0.92, 1.74] | −78 % | +1.7 %; by close day [−2.7, +2.4] |
| 30 d | Elections | 781 | 343 | 1.15 [1.00, 1.31] | −48 % | −0.1 % [−1.6, +1.5] |

By category, fixed-date series at 1 d:

| Category | slope b | longshots | favourites |
|---|---|---|---|
| Economics | 1.06 [0.97, 1.20] | −31 % [−54, −5] | −0.7 % [−2.9, +1.4] |
| Politics | 1.01 [0.70, 1.51] | −11 % | −3.0 % [−6.3, +0.1] |
| Science and Technology | 1.25 [1.08, 1.74] | −51 % [−89, −12] | +0.4 % |

Politics "event" series (who will be named, pardons, executive-order counts): b 0.97 at 1 d and 0.96 at 7 d, with
favourites −2 to −3 %.

What this says:

- **Cheap contracts are overpriced in every class and horizon.** The longshot side loses 17–95 % after the fee. On
  a 5–8¢ contract that is 1.5–4 points of mispricing.
- **The mirror trade earns about nothing.** Buying the favourite at its ask means paying the spread plus the fee,
  which absorbs that mispricing: −1.7 % to +1.0 % in every non-election row.
- **The pattern is strongest close to an election.** Slope 1.4–2.0 at 1–7 d, but the close-day ranges are wide,
  because most of it is one election night.
- **Fixed-date markets are close to calibrated at 1 h–7 d** (b 1.02–1.11). There is some longshot bias at 30 d
  (b 1.19).
- **Resting bids look better only under the every-bid-fills assumption.** For example, "fixed, 1 d, YES bid
  95–99¢" shows +2.4 % [+0.9, +3.3]. Earlier sweeps (tennis, weather) found that the fills you actually get are the
  losing ones; that was not measured here.

## (b) Near-certain yield (ask 90–99¢, held to settlement)

| h | set | n | events | days | failed vs price-implied | return [90% by event] | by close day | per year of capital | over 4 %/yr |
|---|---|---:|---:|---:|---|---|---|---|---|
| 1 d | all | 1,656 | 761 | 293 | 2.2 % vs 2.7 % | +0.3 % [−0.4, +1.0] | [−0.9, +1.1] | +94 % [−99, +289] | +0.3 % |
| 7 d | all | 1,186 | 608 | 257 | 2.2 % vs 2.9 % | +0.6 % [−0.3, +1.4] | [−1.1, +1.5] | +27 % [−13, +64] | +0.5 % [−0.4, +1.3] |
| 30 d | all | 987 | 482 | 184 | 2.4 % vs 3.1 % | +0.5 % [−0.4, +1.4] | [−1.9, +1.5] | +6.0 % [−4.7, +16.8] | +0.2 % [−0.7, +1.1] |
| 1 d | non-election | 1,125 | 485 | 283 | 3.1 % vs 3.0 % | −0.3 % [−1.3, +0.7] | [−1.3, +0.6] | — | −0.3 % |
| 7 d | non-election | 630 | 328 | 237 | 3.5 % vs 3.5 % | −0.3 % [−1.6, +1.1] | [−1.8, +1.1] | −12 % | −0.3 % |
| 30 d | non-election | 403 | 197 | 150 | 3.2 % vs 3.6 % | +0.2 % [−1.3, +1.5] | [−1.3, +1.6] | +2.0 % [−15, +18] | −0.2 % [−1.6, +1.2] |
| 1 d | elections closing Nov 2026 | 477 | 242 | 12 | 0 of 477 vs 1.9 % | +1.8 % [+1.6, +2.0] | [+0.9, +1.8] | — | +1.8 % |
| 7 d | elections closing Nov 2026 | 482 | 233 | 14 | 0.8 % vs 2.3 % | +1.4 % [+0.3, +2.2] | [−10.1, +2.1] | +65 % | +1.3 % |
| 30 d | elections closing Nov 2026 | 470 | 236 | 12 | 1.5 % vs 2.7 % | +1.0 % [−0.3, +2.2] | [−22.3, +2.1] | +12 % | +0.7 % |

How to read this:

- **Outside elections the yield is zero.** Failures happen as often as the price says (3.1–3.5 % against
  3.0–3.6 %), and the return after the fee is −0.3 % to +0.2 % at every horizon. Per year of capital that is about
  2 % at 30 d, under the 4 % bar.
- **The sub-bands do not change this.** Asks of 95–98¢ outside the Nov 2026 elections give +0.3 % to +1.5 % across
  horizons; every range spans zero.
- **The 98–99¢ band.** In fixed series at 7 d it had no failures in 133 events: +1.1 % per position in 7.5 days.
  But its break-even failure rate is 1.1 % and the 90 % upper bound on the failure rate is 1.2 %, so it is not
  shown to beat the fee.
- **One caution about interest.** Kalshi has advertised paying interest on balances. Whether that covers money
  tied up in positions was not checked. If it does, the hurdle is 0 rather than 4 %/yr.
- **The election rows are one night.** The 2026 midterm favourites at 95–98¢ won every time at 1–7 d: 85 to 152
  quotes at 3–4 close days, about +3 % per position. The tail risk is a correlated miss, which this sample cannot
  bound. With 0 failures on 12 close days, the 90 % upper failure rate by day is 12 %, against a break-even of
  1.8 %.
- **Other elections point the same way but are tiny.** The June, August and December 2026 races each give 12–25
  quotes at 3–9 close days at 1 d / 7 d, with no failures and +1.7 % to +3.5 %.

## (c) Data-release series

All of these close a minute before the release; AAA gas closes 23:59 ET the night before. The 90 % ranges resample
whole release days. Favourites = either side at 80–99¢, taker, after the fee.

| Family | h | release days | slope b [90%] | favourites return | note |
|---|---|---:|---|---|---|
| Fed decision / rate (KXFEDDECISION, KXFED) | 1 d | 24 | — (too few non-extreme quotes) | +3.7 % (55 quotes at avg 96¢, 0 failures) | 58 of 239 quotes kept: most are 99/100¢ with no bid, so nothing to buy |
| Fed decision / rate | 1 h | 24 | 2.32 [1.62, 2.77] | +3.1 % (46 quotes, 0 failures) | can't tell: 0 of 24 days, 90 % upper failure ~9 % vs break-even ~4 % |
| CPI / inflation (9 series) | 1 d | 66 | 1.19 [0.99, 1.51] | −0.3 % [−4.1, +3.1] | longshots −29 % [−69, +11] |
| CPI / inflation | 1 h | 67 | 1.12 [0.92, 1.42] | −1.2 % [−4.7, +2.3] | fair |
| Jobs (payrolls, U-3, claims) | 1 d | 116 | 0.83 [0.69, 1.05] | −4.7 % [−9.7, +0.3] | longshots +3 % [−48, +54] |
| Jobs | 1 h | 107 | 0.84 [0.68, 1.05] | −5.8 % [−10.9, −0.0], halves −5.7 / −5.8 | slight overconfidence; borderline (see below) |
| GDP | 1 d / 1 h | 22 / 19 | 0.93 / 1.39 | −10 % [−23, +0.4] / −3.7 % | too few days |
| AAA gas / diesel | 1 h | 60 | 1.20 [1.00, 1.61] | +0.5 % [−2.1, +2.6] | longshots −39 % [−80, +8] |
| Mortgage rates | 1 d / 1 h | 14 / 12 | 2.09 / 1.09 | +3.3 % / −0.9 % | too few days |
| TSA / MTA counts | 1 d | 30 | 1.10 [0.86, 2.16] | −1.9 % [−7.8, +3.7] | |
| Trump approval (RCP, daily) | 1 d | 41 | 1.50 [1.09, 2.41] | −1.5 % [−3.7, +0.7] | longshots −46 % [−75, −14] |
| Trump approval | 1 h | 54 | 0.99 [0.77, 1.42] | −2.4 % [−6.8, +1.2] | |

- **Kalshi's price is fair before CPI, gas and approval releases.** It also is before jobs releases within noise.
  Taking either side costs about the fee.
- **A false lead along the way.** With the first 32 CPI events (range by event), CPI favourites looked −11 %
  [−19, −3]. With 67 release days the effect was gone. With this many cells, single results like that are expected by chance.
- **Jobs markets lean overconfident** (slope 0.83, favourites −5 to −6 %, consistent in both halves). The range
  touches zero, and it is one of 2,382 cells, so it is a weak lead at best. It would mean buying the cheap side of
  payroll and unemployment strikes. Live payroll books (below) offer only hundreds of contracts at the favourite's
  ask.
- **Fed favourites the day before:** 0 failures in 24 meetings with usable quotes (2022-01 to 2026-12; 55 quotes,
  39 KXFEDDECISION and 16 KXFED). That is not enough to tell a
  structural "the Fed doesn't surprise" premium from luck. The pricing implies a ~4 % surprise rate; the data
  allow up to ~9 %.

## Unusual resolutions

Nine markets settled `scalar` (a fractional value) instead of yes or no. The reasons were not checked. They are
excluded from all tables.

- **KXKHAMENEIOUT-AKHA-26MAR01 / APR01 / JUL01 / SEP01** ("Will Ali Khamenei leave office before …"). All four
  closed 2026-03-01 and settled at 0.02, 0.29, 0.45 and 0.51.
- **KXCPICORE-25DEC-T0.0 / T0.1 / T0.2 / T0.3** ("CPI Core rise more than x % in December"). Closed 2025-12-29,
  settled at 0.75, 0.13, 0.08 and 0.04.
- **KXELECTIONMOVNJGOV-25-MSHE-B1.5** (NJ governor margin). Settled at 0.25.

No other result values appeared.

## Cells looked at

- 2,382 band cells: sides × bands × horizons × timing classes × categories × families. 157 met the bar (90 % range
  excludes zero, both halves the same sign, 30+ events).
- Most of the 157 are "buying longshots loses", which is the same finding repeated, not a trade.
- 22 positive taker cells met the bar. 17 of them are 95–99¢ cells: 12 with no failures and 5 with one. With no
  failures the bootstrap range collapses to a point (there is no variation to resample), so it means nothing.
  13 of the 17 are election or other "event" series, nearly all the 2026 midterms. The other four are CPI 1 d,
  gas 1 h, and fixed / Economics 30 d.
- The other 5 cells:
  - one zero-failure "event" cell at 90–95¢;
  - three nested "NO at 20–30¢" cells (jobs 1 d 36 quotes, Economics 56, all fixed 74), which are the jobs
    overconfidence again;
  - one Economics 1 h "NO at 70–80¢" cell.
- None survives the per-close-day check together with the size check.

## Order-book depth today (2026-12-25 19:28 ET, `depth.txt`)

| Market | At the best ask | Within 2¢ of it |
|---|---|---|
| Fed, Jan-2027 meeting, favourite "hike 25" | 93,784 contracts at 89¢ (~$83k) | — |
| Fed, Jan-2027, NO "hike >25" | 499,410 contracts at 99¢ | — |
| CPI Dec-2026 YoY, favourite sides | 4,000–167,000 at 82–99¢ | — |
| Payrolls Dec-2026, favourites | 358–1,096 at 88–94¢ (~$300–$1,000) | ~10,000–12,000 |
| U-3 | 100 at 99¢; 4,272 at 95¢ | — |
| AAA gas daily (Dec 26) | ~1,000 at 93–95¢ | — |
| Trump approval daily | 6–109 at 95–99¢ | — |
| House races 2028 (nearest election markets now open; the next vote is two years away) | 1–367 | up to ~2,000 |

Election-eve depth on a safe seat was not measured.

## Caveats

- **Elections are effectively one election.** The 2024 general-election markets closed at certification, two
  months after the vote, so they could not be quoted before the result. Primaries are mostly too thin to pass the
  spread filter.
- **Historical markets are a sample.** About 3 markets per series, plus targeted passes. Per-category results for
  Companies, Health, World, Social and Transportation are therefore not testable at this size.
- **Horizons are measured from the actual close.** For "trigger" series and news-timed "event" series that time is
  not known in advance, so those rows describe pricing, not a schedule one could trade.
- **Quotes are hourly candle closes, not the live book.** The size available at those times is unknown.
- **The fee is per contract and unrounded.** On small orders at 98–99¢, Kalshi's round-up to the cent can be
  larger than the whole edge.
- **Not measured:** maker fills and adverse selection, Kalshi's interest on positions, and why the scalar markets
  resolved as they did.

## What trading the one lead would need

The lead: buy election favourites at 95–98¢ in the 1–7 days before the vote.

1. Record it on paper over several more election nights. The ones within reach:
   - the 2027 off-year races (KY, LA and MS governors; NJ and VA legislatures);
   - the 2028 primaries;
   - specials.
2. Log election-eve depth at the ask on safe seats. Today's 2028 House books show only tens to hundreds of
   contracts.
3. Treat each election night as one bet. A single polling miss would hit many "safe" races together.

Fed-day favourites have deep books but need many more meetings before the ~4 % surprise rate the price implies can
be told apart from zero. The yield there sits mostly at 99¢, which is ~1 % a meeting. Neither is a strategy yet.

## Files and how to rerun

Run from the project folder with `/Library/Frameworks/Python.framework/Versions/3.11/bin/python3`. Every response
is cached in `research/sweep/cache`, so reruns are free.

1. `research/sweep/long_dated/collect_markets.py` lists the settled markets → `markets.json.gz`.
2. `fetch_quotes.py` gets the quotes at each horizon (recent markets batched, historical sampled) →
   `quotes.json.gz`.
3. Optional extra historical passes, added to `quotes.json.gz`:
   - `fetch_data.py`: more release days.
   - `fetch_more.py`: more long-dated markets. The primaries pass is
     `SERIES=KXVOTEPRIMARY,KXPRIMARYMOV SERIES_CAP=260 EV_CAP=6 BUDGET=480`.
4. `analyze.py` writes `results.txt` (every table, about 3,000 lines) and `summary.json`. It uses no network and
   takes about 40 s.
5. `depth.py SERIES ...` reads today's books → appended to `depth.txt`.
