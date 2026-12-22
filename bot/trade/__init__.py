"""Order execution: turn a priced slate into orders and send them to a venue.

Every mode runs the same code path. Only the broker at the end changes:

  plan    print the orders a cycle would send; nothing is recorded
  paper   simulated broker; fills are modelled from later price snapshots
  demo    Kalshi's demo exchange (mock money, separate demo account and key)
  live    real money on Kalshi (Polymarket US once its client is wired in)

Real money needs three things: config.LIVE_ENABLED = True, the --live flag on the
command line, and API credentials stored outside the project folder (see auth.py).
A file named KILL in data/trade/ stops all new orders and cancels resting ones.

Files: model.py (Order, Result, Broker interface), plan.py (slate -> orders),
risk.py (limits), journal.py (append-only order log), paper.py, kalshi.py,
auth.py (credentials and request signing), runner.py (one trading cycle).
"""
