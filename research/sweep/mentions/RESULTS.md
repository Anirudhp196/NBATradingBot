# Kalshi Mentions markets ("Will X say Y"): is NO underpriced?

Research helper `mentions`, 2026-12-25. Reads only: no orders, no keys, public endpoints only (all Kalshi requests
through `research/sweep/common.py`).

## Verdict in short

- **YES is overpriced, across almost every mention category.** An hour before the scheduled start, words settled YES
  3.7 points less often than the mid implied (all groups, 2,174 quotes, 506 events). YES bought at the ask lost
  12.1% [90%: −15.7, −8.8]. YES long shots (2–20¢) lost 42% [−57, −25]. 88 of 273 YES-taker cells were significantly
  negative and none positive. This supports the owner's premise.
- **NO at the ask is only about break-even overall**: +2.5% [−0.6, +5.9] at S−1h. The mispricing is roughly the size
  of the spread plus the fee. Earnings calls go the other way (NO long shots −6%).
- **The one lead: NO in Trump live-event markets** (KXTRUMPMENTION and its siblings; 127 events). NO taken at the
  ask returned +6.9% [+1.1, +13.3] at S−1h; NO on YES long shots (NO 80–99¢) +7.0% [+4.3, +9.9] (53 events; both
  halves positive; same at S−5min, +5.5% [+1.7, +8.8]). Resting NO bids at the best NO bid returned +10.4%
  [+4.1, +17.0] counting only bids that a later trade or quote went strictly through (94% of them). Press briefings
  look similar but rest on only ~40 events. This is a lead, not a proven edge: 20 of 276 NO-taker cells passed the
  criteria, and a few of them could be chance.
- **Base rates do not beat Kalshi's price.** Brier: Kalshi mid 0.161, the word's earlier Kalshi hit rate 0.208,
  Trump's DCPD transcripts 0.264. A blend fitted on the first half of the sample barely changed the second-half
  score. One exception: on YES favourites (NO at 2–45¢) whose earlier hit rate was 10+ points below the bid, NO
  returned +26% [+7, +46] (163 events) against +2% for the rest. That result is noisy by group.
- **Size is small.** A typical Trump-event market trades ~500–1,000 contracts in the hour before the start.
  Today's open books (a holiday, only press-briefing and earnings markets open) held $40–$120 within 3¢ of the ask.
  The insider and manipulation risk is real: speakers can see the markets.

## Question

Mention markets ask whether a speaker will say a listed word during a stated event (a Trump speech, a press briefing,
a TV broadcast, an earnings call, a sports broadcast). The idea tested: casual traders overbuy YES on fun words, so NO
is underpriced. Three parts:

1. The standard price-band tables (YES and NO bought at the ask after the taker fee, and resting bids) at fixed times
   before and during each event, by speaker / event type.
2. Base rates: does the share of a speaker's earlier events in which a word appeared predict the result better than
   Kalshi's price? Measured two ways: from Kalshi's own past results (every speaker) and from free official
   transcripts (Trump only, govinfo's Daily Compilation of Presidential Documents).
3. Whether there is enough size to trade, and the insider risk.

## Data

| Item | Source | Size |
|---|---|---|
| Settled markets | `/markets` + `/historical/markets`, the 60 busiest Mentions series (89% of the category's lifetime volume) plus every earnings-call mention series with 200k+ lifetime contracts (89 series) | 62,110 binary markets, 3,358 events, 2025-01 to 2026-12-09 (`pull_markets.py`) |
| Scheduled start / end of each event | `/milestones?category=Mentions` (`start_date`, `end_date`) | 4,148 milestones; 3,147 of the 3,358 events matched (`pull_milestones.py`) |
| Prices | 1-minute candles, 25 h before to 5 h after the scheduled start (hourly over the whole life for week/month-long Trump windows) | see the sample line under Results (`pull_candles.py`) |
| Trump transcripts | govinfo DCPD 2025 + 2026 (sitemap, static HTML, no key) | 1,885 documents; 496 spoken ones with 1,500+ words of Trump's own speech, 2025-01-20 to 2026-10-26 (`pull_dcpd.py`) |
| Order books today | `/markets?status=open` and `/markets/{ticker}/orderbook` | 50 open markets, 10 series, 2026-12-25 18:19 ET (`depth.py`) |

Groups (`groups.py`): trump_live (KXTRUMPMENTION, KXTRUMPMENTIONB, KXPRESMENTION, KXDJTJOINTSESSION), trump_window
(KXTRUMPSAY weekly, KXTRUMPSAYMONTH, KXTRUMPSAYNICKNAME), politicians (Vance, Mamdani, Sanders, Hochul, Newsom,
Hegseth, Rubio, Melania, Starmer, Netanyahu, governors, Congress, hearings, generic person/politics series), briefings
(press secretary, Leavitt on Sunday Morning Futures, Fed), tv_news (Fox News, World News Tonight, The Last Word,
Maddow, Psaki, Face the Nation, Meet the Press, 60 Minutes), sports (NBA, NFL, MLB, NCAA, World Cup, fights, SNF,
TNF, athletes, Winter Olympics broadcasts), entertainment (Love Island, Survivor, SNL, late night, MrBeast, Swift,
King, Candace Owens), earnings (KXEARNINGSMENTION*). "Event does not qualify" markets are left out.

## Method

- **Timing.** Mention markets close early when the word is said, but often all of an event's markets are closed
  together at the end, and NO markets can close hours later, so close times do not mark the event. The scheduled
  start S comes from Kalshi's milestones. Horizons: S−6h, S−1h, S−5min (pre-event) and S+10min, S+30min, S+60min (in
  the event, markets still open). Speakers often start late (see Timing below), so "S+10min" is often still before the
  first word. Week/month windows are timed from the deadline D (latest close in the event): D−72h, D−24h.
- **Quote.** YES bid and ask at the end of the last 1-minute candle ending at or before the time, only while the
  market is open (a market whose word was said and closed early drops out of later horizons; one said but still open
  sits at 95–99¢). Spread ≤ 6¢ (dropped quotes counted); in-event also with ≤ 10¢.
- **Scoring.** `common.legs` / `common.table`: YES and NO bought at the ask with the taker fee 0.07·p·(1−p) (every
  series here has multiplier 1), and resting bids at the current best bid. 90% ranges resample whole events; first
  half vs second half split by event start time.
- **Resting-bid fills** (`analyze.fills`). A resting YES bid at b counts as filled if a later 1-minute candle in the
  window (to S+5h) printed a trade at or below b or showed the YES ask at or below b; a NO bid at 1 − a if a later
  trade printed at or above a or the YES bid reached a. "Through" = strictly past the price (closer to a real fill
  given queue position). Trade prints inside a minute other than the last are not seen.
- **Sample.** Every market of events that settled after Kalshi's historical cutoff (~2026-11-01; batch candles), plus
  for older events, which cost one request per market, a random set of events per group (deterministic hash order)
  with 3 random markets each (4 for the first 61 events fetched).
- **Interesting cell** (per the brief): 90% range excludes zero, 30+ events, both halves on the same side, and it
  survives the fee at the size available. Every horizon × group × side × band cell with 10+ events was scanned and
  counted.
- **Base rates** (`baserate.py`). (1) Kalshi history: share of the same speaker's earlier events (same series; the
  four Trump live series pooled) that listed the same word and settled YES; needs 3+ earlier listings. (2) Transcripts
  (Trump live only): share of Trump's DCPD spoken documents of 1,500+ words in the 60 days before the event that
  contain the word under Kalshi's rule (word, plural or possessive; "A / B" = either), and a variant using only
  documents of the same kind of event (rally, press, address, roundtable, remarks) in the 120 days before. Compared on
  the same markets with Kalshi's mid: Brier score, a logistic blend fitted on the first half of events (by time) and
  scored on the second, and rules buying NO (YES) at the ask when the base rate is 10+ points below the bid (above
  the ask).

## Results

Files: `tables.txt` (every table; `analyze.py`), `lead.txt` (`lead.py`), `baserate.txt` (`baserate.py`),
`baserate_band.txt` (`baserate_band.py`), `timing.txt` (`timing.py`), `depth.txt` / `depth.json` (`depth.py`).

**Sample priced:** 3,242 markets in 611 events, scheduled starts 2025-05-09 to 2026-12-18. These are 1,631 markets
from 93 events after the historical cutoff (all their markets) and 1,611 markets from 518 older events (3–4 random
markets each). Six historical markets returned HTTP 400 and were skipped. By group (events): trump_live 148,
sports 98, politicians 84, earnings 105, tv_news 70, briefings 41, entertainment 40, trump_window 25.

Spread filter: 27% of quotes were dropped at S−1h, 33% at S−5min, 67% at S+10min and 76–84% later in the event. Books
widen once an event starts.

### 1. Calibration: YES rate minus mean mid, points (S−1h, spread ≤ 6¢; 90% range resampling events)

| Group | mid < 20¢ | 20–45¢ | 55–80¢ | 80¢+ | all |
|---|---|---|---|---|---|
| ALL (2,174 quotes, 506 ev) | −2.7 [−4.8, −0.4] | −3.5 [−7.0, −0.1] | −8.4 [−12.5, −4.5] | −1.0 [−3.2, +1.5] | −3.7 |
| trump_live | −7.5 [−10.2, −4.5] | −4.6 | −10.2 [−18.1, −2.4] | +0.2 | −6.0 |
| briefings | −8.9 | −4.8 | −4.5 | −8.8 | −6.7 [−12.1, −2.6] |
| entertainment | −12.9 | −12.8 | – | – | −8.0 [−15.0, −0.4] |
| sports | −7.6 | −6.5 | −5.2 | −7.0 | −4.1 [−8.6, +0.5] |
| tv_news | −3.6 | −2.1 | −6.1 | +1.0 | −4.0 [−8.4, +0.7] |
| earnings | +3.2 | −6.8 | −8.3 | +0.1 | −2.1 |
| politicians | −1.4 | +9.4 | −13.3 | −1.2 | −0.3 |

YES is overpriced almost everywhere. The largest gaps are on words priced 55–80¢ (the "probably" words) and, in
Trump events, on long shots.

### 2. Returns after the taker fee, S−1h (spread ≤ 6¢; n quotes / events; 90% range by event)

| Group | YES taker, all | NO taker, all | NO taker 80–99¢ (YES long shots) | YES taker 2–20¢ | NO resting bid, filled through |
|---|---|---|---|---|---|
| ALL | −12.1% [−15.7, −8.8] 2144/503 | +2.5% [−0.6, +5.9] 2160/506 | +0.8% [−1.7, +3.1] 538/239 | −41.9% [−56.9, −25.1] | +4.9% [+1.7, +8.5] 1984/498 |
| trump_live | −16.6% [−23.4, −10.4] /127 | **+6.9% [+1.1, +13.3]** 476/127 | **+7.0% [+4.3, +9.9]** 118/53 | −76.6% [−92.8, −57.4] | **+10.4% [+4.1, +17.0]** 451/125 |
| briefings | −18.6% [−30.9, −9.3] /38 | +8.5% [+0.8, +17.3] 130/38 | +6.5% [+0.3, +10.6] 33/20 | −100% (28 quotes) | +7.3% [−0.1, +15.2] 117/38 |
| tv_news | −12.9% [−21.8, −3.6] /57 | +2.8% [−5.7, +10.7] /59 | −0.0% [−7.0, +5.5] /32 | −47.3% | +7.4% [−0.2, +15.3] 294/56 |
| sports | −11.1% [−18.5, −3.0] /86 | +3.9% [−5.8, +13.2] /87 | +8.4% [+1.3, +13.1] 32/27 | −68.2% | +6.5% [−4.6, +16.7] 224/86 |
| entertainment | −24.2% [−44.4, −6.1] /31 | +9.5% [−3.3, +21.9] /31 | +13.6% [+11.4, +15.9] 23/18 | −100% (17 quotes) | +12.8% [+0.9, +25.3] 64/30 |
| politicians | −5.8% [−21.6, +9.7] /59 | −3.9% [−17.5, +11.1] /59 | −0.8% [−6.7, +4.8] /24 | −44.1% | −4.1% [−16.1, +9.7] 237/58 |
| earnings | −9.0% [−14.4, −3.7] /105 | −1.1% [−6.7, +4.7] /105 | **−6.2% [−11.8, −1.2]** 181/65 | +5.3% [−29.6, +45.0] | +1.0% [−5.4, +7.2] 597/105 |

Resting-bid column: `tables.txt`, RESTING BIDS. The other horizons are in `tables.txt` (SUMMARY). The pattern holds at S−6h and S−5min (Trump live NO taker +4.2% [−3.2, +12.4] at S−6h, +5.4% [+0.2, +10.7]
at S−5min). Week/month-long Trump windows: YES taker −31% / −43% at D−72h / D−24h (mostly long shots; 23 / 20
events), NO taker +1.4% / +2.9%, ranges spanning zero.

All groups at S−1h, by band (`tables.txt`): NO taker returned +17.2% [+4.7, +30.2] at NO 30–45¢ (208 events, both
halves positive). That is the band where YES at 55–70¢ is most overpriced. Every other NO band's range spans zero.
The YES taker lost in 8 of 10 bands with ranges excluding zero.

**In the event** (markets still open; most quotes dropped for spread): YES taker −14% to −17%. NO taker +1% to +4%,
ranges spanning zero for all groups pooled. Trump live NO 80–99¢: +5.3% [+1.8, +8.4] at S+10min (59 events) and
+4.1% [+1.3, +7.1] at S+60min (39 events). Briefings NO taker +12.1% [+3.8, +21.0] at S+10min (40 events).

### 3. Resting bids, counting only the ones that would have filled

Nearly all resting bids get crossed at some point, because prices swing a lot before and during an event. At S−1h,
94% of NO bids in Trump events and 90% in briefings were filled through. So, unlike tennis and weather, counting only
filled bids takes a few points off but does not erase the return.

| S−1h | all bids (upper bound) | filled at or through | filled through | not filled (would have) |
|---|---|---|---|---|
| ALL, NO bid | +10.4% [+6.9, +14.3] | +7.5% [+4.1, +11.1] | +4.9% [+1.7, +8.5] (498 ev) | +71% (87 quotes) |
| ALL, YES bid | −4.9% | −10.1% | −14.1% [−18.3, −10.3] | +49% (140) |
| trump_live, NO bid | +14.1% [+7.8, +21.0] | +11.8% | +10.4% [+4.1, +17.0] (125 ev) | +95% (13) |
| briefings, NO bid | +14.9% | +13.1% | +7.3% [−0.1, +15.2] (38 ev) | +90% (3) |
| earnings, NO bid | +7.9% | +3.3% | +1.0% [−5.4, +7.2] (105 ev) | +74% (35) |

Resting YES bids lose everywhere (the same YES overpricing, plus adverse selection).

### 4. How many cells, and which pass

Every horizon × group × side × band cell with 10+ events was scanned: 1,098 cells. A cell passed if its 90% range
excluded zero, it had 30+ events and both halves agreed. YES taker: 88 of 273 passed, all negative. NO taker: 26 of
276 passed (20 positive, 6 negative). Resting NO bids: 70 of 273 passed, all positive, but these assume every bid
fills. Resting YES bids: 31 of 276 passed (28 negative). With ~276 correlated NO-taker cells, some 10–15 could pass by
chance. So only NO patterns that repeat across horizons are worth anything. Those are Trump live NO (S−1h, S−5min, and
long shots in the event too), briefings NO (S−6h to S+30min, ~40 events) and the NO 30–45¢ band. Earnings long-shot
NO is negative at S−1h and S−5min.

### 5. The lead: Trump live events, NO (`lead.txt`)

`lead.py` counts every NO price (up to 99¢) and uses its own resampling seed, so its numbers differ slightly from
section 2.

| S−1h, NO | taker | resting bid, filled through |
|---|---|---|
| all | +6.8% [+0.4, +13.5], 480 q / 127 ev, halves +10.3 / +3.6 | +10.4% [+4.6, +17.7], halves +13.8 / +7.3 |
| NO 80–99¢ | +7.0% [+4.3, +9.8], 118 / 53, halves +10.2 / +4.0 | +9.6% [+6.0, +12.9], 102 / 47 |
| NO 45–80¢ | +2.5% [−8.2, +12.1] | +7.4% [−4.1, +17.0] |
| NO 2–45¢ | +14.8% [−5.2, +36.9] | +17.4% [−4.7, +40.5] |
| KXTRUMPMENTION | +7.7% [+1.0, +16.0], 85 ev | +11.8% [+4.5, +20.8] |
| KXTRUMPMENTIONB | +3.3% [−6.4, +14.7], 38 ev | +6.1% [−5.0, +18.7] |
| rallies (22 ev) | +9.3% [+2.9, +26.0], halves +22.7 / −0.7 | +11.7% |
| speeches / addresses (26 ev) | −2.6% [−16.2, +6.2] | +1.0% |
| by quarter, 2025-Q4 … 2026-Q4 | +12.3, +11.1, +10.5, −1.0, +5.8% (20–28 ev each, every range spans zero) | +17.7, +12.2, +12.9, +1.9, +10.4% |

Capacity: per market, contracts traded in the hour before the horizon had a median of 518. Contracts traded at YES
prices at or above the ask after the bid was placed had a median of 2,716 (p25 895). That is a ceiling on what such
NO bids could have bought. At S−5min the results are the same: taker +5.3% [+0.3, +11.1], resting +9.0% [+3.7, +14.8].

Briefings (press secretary, Fed, Leavitt): NO taker +8.5% [+0.3, +17.7] at S−1h and +9.3% [+1.8, +18.5] at S−5min,
40 events. It is concentrated in KXSECPRESSMENTION (+15% [+2, +29], 26 events). The Fed series is about zero
(10 events). Too few events to lean on.

### 6. Base rates (`baserate.txt`, `baserate_band.txt`)

The Kalshi-history base rate on its own (every settled market with 3+ earlier listings of the word by the same
speaker; no prices needed) is weak. Its Brier is 0.185 (sports) to 0.233 (TV news). In Trump events, words that hit
80–100% of the time before hit 64% this time.

Same markets, S−1h (1,334 markets, 399 events):

| | Kalshi mid | Kalshi-history base | blend fitted on 1st half |
|---|---|---|---|
| Brier, all | 0.1606 | 0.2081 | – |
| Brier, 2nd half | 0.1634 | 0.2121 | 0.1639 (weight on base +0.11) |
| trump_live, 2nd half | 0.1357 | 0.1886 | 0.1314 |
| sports, 2nd half | 0.1552 | 0.1711 | 0.1625 |

Rule "NO at the ask when the base rate is 10+ points below the bid": +14.6% [+3.3, +26.8] (203 events, halves +12 /
+17) against +4.1% for all NO with a base rate. Most of that is the price band. Within NO 2–45¢ (YES favourites), the
rule's markets returned +26.4% [+7.2, +46.4] (163 events, halves +25 / +28). The rest of that band returned +1.9%
[−13.4, +16.2]. At S−5min the figures are +21.1% [+4.0, +40.8] vs −4.2%. By group, no single group passes with both
halves agreeing (trump_live +26% [+2, +52], halves +52 / −5). In other bands the rule adds nothing. YES when the base
rate is 10+ above the ask: −15%. Treat it as a secondary lead.

Transcript base rate (Trump only; 496 DCPD spoken documents of 1,500+ words, 2025-01-20 to 2026-10-26). As a
probability it is far too low: mean 0.28 against a YES rate of 0.42, because Kalshi lists topical words and most
documents are short remarks. Words found in 0–20% of past documents hit 31% of the time. Brier 0.264 vs mid 0.162 on
480 markets / 127 events. Blend weight on it +0.18, and the second-half Brier is 0.1396 vs 0.1374 for the mid alone
(worse). Matching the kind of event (rally, press, address …) changes nothing (0.1403). "NO when transcript base <
bid − 10" returned +11.9% [+2.1, +22.1] against +6.8% for all Trump NO, which is mostly the price band again. DCPD
has almost no TV interviews and lags ~2 months at its end, so it covers fewer event types than Kalshi lists.

### 7. Timing, volume and order-book depth

The first sampled word is said this long after Kalshi's scheduled start (median minutes, `timing.txt`): earnings
calls 9, TV news 10, politicians 22, briefings 27, entertainment 30, Trump 38 (p25 14, p75 66), sports broadcasts 55.
3–7% of events had a word said before S. So "S+10min" is mostly still before the speaker starts, for Trump.

Contracts traded per market (median / mean):

| group | S−24h..S−1h | S−1h..S | S..S+1h | S+1h..S+3h |
|---|---|---|---|---|
| trump_live | 1,682 / 3,628 | 1,052 / 2,594 | 3,090 / 7,158 | 2,131 / 7,575 |
| briefings | 1,647 / 3,373 | 1,477 / 2,467 | 4,413 / 9,147 | 479 / 5,540 |
| tv_news | 925 / 1,442 | 461 / 875 | 1,341 / 2,922 | 0 / 2,063 |
| sports | 800 / 2,299 | 265 / 1,245 | 696 / 2,467 | 1,730 / 5,623 |
| politicians | 334 / 859 | 173 / 556 | 669 / 3,650 | 254 / 2,737 |
| earnings | 490 / 1,162 | 132 / 429 | 270 / 982 | 63 / 932 |

Lifetime volume per market (listing, all 62,110 markets): median 15,452 contracts for Trump live events and about
5,000 for most other groups.

Live order books, 2026-12-25 18:19 ET (`depth.txt`). It was Christmas, so only the next press briefing (5 markets
sampled) and future earnings calls (45) were open. No Trump or sports markets were open. Press briefing markets:
median spread 5¢, median 30 contracts at the NO ask, a median $121 within 3¢ of the NO ask and $82 within 3¢ of the
YES ask. Earnings markets, weeks before their calls: spread 8¢, about $40–50 within 3¢, median lifetime volume 12
contracts. Depth on a live Trump event day was **not measured**. From volume alone, a few hundred contracts per
market per event looks like the ceiling without moving the price.

## Insider and rule risk

- Speakers watch these markets. On the 2025-10-30 Coinbase earnings call, the CEO read out the words traders had bet
  on (Bitcoin, Ethereum, blockchain, staking, Web3); Kalshi's market had about $80k of volume (TechCrunch, Bloomberg,
  2025-10-31 / 11-01; read via web search, not re-checked). Prepared remarks are written in advance by staff and
  speechwriters, and investor-relations teams script earnings calls. A NO seller is on the wrong side of anyone who
  has seen the script or can choose the words. This may explain why earnings-call YES is *not* overpriced (long-shot
  NO −6%).
- Words are judged from video by Kalshi staff. Plural and possessive forms count, other inflections do not, and
  "A / B" means either word. Disputes over a hot mic or a quoted clip are possible. A cancelled event resolves every
  word NO, through the "Event does not qualify" market.
- In the event, the price race is against people watching a lower-latency stream. Spreads widen to 6¢+ on most
  markets.

## Caveats

- One request per historical market, so older events are sampled at 3–4 markets each. Pre-cutoff events cover
  2025-05 to 2026-10. Recent events (Nov–Dec 2026) are complete but few (93).
- Quotes are the last 1-minute candle's close at or before the time. Size at the quote is unknown historically, so
  "after the fee at the size available" is checked only through traded volume and today's thin books.
- The fill check sees one trade price per minute (the close) plus closing quotes. Queue position is ignored for
  "at", and "through" is conservative. The return is counted at the bid price; the capital is tied up until the event
  ends.
- Scheduled starts come from Kalshi milestones and are often 10–60 minutes early. The horizons are relative to the
  schedule, not the real start.
- The fee is modelled per contract; Kalshi rounds it up per order (it matters for orders under ~20 contracts).
- Trump live NO's 90% ranges sit just above zero at the market level (+0.4 / +1.1 at S−1h). The long-shot cell is
  firmer (+4.2 lower bound) but has 53 events, and 2026-Q3 was flat.

## What trading it would need

- A Kalshi account with API keys (the project has a Kalshi key the owner wants for price reads only). Real orders
  would need the owner's decision.
- A feed of upcoming mention events and their word lists: `/milestones?category=Mentions` plus `/markets` by event.
- For the lead: about 1 h before each Trump event's scheduled start, post resting NO bids at the best NO bid (or
  take NO at the ask) on words priced YES ≤ 20¢. Possibly on all words. Leave them through the event. Size:
  ~100–300 contracts a market at most. Around 20 such events a month (395 in ~20 months), ~7 long-shot words each.
  At +7% on ~$0.89 a contract, $100 a market would make roughly $7 per market, so on the order of $50 an event before
  any slippage. That is small, with a 4–5% chance of losing the whole stake on each market.
- Forward-test it on paper first, logging the book depth at the moment of the order (not measured here). Check that
  the Trump-event NO result survives a fresh set of events.
