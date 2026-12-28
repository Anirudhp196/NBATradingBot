"""Where the time goes on each real order: our signal (Mac clock) vs Polymarket's move and our order (Polymarket's clock)."""
import json, statistics as st, sys
sys.path.insert(0, ".")
from bot import fastlive as FL

last = {}
for line in open("data/crypto_fast/live_timing.jsonl"):
    d = json.loads(line)
    last[d.get("client_id")] = {**last.get(d.get("client_id"), {}), **d}

rows, recv = [], []
for d in last.values():
    t0 = d.get("t_signal")
    mv = FL._ts(d.get("past_limit_pm_ts") or d.get("pm_moved_pm_ts"))
    ct = FL._ts((d.get("order_times") or {}).get("createTime"))
    for r in d.get("trace") or []:
        if r[6] and r[1] is not None:
            recv.append(t0 + r[1] - FL._ts(r[6]))
    if t0 and mv and ct:
        rows.append((d["coin"], d["side"], round(mv - t0, 3), d.get("send_s"), d.get("post_s"), round(ct - t0, 3),
                     d.get("pm_clock_order_to_past_limit_s")))

print("coin side | PM gone (s after our signal) | sent | POST round trip | order at PM | late by")
for r in rows:
    print(*r)
gone = [r[2] for r in rows]; at = [r[5] for r in rows]; late = [r[6] for r in rows if r[6] is not None]
print("n", len(rows))
print("PM price gone after our signal: median", st.median(gone), "min", min(gone), "max", max(gone),
      "| before our signal:", sum(g < 0 for g in gone), "| before our send:", sum(r[2] < r[3] for r in rows))
print("our order at PM after signal: median", st.median(at), "min", min(at), "max", max(at))
print("late by: median", st.median(late), "min", min(late), "max", max(late))
recv.sort()
print("book arrival here minus its Polymarket stamp (network + clock offset): min", round(recv[0], 3),
      "median", round(st.median(recv), 3), "n", len(recv))
