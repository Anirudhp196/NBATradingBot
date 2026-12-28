#!/bin/sh
# Keeps the NBA paper loop going night after night. `run.py trade loop paper` stops after the day's last
# tip, so this waits until 08:00 the next morning and starts it again. A loop that crashes is restarted
# after 5 minutes. Paper only: it never passes --live.
#   start: nohup ./nightly.sh >> data/loop.log 2>&1 &      stop: touch data/NIGHTLY_STOP (and kill the loop)
cd "$(dirname "$0")" || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.11/bin/python3
echo $$ > data/NIGHTLY_PID
while [ ! -f data/NIGHTLY_STOP ]; do
  echo "$(date '+%m-%d %H:%M') nightly: starting the paper loop"
  if "$PY" -u run.py trade loop paper --every 10; then
    # wall-clock wait in 60 s steps: a single long sleep would pause while the Mac sleeps and overshoot
    "$PY" -c '
import datetime as d, os, time
n = d.datetime.now()
t = n.replace(hour=8, minute=0, second=0, microsecond=0)
if n >= t:
    t += d.timedelta(days=1)
print(f"{n:%m-%d %H:%M} nightly: next start {t:%m-%d %H:%M}", flush=True)
while time.time() < t.timestamp() and not os.path.exists("data/NIGHTLY_STOP"):
    time.sleep(60)
'
  else
    echo "$(date '+%m-%d %H:%M') nightly: the loop exited with an error; restarting in 5 minutes"
    sleep 300
  fi
done
echo "$(date '+%m-%d %H:%M') nightly: stopped (data/NIGHTLY_STOP)"
rm -f data/NIGHTLY_PID
