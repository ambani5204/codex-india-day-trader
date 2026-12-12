# Losing-strategy repair experiment — 12 December 2026

Completed38prespecified entry/exit combinations for8losing or cost-fragile strategies on same879complete NIFTY sessions2023-05-22..2026-12-11. Training527sessions;176+176latersegments reserved for training-selected candidates. None passed trainingeligibility,so no latermetricselection or deployment. S8unchanged,S6equity/SENSEXmissing. Existinghistory/credentials/runtimeconfig untouched.

PROXY RESEARCH — NOT OPTIONS P&L:assumedATM7DTE15%IVqty65,estimatedfees+1point/side slippage,5minsampled stops/trails, no actualquotes/IV/expirycalendar. Reusedhistory,notfreshholdout. Protectivepositions caps/cooldownstops retainoriginalrisklimits. Trailingupdates do not create new trades;tests verifyoneOPEN/oneCLOSE.

| Strategy | Baseline training PF | Best tested PF | Highest training win among tested | Decision |
|---|---:|---:|---:|---|
|ORB|.929|.994|54.92%|REJECT_TRAINING|
|Supertrend+SMA|.954|.954 baseline|46.99%|REJECT_TRAINING|
|UT+MACD|.806|.884|41.54%|REJECT_TRAINING|
|BufferBreakout|.990|1.141|52.60%|REJECT_TRAINING|
|SMA+RSI|1.036|1.079|51.00%|REJECT_TRAINING|
|Reversal|.812|.924|50.13%|REJECT_TRAINING|
|ThreeCandle|.715|.715 baseline|47.32%|REJECT_TRAINING|
|RegisteredMACD50MA|.504|.614|32.19%|REJECT_TRAINING|

BestPF and highestwin may come from differentcandidates; not combined into invented strategy. No candidate exceeded frozenPF1.2+positive doublecost+100trainingtrades thresholds. All baseline training metrics reproduced precedingallstrategies report exactly.

Examplewhywin%insufficient:Buffer.15%entryalone452trainingtrades44.03%winsPF1.141net74014.65butdoublecost-19511.38. AddingSL30TP45trailarm15distance10 produces519trades52.60%winsPF.919net-39472.87anddoublecost-146696.81. Morewins butsmalleraveragewins/higherturnover erasesedge. EMA9/15notincludedhereorchanged. OriginalMACD10minSMA200confirmationstudy remainsseparatefromregisteredMACD50MA.

Researchreplay optionalrisk_override defaults tooriginalRISK, explicitdataclassreplace avoids mutableglobalconfig. Testchecks qty/capfixed,initialSLnotwider,allregistryriskunchanged. Synthetictrailingtestvalidatesone lifecycle only,not tradingedge. Sixfocusedtests pass.38candidatecountand8baselineequivalence assertions pass. Fullparameters/metrics/sourcehashes privateat trader/backtests/losing_strategies_38.json. No changesprovedqualified,no operationalpromotion.

Reproduce:

    python -m india_trader.losing_strategies_research --cache "C:/Users/Ambani Himanshu/himanshu_work/codex-india-day-trader/trader/backtest_cache" --out trader/backtests/losing_strategies_38.json

Rollback:stop invoking CLI. Sourcegitrevert repairresearchcommit removesadditivemodule/tests/docs andoptionalresearchriskargument. Inversepatchcheck verifiesreversalapplicability; neverdelete/restoretradeDBforthisresearch. No live strategyenablementaltered.
