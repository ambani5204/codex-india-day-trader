# CHG-20261212-MACD-R2 — prepared before code and results

Parent restore point 82eea7a. Add two alternative hypotheses to original contrarian MACD/MA filter: trend-aligned MA; trend-aligned MA plus MACD line above zero for calls/below zero for puts. All 24 original timeframe/MA combinations retained per hypothesis: 72 total, 48 new. Original MACD12/26/9,11:00–14:30 entry,opposite crossover/EOD exits and costs unchanged. Preserve original results file.

Selection remains training only, minimum100 trades; validation/final minimum50 trades,70% wins,PF1.2,positive doubled-cost net. No threshold relaxation. All periods reused/diagnostic. Keep every candidate including losses. Actual expiry calendar unavailable, no expiry-day compliance/qualification. Pricing is hypothetical proxy.

Rollback: CLI without --expanded retains original24 hypothesis set. New flag never affects registered engine strategies. Verify flag default/selection filter and original tests; source git revert of this additive research commit restores prior CLI. No database/config/deployment mutations.
