# Algobani — Project Conventions

## What this is
India options paper-trading engine. 9 strategies running in a split morning/afternoon
GitHub Actions workflow against live Upstox market data. Paper only — never live orders.

## Standing Rules (NEVER override)
- **Paper only.** No live orders. No fabricated prices/fills/results.
- **No capital gate in paper mode.** Every strategy fires freely. Unlimited capital.
- **All 9 strategies ON by default.** Never disable unless owner says so.
- **1 lot per trade.** Each strategy uses its native R:R ratio.
- **Automatic everything.** No manual steps in the pipeline.
- **No secrets in source.** No Kite/Upstox API keys, tokens, or secrets in files/logs/chat.
- **Conflict = improve, never remove.** If strategies conflict, fix them, don't delete.
- **APK link after every monitor update.** Always provide the download link.

## Project Structure
```
india_trader/              # Core trading engine
  strategies/              # 9 strategy detectors + paper execution engine
    paper_exec.py          # PaperExecutionEngine — SL/TP/trailing/cooldown
    suite_live_sidecar.py  # ROSTER config, RiskParams per strategy
    suite_runner.py        # Strategy orchestration
    orb.py                 # S1: Opening Range Breakout
    supertrend_sma.py      # S2: Supertrend + SMA
    utbot_macd.py          # S3: UT Bot + MACD
    buffer_breakout.py     # S4: Buffer Breakout
    sma_rsi.py             # S5: SMA + RSI
    rsima_scanner.py       # S6: RSI-MA Scanner (daily)
    reversal_v1.py         # S7: Reversal
    ema9_ema15.py          # S8: EMA 9/15 V2
    three_candle.py        # S9: Three-Candle Top-Down V2
    common.py              # Shared utilities (is_chop, etc.)
  indicators.py            # SMA, EMA, RSI, ATR, MACD, Supertrend, UT Bot
  options_risk.py          # Capital/risk gates (bypassed in paper)
  paper_sim.py             # PaperEngine (position tracking)
  advanced_forward.py      # Forward simulation orchestration
  core.py                  # Core ORB/signal logic
deploy/                    # CI scripts and publishers
  cloud_paper_session.py   # Main session runner
  monitor_feed.py          # Generates data.json for monitor app
  mid_session_monitor_publisher.py  # Publishes every 5 min
  daily_goal_check.py      # Phase 11 goal tracking
  weekly_report.py         # Weekly reconciliation
mobile/www/index.html      # Android monitor app (Capacitor WebView)
tests/                     # Test suite (87 files)
config/                    # Strategy configs, holiday calendar
.github/workflows/         # CI/CD workflows
```

## Key Configs
- `config/strategies.json` — strategy enable/disable flags
- `trader/config.example.json` — trading parameters (capital, risk, etc.)
- `india_trader/strategies/suite_live_sidecar.py` — ROSTER with RiskParams per strategy

## Running Tests
```bash
pip install -e ".[dev]"
pytest tests/ -v
```

## APK Download
https://github.com/ambani5204/codex-india-day-trader/releases/download/monitor-apk/algobani-monitor-debug.apk

## Phase Status
- Phases 0-8, 11: CLOSED (all engineering done)
- Phase 9: IN PROGRESS (need ≥10 reconciled sessions; currently at session #3)
- Phase 10: WAITING (readiness report, after Phase 9)
- Phase A: IN PROGRESS (60-session First Goal; 2/60 done)
