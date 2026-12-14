# CHG-20261214-MINUTE-CANDLES
Status: staging only; not deployed.
Reason: existing UpstoxReader.candles requests minutes/5; owner requests independent local 1m collection.
Base: main at branch creation. Scope: additive collector and tests, no existing engine changes. Store closed index candles in separate local SQLite, retain first observation and append revisions for conflicting values. Explicit contract keys for options; no guessing symbols. Backfill one date at a time; missing data is not fabricated. No live orders.
Rollback: stop collector task if installed, retain SQLite and logs, return to main (`git switch main`). No production activation until offline tests, local rollback rehearsal and data access verified. Actual rollback not yet tested; branch is isolated and no production mutation is authorized. No credentials or market data committed.
Assumption: normal IST session 09:15–15:30; special sessions require separately validated calendar. Existing 5m trading stays unchanged.
