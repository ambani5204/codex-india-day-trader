# UT+MACD scenario results — 12 December 2026

NIFTY cache available only; no SENSEX cached dataset. Requested approximately900days, available879complete sessions over2023-05-22..2026-12-11. Incomplete sessions excluded, no invented days. S3 UT1ATR10,MACD12/26/9 same-bar confirmation,5min closed bars, entry at next5min open; SL30/TP50premium points,max4trades,3loss stop,15min loss cooldown,14:45entry cutoff,15:05flat. No trailing or separate5min confirmation added.

PROXY RESEARCH — NOT OPTIONS P&L. Hypothetical ATM7day options,qty65 assumed,fixedIV scenarios,estimated fee function once,1premium point slippage/side. Actual historical IV,expiry/lot/fee calendars and bid/ask/depth unverified. Five-minute sampled protective checks omit intrabar path; no precise stop fills claimed. Source data hashes and full trade audit privately retained in trader/backtests/utmacd_900day_proxy.json. Reused periods, no pristine holdout claim.

| Assumed IV | Trades | Win | PF | Proxy net | Proxy maxDD |
|---|---:|---:|---:|---:|---:|
|15% primary|862|36.89%|0.840|-110404.41|131017.57|
|10% sensitivity|864|38.19%|0.920|-53309.45|83461.99|
|25% sensitivity|863|35.81%|0.743|-188312.74|197371.78|

Primary15%IV:training528trades35.98%winsPF0.806;validation171trades37.43%winsPF0.784;final diagnostic163trades39.26%winsPF1.007. Primary exits227REVERSE,399EOD,142SL,94TP. Fees66334.06; gross after bid/ask slippage-44070.35. Engine rupee values summed without duplicate lot multiplication. Doubled-cost primary net-288798.47; stress subtracts extrafees+2premium points*qty on unchanged exit sequence and is not a full alternate-fill simulation.

13unit tests passed: new timing/provider/accounting checks plus original detector regression tests. Replay asserts every open matched close and no unresolved positions after15:05 in each modeled session. No runtime/config/database changes; all research-only. Not qualified; no promotion.

Reproduce:

    python -m india_trader.utmacd_research --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/utmacd_900day_proxy.json

Rollback: stop invoking additive CLI. Existing engine never imports this module. Source revert research commit removes additive module/tests/docs; no trade data removed.
