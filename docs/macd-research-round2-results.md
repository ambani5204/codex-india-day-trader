# Round 2 completed, 12 December 2026

72 candidates evaluated on same879 complete NIFTY sessions (2023-05-22..2026-12-11), including48 newly specified hypotheses. PROXY RESEARCH, not actual options P&L. Same pricing/fees/expiry limitations as round1. Source data read only; execution registry/settings/database unchanged.

Training-selected candidate unchanged: contrarian15min EMA50. Validation103trades43.69% wins PF1.106; final108trades37.04% wins PF1.052; both fail doubled costs. Best training PF among trend variants0.955; among trend+zero-line variants0.823. Neither family offers a positive training edge under this proxy.

Highest diagnostic-final win rate among all72:47.97%, contrarian10min SMA200; trainingPF0.888 and validationPF0.900, so selecting it after viewing final results would be cherry-picking. No candidate reached70% in final period. One candidate survives doubled-cost net in validation and final; that alone does not satisfy the frozen training selection/70%/sample/PF qualification contract. Full72 results retained privately at trader/backtests/macd_research_72.json.

Evidence:4 unit tests pass; original24 candidates reproduce all original metrics exactly. Default CLI without --expanded remains original24, serving as reversible research toggle. Runtime deployment unchanged. Added sorting of input session mapping before building indicator history, preventing dependency on caller dictionary order.

Run: python -m india_trader.macd_research --expanded --cache <existing-cache-directory> --out trader/backtests/macd_research_72.json

Conclusion:70% target not achieved; no new candidate promoted. This MACD family needs actual contract-backed expiry/quote validation and independent forward evidence before qualification; further blind MA/timeframe tuning is unsupported by this experiment.
