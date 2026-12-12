# CHG-20261212-MACD-CONFIRM results, 12 December 2026

Seven variants tested on879 complete NIFTY sessions,2023-05-22..2026-12-11. Fixed10min MACD12/26/9 contrarianSMA200. First or second completed5min candle after setup must close beyond previous5min high/low. Momentum variant also requires rising/falling5min MACD histogram. Strength variant adds close in top/bottom third. No stop,target or trailing added. Costs/model unchanged. No execution/database/config changes.

| Confirmation | Exit | Training win/PF/trades | Validation win/PF/trades | Final diagnostic win/PF/trades |
|---|---|---|---|---|
| Baseline |10min|31.32%/.888/431|31.58%/.900/152|47.97%/1.648/148|
| Price |10min|36.48%/1.027/159|36.76%/1.282/68|56.25%/2.562/64|
| Price+momentum |10min|37.25%/1.068/153|37.31%/1.284/67|56.45%/2.567/62|
| Price+momentum+strength |10min|40.15%/1.264/132|37.74%/1.181/53|57.14%/2.956/49|
| Price |5min|29.56%/.682/159|33.82%/1.034/68|49.21%/2.263/63|
| Price+momentum |5min|30.07%/.682/153|32.84%/1.030/67|48.39%/2.202/62|
| Price+momentum+strength |5min|29.55%/.746/132|33.96%/1.008/53|46.94%/2.487/49|

Training selects strength+10minexit (PF1.264). Its validationPF1.181 fails1.2 threshold, validation doubled-cost proxy net-1697.07, final sample49 fails50 minimum,70%target fails. No promotion. Price+momentum+10minexit survives doubled costs in validation/final(+4964.41/+48073.96) but fails training doubled costs(-21184.46) and70% target. This is a diagnostic observation, not post-hoc replacement of training-selected candidate. More filters reduced sample and did not consistently improve qualification.

Final diagnostic drawdown in proxy rupees: baseline14033.88; price+momentum8185.03; strength5414.15. Lower trade count also reduces exposure; not an equal-capital portfolio comparison. All dates reused and previously inspected, so not fresh holdout evidence.

PROXY RESEARCH — NOT OPTIONS P&L. Hypothetical ATM7DTE fixed15%IV, assumedqty65, fees once and1point/side slippage. Actual IV,quotes,expiries/expiry-day exclusions and historical lot sizes unverified. Can't conclude future57% or70% win probability.

Tests:6 passed (confirmation predicates, completed-bar aggregation, cost accounting, future-session prefix invariance across6 variants). Synthetic test fixtures verify mechanics only. Baseline three partitions exactly match preceding study. Full research result privately persisted at trader/backtests/macd_confirmation_7.json with source hashes and all candidates.

Reproduce:

    python -m india_trader.macd_confirmation_research --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/macd_confirmation_7.json

Rollback: stop invoking new CLI; existing engine never imports/registers this module. Source revert of confirmation commit removes additive module/docs/tests without touching trades. Runtime configuration unchanged.
