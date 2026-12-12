# All registered strategies research — 12 December 2026

Source feat/macd-crossover-paper,parent e2d315c. Scope exactly10registered suite detectors:9intraday completed,1daily equity scanner explicitly blocked. NIFTY only,879complete sessions,2023-05-22..2026-12-11. Available source49cachedchunks; actual days short of900. No fabricated dates. Read-only sourceSHA256s and20592 scenario close records retained privately in trader/backtests/all_strategies_900day_proxy.json.3IVscenarios per strategy,27completed. Each strategy independent; do not sum into a real shared-capital portfolio.

PROXY RESEARCH — NOT OPTIONS P&L. Hypothetical7DTE ATM options,fixedIV15%primary,10/25%sensitivity,assumedqty65,existing estimated fees once,1premium point/side slippage. Stops sampled every5min,not continuous intrabar quotes; historical option quotes,expiries,lot/IV/charge changes unverified. Actual source detectors/defaults and suite risk/loss rules captured; this is not identical to deployed laptop engine or latest MACD confirmation experiment.

| Strategy | Trades | Primary win | PF | Proxy net INR | Proxy DD INR |
|---|---:|---:|---:|---:|---:|
|S1 ORB|808|42.33%|.959|-36550.50|105558.71|
|S2 Supertrend+SMA|1139|36.00%|.868|-150642.29|215370.83|
|S3 UT+MACD|862|36.89%|.840|-110404.41|131017.57|
|S4 Buffer breakout|1161|43.07%|1.021|27571.80|65653.31|
|S5 SMA+RSI|1233|44.93%|.995|-5691.31|90149.23|
|S7 Reversal|748|39.17%|.850|-123907.35|129481.41|
|S8 EMA9/15|296|49.32%|1.350|86153.80|29794.99|
|S9 Three candle|195|42.05%|.821|-33595.74|55932.46|
|S10 standalone MACD50MA|425|36.94%|.648|-115419.75|120381.64|

S6 RSIMA scanner:BLOCKED_DAILY_EQUITY_HISTORY_REQUIRED. Daily positional equity strategy cannot be assessed as five-minute index-options trade strategy. SENSEX absent fromcache,notrun. Zero/blocked data never represented as zero loss or passed strategy.

S8 highest primary fullperiodPF1.350 but validation65trades40%winPF.865,net-8277.45, doubledcost-21870.64. Training176trades51.70%PF1.411,final55trades52.73%PF1.853. Primary doubledcost fullperiod+24678.54 but25%IV sensitivity fullperiod doubledcost-28619.91. Cannot claim consistent edge/promotion from aggregate result. No70%win result. S4barelypositivePF1.021 fails fullperiod doubledcost(-213271.61). All detailed partition/scenario numbers preserved.

S10here is literal registered50MA detector with configured30/50SLTP,not separate10minSMA200+5minconfirmation research. Its adapter gates opposite crosses on entry window/MA and does not implement expiry exclusion; this source limitation is not silently fixed during comparative test. Full source fingerprints allow reproducing exact behavior. S8/S9adapters may internally suppress detector exceptions; no independent instrumentation of those catches. Treat these as research limitations, not validated live behavior.

Evidence:5focused unit tests pass(registry/risk coverage,S3prior-run equivalence,prior-day state restored,timing,quote/accounting checks). All3S3scenarios reproduce preceding UT study exactly. Coverage assertion9results+1blocked=10registryentries passes. Every modeled open/close balanced with no unresolved model positions at session end. No engine/config/database/credential edits and no deployment.

Run:

    python -m india_trader.all_strategies_research --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/all_strategies_900day_proxy.json

Rollback: stop invoking additive CLI. Source revert research commit removes additive script/docs/tests; trade records untouched. Independent runtime unaffected; no source rollback registry entry claimed.
