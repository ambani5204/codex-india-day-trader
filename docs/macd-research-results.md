# MACD finite research outcome, 12 December 2026

Source: existing laptop UPSTOX_V3_HISTORICAL NIFTY five-minute cache. Range 2023-05-22 through 2026-12-11; 879 complete sessions. Incomplete sessions excluded. Requested approximately 900 sessions: actual available complete count is 879. No data invented or downloaded.

24 predefined candidates: timeframes 5/10/15 minutes, SMA/EMA, lengths 20/50/100/200; fixed MACD12/26/9 and user's contrarian price/MA entry filter. Chronological 60/20/20 partitions; all configurations retained. Crossover exits independent of entry window; next five-minute open used; EOD15:25.

Training-selected candidate: 15min EMA50. Training:300 trades,42% wins,PF1.208. Validation:103 trades,43.69% wins,PF1.106. Diagnostic final:108 trades,37.04% wins,PF1.052. Both evaluation segments negative under doubled costs. Target70% failed. No candidate qualified or deployed. Dates previously examined mean final segment is diagnostic, not pristine holdout.

PROXY RESEARCH — NOT OPTIONS P&L. Hypothetical seven-day ATM pricing, fixed15% IV, assumed65 quantity and existing estimated UPSTOX charges once, 1pt slippage/side. No actual historical bid/ask, contract lots, market-specific expiry calendar or expiry-day exclusion. This study evaluates sensitivity, not full compliance with the requested expired-contract strategy. Engine settings unchanged.

Earlier backtester audit: _extended_metrics multiplies engine's rupee net_pnl/fees by lot size again. Its session_start_idx can include future candles in volatility history. Reported prior rupee P&L cannot support strategy qualification. Separate research module avoids these errors; original backtester remains to be repaired and revalidated.

Validation: python -m unittest tests.test_macd_research -v:3 passed. Tests cover full-bar aggregation, unchanged-price losses after theta/charges, cost stress, and no repeated quantity multiplication. Full results and source SHA256 hashes saved privately at trader/backtests/macd_research_24.json. No private candle data committed.

Reproduce from repository root:

    python -m india_trader.macd_research --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/macd_research_24.json

Rollback: this CLI is additive and does not register detectors or change runtime. Stop invoking it to restore prior behavior; source removal via git revert of the research commit preserves all existing history. Runtime isolation verified by inspection of module imports and absence of execution-registration edits.
