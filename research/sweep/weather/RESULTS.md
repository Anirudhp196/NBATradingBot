# Weather sweep: can the afternoon daily-high edge be had with free real-time data?

Helper "weather", 2026-12-25. Reads only: no orders, no accounts or keys, public endpoints only. Every Kalshi request
went through `research/sweep/common.py`; other hosts through `wx.text` (same shared pacing and cache).

## Question

`research/weather/` found that buying the daily-high bracket that holds the day's running high at 3–4 PM local made
+9% [+3, +13] when the running high came from the ASOS 1-minute archive, but about 0 with the free real-time feeds it
tried. Three jobs: (1) find a free real-time source fine and fast enough, measuring each source's resolution and
delay; (2) rerun the afternoon test with only what the best free source had published at each moment, and time how
fast Kalshi's price moves after a new high is observable; (3) update the price-band table for the other weather series.

## Data and dates

| What | Source | Dates | n |
|---|---|---|---|
| Kalshi daily-high markets, 9 cities (NY, CHI, MIA, AUS, LAX, DEN, PHIL, HOU Hobby, DAL), hourly candles | `research/weather/settled*.json`, `candles.json` (read only, same as the earlier test) | closes 2026-09-01 to 12-23 | 1,026 city-days with feeds |
| Same 9 series, 1-minute candles 10:00–21:00 local | `fetch_kalshi.py` (Kalshi `/markets/candlesticks`, period 1) | 2026-11-02 to 12-24 | 486 events, 2,916 markets |
| METAR/SPECI (T-group) and 5-minute ASOS-HFM obs | IEM `asos.py` report types 3/4 and 1 (`fetch_obs.py`) | 2026-08-31 to 12-25 | ~264k 5-min obs, ~29k METARs/SPECIs |
| DSM (ASOS Daily Summary Message) and CLI (incl. afternoon preliminary) texts with issue time | IEM AFOS archive (`fetch_obs.py`) | 2026-08-31 to 12-25 | 3,893 DSMs, 2,763 CLIs |
| ASOS 1-minute archive (hindsight) | IEM `asos1min.py` | 2026-10-25 to 12-22 | 638k minutes |
| Live polling of 6 free feeds | `poll_rt.py`, `poll_dsm.py`, `poll_dsm_fast.py` | 2026-12-25 22:54 – 12-26 00:17 UTC | see Part 1 |
| Other weather series, quotes 1 day and 1 hour before close | `band_table.py` | closes ~2026-10-20 to 12-25 | see Part 3 |

## Part 1: free real-time sources

Measured by polling every 60 s (MADIS 120 s, IEM 300 s) for the nine settlement stations; delay = first seen − observation
time (late by up to one poll interval). Full output: `rt_delays.txt`.

| Source (free, no key) | What it carries | Resolution | Cadence | Delay after the observation |
|---|---|---|---|---|
| aviationweather.gov `/api/data/metar` JSON | METAR + SPECI | tenths °C (T-group) = exact °F | hourly (:51–:53) + specials | its own `receiptTime` median 3.6 min (max 4.5, n=28); first seen median 3.8 min |
| tgftp.nws.noaa.gov `data/observations/metar/stations/K???.TXT` | latest METAR | tenths °C = exact °F | hourly | 2.7–4.0 min (median 3.0, n=17) |
| MADIS public (`madisPublic1` XML, no login) | METAR + ASOS-HFM 5-minute obs | 5-min: **whole °C** (values are whole °C + 273.15 K) | 5 min | 5-min obs: median 12.1 min (6.9–19.1, n=132) — the fastest free 5-minute source found |
| api.weather.gov `/stations/K???/observations` | METAR + ASOS-HFM 5-minute obs | METAR tenths; 5-min **whole °C** | 5 min (KNYC: hourly only) | 5-min obs: median 18.6 min (12.9–32.6, n=61); its METARs 30.5 min |
| IEM `asos.py` report_type=1 / `currents.json` | MADIS 5-minute copy / METAR only | whole °C / exact °F | 5 min / hourly | 5-min median 27.6 min (n=92), METAR 15.1 min |
| IEM 1-minute archive (`asos1min.py`) | 1-minute ASOS temperature | whole °F | 1 min | **~3 days** (latest minute on 12-25 22:55 UTC was 12-22 21:07) — hindsight only |
| DSM (ASOS Daily Summary Message) via IEM AFOS (`api/1/nws/afos/list.json`, `nwstext`); NYC also on api.weather.gov and tgftp | max so far and its time, as of a stated LST hour | **whole °F, the settlement basis** (final DSM = Kalshi value 1,095 of 1,109 city-days) | 1–3 a day in the afternoon at fixed LST hours (NYC/MDW/MIA/HOU/DFW 15:00 and 16:00, DFW also 18:00, PHL 16:00, LAX 14:00 and 17:00, AUS/DEN 15:00–17:00) | issued 1–16 min after its valid hour (HOU 1, DFW 6, LAX 7, MIA 11, others 15–16; IEM entry times). On IEM **7.2 min after the header** (DFW 00:06 UTC, polled every 10 s) and 6.7 min (DEN, 60-s poll); NYC's on tgftp ~1 min after |
| Preliminary CLI ("valid today as of 4 PM") via IEM AFOS, api.weather.gov, tgftp | max so far | whole °F | once, ~16:25–17:25 local | ~25–50 min after its 4 PM valid time |
| Synoptic / MesoWest API | 5-min and 1-min station data | — | — | **needs a token (HTTP 401 without one; free signup). Not used, per the rules.** |
| forecast.weather.gov obhistory page | METAR table | exact °F | hourly only | not useful |

Checks on the archives (Aug 31 – Dec 25, nine stations):
- Every 5-minute ASOS-HFM observation (~264k; under 0.3% have no T-group) carries a T-group whose tenths digit is 0: the 5-minute feed is whole °C
  only, wherever it is read.
- 99.9%+ of METAR T-groups convert to within 0.1 °F of a whole °F: ASOS works in whole °F and the T-group recovers it.
- 52 of 65 whole-°C values (−20…44 °C) map to two whole-°F values (16 °C → 60 or 61 °F), the rest to one (20 °C → 68 °F).
  Kalshi brackets are 2 °F wide, so a 5-minute reading leaves the bracket of the running high undecided in
  **18–25% of afternoon city-hours** (14:00–17:00; 21–25% before DSMs/CLIs are counted).
- The 1-minute archive lines up with the METARs at a 2-minute offset (mean |difference| 0.06–0.17 °F), but its daily
  maximum is 1 °F above the settled value on 33% of days (120 of 369): it is noisier than the settlement basis.

**How Kalshi settles** (rules on today's markets): "the maximum temperature recorded at <station> (CLI<stn>) for <date> …
according to The Weather Company"; last trade 11:59 PM local; expiry at the first 7 or 8 AM ET after the data. The value
is the NWS Daily Climate Report's whole-°F maximum for the climate day (midnight to midnight local *standard* time): the
final CLI equals Kalshi's settlement on 1,113 of 1,115 city-days, the final DSM on 1,095 of 1,109. Implications: (a) the
settlement number is a whole °F that only METAR T-groups, 6-hour max groups, DSMs and CLIs report exactly; (b) the
5-minute feed (whole °C) can say "60 or 61"; (c) in daylight time the climate day ends at 1 AM local.

**Verdict on (1):** no free source reports the stations' temperature finer than whole °C more often than hourly. The
exact values come hourly (METAR, ~3–4 min late), at synoptic hours (6-hour max groups), and once or twice an afternoon
(DSM, CLI). The fastest free 5-minute feed (MADIS public) is a median 12 min late; api.weather.gov 19 min; DSMs reach IEM ~7 min after issue.

## Part 2a: the afternoon test with real-time information (`afternoon_rt.py`, `results_afternoon_rt.txt`)

Same trade as `research/weather/latecheck.py`: at local hour h, YES on the bracket holding the running high, at the ask
of the last hourly candle ending at or before h, 0.02 ≤ ask ≤ 0.98, fee 0.07·p·(1−p). Running high from each information
set, every item counted only after its measured delay (METAR +5 min, 5-min obs +12 min, DSM/CLI +2 min after IEM's entry
time). L/U = lowest/highest running high consistent with the whole-°C readings. 90% ranges resample whole days.
Sep–Dec 2026, nine cities.

| Information at h | 14:00 | 15:00 | 16:00 | 17:00 |
|---|---|---|---|---|
| Hindsight 1-minute archive (the earlier +9%) | +4.5% [+0.6, +8.4] n=538 | **+9.3% [+6.0, +12.9] n=456** | +8.6% [+4.1, +13.1] n=301 | −2.2% [−8.0, +2.6] n=119 |
| METAR exact only | −0.2% [−4.4, +3.9] n=755 | −0.0% [−3.0, +3.2] n=649 | −0.5% [−4.3, +3.1] n=432 | −0.5% [−5.3, +3.8] n=176 |
| METAR + 5-min (lower bound L) | −0.3% [−4.2, +3.5] n=814 | −0.9% [−3.9, +2.3] n=703 | −0.8% [−4.3, +2.6] n=468 | −0.3% [−5.0, +4.2] n=181 |
| + DSM + CLI (best free set), L | −0.3% [−4.2, +3.5] n=814 | −0.9% [−3.9, +2.3] n=703 | −1.5% [−5.0, +1.9] n=467 | −0.9% [−5.0, +3.4] n=188 |
| Best free set, only when L and U share a bracket | −0.3% [−3.8, +3.2] n=629 | +0.0% [−2.7, +3.0] n=510 | −0.7% [−4.3, +2.8] n=294 | −3.1% [−7.9, +1.4] n=119 |
| Best free set with **zero** delay (ceiling) | −0.7% [−4.4, +3.1] n=833 | −0.0% [−2.9, +3.1] n=706 | −1.7% [−5.3, +1.6] n=469 | −0.9% [−5.0, +3.4] n=188 |

Halves (Sep–Oct / Nov–Dec) for the best free set at 15:00: −1.3% / −0.3%; at 16:00: −0.2% / −5.1%. Even with no delay at
all, the free information gives about zero: the gap to the archive is resolution, not speed of these feeds.

Where the hindsight edge comes from (same city-days, 15:00): when the archive and the free feeds point at the same bracket
(325 trades) both make +6.7% [+3.3, +10.4]; when the archive reads one bracket higher (119–129 cases) its bracket makes
+17.9% [+8.5, +27.9] and the free feeds' bracket −33% [−48, −20]. By feed ambiguity (15:00): where the free feeds leave
two brackets possible, the archive's pick makes +20.9% [+12.2, +29.9] (n=125); where they pin one, +5.4% [+1.6, +8.6]
(n=331) vs +2.9% [−0.9, +6.2] for the free feeds' bracket. At 16:00 the archive's pick makes +23.9% [+14.3, +34.2]
where the feeds are ambiguous (n=108) and +1.2% [−3.3, +5.8] where they pin the bracket (n=193). So the
archive's edge is mostly in settling the whole-°C ambiguity, which no free feed does in time.

## Part 2b: can the free feeds settle the ambiguity themselves? (`ambiguity.py`, `results_ambiguity.txt`; exploratory)

In the ambiguous city-hours (14–17 h), the number k of 5-minute readings that could be the higher °F is a real hint
(archive puts the high in the upper bracket 16% of the time at k=1, 61% at k ≥ 5), but the market prices it already:
buying the lower bracket −1.9% [−10.4, +5.9] (n=620), the upper −9.2% [−16.8, −1.1] (n=687); best cell k=3–4 lower
bracket +5.1% [−6.0, +17.2] (n=117, cut after looking). Nothing usable.

## Part 2c: how fast does Kalshi react? (`timing.py`, `results_timing.txt`; Nov 2 – Dec 24, 1-minute candles)

Kalshi 1-minute candles (quotes carried forward), nine cities, 486 city-days; free-feed publication times as measured in
Part 1. Full output `results_timing.txt`, robustness `results_dsm_lead.txt`.

**A. Bracket deaths** (a bracket below the final high dies when the running high passes its top; 919 deaths between 10:00
and 21:00 local, 910 with both times):
- Kalshi had the bracket dead (ask ≤ 3¢ and staying ≤ 5¢) before the first free-feed *proof* (an exact value above it,
  or a 5-minute reading whose lowest possible °F is above it) in **99%**; median 52 min before (p25 −114, p75 −12).
  First proofs came from 5-minute obs 485, METAR 269, 6-hour max 98, DSM 58.
- The free proof comes a median 36 min after the true crossing (1-minute archive; p25 21, p75 58).
- **Contested deaths** (YES mid still ≥ 15¢ fifteen minutes before the crossing, n=169): measured from the observation
  time of the first reading that made the crossing *possible* (its higher °F candidate above the bracket), the median
  mid was 0.32 three minutes before, 0.19 at that time, 0.085 two minutes after and 0.005 four minutes after (when that
  reading was a 5-minute obs, n=134: 0.365 three minutes before, 0.30, then 0.155 at +2, 0.105 at +4, 0.035 at +15). The fastest free copy of that reading appears ~12 min (MADIS) to ~19 min
  (api.weather.gov) after its observation time. **The market moves within 1–4 minutes of the observation itself**: some
  traders have the 5-minute (or 1-minute) readings in near real time from a source that is not one of the free feeds
  tested. A free-feed reader arrives after the move.

**B. Afternoon DSMs and preliminary CLIs** (13:00–21:00 local, 1,502 publications; "new" = its maximum is above the lower
bound the other free feeds had published by then, 122 cases on 51 days). Buying YES on the bracket holding the DSM's
maximum, at the ask:

| When | New information (n, days) | ROI after fee [90%] | Nothing new | ROI |
|---|---|---|---|---|
| 15 min before (not knowable; shows the price was low) | 80, 44 | +23.4% [+15.8, +32.1] | 292 | +3.4% [−0.7, +7.4] |
| Issue minute (WMO header time) | 69, 42 | **+20.8% [+12.9, +28.3]** | 260 | +0.4% [−3.9, +4.8] |
| Issue + 1 min | 65, 39 | **+18.4% [+11.9, +25.8]** (halves +22.7% / +11.7%) | 245 | −0.6% [−4.8, +4.1] |
| Issue + 2 min | 41, 33 | +1.1% [−5.8, +6.9] | 215 | −4.4% [−9.2, +0.4] |
| Issue + 3 min | 31, 25 | −1.1% [−9.7, +5.4] | 207 | −3.5% [−8.2, +1.1] |

The gain at issue + 1 min is concentrated: 14 trades bought under 70¢ made +172% [+118, +278] (12 won; the two losses
were DSM maxima that settlement did not use: MIA 12-15, DSM 83 at 11:56, CLI later corrected to 79; HOU 12-04, DSM
and CLI 88, Kalshi settled 86. In both the market did not believe the jump); 9 at
70–90¢ +4.4% [−21.5, +19.4]; 42 at 90–98¢ +4.2% [+3.6, +4.9] (all won: a small edge with an untested tail). In the clean
cases the bracket's price sat at 3–50¢ through issue + 1 min and was 97–99¢ at issue + 2 min (e.g. DAL 11-19 DSM 1600:
3¢/5¢ → 99¢/100¢; NY 11-04 DSM 1500: 16¢/17¢ → 99¢/100¢). Positive in every city with a trade (n = 1–18 each).
Volume shows the race: on the 23 new-information brackets with an ask under 90¢ at issue + 1 min, 0–100 contracts
traded in each of the first two minutes, then 300–6,200 in the minute ending at issue + 2 min (NYC, whose DSM is issued
by the forecast office: the minute ending at issue + 3 min, up to 25,800). The stale offers are taken by others about
60–120 s after the header time.

**Speed needed vs free DSM access.** The window is about 1–2 minutes after the DSM's header time. Free, no-signup DSM
sources: IEM's AFOS list for all nine stations, but late: polled every 10 s, the DFW 18:00 CST DSM (header 00:06 UTC
12-26) first appeared 429 s (7.2 min) after its header; with a 60-s poll DEN 16:00 MST appeared +6.7 min and DFW +7.5
min (`rt_delays.txt`, `rt_dsm_fast.jsonl`). By then the price has moved (issue + 2 min). NYC's DSM is also on
api.weather.gov and tgftp (file time ~1 min after the header; not timed live, as no NYC DSM fell in the polling window). The other eight stations' DSMs are issued by FAA
centres (KZFW, KZDV, …) and are not on api.weather.gov, tgftp or the NWS product pages. The low-latency free channel is
NOAA Weather Wire (NWWS-OI), which needs a (free) registration: not tried, per the rules.

## Part 3: price bands for the other weather series (`band_table.py`, `band_results.txt`)

Every non-hourly "Climate and Weather" series with ≥ $500k lifetime volume whose settled markets are still in `/markets`
(closes ~Oct 23 – Dec 25 2026, ~56 days; older markets would cost one request each). Quote = last hourly candle at or
before close − 24 h and close − 1 h, two-sided, spread ≤ 6¢; taker returns after the fee; 90% ranges resample whole
dates. Maker rows (in `band_results.txt`) assume every resting order fills, an upper bound the earlier weather work
showed to be wrong once printed-through fills are counted. 22 KXHIGH* series (6,956 quotes a day before), 21 KXLOWT*
(6,588), KXRAIN (~33 cities a day, 2,105), KXRAINWKND (13 weekends). No monthly snow or rain series had 3 settled events
in the window (not measured); the hourly KXTEMP* series were left out (~13k markets each). KXBIGGESTQUAKE and KXHURCAT
(also in the category) are in the file but not weather and not examined.

Taker, 1 day before close (n, return [90%], halves):

| Series | Cell | n | Return | Halves |
|---|---|---|---|---|
| KXHIGH* | YES 2–10¢ | 2,111 | −36.3% [−49.3, −22.8] | −35.5 / −37.0 |
| KXHIGH* | YES 45–55¢ | 330 | −9.9% [−17.8, −2.5] | −10.9 / −8.9 |
| KXHIGH* | YES 55–80¢ | 600 | −0.9% / −1.2%, both span 0 | |
| KXHIGH* | NO 30–45¢ / 55–70¢ / 80–90¢ | 426 / 544 / 513 | −11.2% / −7.8% / −3.8%, all exclude 0 | same sign |
| KXHIGH* | NO 90–99¢ | 1,333 | −1.5% / −0.9%, span 0 | |
| KXLOWT* | YES 2–30¢ | 1,860 | −33% to −51%, exclude 0 | same sign |
| KXLOWT* | NO 55–70¢ | 174 | −21.5% [−29.9, −13.3] | −22.2 / −20.8 |
| KXLOWT* | NO 70–99¢ | 1,023 | −0.9% to +3.4%, span 0 | |
| KXRAIN | YES 2–10¢ | 323 | −71.2% [−92.4, −46.4] | |
| KXRAIN | YES 55–70¢ (rain favoured) | 88 | −30.4% [−44.4, −17.5] | −35.1 / −25.8 |
| KXRAIN | **NO 30–45¢** (the same markets' other side) | 90 (41 days) | **+29.8% [+9.2, +47.5]** | +50.5 / +10.1 |
| KXRAIN | NO 70–80¢ | 79 | +9.8% [+0.4, +17.7] | +4.7 / +14.7 |
| KXRAIN | NO 95–99¢ | 128 | +2.2% [+0.7, +3.1] | +1.4 / +3.0 |

One hour before close 95% of quotes are one-sided (the result is known; 861 two-sided quotes in all), so that table is
thin: the near-certain sides at 95–99¢ make +2.7% to +3.1% (KXLOWT* YES n=38, KXRAIN NO n=61, KXHIGH* NO n=16), all won,
i.e. the last 3¢ before settlement with an untested tail (data corrections; see the two DSM losses above).

Long shots lose heavily everywhere, as before. The one cell that passes the screen is "no rain" at 30–45¢ a day ahead
(equivalently "rain" bought at 55–70¢ loses ~30%): the market over-prices rain when it leans towards it. The earlier
work saw the same shape (mid 50–70: won 50% at 60, n=114, Sep–Dec) but it is one cell of ~240 here, n=90 on 41 days,
so it needs an out-of-sample check before anything else. Depth is thin: on the Dec 26 books (`book_snapshot.txt`, taken
Dec 25 ~23:50 UTC) the only market in that zone, SGF at 57¢/58¢, offered 14 NO contracts at the best price.

## Findings

1. **No free real-time source is fine enough.** Between the hourly METARs, every free feed of the settlement stations
   gives whole °C (two possible °F values for 80% of readings), and the fastest of them (MADIS public) arrives a median 12 min
   after the observation (api.weather.gov 19, IEM 28). The 1-minute archive that produced the +9% is published ~3 days
   late. Synoptic (needs a token) and NOAA Weather Wire (needs registration) were not tried.
2. **The afternoon edge does not survive.** With only what the free feeds had published, buying the running-high bracket
   at 15:00 makes −0.9% [−3.9, +2.3] (n=703, 114 days) and at 16:00 −1.5% [−5.0, +1.9] (n=467); with every delay set to
   zero, −0.0% and −1.7%. The hindsight +9.3% [+6.0, +12.9] comes from the 18–25% of city-hours where the whole-°C
   reading leaves two brackets possible: there the archive's pick made +21% to +24%. A count-of-readings hint
   (Part 2b) is already in the price.
3. **Kalshi's weather traders see the readings in near real time.** When a crossing becomes possible, the dying bracket
   falls from ~0.32 to ~0.005 within about four minutes of the *observation time* (n=169 contested deaths); free copies of
   that reading appear 7–33 minutes after it (MADIS fastest). Kalshi had a bracket dead before any free feed proved it in 99% of 910
   deaths. Speed on the 5-minute data is taken.
4. **The single lead: the afternoon DSM.** The ASOS Daily Summary Message (whole °F, the settlement basis, 1–3 times an
   afternoon) sometimes reveals a maximum the 5-minute data could not pin (122 of 1,502 afternoon DSM/CLIs, 51 of 53
   days). The bracket holding that maximum, bought at the ask in the minute after the DSM's header time, made +18.4%
   [+11.9, +25.8] (n=65, 39 days; halves +22.7% / +11.7%); two minutes after, +1.1% [−5.8, +6.9]. It is a race decided
   in ~60–120 s, with hundreds to thousands of contracts taken in the minute the price jumps, and the profit sits in
   ~14 trades bought under 70¢ (about one per 35 city-days). Free sources found deliver DSMs too late for 8 of the 9
   cities (IEM: 7.2 min after the header at a 10-s poll, DFW; 6.7 min DEN) and possibly in time for NYC only
   (api.weather.gov, tgftp: file time ~1 min after the header; receipt not timed live).
5. Price bands elsewhere: long shots lose 33–71% after the fee in every weather family; near-certain sides earn about the
   fee back. "No rain" bought at 30–45¢ a day ahead made +29.8% [+9.2, +47.5] (n=90, 41 days, both halves positive): a
   single cell of a large screen, to be rechecked on new data.

## Caveats

- One season (Sep–Dec 2026), nine cities for Parts 2a–2b; Part 2c uses 53 days of 1-minute candles. City-days on the same
  date are correlated; ranges resample whole days.
- Delays were measured over ~1.4 hours on one evening (Christmas, 22:54–00:17 UTC, after the afternoon peak in the East);
  DSM-to-IEM lag on two DSMs only (DFW, DEN). They may differ at
  busier times; the conclusion does not depend on them (the zero-delay row).
- Hourly candles price trades at the top of the hour; 1-minute candles appear only in minutes with activity, so quotes
  are carried forward. Neither shows depth; today's books (`book_snapshot.txt`) had tens to a few hundred contracts at the
  best ask on the live brackets, ~500–900 within 5¢.
- The "true" crossing time uses the 1-minute archive, which is noisier than the settlement basis (its daily max is 1 °F
  above the settled value on a third of days), so t_true is early on some days.
- Not measured: Synoptic's latency (needs signup), The Weather Company's own feed (weather.com/kalshi; key embedded in the
  site, not used), Wunderground, the FAA/ASOS phone lines.

## What trading it would need

Nothing here is ready to trade. What each idea would take:

- **Afternoon running-high bracket:** a feed of the settlement stations at 1-minute or exact-°F resolution within a
  minute or two (e.g. Synoptic, which needs a token: the owner's decision). Even then the market already moves within
  ~4 minutes of each reading, so the archive's +9% (hourly quotes) is an upper bound that a real-time trader would share
  with whoever trades now.
- **DSM race (the lead):** a sub-minute text feed (NOAA Weather Wire NWWS-OI, free with registration, owner's decision;
  for NYC, api.weather.gov or tgftp polled every few seconds may be enough), a parser for the DSM line
  (`KDFW DS 1500 20/12 681423/ …` = max 68 °F at 14:23 as of 15:00 LST), a live lower bound from METAR + MADIS, and a
  Kalshi taker order on the bracket holding the DSM maximum within ~30–60 s of the header time when its ask is under
  ~90¢. Orders would be on Kalshi (the owner's Kalshi key is for price reads only; Polymarket US weather markets were not
  checked). Two of 16 low-priced cases lost on DSM values that settlement did not use, so a sanity check against the
  5-minute data belongs in the rule.
- **Paper test of the DSM race, if the owner wants one** (no money, no new account for the NYC-only version):
  1. From 13:00 to 18:00 local, poll every 5 s: tgftp `cxus41.kokx.dsm.nyc.txt` and api.weather.gov
     `/products/types/DSM/locations/NYC` (NYC), IEM's AFOS list for the other stations (and NWWS-OI if registered). Log
     each DSM's header time and our receipt time.
  2. Keep each station's lower bound from aviationweather.gov METARs and MADIS 5-minute obs (whole °C → lowest °F).
  3. On a DSM whose maximum is above the lower bound: read the order book of the bracket holding it via common.py-style
     public GETs at receipt, then every 5 s for 3 minutes; record a simulated taker buy of 10 contracts walking the book at
     receipt (fee 0.07·p·(1−p) rounded up per order).
  4. Settle from the final CLI/Kalshi result. Report: receipt lag vs header time, share of events where the book at
     receipt was still stale (ask under 90¢), simulated return at real depth, with 90% ranges by day.
  5. In Nov–Dec the nine cities gave ~16 new-information DSM/CLIs a week, ~3 a week still priced under 90¢ a minute
     after the header and ~2 under 70¢ (NYC alone: ~2.4 a week under 98¢). About 10 weeks for 30 priced events on nine
     cities; adding the other 13 KXHIGHT* cities would shorten it. Stop early if receipt lag is above 60 s on most
     events: then the race is lost before it starts.

## Files

`wx.py` (shared helpers), `poll_rt.py` / `poll_dsm.py` / `poll_dsm_fast.py` (live polling → `rt_poll.jsonl`,
`rt_dsm.jsonl`, `rt_dsm_fast.jsonl`), `dsm_lead.py` → `results_dsm_lead.txt`,
`rt_delays.py` → `rt_delays.txt`, `fetch_obs.py` → `obs_*.json`, `fetch_kalshi.py` → `k_markets.json`, `k1min.json`,
`afternoon_rt.py` → `results_afternoon_rt.txt`, `ambiguity.py` → `results_ambiguity.txt`, `timing.py` →
`results_timing.txt` (+ `timing_rows.json`), `band_table.py` → `band_results.txt` (+ `band_rows.json`),
`book_snapshot.py` → `book_snapshot.txt`. Run each from the project folder with
`/Library/Frameworks/Python.framework/Versions/3.11/bin/python3 research/sweep/weather/<script>.py`.
