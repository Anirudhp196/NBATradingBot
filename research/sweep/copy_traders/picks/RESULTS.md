# Copying the top 10-20 Polymarket traders by monthly or all-time profit, and only their "best" trades

Owner's request 2026-12-28: "backtest by following and picking the best trades from like the top 10-20 monthly
(don't do daily or weekly, cuz there's more variance there), or like of people all time". Paper only: public
Polymarket data (Data API v2, Gamma, public trade prints) and Polymarket US public data. No order, no key, no account.
Written 2026-12-28 ~20:50 ET. The groups, filters, periods and copy rule were fixed before any follow-window result
was looked at (`cfgp.py`); nothing was added or tuned after.

## Bottom line

- **No group and no filter made money once the copy came 5 minutes late, and none held up across periods.** Across
  four separate months (September to December 2026, 105 follow days), copying everything returned −2.9% to −6.3%,
  depending on the group. 34 of the 36 group × filter rows lost money pooled, and the two that gained rest on 32
  and 14 copies. Only that 14-copy row was positive in more than 2 of the 4 months.
- **The leaders' trades carry no information beyond the price.** Their copies won almost exactly as often as the
  price paid said they would. For example, all-time top 20, copy everything, 5 min late: 45,644 wins of 90,779 copies
  held to settlement, against 45,655 expected from the prices. At the leaders' own fill prices, with no fee and no
  delay, the same positions returned only −0.4% to +1.1% (every range spans zero). One minute of delay plus the
  taker fee turned that into −1.6% to −5.3%; five minutes, −2.9% to −6.3%.
- **The "best trades" filters did not help.**
  - Conviction (the leader's biggest buys): −2% to −8%.
  - Consensus (two leaders on the same side within 24 h): −4% to −6%.
  - Specialist (the leader's best category): −5% to −11%.
  - Price 20-85¢: −2% to −5%.
  - Directional wallets only (no market-maker bots): −1% to −10%, on 300-1,400 copies.
  - Markets also on Polymarket US, with its fee: −7% to −9%, positive in at most 1 of 4 months for every group.
  - The fixed combination (specialist + price band + directional): −4% to −9% on 370-560 copies, except all-time top
    10 at +9% on 32 copies (range −14% to +59%). That is noise; with US-listed markets only it is 14 copies.
- **Being a top earner did not persist.** The leaders' own PnL in the month after being picked was negative in 3 of
  4 months for the monthly groups and the all-time top 10, and in 2 of 4 for the all-time top 20. For example, the monthly top 10 made $15-22M in each selection month, then −$4.6M, +$5.4M,
  −$5.9M and −$2.2M in the months they were followed.
- **Most top earners are bots.** 16-23 of each month's ~30 leaders had over 3,000 fills a month or bought both sides
  of many markets; the directional ones make only 0.7-2.7% of the signals. Copying a bot means paying the spread it earns.
- This repeats the earlier one-period study (`../RESULTS.md`: top 20 by 30-day PnL, −5.4% at 30 s), now over four
  periods, with all-time leaders and six trade filters.

## Headline: all four periods pooled, copy 5 minutes after the leader

Return = P&L ÷ money put in ($10 a copy plus our buy fee); copies are weighted (see Method). Ranges are 90%, from
resampling whole (period, wallet) units. "Months positive" counts the 4 follow windows, or fewer when a month had no
copy.

| Group | Filter | Copies | Return | 90% range | Months positive |
|---|---|---|---|---|---|
| Monthly top 10 | copy everything | 26,848 | −5.3% | −9% to −1% | 1 of 4 |
| | a conviction | 8,350 | −2.2% | −6% to +1% | 1 of 4 |
| | b consensus | 2,330 | −4.1% | −11% to +3% | 0 of 4 |
| | c specialist | 7,163 | −11.1% | −17% to −3% | 0 of 4 |
| | d price 20-85¢ | 22,764 | −2.4% | −9% to +4% | 2 of 4 |
| | e directional only | 742 | −0.8% | −7% to +5% | 2 of 4 |
| | f US-listed (US fee) | 13,659 | −7.9% | −17% to +5% | 1 of 4 |
| | g = c+d+e | 370 | −8.9% | −15% to +5% | 1 of 4 |
| | g + f | 111 | −35.4% | −50% to −17% | 0 of 4 |
| Monthly top 20 | copy everything | 68,231 | −6.3% | −9% to −3% | 0 of 4 |
| | a conviction | 19,653 | −6.9% | −12% to −2% | 0 of 4 |
| | b consensus | 9,094 | −6.3% | −13% to +0% | 0 of 4 |
| | c specialist | 23,113 | −4.7% | −12% to +5% | 1 of 4 |
| | d price 20-85¢ | 56,933 | −4.6% | −8% to −1% | 0 of 4 |
| | e directional only | 1,151 | −0.7% | −6% to +4% | 2 of 4 |
| | f US-listed (US fee) | 33,647 | −8.2% | −13% to −2% | 0 of 4 |
| | g = c+d+e | 562 | −7.9% | −13% to +1% | 1 of 4 |
| | g + f | 282 | −19.8% | −34% to −7% | 1 of 4 |
| All-time top 10 | copy everything | 62,457 | −2.9% | −8% to +3% | 2 of 4 |
| | a conviction | 17,035 | −6.4% | −10% to −2% | 0 of 4 |
| | b consensus | 7,233 | −5.1% | −11% to +3% | 1 of 4 |
| | c specialist | 19,257 | −4.6% | −15% to +7% | 1 of 4 |
| | d price 20-85¢ | 53,727 | −1.9% | −6% to +3% | 2 of 4 |
| | e directional only | 326 | −5.7% | −8% to +6% | 1 of 4 |
| | f US-listed (US fee) | 28,607 | −6.8% | −13% to +1% | 0 of 4 |
| | g = c+d+e | 32 | +9.1% | −14% to +59% | 1 of 3 |
| | g + f | 14 | +11.2% | −12% to +39% | 3 of 3 (9, 4 and 1 copies) |
| All-time top 20 | copy everything | 105,992 | −4.5% | −8% to +1% | 1 of 4 |
| | a conviction | 28,805 | −7.9% | −14% to −3% | 0 of 4 |
| | b consensus | 14,831 | −5.2% | −11% to −0% | 2 of 4 |
| | c specialist | 38,790 | −5.0% | −10% to +1% | 1 of 4 |
| | d price 20-85¢ | 89,007 | −3.7% | −7% to +0% | 0 of 4 |
| | e directional only | 1,366 | −9.5% | −14% to −4% | 1 of 4 |
| | f US-listed (US fee) | 41,486 | −8.9% | −14% to −3% | 0 of 4 |
| | g = c+d+e | 516 | −4.3% | −13% to +5% | 2 of 4 |
| | g + f | 100 | −23.8% | −32% to −10% | 1 of 4 |

Copies a month at $10 each: copying everything means 7,700 (monthly top 10) to 30,300 (all-time top 20) copies a
month; directional only, 90-390; the g combination, 9-160.

### Copy everything, by delay (pooled)

| Group | Leader's own price, no fee | 1 min | 5 min | Won vs priced (held to settlement, leader's price) |
|---|---|---|---|---|
| Monthly top 10 | +1.1% [−4%, +6%], 3 of 4 months | −4.7% [−9%, −0%], 1 of 4 | −5.3%, 1 of 4 | 16,451 of 30,631 vs 16,077 |
| Monthly top 20 | −0.4% [−4%, +4%], 3 of 4 | −5.3% [−8%, −2%], 0 of 4 | −6.3%, 0 of 4 | 40,379 of 76,427 vs 40,496 |
| All-time top 10 | +1.1% [−3%, +6%], 2 of 4 | −1.6% [−6%, +4%], 1 of 4 | −2.9%, 2 of 4 | 36,827 of 70,051 vs 36,207 |
| All-time top 20 | +1.0% [−2%, +5%], 2 of 4 | −3.3% [−7%, +1%], 1 of 4 | −4.5%, 1 of 4 | 63,481 of 120,710 vs 62,268 |

### By month, copy 5 minutes late (return, weighted copies in brackets)

| Group | Filter | Sep | Oct | Nov | Dec |
|---|---|---|---|---|---|
| Monthly top 10 | copy everything | −14.9% (953) | +1.9% (1,338) | −6.9% (15,589) | −2.8% (8,969) |
| Monthly top 20 | copy everything | −5.0% (11,708) | −11.2% (9,931) | −5.7% (30,967) | −5.2% (15,625) |
| All-time top 10 | copy everything | +0.5% (14,689) | +9.2% (8,783) | −7.3% (24,400) | −6.1% (14,584) |
| All-time top 20 | copy everything | −3.3% (19,596) | +0.1% (29,216) | −7.4% (37,840) | −6.9% (19,341) |
| Monthly top 20 | e directional only | +13.4% (90) | +1.6% (688) | −12.7% (108) | −6.3% (265) |
| All-time top 20 | g = c+d+e | +2.1% (178) | +1.8% (130) | −3.3% (94) | −21.8% (115) |

Every group × filter × month cell is in `tables.md`.

### The leaders' own PnL (their public PnL series)

| Month followed | Group | PnL in the 30 days before (that picked them) | Own PnL in the month followed | Up in it |
|---|---|---|---|---|
| Sep | Monthly top 10 | $21.8M | −$4.6M | 4 of 10 |
| Oct | Monthly top 10 | $15.4M | +$5.4M | 3 of 10 |
| Nov | Monthly top 10 | $22.1M | −$5.9M | 5 of 10 |
| Dec (to 12-22) | Monthly top 10 | $15.5M | −$2.2M | 5 of 10 |
| Sep | All-time top 20 | $7.7M (all-time $82M) | +$0.4M | 13 of 20 |
| Oct | All-time top 20 | $11.4M ($74M) | +$7.3M | 10 of 20 |
| Nov | All-time top 20 | $15.8M ($76M) | −$1.4M | 15 of 20 |
| Dec | All-time top 20 | $5.5M ($78M) | −$2.2M | 10 of 20 |

Their own result includes what a copier cannot get: maker fills (they earn the spread; we pay it), rebates, sizes
(a few large bets drive their dollars, while we put $10 on each), and positions opened before the month.

### How much rests on a few copies

In every group the best 1% of the copies actually priced earned more than the whole group lost. Monthly top 10, copy
everything, 5 min: the best 24 of 2,427 copies earned +$1,433, against −$1,191 for all of them. These are mostly
cheap outcomes that won, so any one month's result swings on a handful of long shots.

## Method

1. **Periods.** Four start dates T0, a month apart, each with its own leaders and its own follow window. The windows
   don't overlap: 2026-09-01 to 09-29, 10-01 to 10-29, 11-01 to 11-29, and 12-01 to 12-22 (cut short so most of its
   markets have settled). Copies are held to settlement or the leader's exit; anything unresolved on 2026-12-28
   22:00 UTC is marked at that time's price (under 1% of copies).
2. **Pool, per period** (`pool_t0.py`, as `../pool.py`):
   - The 500 highest-volume Polymarket markets that ended in the 30 days before T0, plus 40 sampled 15-minute crypto
     up/down markets from those days.
   - Every wallet with a $200+ fill there in those 30 days: 12,933 / 14,779 / 17,217 / 18,259 wallets.
   - Ranked: those with $5,000+ of such fills (4,974 / 4,983 / 5,831 / 6,321).
3. **Leaders, per period** (`rank_t0.py`, `choose_leaders.py`):
   - From each wallet's public daily PnL series (`/v2/user-pnl?interval=max`, which goes back to 2020): position PnL
     (realized + marked) over the 30 days before T0 ("monthly"), and from the start of the series to T0 ("all time").
   - Among wallets with 10+ fills and $1,000+ traded in those 30 days (4,842 / 4,758 / 5,557 / 5,934), the top 20 by
     each. The first 10 of them are the top-10 groups. The monthly and all-time top 20 shared 6-11 wallets.
   - Only information from before T0 is used. Polymarket keeps no past leaderboard, so the all-time ranking covers
     only wallets active in that month's large markets, not every account that ever traded.
4. **Copy rule** (`follow_t0.py`, as `../follow.py`):
   - Opening a copy: a leader's first BUY of a token (a fill of $20+) inside the follow window opens a $10 copy. It is
     bought at the first public print, at or after fill + delay, that shows the token's ask: a taker BUY of the token,
     or a taker SELL of the other outcome.
   - Delays: 60 s and 5 min. The live paper follower sees a trade a median 226 s after it, so 5 min is the realistic
     one.
   - Closing a copy: when the leader has sold half of what it bought, or merged or converted the market, the copy is
     sold at the first print showing the bid, one delay later. Otherwise it is held to settlement.
   - Fees: Polymarket's taker fee at each market's own rate (`feeSchedule`, as read now), on our buy and our sell.
   - "Leader's own price": the same positions at the leader's own fill prices, with no fee and no delay.
   - No copy is made when no print comes within 6 h (12-16% of signals) or when the leader was already out before
     our buy (0.3-4%).
5. **Filters.** Each uses only information available when the leader traded:
   - a conviction: the buy's USDC is at or above the leader's own 75th percentile of $20+ buys in the 30 days before T0
     (from the latest 10,000 trade rows before T0; needs 20+ such buys). About 26% of signals pass.
   - b consensus: a second, different wallet of the same group opened the same token within 24 h after another's.
     Copied at the second buy (+ delay); closed at the first exit of either wallet after that. Only the first such
     moment per token counts.
   - c specialist: the trade's category (NBA, NFL, college football, college basketball, NHL, MLB, tennis, esports,
     soccer and other sports, crypto up/down, crypto other, other) is the one where the leader made the most realized
     profit on positions closed in the 30 days before T0 (latest 2,000 closed positions), and that profit was
     positive. The category comes from the market's slug alone, by the same rule before and after T0. 22-50% of
     signals pass.
   - d price band: the leader's price is 20-85¢. About 80% of signals pass.
   - e directional: the leader is not market-maker-like: 3,000 fills or fewer in the 30 days before T0, and it bought
     both outcomes of the same market in 20% or fewer of the markets it bought then. 16-23 of each period's ~30
     leaders failed this; the rest make 0.7-2.7% of the signals.
   - f US-listed: the market is listed on Polymarket US (`../usmatch.py`: the same event slug, market type and line,
     or the crypto window: 4,355 of 10,827 markets). Valued with Polymarket US's API taker fee 0.0695·p·(1−p)
     instead of the international one.
   - g = c + d + e, and g + f.
6. **Sampling.** Busy leaders have tens of thousands of signals a month (28,879 / 40,707 / 62,226 / 24,804 in all).
   - Per leader and period, up to 80 signals were priced from stratum A (passing a, or c and d) and up to 60 from the
     rest, chosen at random. Each copy carries a weight (signals in its stratum ÷ copies priced from it), so totals
     stand for every signal.
   - Consensus signals: up to 250 per group and period, weighted the same way.
   - 14,079 copies were priced in 10,827 markets.
7. **Ranges.** 90% ranges come from 2,000 resamples of whole (period, wallet) units, and separately of whole events (a
   game or question; both are in `tables.md`), because copies of one wallet, and copies in one event, rise and fall
   together.
8. **Check.** 30 copies, drawn at random across the four periods, were recomputed by hand from the raw prints and
   payouts (`spotcheck.py`). All 30 gave the same buy price, payout and P&L.

## Caveats

- **Truncated activity.** 4-10 leaders a period, all bots, had more than 40,000 activity rows in the window. Only
  their first 40,000 were read, so their signals cover the first days of the month only.
- **Fees.** These are each market's current fee schedule; fees in September and October may have differed.
- **Our price.** The first print showing the ask is not a book: a real $10 order could pay a little more, or find
  nothing there.
- **US-listed copies.** Polymarket US's own prices for those months are not public (no prints), so these copies use
  the international prints with the US fee. The US matching is rough: by slug, type and line; non-sports markets go
  by title search and are never counted as the same market.
- **One market environment.** These are four months of one autumn, and mostly sports. The months are separate, but
  leaders and markets repeat across them.
- **The all-time pool.** As noted in Method, the all-time ranking covers only wallets active in each month's large
  markets.
- **Small filtered groups.** Directional and the g combination rest on a few hundred copies from a handful of
  wallets. Their ranges are wide and their monthly results flip sign.

## Files (all in this folder unless noted; run from the project folder with the python.org 3.11 interpreter)

| File | Role |
|---|---|
| `cfgp.py` | periods, groups, filters, sampling, request pace (0.15 s per host), retry on truncated replies |
| `pool_t0.py [PERIOD ...]` | step 1, pools → `../data/picks/pool_{PERIOD}.json` |
| `rank_t0.py [PERIOD ...]` | step 2, PnL series → `../data/picks/ranks_{PERIOD}.json` |
| `choose_leaders.py` | step 3 → `leaders.json` |
| `follow_t0.py PERIOD` | step 4, profiles, signals, filters, sampling, pricing → `../data/picks/profile_`, `signals_`, `copies_{PERIOD}.json` |
| `us_t0.py [PERIOD ...]` | step 5, Polymarket US listing → `../data/picks/us.json` |
| `analyze_picks.py` | step 6 → `tables.md` (every group × filter × delay × month) |
| `spotcheck.py PERIOD [N]` | recomputes N copies by hand from the raw prints |

Raw data are in `../data/picks/` (35 MB, git-ignored). The responses (about 38,000 requests, 1.1 GB) are cached in
`research/sweep/cache/`.
