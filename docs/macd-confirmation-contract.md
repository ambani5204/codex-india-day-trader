# CHG-20261212-MACD-CONFIRM — prepared before experiment

Restore point09ee6e6. Add isolated research CLI, no execution edits. Fixed baseline10min MACD12/26/9 contrarianSMA200 and11:00–14:30 entries. Test price breakout, price+5min histogram slope, price+histogram+close in top/bottom third, each with10min or5min opposite-crossover exit:6 candidates plus baseline. Confirmation only on first/second completed5min bar strictly after10min setup closes; execution at next available5min open. Opposite10min setup cancels pending entries. Preserve15:25 flat, costs and same hypothetical option assumptions. No stop or target introduced.

Fixed chronological60/20/20 diagnostic split, reused dates disclosed. Training selection minimum100trades positive net/PF; evaluation minimum50trades,PF1.2,70%wins,positive doubled costs; no relaxation. Preserve original baseline exactly. Selection includes baseline; may return none.

Rollback: stop invoking new CLI. No detector registration/config/database changes. Verify import/default baseline consistency and prefix invariance before source publication. Source git revert of confirmation commit restores prior files without changing trade records.
