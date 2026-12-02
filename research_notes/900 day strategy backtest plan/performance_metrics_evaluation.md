# Performance Metrics & Evaluation Framework for Intraday Options Buying Strategies (Indian Equity)

## 1. Essential Metrics for Evaluating an Intraday Options Buying Strategy

### Takeaway
A complete strategy report card requires a layered set of metrics: return metrics (total P&L, CAGR), risk-adjusted metrics (Sharpe, Sortino, Calmar), trade-level metrics (win rate, profit factor, expectancy, payoff ratio), and drawdown metrics (max drawdown, average drawdown, recovery time). No single metric is sufficient; they must be evaluated together.

### Cited Findings

#### 1.1 Risk-Adjusted Return Ratios

**Sharpe Ratio**
- Formula: (Strategy Return - Risk-Free Return) / Standard Deviation of Returns — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- "The lingua franca of strategy comparison." Above 1 is generally considered good for a retail strategy; above 2 is excellent, but double-check for overfitting — [DEV Community - Sharpe vs Sortino vs Calmar](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- Limitation: treats upside and downside volatility the same, which is particularly problematic for options buying where the return profile is intentionally asymmetric (capped loss at premium, unlimited upside) — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- Annualizing daily Sharpe by multiplying by sqrt(252) assumes square-root-of-time scaling. Serial correlation can make that conversion misleading (see Andrew Lo's work on Sharpe estimation) — [Ryan Wright Substack](https://ryanswright.substack.com/p/screw-your-sharpe-ratiosthe-most)

**Sortino Ratio**
- Formula: (Strategy Return - Target Return) / Downside Deviation (standard deviation of only negative returns) — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- More appropriate for options buying strategies because it only penalizes downside volatility. A large gap between Sortino and Sharpe suggests volatility is mostly on the upside (desirable for options buyers) — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- The minimum acceptable return threshold chosen changes the result, so it must be stated — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)

**Calmar Ratio**
- Formula: Annualized Return / Maximum Drawdown — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- Especially useful for leveraged or trend-following strategies. Only as meaningful as the test period; a backtest without a real crash understates drawdown — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- Minimum Calmar floor for passing prop firm challenges: target / drawdown, with roughly 2x that for reliable passing (e.g., >= 2.0 for a 10%/10% challenge) — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)

#### 1.2 Trade-Level Metrics

**Win Rate**
- Percentage of trades that are profitable. Win rate alone does not determine profitability — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)
- A 35% win rate paired with a 4:1 reward-to-risk ratio produces positive expectancy. The same 40% win rate is positive at 2:1 R:R but negative at 1:1 — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)
- For options buying strategies, win rates of 30-45% are typical because most trades hit SL; the edge comes from payoff ratio — inference from strategy characteristics

**Profit Factor**
- Formula: Gross Profit / Gross Loss (sum of all winning trades / sum of all losing trades)
- Below 1: losses exceed profits. Exactly 1: break-even. Above 1: profits exceed losses — [Pineify](https://pineify.app/what-is-a-good-profit-factor-trading)
- Whether 1.5 or 2 is good "depends on costs, sample coverage, drawdown and performance on data not used to select the strategy" — [Pineify](https://pineify.app/what-is-a-good-profit-factor-trading)
- Algobani EMA 9/15 backtest profit factor: 1.37 — [Phase 11 targets, project doc]

**Expectancy (E-value)**
- Formula: (Win Rate x Average Win) - (Loss Rate x Average Loss) — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)
- Positive expectancy = edge over many trades. Sample size: ~30 trades for preliminary, 50+ for reliable, 100+ for sound conclusion — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)
- In R-multiple terms: most profitable strategies produce 0.2R-0.6R per trade; sustained >0.5R over 100+ trades is excellent — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)
- Dollar terms benchmarks: scalpers $15-$80/trade, day traders $40-$150, swing $60-$200, trend followers $80-$300 — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)

**Payoff Ratio (Average Win / Average Loss)**
- Also called reward-to-risk ratio or average R:R
- Three levers for improving expectancy: increase average win, decrease average loss, or raise win rate carefully. Cutting average loss is usually the fastest route — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)

#### 1.3 Drawdown Metrics

**Maximum Drawdown (MDD)**
- Largest peak-to-trough decline in equity. Recovery required grows non-linearly — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/):
  - 10% drawdown needs 11.1% recovery
  - 20% needs 25%
  - 30% needs 42.9%
  - 50% needs 100%
- For prop firms, max drawdown is typically capped at 4-10% of account. Daily loss limit: 2-5% — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)

### Inferences
- For Algobani's options buying strategies, **Sortino ratio is the primary risk-adjusted metric** because Sharpe penalizes upside volatility which is desirable in options buying
- **Profit factor 1.37** (EMA 9/15) is a viable but not exceptional baseline; the target should be to find strategies with PF >= 1.5
- With SL 30 / TP 50 on NIFTY (payoff ratio 1.67:1), the break-even win rate is ~37.5% before costs. With costs (~Rs 55-67/round trip on a ~Rs 300-500 premium lot), break-even shifts to ~40%
- All metrics should be computed on the full 900-day backtest AND on rolling windows (90-day, 180-day) to detect regime sensitivity

### Gaps
- No reliable source found for options-buying-specific Sharpe/Sortino benchmarks for Indian markets
- Ernie Chan's and Andreas Clenow's specific threshold recommendations could not be accessed in this search


## 2. Risk-Adjusted Returns for Options Buying (Asymmetric P&L)

### Takeaway
Standard Sharpe ratio undervalues options buying strategies because it treats the positive skewness (occasional large wins) as "risk." Sortino ratio, Omega ratio, and skewness-adjusted metrics are more appropriate. The asymmetric payoff profile (max loss = premium paid, theoretically unlimited upside) requires special handling.

### Cited Findings
- Sharpe "treats both upside and downside volatility as risk" making it unsuitable as the sole metric for asymmetric strategies — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Option buying: many small losses, occasional large winners, high return variability. Option selling: many small profits, high win rate, rare but very large losses — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Must evaluate tail risk, leverage, drawdown, and hedge cost — not just win rate — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Two traders with a Sharpe near 1.4 can have very different profits because their risk budgets differ. The ratio shows efficiency, not how much capital was at risk — [Ryan Wright Substack](https://ryanswright.substack.com/p/screw-your-sharpe-ratiosthe-most)
- Report several ratios rather than one. A high Sharpe with a low Calmar warns of hidden tail risk; a Sortino well above Sharpe suggests favorable volatility — [DEV Community](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)

### Recommended Approach for Algobani
For options buying strategies with asymmetric returns:

1. **Primary metric: Sortino Ratio** — uses only downside deviation, so large winners are not penalized
2. **Secondary: Modified Sharpe** — compute using daily P&L (not trade-level returns) to smooth the distribution
3. **Skewness of daily returns** — positive skew confirms the options-buying profile is working (occasional big wins)
4. **Kurtosis** — high kurtosis with positive skew = fat right tail = desirable for buyers
5. **Omega Ratio** — ratio of probability-weighted gains above threshold to probability-weighted losses below threshold; handles any distribution shape
6. **Tail Ratio** — 95th percentile return / 5th percentile return; for options buyers should be > 1.0

### Inferences
- Since Algobani uses Black-Scholes modelled premiums (not real historical option premiums), the modelled returns will likely understate the kurtosis/skewness seen in real option prices. Real options exhibit volatility smile effects that BS doesn't capture
- The delta-approximation used for premium calculation (SL/TP in underlying points, converted via delta ~0.5) adds noise to the return distribution but should be acceptable for paper trading evaluation

### Gaps
- Omega ratio benchmarks for intraday options strategies not found in search results
- Impact of BS modelling vs real premiums on risk metric accuracy not quantified in literature found


## 3. Realistic Performance Benchmarks for Indian Intraday Options Strategies

### Takeaway
Based on Algobani's own backtest data and industry sources, a profitable intraday options buying strategy in India should target Sharpe >= 1.0, profit factor >= 1.3, and win rate >= 40% (with payoff ratio >= 1.5:1). Exceptional would be Sharpe >= 2.0, PF >= 2.0, win rate >= 50%.

### Cited Findings

**Sharpe Ratio Benchmarks (general, applicable to Indian market)**
- Sharpe 0.5: roughly 10-17% chance of passing prop firm evaluation — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- Sharpe 1.0: ~54% pass rate on standard rules, ~38% with trailing drawdown — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- Sharpe 1.5: ~40-55% pass rate — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- Sharpe 2.0: ~60-75% pass rate — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- Break-even on typical fees: Sharpe 1.1-1.5 — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- Calibration tiers: break-even after 3-6 months = Sharpe near zero; 10-15% annual gains with 5% drawdowns = 0.5-1.0; consistent monthly profits with small drawdowns = 1.5+ — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)

**Algobani's Own Backtest Evidence (from Phase 11 project doc)**
- EMA 9/15 NIFTY over 900 trading days: +Rs 68,089 total = ~Rs 75/day average — [Phase 11 targets]
- Profit factor 1.37 — [Phase 11 targets]
- Daily expected: +Rs 75, optimistic (+1 sigma): +Rs 450, pessimistic (-1 sigma): -Rs 300 — [Phase 11 targets]
- Weekly expected: +Rs 375, monthly expected: +Rs 1,650 — [Phase 11 targets]
- Hard stops: day -Rs 600, week -Rs 2,000, month -Rs 5,000 — [Phase 11 targets]

**Profit Factor Thresholds (industry consensus)**
- Below 1.0: losing strategy
- 1.0-1.2: marginal, likely not viable after costs
- 1.2-1.5: viable but needs large sample confirmation
- 1.5-2.0: good, solid edge
- 2.0-3.0: very good
- Above 3.0: exceptional, or likely overfitted / small sample

### Algobani-Specific Benchmark Table

| Metric | Minimum Viable | Good | Exceptional | Algobani EMA 9/15 |
|--------|---------------|------|-------------|-------------------|
| Sharpe (daily, annualized) | >= 0.5 | >= 1.0 | >= 2.0 | TBD (compute) |
| Sortino (daily, annualized) | >= 0.7 | >= 1.5 | >= 3.0 | TBD |
| Calmar | >= 0.5 | >= 1.5 | >= 3.0 | TBD |
| Profit Factor | >= 1.2 | >= 1.5 | >= 2.0 | 1.37 |
| Win Rate | >= 35% | >= 45% | >= 55% | TBD |
| Payoff Ratio (avg W / avg L) | >= 1.3 | >= 1.8 | >= 2.5 | ~1.67 (SL30/TP50) |
| Expectancy per trade (R) | >= 0.1R | >= 0.3R | >= 0.5R | TBD |
| Max Drawdown (% of capital) | <= 20% | <= 10% | <= 5% | TBD |
| Max Consecutive Losses | <= 10 | <= 7 | <= 5 | TBD |
| Recovery Factor (net profit / MDD) | >= 1.0 | >= 3.0 | >= 5.0 | TBD |

### Inferences
- Algobani's EMA 9/15 at PF 1.37 falls in the "viable" range; with 9 strategies running, portfolio-level PF should improve via diversification
- The Rs 75/day on Rs 15k capital = 0.5% daily return, which is realistic and sustainable; annualized ~126% (before compounding), which is exceptional IF consistent
- Indian market-specific consideration: STT (Securities Transaction Tax) on options is Rs 10/lakh on sell side. For 1 lot NIFTY CE at ~Rs 300 premium (lot value ~Rs 19,500), STT is negligible (~Rs 2). But exchange charges, GST, and brokerage add up to Rs 55-67/round trip per the spec

### Gaps
- No peer-reviewed source found for Indian intraday options-specific Sharpe benchmarks
- Real-world survivorship bias in reported performance is not addressed


## 4. Equity Curves, Drawdown Curves, and Underwater Plots

### Takeaway
Three visualization types are essential: (1) cumulative P&L equity curve showing account growth, (2) drawdown curve showing peak-to-trough declines over time, and (3) underwater plot showing percentage below high-water mark. Together they reveal not just total return but the path of returns and the pain experienced.

### Cited Findings

**Equity Curve**
- Shows cumulative profit/loss over time. A "good" equity curve is a steadily ascending line with shallow dips — inference from multiple sources
- Key features to look for: slope (steepness = return rate), smoothness (consistency), and regime changes (flat periods, steep drops) — general quant literature

**Drawdown Curve / Underwater Plot**
- Drawdown = (Peak Equity - Current Equity) / Peak Equity, plotted as a negative percentage below zero — [rustybt docs](https://rustybt.readthedocs.io/en/latest/api/analytics/risk/drawdown/)
- Recovery time: how long from trough back to new high-water mark. Longer recovery = worse strategy robustness — general quant literature
- Maximum drawdown duration is as important as maximum drawdown depth — inference

**Common mistakes when evaluating**
- Comparing only total return without looking at the equity path — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Ignoring brokerage and slippage in backtest curves — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Using a small trade sample — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Comparing different testing periods — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Ignoring leverage — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- Relying on one ratio, ignoring the largest loss, hiding risk through averaging — [TradingView NIFTY Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)

### Implementation for Algobani (900-day backtest)

```
Equity Curve Computation:
  equity[0] = starting_capital
  for each trade t in chronological order:
    equity[t] = equity[t-1] + net_pnl[t]  (after costs)

Drawdown Series:
  peak[t] = max(equity[0..t])
  drawdown[t] = (peak[t] - equity[t]) / peak[t]  # as percentage
  drawdown_abs[t] = peak[t] - equity[t]            # in rupees

Underwater Plot:
  Plot drawdown[t] as a filled area chart below zero line

Key Statistics from Curves:
  Max Drawdown = max(drawdown[t]) over all t
  Max DD Duration = longest consecutive period where drawdown > 0
  Average Drawdown = mean of all non-zero drawdown values
  Recovery Factor = Total Net Profit / Max Drawdown (absolute)
```

### Inferences
- For Algobani with 9 strategies, compute both per-strategy and portfolio-level equity curves
- The portfolio curve should show diversification benefit: individual strategy drawdowns should partially offset
- With daily hard stop at -Rs 600 and monthly at -Rs 5,000, the max drawdown on Rs 15,000 capital is bounded at 33% (monthly stop / capital), which is aggressive but survivable


## 5. Annualizing Returns for Intraday Strategies

### Takeaway
For Indian intraday strategies trading 09:15-15:30 IST, use 252 trading days/year as the annualization factor. Daily Sharpe is annualized by multiplying by sqrt(252). Daily returns are annualized by multiplying mean daily return by 252 (arithmetic) or compounding (geometric). Be cautious of autocorrelation inflating annualized Sharpe.

### Cited Findings
- Standard annualization uses 252 trading days for US markets. Indian markets (NSE/BSE) also have approximately 252 trading days (varies 245-255 depending on holidays) — [Quadcode](https://quadcode.com/blog/how-many-trading-days-in-a-year)
- Sharpe annualization: Sharpe_annual = Sharpe_daily * sqrt(252). This assumes returns are independent and identically distributed — [Ryan Wright Substack](https://ryanswright.substack.com/p/screw-your-sharpe-ratiosthe-most)
- Andrew Lo showed that serial correlation makes the sqrt(T) annualization misleading. Positive autocorrelation inflates annualized Sharpe; negative autocorrelation deflates it — [Ryan Wright Substack](https://ryanswright.substack.com/p/screw-your-sharpe-ratiosthe-most)
- Track record of at least 50 trades needed; annualized Sharpe = (mu/sigma) * sqrt(252) where mu = average daily return, sigma = daily standard deviation — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)

### Formulas for Algobani

```
Given: daily P&L series d[1..N] over N trading days

Mean daily return:
  mu = mean(d[i] / capital) for all trading days
  (Use starting-of-day capital if capital varies; for paper with fixed 15k, divide by 15000)

Daily volatility:
  sigma = std(d[i] / capital)

Annualized return (arithmetic):
  R_annual = mu * 252

Annualized return (geometric, more accurate):
  R_annual = (1 + mu)^252 - 1

Annualized Sharpe:
  Sharpe_daily = (mu - r_f_daily) / sigma
  where r_f_daily = (1 + R_rf_annual)^(1/252) - 1
  For India, R_rf ~ 6.5% (10-year G-Sec yield), so r_f_daily ~ 0.025%
  Sharpe_annual = Sharpe_daily * sqrt(252)

Annualized Sortino:
  dd = std(d[i] / capital for d[i] < 0)  # downside deviation
  Sortino_daily = (mu - r_f_daily) / dd
  Sortino_annual = Sortino_daily * sqrt(252)

Lo-adjusted Sharpe (accounting for autocorrelation):
  rho = autocorrelation(d, lag=1)
  adjustment = sqrt((1 + 2*rho) / (1 - 2*rho))  # simplified
  Sharpe_annual_adjusted = Sharpe_daily * sqrt(252) / adjustment
```

### Indian Market Specifics
- NSE trading hours: 09:15-15:30 IST = 6.25 hours
- Pre-open: 09:00-09:08 (order collection), 09:08-09:12 (matching), 09:12-09:15 (buffer)
- No new entries after 14:45 (Algobani rule), square-off at 15:05
- Effective trading window: 09:15-14:45 for entries = 5.5 hours
- Risk-free rate: use India 10-year G-Sec yield (~6.5% as of late 2026) or 91-day T-bill rate (~6.0%)

### Inferences
- With mu = Rs 75/day on Rs 15,000 = 0.5% daily return, arithmetic annualized = 126%. This looks extreme but is on 1-lot options (leveraged instrument on small capital)
- Geometric annualized: (1.005)^252 - 1 = 252% — even more extreme. This highlights that percentage returns on small capital are misleading; absolute returns (Rs 75/day) are more meaningful
- For the report card, present BOTH absolute P&L (Rs/day, Rs/month) and percentage returns, with a note that % returns are on the base capital and not directly comparable to equity/MF returns

### Gaps
- Exact NSE holiday calendar for 2026 (actual trading days) not retrieved; use 252 as standard approximation
- Lo-adjusted Sharpe requires autocorrelation computation that depends on the actual return series


## 6. Measuring Strategy Consistency

### Takeaway
Consistency is measured through return distribution analysis across multiple time windows (daily, weekly, monthly), streak analysis, and regime stability. A good strategy shows: positive expectancy in >60% of weeks, tight daily P&L distribution, manageable losing streaks, and stable performance across market regimes (trending vs. ranging).

### Cited Findings
- Evaluating a trader requires more than recent profit or loss; examine consistency, volatility, and long-term stability — [TradingView Performance Analysis](https://www.tradingview.com/ideas/performanceanalysis)
- Some prop firms cap the best day at 40-50% of total profit, which requires 5-7 profitable days. This is a direct consistency test — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- A positive but declining expectancy suggests the edge may be eroding — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)

### Consistency Metrics for Algobani

**A. Time-Window Analysis**
```
Daily:
  - % of green days (net P&L > 0)
  - % of days within Phase 11 green band (Rs 0 to +Rs 450)
  - % of days hitting hard stop (-Rs 600)
  - Distribution: mean, median, std dev, skew, kurtosis of daily P&L

Weekly (5-session):
  - % of green weeks (> 0)
  - % within expected band (+Rs 375 +/- 1 sigma)
  - Worst week vs hard stop (-Rs 2,000)

Monthly (~22 sessions):
  - % of green months
  - Monthly P&L distribution
  - Best month / worst month ratio (should be < 3:1 for consistency)
```

**B. Streak Analysis**
```
  - Max consecutive winners
  - Max consecutive losers (critical for psychological survival)
  - Average winning streak length
  - Average losing streak length
  - P&L of average losing streak (must be survivable)
```

**C. Regime Analysis**
```
  - Performance in trending markets vs ranging markets
  - Performance in high-VIX vs low-VIX periods (India VIX)
  - Performance by day of week (Monday effect, expiry Thursdays)
  - Performance by time of day (first hour vs mid-day vs last hour)
  - Performance around events (RBI policy, quarterly results, election)
```

**D. Stability Metrics**
```
  - Rolling 30-day Sharpe ratio (should stay > 0 most of the time)
  - Rolling 30-day win rate stability
  - Coefficient of variation of monthly returns (CV = std/mean; lower = more consistent)
  - Profit factor stability: 90-day rolling PF should stay > 1.0
```

### What a Good Strategy's Distribution Looks Like
- Daily P&L: slightly right-skewed (mean > median), positive skewness for options buyers
- Weekly P&L: more normally distributed (CLT effect), shifted positive
- Monthly P&L: >70% of months positive
- Best single day should contribute <15% of total annual profit (diversified returns, not lucky hits)
- Worst single day should be bounded by the daily stop (-Rs 600)

### Inferences
- Phase 11 band framework already provides a consistency measurement: classify_day() -> GREEN/FLAT/RED/STOP_HIT is a built-in consistency tracker
- Target: >55% GREEN days, <10% STOP_HIT days, >70% green weeks
- The 4-7 trades/day cadence target naturally limits single-trade dependency


## 7. Phase 11 Performance Bands (Algobani-Specific)

### Takeaway
Phase 11 established frozen, evidence-based performance bands derived from the EMA 9/15 backtest over 900 trading days. These serve as the primary evaluation framework.

### Cited Findings (from Phase 11 project document)

**Daily Bands (Rs 15k capital)**
| Classification | Range | Interpretation |
|---|---|---|
| STOP_HIT | <= -Rs 600 | Day cap hit; survival-first, not failure |
| RED | -Rs 600 to -Rs 300 | Pessimistic (-1 sigma) |
| FLAT | -Rs 300 to Rs 0 | Normal healthy day; near zero is fine |
| GREEN (expected) | Rs 0 to +Rs 75 | Median expected outcome |
| GREEN (optimistic) | +Rs 75 to +Rs 450 | +1 sigma, good day |

**Weekly Bands**
- Expected: +Rs 375
- Hard stop: -Rs 2,000

**Monthly Bands**
- Expected: +Rs 1,650
- Pessimistic: +Rs 500
- Optimistic: +Rs 5,000
- Hard stop: -Rs 5,000

**Trade Cadence**
- Minimum: 2 trades/day
- Expected: 5 trades/day
- Maximum: 7 trades/day
- Kill switch: 0 trades (session halted)

**Capital Growth Gates**
- Rs 15k -> Rs 50k: requires 1 month + >= 10 reconciled green-band sessions
- Rs 50k -> Rs 1 lakh: requires S3 (BANKNIFTY) qualification via Phase 8 OOS
- Rs 1 lakh -> Rs 5 lakh: long-run goal, requires sustained performance

**Growth Gate Criteria (S11.5)**
- >= 10 green-band sessions in a month
- <= 2 STOP_HIT sessions in a month
- Win rate >= 45%


## 8. Comparing 9 Strategies Fairly

### Takeaway
To compare 9 strategies with different signal frequencies, risk parameters, and underlyings, use normalized metrics, risk-adjusted rankings, and portfolio-level evaluation. The key is to normalize everything to the same risk unit before comparison.

### Recommended Framework

**A. Per-Strategy Normalized Metrics**
Since strategies have different SL/TP settings (NIFTY SL30/TP50, BANKNIFTY SL60/TP80, SENSEX SL30/TP70), normalize P&L to risk units:

```
R-multiple per trade = actual P&L / risk per trade
  where risk = SL in premium points * lot size
  
Example: NIFTY trade with SL 30 points, lot 65:
  risk = 30 * 65 = Rs 1,950
  If trade made Rs 3,250 profit: R = 3250/1950 = 1.67R
  If trade hit SL: R = -1.0R
```

**B. Strategy Ranking Method**
Use a weighted composite score:
```
Score = w1*norm(Sortino) + w2*norm(ProfitFactor) + w3*norm(WinRate) 
      + w4*norm(1/MaxDD) + w5*norm(Consistency) + w6*norm(Expectancy_R)

Suggested weights:
  w1 = 0.25 (Sortino - primary risk-adjusted metric)
  w2 = 0.20 (Profit Factor)
  w3 = 0.10 (Win Rate)
  w4 = 0.20 (Inverse Max Drawdown)
  w5 = 0.15 (Consistency = % green days)
  w6 = 0.10 (Expectancy in R)

Normalization: z-score across the 9 strategies for each metric
```

**C. Portfolio-Level Evaluation**
```
Correlation matrix: compute daily P&L correlation between all 9 strategies
  - Low correlation pairs add diversification value
  - High correlation = redundant exposure; consider disabling one

Portfolio Sharpe > best individual Sharpe = diversification is working
Portfolio Max DD < worst individual Max DD = risk is being managed

Optimal combination: maximize portfolio Sharpe subject to:
  - Each strategy weight in {0, 1} (on/off, not fractional)
  - Total daily trade count in [4, 7] range
  - No more than 3 trades on same underlying in same direction
```

**D. The 9 Strategies to Compare**
Per strategy-spec-dhansetu-v1.md:
1. S1: ORB (Opening Range Breakout)
2. S2: Advance Supertrend (SMA + Supertrend)
3. S3: UT Bot + MACD
4. S4: Buffer Breakout
5. S5: SMA + RSI
6. S6: Equity Long-term RSI (daily scanner, not intraday)
7. S7: Reversal (price action + S/R)
8. S8: Multi-leg templates (deferred)
9. EMA 9/15 Crossover (the existing baseline)

### Inferences
- S6 and S8 are not directly comparable to the intraday strategies (different timeframe and product type)
- The comparison should weight heavily toward metrics that survive out-of-sample: profit factor and consistency over raw return
- Strategies should be ranked separately for each underlying (NIFTY, BANKNIFTY, SENSEX) since market microstructure differs


## 9. Minimum Viable Strategy Performance for Paper-to-Live Transition

### Takeaway
A strategy should demonstrate consistent positive expectancy over at least 100 trades (minimum 50), with profit factor > 1.2 after costs, win rate aligned with its payoff ratio, max drawdown within capital tolerance, and stability across at least 20 trading sessions before transitioning from paper to live.

### Cited Findings
- Track record of at least 50 trades recommended before evaluation — [Delphi Alpha Substack](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- Sample size: ~30 trades for preliminary, 50+ for reliable, 100+ for sound conclusion — [Tradezella](https://www.tradezella.com/blog/blog-trading-expectancy)
- Algobani growth gate criteria: >= 10 green-band sessions, <= 2 STOP_HIT sessions in a month, win rate >= 45% — [Phase 11 targets]

**SEBI Regulatory Context**
- SEBI's 2026 framework targets third-party algo providers; retail traders running local models on their own machines may not need registration — [DEV Community](https://dev.to/shaktitiwari/sebis-new-algo-trading-rules-july-2026-what-retail-traders-need-to-know-li5) (note: unofficial source, verify with SEBI circular)
- Human-in-the-loop execution (manual trade approval) is described as a key condition — [DEV Community](https://dev.to/shaktitiwari/sebis-new-algo-trading-rules-july-2026-what-retail-traders-need-to-know-li5)
- SEBI warns brokers to refrain from mis-selling algo trading services using inflated claims — [Moneylife](https://www.moneylife.in/article/sebi-warns-brokers-to-refrain-from-mis-selling-algo-trading-strategy-or-services-using-inflated-claims/68248.html)

### Algobani Paper-to-Live Checklist

**Minimum Viable (ALL must be met):**
1. >= 100 paper trades completed
2. Profit factor >= 1.2 after all costs (brokerage + STT + exchange + GST)
3. Win rate >= 35% with payoff ratio >= 1.5:1 (or win rate >= 45% with payoff ratio >= 1.0:1)
4. Positive expectancy (> 0 per trade in R-terms)
5. Max drawdown <= 25% of capital at any point
6. At least 20 trading sessions of data
7. No more than 2 STOP_HIT days in any 20-session window
8. Equity curve shows no regime breakdown (no flat or declining 30-day windows)

**Recommended (strongly advised before live):**
9. >= 200 paper trades
10. >= 1 month of daily green-band sessions (Phase 11 S11.5 criteria)
11. Profit factor >= 1.5
12. Strategy performs acceptably in both trending and ranging regimes
13. Rolling 30-day Sharpe stays > 0 for 80% of windows
14. Strategy performs within 20% of backtest expectations (no major backtest-to-paper degradation)

**Live Transition Protocol:**
15. Start with minimum lot size (1 lot) regardless of capital
16. First 2 weeks: shadow mode (live orders alongside paper; compare fills)
17. Monitor slippage: if real slippage > 2x modelled, halt and investigate
18. Scale up only after 1 month of live with P&L within Phase 11 bands

### Inferences
- Algobani's existing Phase 11 growth gates (10 green-band sessions, <= 2 STOP_HIT, >= 45% win rate) are a reasonable paper-to-live criterion
- The Rs 15k starting capital with 1-lot trades limits the financial damage from a failed transition
- SEBI compliance for personal algo trading (not selling to others) appears to require minimal registration, but a human-in-the-loop approval step is prudent


## 10. Complete Strategy Report Card Template

### Metrics to Compute for Each Strategy (900-Day Backtest)

```
=== RETURN METRICS ===
Total Net P&L (Rs)
Total Net P&L (% of capital)
Average Daily P&L (Rs)
Average P&L per Trade (Rs)
Annualized Return (arithmetic)
Annualized Return (geometric)

=== RISK-ADJUSTED METRICS ===
Sharpe Ratio (daily, annualized)
Sortino Ratio (daily, annualized)
Calmar Ratio
Omega Ratio (threshold = 0)
Recovery Factor (net profit / max drawdown)

=== TRADE METRICS ===
Total Trades
Win Rate (%)
Loss Rate (%)
Average Winner (Rs)
Average Loser (Rs)
Largest Winner (Rs)
Largest Loser (Rs)
Payoff Ratio (avg win / avg loss)
Profit Factor (gross profit / gross loss)
Expectancy per trade (Rs)
Expectancy per trade (R-multiple)
Average Trade Duration (minutes)

=== DRAWDOWN METRICS ===
Maximum Drawdown (Rs)
Maximum Drawdown (% of peak equity)
Maximum Drawdown Duration (days)
Average Drawdown (%)
Number of Drawdown Periods > 5%
Recovery Time from Max Drawdown (days)

=== CONSISTENCY METRICS ===
% Green Days
% FLAT Days
% RED Days
% STOP_HIT Days
% Green Weeks
% Green Months
Max Consecutive Winners
Max Consecutive Losers
Daily P&L Skewness
Daily P&L Kurtosis
Coefficient of Variation (monthly)
Best Day / Worst Day Ratio
Best Day Contribution to Total (%)

=== REGIME ANALYSIS ===
Performance in High VIX (>20) periods
Performance in Low VIX (<15) periods
Performance on Expiry Days (Thursday)
Performance by Day of Week
Rolling 30-day Sharpe Stability

=== COST ANALYSIS ===
Total Brokerage Paid
Total STT + Exchange Charges
Total GST
Cost as % of Gross Profit
Break-even Trades Required
```

### Computation Notes for BS-Modelled Premiums

Since Algobani uses Black-Scholes modelled premiums (not real historical option chain data):

1. **Premium calculation**: For ATM options, delta ~ 0.5, so SL/TP in premium points ~ SL/TP in underlying points * 0.5 (approximate)
2. **Cost per round trip**: ~Rs 55-67 (brokerage Rs 40, STT ~Rs 2, exchange ~Rs 5, GST ~Rs 8-10)
3. **P&L per trade**: (exit_premium - entry_premium) * lot_size - costs
4. **For SL hit on NIFTY CE**: P&L = -30 * 65 - 60 = -Rs 2,010
5. **For TP hit on NIFTY CE**: P&L = +50 * 65 - 60 = +Rs 3,190
6. **True payoff ratio after costs**: 3190/2010 = 1.587 (slightly less than raw 50/30 = 1.667)
7. **Break-even win rate with costs**: 2010 / (3190 + 2010) = 38.7%

### Sources Summary
- [DEV Community - Sharpe vs Sortino vs Calmar](https://dev.to/pickuma/sharpe-vs-sortino-vs-calmar-choosing-a-risk-adjusted-return-metric-12o6)
- [TradingView NIFTY Risk-Adjusted Analysis](https://in.tradingview.com/chart/NIFTY/UWJEpb4L-How-to-Measure-Trading-Performance-After-Risk/)
- [Ryan Wright - Sharpe Ratio Analysis](https://ryanswright.substack.com/p/screw-your-sharpe-ratiosthe-most)
- [Delphi Alpha - Prop Firm Math](https://delphicalpha.substack.com/p/prop-firm-math-what-the-rules-actually)
- [Tradezella - Trading Expectancy](https://www.tradezella.com/blog/blog-trading-expectancy)
- [Pineify - Profit Factor Guide](https://pineify.app/what-is-a-good-profit-factor-trading)
- [Algobani Phase 11 Performance Targets](project doc: claude/phase-11-performance-targets.md)
- [Algobani Strategy Spec v1](project doc: claude/strategy-spec-dhansetu-v1.md)
