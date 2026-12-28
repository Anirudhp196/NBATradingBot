# pinnacle_lag: does Kalshi follow Pinnacle late? (live test, 2026-12-25)

Research helper `pinnacle_lag`. Reads only. No orders, no keys, no accounts. Pinnacle's guest API is unofficial.

## Question

When Pinnacle (the sharp book) moves a line, does Kalshi follow late? Would buying on Kalshi right after a
Pinnacle move have paid? Background (CLAUDE.md §3): two open-source NBA projects said most real prop edges came
from Kalshi lagging sportsbook moves, but a one-night check against DraftKings via ESPN found Kalshi no worse.

## The main finding about the data source

**Pinnacle's keyless guest API is a cached copy that can be up to 15 minutes old.** Every keyless endpoint
(`/leagues/{id}/matchups`, `/leagues/{id}/markets/straight`, `/sports/{id}/markets/live/straight`,
`/matchups/{id}/markets/related/straight`) comes from Cloudflare with `Cache-Control: public, max-age=905,
must-revalidate`, `cf-cache-status: HIT` and `Age` up to ~900 s. Uncached lookups (`/matchups/{id}`) return 401
without a key. `/sports/15/matchups/live` also returned 401 on some refreshes (intermittent; backed off). The site's web key was not
used: that request was refused as unauthorized access, so it was dropped. This matters for the CLAUDE.md §8 row
("Pinnacle guest API responded"): it responds, but without a key the prices are up to 15 minutes old, and any
past comparison that took them as current mixed times.

So the recorder works with the cache instead of fighting it:

- Each Pinnacle copy gets its true time, `gen` = time received − `Age`. Within ~1 s this equals `Date − Age` and
  `last-modified` on most endpoints.
- A URL is read again only when its copy expires (`recv + max_age − Age + 1 s`) and never more often than every
  10 s, with at least 2 s between Pinnacle requests (`K.GAP`). That is about one request per URL per 15 minutes.
- Several natural URLs carry the same game, each with its own cache phase: the league's straight markets, the
  sport's live straight markets and the matchup's related straight markets. A game therefore gets a fresh
  snapshot every few minutes: about 2 per 15 minutes before tip and 3 in play. The NFL live matchup's related URL
  returns `[]`, so it was dropped.

## Method

`record.py` (detached; one JSON line per reading per game in `data_20261225.jsonl`):

- **Games.** Taken from Kalshi's open `KXNBAGAME` and `KXNFLGAME` events dated `26DEC25`:
  - NBA: DEN@GSW (10:40 PM ET), OKC@MIN (8:10 PM), PHI@LAL (in play at start).
  - NFL: LAR@SEA (8:15 PM), BUF@DEN (in play at start).
- **Matching.** Teams come from the Kalshi tickers; away and home come from the event string (date + away +
  home). A dictionary maps each abbreviation to Pinnacle's full name. A Pinnacle `matchup` with home/away
  participants of those names, starting within 14 h, is mapped: the pre-game id and later the live id (from the
  matchup lists). All 5 games matched on the first read, including both live ones.
  - Moneyline: Kalshi YES = home team wins, against Pinnacle home no-vig.
  - Spreads: Kalshi "TEAM wins by over s" is P(home covers −s) when TEAM is home, or P(away covers +s), on
    Pinnacle's main or alternate line at exactly that point.
  - Totals: Kalshi "Over s" against Pinnacle's total at exactly s.
  - Full game only (period 0).
  - No-vig is proportional (`p_home = (1/dec_home) / (1/dec_home + 1/dec_away)`).
- **Kalshi data.** Kalshi's public REST goes through `common.py`, which shares one pacing across all ten
  helpers, so each request waits ~1–3 s for its turn.
  - Live games: the home team's winner order book every cycle (~20–26 s apart in practice). The away side is
    priced as NO on the same book (NO ask = 1 − YES bid).
  - Pre-game: that book every 3rd cycle (~50 s).
  - Spread and total top of book: from the series market lists (`/markets?series_ticker=…&status=open`) every
    3rd cycle.
  - Winner lists: every 6th cycle, for the finish check and to measure how stale the list is.
- **Stopping.** The recorder stops when each game's winner markets have left Kalshi's open list in 3 checks in a
  row. It also stops at 02:00 ET, on a `STOP` file in this folder, if Pinnacle refuses (403/429) three times, or
  if every Pinnacle market URL refuses (401 three times each).
- **No caffeinate.** The owner asked for it off. If the Mac sleeps, the recorder pauses and resumes on wake.
  The pause shows up as missing readings: `analyze.py` section 1 lists gaps over 2 min in Kalshi readings, and
  pairs without a Kalshi reading within 45 s (90 s for lists) are skipped.

`analyze.py` (prints and writes `analysis.txt`):

1. Coverage per game: Kalshi reading gaps, Pinnacle snapshot gaps and how many copies arrived fresh.
2. Level gap P − Kalshi mid at each Pinnacle snapshot, before tip and in play.
   - 2b, lag curve: mean |P(gen) − Kalshi mid(gen + L)| for L = −120 … +300 s. If Kalshi follows L s late, the
     minimum is at L > 0. This is the most direct answer, but it only resolves lags of about 15 s or more.
   - 2c: how far Kalshi's series list (the spread and total prices) trails the order book.
3. Who closes the gap. Over consecutive Pinnacle snapshots, and at +1/5/15 min, it computes the slope of each
   venue's move toward the other on the gap G = P − K (1 = closes all of it). Ranges resample (game, 30-min)
   clusters.
4. Pinnacle-move events (|ΔP| ≥ 2 pts between consecutive snapshots): how much Kalshi had already moved by the
   snapshot, how much it moved in Pinnacle's direction 1/5/15 min later, and the reverse (does Pinnacle follow a
   ≥ 2-pt Kalshi move?).
5. Trades. Buy on Kalshi the side Pinnacle moved toward, at the ask, plus the taker fee 0.07·p·(1−p).
   - Rules: every move; moves with the edge against Pinnacle's new price ≥ 0 or ≥ 2 pts after the fee; and a
     gap rule (any snapshot with edge ≥ 2 or 4 pts).
   - Entry is timed two ways. "Fresh feed" enters at `gen`, the best a real-time Pinnacle feed could do.
     "Keyless feed" enters when this recorder actually received the copy.
   - Each trade is valued at Kalshi's mid 1/5/15 min later, by selling at the bid 5 min later (fee again), and
     at settlement for finished games. Results come from Kalshi and are cached in `results.json`, settled
     markets only.
   - **Fees:** the series API gives `KXNBAGAME`, `KXNBASPREAD`, `KXNBATOTAL` and `KXNFLGAME` `fee_type:
     quadratic_with_maker_fees`, `fee_multiplier: 1`. So these game series also charge makers. Per Kalshi's
     schedule that is 0.0175·p·(1−p) (not checked against the fee PDF).

## What the trial shows so far

The data are 17:56–18:27 ET: about 30 minutes, with two games in play (PHI@LAL in the second half, BUF@DEN)
and three before tip. This is too little to settle anything. The numbers below come from `analysis.txt` at
18:27 and show that the pipeline works, not what the answer is.

**Coverage**
- Kalshi winner books came about 24–25 s apart for live games and ~60 s apart before tip. The shared pacing,
  not the Mac, is the limit.
- Each game got a Pinnacle snapshot every ~5–6 min (13.8 min for LAR@SEA before tip). 15 of 30 copies arrived
  with Age ≤ 15 s.
- All 5 games and 7–18 Kalshi markets per game matched a Pinnacle line at the exact point.

**Level agreement at Pinnacle's snapshot times** (P − Kalshi mid; Kalshi's spread was 1¢ throughout):

| Market | Before tip | In play |
|---|---|---|
| Moneyline | median \|gap\| 0.95 pts, n 12, none ≥ 2 | median 1.3, n 8, 1 ≥ 2 |
| Spreads | 0.5, n 72 | 0.7, n 38 |
| Totals | 0.8, n 45; Pinnacle's over 0.9 pts lower on average | 1.75, n 20; Pinnacle's over 3.0 pts lower on average |

The in-play total gap rests on 2 games and correlated lines. Before tip the two venues price within about one
cent.

**Lag curve (2b)**
- Spread and total lines in play: n 47. The mean |P − K| is smallest with Kalshi read 0 to +15 s after
  Pinnacle's snapshot (1.34 at 0 s, 1.16 at +15 s). It rises to 1.9 at −30 s and 2.0 at +60 s.
- Kalshi's series list trails the book by ~10 s (2c, n 21). With `--list-shift 10` the curve is 1.23 at 0 s
  and 1.15 at +15 s.
- So there is no sign of Kalshi trailing Pinnacle by a minute or more. A lag under ~15 s cannot be resolved
  with this sampling.
- The in-play moneyline curve has only 5 snapshots so far.

**Pinnacle-move events (4).** Moves came only in play: 3 moneyline and 15 spread/total moves of ≥ 2 pts
(median ~7 pts, which is scoring). By Pinnacle's snapshot, Kalshi had already moved a median 123% of the
moneyline move and 56% of the spread/total move. The gap left in Pinnacle's direction had a median of +0.7 and
+0.2 pts. Before tip no Pinnacle line moved 2 pts in this half hour.

**Reverse.** Kalshi's moneyline moved ≥ 2 pts between readings 27 times. Pinnacle's next snapshot moved the same
way 13 times, the other way 5 times, and less than 0.5 pt 9 times.

**Trades (5).** Buying the side Pinnacle moved toward at Kalshi's ask:
- 4–5 moneyline and 18–24 spread/total trades.
- At the mid 5 min later: −3% to −9%. Selling at the bid 5 min later: −7% to −13%.
- The +15 min marks (+10% to +24%) rest on 2–7 trades.
- The gap rule (Pinnacle ≥ 2 or 4 pts above Kalshi's ask after the fee) fired 3–4 times, all on in-play spread
  and total lines, and lost 16–21% at the mid 5 min later. Those lines are priced from the list, which trails
  the book, so part of each "gap" is the list's staleness.
- No market has settled yet.

**Early read (weak, one half-hour).** Before tip, Kalshi and Pinnacle agree to about a cent. In play, Kalshi
moves with Pinnacle within the ~15–25 s this data can resolve. Buying Kalshi after a Pinnacle move, as a keyless
reader sees it, has so far lost about the spread plus the fee. The real test is the full night: OKC@MIN,
LAR@SEA and DEN@GSW in play, plus settlement.

## Commands

From the project folder (`/Users/anirudh/Documents/Polymarket + Kalshi Trading Bot`):

```
# analyze (any time; looks up settled results on Kalshi, cached in results.json)
/Library/Frameworks/Python.framework/Versions/3.11/bin/python3 research/sweep/pinnacle_lag/analyze.py
#   --no-results       skip the Kalshi results lookup
#   --list-shift 30    treat spread/total list prices as 30 s older (use the staleness section 2c reports)

# stop the recorder early (it exits within ~2 s)
touch research/sweep/pinnacle_lag/STOP
# or: kill $(cat research/sweep/pinnacle_lag/record.pid)

# status
tail -5 research/sweep/pinnacle_lag/record.log      # a stats line every 5 minutes
ps -p $(cat research/sweep/pinnacle_lag/record.pid)
```

Before restarting `record.py` after a `STOP`, delete the `STOP` file. A restart appends to the same data file;
`analyze.py` merges repeated copies.

**PIDs**
- `record.py`: **98471**, started 18:08 ET 2026-12-25, logging to `record.log`; also in `record.pid` and
  `PIDS.txt`. The first detached run (97504, 18:02–18:08) was replaced to fix its error handling.
- No caffeinate: the owner asked for it off. The one started for 98471 was stopped by the coordinator.
- Expected end: when DEN@GSW's winner markets close (around 1:00–1:30 AM ET), or at 02:00 ET at the latest.
- Data grows about 1.8 MB an hour.

## Files

- `record.py`: the recorder.
- `analyze.py`: the analysis.
- `data_20261225.jsonl`: the readings (trial runs 17:56–18:02 ET included).
- `record.log`: the recorder's log.
- `record.pid` and `PIDS.txt`: process ids.
- `analysis.txt`: the last analysis output.
- `results.json`: settled Kalshi results, once fetched.


## Full night (added 2026-12-26 01:10 ET by the main session; `analysis_full.txt`)

The recorder ran to the end of the last game (DEN@GSW, 01:08 ET): 5 games, 4,933 lines, 160 Pinnacle copies
(a fresh one every 6-9 minutes a game), Kalshi read every ~12 s. The Mac slept for about an hour in all during
DEN@GSW (11 gaps over 2 minutes in its Kalshi readings), so that game is thinner.

- Before tip the two agree: moneyline gap mean |0.7| pts, none of 62 snapshots 2+ pts apart.
- In play, moneyline: the lag curve is lowest at 0 s, so no lag either way. When Pinnacle moved 2+ pts between copies
  (51 times, median 6.6 pts), Kalshi had already made a median 98% of that move by the time Pinnacle's copy was
  taken. Buying on Kalshi the side Pinnacle moved toward, at the ask with the fee: -3.3% [-5, -2] at the mid 1 minute
  later, -4.9% [-7, -2] at 5 minutes, -8.3% if sold after 5 minutes. To settlement +11% [-5, +31] (51 trades in 5
  games: the result of a few games, not evidence).
- In play, spreads and totals: the lag curve is lowest at +30 s, but Kalshi's series list (where these prices come
  from) itself runs ~30 s behind its order book (section 2c), so that is our data's delay, not Kalshi's. The same
  trade: -3.0% at 1 minute, -2.5 to -3.8% at 5, +0.4 to +1.5% at 15, +12 to +14% to settlement (231-248 trades, but
  the lines of one game move and settle together). The small cells with a 2+ pt edge left after the fee (10-34
  trades, ~500 contracts at the ask) range from -13% to +17% depending on the cut, every range spanning zero.

Verdict unchanged: with the free (cached) Pinnacle feed there is no Kalshi lag to trade. One night, five games.
