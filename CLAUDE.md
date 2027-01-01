# Agent context — Prop Edge (Kalshi / Polymarket sports prop bot)

Read this before changing anything. It records the owner's goal, what was built on
2026-12-22 and 12-23, the evidence behind the strategy, every external endpoint with its
gotchas, and the ordered plan. `README.md` is the short human overview; this file is
the fuller source of truth.

## 1. Owner's goal and standing decisions

- **Goal:** an automated bot that makes consistent, low-variance profit on prediction
  markets — Kalshi and Polymarket first, others later. Start with NBA and NFL player
  props and team props.
- **Owner's current manual approach:** 2–3 leg parlays of high-probability alternate
  lines chosen by matchup research, plus tailing a few bettors. About $100 profit so far.
- **Plan agreed in the first session:** test strategies on a small sample with paper
  trades, and connect real money only after they prove profitable.
- **Decisions already made — do not revisit without the owner:**
  - Do **not** wire in The Odds API (or any paid feed) for now (decided 2026-12-22).
  - Real orders only in the fast recorder's $0.20 test (§4 "Crypto real-order test"; owner's go 2026-12-24
    ~23:15 ET: "ONLY DO 5 FILLED ORDERS FOR A TOTAL OF $1"). It ran 23:37 ET 2026-12-24 to 04:26 ET 12-25 (5th fill;
    switches off ~04:28). Owner ~13:50 ET 12-25: "Can we continue to place real orders until we have exhausted the full
    $1", counted as net loss from the starting balance ($10.0069, so the test ends near $9.0069), all four coins: the
    three switches on again and the fast recorder restarted `--live` at 14:00 ET; it used up the $1 at 16:00 ET (11th
    fill lost) and the switches went off again at 16:04 ET (fast recorder restarted paper only). Nothing else sends: sports orders still need `trade live --live` (never run) and the 5 s
    recorder's CROSS_LIVE step stays off. Order-execution code exists
    (`bot/trade/`, built 2026-12-22 at the owner's request so going live later is easy); sports run in paper mode only. Keys on disk: a Polymarket US
    key, saved by the owner 2026-12-24 19:56 ET in `~/.prop-edge/polymarket_us-prod.json` (600), and a
    Kalshi production key (Ed25519), saved 2026-12-24 20:49 ET as `~/.prop-edge/kalshi-prod.json` + `.pem`
    (600). The owner wants the Kalshi key only for faster crypto price reads, not for trading; its
    permissions (read-only or trading) are unknown. Never print or copy the secrets.
- **Before any real-money or account-touching step, ask the owner.** That includes
  creating API keys, placing orders (even on a demo environment), and paying for data.
- The owner's machine is in the US. Polymarket's international site blocks new US
  positions; Polymarket US is the tradable venue.

## 2. Current state

**Stopped 2027-01-01 ~02:26 ET** (owner: "leave the sports lines recorder running, but stop everything else, none of
them are profitable in the real world"): the 5 s crypto recorder (`crypto stop`), the fast recorder with its simulated
orders (`crypto fast stop`), the three-venue recorder (`crypto gem stop`) and the copy follower (its `STOP` file, left
in place, so remove it before any restart). Final figures are in the bullets below. **Still running:** sports lines (`lines`, process 27360), the sweep's leads (`leads`,
18002), the ESPN injury watcher (`research/injuries/watch.py`, 11197), the nightly NBA loop (`nightly.sh`, 64350) and
the owner's UI server (74653).

Working, verified on the 2026-12-22 NBA slate (3 games):

- `python3 run.py` serves a UI at http://127.0.0.1:8787 with **one tab per strategy the
  owner bets** (owner's request, 2026-12-23: the earlier six tabs were too cluttered):
  Disciplined parlays (`#disciplined`, default), Matchup parlays (`#matchup`, the owner's
  rule, below) and Sports lines (paper test) (`#lines`, the sports-lines recorder below; owner's request 2026-12-28
  ~00:35 ET, "put something in the UI that checks for it", though it is a test, not a strategy they bet; refreshes
  every 20 s). Removed 2027-01-01 (owner: "edit the UI so it removes everything that didn't work"): DraftKings
  parlays (`edge-parlay`), Single legs (`edge-singles`, with the leg detail), Crypto (paper test) and Crypto (fast
  recorder, with the simulated orders, the three-venue readings and the real-order list); that page is in git history
  (commit 4727b0c5), and the server's `/api/crypto`, `/api/crypto_fast`, `/api/crypto_gem` and `/api/ledger` still
  answer. The Matchup tab also lists how every team's top-usage player
  was checked that night and why he did or did not qualify. Each tab shows a
  one-paragraph rule, tonight's picks (the logged ones, or a preview at current prices
  until the loop logs them 45 minutes before the first tip), the record and past nights.
  Not shown, on purpose, but still logged and settled in the backend: `edge-singles`, `edge-parlay`, the
  `hit-rate-parlay` baseline, practice orders, the full market list, games/injuries and
  research (use the CLI, `data/` and `research/`). The ledger is settled when `/api/ledger` is read, and the nightly
  loop does not read it, so the page reads it once on load, unseen (`settleLedger`). The UI has no log button;
  logging is the loop's job. The six-tab UI is in git history (commit 73a21e0).
- **Disciplined 2-leg parlays** (owner's request, 2026-12-23; `bot/safe.py`, rule in §4): logged
  each night for Kalshi lines and Polymarket US lines side by side, scored from ESPN box
  scores, shown in the Disciplined parlays tab (tonight per venue, record, past nights). `trade loop paper` logs them with the other picks; `run.py safe` previews,
  `safe log` records, `settle` scores them. First night 2026-12-23, logged at 18:15 ET by a
  one-off background job (the loop running that night predates the code). Verified: 12 offline
  tests, tonight's preview on both venues, the API and headless screenshots of the tab.
- **The UI is NBA-only** (owner's request, 2026-12-22): the NFL toggle was removed until
  NFL has a priced feed. The server and CLI still accept `nfl`.
- `python3 run.py build nba` prints the top parlays; `log nba` records paper picks;
  `settle` scores both practice picks (ledger) and practice orders (`data/trade/paper.jsonl`)
  from Kalshi results; `trade …` is the execution CLI (`trade` alone lists its commands).
- The pipeline priced about 1,227 legs (887 tradable); 8 passed the bet rule and 33
  qualified for a resting bid. The average tradable leg was worth 6.5% less than its
  cost after fees.
- **Crypto paper test** (owner's request, 2026-12-24; `bot/crossfollow.py`, rule in §4): a separate
  detached recorder, `run.py crypto start|stop|status`, reads Kalshi's and Polymarket US's books for the
  current 15-minute up/down window every 5 s (BTC; ETH, SOL, XRP added 13:30 ET 2026-12-24) and paper-buys
  on Polymarket the side Kalshi favours
  when the mids differ by 5+ points. Started 2026-12-24 00:25 ET (process 98947 then); it runs until
  `crypto stop` or a reboot, and pauses while the Mac sleeps (it slept on battery 00:37–01:08 ET the first
  night, so delayed fills in those windows are missing). Restarted 02:19 ET (process 4586) so that a 404 from
  a window Polymarket has not listed yet (still missing up to 62 s after a window opened) no longer
  triggers the failure back-off. Verified: 6 offline tests, a 40 s live trial (one signal: Kalshi 94¢ vs
  Polymarket 87.5¢; Polymarket reached 95¢ ten seconds later), the API and a headless screenshot.
  First two hours: a signal in all 9 windows (the backtest implied 3–4 a day); 8 of them came 1–2 minutes
  into the window, soon after Polymarket listed it, with Polymarket's mid at 44–56¢ in 6 of the 8; 7 settled,
  5 won, +$12.84 on $70 at the signal price (app fee). Too few to mean anything.
  To 12:50 ET 12-24 (the Mac slept about 03:00–12:40, so those hours have 2–4% of their readings): 31
  signals, 30 settled, 20 won (Kalshi's prices expected 18.7), +$80.81 on $300 at the signal (app fee).
  One 08:25 trade from a single reading during a brief wake (Kalshi 53.5 vs Polymarket 16.5, bought at
  17¢) made +$43.90; without it +12.7%. Gaps 5–8 pts: 18 trades, −$0.56, bought-both-sides +1.4%;
  8+ pts: 12 trades, +$81.36, both sides +9.4% and positive in all 12 (Kalshi fee assumed 0.07, legs at
  the snapshot's prices). 28% of readings with 60–840 s left showed a 5+ pt gap, not only window starts.
  From about 12:55 to 13:24 ET 2026-12-24 two recorders ran at once: the owner's `crypto start` after the Mac
  woke passed the old "last read under 30 s ago" check. Both recorded the same two BTC signals at the same
  fills; follow.json kept one row each (checked), and those minutes' snapshot lines are doubled. `start`,
  `run` and `settle` now refuse while `data/crypto/PID` names a live recorder (`crossfollow.loop_pid`).
  Restarted 13:27 ET (process 13990) with four coins and a 5 s fill, and 13:50 ET (process 16162, paper only)
  with the real-money step built in and switched off (§4); no key exists and nothing has been sent.
  The Crypto tab shows profit by coin, all time from each coin's first trade (trades, won–lost, profit, return, Kalshi's
  expected return, return if bought 5/10/30/60 s later; owner's request 2026-12-24) and a coin filter for the
  reaction-time table and the signals. The numbers come from the server's `summary()`, so a UI server started before
  that change shows a "restart it" notice and no coin buttons (the owner's 13:04 server did: the filter seemed broken).
  First two windows with four coins (13:30–14:00 ET): 7 settled, 1 won where Kalshi's prices expected 3.0, −$50.67;
  the coins mostly bought the same side together (3 Ups lost in the 13:30 window), so they are not independent trades.
- **The 5 s recorder's Polymarket prices are stale (found 2026-12-24 ~21:00 ET).** Polymarket US serves REST books
  (`/v1/markets/{slug}/book` and `/bbo`, on gateway.polymarket.us and api.polymarket.us alike, signed or not) from a
  Cloudflare cache: `Cache-Control: public, max-age=30`, `cf-cache-status: HIT`, `Age` 2–25 s, `transactTime` as old.
  A 17 s old copy sat 8 points from the live book. Over the same 45 s (21:09–21:10 ET, four coins) the 5 s recorder
  saw a median gap of 11.0 pts and a 5+ pt gap in 30 of 37 readings; the live prices showed a median of 0.5 pts, at
  most 4, and none at 5+. So most of the paper test's gaps, and its profit, are cache artefacts, not prices anyone
  could trade; the delay results (gap gone within 5–30 s) are the cache refreshing. Do not go live on the 5 s
  recorder's signals. A **fast recorder** (`bot/crossfast.py`, rule in §4) reads live prices on both venues; started
  21:11 ET 2026-12-24 (process 46646), next to the 5 s one (kept running for comparison). Until 22:28 ET it polled
  Kalshi's REST book once a second: 9 trades, kept in `data/crypto_fast/follow_polled.json` (settled: 4 won, +$47.07,
  +52%, Kalshi-expected +9.7%; one BTC Down bought at 13¢ at 22:28 made +$60.20; without it −$13.13 on $80); in its first hour a 5+ pt gap was seen in 0.03% (SOL) to 0.4% (ETH) of
  readings, 25 of 26 lasting a single 1 s reading, with Polymarket's mid moving a median 7 pts toward Kalshi's within
  1 s and Kalshi's about 1 (so Kalshi leads, but Polymarket catches up within a second). Owner's request ~22:20 ET
  ("both Polymarket and Kalshi should show the live feed prices"): since 22:31 ET (process 52103) Kalshi comes from
  its order-book WebSocket too, the rule is checked every 0.05 s, fills are priced 0.1/0.25/0.5 s after the signal as
  well, and every gap is timed (`episodes.jsonl`). A 45 s trial at 22:28 ET: 5 BTC gaps, lasting 0.05–0.15 s, all
  ended by Polymarket's price moving to Kalshi's. From this Mac a public request reaches Polymarket's order host
  (Cloudflare, Newark) in ~25 ms warm and its back end in ~90 ms, so an order would arrive roughly 0.1–0.25 s after a
  gap opens; gaps shorter than that are probably out of reach. Too little data yet.
  Gap size tested ~22:45 ET (owner asked whether a smaller gap would help; §3 row "Same, by gap size, live feeds"):
  no. A smaller gap fires more often but is worth less even with an instant order, and every size is about break-even
  0.1 s late and negative 0.25 s late. The owner deposited $10 on Polymarket US at ~22:50 ET (`crypto check`:
  buying power $10.01, positions `{}`); a real-order test on the fast recorder (`bot/fastlive.py`, §4) was built.
  Owner's limits: "$0.20" a bet, "ONLY BET $1 total" (~23:00 ET); "only do 1 order per window, but we can use all 4
  coins", "ONLY DO 5 FILLED ORDERS FOR A TOTAL OF $1", purpose "to just get information" on whether the gap can be
  caught, with each order timed against the price, filled or not (~23:15 ET; gap kept at 5 pts). Dry run on live
  prices with a fake broker (23:34 ET, 2-pt gap, scratch folder): 2 orders out 0.002–0.003 s after the signal, the
  trace and timing records written. Switched on at 23:37 ET: three switches True, fast recorder restarted with
  `--live` (process 56622), starting balance $10.007 (`live_start.json`). First real order 23:40:39 ET: XRP Up,
  0.28 share, limit 67¢ (signal Kalshi 73.5 vs Polymarket 65.5); sent 0.008 s after the signal, POST round trip
  0.113 s, reply `{"id", "executions": [], "pending": false}`; not filled (state ORDER_STATE_EXPIRED, cumQuantity 0,
  balance unchanged, no position), cost $0. The status GET right after returned 404 "Order not found" (found by id
  at 23:42), so it was journaled unknown and counted in full until the 23:41:28 reconcile. On Polymarket's clock the
  book we acted on was stamped .903, the offer jumped 66→72¢ at 39.041 and our order was created at 39.083: 0.179 s
  from that book to our order, 0.042 s too late (our own estimate had said "first", because it timed the move by
  when the book reached us). Restarted 23:44 ET (process 57301) with the lookup retried on 404 and "order first?"
  judged on Polymarket's clock; the XRP timing record was corrected (appended line). Second order 23:47:06 BTC
  Down 0.27 at 70¢ (2,299 shares offered at 69¢; Polymarket's whole offer moved 69→81¢ within 0.03 s as received):
  expired, 0.073 s late; ETH and XRP signals later in that window were held back by the then per-window cap. Owner
  ~00:00 ET 12-25: "For the 1 order per window, I meant one order that actually gets filled. The window shouldn't be
  done if an order comes and it gets rejected": an unfilled order now leaves the window open and each new gap in it
  (any coin, the same coin too) tries again; attempt cap raised 20 → 100 and at most one attempt every 2 s per coin
  (added, flagged to the owner). Third order 00:04:19 ETH Down 0.30 at 38¢: expired, 0.026 s late. Restarted
  00:05 ET (process 58669). The CROSS_LIVE step (5 s recorder, stale prices) must stay off.
  To 00:43 ET 12-25: 25 orders sent (all four coins, most of them BTC retries in busy windows), 0 filled, $0 spent,
  every one late on Polymarket's clock by 0.001–0.161 s (median 0.074). `research/crypto/order_timing.py` compares our
  signal (Mac clock) with the moment Polymarket had no shares left at our limit (its clock): median 0.003 s *before*
  our signal, before it in 14 of 25 and before our send in 19 of 25; our order reached Polymarket 0.049–0.149 s after
  the signal. Polymarket's book reaches this Mac a median 0.048 s after its `transactTime` (at best 0.013 s; that
  minimum also bounds the Mac's clock to at most ~0.013 s ahead of Polymarket's), Kalshi's a few ms after `ts_ms`. So
  the sub-second gaps are mostly our Polymarket feed arriving ~0.05 s behind Kalshi's, not Polymarket's price lagging:
  both venues reprice within tens of ms of each other. A faster check (event-driven, ~0.025 s) or a closer server
  cannot get an order in before a price that moved before we saw the gap; a wider limit would only fill at the moved
  price. The paper "bought instantly" figures share the same stale Polymarket book, so they overstate what is reachable.
  First fill, order 28, 00:57:10 ET: XRP Up 0.32 at 59¢ (Kalshi 63.5, Polymarket mid 57.5, 41 shares offered at 59¢),
  ORDER_STATE_FILLED, `avgPx` 0.5900 (the YES price), principal $0.1888, `commissionsBasisPoints` "0" and
  `estimatedCommission` 0, yet the balance fell $0.1988 and the position's `cost` is $0.1990 (so a ~1¢ fee was charged,
  rounded up). Our order was created 0.116 s before the offer at 59¢ ran out (on Polymarket's clock); that gap lasted
  ~0.26 s, unusually long. `/v1/portfolio/positions` shows `netPosition` / `qtyBought` "0" for the 0.32 share (whole
  shares only, it seems). It lost (XRP finished Down; Kalshi had Up at 63.5% with 170 s left): −$0.20, so whether a
  fractional share pays out is still unchecked.
  Orders 31, 44 and 46 (01:12 XRP, 01:27 BTC and ETH) were created on Polymarket's clock 0.053–0.069 s *before* its
  feed's books stopped showing shares at our limit (BTC: 1,292 at 77¢ for a 78¢ order), yet each expired with nothing
  filled ~0.002 s after creation: Polymarket's engine had already pulled those offers, and its public feed went on
  showing them for at least that long. So the feed lags the engine as well as reaching us late, and a clock comparison
  can call an order "first" that was not; the outcome now decides (§4). To 01:27 ET: 50 orders, 1 filled.
  Owner ~01:35 ET: "let it keep running until 5 orders are filled": the 100-order backstop raised to 1,000 and the
  fast recorder restarted 01:38 ET (process 64301, `--live`; 51 orders, 1 filled, $0.20 counted, balance $9.81), with
  `caffeinate -i -w 64301` keeping the Mac from idle sleep (the Mac was on battery, 89%).
  First fill in detail: Kalshi's 63.5 was the end of a brief spike (56.5 one second later); XRP then sat on the line and
  closed at $0.8167 against $0.8168. Second fill, order 83, 02:10:11 ET: XRP Up 1.63 at 11¢ (Kalshi 14.5, Polymarket
  mid 9.5, 149 shares at 11¢, 288 s left), principal $0.1793, balance −$0.1993 (2¢ fee); the gap closed by Kalshi
  falling to 12.5 within 0.2 s; lost (closed $0.8168 against $0.8175). Both fills: XRP, gaps closed by Kalshi moving.
  By coin since the first order (`episodes.jsonl`): XRP's 5-pt gaps last longer (median 0.10 s vs 0.06; 0.15 s+ 27%
  vs 6–12% for BTC/ETH/SOL), so more of them are reachable; 2 of 2 fills on XRP would be ~5% by chance at its 18 of
  83 orders. To 02:17 ET: 2 of 5 filled, both lost, −$0.40 counted (−$0.3981 in balance), balance $9.61.
  Third fill, order 91, 02:25:06 ET: XRP Up 0.32 at 58¢ (Kalshi 62.5, Polymarket offer 57¢ moved to 58¢ within 0.05 s,
  15 shares stayed at 58¢ for 0.5 s, so the +1¢ limit caught them; ~294 s left), principal $0.1856, balance −$0.1956;
  lost (closed $0.8138 against $0.8168). Three fills, all XRP Up, all lost: Kalshi's prices expected 1.4 wins, all
  three losing ~12% by chance. −$0.5937 in balance ($9.41); $0.41 of the $1 left.
  The lid was closed at 03:20 ET (pmset: "Clamshell Sleep", on battery, 67%); `caffeinate -i` does not stop that, so
  from then the Mac slept with a few seconds of dark wake every ~15 min (both feeds drop and reconnect each time) and
  the test was paused (129 orders, 3 filled, by then). Fourth fill, 03:54:38 ET during one of those dark wakes: SOL
  Down 0.25 at 22¢ (limit 26¢, Polymarket's Down offer fell 25→22¢ as we sent), balance −$0.055 (no fee seen); a bad
  signal: Kalshi's link was dead after the wake, its SOL book 14.2 s old at 64.5 Up while the real price was ~75.5
  (seen once the feed reconnected), against a fresh Polymarket book at 76.5: a 12-pt "gap" that did not exist. It
  lost (SOL closed 62.0138 against 61.9037; the settle row estimates −$0.07 from Polymarket's `principal`, the balance
  says −$0.055). The three XRP fills had Kalshi books ≤ 0.01 s old. Kill file written 03:56, `books_current` added
  (§4, `config.CROSS_FAST` `stall_s` / `fresh_s` / `max_k_age_s`), fast recorder restarted 04:25 ET (process 71648,
  `--live`, kill file removed, `caffeinate -i -w 71648`). 4 of 5 filled, all lost, −$0.6487 in balance ($9.36); the
  caps count $0.79 (Down orders at their worst case), so the last $0.20 bet still fits. The paper trades after
  each wake (e.g. 03:54 XRP, "books last changed 14.16 s ago") came from the same stale books.
  Fifth fill, 04:26:13 ET (a later gap 1.5 s after a 2.8 s sleep; `books_current` passed: Kalshi book 0.01 s, Polymarket
  0.02 s old): SOL Up 0.23 at 81¢ (Kalshi 84.5, Polymarket mid 78.5, 57 shares at 81¢ when it arrived; the offer ran
  out 0.43 s after our order on Polymarket's clock), balance −$0.1863 (no fee seen); won (SOL closed 61.9218 against
  61.8158): +$0.23 credited, so a 0.23 share pays out in full. The test then stopped itself ("5 bets made"); switches
  off ~04:28 ET; fast recorder restarted paper only (process 71813, `caffeinate -i -w 71813`). The paper recorder does
  not call `settle_live`, so the last fill was journaled by hand (`fastlive.settle_live(rows)` on follow.json, read
  only). **Result:** 140 orders, 5 filled (XRP Up ×3, SOL Down, SOL Up), 1 won; balance $10.0069 → $9.4019, −$0.605
  (the settle rows say −$0.64: they count costs at the bound or Polymarket's `principal`). Kalshi's prices at the
  signals expected ~2.4 wins (taking ~24.5% for the stale SOL Down). Fees: ~1–2¢ on the XRP fills, none seen on the
  SOL ones.
  Net-loss run (owner ~13:50 ET; asked "Net loss" vs "Money bet" and "All four" vs "XRP and SOL only", chose the
  first of each): `CROSS_PROBE` `max_loss` 1.00 replaces the 5 fills and the $1 bet in all (`max_fills` 30 and
  `max_orders` 3000 stay as backstops, `max_total_cost` None); the room is the smaller of the journal's count
  (`fastlive.losses`: fills at the larger of the balance drop and shares × fill price + fee bound, unsettled ones as
  lost, less payouts) and the balance's, less orders on the wire, and a last bet is sized down to it (`min_stake`
  0.05). At the start: journal $0.625 lost (2¢ over the balance's $0.605 from the fee bounds), $0.375 left. Restarted
  14:00 ET (process 77924, `caffeinate -i -w 77924`), lid open, on battery 56%.
  ~14:02 ET the owner bet $1 on a parlay from the same account (position `crossd-6a809b5bcfd5bd9c`, 4 shares, cost
  $0.9880; balance −$0.988201): the bot counted it as its own loss ($1.59 of $1) and held every order back. Owner:
  "account for that": `fastlive.outside()` (`data/crypto_fast/outside.json`, `crypto fast outside AMOUNT [note]`)
  is added back in the balance's count and the floor, not in the journal's, so the owner's bets never give the test
  more room; recorded 0.988201, restarted 14:04 ET (process 78351), room $0.375 both ways. If the parlay wins, its
  payout raises the balance only; the journal's count still caps the test.
  Sixth fill, 14:10:32 ET: XRP Up 0.26 at 72¢ (Kalshi 75.5, Polymarket offer 71→72¢ within 0.1 s, shares at 72¢ for
  ~1 s; 268 s left), balance −$0.1972; lost (closed $0.8140 against $0.8143). 6 fills, 1 won; the test's loss $0.80
  by the balance, $0.82 by the journal; $0.18 left, so the next fill is the last, sized down to ~$0.17.
  Owner ~14:20 ET: "can you disable XRP" (for the last bet): `CROSS_PROBE["coins"]` = BTC/ETH/SOL (real orders only;
  the recorder still reads XRP on paper), restarted 14:20 ET (process 79448, `caffeinate -i -w 79448`). Told that XRP
  was the best coin on paper (§3), owner ~14:33 ET: "turn it back on for the last bets": all four again, restarted
  14:33 ET (process 80310, `caffeinate -i -w 80310`).
  Seventh fill, 14:39:33 ET: XRP Up 0.19 at 84¢ (sized down to the room; Kalshi 87.5, Polymarket mid 82.5, 58 shares
  at 84¢ for 2.9 s; 328 s left), balance −$0.1596 (no fee); won (closed $0.8149 against $0.8145), +$0.19. 7 fills,
  2 won. Journal: $0.80 lost, $0.198 left; the balance's count reads $0.04 left until Polymarket credits the payout
  (it was credited at 14:49:59, ~5 min after the close; balance $8.2469). Eighth fill, 14:56:34 ET: BTC Down 0.22 at
  19¢ (limit 20¢; Kalshi Up 76.5 vs Polymarket 82.0, 1,669 shares at 19¢; the gap closed by Kalshi moving within
  0.07 s), balance −$0.0418 (no fee; sized at the worst case 0.81 a share, so it cost far less than the room);
  lost (BTC closed 49,426.04 against 49,421.65). The first BTC fill in 188 orders. 8 fills, 2 won; the test's loss
  $0.81 by the balance, $0.85 by the journal; $0.15 left.
  Ninth fill, 15:09:49 ET: BTC Down 0.25 at 49¢ (limit 52¢; Kalshi Up 43.5 vs Polymarket 49.5, 312 s left; shares at
  our limit for 0.38 s, the gap closed by Kalshi moving within 0.06 s), cost $0.13 by the journal; won (BTC closed
  49,327.90 against 49,426.04), +$0.25 credited by 15:19 ET (balance $8.3226). 9 fills, 3 won, 196 orders; the test's
  loss $0.70 by the balance, $0.74 by the journal; $0.26 left. Orders were held back ("$0.99 ... used") between the
  close and the credit, because until then the balance's count still showed the stake as lost.
  Tenth fill, 15:37:25 ET: ETH Down 0.36 at 50¢ (Kalshi Up 46.0 vs Polymarket 51.0, 455 s left; the gap closed by
  Kalshi moving within 0.06 s), balance −$0.19 (~1¢ fee); lost (ETH closed 1,574.23 against 1,573.64). 10 fills,
  3 won; the test's loss $0.93 by both counts, balance $8.1326; $0.07 left, so orders are now sized to ~0.11 share.
  Eleventh fill, 15:49:43 ET: XRP Up 0.35 at 17¢ (sized to the room; Kalshi 20.5 vs Polymarket 15.5, 618 s left; shares
  at our limit for 0.67 s, the gap closed by Kalshi moving), balance −$0.0695 (1¢ fee); lost (XRP closed $0.8125
  against $0.8136). **End of the net-loss run:** $0.9956 of $1 used by the journal ($0.0044 left, under `min_stake`),
  $0.9556 by the balance ($10.0069 − $0.9882 outside − $8.0631); switches off 16:04 ET, fast recorder restarted paper
  only (process 87005, `caffeinate -i -w 87005`). **Whole test:** 215 orders, 11 filled, 3 won (Kalshi's prices at
  the signals expected 5.5 of the 10 settled before the last, ~7% chance of 3 or fewer; Polymarket's mids expected
  5.0, ~14%). At Kalshi's signal prices the 11 fills were worth $1.74 for $1.63 spent (+7%); at Polymarket's mids
  about $1.50 (−8%). On Polymarket's clock 94% of the 213 orders it timed were created after the shares at our
  limit had gone (median 0.08 s after). Of the 204 unfilled orders the gap closed by Polymarket moving in 183 (90%);
  of the 11 fills, by Kalshi moving in 7. Fees were 0–2¢ a fill (~5% of a $0.20 bet). Told the owner: not
  profitable from this Mac; a faster home PC would not help (the delay is the network and Polymarket's feed, not
  the computer); a server near the exchanges plus an event-driven check might save ~0.05 s, likely break-even at
  best against professional quoters (script: scratch `findings.py`, not saved).
- **Simulated orders** (owner's request ~16:20 ET 2026-12-25: "simulate buying exactly at the gap like we did with real
  money ... over the course of the next few days without real money"; `bot/fastsim.py`, rule in §4): on in the paper
  recorder since 16:32 ET (process 88836, `caffeinate -i -w 88836`; restarted 14:15 ET 12-28, process 18463, and 17:39 ET, process 27356, for the
  feed-delay check). Fill rule calibrated on the 215 real orders'
  traces (fills 16 of them: 10 of the 11 real fills and 6 that did not fill; 0.15 s would fill 29, 0.25 s 15). A 3-minute
  trial in a scratch folder before that saw one gap, which the plan skipped (best offer above the cap), as the real test
  would have. Paper trades split by chance and time left, and the venue comparison, are in §3.
  To 13:50 ET 12-28 (`crypto fast sim`): 581 tries, 144 filled (24.8%, against 5% for the 215 real orders, so the rule
  probably fills too easily), 143 settled, won 67 where Kalshi's prices expected 77.6 and Polymarket's 68.8: −$1.53,
  −6.2% at $0.20 a bet (+7.4% valued at Kalshi's chance, −5.0% for $10 at the same limit). The results followed
  Polymarket's price, not Kalshi's; some of those signals came from a Kalshi book running behind (below, three venues).
  Final, on current books only (12-28 14:15 ET to the stop, 01-01 02:25 ET): 709 tries, 129 filled (18.2%), 128
  settled, won 64 where Kalshi's prices expected 71.5 and Polymarket's 64.0: −$0.72, −3.4% at $0.20 a bet (+5.8% valued
  at Kalshi's chance, −7.2% for $10 at the same limit). The wins followed Polymarket's price again. Stopped.
- **Three venues: Gemini next to Kalshi and Polymarket** (owner's request ~16:40 ET 2026-12-25: arbitrage, following the
  leader with Gemini, and "is there enough liquidity"; ~16:50: "Do in depth research ... don't stop running"; told: no
  Gemini account is needed to research, its market data is public; trading there would need one and the owner's go).
  `bot/crossgem.py` (rule in §4) running since 16:47 ET (process 89820, `caffeinate -i -w 89820`, detached; restarted 14:15 ET 12-28, process 18465, and 17:39 ET, process 27358, for
  the feed-delay check), next to the
  fast recorder. A 40 s scratch trial first: all three feeds connected, 152 of 157 readings with all books current. First
  16 minutes and a week of settlements (§3): no usable arbitrage or follow-the-leader with Gemini. Its books are thin
  (median 1–6 shares at the best price on ETH/SOL/XRP, 11–110 on BTC, 3–5¢ spreads) and it settles on another index
  with its own strike: 30 of 2,660 past windows (1.1%) settled differently from Kalshi, and nearly every cheap
  Up-plus-Down pair between them sat on the side that loses both legs when that happens. The Kalshi–Polymarket pairs
  are the real test's sub-second gaps again, and would also need Kalshi orders (the owner keeps Kalshi to price reads).
  The fast tab shows it (the owner's UI server, process 92367 since 17:13 ET, has the section; a crash on a gap whose
  Gemini book had one side empty was fixed ~20:40 ET 12-25 and needs that server restarted).
  **Our Kalshi book falls behind at busy moments (found 2026-12-28 ~14:00 ET).** By 13:57 ET 12-28 `arbs.jsonl` held
  22,136 stretches (12-25 16:49 on), 1,182 of them Kalshi–Polymarket lasting 1 s+, worth $8,916 at their best: far more
  than the first 16 minutes. 119 of the 1,182 ($2,916) came while the recorder's Polymarket feed was over 1 s behind its
  `transactTime` (up to 24 s). For the 12 largest with Gemini nearer Polymarket, Kalshi's public trade prints during the
  stretch (`/markets/trades`, paged) sat at Polymarket's and Gemini's price in 11, while our Kalshi book was 5–20 pts
  off (e.g. 12-27 11:40:21 BTC: our Kalshi mid 0.555, Kalshi printed 465 trades at a median 0.36, Polymarket 0.415,
  Gemini 0.48); the fast recorder's own Kalshi connection showed the same stale 0.555 and 0.565 at two of them. So the
  long "arbitrage" stretches are mostly our Kalshi feed (or Polymarket's) running behind, not prices one could trade,
  and the same can make fast-recorder gaps (paper trades, simulated and real orders) that were not there. The old
  checks (feed spoke within 2 s, book changed within 2 s) pass during a backlog, because late messages keep arriving.
  Kalshi also closed this recorder's feed twice at 13:46 ET 12-28, just after the Mac woke ("WebSocket server delivery
  exceeded 15 seconds"). Fix, 14:15 ET 12-28 (§4 `books_current`): each feed measures how late it runs against the
  venue's own timestamps, and the fast, three-venue and sports-lines recorders use no book from a feed more than 0.5 s
  behind; all three restarted on it. A 40 s live probe just before (14:13 ET, scratch script): Kalshi's feed ran over
  0.5 s behind in 12% of readings (up to 1.6 s, all four coins at once, near a window's close, when Kalshi sent
  3,000–6,500 messages a second); Polymarket's never (at most 0.32 s). A second minute was on time throughout. The lag
  comes in bursts; whether from our pure-Python handling of Kalshi's busiest seconds or from Kalshi's side is not known.
  Past signals re-checked (`research/crypto/stale_kalshi_check.py`, output `stale_kalshi_check.json`; Kalshi's public
  prints within 1 s of each signal; "stale" = printed over 3 pts from our Kalshi mid and nearer Polymarket's, "real" =
  within 2 pts, the rest unclear; rough, since prints over 2 s spread a median 2.5 pts from any one mid): real orders
  82 of 215 stale, 62 real, 71 unclear (fills: 3 stale, 5 real, 3 unclear); simulated tries 201 of 596 stale, 241 real.
  Stale signals filled more often in the simulation (35% vs 23%: no real gap, so Polymarket's offer stayed put). Settled
  simulated fills: on real books 55, won 32 where Kalshi's prices expected 31.2, +2.7% ($0.25 on $9.59); on stale books
  ~70, won 22 where Kalshi expected 35.7, −24% (−$2.90 on $11.97); unclear 19, +47%. So the losses against Kalshi's
  prices came from stale Kalshi books; on current books the fills won about as Kalshi priced them, which is no edge
  after fees either (too few to say more). Told the owner (~17:30 ET 12-28, after "so it seems to be profitable"): not
  shown; +2.7% is $0.25 on 55 fills with a 90% range of −17% to +22%, the simulation fills about 3× as often as real
  orders did on current books (23% vs 5 of 62, 8%), and those 5 real fills won 2 (Kalshi expected ~3.2), −$0.41. The
  owner chose to keep collecting data; every simulated try since 14:15 ET 12-28 is on current books only.
  Correction 17:39 ET 12-28: as first built, a book's delay reading stayed until that book changed again, so a quiet
  book whose last change came late stayed refused while its feed was on time (it could block the sports-lines test's
  steam signal, Kalshi moving while Polymarket sits still); a reading now counts for `delay_hold_s` 5 s, and the three
  recorders were restarted on it. The Mac's clock was then within 0.004 s (`sntp`), so delays read true from then on.
- **Sweep of every Kalshi category, and copying Polymarket's top traders** (owner's request 2026-12-25 evening: "run the
  sweep across all Kalshi categories and do in depth research with specific sub agents tackling each individual thing",
  and "a subagent that simply just copies the top traders on Polymarket and follows their trades"; done as a paper test,
  the international site not being tradable from the US). Ten sub-agents, reads only, finished ~20:45 ET; one folder each
  in `research/sweep/` with a `RESULTS.md` and rerunnable scripts; headline numbers spot-checked by the main session
  against their output files, outside sources not re-read. No edge a taker can trade now; the leads are in §3. Two
  recorders came from it: `research/sweep/pinnacle_lag/record.py` (Christmas NBA/NFL games; finished 01:08 ET 12-26 and
  analysed, `analysis_full.txt`) and the copy follower (stopped 2027-01-01 02:26 ET; final
  `forward/summary.json`, 02:24 ET: 20,313 copies, 19,708 closed, −$19,422 on $201,400, −9.6%; the 6,468 closed copies
  of markets also on Polymarket US −$3,793)
  `research/sweep/copy_traders/forward.py` (process 253, paper, 20 wallets polled every 90 s; `forward.py report`, slow:
  it fetches prices for every open copy; `forward/summary.json` is rewritten as it runs; stop with `touch
  research/sweep/copy_traders/forward/STOP`). To 13:57 ET 12-28: 9,360 copies, 8,691 closed, −$9,279 on $88,873
  (−10.4%), copies a median 248 s after the leader's fill; the 2,171 closed copies of markets also on Polymarket US
  +$420. The owner had every recorder caffeinated (~19:00 ET 12-25) and took that off at ~21:35 ET. Some data files
  there are large (mentions `candles.jsonl` 46 MB, sports_other `data/` 155 MB); `.gitignore` keeps the caches and raw
  downloads out of git (they stay on disk).
- **Paper tests of the sweep's top three leads** (owner's request ~21:15 ET 2026-12-25: "set up paper tests on the top
  leads"; `bot/leads.py`, rule in §4): `run.py leads start|stop|status|run`, detached since 21:28 ET (process 18002;
  not caffeinated since ~21:35 ET, so it pauses while the Mac sleeps and an entry it reaches 20+ min late is missed). Kalshi public reads only, no key, nothing can send an order. First listing: 13 Rotten
  Tomatoes films waiting (first entry 12-28 10:00 ET, Pendulum), 4 already past their 7-day point, 83 college basketball
  games (first entry 12-28 11:00 ET), no Trump events open over Christmas. Verified: 10 offline tests and one live
  pricing pass on a scratch copy (Remain: 3 NO buys, 1,300–3,400 contracts at the ask). Rough time to a first read at
  today's listing rates: Rotten Tomatoes ~2 films a week, so 30–40 films in about 4 months; Trump events ~20 a month,
  50 in 2–3 months; college basketball ~30 qualifying games a week to the season's end in early April (~400), which
  still cannot separate a 2% edge on 1% losses from luck.
  At 13:50 ET 12-28: Rotten Tomatoes 1 film entered (2 NO buys), 4 missed, 12 waiting (next entry 01-04 10:00 ET);
  college basketball 8 games entered, 1 buy, 172 waiting; Trump mentions 0 events; nothing settled.
- **Sports lines, Kalshi against Polymarket US** (owner's request 2026-12-28 ~00:00 ET, after a video on "steam
  chasing" (Corbie, "Automated Ai Sports Betting", 2026-12-18; he sells the odds feed it recommends, says plain
  Pinnacle-following is crowded, shows no numbers for his own bot); `bot/linelag.py`, rule in §4): `run.py lines
  start|stop|status|run|list`, detached since 00:14 ET 12-28 (restarted 00:29 ET, process 94916, for the tab below, 14:15 ET, process 18467, and 17:39 ET, process 27360, for the feed-delay check; not
  caffeinated). Reads only, paper buys
  only; the feeds use the owner's keys for market data as the crypto recorders do. First listing: college basketball 11
  of 11 Polymarket US games in the next 30 h matched to Kalshi (Kalshi listed 26; the other 15 are against
  non-Division I schools Polymarket does not list), NBA 4 of 4; 74 lines (winner, 2 spreads, 2 totals a game). Every line
  had a live book on both venues within 6 s, prices a cent or two apart. Polymarket US refuses more than ~10
  subscriptions on one connection ("max subscriptions per connection reached"), so this recorder sends up to 100 markets
  a subscription. Verified: 14 offline tests, a 3-minute live run in a scratch folder (180 price changes, no paper buy).
  The Sports lines tab (`/api/lines`, `linelag.view`) shows whether the recorder is running and both feeds are up, the
  record (paper buys, how many still had the cheap price 0.5 s later, won–lost against Kalshi's expectation, return
  valued at Kalshi's price a minute later and at the result), the same by delay and by kind of signal ("steam", pre /
  live, time of day, edge, league and line type), the latest 40 paper buys and every watched line's prices now. Checked
  by headless screenshots on the live files (no paper buy yet) and on made-up trades; the owner restarted the UI server
  at 00:45 ET 12-28 (process 96292), which serves it.
  To 13:53 ET 12-28: 0 paper buys. Of 8,640 best-price changes the two venues' mids sat a median 0.5 pts apart (90th
  percentile 1.5, 99th 2.0); the best moment, after Polymarket's fee, was +0.8 pts for 1 share, against the 2 the rule
  needs. The Mac was asleep about 8.3 of the 13.4 h since 00:29 (127 pauses in `loop.log`), so overnight is thin.
  Expectation told to the owner: probably not profitable (prices usually agree within 1–3¢, Polymarket's books are thin,
  the crypto lags were out of reach), but quiet hours could leave a lag of seconds, which an order could reach.
- **Injury news and college basketball power ratings** (owner's request 2026-12-30 ~18:50 ET, "can you start both of
  these to see if they are profitable", after a video on AI sports betting; reads only, public data, nothing costs
  money). Injury news (`research/injuries/`, plan fixed in `PLAN.md` before any price was seen, §3): the NBA's official
  report is a PDF every 15 min, kept online with its S3 upload time, so the season was tested at once (6,955 reports
  parsed with the Mac's PDFKit through a small Swift tool, `bin/pdftext`); no edge, Kalshi moves before the report or
  within seconds of it. The ESPN feed has no history, so `research/injuries/watch.py` (detached since 19:57 ET 12-30,
  process 11197, not caffeinated; `watch.py status|stop`) records every ESPN injury change and each official report
  as posted; `forward_report.py` measures from ESPN's time once there are events. College basketball power ratings
  (`research/ncaamb_ratings/`): a sub-agent, plan in `PLAN.md` (ratings tuned on log-loss on training games, bet
  threshold the only choice made on returns, holdout run once, ~21:55 ET 12-30); no edge (§3): Kalshi's price beat
  the ratings in both seasons and in every group, and the low-attention games were where the model did worst. Main
  session recomputed Kalshi's Brier from the raw quote files with Kalshi's own results (4,857 / 0.1787 training,
  1,798 / 0.1638 holdout, as reported) and matched three holdout quotes to fresh Kalshi candles. No forward test.
- **Other markets researched 2026-12-24** (three sub-agents; scripts and results in `research/tennis/`,
  `research/weather/`, `research/crypto/`; their write-ups were not saved as files): see §3.
- **2026-12-22 results** (settled 2026-12-23; `settle` verified on real results): the 14
  practice picks lost $15.96 on $120. Singles won 5 of 8 (expected 5.4), −$6.99; best-value
  parlays 1 of 3, −$5.43; baseline parlays 2 of 3, −$3.54. Two rungs on Caleb Martin lost
  together (−$17.51), and the largest stake (83¢ leg, $15) lost. The 8 practice orders
  placed an hour later by the same rule made +$12.82; the 3 resting bids never filled.
  One night: noise. What it changed is in §3 and §4.
- **2026-12-23 results** (settled 2026-12-24 12:49 ET): disciplined parlays Kalshi 1 of 3 (−$17.82),
  Polymarket US 2 of 3 (−$7.14); 9 of 11 distinct legs hit. Misses: Jokic 15+ points (14 in 30 minutes;
  DEN, the underdog, won by 22; the leg was on both venues' lists, so it lost two parlays) and Garland 1+
  threes (played 8 minutes, reason not checked). Matchup parlay won (+$0.92), its two singles +$1.18.
  edge-singles 4 of 12 (fair expected 7.2), −$47.40; edge-parlay 0 of 3, −$15; hit-rate-parlay 3 of 3,
  +$2.19. The 12 practice orders sent before the floor (9–27¢, incl. Jokic under 15 points) won 4 (fair
  expected 2.6), +$55.52 on $48.48. One night.
- The 15 picks logged at 2:24 AM on 2026-12-23 (17 h before tip) were removed at the
  owner's request; backup in `data/ledger.backup-2026-12-23.json`. Picks are now logged
  by `trade loop paper` 45 minutes before the first tip.
- **2026-12-23 slate:** the loop started at 02:49 ET had died with its session by 15:14;
  it was restarted at 15:14 ET, then at 17:40 and 17:46 ET for the price floor, detached
  (`nohup`, log `data/loop.log`), so it survives the agent session; it also logs the
  disciplined parlays. Practice orders sent before 17:40 (up to the $50 day limit) predate
  the floor. If no 2026-12-23 rows are in `data/ledger.json` and `data/safe_parlays.json`
  after tip, it did not run.
- **12-24 and 12-25 were not logged:** the loop stops after each day's last tip (it last ran 12-23) and nothing
  restarted it; 12-24 had no NBA games. Christmas (5 games) was rebuilt afterwards (owner's request 2026-12-26) by
  `research/rebuild_parlays.py 20261225` into `data/rebuilt_parlays_20261225.json` (rows marked `rebuilt`), not into
  the live files: same rules and choice code at 11:15 ET, Kalshi prices from 1-minute candles, Polymarket's from its
  hourly price history at the best ask (no depth, so no ~12-contract book walk), spreads from `nba_box.json`, today's
  rosters and no injury-tag check. Disciplined: Kalshi 3 of 3 won (+$6.54 on $30), Polymarket US 2 of 3 (−$6.30; Bam
  Adebayo 20+ PRA had 19); every leg priced at 90¢. Matchup: no leg (no top-usage player faced a bottom-5 defence at
  his position, except SGA, whose lowest Polymarket PRA line, 30+, he cleared in 25 of 29 games). DraftKings parlays
  and singles cannot be rebuilt (no DraftKings prices from that morning).
- **Nightly wrapper** (2026-12-26 19:58 ET; restarted 12-27 11:39 ET, process 64350, after `trade loop`'s waits were changed to wall-clock steps of 60 s (`cli._sleep`): a single 30-minute `time.sleep` stops counting while the Mac sleeps, and on 12-27 it had printed nothing for 3.5 h of on-and-off sleep): `nightly.sh`, detached (`nohup ./nightly.sh >>
  data/loop.log 2>&1 &`), runs `trade loop paper --every 10` and, when it finishes after the last tip, starts it
  again at 08:00 the next morning (restarts a crashed loop after 5 min); `data/NIGHTLY_PID`, stop with `touch
  data/NIGHTLY_STOP` and kill the loop. Not launchd: a reboot ends it. Its first run came after 12-26's first tip, so
  that night's 15 practice picks were logged at 19:58 ET, 2 minutes before two of the three remaining games, and the
  disciplined parlays logged none (only MEM @ LAC was 15+ minutes from tip, and legs must come from two games).

Not working or not verified:

- **NFL is not priced.** ESPN's feed lists NFL prop lines with no prices, so
  `fair.build_ladders` returns nothing and the slate has zero legs (a warning is shown).
- The UI was checked only by headless screenshots (all three tabs on the 2026-12-23 slate,
  and a 520px-wide view). Clicking a leg to expand it was not exercised in a real browser.
- Tests: `tests/` (unittest, 180 tests, no network) cover feed delays (both feeds' measurement from the venues'
  timestamps, the refusal in `books_current`, and no signal from a late feed in each of the fast, three-venue and
  sports-lines loops), the sports-lines recorder (name and game matching, line pairing and flips, prices in Polymarket's terms, the rule, fills at the limit, settling through a flip, grouped Polymarket subscriptions, pong liveness, a loop with fake feeds, no order code), the sweep's paper tests (prices, the three rules, entry timing and missed entries, settling and resting fills, a loop with a fake clock, no order code), the three-venue recorder and its report (Gemini's feed and book merge, quotes, the arbitrage walk, gaps and arbitrage in a loop with fake feeds), the simulated orders, the crypto paper test's books, the fast recorder (read-only guards, both feeds' subscriptions, Kalshi book upkeep from snapshots and deltas, sequence gaps, WebSocket frames, sub-second fills, loop runs with fake feeds incl. gap timing, the same-window comparison, the real-order hook), the real-order test (switches, worst-case $0.20 plan for Up and Down, 5-fill and $1 caps incl. orders in flight, 1 filled a window across coins with later gaps retrying, 2 s per coin, balance check and floor, sent once, journal, timing trace filled and unfilled, settle, kept-open connection), rule, delayed fills and scoring, the late-window track, matchup-parlay line and parlay choice, usage and defence ranks, disciplined-parlay choice, fees and settlement, order planning, risk limits,
  the journal, paper cycles, practice-pick limits, order settlement, both venue clients' request format and signing, credential
  checks, Polymarket matching and venue routing. Nothing else is tested.
- **Execution layer** (`bot/trade/`, `python3 run.py trade …`): plan → risk check → send →
  journal, identical for paper, Kalshi demo and live. Verified only in paper mode and
  against fake transports. No request has been sent to an authenticated endpoint, so the
  venue clients' field names come from the docs alone (read 2026-12-22, see §7). One paper
  cycle ran on 2026-12-22 (8 takes filled, 3 resting bids) in `data/trade/paper.jsonl`;
  `run.py settle` now scores practice orders too (`bot/trade/settle.py`).
- **Polymarket US prices** are attached to every leg (`alt.polymarket_us`); 1,247 of 1,255
  legs matched on 2026-12-22. Median ask difference vs Kalshi 0¢. Shown in the UI's leg
  detail and as a tag when cheaper. Routing orders there is off by default.

## 3. Evidence (why the strategy is what it is)

Own measurements (scripts and numbers in `research/`; `/api/research` still serves `findings.json`, no longer shown in the UI):

| Finding | Number | Sample |
|---|---|---|
| Buy YES at the pre-game ask, price 65–99¢ | −0.4% to −1.0% after fees; 95% ranges span zero | 12,267 Kalshi NBA points markets, 57 game days (2026-10-27 to 12-21) |
| Buy NO at the ask, price 65–99¢ | −2.1% to −5.4% | same |
| Buy YES with a resting bid at the best bid | +2.4% to +3.6% (best case: assumes every order fills, no adverse selection) | same |
| Kalshi mid price calibration | within ~2 points of realised frequency in every band | same |
| Cross-game parlay price vs product of leg mids / asks | median +2.1% / −1.7% | 45 live combos, one 30-minute window |
| DraftKings milestone vig vs Kalshi mid | ~3.3 probability points, 2.3 on longshots, ~4 on heavy favourites | 589 rungs, one slate |
| Kalshi vs DraftKings no-vig on liquid rungs | within about 1¢ | spot check, one game |
| DraftKings fair vs Kalshi mid as a predictor | Brier 0.1686 vs 0.1681: no better | 633 YES rungs, 184 player-stats, 2026-12-22, last snapshot ~5 PM ET |
| Where they disagreed by ≥ 3 points | results sat closer to Kalshi both ways (fair above: hit 48% vs Kalshi 49%, fair 53%; fair below: hit 40% vs Kalshi 32%, fair 28%) | 31 + 25 rungs, one night, correlated within players |
| Gap closing on flagged legs, ~70 min | Kalshi ask +0.3¢, DraftKings fair −0.6¢ | 13 legs, 2026-12-22 |
| Bet-rule legs, 1 contract each, at first / last snapshot | won 7 of 13 (fair expected 7.7), −3.9%; 8 of 17 (8.5), −0.4%; 90% ranges about ±45% | 2026-12-22 |

**Owner's matchup rule** (proposed 2026-12-23; `research/backtest_matchup.py`, 4,991 quoted
Kalshi PRA rungs of 25+ mpg players, 2026-10-26 to 12-22, last hourly quote before tip,
spread ≤ 6¢, taker at the ask; usage % and defence-vs-position rebuilt as of each morning
from ESPN box scores with Basketball-Reference positions):

| Finding | Number |
|---|---|
| Rule as stated (team's top-usage player, bottom-5 position defence, alt PRA line cleared in ≥ 90% of season and h2h games) | 0 legs: Kalshi's PRA ladder starts above a star's 90% line on 94% of nights (median 5 PRA above) |
| Lines cleared in ≥ 90% of season games, any 25+ mpg player | history 94%, hit 83%, ask 79%; ROI +3.5% [−3.6%, +9.7%], n = 165 |
| Season hit rate minus ask, five buckets | no relation to results; lines with history ≥ ask + 20 pts hit 44% at a 47% ask |
| Head-to-head (this + last season, median 3 games) | none: cleared in every h2h game (2+) → hit 64.0% at a 64.3% ask |
| Team top-usage player by opponent's position defence | bottom 5 +2.1%, 6–10 +0.9%, middle −9.2%, top 5 −22.5% [−42%, −2%]; same order in both halves of the sample; not seen across all players |
| Top-usage + bottom-10 defence + history ≥ ask + 10 pts | +19.9% [−7%, +42%], n = 66, but −1.6% through November and +30% in December: found after looking, not stable |

Usage % from box scores matches Basketball-Reference to a median 0.2 points (211 players).

**High-probability legs and parlays** (`research/high_prob.py`, output in
`research/high_prob_results.txt`; 93,542 legs, both sides, PTS/REB/AST/3PM/PRA, 47 nights
2026-11-04 to 12-22, last hourly quote before tip, spread ≤ 6¢, taker at the ask):

| Finding | Number |
|---|---|
| YES 80–99¢ by 5¢ band | −0.2% to −1.4%; every 95% range spans zero (e.g. 90–95¢: won 91.1% at 91.7%) |
| NO 80–99¢ | −2.0% to −3.2%, ranges exclude zero (95–99¢: won 94.5% at 96.7%) |
| Why 85–98¢ legs lose | ordinary variance: 6% of losses came with < 75% of usual minutes vs 8% of wins. Worse than average: back-to-back (−3.4%), < 28 mpg (−2.7%), non-starters, 10+ spreads; none of the splits is profitable |
| Cross-game parlays, YES legs 90–98¢ | 2/3/4 legs: won 89/84/80% at 91/87/84%: −2.8/−4.8/−6.3% |
| Same, starters, spread < 10, not back-to-back | −0.7% [−5%, +4%] / −2.6% / −6.2% |
| Parlays of unders 90–98¢ | −3.3/−6.0/−8.7% |
| Same-game pairs of 85–98¢ legs | win together as often as independent legs (teammates' overs 84.9% vs 84.5%): no correlation to exploit or avoid |

Parlay price assumed = product of leg asks with one taker fee; Polymarket combos are
priced on their own book with a different fee formula, not measured.

**Hit streaks** (`research/streaks.py`, output `research/streaks_results.txt`; 101,924 legs,
52 nights; streak = consecutive games played before the date clearing the exact line, a
missed game neither extends nor breaks it): longer streaks win more but are priced up by
the same amount, so won − price sits 0 to −2 points in every price band (streak 10+ at
85–98¢: won 92.0% at 93.1%, −1.6%; YES streak 5+ at 70–85¢: +0.5% [−2.0%, +2.7%], the best
of 49 cuts). Fading streaks loses (−14% on the < 70¢ side). Streak parlays: 5+ at 85–98¢
2 legs −1.7%, 3 legs −2.7%; 10+ any price −3.8% / −5.9%. Same-game streak pairs win together
exactly as often as independent legs (teammates 83.6% vs 83.6%).

**Other markets** (2026-12-24, sub-agents, measured from Kalshi public data; spot-checked against their
output files by the main session; outside sources not re-read):

| Market | Finding | Sample |
|---|---|---|
| Tennis (ATP/WTA/Challenger/ITF match winners) | 98–99% of volume is in-play; pre-match taker 70–98¢ −0.6% to −0.9%, < 30¢ −14% to −23%; mid within 2 pts; Kalshi within ~1¢ of Pinnacle de-vigged | ~11,000 matches, 2026-10-27 to 12-23 |
| Tennis resting bids | +2–3% if every bid filled; bids a later trade printed at or through lost −2.8% / −7.3%; unfilled ones would have won +4.7% (adverse selection) | 1,200 Challenger/ITF bids |
| Weather daily highs (9 cities) | YES at ask −7% to −9% (2–10¢ brackets −32% to −45%), NO −2% to −4%; market-implied forecast error 1.15°F vs NBM 1.73°F; model-vs-market trades −10% to −15%; resting bids +2–5% assumed filled, −1% to −8% counting printed-through fills | 1,026 city-days, Sep–Dec 2026 |
| Weather afternoon | buying the bracket holding the running high at 3–4 PM: +9% [+3, +13] with 1-minute ASOS archive data, but about 0 with free real-time feeds (whole °C) | 456 / 301 days |
| Crypto 15-minute up/down (Kalshi) | mid within 1.5 pts; taker −2% to −5%; resting bids −2% to −4%; a spot-price model predicted worse than Kalshi; Kalshi moves ~1 s ahead of Coinbase prints | ~3,240 windows per coin, 35 days |
| Polymarket US following Kalshi (BTC 15m) | buy on Polymarket the side Kalshi favours when mids differ 5+ pts: +24% [+5, +41] same minute, +17% [−1, +35] a minute later; the minute alignment of the two histories moved the median gap 10 / 7 / 1 pts, so it may be an artefact. Being tested live (`bot/crossfollow.py`) | n = 102, 24 days |
| Same, by time in the window (`research/crypto/time_in_window.py`, live 5 s readings replayed, first qualifying reading in each stretch, $10 walked book, app fee) | minutes 1-3 / 3-6 / 6-9 / 9-12 / 12-14: −18% / −3% / −1% / +13% / −16%, every 90% range spans zero (about ±30 pts); no stretch better. Wins 99 of 183 vs 108 Kalshi's prices expected and 93 Polymarket's: BTC 66 vs 65.8 / 57.2 (Kalshi right), ETH+SOL+XRP 33 vs 42.2 / 35.9 (Polymarket right or worse; 8 windows, one afternoon) | 79 settled windows, 41 close times, 2026-12-24 00:30–15:30 ET; stretches and coins overlap |
| Same, by gap size, live feeds (scratch scripts, not saved: every 0.05 s from both WebSockets; entry = the rule at that size starts firing; a $10 buy valued at Kalshi's mid at the moment of buying, API fee; "limit" = immediate-or-cancel at the entry's best offer + 1¢, unfilled = $0) | 2 / 3 / 4 / 5+ pts: entries 142 / 44 / 19 / 7 in 12 min; gap lasted median 0.11 / 0.08 / 0.06 / 0.05 s (0.25 s+: 22 / 0 / 0 / 0%); worth +$0.06 / +0.33 / +0.58 / +0.76 per $10 if bought instantly; limit order 0.1 s late −$0.09 / +0.01 / 0.00 / −0.06 per signal (filled 68 / 45 / 47 / 57%), 0.25 s late −$0.15 / −0.05 / −0.07 / −0.15 (filled orders −$0.17 to −0.26). On the 78 min of once-a-second readings (21:11–22:28): instant +$0.19 / +0.76 / +1.56 / +2.41, 1 s late −$0.11 / −0.06 / −0.02 / −0.01 per signal, filled orders −$0.06 to −0.20 | 12 min 22:44–22:56 ET and 78 min, 2026-12-24, four coins; Christmas Eve night |
| Same, fast recorder's paper trades by coin and delay (`research/crypto/paper_by_coin.py`; first signal per coin per window, 5-pt rule, $10 walked book, API fee; 1 stale-book signal left out) | wins 56 vs Kalshi-expected 54.5 and Polymarket-expected 47.8; bought at the signal +9%, 0.1 s later −2%, 0.25 s −4% [90%: −20%, +12%], 0.5–1 s −1 to −2%; the average price paid rose 46.6¢ → 52.1¢ within 0.1 s, and the gap still held in 23% of trades at 0.1 s, 13% at 0.25 s. By coin at 0.25 s: BTC +2%, ETH −9%, SOL −22%, XRP +10% (XRP the best on paper; each range spans zero). Real orders on the same rule (§2): 7 of 159 filled, 1 of 6 settled won where Kalshi's prices expected ~3.2 (≤ 1 win ~5% by chance): the orders that fill are the ones Polymarket's traders did not follow | 104 trades, 22:31 ET 2026-12-24 to 14:15 ET 12-25 (Mac asleep ~03:20–13:50), four coins |
| Same, per coin: book quality and who closes a gap (`research/crypto/coin_quality.py`) | Polymarket shares at its best price, median: BTC 251, ETH 16, SOL 8, XRP 10; Polymarket spread 1¢ (XRP 3¢); rule fires on 31 / 20 / 11 / 6% of readings. In the 30 s after a qualifying reading Polymarket's mid moved 9–13 pts toward Kalshi's and Kalshi's ~0 toward Polymarket's on all four coins: Kalshi leads on each | readings since 13:30 ET 2026-12-24, 8–9 windows per coin; readings within a window are autocorrelated |
| Same, by Kalshi's chance for the side bought and time left (`research/crypto/paper_by_chance.py`; owner's question 2026-12-25 whether the losers were mostly long shots, coin flips and early bets; same trades and return as the row above) | bought 0.25 s late: under 30% −36%, 30–45% −12%, 45–55% +20%, 55–70% +6%, 70%+ +9% [90%: −5%, +22%]; 10–14 min left +4%, 5–10 min +5%, last 1–5 min −19% (late was worst). Valued at Kalshi's own price instead of the outcome, the same 0.25 s fills were worth −5% (under 45%), −3 to −4% (45–70%) and about 0% (70%+, +0.5% at the fill, −0.8% 10 s later): the 45–70% profit was luck (45–55%: 15 won vs 12.3 expected) and favourites are bought at about fair once the gap has closed. Skipping long shots removes the worst trades but leaves no measured edge | 128 settled paper trades, 22:31 ET 2026-12-24 to 16:00 ET 12-25; five price buckets, cut after looking |
| Same, which venue prices better (`research/crypto/who_prices_better.py`; owner's question 2026-12-25; one fresh reading a minute per window, 1-14 min left, both spreads ≤ 3¢, live feeds) | mids apart median 0.5 pts, 2+ pts in 9% of readings, 5+ in 1.3%. Brier against Kalshi's result: Kalshi 0.1694, Polymarket 0.1698, difference +0.0004 [90%: −0.0003, +0.0011], the same on every coin. Where the mids were 2+ / 3+ pts apart Kalshi's was nearer the result 129 of 194 / 48 of 71 times, but the Brier ranges span zero, and such gaps are mostly our Polymarket feed ~0.05 s behind (§2). Shares at the best price, median, Kalshi vs Polymarket: BTC 3,354 vs 168, ETH 600 vs 17, SOL 251 vs 6, XRP 190 vs 4; spreads 1¢ on both (XRP 2¢ on Polymarket). Kalshi is the deeper market and the steadier reference; at the same moment the two price about the same | 2,050 readings, 267 settled windows (some from brief wakes while the Mac slept), 2026-12-24 21:11 ET to 12-25 16:30 ET |
| Gemini against Kalshi, settlement (`research/crypto/gem_settle.py`; both venues' public records) | 30 of 2,660 windows (1.1%) settled differently: BTC 0.3%, ETH 0.9%, SOL 1.1%, XRP 2.3%. Strikes apart, median: 0.4 / 1.0 / 0.7 / 1.3 bp (BTC ~$2); Gemini's lower in 52% / 68% / 72% / 80% of windows. By how far the coin ended from Kalshi's strike: under 0.5 bp 32% differed (17 of 53), 0.5–1 bp 18%, 1–2 bp 5%, 2–5 bp 0.4%, 5+ bp 0 of 2,181. 12 of the 30 from the strikes alone (Kalshi's final against Gemini's strike gives Gemini's result), 18 from the two indexes' finals (median 0.75 bp apart, 90th percentile 2.1). Volume a window, median: Kalshi 5.1M (BTC) / 209k / 119k / 161k contracts; Gemini 294 / 25 / 20 / 25 (its `volume`, units not stated), no Gemini trade in 6% / 13% / 19% / 11% of windows | 2,660 windows, 2026-12-18 16:45 to 12-25 17:00 ET, four coins |
| Three venues live (`bot/crossgem.py`, `bot/gemreport.py`) | Shares at the best price, median (Up / Down offer): Gemini BTC 101 / 50, ETH 6 / 1, SOL 5 / 5, XRP 5 / 1 at 3–5¢ spreads; Kalshi 315–4,700 at 1¢; Polymarket 4–590 at 1–2¢. Gemini's feed arrives 0.014 s after its stamp (Polymarket's 0.053 s). Mids apart, median: Kalshi–Polymarket 0.4 pts, Kalshi–Gemini 0.5, Gemini–Polymarket 0.5; 5-pt gaps an hour 26.5 / 1.0 / 2.9, median 0.06 s, none 0.25 s+. Up + Down under $1 after both fees: Kalshi–Polymarket 90 stretches, median 0.06 s, none 1 s+ ($0 lasting 1 s+; the real test's gaps). Up on Kalshi + Down on Gemini 186, median edge 0.18¢ a pair, 5 shares at the top, $2.06 in all; Up on Gemini + Down on Kalshi 7, $6.97, $6.97 of it in the 17:00 BTC window: $4.15 from a 0.06 s stretch and $2.13 from the only one lasting 1 s+ (1.2 s), Up at 1¢ on Gemini + Down at 98.7¢ on Kalshi, 0.14¢ a pair on ~1,500 pairs (~$1,500 tied up for 2 minutes). Of the Gemini pairs' $10.02, $9.99 came in windows where the Up venue's strike was the higher one, which is when the pair pays nothing if the coin ends between the strikes: priced settlement risk, not a free pair. Following the leader with Gemini: 1–3 gaps a pair, 1–16 shares at Gemini's price, too few to read | 16 min, 16:47–17:03 ET 2026-12-25 (0.26 h a coin, 8 windows) |


**Kalshi category sweep** (2026-12-25, ten sub-agents, `research/sweep/{folder}/RESULTS.md`; settled markets, quotes from
hourly or 1-minute candles, taker at the ask with the fee, spread ≤ 6¢; 90% ranges resample whole events or days; most
"leads" were found after looking and are not proven):

| Area (folder) | Finding | Lead, not proven | Sample |
|---|---|---|---|
| Main sports leagues (`sports_lines`) | Mid calibrated everywhere; game winners at the ask −3.1% to −4.5%; NFL props −4.3% YES / −2.9% NO; 19 of 1,234 taker cells stood out, about chance | NCAAMB moneyline favourites at 95–99¢, 1 h before tip: won 99.2%, +2.2% [+1.3, +3.0], halves +1.4 / +2.9; isolated | 260 games for the lead; start times from ESPN (Kalshi's are start + 3 h, NCAAF wrong for about a third) |
| Other sports (`sports_other`) | YES 2–10¢ −34%, 10–20¢ −21%, 20–70¢ −5 to −9%; favourites 80¢+ in match winners +0.5% [−0.6, +1.6]; futures no better; UFC "goes the distance" YES +43% Nov–Dec (63 fights) but 187 of 472 vs 187.0 implied Jan–Oct (−5.8%); NCAAW spread NO 70–80¢ +19% on 35 games, then −1.1% on 129 | market-making in wide books (esports, tennis doubles, cricket): +2–6% only if every bid filled; ~$400–700 within 2¢ | 212 series, 238,498 markets settled 2026-11-01 to 12-25, 13,376 events quoted |
| Finance and commodities (`finance`) | Coin-flip prices −3.5% (gold) to −9.8% (EUR/USD); a volatility model never beat Kalshi (Kalshi clearly better in 66 of 118, the model in 0); resting bids lost in every series (−1 to −32%) counting fills | S&P / Nasdaq hourly favourites 2–4 pts too high: 70–90¢ bought 3–10 min before lost 8–10%, both sides and halves; the cheap side +7.6 to +14.4%, mostly spanning zero | 17 series, 2026-11-01 to 12-25 |
| Politics, economics, long-dated (`long_dated`) | 2–20¢ −29% to −88%; favourites 80–99¢ −1.7 to +0.5%; 90–99¢ held to settlement −0.3% at 1–7 d, +0.2% at 30 d (~2%/yr, under Kalshi's 3.65% interest), failing as often as priced; CPI, gas, approval fair; jobs favourites −5.8% [−10.9, −0.0] at 1 h; Fed 0 failures in 24 meetings (too few) | election favourites 95–98¢ 1–7 d before the vote: 0 of 477 failed in the 2026 midterms (~+3%), one draw (90% upper bound on the failure rate 12% vs 1.8% break-even) | 7,599 of 37,692 settled markets, 192 series, 2021-07 to 2026-12-25 |
| Entertainment (`entertainment`) | No edge at the ask outside Rotten Tomatoes; long shots −50 to −70%; Kalshi's RT ladder beat the archived Tomatometer at the same hour (mean error 2.45 vs 3.82 pts; Brier 0.136 vs 0.170); a model on the archived score −4 to +3% | RT 7 days before close (usually before reviews): ladder median +3.7 / +3.8 pts above the final (2026 / 2024–25); NO on 45–80¢ strikes +33% [+16, +51] (163 films), 2024–25 held out +27% [+3, +52] (85); with no score public yet +47% (21), with one −26% (16); lumpy (71 of 163 films lost everything, 72 doubled); band and horizon chosen after looking | 2,681 cells; 92 films with 538 Wayback readings; films 2024–26 |
| Mentions (`mentions`) | YES settled 3.7 pts below the mid; YES at the ask −12.1% [−15.7, −8.8], 2–20¢ −42%; NO at the ask +2.5% [−0.6, +5.9]; earlier hit rates and Trump transcripts predicted worse than Kalshi (Brier 0.208 / 0.264 vs 0.161); insider risk (a CEO read the words out, Oct 2025) | Trump live events, NO 1 h before the start: +6.8% [+0.4, +13.5] (127 events); NO 80–99¢ +7.0% [+4.3, +9.8] (53); resting NO bids that a later trade went through +10.4% [+4.6, +17.7] (94% were); 2026-Q3 −1%, speeches −2.6%; ~500 contracts a market in the hour before | 62,110 settled markets, 3,242 priced from 1-min candles, May 2025 to Dec 2026 |
| Weather (`weather`) | No free real-time source is precise enough (5-min feeds whole °C; METAR exact °F but hourly, ~3 min late); the afternoon bracket rule with free data −0.9% [−3.9, +2.3] (n 703) vs +9.3% with the archive; Kalshi priced a bracket dead 52 min before free feeds showed it, in 99% of cases | the DSM race (+18–21% within 1 min, about once per 35 city-days) needs NWWS-OI (free registration, the owner's decision); KXRAIN NO 30–45¢ +29.8% (n 90), 1 of ~240 cells, thin | 1,115 city-days, 2026-08-31 to 12-25, plus 80 min of live polling |
| Venue payments (`venue_rules`) | Kalshi liquidity incentive: ~$163k a day across 8,021 markets, retail qualifies, daily payouts from 2026-12-31 to 2027-06-01; posting at the top earns ~1% a day of collateral before fills and about break-even to −2% a day after; Kalshi pays 3.65%/yr on cash and positions; Polymarket US rebates and LP programs out of reach at our size, API taker rebate ends 12-31; Kalshi's 0.0175 maker coefficient and tiers unverified | 1–5¢ bids in thinly contested markets (+70% to −27% a day by queue position, which public data do not show): paper only, with a queue model; live would mean trading on Kalshi | programs since 2025-09 |
| Kalshi vs Pinnacle (`pinnacle_lag`, live) | Pinnacle's keyless guest API is a Cloudflare copy up to 15 min old (`max-age=905`); before tip the venues agree to ~1¢; in play Kalshi matched each fresh Pinnacle copy within 0–15 s; buying on Kalshi after a 2+ pt Pinnacle move lost 3–9% at the mid 5 min later | none: over the full night, when Pinnacle moved 2+ pts in play Kalshi had already made a median 98% of the move; the same buy lost 3.3% / 4.9% at the mid 1 / 5 min later (moneyline, 51 moves); the apparent 30 s lag on spreads and totals is Kalshi's series list running ~30 s behind its own book | 5 Christmas games (3 NBA, 2 NFL), 160 Pinnacle copies, to 01:08 ET 12-26 (`analysis_full.txt`) |
| Copying Polymarket's top traders (`copy_traders`) | Leaders chosen from the 30 days before 2026-11-13, new positions copied for 5 weeks, $10 each, 30 s after their fill with the taker fee: top 20 by profit −5.4% [−12.8, +3.9], by volume −0.6%, by win rate −1.3% (89% of their buys 99¢ just before settlement), 40 random −11.7%; the top 20 by profit made $20.6M before and lost $1.4M after; rank correlation before/after +0.08 over 6,353 wallets; in every group the best 1% of copies (1–13¢ long shots that won) earned more than the group did; copies of markets also on Polymarket US −5.8%. Four-month backtest (owner's request 2026-12-28, "top 10-20 monthly ... or like of people all time", no daily or weekly; sub-agent, `copy_traders/picks/RESULTS.md`; groups, filters and copy rule fixed before any result; leaders from pre-T0 data only, T0 = 09-01, 10-01, 11-01, 12-01): copying everything 5 min late lost 5.3% / 6.3% (monthly top 10 / 20) and 2.9% / 4.5% (all-time top 10 / 20), positive in 0–2 of 4 months; at the leaders' own prices with no fee −0.4% to +1.1%, 1 min late −1.6% to −5.3%; 34 of 36 group × filter rows (conviction, consensus, specialist category, 20–85¢, directional wallets, US-listed with the 0.0695 fee, a fixed combination) lost money, the two gains on 32 and 14 copies; copies won as often as priced (all-time top 20: 45,644 of 90,779 vs 45,655); the monthly top 10 made $15–22M before each T0 and −$4.6M / +$5.4M / −$5.9M / −$2.2M after; 16–23 of each month's ~30 leaders were market-maker-like. Main session recomputed the four headline returns, months positive and 10,238 settled copies' values from the raw copy files (all matched) | forward paper follower (20 wallets): 209 copies, 111 closed, +$30.62 on $1,134 in its first ~2 h (Christmas NBA in-game), too few | 93 wallets, one 5-week window; Data API v2 |

Across the sweep the pattern repeats: cheap contracts are overpriced everywhere, favourites are priced about fair, and
the spread plus the taker fee takes what is left. The leads worth a forward paper test, by how well they held up so
far: Rotten Tomatoes NO before reviews (held out on 2024–25), NO in Trump live-event mentions (both halves), NCAAMB
95–99¢ favourites (both halves), S&P/Nasdaq hourly favourites overpriced (both sides), election favourites (one draw).

**Injury news against Kalshi's NBA game prices** (`research/injuries/`, plan in `PLAN.md` fixed before any price was
seen, results `RESULTS.md`; every official injury report 2026-10-19 to 12-30, 402 status changes of 24+ minute players
posted 0–8 h before tip, Kalshi `KXNBAGAME` 1-minute candles and trade prints; T = the report's S3 upload time, a
median 4 s after its slot):

| Finding | Number |
|---|---|
| Move toward the news, hour before / 30 min after the report | ruled out +1.1 / +1.3 pts, cleared +1.0 / +0.9, newly questionable +0.3 / +2.1; every median 0 (most reports are not news); the move after is all inside the first few minutes |
| Buy the news side 1 min after, valued at Kalshi's mid 30 min later | ruled out −4.3% [−4.9, −3.7] (167), cleared −4.0% [−4.3, −3.6] (181); at the result −6.0% / −2.8%, won 87 vs priced 87.6 and 98 vs 97.0 |
| Seconds after posting, from trade prints (found after looking) | all 337 events with a trade: buying at the first trade on the news side +0 s −0.9 pts after the fee vs the mid 5 min later, +5 s −1.2, +30 s −1.5; only the 92 that moved 2+ pts (not knowable in advance): halfway before posting in 34, median 3.3 s after (ruled out 0.8 s), +5 s +0.5 pts, +30 s −0.8 |
| Polymarket US beside Kalshi (sports-lines books since 12-28) | 18 events: mean move from T − 60 s, Kalshi / Polymarket, +10 s +0.14 / +0.14 pts, +5 min +0.72 / +0.46; no sign of minutes of lag, too few |

No edge from the official report: Kalshi has the news before it is posted or within seconds of it. ESPN's feed is
being recorded forward to see whether it is any earlier.

**College basketball power ratings against Kalshi** (`research/ncaamb_ratings/`, sub-agent 2026-12-30; plan and dated
choices in `PLAN.md`, results `RESULTS.md`; ESPN scores, Kalshi `KXNCAAMBGAME` / `KXNCAAMBSPREAD` 1-minute candles;
Division I vs Division I only; train 2025-26, holdout 2026-27 to 12-29, run once; quote 1 h before tip, spread ≤ 6¢,
$10 at the ask with the fee):

| Finding | Number |
|---|---|
| Model (ridge ratings on capped margins, chosen on training log-loss: home 3 pts, cap ±25, no decay, prior 0.85 × last season, σ 9.6) | Brier model / Kalshi mid: training 0.1838 / 0.1787 (4,857 games), holdout 0.1745 / 0.1638 (1,798); difference +0.0107 [+0.0078, +0.0137]; model's weight next to Kalshi's −0.28 [−0.48, −0.07] (it makes Kalshi's price worse) |
| Bet rule (model − ask − fee ≥ T, ask 15–90¢; T 0.12 chosen on training profit) | winners 173 bets, won 71 vs 74.4 at Kalshi's prices and 106.7 by the model, −7.9% [−22.4, +6.6]; spreads 642, −5.5% [−10.8, +0.3]; calibrated spreads 433, −10.5% [−18.7, −3.2]; every other T −5% to −12%; the same 5 min before tip |
| Low-attention games (the video's claim) | the reverse: neither team high-major winners −13.4% (128), spreads −9.2% [−16.0, −2.1] (326); both high-major +19.8% (26) / +4.0% (63), a few dozen bets; Kalshi ahead of the model in every group in both seasons |

No edge: the bets won as often as Kalshi priced them, so they lose the fee and spread. A stronger public model might
narrow the gap; Kalshi's price already carries such ratings.

The 2026-12-22 rows come from `research/score_slate.py 20261222` (rerun 2026-12-23,
same numbers); run it on each new night's snapshots. They are one night and do not
settle anything, but they lean against the premise that Kalshi lags DraftKings.
Snapshots then covered only 3:49–5 PM ET, so there was no closing price; scheduled
snapshots (`trade loop`) fix that.

Backtest method and caveats: last hourly candle ending at or before tip; tip-off
assumed to be `expected_expiration_time` − 3h; quotes with spread > 6¢ dropped;
confidence intervals resample whole game days; points props only.

Outside research (collected by sub-agents; items marked * were not independently
re-read by the main session):

- Sports prices on Kalshi/Polymarket are close to calibrated; the favourite-longshot
  bias seen in other categories is weak or absent in pre-game sports.*
- Takers lose and makers earn roughly 1–2% per trade gross; the maker edge is shrinking.*
- Two open-source NBA projects found matchup, defence-vs-position and back-to-back
  features added nothing over the sportsbook line, and that most real prop edges came
  from Kalshi lagging a sportsbook move.*
- Tailing: a 1.72M-account Polymarket study found ~3% of accounts skilled and most top
  earners lucky.*
- No published calibration study of player props existed; the table above fills that gap.
- Sources: Bürgi/Deng/Whelan (gwu.edu/~forcpgm/2026-001.pdf), Becker
  (jbecker.dev/research/prediction-market-microstructure), Bartlett/O'Hara
  (conference.nber.org/conf_papers/f243677.pdf), github.com/benakoka/sports-betting-model,
  github.com/crazyed35/NBA-Kalshi-advantage. Reddit was unreachable and YouTube yielded
  nothing usable.

**Conclusion the owner has been told:** picking likely legs wins often and still loses
about the fee. Profit has to come from buying legs below fair value, preferably with
resting orders. A flagged leg is a disagreement between two markets, not a proven edge.

## 4. Strategy rules as implemented (`bot/config.py`)

- **Fair value** of "player N+ stat": DraftKings ladder with margin removed.
  - Two-sided main line: proportional de-vig (`p_over / (p_over + p_under)`).
  - One-sided milestone rungs: subtract the vig measured at the main line (milestone
    price minus de-vigged over price, clamped 1–7 points; median of the stat or 3.3 points
    when the player has no main line), scaled down on longshots and up on favourites
    (`fair._strip`). A constant odds-ratio de-vig was tried first and produced ~100 false
    edges per slate — do not go back to it.
  - Kalshi rung not on the book's ladder: logit interpolation between neighbours; no
    extrapolation.
- **Price floor:** no buy, taken or resting, on a leg whose ask is under 45¢
  (`MIN_BET_PRICE`; owner's rule, 2026-12-23: 30¢ at 17:40 ET, raised to 45¢ at 17:46 ET
  after the finer bands below). Applies to singles and practice orders on both venues.
  Season legs at the Kalshi ask (`research/high_prob.py` legs, both sides): 2–10¢ −18%,
  10–20¢ −10% (NO −22%), 20–30¢ −7% (NO −14%), 30–35¢ −13%, 35–45¢ YES −5%, NO −9 to −12%,
  45–50¢ −2 to −3%; everything at or above a 45¢ floor −2.6% [−3.2, −2.2], above 50¢ −2.7%,
  so raising it further changes nothing measurable. Pricier legs also swing less, so the
  test needs fewer picks. These are base rates for all legs, not the DraftKings-flagged
  ones (no historical DraftKings prices to test those). Before the floor, 9 of 2026-12-23's
  12 previewed singles were 8–27¢; at 45¢ 55 legs still passed and all 12 slots filled.
- **Bet candidate:** ask ≥ the floor, `fair − ask − 0.07·ask·(1−ask) ≥ 0.02`, two-sided
  quote, spread ≤ 5¢, ≥ 25 contracts at the ask, and the player has a two-sided main line.
- **Resting bid:** `floor(fair − 0.02)` in cents, never at or above the ask; shown when it
  would be the best bid and fair ≥ 50%.
- **Parlays:** 2–3 legs, one rung per player and stat, each leg fair ≥ 60% with a main
  line. Joint probability = product (valid across games only; same-game combos are
  flagged, not modelled). Price estimate = product of leg asks.
  - `value` list: best return after fees. `hit` list: highest probability regardless of
    price (the owner's original habit, kept as the baseline).
- **Stake:** quarter Kelly capped at 3% of a $500 paper bankroll; parlays flat 1%.
- **Paper strategies logged per slate:** `edge-singles`, `edge-parlay`, `hit-rate-parlay`.
  The test that matters is edge vs baseline over a few hundred picks.
  - Since 2026-12-23 each strategy holds a player at most once, and singles are capped at
    3 per game and 12 per day (`PAPER_MAX_SINGLES*`). 2026-12-22 picks predate this.
  - Logged once per ET day, 45 minutes before the first tip (`PAPER_LOG_BEFORE_MIN`), by
    `trade loop paper` (or `run.py log nba` by hand). The UI has no log button.
- **Disciplined 2-leg parlays** (`bot/safe.py`, `config.SAFE`; the owner's high-probability
  habit made strict, 2026-12-23). Overs only; each leg's ask 90–98¢ with a spread ≤ 6¢; the
  player has 8+ games, started ≥ 80% of them, averages 28+ minutes, has no injury tag; his
  team is not on the second night of a back-to-back; the game spread is under 10. Two legs
  from different games, one leg per player, legs nearest 90¢ first (`pick`), up to 3 parlays
  a night per venue, $10 paper each, stats PTS/REB/AST/3PM/PRA. Kalshi legs at the ask;
  Polymarket legs priced from the book for ~12 contracts (its best ask is often a dust order)
  and include lines Kalshi does not list. Parlay price = product of legs; fee Kalshi
  0.07·p·(1−p), Polymarket the combo formula at the 0.11 app tier. Scored from ESPN box
  scores; a player who does not play voids the parlay. Backtest (`research/high_prob.py`
  section 5, 47 nights, 120 parlays): nearest-90¢ +6.7% (Kalshi fee) / +3.7% (Polymarket),
  but the same legs one by one were only +0.9% [−3%, +4%] and the first half was negative,
  so treat it as about break-even; likeliest-first −0.8% / −3.3% and pays only 1.02–1.06×.
- **Matchup parlays** (`bot/matchup.py`, `config.MATCHUP`; owner's request 2026-12-23, his
  first-session rule as stated, as a second track next to the disciplined parlays). Each
  team's top-usage player (usage % from this season's box scores, players with 8+ games and
  25+ mpg); his opponent among the 5 teams allowing the most PRA per game to his position
  (Basketball-Reference positions, `data/positions.json`, refetched at most once a day); the
  highest Polymarket US PRA line he cleared in ≥ 90% of season games and ≥ 90% of games against
  that opponent this season and last (ESPN `gamelog?season=2026`; with no such games, the
  season test alone, shown as "no games vs"); priced from the book for ~14 contracts, at most
  98¢; no injury tag. 2–3 legs (highest season hit rate first; same-game legs allowed, as in his
  rule and on Polymarket combos, `one_per_game: False`) make one $10 parlay a night with the
  Polymarket combo fee; fewer than 2 legs, no parlay. Every qualifying
  leg is also recorded as a $10 single at the 0.11 app fee (`kind: "leg"`), and each night's
  check of all 30 teams is stored (`kind: "night"`). Scored by `safe.settle`. The backtest
  (`research/backtest_matchup.py`, §3) found 0 such legs on Kalshi and no stable edge; this is
  a forward test. First night 2026-12-23 (logged 18:24 ET): Norman Powell 15+ PRA (98¢) and
  Giannis Antetokounmpo 35+ PRA (90¢), both CHI @ MIA. The code then still required one leg per
  game, so no parlay was logged; at 18:25 the rule was corrected and the parlay (price 0.882,
  pays 1.09×) was added from the logged legs, with a `note` saying so.

- **Crypto paper test** (`bot/crossfollow.py`, `config.CROSS`; owner's request 2026-12-24). Every 5 s, for
  each coin in `CROSS["coins"]` (BTC, ETH, SOL, XRP; the last three since 13:30 ET 2026-12-24, spread across
  the 5 s so Kalshi's reads are ~1.25 s apart): Kalshi `KX{COIN}15M` order book (full book; levels are sorted
  lowest first, so the best is the last) and the Polymarket US book (`cpc-btc-updown-15m-…`,
  `cpceth-eth-updown-15m-…`, `cpcsol-sol-…`, `cpcxrp-xrp-…`, window start UTC). Each pair settles on the same
  CF Benchmarks index (60 one-second prices before the open and the close, averaged; Polymarket rounds the
  average to 2–5 decimals). Signal: |Kalshi mid − Polymarket mid|
  ≥ 5 pts, 60–840 s left, both spreads ≤ 3¢, ≥ 25 shares at Polymarket's best price for the side Kalshi
  favours (Down = 1 − Up bid). First signal per coin per window only. $10 paper bought by walking Polymarket's
  book at the signal and again 5 (since 13:27 ET 2026-12-24), 10, 30 and 60 s later for the same side (a fill
  needs a snapshot within half its delay, 3–15 s, of its time; before 13:27 it was 15 s for every delay), so
  the record shows how fast one would have to act. Fees: Polymarket app taker
  0.11·p·(1−p) and API 0.0695 reported side by side. Settled from Kalshi's result (same rule). Snapshots
  ~270 bytes, about 16 MB a day for four coins, gzipped after the UTC day ends. Kalshi runs no 5-minute crypto
  markets (series `KXBTC5M` exists, lists none), so Polymarket US's 5-minute ones have nothing to compare with.
- **Crypto late-window track** (`bot/crosslate.py`, `config.CROSS_LATE`; owner's request 2026-12-24, "maybe within the last
  3-5 mins", because he read online that late buys pay more; not in the UI). Same rule, stake, delays, fees and settling
  as the paper test, but the first qualifying reading with 300 to 180 s left ("last 5-3 min"), shown next to 300 to 60 s
  ("last 5-1 min"). Rebuilt on each run from the recorder's snapshots with the live code (`signal`, `open_trade`,
  `add_fills`, `score`), so the recorder is unchanged and the track goes back to the first snapshot; Kalshi results
  cached in `data/crypto/late.json`, report in `data/crypto/late.txt`. `run.py crypto late`. Windows closing before
  `forward_from` (16:30 ET 2026-12-24) were backfilled from readings already seen when the stretch was chosen; the
  report shows later ones as "forward only". Backfill at 16:27: last 5-3 min 34 trades, 20 won (Kalshi expected 19.4,
  Polymarket 15.9), +$110.21, +32% [−11%, +77%], Kalshi-expected +32%, +5 s +18%, +30 s −7%; the live (early) trades on
  the same 34 windows +10%. One afternoon and night, mostly BTC.
- **Crypto fast recorder** (`bot/crossfast.py`, `config.CROSS_FAST`; owner's request 2026-12-24, "faster readings for
  the paper test for both Polymarket and Kalshi", without any charges; live feeds on both, 22:20 ET). Same rule,
  stake and fees as the paper test, checked every 0.05 s (`tick_s`) for each coin from both venues' books held in
  memory. Kalshi: the `orderbook_delta` WebSocket (`KalshiFeed`, a thread; one subscription, markets added with
  `update_subscription add_markets`, a fresh book asked with `get_snapshot` if none 10 s after asking; deltas applied to
  YES-bid and NO-bid levels; a skipped `seq` reconnects from fresh books; `send` refuses anything but order-book
  subscription commands). REST (`ReadOnlyKalshi`: GET only, paths under `/markets` only) only finds each window's
  ticker. Polymarket: market-data WebSocket (`PolymarketFeed`, a thread; subscribe per slug, re-asked every 10 s until
  a new window's book arrives, unsubscribed when the window ends). Both feeds reconnect with backoff, and after 30 s
  with no message; a book is used only while its feed is connected and spoke in the last 15 s, and the rule (paper trade or real order) only while both books are current (`books_current`, since 2026-12-25 04:25 ET): both feeds spoke within `fresh_s` 2 s and since the loop last resumed from a pause of `stall_s` 1 s+ (the Mac asleep), and Kalshi's book of that market changed within `max_k_age_s` 2 s, and (since 2026-12-28 14:15 ET) neither feed runs more than `max_delay_s` 0.5 s behind its venue: each feed's `delay(key, now)` is the larger of that book's latest change and the connection's latest change, each its arrival time minus Kalshi's `ts_ms` / Polymarket's `transactTime`, and each counted only for `delay_hold_s` 5 s after it arrived (since 17:39 ET 12-28; a backlog keeps delivering late messages, so it stays measured, while a quiet book whose last change came late is no longer held back once its feed is on time) (`iso_s`; the first book after subscribing is not a change, its time can be minutes old on a quiet market); `feed_delay` returns None for a feed that does not measure it. Snapshots carry `k_lag` / `pm_lag`; refusals are counted by venue and logged every 10 min. The Mac's clock read 0.085 s slow on 12-28 at 14:00 ET (`sntp time.apple.com`), so the delays measured then sat that much low (Kalshi median −0.06 s, Polymarket −0.01 s); by 17:40 ET it was within 0.004 s (Kalshi ~0.015 s, Polymarket 0.02–0.11 s); a clock more than ~0.4 s fast would make every check refuse, one far slow would let late books through. Delays 0/0.1/0.25/0.5/
  1/2/5/10/30/60 s; each delayed fill is priced from a snapshot written when it falls due (`early_s` 0, slack
  max(0.1 s, half the delay)). Snapshots: one per coin a second plus one when the rule starts or stops firing and one
  per due fill, with `k_age` / `pm_age` (time since that venue last changed that book). `episodes.jsonl`: every stretch
  in which the rule fired (not only the first per window), with its length (to the 0.05 s tick), why it ended (`gap`,
  `rule`, `no book`, `window`) and both mids at each end; `episode_summary` gives median length, share lasting
  0.1/0.25/0.5/1 s+, and which venue moved to close it. Files in `data/crypto_fast/` (snapshots gzipped after the UTC
  day; `follow_polled.json` = trades from the 1 s Kalshi-polling version). About 7% of one core.
  `run.py crypto fast start|stop|status|run`; status prints the gap timing and compares with the 5 s recorder on the
  same windows. Paper only; no order code is imported (run.py can hand `run` a `fastlive.Live`, below).
- **Crypto real-order test** (`bot/fastlive.py`, `config.CROSS_PROBE`; owner's request 2026-12-24 ~22:50 ET after depositing
  $10; limits: "$0.20" a bet (~23:00 ET), "ONLY DO 5 FILLED ORDERS FOR A TOTAL OF $1", 1 order per window, all 4
  coins (~23:15 ET); on 23:37 ET 2026-12-24 to 04:26 ET 12-25, ended at 5 fills; again 14:00 to 16:04 ET 12-25 until
  $1 was lost in all; switches off). Measures whether an order from this Mac reaches Polymarket US
  before a gap closes; information, not profit. At each new
  fast-recorder trade (the 5-pt rule), `Live.prepare` saves the plan (`fastlive.plan`: buy the side Kalshi favours,
  immediate-or-cancel, limit = best offer + 1¢ with price + API fee ≥ 2 points under Kalshi's chance; 0.01-share steps
  (Polymarket US accepts decimal quantities where `minimumTradeQty` < 1; the BTC and ETH 15-minute markets showed
  0.01; `trade/polymarket_us.py` sends and reads them, `_qty`). Size: shares × the most a share could cost + the fee
  at the app rate (`budget_fee` 0.11) rounded up to the cent ≤ $0.20; for Down the most is max(limit, 1 − limit),
  because the docs' "price is the Up price" (we send 1 − limit with BUY_SHORT) was unverified (confirmed by the
  2026-12-25 03:54 fill: BUY_SHORT at 0.74 bought Down at 22¢, the balance fell 0.25 × 0.22; sizing left as is): 0.29 share at 65¢ Up,
  0.36 at 49¢ Down). The recorder saves the trade, then `Live.send` queues the order for a
  sender thread, which holds one HTTPS connection open (`KeepAlive`, a balance read every 15 s keeps it warm). An
  order is sent exactly once: no resend after a timeout, a 5xx/429 or a connection that failed after the request
  was written (only one that failed while being written is resent, on a new connection). The status lookup right
  after is a read and is retried at +0.3 and +1 s on a 404 (Polymarket's order store lagged the reply on the first
  order). An unclear order is looked up (reconcile every 60 s; one the venue has no record of stays unknown and keeps counting in full). The sender
  times it (`signal_to_send_s`, `post_s`, `signal_to_reply_s`), reads the balance right after (`balance_before`,
  `_after`, `_drop` in the journal's result `raw`), journals it in `data/crypto_fast/live.jsonl` (append-only) and
  hands the result back (`poll`). If the balance fell more than the order's bound + ½¢ it writes
  `data/crypto_fast/KILL` and says so. Timing: from the send, `Live.observe` (each 0.05 s tick) traces that market
  for `watch_s` 3 s: Polymarket's best offer for our side, shares at or under our limit, both mids, Polymarket's
  `transactTime`; the timing record has `send_s`, `post_s`, `reply_s`, `arrive_s` (sent + half the round trip),
  `pm_moved_s` (first change of our side's best offer, by the time that book arrived), `past_limit_s` (no shares
  left at or under our limit: the order could not fill after this), `gap_closed_s` / `gap_closed_by`,
  `arrived_first`, the state at arrival, and on Polymarket's clock (the order record's `createTime` against the
  books' `transactTime`) `pm_clock_book_to_order_s`, `pm_clock_order_to_move_s` / `_to_past_limit_s`; when those
  exist they decide `arrived_first` (`arrived_first_by`: "Polymarket clock" or "estimate"), except that the outcome
  overrides both (`fastlive.outcome`, 2026-12-25): a fill is "first" ("filled"), and an order that filled nothing is
  not ("filled nothing"; if the clock said first, `pm_feed_behind_s` = how much longer the feed still showed the shares); it goes on the paper trade (`live.timing`) and, with the
  trace, into `data/crypto_fast/live_timing.jsonl`. Filled orders settle from Kalshi's result. Switches: LIVE_ENABLED, POLYMARKET_US_APPROVED, CROSS_PROBE["enabled"], `crypto fast
  start --live` (balance read first, refuses otherwise; writes `data/crypto_fast/LIVE` while on), no
  `data/crypto_fast/KILL` / `data/trade/KILL`. Caps, checked before each send and counting orders still on the wire: 5 filled
  (an order that filled at all, or whose outcome is unknown; one that did not fill costs nothing and does not count),
  $1.00 in all (each order at its bound on what filled, in full while unknown, or its balance drop if larger; since
  14:00 ET 12-25 replaced by `max_loss`: $1 net loss from the starting balance, `fastlive.room`, the last bet sized
  down to what is left, `max_fills` 30 a backstop; money the owner takes out of the account for their own bets is
  recorded with `crypto fast outside AMOUNT` and not counted as the test's loss; real orders only for
  `CROSS_PROBE["coins"]`: all four, except XRP 14:20–14:33 ET 12-25), 3,000
  orders sent (a backstop; 100 until the owner asked to run "until 5 orders are filled", 2026-12-25 ~01:40 ET), 1 filled (or unknown, or on the wire) per window across coins: an unfilled one leaves the window
  open, and every new gap in it (the rule starting to fire again, any coin or side; `Live.prepare(row, snap, now,
  side)` from the recorder's episode start, attached to that coin's paper trade, which is unchanged; its own client
  id `tk:side:ms`) tries again, at most one attempt every `min_attempt_gap_s` 2 s per coin, $1 in unsettled positions, no order before a balance read, and the cached
  balance minus the next order ≥ the starting balance (`data/crypto_fast/live_start.json`, written once) − $1; the
  test stops at the first limit reached. `crypto fast kill|unkill`. `crypto fast status` and the fast tab list each
  order with its timing. The first order also confirms the §7 UNVERIFIED order fields (a format error comes back as
  a rejection and costs nothing).
- **Crypto simulated orders** (`bot/fastsim.py`, `config.CROSS_SIM`; owner's request 2026-12-25 ~16:20 ET). Whenever the
  fast recorder runs without `--live`, `run.py` hands it a `fastsim.Sim` in place of `fastlive.Live` (same calls:
  `prepare`, `send`, `observe`, `poll`, `settle`; the loop stores its results on the paper trade under `sim`). It makes
  the real test's order at every gap (`fastlive.plan` with `CROSS_PROBE`, stake `CROSS_SIM` 0.20) under its rules: 1
  filled a window across coins (a try being judged counts), a new gap in the window tries again, one try every 2 s
  per coin; no money caps. Filled if the feed showed at least `count` shares at or under the limit on every tick from
  the gap to `decide_s` 0.2 s after it, at that tick's prices; otherwise "not filled" (`gone_s`). Fee 0.0695 rounded
  up to the cent, as the real test counted it. Each fill also records a $10 order at the same limit from the feed's
  book (`big`; the engine would have had fewer shares). Settled from the window's paper trade (Kalshi's result; a try
  for the other side wins when the paper trade loses). A try still being judged at a restart becomes "no data".
  Files `data/crypto_fast/sim.json` (tries, rewritten on change) and `sim_trace.jsonl` (our side's book for
  `watch_s` 1 s after each try, to re-score with another rule). `fastsim.summary` / `report`: tries, fill rate,
  won vs Kalshi- and Polymarket-expected, pnl and return at $0.20, return valued at Kalshi's chance (`worth_roi`,
  steadier than results) and the $10 version; by coin and by Kalshi's chance. Imports `fastlive.plan` and
  `cents_up` only; never builds a broker (tested).
- **Crypto three venues** (`bot/crossgem.py`, `config.CROSS_GEM`; owner's request 2026-12-25 ~16:40 ET: "add Gemini, and
  see if there are any possible arbitrage opportunities", whether the follow-Kalshi rule works between Gemini and Polymarket
  or Kalshi, and "is there enough liquidity"). Reads only; no Gemini account or key (its market data is public); nothing in
  it can send an order (tested). A separate detached recorder, `run.py crypto gem start|stop|status|run`, holds Kalshi's
  books (`KalshiFeed.levels`: top 3 levels in YES space) and Polymarket US's from the fast recorder's feed classes on
  connections of its own, and Gemini's from its public WebSocket (`GeminiFeed`: `@bookTicker` real time over
  `@depth10@100ms`); checked every 0.05 s for each coin. A book counts only while current: its feed spoke within `fresh_s`
  2 s and since the loop last resumed from a pause of `stall_s` 1 s+, Kalshi's book changed within 2 s, Gemini's depth
  within 2 s, and (since 2026-12-28 14:15 ET) its feed runs at most `max_delay_s` 0.5 s behind (Gemini's reading held `delay_hold_s` 5 s; Kalshi and Polymarket as
  `crossfast.books_current`; Gemini its latest best-price change against `E`); snapshots add `k_lag`, refusals are logged
  every 10 min. Files in `data/crypto_gem/`: one snapshot a second per coin (each venue's top 3 levels, which books were
  current, ages, Polymarket's and Gemini's feed delay); `gaps.jsonl`, each stretch in which a pair's mids sat 5+ pts apart
  (60–840 s left, both spreads ≤ 3¢, both current) with its length, which venue moved to close it, and every venue's best
  offer for each side with sizes at 0 / 0.1 / 0.25 / 0.5 / 1 / 2 / 5 s; `arbs.jsonl`, each stretch in which Up on one venue
  plus Down on another cost under $1 after both taker fees (Kalshi and Gemini 0.07·p·(1−p), Polymarket API 0.0695), with
  the edge at the start and its best, the shares at the top and the shares and dollars from walking 3 levels of both;
  stretches still open at a stop are written with `why` "stop"; `windows.json` (each window's tickers and both strikes).
  `bot/gemreport.py` builds the report (`crypto gem status`; the fast tab's "Gemini next to Kalshi and Polymarket" section
  through `/api/crypto_gem`, rebuilt at most once a minute), with both venues' results cached in `results.json`.
  `research/crypto/gem_settle.py [DAYS]` compares every past window's settlement on the two (cached in
  `research/crypto/gem_settle.json`; `gemreport.history` shows it in the same section).
- **Paper tests of the sweep's leads** (`bot/leads.py`, `config.LEADS`; owner's request 2026-12-25 ~21:15 ET). One detached
  loop, every 60 s; open events of each lead listed every 15 min from Kalshi's public `/markets?series_ticker=&status=open`.
  Each event gets an entry time; when it comes, the loop reads every open market's order book and records $10 paper buys
  in whole contracts, walked through the book, with the taker fee 0.07·C·p·(1−p) rounded up per order, keeping contracts
  at the best ask and within 2¢. Spread ≤ 6¢. An entry reached more than 20 min late (Mac asleep, loop stopped) or an
  event listed after its entry time is recorded as missed, never priced late. Settled every 30 min from Kalshi's
  `settlement_value_dollars`. The rules, as the sweep's backtests had them:
  - `rt` (KXRT): entry 7 days before the event's last close (10:00 ET on the Monday after wide release); NO at the ask
    (1 − YES bid) on every strike whose YES mid is 45–80¢. Whether a score was public by then is not checked live: the
    Wayback Machine can tell afterwards (`research/sweep/entertainment/rt_captures.py`).
  - `trump` (KXTRUMPMENTION, KXTRUMPMENTIONB, KXPRESMENTION, KXDJTJOINTSESSION): entry 1 h before the milestone's
    scheduled start (`/milestones?related_event_ticker=`; looked up again at each listing while pending); NO at the ask on
    every word; words whose NO costs 80¢+ reported apart. Beside each, a resting NO bid at the best NO bid (1 − YES ask),
    counted filled only if a later trade printed strictly above that YES ask before the close (`/markets/trades`), with a
    maker fee of 0.0175·C·p·(1−p) (cautious; unverified).
  - `ncaamb` (KXNCAAMBGAME): start = expected expiration − 3 h (ESPN's start to 5 min in 97% of games, otherwise mostly
    15–60 min early); entry 1 h before; YES at the ask on the market whose ask is 95–99¢.
  Files `data/leads/state.json` (events with status pending / entered / missed, and the paper buys), `loop.log`, `PID`,
  `STOP`. `leads status` prints per lead: events entered / missed / waiting and the next entry, buys, won vs priced to
  win, profit, return with a 90% range resampling events, median contracts within 2¢; Trump also long shots and resting
  bids. Not in the UI (not a strategy the owner bets).
- **Sports lines, Kalshi against Polymarket US** (`bot/linelag.py`, `config.LINES`; owner's request 2026-12-28). One
  detached loop, every 0.1 s. Every 15 min it lists both venues' college basketball (`cbb` / `KXNCAAMB`) and NBA games
  (Polymarket `/v2/leagues/{league}/events`, paged; Kalshi `{prefix}GAME`, `SPREAD`, `TOTAL` open markets) and pairs a
  game when the starts agree within 20 min (Kalshi's start = expected expiration − 3 h) and the team names do (`name_score`:
  same, one the other plus words, else difflib; best pairing 0.5+ on average with one team 0.8+, 0.15 clear of the next
  game at that time). Watched from 30 h before the start to 4 h after: the winner, and the spreads and totals both list at
  the same number, the 2 of each nearest 50¢ on Kalshi (each game's Polymarket markets from `/v1/events/slug/`, cached
  1 h). Prices are compared in Polymarket's long terms: winner = Kalshi's market for Polymarket's long team; total over =
  Kalshi over; Polymarket "long team −L" = Kalshi "long team wins by over L"; "long team +L" = Kalshi "other team wins by
  over L" flipped (`flip`). Books from crossfast's feeds (Kalshi orderbook_delta, Polymarket market data, up to 100 slugs a
  subscription), counted current only while the feed spoke in the last 12 s (our pings every 5 s and their answers count,
  `pong_alive`) and since the loop last resumed from a pause of 1 s+; a line has no price while either of its books' feeds
  runs more than `max_delay_s` 0.5 s behind its venue (since 2026-12-28 14:15 ET, as `crossfast.books_current`). Paper
  buy: on Polymarket, the side whose offer plus
  the API taker fee 0.0695·p·(1−p) is at least 2 points under Kalshi's mid for that side, Kalshi's spread ≤ 3¢, offer
  5–95¢ with 5+ shares; one per line and side per 5 min. Each records Polymarket's top 3 levels for that side at 0, 0.25,
  0.5, 1, 2, 5, 10, 30 s, Kalshi's mid for the side at 10 s, 1 min, 5 min, both venues' mid change over the 5 s / 30 s /
  2 min before (signed toward the side), the edge, phase (pre / live), hour ET. A fill = $10 immediate-or-cancel at the
  signal's offer + 1¢ from the book at that delay; valued at Kalshi's mid 1 min later and at the result (Kalshi's
  `result` of the paired market, through `flip`), settled every 30 min once 3 h past the start. Every stretch in which the
  rule held goes to `episodes.jsonl` (length, edge, which venue moved to end it). `lines status`: fills and returns by
  delay with 90% ranges resampling games; at 0.5 s by kind: "steam" (Kalshi 2+ pts toward the side in the 30 s before,
  Polymarket under 1), pre / live, overnight / day / evening, edge 2–3 / 3–5 / 5+, league and line type. Files in
  `data/lines/`: `pairs.json`, `trades.json`, `episodes.jsonl`, `moves_YYYYMMDD.jsonl` (each change of either venue's best
  prices on a pair; gzipped after the UTC day), `latest.json` (feeds' state and every watched line's prices, every 10 s,
  for the tab), `loop.log`, `PID`, `STOP`. Shown in the Sports lines tab (`linelag.view`, which settles only while the
  loop is stopped).
- **Crypto real orders** (`bot/crosslive.py`, `config.CROSS_LIVE`; owner's request 2026-12-24; built, off). At each
  paper signal the loop saves on the trade the order a live bot would send (`plan`): an immediate-or-cancel
  limit buy of the same side on Polymarket US, limit = best offer + 1¢, but never so high that price + API fee
  (0.0695) is within 2 points of Kalshi's chance for that side (else `skip`); $2 a trade in whole shares (owner lowered the sizes 2026-12-24; they were $5 / $50 / −$25 / $20).
  It sends only if every switch is on: `LIVE_ENABLED`, `POLYMARKET_US_APPROVED`, `CROSS_LIVE["enabled"]`, the
  loop started with `crypto start --live` (which first checks the keys with one balance read and refuses to
  start otherwise), keys in `~/.prop-edge/polymarket_us-prod.json`, and no `data/crypto/KILL` or
  `data/trade/KILL`. Caps before each send: 2 orders per 15-minute window across all coins (they move
  together), $20 sent per ET day (about 10 orders), no new orders that day after −$10 settled, $6 open, 40 orders a day.
  Orders go to `data/crypto/live.jsonl` (append-only; never edit by hand), client id from window and side,
  sent as the Idempotency-Key; the paper trade is saved before the send, so a restart cannot resend a window.
  Lost replies are looked up every minute; filled orders settle from Kalshi's result with an estimated fee.
  No order sent yet: confirm the UNVERIFIED items in §7 with one tiny order first (there is no one-order
  command yet). First authenticated reads 2026-12-24 19:57 ET (`crypto check`, with the owner's key): signing
  works; `GET /v1/account/balances` returns `balances[{currentBalance, buyingPower, currency, displayedCash,
  bonusReservation, bonusHold, ...}]` (the bot reads `buyingPower`); then $0.0069, all of it bonus, no cash
  deposited; positions `{}`. A Kalshi key is not used by this step (it would allow Kalshi's live feed
  instead of 5 s polling, not built).

## 5. Code map

| Path | Role |
|---|---|
| `nightly.sh` | Runs `trade loop paper --every 10` day after day (the loop ends after the last tip; this starts it again at 08:00). Paper only. Files `data/NIGHTLY_PID`, `data/NIGHTLY_STOP`, output in `data/loop.log`. |
| `research/rebuild_parlays.py` | `YYYYMMDD`: rebuilds a missed night's disciplined and matchup parlays from Kalshi minute candles and Polymarket price history at the logging time, scores them, writes `data/rebuilt_parlays_YYYYMMDD.json` (reads only). |
| `run.py` | CLI and stdlib HTTP server (port 8787). Routes: `/`, `/api/slate?sport=&refresh=1`, `/api/ledger`, `/api/ledger?preview=1` (tonight's picks as `ledger.picks` would choose them, unsaved), `/api/research`, `POST /api/log?sport=`. Slate cached 120 s in memory. `/api/ledger` settles first; if Kalshi is unreachable it returns the saved ledger with a `warning`; it also returns `orders` (paper practice-order summary from `bot/trade/settle.py`). Disciplined parlays: `GET /api/safe` (settles, then rows + summary + config), `/api/safe?preview=1`, `POST /api/safe/log`. Matchup parlays: `GET /api/matchup` (settles), `/api/matchup?preview=1`. Crypto: `GET /api/crypto` (rows, summary with `by_coin`, latest snapshot, `latest_by_coin`, `running` from the PID file, `live` {on, off_because, summary, config}; settles only when the loop is not running, because the loop is the file's writer). `GET /api/crypto_fast` (the fast recorder: rows, summary by delay and coin with `CROSS_FAST`, latest snapshot, `latest_by_coin`, `running`, `compare` = `crossfast.compare`: both recorders on the same settled windows and the windows only one traded; same settling rule). CLI: `serve` (default), `build`, `log`, `settle` (also scores disciplined parlays), `trade`, `safe [log|settle]` (no argument previews tonight's), `matchup [log|settle]` (no argument prints tonight's check of every team), `crypto start|stop|status|settle|run` (`start` launches `run` detached; `start --live` / `run --live` add real orders if every switch is on), `crypto check` (switches, keys, balance, positions; sends nothing), `crypto kill|unkill`, `crypto late` (late-window side track, prints and saves `data/crypto/late.txt`), `crypto fast start|stop|status|run`, `crypto fast outside [AMOUNT note]` (the owner's own bets from the same account, so the real-order test does not count them), `crypto fast sim` (the simulated orders), `crypto gem start|stop|status|run` (three venues, reads only), `leads start|stop|status|run` (the sweep's paper tests, reads only), `lines start|stop|status|run|list` (sports lines on Kalshi and Polymarket US, reads only). `GET /api/crypto_fast` also returns `sim` (the simulated orders' summary and latest tries); `GET /api/crypto_gem` (`gemreport.build` + `history`, cached 60 s). `GET /api/lines` (`linelag.view`: running, summary, feeds' state, watched games with prices, latest 40 paper buys, recent log problems). |
| `bot/config.py` | All thresholds, fee rates, and per-sport mappings (Kalshi series ↔ DraftKings prop names ↔ ESPN game-log stat names ↔ team-abbreviation aliases). |
| `bot/net.py` | `get_json(url, ttl)`: certifi TLS context, gzip, retry on 429/5xx, disk cache in `data/cache/`. |
| `bot/kalshi.py` | `markets(series)`, `rungs(series)` (flattened prop rungs), `results(tickers)`. |
| `bot/espn.py` | `slate`, `roster` (with injuries), `props` (DraftKings via ESPN), `gamelog`, `norm` (name matching). |
| `bot/fair.py` | `build_ladders(items, stats_cfg)`, `fair_at(ladder, k)`. |
| `bot/edge.py` | `fee`, `price_leg`, `maker_bid`, `kelly_stake`, `build_parlays`. |
| `bot/pipeline.py` | `build(sport)` → slate dict, also written to `data/slates/{sport}_latest.json`. |
| `bot/box.py` | ESPN box scores: `update` (adds finished nights to `data/nba_box.json`), `form` (minutes, starts by athlete id as of a date), `game` (one game's final line, for settling). `research/pull_box.py` uses it for the research copy. |
| `bot/safe.py` | Disciplined 2-leg parlays: `players_tonight`, `kalshi_legs`, `pm_legs`, `pm_depth`, `choose`, `build`, `log`, `settle`, `summary`, fee formulas. File `data/safe_parlays.json`. |
| `bot/matchup.py` | Matchup parlays: `positions` / `parse_bref`, `season_facts` (usage, top-usage player per team, defence rank by position), `last_season_vs`, `pick_line`, `choose`, `build`, `entries`, `log`, `settle` (via `safe.settle`), `summary`. File `data/matchup_parlays.json`. |
| `bot/crossfollow.py` | Crypto paper test: `kalshi_top`, `pm_top`, `side_levels`, `fill`, `signal`, `open_trade`, `add_fills`, `score`, `settle_rows` / `settle`, `coin_of`, `summary` (with `by_coin`; at delay 0 also `exp_roi`, the return Kalshi's price at the signal implied), `loop_pid`, `run` (the loop), `latest_snapshot`, `latest_by_coin`. Files `data/crypto/snapshots_YYYYMMDD.jsonl[.gz]`, `follow.json`, `loop.log`, `STOP`, `PID`, `LIVE` (present while real orders are on). |
| `bot/crosslate.py` | Crypto late-window side track: `snapshots` (all snapshot files, deduped), `trades` (first qualifying reading per window, coin and stretch, filled with the live code), `run` (rebuild, settle with cached Kalshi results, save `data/crypto/late.json`), `report` (text, with the live trades on the same windows). |
| `bot/crossfast.py` | Crypto fast recorder: (both feed classes have `ping_s` 20 and `pong_alive` False; `bot/linelag.py` sets 5 and True so quiet markets stay current) `ReadOnlyKalshi` (signed market-data GETs only), `window`, `iso_s` (RFC 3339 to seconds), `feed_delay`, `books_current` (both feeds current and on time), both feeds' `delay(key)` (how late, from the venue's own timestamps), `PolymarketFeed` (market-data WebSocket thread: `watch`, `book`, `handle`, `_sync`), `KalshiFeed` (orderbook_delta WebSocket thread: `watch`, `top`, `handle`, `_sync`, `send`), `run` / `_loop`, `episodes`, `episode_summary`, `loop_pid`, `latest_snapshot`, `latest_by_coin`, `compare` (fast vs 5 s recorder on the same windows). Reuses `crossfollow`'s `signal`, `open_trade`, `add_fills` (with `CROSS_FAST`), `settle_rows`, `summary(rows, cfg)`. Files `data/crypto_fast/` (same names as `data/crypto/`). |
| `bot/ws.py` | Minimal stdlib WebSocket client (TLS handshake with extra headers, masked text frames out, text/binary/continuation in, pings answered, close detected). `last_frame`: time of the last frame of any kind (pings and pongs too). No compression. |
| `bot/fastlive.py` | Real-order test on the fast recorder ($0.20 bets, 5 filled at most, $1 in all, 1 a window; ran 2026-12-24 23:37 to 12-25 04:26 ET and 12-25 14:00 to 16:04 ET, now off): `problems`, `worst_px` / `fee_bound` / `bound`, `plan`, `spent`, `start_balance`, `limits`, `finish` / `describe` (timing), `timings`, `KeepAlive` (kept-open HTTPS transport), `broker` (times `place`), `connect`, `Live` (`prepare`, `send`, `poll`, sender thread, `reconcile`, `settle`), `settle_live`, `summary`. Files `data/crypto_fast/live.jsonl`, `LIVE`, `KILL`. |
| `bot/fastsim.py` | Simulated real orders on the fast recorder (paper, sends nothing): `walk`, `Sim` (`prepare`, `send`, `observe`, `poll`, `settle`), `load` / `save`, `summary`, `report`. Files `data/crypto_fast/sim.json`, `sim_trace.jsonl`. |
| `bot/crossgem.py` | Three venues side by side, reads only: `gem_event` (Gemini contract and strike of a window), `GeminiFeed` (public WebSocket thread: `watch`, `book`, `handle`, `_sync`), `quote`, `arb` (Up on one venue + Down on another after both fees, walking 3 levels), `run` / `_loop`, `loop_pid`, `load_windows`. Uses `crossfast`'s `ReadOnlyKalshi`, `window`, `PolymarketFeed`, `KalshiFeed`. Files `data/crypto_gem/` (`snapshots_YYYYMMDD.jsonl`, `gaps.jsonl`, `arbs.jsonl`, `windows.json`, `results.json`, `loop.log`, `PID`, `STOP`). |
| `bot/linelag.py` | Sports lines, Kalshi against Polymarket US, reads only: `norm` / `name_score` / `team_score`, `kalshi_games`, `pm_events`, `match_games`, `pairs_for` (winner, spreads and totals at the same number, `flip`), `listing`, `quote` (both books in Polymarket's long terms), `side_view`, `edge`, `fill`, `PMFeed` (many slugs a subscription, pong liveness) / `KFeed`, `settle`, `summary` / `text`, `loop_pid`, `run`. Files `data/lines/`. |
| `bot/leads.py` | Paper tests of the sweep's leads, reads only: `Reader` (paced public GETs), `book` / `asks` / `quote` / `buy` (walk) / `fee`, `choose` (the three rules), `refresh` (events and entry times), `due`, `enter`, `settle` (with resting-bid fills from trades), `summary` / `text`, `loop_pid`, `run`. Files `data/leads/`. |
| `bot/gemreport.py` | Report on the three-venue readings: `build` (depth, feed delays, how far apart, 5-pt gaps per pair, following the leader by delay, arbitrage, settlement; fetches new results), `history` (summary of `research/crypto/gem_settle.json`), `text`. |
| `bot/crosslive.py` | Crypto real orders, off by default: `plan`, `limits`, `problems`, `broker`, `connect`, `act`, `reconcile`, `settle_live`, `summary`. Reuses `bot/trade` (`Order`, `Journal`, `PolymarketUSBroker`, `auth`). Files `data/crypto/live.jsonl`, `KILL`. |
| `bot/ledger.py` | `snapshot`, `picks` (the choice, per-player and per-game limits, no saving), `log_slate` (`picks` + save, once per day), `settle`, `summary`. Files: `data/ledger.json`, `data/snapshots/{sport}_{YYYYMMDD}.jsonl`. |
| `bot/polymarket_us.py` | Public Polymarket US data: `events`, `find_event` (by start time + team), `ladder`, `quote` (name match with surname+initial fallback). |
| `bot/trade/` | Execution. `model` (Order, Result, Broker interface, `taker_fee` rounded up per order), `plan` (slate → orders, venue routing), `risk` (limits, kill switch `data/trade/KILL`), `journal` (append-only `data/trade/{mode}.jsonl`), `paper`, `kalshi`, `polymarket_us`, `auth` (keys from `~/.prop-edge/`, signing), `runner` (`reconcile`, `cycle`), `settle` (score filled orders), `cli` (incl. `loop`). |
| `tests/` | `python3 -m unittest discover -s tests` (180 tests; `FeedDelayTest` / `LateFeedLoopTest` in `test_crossfast.py` cover the feed-delay check). `test_linelag.py` covers the sports-lines recorder. `test_leads.py` covers the sweep's paper tests. `test_crossgem.py` covers the three-venue recorder and its report (a gap whose venue has no mid) (Gemini feed, quotes, the arbitrage walk, a loop with fake feeds, no order code). `test_fastsim.py` covers the simulated orders. `test_fastlive.py` covers the real-order test. `test_crossfollow.py` covers the crypto paper test, `test_crossfast.py` the fast recorder and `bot/ws.py`, `test_crosslive.py` its real-order step (fake broker), `test_crosslate.py` the late-window track. `test_safe.py` covers the disciplined parlays, `test_matchup.py` the matchup parlays. `test_trade.py` and `test_paper.py` (pick limits, order settlement) are stdlib only; `test_venues.py` needs `cryptography`. |
| `web/index.html` | Single-file UI, vanilla JS, no build step. Three tabs since 2027-01-01 (`viewDisciplined`, `viewMatchup`, `viewLines`); reads `/api/safe`, `/api/matchup` (and their `?preview=1`), `/api/lines`, `/api/slate` for the first tip, and `/api/ledger` once, unseen, so the practice picks keep settling. The crypto, DraftKings and single-leg views are in commit 4727b0c5. |
| `research/sweep/` | The 2026-12-25 category sweep (§3): `common.py` (cached Kalshi reads paced across processes by a lock file, settled markets from both `/markets` and `/historical/markets`, quote and return tables), `series.json` (all 18,356 series with lifetime volume and fees), one folder per sub-agent (`sports_lines`, `sports_other`, `finance`, `long_dated`, `entertainment`, `mentions`, `weather`, `venue_rules`, `pinnacle_lag`, `copy_traders`), each with `RESULTS.md`. Kalshi's `/markets?status=settled` keeps only ~55 days; older markets are at `/historical/markets?series_ticker=` with candles at `/historical/markets/{ticker}/candlesticks` (field `close`, one market a call). |
| `research/injuries/` | Injury news against Kalshi (2026-12-30, reads only): `report.py` (fetch an official report, its `Last-Modified`, parse rows; `pdftext.swift` compiled to `bin/pdftext`), `pull_reports.py` (the season, resume-safe, parsed rows in `data/reports/`), `events.py` (status changes, the test's filter), `analyze.py` (PLAN.md measures, `data/results.json`), `timing.py [--all]` (trade prints by the second), `pm_check.py` (Polymarket US from `data/lines/moves_*`), `watch.py run|start|stop|status` (forward ESPN watcher, `forward/`), `forward_report.py`. |
| `research/ncaamb_ratings/` | College basketball power ratings against Kalshi (2026-12-30, reads only): `pull_espn.py` (scores → `data/games.json`), `pull_kalshi.py` (`markets`, `match`, `winner`, `spread`: settled markets, matching, quotes), `ratings.py` (the model), `tune.py` (grid on training log-loss → `data/chosen.json`), `evaluate.py train|holdout` (`holdout` refuses to run again once `data/holdout.txt` exists). `data/` is git-ignored (47 MB); responses cached in `research/sweep/cache/`. |
| `research/` | `kget.py`, `download_settled.py`, `pull_pregame.py`, `calib2.py`, `findings.json`. Run from inside the folder: download → pull → calib2, each with a series ticker. `score_slate.py YYYYMMDD` (run from anywhere) scores one night's snapshots against results. `pull_box.py` saves every ESPN box score this season to `nba_box.json` (re-run adds new nights; `--odds` backfills the DraftKings spread/total ESPN keeps on each game page); `streaks.py` tests hit streaks the same way; `high_prob.py` tests near-certain legs and parlays across all five stats (needs `{series}_settled.json`/`_pregame.json` for KXNBAPTS/REB/AST/3PT/PRA); `backtest_matchup.py` (needs `nba_box.json`, `KXNBAPRA_settled.json`/`_pregame.json`, `bref_advanced_2027.json`; caches last-season ESPN logs in `prev_logs/`) tests the usage × defence-vs-position × hit-rate rule. `compare_polymarket.py` (run from the project folder while the slate is fresh) compares tonight's Polymarket US ladders, prices and depth with Kalshi's. Downloaded data files there are large (settled file ~40 MB); `.gitignore` keeps the sweep's caches and raw downloads out of git. |
| `data/` (not code) | `ledger.json` (practice picks), `ledger.backup-2026-12-23.json`, `snapshots/{sport}_{YYYYMMDD}.jsonl` (every leg at every build; the input for closing-line value and vig refits), `slates/`, `cache/` (HTTP cache, safe to delete), `trade/{mode}.jsonl` (order journal; never edit by hand, it is how resends are prevented), `trade/KILL` (kill switch, if present), `safe_parlays.json` (disciplined parlays and results), `matchup_parlays.json` (matchup parlays, legs and nightly checks), `positions.json` (Basketball-Reference positions), `loop.log` and `server.log` (detached loop and UI server output), `nba_box.json` (season box scores the parlays use; started as a copy of `research/nba_box.json`). Not in git (`.gitignore`, kept on disk): `cache/`, `snapshots/`, every `snapshots_*` and `moves_*`, `crypto_gem/gaps.jsonl` and `arbs.jsonl`, logs, `PID` / `STOP` / `KILL` / `LIVE` files, `lines/latest.json`. |

Slate leg fields: `id` (`ticker:side`), `ticker`, `side` (yes/no), `label`, `player`,
`aid` (ESPN athlete id), `team`, `injury`, `game`, `game_id`, `start`, `stat`, `k`,
`price` (ask for that side), `best_bid`, `spread`, `size`, `volume`, `fair`, `src`
(exact/interp), `edge` (fair − price), `cost`, `ev`, `roi`, `maker_bid`, `usable`,
`verdict` (bet/rest/pass), `book{line,p_over,hold}`, `hist{n,season,l10,l5,avg,avg_l5,
last,opps,min_avg,min_l5}`, `notes[]`, `alt{polymarket_us{market,price,best_bid,spread}}`.
The NO side of a rung is priced as `1 − yes_bid` on both venues.

Conventions: Python 3.11, standard library plus `certifi`; `cryptography` is imported
only by `bot/trade/auth.py` for real venues. Keys never inside the project folder. Keep
tunables in `config.py`; comments explain why, not what.

Git: GitHub `origin` = `Anirudhp196/NBATradingBot`, branch `main` (the work of 12-24 to 12-28 was committed on
`recorders-and-research` in 7 parts on 2026-12-28 and fast-forwarded into `main`). `.gitignore` (2026-12-28) keeps out
caches (`data/cache/`, `research/sweep/cache/` 2.2 GB since the 12-28 copy backtest, the sweep's page caches), `__pycache__`, logs and run-time files,
raw recorder readings and the sweep's raw downloads (one was 126 MB, over GitHub's 100 MB limit); those were untracked,
not deleted. Small result records (ledgers, parlays, order journals, `follow.json`, `sim.json`, leads' state) are
committed; running recorders keep changing them, so they show as modified between commits. Before committing, check
that nothing large or secret is staged: `git add -A` once staged 2.2 GB here.

## 6. External endpoints and gotchas

**Kalshi** (reads need no auth; base used here `https://api.elections.kalshi.com/trade-api/v2`,
also `https://external-api.kalshi.com/trade-api/v2`)

- `GET /markets/{ticker}/orderbook` returns resting bids only (`yes_dollars`, `no_dollars`, `[price, size]`
  strings) sorted from the **lowest** price up, so `depth=N` gives the N worst levels; YES ask = 1 − best NO
  bid. On 15-minute crypto markets it ran a few seconds ahead of the market's own `yes_bid/ask` fields, and
  prices there are in 0.1¢ ticks.
- `GET /markets?series_ticker=&status=open|settled&limit=1000&cursor=`; batch lookup
  `GET /markets?tickers=a,b,c` (20 per call used).
- Prices are strings: `yes_bid_dollars`, `yes_ask_dollars`, sizes `yes_bid_size_fp`,
  `yes_ask_size_fp`. Threshold is `floor_strike` (14.5 means "15+") with
  `strike_type: "greater"`; player name is `yes_sub_title` before the colon. Settled
  markets carry `result: "yes"|"no"`.
- Tickers: event `{SERIES}-{YY}{MON}{DD}{AWAY}{HOME}` (date is the US local date), prop
  market `…-{TEAM}{INITIAL}{SURNAME}{digits}-{threshold}`.
- Prop series: NBA `KXNBAPTS`, `KXNBAREB`, `KXNBAAST`, `KXNBA3PT`, `KXNBAPRA`, `KXNBASTL`,
  `KXNBABLK`; NFL `KXNFLRECYDS`, `KXNFLREC`, `KXNFLRSHYDS`, `KXNFLPASSYDS`, `KXNFLPASSTDS`,
  `KXNFLANYTD`. Game lines: `KX{NBA|NFL}GAME`, `…SPREAD`, `…TOTAL`, `…TEAMTOTAL`. `…PROT`
  variants settle differently if a player exits early — not handled.
- History: `GET /markets/candlesticks?market_tickers=…&start_ts=&end_ts=&period_interval=60`
  (100 tickers per call worked). Recent trades: `GET /markets/trades?limit=1000&min_ts=`.
- Combos: markets in series `KXMVE…` carry `mve_selected_legs[{event_ticker,
  market_ticker, side}]`; collections at `GET /multivariate_event_collections?status=open`.
- **Rate limit:** unauthenticated bursts return 429 with no Retry-After. 0.35–0.6 s
  between calls was reliable. REST data can lag a few seconds; the WebSocket needs auth.
  Signed reads (owner's key, 2026-12-24) carry `X-Ratelimit-Limit: 600`, `X-Ratelimit-Cost: 10` per orderbook read,
  and 12 back to back all returned 200. The orderbook is live: polled every 0.25 s its top changed on every read
  (prices about every 1.4 s on BTC), and it is not behind a cache.
- **WebSocket** (docs.kalshi.com/websockets, read 2026-12-24; used by `bot/crossfast.py`): `wss://external-api-ws.kalshi.com/trade-api/ws/v2`
  (older `wss://api.elections.kalshi.com/trade-api/ws/v2` still works), handshake headers `KALSHI-ACCESS-KEY` /
  `-TIMESTAMP` / `-SIGNATURE` over `ts + "GET" + "/trade-api/ws/v2"`; any key, even for public channels. Subscribe
  `{"id", "cmd": "subscribe", "params": {"channels": ["orderbook_delta"], "market_tickers": [...]}}` → `subscribed`
  {sid}; then `orderbook_snapshot` {market_ticker, yes_dollars_fp, no_dollars_fp: [["0.0980", "2.62"], ...]} (resting
  bids per side, each at its own side's price, 0.1¢ ticks on crypto) and `orderbook_delta` {market_ticker,
  price_dollars, delta_fp, side, ts_ms}. One orderbook subscription per connection; add markets with
  `update_subscription` {sids: [sid], market_tickers, action: add_markets | delete_markets | get_snapshot}. `seq` counts
  messages per sid: on a gap resnapshot or resubscribe. A settled market gets an empty snapshot, then nothing. Kalshi
  pings after 10 s of silence (answer with pong). Errors {code, msg}: 27 = subscribing too fast. 200 connections per
  user. No fee for the feed is stated. Measured: ~1,000 deltas a second on a busy BTC 15-minute market, arriving a
  few ms after `ts_ms`; near the close one side of the book can empty out (no YES ask or bid).
- `expected_expiration_time` ≈ tip-off + 3h; `close_time` is days later. There is no
  game-date filter — use the ticker date or expected expiration.

**ESPN** (undocumented, no key, may change)

- **A User-Agent containing "bot" gets HTTP 403.** `net.py` sends `research-client/1.0`.
- Scoreboard: `site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=YYYYMMDD`.
  NFL: the default scoreboard can show last week; use `?week=N&seasontype=2&dates=YYYY`
  (date ranges return 400). Carries DraftKings spread/total only.
- Roster with injuries: `…/teams/{teamId}/roster` (NFL nests players under position
  groups with `items`).
- Game log: `site.web.api.espn.com/apis/common/v3/sports/{sport}/{league}/athletes/{id}/gamelog`
  — use `names` (unique) not `labels`; shooting stats are "made-attempted" strings.
- Props (DraftKings): `sports.core.api.espn.com/v2/sports/{sport}/leagues/{league}/events/{id}/competitions/{id}/odds/100/propBets?limit=1000&page=N`.
  Over/under pairs come as two items (over first); "… Milestones" types are the alt-line
  ladders; athlete id is inside `athlete.$ref`. `lastUpdated` is unreliable. **NFL items
  had no `odds` field on 2026-12-22.**
- Team abbreviations differ from Kalshi: NBA GS→GSW, WSH→WAS, NY→NYK, SA→SAS, NO→NOP,
  UTAH→UTA; NFL WSH→WAS, JAX→JAC.

**Polymarket international** (read-only from the US)

- `gamma-api.polymarket.com/events?slug=nba-det-okc-2026-12-22`; lists with `limit > 50`
  require `Accept-Encoding: gzip`. NBA `series_id=10345`, NFL `12185`. Fields:
  `sportsMarketType`, `line`, `bestBid`, `bestAsk`, `liquidityNum`, `feeSchedule`.
- Game lines are deep ($20k–$220k per market); player props are thin (hundreds of
  dollars, very wide spreads). Props are "O/U x.5", not "N+".
- Fee 0.05·p·(1−p), takers only.

**Polymarket US public data** (`https://gateway.polymarket.us`, no key)

- Games: `GET /v2/leagues/nba/events?limit=50` (moneyline only). All markets of one game:
  `GET /v1/events/slug/nba-{away}-{home}-{YYYY-MM-DD}` (3–4 MB, ~700 markets). Slugs use
  Polymarket abbreviations (gs, ny, sa, no, pho), so games are matched by start time.
- Player props: `sportsMarketType` `basketball_player_{points,rebounds,assists,threes,
  points_rebounds_assists}`, `line` N = "N or more" (Kalshi `floor_strike` N − 0.5),
  `metadata.playerName`, `bestBidQuote`/`bestAskQuote` `{value}` YES-dollar strings. No sizes
  there; per market `GET /v1/markets/{slug}/book` or `/bbo`. Names can differ from Kalshi
  ("Ron Holland II" vs "Ronald Holland II"). `feeCoefficient` on markets shows 0.11 (app
  tier), not the API rate.
- **Compared with Kalshi on 2026-12-23** (`research/compare_polymarket.py`, 15 games): Polymarket
  US lists almost every Kalshi rung plus more (PRA 766 lines vs 485; PTS 870 vs 662), starts
  PRA ladders lower on 70% of players (median 5 lower), and has steals/blocks for many more
  players plus quarter/half spreads and totals, team totals, race-to-points, double-doubles.
  The line a 25+ mpg player cleared in 90% of games is listed for 43% of players there
  (PRA) vs 9% on Kalshi. Headline asks differ by ±1–3¢ either way, but the best ask is often
  a dust order (< 1 contract on 12 of 40 sampled); buying 25 contracts cost the same as
  Kalshi's ask (median 0¢, cheaper on 1 of 33, dearer on 13).
- Fees (docs.polymarket.us/fees, read 2026-12-23): app/web takers 0.11·p·(1−p) under $10k
  30-day volume (0.10 / 0.09 / 0.0695 at higher tiers; 0.0695 for an account's first 7 days);
  API takers 0.0695 with 70% rebated until 2026-12-31; makers 0 at tier 1. Combos (2–10
  legs, same-game allowed, traded on an order book) have their own fee formula.
- Crypto up/down markets: events by tag, `GET /v1/events?tagSlug={bitcoin|ethereum|solana|xrp}-{5m|15m}&active=true`;
  market names differ by coin (`cpc-btc-updown-15m-…` but `cpceth-eth-updown-15m-…`), so guessing from the BTC
  name 404s. One market: `GET /v1/market/slug/{slug}` (note: `market`, singular), with the rule in `description`.
  A new 15-minute window's book can 404 for a minute or more after the window opens.
- Public price history: `GET /v1/price-history?symbol={slug}&timestamp.startTimestamp=&
  timestamp.endTimestamp=&fidelity=60` (hourly book-derived `longPrice`/`shortPrice`, max
  24 h per call, not trades). No public trade prints. Past games' events stay served; NBA
  props created after 2026-12-19 settle after stat corrections, so use ESPN box scores for
  results.
- Each game's event fetch is ~3.5 MB, so the per-game ladder is cached
  `POLYMARKET_TTL_S` = 1800 s; Polymarket prices can be up to 30 minutes old next to Kalshi's.
  Set `POLYMARKET_QUOTES = False` to skip them. A failure adds a slate warning, nothing more.
- **REST books are cached copies.** `/v1/markets/{slug}/book` and `/bbo` (gateway and api hosts, signed or not)
  come from Cloudflare with `Cache-Control: public, max-age=30`: up to 30 s old (`Age` header; compare
  `marketData.transactTime`). `/v1/market/slug/{slug}` is `cf-cache-status: DYNAMIC` (uncached, no depth). For live
  books use the market-data WebSocket `wss://api.polymarket.us/v1/ws/markets`: handshake headers X-PM-Access-Key /
  X-PM-Timestamp / X-PM-Signature over `ts + "GET" + "/v1/ws/markets"`; send
  `{"subscribe": {"requestId", "subscriptionType": "SUBSCRIPTION_TYPE_MARKET_DATA", "marketSlugs": [...]}}`
  (camelCase works; `_LITE` = BBO, `_TRADE` = trades; ≤ 100 markets a subscription); each change pushes the full
  book `{"requestId", "subscriptionType", "marketData": {marketSlug, bids, offers, state, stats, transactTime}}`,
  about 0.06 s after transactTime, ~10 a second on an active BTC window. An unlisted slug gets no reply and no
  error. `{"unsubscribe": {"requestId"}}` → `{"requestId", "unsubscribed": true}`. Docs: reads and streaming carry no
  fee; REST limit 25 requests/s per IP.

**Gemini prediction markets** (`https://api.gemini.com`, public, no key; developer.gemini.com read 2026-12-25)

- 15-minute crypto events `{COIN}15M{YYMMDDHHmm}` (the close, UTC): `GET /v1/prediction-markets/events/{ticker}` →
  `contracts[0]`: `instrumentSymbol` `GEMI-{COIN}15M{...}-UP` (YES = Up), `strike {type: "reference", value, availableAt}`
  (captured at the window's start), `resolutionSide` yes|no, `settlementValue` (an average, many decimals), `source`
  (Lukka: `LS-LRRR-XBTUSD`, `-ETHUSD`, `-SOLNUSD`, `-XRPUSD`), `quantityIncrement` / `priceIncrement` 0.01; the event has
  `volume` (units not stated). Lists: `/v1/prediction-markets/events?status=active|settled&limit=&search=BTC15M` (a
  search's total stops at 1,000); older events are still served by ticker (back to at least 2026-12-01). Book:
  `/v1/book/{symbol}`.
- Settles on Lukka's index, not CF Benchmarks like Kalshi and Polymarket, with its own strike: a window that ends near
  its start can settle one way on Gemini and the other on Kalshi (§3).
- WebSocket `wss://ws.gemini.com`, no auth for market data: `{"method": "SUBSCRIBE", "params": ["GEMI-...-UP@bookTicker",
  "GEMI-...-UP@depth10@100ms"], "id": n}` → `{"id": n, "status": 200}`; `UNSUBSCRIBE` the same way. bookTicker `{u, E (ns),
  s (lowercase symbol), b, B, a, A}`, "" for an empty side, real time; depth10@100ms `{lastUpdateId, symbol (lowercase),
  bids, asks}` every 0.1 s. Arrives here a median ~0.013 s after `E`.
- Fees (docs): taker 0.07·C·p·(1−p) for contracts listed since 2026-03-18; maker 0.0175, waived until 2026-12-31.
  Trading would need a Gemini account and API key (none exist; ask the owner first).
- Novig (sports only) showed no public API docs; Robinhood, Coinbase and Webull prediction markets mostly route to
  Kalshi's book (2026-12-25 web search, not re-checked), so they add no independent price.

**Python environment:** python.org builds lack system CA certificates; always pass the
certifi context (done in `net.py`). Never disable TLS verification. On the owner's Mac
the shell's `python3` can resolve to an unrelated virtualenv without `certifi`; use
`/Library/Frameworks/Python.framework/Versions/3.11/bin/python3` (has `certifi` and
`cryptography`, and is what the server runs on).

## 7. Trading reference (implemented in `bot/trade/`; not yet run against a real account)

Read from official docs and SDKs by sub-agents on 2026-12-22. Confirm the items marked
UNVERIFIED on the Kalshi demo exchange before trusting them.

**Kalshi** (docs.kalshi.com; official SDK `kalshi_python_sync` `auth.py`)
- Trading host `https://external-api.kalshi.com/trade-api/v2`; demo
  `https://external-api.demo.kalshi.co/trade-api/v2` needs its own demo.kalshi.co account
  and key. Keys: Ed25519 (default, PKCS#8 PEM) or RSA (PKCS#1). Headers `KALSHI-ACCESS-KEY`,
  `-TIMESTAMP` (ms, within 30 s), `-SIGNATURE` = base64 sign(`ts + METHOD + /trade-api/v2/path`),
  query excluded; RSA-PSS SHA-256, salt = digest length.
- **Orders (V2):** `POST /portfolio/events/orders` `{ticker, side: "bid"|"ask", count: "5",
  price: "0.6000" (YES price), time_in_force: immediate_or_cancel|good_till_canceled|
  fill_or_kill, self_trade_prevention_type, client_order_id, post_only (GTC only),
  expiration_time (unix s)}`. Buying NO at p = `ask` at 1 − p. The old `/portfolio/orders`
  write endpoints return 410 since June 2026 (reads still work). Reply 201 `{order_id,
  fill_count, remaining_count, average_fill_price}`; post-only cross → 400 `post only cross`.
- Cancel `DELETE /portfolio/events/orders/{id}?market_ticker=` (404 may mean wrong shard,
  not gone; after market close 409 `market_inactive`). Read `GET /portfolio/orders[/{id}]`
  (`status` resting|canceled|executed, `fill_count_fp`, `remaining_count_fp`,
  `yes_price_dollars`, `book_side`), `/portfolio/balance` (1 call/s), `/portfolio/positions`.
- **Before the first live order:** NBA props sit on exchange shard 3 and API orders do not
  move money between shards; fund shard 3 from the website or orders fail
  `insufficient_shard_balance`. Keys need location attestation to keep trading sports.
- Fees: prop series `fee_type: quadratic` → taker 0.07·C·p·(1−p), rounded up; makers pay 0.
  Game/spread/total series charge makers too (multiplier 0.25; 0.5 combos). Coefficients
  UNVERIFIED (fee PDF unreachable).
- Rate limits (Basic): writes 100 tokens/s, no burst (order = 10, cancel = 2); reads
  200/s. Prop markets trade in-game and close early when the threshold is hit; resting
  orders survive tip unless they expire, hence `expiration_time` before tip.
- Combos: `POST /multivariate_event_collections/{collection}` → combo ticker, then
  `POST /communications/rfqs`; 3 s confirmation window; 5,000 new combos/week. Not built.
- Terms: API for your own trading only; no redistribution; no spoofing or wash trades.

**Polymarket US** (docs.polymarket.us; official SDK `Polymarket/polymarket-us-python`)
- Keys: verified Polymarket US account (app; may need an invite code), then
  polymarket.us/developer → Key ID + base64 Ed25519 secret (shown once; first 32 bytes =
  seed). Headers `X-PM-Access-Key`, `X-PM-Timestamp` (ms), `X-PM-Signature` = base64
  Ed25519 of `ts + METHOD + path` (no query, no body). **No sandbox.**
- **API access (rechecked 2026-12-24):** the docs (`api-reference/authentication.md`,
  `getting-started/quickstart.md`) let any identity-verified retail account create keys in the
  developer portal, with no approval or conformance step; `trader-guide/onboarding.md` says
  individual traders skip the institutional onboarding. The conformance-and-written-approval
  clause read on 2026-12-22 (participant agreement s. I.19) is most likely in the institutional
  participant agreement, which is only downloadable inside that portal; the retail terms
  (polymarket.us/tos) render client-side and were not read. Higher rate limits for automated
  systems: email support. `config.POLYMARKET_US_APPROVED` now just means the owner has
  switched live Polymarket orders on.
- Orders: `POST /v1/orders` `{marketSlug, type: ORDER_TYPE_LIMIT, price {value, currency:
  USD} (YES price; for BUY_SHORT too, confirmed 2026-12-25: price 0.74 bought NO at ≤ 26¢, `avgPx` 0.7800 = NO at 22¢, and the order record's `principal` is the amount at the limit, not the fill cost), quantity, intent ORDER_INTENT_BUY_LONG|BUY_SHORT, tif
  TIME_IN_FORCE_IMMEDIATE_OR_CANCEL|GOOD_TILL_DATE, goodTillTime (UNVERIFIED: RFC 3339),
  participateDontInitiate (post-only), manualOrderIndicator AUTOMATIC}` with header
  `Idempotency-Key` (no client-id field). `GET /v1/order/{id}` (`state` ORDER_STATE_*,
  `cumQuantity`, `leavesQuantity`, `avgPx` — UNVERIFIED whether YES-side), cancel
  `POST /v1/order/{id}/cancel {marketSlug}`, open `GET /v1/orders/open`, balance
  `GET /v1/account/balances`, positions `GET /v1/portfolio/positions`.
- Fees: API takers 0.0695·C·p·(1−p) (70% rebate until 2026-12-31); makers 0. Rate limit
  20–25 requests/s (docs conflict).

## 8. Data sources evaluated

| Need | Free option (status 2026-12-22) | Paid option |
|---|---|---|
| NBA prop prices + alt ladders | ESPN `propBets` (DraftKings) — in use | The Odds API $30/mo (declined for now) |
| Sharp NBA main lines | Pinnacle guest API `guest.api.arcadia.pinnacle.com/0.1/leagues/487/matchups` and `/markets/straight` — responded with 100 NBA props, no alternates; unofficial; not integrated. Every keyless endpoint is a Cloudflare copy up to 15 min old (`Cache-Control: public, max-age=905`, `Age` up to ~900 s; checked 2026-12-25); uncached ones return 401 without a key | TheRundown $69/mo |
| NFL prop prices | none found (ESPN has lines without prices; Pinnacle guest had no NFL player props) | The Odds API; balldontlie $39.99/league |
| Stats | ESPN game logs — in use (last season: `gamelog?season=2026`). ESPN box scores `…/summary?event=` carry FGA/FTA/TOV/MIN, enough for usage % (`research/pull_box.py`). Basketball-Reference advanced page (PG/SG/SF/PF/C, USG%) responds; one fetch per day, they ask ≤ 20 requests/min. Defence vs position: Hashtag Basketball and FantasyPros pages respond (today only, HTML); ESPN positions are only G/F/C. `stats.nba.com` timed out again 2026-12-23 with browser headers; `cdn.nba.com` 403; balldontlie needs a key. nflverse releases for NFL | — |
| Injuries | ESPN roster/injuries — in use. Official NBA PDF every 15 min: `ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMPM.pdf` — not integrated | X API pay-per-read |
| Other free feeds seen responding | Bovada public JSON, Sleeper projections, PBP Stats, Open-Meteo | — |

## 9. Open questions the paper test must answer

1. Do flagged legs win more often than their price? (Is Kalshi lagging, or is the
   ESPN/DraftKings feed stale?)
2. Do they beat the closing price (closing-line value)?
3. Does `edge-parlay` beat `hit-rate-parlay` over the same slates?
4. What share of resting bids would have filled, and how did the filled ones do?

A 2–3% edge needs several hundred settled picks to separate from luck; closing-line
value shows direction in roughly 50–100.

## 10. Roadmap, in order

1. **Nightly paper loop.** Done as `trade loop paper --every 10` (sleeps until 3 h before
   the first tip, then snapshots + practice orders every 10 min, logs picks 45 min before
   the first tip, stops after the last tip) and `settle` the next morning. `nightly.sh` restarts it each morning
   (since 2026-12-26); it is not scheduled with launchd or cron, so a reboot ends it.
2. **Scheduled snapshots** — covered by the loop above while it runs.
3. **Closing-line value** in the ledger: entry price vs last pre-tip snapshot, and vs
   closing fair value. Show it in the strategy tabs.
4. **Second free reference** for NBA: Pinnacle guest API main lines; require agreement
   within ~2 points before a leg is a bet candidate.
5. **Refit the vig curve** from accumulated snapshots instead of one slate.
6. **Extend the backtest** to rebounds, assists, threes, PRA (scripts in `research/`).
7. **Resting-bid simulation:** from snapshots and trade prints, estimate fill rate and
   post-fill performance. The paper broker counts a bid filled only when a later
   snapshot shows the ask at or below it (no queue position, no trade prints), so its
   fill rate is a rough guide; 0 of 3 filled on 2026-12-22.
8. **Injury-report polling** and time-to-reprice logging.
9. **NFL** — blocked on a priced feed; needs the owner's decision on a paid source.
10. **Execution** — code done and tested offline (`bot/trade/`). Going live still needs the
    owner, in this order: demo key → `trade check demo` → `trade demo` cycles and compare
    with paper → confirm the UNVERIFIED fields in §7 → fund shard 3 → real key with small
    limits → `LIVE_ENABLED = True` → `trade live --live`. Polymarket US needs a verified
    account, a key and `POLYMARKET_US_APPROVED = True`. Start with resting limit orders and small size.
    Crypto (owner's plan, 2026-12-24): paper to ~100 trades with the Mac awake → owner verifies a Polymarket US
    account, deposits a small amount, saves the key in `~/.prop-edge/` → `crypto check` → one tiny order to
    confirm the §7 UNVERIFIED fields → `CROSS_LIVE["enabled"]`, `LIVE_ENABLED`, `POLYMARKET_US_APPROVED` → stop the
    paper loop, `crypto start --live` at $2 a trade for a week, comparing real fills with paper.

Ideas outside sports that the research rated worth a later look: resting orders in
weather and niche-sport markets, Kalshi's liquidity incentive payments, selling
over-bought YES in "mentions" markets (insider risk — tiny size). Rated as traps:
crypto 5–15 minute markets, long or longshot parlays, paid signal bots, copying
leaderboard wallets. Gemini as a third crypto venue (2026-12-25, §3): too thin, and its settlement differs from Kalshi's.
The 2026-12-25 sweep (§3) confirmed copying leaders as a trap and left five leads for forward paper tests: Rotten
Tomatoes NO before reviews, NO in Trump live-event mentions, NCAAMB 95–99¢ favourites, S&P/Nasdaq hourly favourites,
and election favourites; Kalshi liquidity-incentive bids would need a queue-aware paper test.

## 11. Ground rules for agents working here

- Report results as measured. Do not describe a flagged leg or a paper win streak as a
  proven edge; say what sample it rests on.
- Do not place orders, create accounts or keys, or add paid services without asking.
- Keep requests polite: cache, back off on 429, and never send the owner's name or
  email to an outside service.
- The ESPN and Pinnacle endpoints are unofficial. Handle their failure without
  crashing the slate (see the `warnings` list in `pipeline.build`).
- If a change alters a rule in section 4, update this file and `README.md` in the same change.
