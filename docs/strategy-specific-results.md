# Strategy-specific improvement experiments — 12 December 2026

Completed27candidates:baseline+2individual logic/parameter alternatives for each9intraday strategies. Fixed527training/176validation/176final sessions across879complete NIFTY days2023-05-22..2026-12-11. Original day/engine risk controls preserved. All metrics are PROXY RESEARCH — NOT OPTIONS P&L,assumedATM7DTE15%IVqty65,estimatedfees/slippage; actualquotes/expiry/calendar/IV absent. Dates previouslyseen, no freshholdout claim.

| Strategy | Targeted change | Training PF baseline -> best alternative | Decision |
|---|---|---|---|
|ORB|10point breakout buffer; compare shorter15minrange|.929 -> .994|Buffer reduced loss but stillnegative;shorter range worse|
|Supertrend+SMA|SMA30,ATRmultiplier4,period10/14|.954 -> .909|Both alternatives worse in profitability despite higher win%|
|UT+MACD|UTkey2,ATR14,1barconfirmation|.806 -> .860|Smaller loss,stillnegative|
|Buffer breakout|buffer.15%;alternative30minreference+.2%|.990 -> 1.141|.15%better,positivebasecost but losesdoublecost|
|SMA+RSI|RSI60/40,SMA30|1.036 -> 1.079|HigherPF,stillfailscoststress|
|Reversal|wick/body3,tighter.025%tag,priorlevels|.812 -> .924|Reducedloss,stillnegative|
|EMA9/15|angle25/30,body90%|1.411 -> 1.213|Baseline better;alternatives32/57trades fail100minsample|
|Three candle|setupbody>=60%/70%|.715 -> .508|Both worsen profitability/reduce sample|
|Registered MACD50MA|correctcross+alwaysoppositeexit+priorhistory;optionalpriceconfirm|.504 -> .605|Correctedlogicmoretrades/largerabsolute loss;notprofitable|

"Best alternative" is descriptivetrainingPF, not qualified/promotionselected. Selected gate100tradesPF1.2positive net+doublecost. OnlyEMA9/15baselineeligible;no newalternativequalified. EMA9/15unchangedbaseline validation65trades40%winsPF.865,net-8277.45;final55trades52.73%PF1.853. ThereforeSUSPENDED_RESEARCH;allothersREJECT_TRAINING. Rejected candidates not selected/replaced using later data.

Buffer.15%variant training452trades44.03%wins,PF1.141,net74014.65,doublecost-19511.38. Reversalpriorlevels381trades43.57%winsPF.924,net-28342.91. SMA30RSI60/40 training618trades45.47%winsPF1.079,net41181.33,doublecost-86572.75. Higherwin alone does not meet profitability/cost criteria. No70%claim.

No productiondetector/config rewritten:all newlogic is isolated research adapter. RegisteredMACDresearchcorrects knowncross comparison/window-gatedexit,with explicit50MAwarmup from priorhistory; not promoted. DailyS6stillblocked by missingequityhistory;SENSEXno cache. Broader daily/equitytest not fabricated.

Fullsourcecachehashes/all27paramsets/trainingresults/selectedlatermetrics retained privately at trader/backtests/strategy_specific_27.json. Sixfocusedtests pass:variantcoverage,correctedMACDcross exitoutsideentrywindow,trainingselection/costabstention,causal5minconfirmation,baselineengineequivalence/priorstaterestore. All9baseline training results exactlymatch priorreport. Runtime_changed=false.

Run:

    python -m india_trader.strategy_specific_research --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/strategy_specific_27.json

Rollback:stop invoking CLI. Sourcegitrevert specificresearchcommit removes additivefiles;no trade history,credentials,database or deployedsettings touched. Inversepatchcheck recorded duringcommitverification. These are tested improvements/rejections in research;no unsupported implementation promoted.
