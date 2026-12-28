# Copying the top Polymarket traders: paper backtest and forward follower

Owner's request 2026-12-25: "copies the top traders on Polymarket and follows their trades to get + PNL". Paper only:
no order was placed, no key used, no account touched. Public Polymarket data only (Data API v2, Gamma, CLOB public
book) plus Polymarket US public market data. Written 2026-12-25 ~20:30 ET.

## Bottom line

- **Copying would not have made money.** Following the 20 wallets with the most profit in the 30 days before
  2026-11-13, $10 per new position, 30 s after their fill, for five weeks: **-5.4%** of money put in, 90% range
  **-12.8% to +3.9%** (resampling wallets; -12.8% to +2.5% resampling events), 13,467 copies. 5 minutes late: -5.9%.
  Copying the top 20 by volume: -0.6% [-6.8%, +7.5%]; top 20 by win rate: -1.3% [-8.1%, +5.3%], and only 11% of
  their buys could be copied at all; 40 random active accounts: -11.7% [-16.8%, +3.8%]. Every range spans zero or
  sits below it.
- **The leaders' own edge was small and did not survive the delay.** At the leaders' own fill prices, with no fee,
  the same positions returned -0.2% (top PnL), +3.5% (volume), +0.6% (win rate), -4.0% (random). The median wallet
  went from +0.2% to +4.9% at its own price to -1.1% to -4.7% 30 s later. Our buy was a median 1 cent above the
  leader's fill, and Polymarket's taker fee (mostly 0.05 x p x (1 - p) on sports) takes another ~1-2%.
- **Past profit barely predicted future profit.** The top 20 by 30-day PnL had made $20.6M before T0 and lost $1.4M
  over the next five weeks (8 of 20 up; -$3.6M to 2026-12-25). Across all 6,353 active pool wallets the rank
  correlation between PnL before and after was +0.08; the top 10% by past PnL lost 0.34 cents per dollar traded
  after T0 (90% range -1.16 to +0.32), less than the middle 80% (-0.95) but still not positive. This matches the
  study cited in CLAUDE.md section 3 (~3% of accounts skilled, most top earners lucky).
- **A few copies carry everything.** In every group the best 1% of copies earned more than the whole group's P&L;
  without them every group loses (top PnL: -$910 on the 1,619 copies priced instead of -$117).
- **Tradable from the US:** 75% of the top-PnL group's signals (83% of their buy dollars) were in a market that
  Polymarket US also listed (almost all NBA, college football, college basketball, NHL, NFL game markets, crypto
  up/down); volume group 57%, win-rate group 17%, random 23%. The US-listed copies did no better: top PnL -5.8% at
  30 s with the US API fee, 90% range -13.2% to +7.8%. Prices on Polymarket US were not available historically, so
  these use the international prints with the US fee swapped in.
- **Forward paper follower:** running since 2026-12-25 18:17 ET (process 253), 20 wallets, polled every 90 s. First
  2 h 10 min: 204 paper copies, 111 closed, +$30.62 on $1,134 (+2.7%), almost all on the Christmas NBA games. One
  evening; it says nothing yet. Stop: `touch research/sweep/copy_traders/forward/STOP`.

## Data and dates

| Item | Value |
|---|---|
| Selection window (who is "top") | 2026-10-14 00:00 to 2026-11-13 00:00 UTC (30 days before T0) |
| T0 | 2026-11-13 00:00 UTC (six weeks before the study date) |
| Follow window (copies opened) | T0 to 2026-12-18 00:00 UTC (five weeks); copies held to settlement or the leader's exit |
| Valuation | settlement payout (/v2/tokens `final_price`), or the price at 2026-12-25 18:00 UTC if unresolved (341 of 7,640 copies) |
| Pool | 20,568 wallets with a $200+ fill, before T0, in the 500 highest-volume markets that ended in the selection window plus 40 sampled 15-minute crypto up/down markets |
| Ranked | 6,815 pool wallets with $5,000+ of those fills; 6,353 "active" (10+ fills and $1,000+ traded in the window by their PnL series) |
| Followed | 93 distinct wallets in 5 groups; 7,640 priced copies standing for 112,489 copy signals (sampling weights) |

Endpoints (docs.polymarket.com and `data-api.polymarket.com/v2/openapi.json`, read 2026-12-25). **Data API v1
(`/trades`, `/activity`, `/v1/leaderboard`, ...) was retired on 2026-11-02 and returns 410**; everything here uses
v2: `/v2/user-pnl?interval=max&fidelity=1d` (daily cumulative realized + marked PnL, traded USDC, fill count),
`/v2/positions?status=CLOSED&sort_by=TIMESTAMP` (the default order for CLOSED is by realized PnL, winners first,
which made every busy wallet look like a 100% winner until fixed), `/v2/activity` (a wallet's fills, merges,
conversions; start/end honoured), `/v2/trades?condition=` (a market's taker prints, keyset cursor, no time filter),
`/v2/tokens` (payouts), `/v2/prices-history` (1-minute data kept only ~7 days, 5-minute ~60 days: too coarse for a
30 s delay, so market prints were used instead), `/v2/leaderboard` (current windows only: no past leaderboard, so
the ranking was rebuilt from the PnL series). Fees: docs `trading/fees.md`, fee = shares x rate x p x (1 - p),
takers only; each market's own `feeSchedule.rate` from Gamma (0.05 on 90% of copies, else 0.01, 0.03 or 0).

## Method

1. **Groups, chosen only from information before T0** (`rank.py`, `select_leaders.py`):
   - *Top PnL*: top 20 by change in position PnL (realized + marked) over the selection window, 10+ fills.
   - *Top volume*: top 20 by USDC traded in the window.
   - *Top win rate*: top 20 by share of positions closed in profit in the window, 30+ closed positions and PnL > 0
     (computed for the 400 most active by volume; at most 2,000 closed positions a wallet, newest first).
   - *Random*: 40 wallets drawn at random from the 6,353 active pool wallets (the "copy anyone" baseline).
2. **Copy rule** (`follow.py`), per followed wallet and outcome token: the wallet's first BUY of a token (fill of
   $20+) opens a $10 copy; later buys of that token while the copy is open add nothing. We buy at the first public
   print at or after fill + delay (30 s, and separately 300 s) that shows the token's ask (a taker BUY of the token,
   or a taker SELL of the other outcome: 1 - its price). The copy is sold when the wallet has sold half or more of
   what it bought since the copy opened, or merged/converted the market, at the first print after exit + delay that
   shows the bid; otherwise held to settlement. Taker fee on our buy and sell at the market's rate; redemption is
   free. No print within 6 h: no copy. If the leader had already exited before our buy: no copy.
3. **Leader's price** row: the same positions at the wallet's own entry and exit prices, no fee, no delay.
4. **Sampling**: wallets with more than 150 copy signals had 150 drawn at random; each carries weight
   signals / 150 so totals stand for all their signals. 12 wallets (11 of them in the volume group) have more than 40,000
   activity rows in the follow window; only their first 40,000 were read, so their signals cover the first days
   after T0 (marked `trunc.` in `tables.md`).
5. **Ranges**: 2,000 resamples of whole wallets, and separately of whole events (game or question), percentile 90%.
6. **Polymarket US** (`usmatch.py`, `tradable.py`): sports games by event slug on gateway.polymarket.us (same slug,
   trying Polymarket US team codes and the date one day either side, because US NFL games carry the Eastern date),
   then the market by type, line and player or team; crypto up/down by converting the window time to the US slug;
   anything else by US title search (rough, event level only, never counted as "same market").

## Results

### Copier result by group and delay

| Group | Delay | Signals | Copies made | Put in | P&L | Return | 90% range (wallets) | 90% range (events) |
|---|---|---|---|---|---|---|---|---|
| Top 20 by 30-day PnL | leader's own price, no fee | 15,381 | 15,373 | $153,734 | $-364 | -0.2% | -7.6% to +10.3% | -7.7% to +7.6% |
| Top 20 by 30-day PnL | 30 s later | 15,381 | 13,467 | $137,864 | $-7,460 | -5.4% | -12.8% to +3.9% | -12.8% to +2.5% |
| Top 20 by 30-day PnL | 5 min later | 15,381 | 13,026 | $133,328 | $-7,857 | -5.9% | -11.6% to +1.4% | -13.4% to +1.8% |
| Top 20 by 30-day volume | leader's own price, no fee | 61,985 | 61,608 | $616,075 | $+21,740 | +3.5% | -2.1% to +10.3% | -2.7% to +10.7% |
| Top 20 by 30-day volume | 30 s later | 61,985 | 47,967 | $490,856 | $-2,795 | -0.6% | -6.8% to +7.5% | -7.3% to +7.3% |
| Top 20 by 30-day volume | 5 min later | 61,985 | 46,731 | $478,265 | $-3,554 | -0.7% | -7.8% to +8.9% | -8.3% to +8.6% |
| Top 20 by win rate | leader's own price, no fee | 27,887 | 27,887 | $278,870 | $+1,705 | +0.6% | -0.3% to +1.4% | -0.1% to +1.5% |
| Top 20 by win rate | 30 s later | 27,887 | 3,011 | $30,439 | $-408 | -1.3% | -8.1% to +5.3% | -6.8% to +5.2% |
| Top 20 by win rate | 5 min later | 27,887 | 2,460 | $24,928 | $-1,086 | -4.4% | -10.6% to +2.4% | -10.1% to +1.5% |
| 40 random active accounts | leader's own price, no fee | 7,236 | 7,222 | $72,217 | $-2,916 | -4.0% | -6.5% to +4.1% | -11.9% to +4.6% |
| 40 random active accounts | 30 s later | 7,236 | 5,739 | $58,524 | $-6,871 | -11.7% | -16.8% to +3.8% | -20.4% to -2.8% |
| 40 random active accounts | 5 min later | 7,236 | 5,496 | $56,097 | $-4,442 | -7.9% | -15.0% to +22.8% | -19.2% to +3.8% |

Dollar totals are scaled up by the sampling weights (the busiest wallets' 150 sampled copies stand for thousands).
"30 s later" is when we start looking: the first print showing the ask came a median 115 s after the leader's fill
(90th percentile 46 min) on the 30 s track and 471 s on the 5 min track; our price was a median 1 cent above the
leader's. The win-rate leaders mostly buy at 99-99.9 cents just before a market settles; 89% of those buys had no
later print showing an ask, so they could not be copied (at their own prices those positions earned +0.6% in all).

### Wallet by wallet (each wallet counted once)

| Group | Wallets with 10+ copies priced | Copy return > 0 at leader's price | at 30 s | at 5 min | Median wallet, leader's price | Median wallet, 30 s | Median wallet, 5 min |
|---|---|---|---|---|---|---|---|
| Top 20 by 30-day PnL | 14 | 10 of 14 | 6 of 14 | 6 of 14 | +4.9% | -1.6% | -0.0% |
| Top 20 by 30-day volume | 17 | 9 of 17 | 7 of 17 | 5 of 17 | +1.7% | -2.8% | -2.6% |
| Top 20 by win rate | 13 | 7 of 13 | 6 of 13 | 5 of 13 | +0.2% | -4.7% | -4.0% |
| 40 random active accounts | 17 | 10 of 17 | 6 of 17 | 6 of 17 | +1.4% | -1.1% | -2.5% |

Five of the top-PnL 20 opened no copy after T0 (two of them, `0x7c37b52e` and `0x57a85952`, $1.9M and $1.2M in
the selection window, simply stopped). One sampled bot (`0x52685279`, 6,745 signals) dominates that group's dollar
loss (-$9,339 at 30 s); the wallet resampling range accounts for it.

### Leaders' own PnL (their public PnL series, same weeks)

| Group | Wallets | Their own PnL, 30 days before T0 | Their own PnL, T0 to T1 (5 weeks) | Wallets up in T0-T1 | T0 to 2026-12-25 |
|---|---|---|---|---|---|
| Top 20 by 30-day PnL | 20 | $20,618,525 | $-1,402,570 | 8 of 20 | $-3,579,168 |
| Top 20 by 30-day volume | 20 | $5,143,353 | $3,325,308 | 8 of 20 | $-1,557,404 |
| Top 20 by win rate | 20 | $1,689,135 | $325,260 | 17 of 20 | $521,941 |
| 40 random active accounts | 40 | $151,357 | $29,430 | 17 of 40 | $16,327 |

The leaders' own result includes what we do not copy: their maker fills (they earn the spread; we pay it), rebates,
positions opened before T0, sizes (a few large bets drive their dollars, while we put $10 on each). The win-rate
group's gains are mostly 99-cent buys that cannot be copied.

### Does past PnL persist? All 6,353 active pool wallets (`persistence.py`)

Spearman rank correlation of PnL before and after T0: +0.075 (+0.102 using PnL per dollar traded after T0, 5,119
wallets that traded).

| Wallets ranked by PnL in the 30 days before T0 | Wallets | Their PnL before (sum) | Their PnL T0-T1 (sum) | Median T0-T1 | Up in T0-T1 | T0-T1 PnL per $ traded | 90% range |
|---|---|---|---|---|---|---|---|
| top 20 | 20 | $20,618,525 | $-1,402,570 | $0 | 8 of 20 (40%) | -0.69% | -3.43% to +1.17% |
| 21-100 | 80 | $24,048,160 | $-2,121,869 | $-1,012 | 32 of 80 (40%) | -0.35% | -2.60% to +0.80% |
| 101-500 | 400 | $26,063,862 | $-1,321,361 | $0 | 194 of 400 (48%) | -0.25% | -0.84% to +0.30% |
| top 10% | 635 | $74,126,958 | $-5,007,678 | $0 | 300 of 635 (47%) | -0.34% | -1.16% to +0.32% |
| middle 80% | 5083 | $-3,332,646 | $-9,207,030 | $-9 | 1737 of 5083 (34%) | -0.95% | -1.25% to -0.67% |
| bottom 10% | 635 | $-89,260,960 | $-9,198,261 | $0 | 205 of 635 (32%) | -1.16% | -2.24% to -0.05% |

Past winners lost less per dollar than everyone else (a weak signal), but no slice of the pool made money after T0.

### How much comes from a few copies (30 s delay)

| Group | Copies priced | P&L | Best 5 copies | Best 1% of copies | P&L without best 1% | Best wallet's P&L | Return without best wallet |
|---|---|---|---|---|---|---|---|
| Top 20 by 30-day PnL | 1,619 | $-117 | $+402 | $+793 (16) | $-910 | $+1,746 (weighted) | -8.5% |
| Top 20 by 30-day volume | 1,797 | $+11.28 | $+1,006 | $+1,594 (17) | $-1,583 | $+15,488 (weighted) | -4.1% |
| Top 20 by win rate | 678 | $-433 | $+238 | $+270 (6) | $-703 | $+915 (weighted) | -5.1% |
| 40 random active accounts | 1,420 | $+93.96 | $+461 | $+890 (14) | $-796 | $+284 (weighted) | -12.6% |

(Unweighted: the copies actually priced, $10 each.) The 16 best copies were all bought at 1 to 13 cents and won.
The volume group's dollar result rests on one wallet (`0x0346afae`, +$15,488 weighted, +36% on its copies while its
own PnL was -$274k); without it -4.1%.

### Polymarket US: share of the leaders' trades listed there, and the copies in those markets

| Group | Signals | Share on US (event) | Share on US (same market) | Share of leaders' $ on US (same market) | US-listed copies, 30 s: P&L, return (US fee) | 90% range (wallets) | 5 min: return (US fee) |
|---|---|---|---|---|---|---|---|
| Top 20 by 30-day PnL | 15,381 | 80% | 75% | 83% | 10,040 copies, $-5,980, -5.8% | -13.2% to +7.8% | -4.8% |
| Top 20 by 30-day volume | 61,985 | 60% | 57% | 69% | 28,777 copies, $-11,499, -3.9% | -8.5% to +2.0% | -4.8% |
| Top 20 by win rate | 27,887 | 23% | 17% | 49% | 502 copies, $-392, -7.7% | -14.2% to +1.6% | -14.0% |
| 40 random active accounts | 7,236 | 34% | 23% | 36% | 1,504 copies, $+120, +0.8% | -1.9% to +9.1% | +14.3% |

"Same market": the game (or crypto window) exists on Polymarket US and a market of the same type and line was
found (6,339 markets checked: 2,467 matched, 2,766 sports markets whose game is not on US: mostly European and South American
soccer, esports, tennis; 252 whose game is on US but not the line or market type; 845 non-sports by title search, 179 of them a
plausible event-level match, e.g. "Pedro Sanchez next PM of Spain" -> "Prime Minister of Spain After the Next
Election", some wrong, e.g. a Chengdu temperature market -> Chicago). US-listed returns use the international
prints with Polymarket US's API taker rate 0.0695 x p x (1 - p) (its 70% rebate until 2026-12-31 not counted);
US prices and depth for those weeks are not public (no trade prints, hourly price history only).

### By market type (30 s delay; copies, return)

| Type | Top 20 by 30-day PnL | Top 20 by 30-day volume | Top 20 by win rate | 40 random active accounts |
|---|---|---|---|---|
| sports: soccer and other | 1,278, -16.4% | 16,234, +5.4% | 1,272, -7.0% | 331, +3.9% |
| sports: NBA | 5,278, +6.5% | 14,708, +4.3% | 139, +5.5% | 296, +8.7% |
| sports: esports | 964, +1.4% | 1,328, -14.7% | 513, +1.3% | 1,431, +3.9% |
| other (politics, world, culture, finance) | 116, -8.9% | 213, -6.9% | 756, +12.8% | 1,162, +0.4% |
| sports: NFL | 1,160, -33.5% | 4,410, -18.4% | 60, +5.5% | 28, -8.2% |
| sports: college football | 1,397, -27.6% | 4,199, -13.9% | 34, -76.7% | 22, +14.7% |
| sports: tennis | 700, +12.4% | 1,890, +3.6% | 115, -25.7% | 1,254, -51.4% |
| sports: NHL | 661, -18.6% | 1,873, -13.7% | 1, +1.1% | 1,115, -10.0% |
| sports: college basketball | 1,908, -2.9% | 2,839, -1.8% | 31, +0.3% | 29, +22.2% |
| crypto up/down | 5, +12.8% | 242, +26.4% | 9, +0.2% | 44, -22.7% |
| crypto, other | 0, - | 32, -9.3% | 83, -9.9% | 26, -34.2% |

NBA copies were positive in all four groups (+4% to +9%), NFL and college football negative in three. These cells
were cut after looking, have no ranges and are correlated within games and wallets: not a rule to trade on.
Price bands, how copies ended, the "listed on US" split with international fees, and the per-wallet tables for all
groups are in `tables.md`.

## Forward paper follower (`forward.py`)

- **Wallets** (`forward/wallets.json`, chosen 2026-12-25 18:07 ET): Polymarket's monthly leaderboard (top 200 by
  PnL and top 200 by volume) as the candidate list, re-ranked by each wallet's own 30-day position PnL from
  `/v2/user-pnl`, 10+ fills in 30 days, traded in the last 3 days; top 20. The board alone was not used: its
  monthly figure moves with deposits and transfers (15 BTC 5-minute bots with $1-9k of lifetime realized PnL each
  showed ~$1.5M on it).
- **Rule**: same as the backtest. Every 90 s each wallet's new fills are read; a first BUY of $20+ opens a $10 paper
  copy at the CLOB public book's ask at that moment (walking the book for $10) plus the market's taker fee; sold at
  the book's bid when the wallet sells half or merges; otherwise valued at settlement (checked every 20 min). Each
  copy records the detection lag and whether Polymarket US lists the market.
- **Requests**: about 20 activity reads per 90 s (~0.2 a second) plus one book read per new copy or exit and a
  token lookup every 20 min; shared pacing with the other helpers (0.3 s between requests to a host).
- **Status at 20:25 ET 2026-12-25**: process **253**, started 18:17 ET (two earlier starts, 18:11 and 18:13, were
  stopped by me to fix a missing-book error and the US totals matcher). 204 copies, 111 closed (sold or settled),
  closed P&L +$30.62 on $1,134 (+2.7%); 94 closed copies in markets also on Polymarket US: +$43.81 (+4.6%).
  Detection lag after the leader's fill: 11 / 55 / 84 s (10th / 50th / 90th percentile); our price a median 1 cent
  above the leader's. Mostly one wallet's in-game NBA totals on Christmas Day. Not evidence of anything yet.
- **Owner's instruction (relayed 2026-12-25): no `caffeinate`.** The follower runs without it, so it pauses while
  the Mac sleeps and catches up from the activity feed when it wakes (fills seen late are priced at the book when
  seen, so their lag is longer).
- **Stop**: `touch "research/sweep/copy_traders/forward/STOP"` (it exits within ~90 s and removes `forward/PID`),
  or `kill 253`. **Report**: `python3 research/sweep/copy_traders/forward.py report`. Restart (keeps state and the
  append-only `copies.jsonl`): `rm research/sweep/copy_traders/forward/STOP; nohup python3
  research/sweep/copy_traders/forward.py run >> research/sweep/copy_traders/forward/forward.log 2>&1 &`
  (python3 = `/Library/Frameworks/Python.framework/Versions/3.11/bin/python3`, run from the project folder).

## Caveats

- One five-week window, one set of 93 wallets; the groups overlap (7 wallets are in two groups).
- The PnL series (`/v2/user-pnl`) is taken as point-in-time (marks as of each day). If Polymarket recomputed past
  marks with later information, the "before T0" ranking would contain look-ahead; realized PnL dominates the top
  wallets, so the effect should be small.
- The pool is built from big fills ($200+) in the 500 largest markets that ended in the selection window, so wallets
  trading only small or long-dated markets are under-represented; wallets need $5,000+ of such fills to be ranked.
- Copy prices are real prints, not the book: a print showing the ask may come minutes after the moment we would
  act (median 115 s), and a $10 order could have filled at the displayed ask sooner. That works both ways.
- The copy rule is one choice among many (first buy only, $20+ leader fill, exit at half sold). Copying every fill
  in proportion, or skipping when the price has moved, was not tested.
- Busy wallets are sampled (150 copies) and 12 are truncated at 40,000 activity rows; their weighted totals assume
  the sample is representative of the rest of the window.
- Fees: each market's current `feeSchedule` is assumed to have applied in Nov-Dec 2026.
- US tradability is approximate (slug and line matching; non-sports by title only). US prices may differ from the
  international ones; only the fee was swapped.
- Wallet addresses in the files are public on-chain identifiers; no names or contact details were collected.

## Files

| File | What |
|---|---|
| `cfg.py` | dates, hosts, pacing, cursor paging |
| `pool.py` -> `pool.json` | pool of wallets from pre-T0 trades (`--add-crypto` added the 40 crypto markets) |
| `rank.py` -> `ranks.json` | each wallet's PnL / volume / fills before and after T0, win rate for 400 |
| `select_leaders.py` -> `leaders.json` | the five groups |
| `follow.py` -> `episodes.json`, `copies.json`, `follow_meta.json` | copy signals and priced copies |
| `usmatch.py`, `tradable.py` -> `us.json` | Polymarket US listing per market |
| `analyze.py` -> `tables.md` | all tables, including per-wallet ones |
| `persistence.py` -> `persistence.txt` | PnL persistence across the pool |
| `forward.py`, `forward/` | forward follower: `wallets.json`, `copies.jsonl`, `state.json`, `summary.json`, `forward.log`, `PID` |
| `*.log` | run logs |

Rerun (cached, minutes): `python3 research/sweep/copy_traders/follow.py && python3 research/sweep/copy_traders/tradable.py
&& python3 research/sweep/copy_traders/analyze.py` from the project folder; the HTTP cache is in `research/sweep/cache/`.
