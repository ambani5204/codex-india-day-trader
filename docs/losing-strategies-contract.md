# CHG-20261212-LOSS-EXITS — prepared before experiment

Restorepoint6cff80c. Eight unprofitable/cost-fragile strategies; S8unchanged. Fixed entry adaptations from priortraining research:S1buffer10;S2baseline;S3UTkey2ATR14confirm1;S4buffer.15%;S5SMA30RSI60/40;S7wick3tag.00025priorlevels;S9baseline;S10correctedcross/warmup/exitresearchadapter. These remain hypotheses,not qualified improvements.

For each:test originalbaseline,entryadaptationalone(if different),then adaptedentrywith3prespecifiedexits:SL20TP40;SL30TP45trailarm15distance10;SL30TP60trailarm20distance15. 38candidates. No actual leverage/lot/capital increase. Originalconsecutive-loss/cooldown/tradecaps remain. Riskoverride explicit to researchreplayonly;default pathunchanged. Stopchecks sampled5min,do not promise exactstop/trailfills.

Train527sessions:minimum100trades,PF1.2,positive net+doublecost;selectmaxtrainingPF. Selectedonly evaluated on176validation+176diagnosticfinal. Same50trades/PF1.2/positivecostnet/70%win qualification. Thresholds frozen; all dates alreadyseen. No promotion/deployment/configdatabase edits. Hypothetical7DTEATM15%IVqty65 research,not actualoptionsP&L. S6equity/SENSEXdatasets unavailable.

Rollback:stop invoking additiveCLI; researchreplay optionalargumentdefaults tooriginalrisk; sourcegitrevertcommit restoresadditivefiles/one optionalparameter. Inversepatchcheck/testbaselineequivalence. No tradesdeleted. Keep every failing candidate and selectedlatermetrics.
