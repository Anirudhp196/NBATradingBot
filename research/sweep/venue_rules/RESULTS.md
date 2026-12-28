# Venue rules: money paid by the venues (2026-12-25)

Scope: structural returns (incentives, rebates, interest, fee rules) on Kalshi and Polymarket US, what they are worth
to a small account, and one test of whether Kalshi's liquidity rewards beat the cost of being filled. Reads only:
public pages, CFTC filings, Kalshi's public Trade API through `research/sweep/common.py`, Polymarket US's public
gateway. No key, no order, no account. All pages read 2026-12-25 unless stated.

## Short answer

| Source of return | Exists today? | Size for a small account | Worth testing? |
|---|---|---|---|
| Kalshi Liquidity Incentive Program (paid for resting orders) | Yes. $163k a day across 8,021 markets now; $33.6M offered since 2025-09 (91% of programs already paid out). Extended to 2027-06-01 with per-day payouts and a $0.01 minimum from 2026-12-31 | Before fills: a $10 order at the reference price earns a median $0.10 a day per market (1% a day of the collateral; p90 $0.68). After fills: about break-even to −2% per dollar per day on the 35–99¢ bids that hold most of the money. Only 1–5¢ bids in thinly contested markets came out clearly ahead in some fill models, and they swing between about +70% and −27% a day depending on queue position, which public data do not show | Paper only, forward, with a queue-aware fill model (below). Live would mean trading on Kalshi, which is the owner's decision (Kalshi is a price source only today) |
| Kalshi interest | Yes, 3.65% APY (variable) on cash plus open positions | $3.65 a year per $100 | No: count it, don't chase it |
| Kalshi volume incentives | Ended (last program 2026-10-28) | – | – |
| Kalshi deposit and trading promos | Time-limited bonus credits (amended 2026-12-15) | One-off, capped at 2–2.2× a minimum deposit or trade | No (a promo, not a strategy) |
| Polymarket US API taker rebate (70%) | Until 2026-12-31 | Cuts the API taker fee from 0.0695 to about 0.021·p(1−p) for six more days | No |
| Polymarket US liquidity rewards | Yes, 212 programs, pools summing to $36k | Pools are shared across each program's markets and mostly paid in play (NFL/CFB/NBA live); NBA player props pre-game pays $12 per period over 1,277 markets | No for pre-game props; in-play quoting is professionals' ground |
| Polymarket US maker/taker volume rebates, LP program | Yes, but from $10M maker / $250K taker volume, or $1M a month for the LP program | None at our size | No |

## (a) Kalshi incentive programs

**Liquidity Incentive Program (LIP).** Sources: help.kalshi.com/en/articles/13823851-liquidity-incentive-program
(dated 2026-11-04 on the page); help.kalshi.com/en/articles/16076644 (dated 2026-09-29); CFTC filing "KalshiEX LLC –
Amendment to Liquidity Incentive Program", 2026-12-15 (cftc.gov/filings/orgrules/rules12152670719.pdf, Appendix B
read in full); API docs docs.kalshi.com/api-reference/incentive-programs.

- Who: "all Kalshi members" except Kalshi affiliates, introducing brokers, FCMs and their customers; members with a
  market-making agreement get nothing in their markets. The help page adds US members only. A retail account qualifies.
- Which markets: chosen by Kalshi (new, wide-spread or illiquid contracts), listed at kalshi.com/incentives and in the
  public API `GET /incentive_programs` (no key; `period_reward` in centi-cents).
- Scoring (filing, Appendix B): one snapshot a second at a random moment. Per side (YES bids; NO bids, a YES ask counting
  as a NO bid) whole price levels are taken from the best bid down until they hold the Target Size T; the Reference
  Price is the first level where the running size reaches T/5. Each qualifying order scores size × 0.5^(ticks below the
  reference) (full credit at or above it). Your share of a side = your score / all scores on that side; there is no time
  priority within a level. A snapshot counts only if both sides reach T; if not, nobody is paid for that second. Payout
  = your share (averaged over both sides, so one side is worth at most half) × the reward × counted snapshots / all
  snapshots.
- Changes from 2026-12-31 (the filing): a fixed Daily Reward per market ($1 to $10,000; the help page says $1 to
  $1,000), scored and paid each day; minimum payment $0.01 (was $1 per program, which forfeited small earners'
  rewards); periods up to 31 days; discount factor fixed at 0.5; Target Size 100 to 10,000; program runs to
  **2027-06-01** unless extended (the help page still says it ends 2027-01-01).
- Public numbers (`programs.py`, every status, 483,938 programs): liquidity rewards offered $33.6M since 2025-09-24 (421,650 of 461,576 programs marked paid out, 30,467 closed, the rest active or upcoming), by month
  $0.2M (Oct 2025) → $1.5M (May 2026) → $8.1M (Oct 2026, the peak) → $4.5M (Nov) → $4.0M (Dec). Active now: 8,021
  markets in 594 series, $163k a day, median $14 a market a day (p10 $7, p90 $36). By category per day: Entertainment
  $38k, Financials $31k, Economics $20k, Politics $20k, Elections $19k, Science/Tech $14k, Weather $10k, Sports $6k
  (season-long props, coaches, transfers), Crypto $0.3k. Target Size 1,000 on almost all; 300 on some.
  The largest all-time series: KXRT (Rotten Tomatoes, $1.86M), KXTEMPMIAH ($1.15M), KXCRYPTOLEAD15M ($0.61M).
- Not covered now: NBA player props and game lines (KXNBA programs are mentions, draft and futures only); daily weather
  highs (KXHIGH*, KXTEMP* programs ended 2026-10-29); crypto 15-minute (ended 2026-10-28). None of the project's past
  tests (NBA props, tennis match winners, weather highs, crypto 15m) is in an incentivised series today.
- Max per account: none set on any program (`max_reward_per_account` empty).

**Volume Incentive Program.** CFTC filings rules08042613748.pdf ("Volume Incentive Program Aug 2026 Update") and
rules09282630083.pdf (2026-09-28, termination effective no earlier than 2026-10-13). A fixed reward per market split by
share of volume traded at 3–97¢, capped at $0.005 per contract. The API shows $934k paid in 22,362 programs, mostly
BTC/ETH 15-minute markets; the last ended 2026-10-28. Gone.

**Deposit and Trading Reward Program.** CFTC filing 2026-12-15 (rules12152670726.pdf, cover letter and core-principle
section read): bonus credits for deposits, trades at 3–97¢ or tasks, capped at 2–2.2× the minimum qualifying deposit or
trade, with withdrawal conditions and lifetime caps; amounts in a confidential appendix. Time-limited promos.

**Market Maker Program.** Gated: designated firms take quoting obligations for reduced fees and position limits
(Susquehanna the first, per Bartlett & O'Hara citing the WSJ). Not open to a small account (not read from Kalshi).

## (b) Interest, fees and rebates

**Kalshi interest** (help.kalshi.com/navigating-the-exchange/your-portfolio/apy-on-kalshi and /en/articles/19008065,
"Updated this week"): 3.65% APY, variable, on available funds plus open positions at last traded price, accrued daily
on the end-of-day value and paid monthly; US only; "no minimum balance" (third-party sites cite a $250 minimum and older
rates of 4.05% and 3.5%). Whether cash held against resting orders earns it is not stated. A 7% APY program applies
to perps positions only (needs perps approval; ends 2027-08-28 or at $7M paid).

**Kalshi fees** (series list from the API, `research/sweep/series.json`; `/series/fee_changes` lists no scheduled
change): taker 0.07·C·p·(1−p), rounded up per order, on all but 15 series; maker fees only on the 160
`quadratic_with_maker_fees` series (107 sports, chiefly game lines: KXNBAGAME/SPREAD/TOTAL, KXNFLGAME, KXMLBGAME, NCAA,
KXATPMATCH/KXWTAMATCH; plus CPI, Fed, GDP, monthly gas, GPU-price and some index series) at 0.0175·C·p·(1−p)
(coefficient from third-party pages and the earlier §7 reading; Kalshi's fee-schedule PDF returned 429:
**unverified**). NBA props, crypto 15m, weather highs, tennis Challenger/ITF, Rotten Tomatoes and the like charge
makers nothing. 14 series have multiplier 0 (no fee: long-dated politics/economics such as KXTRUMPOUT, KXGREENLAND,
KXBTCY, KXETHY) and KXMLBEXTRAS 0.5. Volume tiers: the help page on perps says tiers use 30-day volume pooled across
perps and prediction markets, with maker fees zero from $10M; no prediction-market tier table was readable
(**unverified**).

**Polymarket US fees** (docs.polymarket.us/fees): app/web taker 0.11 / 0.10 / 0.09 / 0.0695 at under $10k / $10–50k /
$50–250k / $250k+ 30-day taker volume (0.0695 for an account's first 7 days); API taker 0.0695 flat; **70% rebate on
API taker fees from 2026-11-21 through 2026-12-31**; makers pay nothing on standard trades; maker rebates only from
$10M maker volume (about 5–15% of the taker fee); taker rebates from $250k (3–30%); combos: maker 0.03·C·p·(1−p), taker
formula on the page. Deposit fee 2% by card, PayPal or Cash App from 2026-12-01 (first deposit waived; ACH, Venmo, USDC,
wire free). No interest or holding reward found for Polymarket US; the 4% holding reward in docs.polymarket.com is the
international venue's (not confirmed either way for the US).

**Polymarket US liquidity rewards.** CFTC filing "Amended Market Liquidity Incentive Program" (PMX-2026-70,
rules11032642173.pdf, runs to 2027-11-18): open to every participant in good standing; one snapshot a second; orders
counted from the best price outward up to the Target Size (no T/5 reference, so only the top levels score); discount
factor per program; optional Max Spread (both sides within it or nobody is paid), Reward Cap as a share of your own
executed volume, and a minimum-volume rule; $1 minimum payout per period. Docs: docs.polymarket.us/incentives/liquidity.
Public list: `GET https://gateway.polymarket.us/v1/incentives` (no key; api.polymarket.us answered 401). `pm_programs.py`:
212 programs on 40,594 markets; the active pools sum to $36,469 (live $25.7k, daily-event $9.1k, day-of $1.1k), and
polymarket.us/rewards says each pool is "shared across the program's markets", not per market. Largest: NFL spreads live
$4,000, NFL totals live $3,800, NFL player props live $3,700. NBA: player props live $500 (target 400), day-of $12
(target 75) across 1,277 markets; spreads/totals live $385/$510. Crypto: BTC above (daily) $500, BTC up/down 1-day $400;
no 15-minute program. The Liquidity Provider Program (PMX-2026-79, rules12032662223.pdf) needs $1M of monthly notional
(and eligible-contract-participant status for a person): not for us.

## (c) Does a resting bid earn more in rewards than it loses to fills? (Kalshi)

Scripts: `fill_vs_reward.py SERIES N` (history), `lip_now.py` (today's books), `combine.py` (both together).

Method. Three series that paid rewards and still do: KXHORMUZWEEKLY (weekly Hormuz transits, $100 a market a day),
KXRT (Rotten Tomatoes scores, $100 a market a day), KXYTVIEWSW (weekly YouTube views, ~$13 a market a day). All charge
makers nothing. For 150 random settled markets each that had programs (142 / 148 / 111 usable; 65 / 32 / 89 events),
every 24 h while a program ran, one contract was posted at the best YES bid and one at the best NO bid (= 1 − YES ask)
from the hourly candle (spread ≤ 25¢) and held up to 24 h. Fills from the public trade prints, as in
`research/tennis/fill_sim.py`: "through" = a later trade below the bid (sure, by price priority), "at" = the first trade
at the bid (as if first in the queue), and queue models Q = 2,000 / 500 / 100 contracts ahead of us. Filled contracts are
valued at settlement. The reward accrues each hour the order rests: daily reward / 2 × 0.5^(ticks the best bid moved
above us) / D, where D is the side's weighted qualifying size. Past D is not public, so D comes from today's books on
the same series (`lip_now.py 40 KXRT,KXHORMUZWEEKLY,KXYTVIEWSW`, one reading per market, rechecked an hour later on
Hormuz: similar), times the share of today's undecided markets whose snapshots count (Hormuz 92%, RT 100%, YouTube 11%).

Today's books, all series (`lip_now.py`, 2 markets from each of the 594 series, 1,110 books): both sides at target in
90%; median weighted size D on the thinner side 3,975 contracts. Reward per $ of collateral per day for a $10 order at
the reference price, better side: median 1.0%, p75 2.5%, p90 6.8%; by reference price 0–5¢ median 0.8% (p90 8.6%),
35–65¢ 0.6%, 85–96¢ 0.2%, 96–100¢ 0.05%. The highest rates (20–76% a day) are almost all 1–15¢ bids on one side of a
thinly contested market (e.g. KXTRUMPACT, KXHORMUZWEEKLY, KXALBUMRELEASEDATE). In dollars: a $10 order earns a median
$0.10 a day per market (p90 $0.68; 65 of 1,002 markets ≥ $1). Each side of a market pays at most half its daily reward.

History, without the reward (same pattern as tennis and weather): if every bid had filled, +3.0% (Hormuz), +1.8% (RT),
+10.2% (YouTube); counting only bids that a trade went through, those bids returned −6.8%, −11.9%, −5.8%.

With the reward (`combine.txt`; net per $ of collateral for one ≤ 24 h posting; fill models from fewest to most fills):

| Series, bid price | today's D | reward alone | through | Q2000 | Q500 | Q100 | at |
|---|---|---|---|---|---|---|---|
| Hormuz 1¢ (181 postings) | 5,500 (1 side) | +69% | +69% | +31% | +8% | −7% | −27% |
| Hormuz 1.5–5¢ (208) | 2,105 (2) | +48% | +11% | −4% | −17% | −16% | −11% |
| Hormuz 35–65¢ (251) | 1,963 | +0.6% | −8.0% | −8.0% | −8.1% | −7.3% | −5.4% |
| Hormuz 85–96¢ (225) | 799 | +2.2% | +1.3% | +1.3% | +0.9% | +1.2% | +1.5% |
| RT 1¢ (296) | 237,283 | +1.9% | +1.9% | −14% | −18% | −23% | +6% |
| RT 1.5–5¢ (178) | 85,179 | +1.1% | +35% | +33% | +84% | +241% | +486% |
| RT 35–65¢ (600) | 3,164 | +1.6% | −1.9% | −1.2% | +0.2% | +0.3% | +1.4% |
| RT 65–85¢ (510) | 25,475 | +0.1% | −5.8% | −6.7% | −6.7% | −6.1% | −9.5% |
| YouTube 1¢ (151) | 2,600 | +3.5% | +3.5% | −5% | −32% | −33% | −41% |
| YouTube 85–96¢ (142) | 1,032 | +0.1% | +0.3% | +0.3% | +0.3% | +0.4% | +0.4% |

All bands together, weighted by collateral (`combine_all.txt`): Hormuz −0.3% to −1.3% per $ per posting (90% ranges
about −2.7% to +0.8%), RT −2.0% to +1.6%, YouTube −0.8% to −0.1%. So posting at the top of the book everywhere about
breaks even after the reward; the dearer bids, which hold the money, lose a little to fills, as without the reward.

What the cheap rows mean. A 1–5¢ bid ties up 1–5¢ a contract and can lose at most that, while the reward per contract
is the same at any price, so where few others sit on the cheap side (Hormuz: D ≈ 2,000–5,500) the reward per day is
close to the whole price of the contract. Whether that is profit depends on how often such bids are filled, which
depends on the queue at that price; the models disagree from +69% to −27% a day. On KXRT the cheap side is already
crowded (D 85,000–237,000: one 2¢ level held 259,527 contracts), which pushes the reward to 1–2% a day; RT's cheap-row
fill results come from a handful of long shots that won and mean nothing. Each row rests on 1–5 sides of today's books
and 32–89 events; the fills are from Apr–Dec 2026 and D from one afternoon.

Bias check: rewards paid to these series' markets came to 1.25¢ (RT), 1.91¢ (Hormuz) and 3.70¢ (YouTube) per contract of
lifetime volume, the same order as the maker profits Bartlett & O'Hara measured (0.8–1.9¢ a contract) and as a taker fee
at 50¢ (1.75¢). So in these series the reward is not negligible, contrary to that paper's aside.

## (d) Published evidence on who makes money

| Source | Data | What it measured | Finding |
|---|---|---|---|
| Becker, "prediction market microstructure", jbecker.dev/research/prediction-market-microstructure (2026-01-18; SSRN 2026-08-01) | Kalshi, 72.1M trades, $18.26B, resolved markets to 2025-11-25 | Return by role, gross of fees | Makers +1.12%, takers −1.12% a trade. Maker–taker gap: finance 0.17 pts, politics 1.02, sports 2.23, weather 2.57, crypto 2.69, entertainment 4.79, media 7.28, world events 7.32. Takers were ahead 2021–23 (+2.0%); flipped after the 2024 election. Incentives not considered |
| Bürgi, Deng & Whelan, "Makers and Takers: The Economics of the Kalshi Prediction Market", GWU CER WP 2026-001 (Feb 2026; www2.gwu.edu/~forcpgm/2026-001.pdf, text read) | Kalshi 2021–Apr 2025, 46,282 contracts, 313,972 daily prices | Average return per contract (unweighted; taker fee included) | Makers −9.64%, takers −31.46%; contracts under 10¢ lose over 60%, over 50¢ earn a small positive return; same favourite–longshot pattern for both roles, stronger for takers |
| Bartlett & O'Hara, "Adverse Selection in Prediction Markets: Evidence from Kalshi", NBER conference paper (version 2026-07-02; conference.nber.org/conf_papers/f243677.pdf, text read) | Kalshi, 41.6M trades, 478,167 markets | Maker profit per contract at settlement, adverse selection | Makers +1.91¢ a contract in single-name markets (win 63.4% of contracts, lose more per loss), +0.82¢ in broad-based ones; profit comes from takers over-buying YES; one-sided flow predicts maker losses. Calls the LIP pool negligible against that surplus (see the bias check above) |
| Gómez-Cram, Guo, Jensen & Kung, SSRN 6617059 (rev. 2026-04-25), via The Block 2026-04-26 (paper not read) | Polymarket 2023–25, 1.72M accounts, $13.76B | Skill from order flow | 3.14% skilled; skilled traders plus market makers (< 3.5% of accounts) take over 30% of gains; 67% of accounts are losers who bear all losses; 44% of skilled accounts stay skilled out of sample; 12% overlap between top earners and the skilled |
| Akey, Grégoire, Harvie & Martineau, CEPR DP21615 (from search summaries; cepr.org returned 403: **unverified**) | Polymarket, 2.4M+ wallets, 2022–26 | Wallet P&L | 69% lost money; the top 1% of winners took 76.5% of profits |
| UFO Holdings Substack, "Kalshi's new liquidity incentives…" (2025-08-25; commentary by a former Kalshi Trading trader) | – | – | Expected "garage-band" market makers; Polymarket paid ~$300k a month in rewards then; no measured payouts |

Reading across them: on Kalshi the money goes to resting orders, more so in entertainment, media and world events, and
it comes from takers buying long shots and YES; the same papers find makers still lose on cheap contracts on average
(Bürgi et al.) and lose to informed flow in single-name markets (Bartlett & O'Hara). None of them includes the
liquidity rewards in maker returns.

## What would be worth testing

Only the Kalshi LIP, and only on paper first. A forward recorder, much like the crypto fast recorder: every few seconds
read the books of 20–50 incentivised markets whose cheap side (1–5¢) has little resting size, and stream their trades;
simulate a $10 bid at the reference price, joining the back of the queue at its level (fill only after the size ahead
of it has traded, or at a trade through it); credit each second's reward share under the filed formula (both sides at
target, 0.5 per tick); value fills at settlement. Two weeks would show whether the cheap-side reward survives real queue
positions and the competition that the visible reward attracts. Before any money: the owner would have to decide to
trade on Kalshi (the memory notes say Kalshi is a price source only), fund it, and use a key with trading permission;
the payout would count as taxable income (SSN needed above the IRS threshold). The rest of the structural list is
either too small (interest, the last six days of Polymarket's API rebate) or out of reach at this size (volume rebates,
LP programs).

## Files

- `programs.py` → `programs.json.gz`, `programs.txt`: every Kalshi incentive program from the API.
- `pm_programs.py` → `pm_programs.json.gz`, `pm_programs.txt`: Polymarket US programs.
- `lip_now.py` → `lip_now.json`/`.txt` (all series), `lip_now_series.json`/`.txt` (the three tested series);
  `lip_recheck_hormuz.json` (second reading an hour later).
- `fill_vs_reward.py` → `fill_vs_reward_{KXHORMUZWEEKLY,KXRT,KXYTVIEWSW}.json/.txt`.
- `combine.py` → `combine.txt`; `combine_all.py` → `combine_all.txt` (all bands together).
