# Drawdown notifications with MCP Events

**Decision — defer subscriptions.** The [Events extension](https://modelcontextprotocol.io/extensions/events/overview)
provides delivery semantics. A stateless calculation server has no scheduled data source,
subscription owner or durable delivery record. The following offline experiment tests the
trigger and replay rule only. It does not test a host or enable notifications.

Starting with a peak of 100 and a threshold of −10%, notify once when wealth crosses
from above the threshold to at or below it. Recovering above it rearms the trigger.
Replay the first observation twice to simulate an interrupted acknowledgement.

```python
from decimal import Decimal

threshold = Decimal("-0.10")
previous = Decimal(0)
events = []
for cursor, wealth in enumerate([100, 91, 89, 89, 96, 88], 1):
    drawdown = Decimal(wealth) / 100 - 1
    if previous > threshold >= drawdown:
        events.append((cursor, drawdown))
    previous = drawdown

seen = set()
for cursor, drawdown in (events[0], *events):
    if cursor in seen:
        continue
    seen.add(cursor)
    print(cursor, drawdown)
assert seen == {3, 6}
```

The two notifications occurred at observations 3 (−11%) and 6 (−12%).
The repeated delivery of observation 3 and the unchanged drawdown at 4 produced no new alert.

## Requirements before a pilot

- A separate, user-controlled scheduler must obtain wealth observations from okama for a
  versioned anonymous portfolio specification. Track the running peak, prior drawdown,
  observation timestamp and last processed cursor per subscription.
- Obtain explicit opt-in for the portfolio, threshold, cadence, destination and retention
  period. Authenticate the owner on every change. Never infer consent from a backtest.
- Persist pending events and stable event IDs across restarts. Retry with the same ID,
  deduplicate by subscription and event ID at the receiver and advance delivery state
  on acknowledgement. Test replay, missed observations and restart against a real host.
- Unsubscribe must revoke delivery, stop polling, cancel queued retries and delete the
  subscription and its retained data. Recheck consent before sending queued events.
  Until these controls exist, request a fresh drawdown calculation manually.
