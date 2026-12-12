# CHG-20261212-STRATEGY-TRAIN results — 12 December 2026

Completed63finite rule replays (7per9intraday strategies), NIFTY879complete sessions2023-05-22..2026-12-11. Training527sessions;validation176;final diagnostic176. All periods previously inspected:diagnostic only. Per-strategy baseline,early-entry windows,noon exclusion,5min price confirmation,and momentum confirmation tested. Actual engine replay maintains caps/cooldown/stops/targets; no filtering of completed-trade outcomes. Risk/SLTP unchanged. Hypothetical ATM7DTE15%IVqty65,estimated charges/slippage once:PROXY RESEARCH — NOT OPTIONS P&L. Option/IV/expiry/lot data still absent.

| Strategy | Highest training PF rule (descriptive) | Highest training PF | Decision |
|---|---|---:|---|
|S1 ORB|11:00–13:00|.943|REJECT_TRAINING|
|S2 Supertrend+SMA|price confirmation|1.061|REJECT_TRAINING|
|S3 UT+MACD|price confirmation|.885|REJECT_TRAINING|
|S4 Buffer breakout|baseline|.990|REJECT_TRAINING|
|S5 SMA+RSI|price confirmation|1.060|REJECT_TRAINING|
|S7 Reversal|before12|.856|REJECT_TRAINING|
|S8 EMA9/15|skip12:00–13:00|1.648|SUSPENDED_RESEARCH|
|S9 Three candle|before12|.923|REJECT_TRAINING|
|S10 registered MACD50MA|price confirmation|.505|REJECT_TRAINING|

Descriptive highestPF rows may fail minimum100trainingtrades. Selection enforces >=100trades,positive net,PF1.2,positive doubledcost. OnlyS8eligible; no other validation/final outcomes consulted to select replacements. S6daily equityscanner blocked by missing equitydataset; SENSEXcache absent.

S8selectedskipnoon:training129trades55.04%wins,PF1.648,proxy net55961.87,doubledcost29268.68;validation48trades31.25%wins,PF.527,proxy net-23746.43,doubledcost-33737.50;final39trades48.72%wins,PF1.419,proxy net13468.86,doubledcost5350.10. Fails validation profitability/costs/sample,finalsample and70%target. This explicitly demonstrates why training improvements are not automatically deployable.

Per-strategy training records/all63metrics/sourcehashes saved privately at trader/backtests/strategy_training_63.json. Runtime_changed=false; statuses here research metadata only,not edits to engine enablement. Original standaloneMACD10minSMA200confirmation experiment is separate from registeredS10current50MA implementation and not silently substituted.

Evidence:7focused tests pass including selection ignoring validation fields,rejection of costfailure,closed5minconfirmation delay,oppositeexit cancellation,engine accounting/UTequivalence. All9baseline training outputs reproduce prior all-strategies report exactly. Coverage63rules+9strategies assertions pass. No runtime/config/database/credential modifications. No qualification/promotion.

Reproduce:

    python -m india_trader.strategy_training --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/strategy_training_63.json

Undo research use:stop invoking CLI. Source rollback:git revert the trainingcommit on a clean researchbranch; no data deletion. Runtime is unaffected by additive CLI. No scheduled/repeated optimization job configured.
