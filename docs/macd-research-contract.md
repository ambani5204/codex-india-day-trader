# CHG-20261212-MACD-RESEARCH — prepared before research implementation

Reason: audit revealed double quantity multiplication in options_backtest._extended_metrics and future-data contamination in its IV history selection. Prior reported rupee returns are unreliable. Do not use them to qualify strategies.

Research specification: MACD 12/26/9; 5, 10, 15 minute completed bars; SMA/EMA lengths 20,50,100,200 (24 candidates). Entries at next available five-minute open after signal close between 11:00 and 14:30 IST. Bearish crossover above MA buys put; bullish crossover below MA buys call. Exit on opposite crossover regardless of entry window or MA, or 15:25. Carry indicator warmup across dates. Exclude incomplete sessions. Freeze candidate family before viewing results.

Evaluation: chronological 60/20/20 split by session. Select on training profit factor with at least 100 trades, then evaluate validation (50 trades minimum) and diagnostic final segment (50 minimum). Require 70% wins, positive net, PF >=1.2 and positive doubled-cost results on validation and final. All dates were potentially previously inspected: final segment is diagnostic, not pristine holdout. No automatic execution promotion.

Premium sensitivity is PROXY RESEARCH: hypothetical ATM seven-calendar-day contracts, fixed 15% IV, assumed 65 quantity; actual historical contract lot sizes, expiry calendar and historical bid/ask unavailable. No claim of actual options P&L. No expiration-day qualification possible without calendar. Charges use existing fee function once, plus 1 premium point per side; doubled-cost stress doubles both fees and slippage. No stop/target added to crossover hypothesis.

Restore point: parent source commit d06c477. Scope: new research module and report only; no engine, database, broker credentials or deployed configuration changes. Rollback: remove this additive module/report from use; existing runtime remains unchanged. Reversal test: research module imports no runtime registration and requires explicit CLI invocation. No destructive data rollback required.
