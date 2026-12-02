# Parameter Optimization and Overfitting Prevention for Algorithmic Trading Strategy Backtesting

## Walk-Forward Optimization for Intraday Strategies

### Takeaway
Walk-forward optimization partitions historical data into sequential train/test windows, optimizes parameters on each training window, then validates on the unseen test window before rolling forward. For a 900-day dataset, a 3:1 to 5:1 in-sample to out-of-sample ratio is standard, yielding approximately 5-8 non-overlapping test windows.

### Cited Findings
- Train/test split ratios of about 3:1 to 5:1 (in-sample to out-of-sample) are described as "common conventions," with trade frequency rather than calendar time being the main constraint on window length. — [LuxAlgo Walk-Forward Analysis](https://www.luxalgo.com/library/concept/walk-forward-analysis.md)
- Anchored walk-forward "fixes the start of the training set and expands it forward through time," while standard rolling walk-forward keeps the training window size fixed and slides it, so early data eventually drops out. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- A three-layer partition is recommended: roughly 60% outer training (full exploratory search), 20% inner validation (limited candidate shortlisting), and 20% final test (opened once). — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- Five years of daily data (about 1,250 bars) leaves only about 250 bars in a 20% final test, which is "barely enough" for meaningful Sharpe confidence intervals. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- Running both anchored and rolling variants and comparing results shows how quickly the strategy's edge decays. — [LuxAlgo Walk-Forward Analysis](https://www.luxalgo.com/library/concept/walk-forward-analysis.md)
- Set window and step sizes from trade-frequency logic before seeing results; redesigning the windows after seeing results effectively restarts validation. — [LuxAlgo Walk-Forward Analysis](https://www.luxalgo.com/library/concept/walk-forward-analysis.md)

### Inferences
- For a 900-day dataset with 5-minute bars generating multiple trades per day, a rolling window of ~600 days training / 150 days test with 150-day step sizes would yield approximately 2-3 non-overlapping test windows. Alternatively, a 450-day rolling train / 90-day test with 90-day steps gives ~5 windows, which provides more regime diversity but less training data per window.
- The three-layer approach (60/20/20) applied to 900 days gives 540 days training, 180 days validation, and 180 days final test. This is preferable if you have enough trades in each window.
- For intraday strategies generating 2-10 trades per day, even a 150-day test window should yield 300-1500 trades, well above statistical minimums.

### Gaps
- No source provides specific guidance on walk-forward for Indian equity options with 5-minute bars.


## Combinatorial Purged Cross-Validation (CPCV)

### Takeaway
CPCV extends standard k-fold cross-validation for time series by (a) trying all combinations of test groups rather than a single sequential pass, (b) purging training observations whose labels overlap the test period, and (c) applying an embargo buffer after each test fold. It produces a distribution of backtest paths rather than a single performance estimate.

### Cited Findings
- The dataset is divided into N sequential, non-overlapping groups; every combination of k groups is selected as the test set, using the remaining N-k groups for training. The number of train-test splits is C(N,k). For N=6 and k=2, there are 15 splits. Each group appears in 5 test sets, and these appearances can be arranged into 5 backtest paths. — [Wikipedia: Purged Cross-Validation](https://en.wikipedia.org/wiki/Purged_cross-validation)
- Purging removes training observations whose timestamps fall within the time span used to form a test-set label, including observations both before and after the test set. — [Wikipedia: Purged Cross-Validation](https://en.wikipedia.org/wiki/Purged_cross-validation)
- Embargoing handles subtler leakage such as delayed market reactions. A percentage-based buffer is applied after each test fold. With a 5% embargo on 1,000 observations, the 50 observations following each test fold are excluded from training. — [Wikipedia: Purged Cross-Validation](https://en.wikipedia.org/wiki/Purged_cross-validation)
- The CPCV example uses N=6 groups with k=2 test groups, giving 15 splits and 5 backtest paths. The article suggests keeping training size near half the data at the limit, with k <= N/2. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- A `pct_embargo=0.01` removes 1% of observations after each test block. The embargo should be sized to the longest feature lookback. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- Instead of a single performance estimate, CPCV produces a distribution of metrics (Sharpe ratio, drawdown, classification accuracy) supporting statistical and Monte Carlo-style analysis of model robustness. — [Wikipedia: Purged Cross-Validation](https://en.wikipedia.org/wiki/Purged_cross-validation)
- Large variation in results across CPCV paths indicates fragility "regardless of its mean performance." — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)

### Inferences
- For 900 trading days, N=6 groups of 150 days each with k=2 gives 15 splits and C(4,1)=5 backtest paths. Each path covers 300 days. This is a good starting point.
- The embargo for 5-minute options strategies should cover at least the maximum holding period of any trade (typically 1 day for intraday), so an embargo of ~1 day's worth of bars (75 bars for 5-min data on a ~6.25 hour Indian market day) is appropriate.
- For the purge, since these are intraday strategies with no overnight holding, the purge window can be small (same day), but should still be applied.
- Implementation in Python: partition the 900-day array of daily indices into N groups, generate all C(N,k) combinations, and for each combination mark the test groups, then purge and embargo the training observations. The `fynance` Python library has a `combinatorial_purged_cv` function.

### Gaps
- The Wikipedia article on CPCV carries a deletion nomination and conflict-of-interest notice, with much material from the method's originator (Lopez de Prado). Independent validations of the method are sparse.


## Deflated Sharpe Ratio (DSR) for Multiple Testing Bias

### Takeaway
The DSR tests whether a strategy's Sharpe Ratio is statistically significant after accounting for all the strategies tried to find it. It replaces the benchmark SR of zero with the expected maximum SR from unskilled trials, raising the bar as the number of trials grows. For 9 strategies, the DSR correction is moderate but meaningful.

### Cited Findings
- The DSR is the Probabilistic Sharpe Ratio (PSR) with the threshold replaced by the expected maximum SR from unskilled trials, estimated via the False Strategy Theorem from the cross-sectional variance of SRs across trials, the number of independent trials N, the Euler-Mascheroni constant, and the inverse standard normal CDF. — [Wikipedia: Deflated Sharpe Ratio](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)
- Even if every tested strategy has a true SR of zero, the best observed SR will usually look positive. The False Strategy Theorem estimates how high that best-case SR is expected to be by chance. The DSR subtracts this expected maximum from the observed SR and scales by the standard error. — [Wikipedia: Deflated Sharpe Ratio](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)
- The DSR is a probability that can be read as the confidence with which the null hypothesis (no skill) can be rejected. A DSR above 95% indicates the observed SR is unlikely explained by selection bias or overfitting. — [Wikipedia: Deflated Sharpe Ratio](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)
- The DSR increases with a higher observed SR, a longer track record, and positive skew. It decreases with more trials and higher kurtosis. — [Wikipedia: Deflated Sharpe Ratio](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)
- The related Minimum Track Record Length (MinTRL) gives the minimum sample needed to reject the null at a given confidence. It assumes a single trial, so more trials require longer track records. — [Wikipedia: Deflated Sharpe Ratio](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)
- The number of trials N should count effectively independent trials, obtained by clustering the return series using methods such as the ONC algorithm, hierarchical clustering, or eigenvalues of the correlation matrix. — [Wikipedia: Deflated Sharpe Ratio](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)

### Inferences
- For 9 strategies over 900 days, the number of independent trials depends on how correlated the strategies are. If some strategies are variants of each other (e.g., two SMA-based strategies), the effective number of independent trials may be 5-7 rather than 9.
- With 900 days of 5-minute data, T is very large (~67,500 bars per strategy), which helps the DSR. The key question is whether the observed SR exceeds the expected maximum SR from N unskilled trials.
- Python implementation: compute each strategy's SR, skewness, kurtosis, and T. Estimate the expected max SR under the null using the False Strategy Theorem. Then compute the PSR against this threshold.

### Gaps
- No source provides a worked example with exactly 9 strategies. The formula is well-documented but requires careful handling of the independent trials count.


## Statistical Significance Testing: Monte Carlo and Bootstrap Methods

### Takeaway
Monte Carlo permutation tests assess whether a strategy's performance could arise by chance (significance), while bootstrap confidence intervals quantify the uncertainty around performance metrics. Both are essential complements to analytical methods, especially for non-normal return distributions common in options trading.

### Cited Findings
- Permutation test: shuffle the order or labels of the data to destroy structure, then recompute the statistic many times. For trading, permute entry signals or shuffle returns and re-run the strategy. The real result is compared against this no-structure null. — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)
- Bootstrap confidence intervals: resample trade-level results with replacement and recompute the statistic each time. The spread gives an empirical error bar for metrics like win rate, expectancy, or Sharpe ratio. — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)
- Use block variants if serial dependence matters, since plain shuffles break autocorrelation and volatility clustering. — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)
- A few hundred iterations roughly locate central estimates. Tail percentiles stabilize in the low thousands, and ten thousand is preferred when compute allows. — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)
- If random orderings reproduce your strategy's edge easily, that edge is statistically indistinguishable from luck. — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)
- If you tested many variants, compare your best result against the null distribution of the best result across all configurations, which controls for data snooping. — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)
- Fix the random seed for reproducibility, rerun with a different seed, and "if conclusions shift, iterate more." — [LuxAlgo Resampling Tests](https://www.luxalgo.com/library/concept/resampling-tests.md)

### Inferences
- For intraday options strategies, block bootstrap with block length equal to 1 trading day preserves intraday autocorrelation patterns.
- For 9 strategies, the multiple-testing-aware permutation approach (comparing the best against the null distribution of the best) is critical. Without it, the best of 9 will look significant even under pure noise.
- 10,000 permutations is computationally feasible in Python for strategies with daily-level aggregation. For bar-level permutation of 5-minute data, consider permuting daily return blocks rather than individual bars.

### Gaps
- No source provides specific guidance for Indian equity options with premium-point-based SL/TP.


## Parameter Ranges for Strategy Types

### Takeaway
Parameter ranges should be economically motivated and kept as narrow as possible to reduce the search space and overfitting risk. The number of tunable parameters relative to sample size is a key overfitting indicator.

### Cited Findings
- The more parameters relative to sample size, the more suspicious any impressive result should be. — [MQL5 Overfitting Article](https://www.mql5.com/en/blogs/post/772273)
- Parameters without an economic rationale, with oddly precise thresholds or entry timing that doesn't reflect any market mechanism, were likely chosen because they fit past data. — [MQL5 Overfitting Article](https://www.mql5.com/en/blogs/post/772273)

### Inferences
Based on general quant practice and the strategy types described:

- **SMA periods (for trend/momentum):** 5-50 bars for 5-minute data (25 min to ~4 hours). Step by 5. Going beyond 50 on 5-min bars covers multiple days and changes the signal's character. For daily SMA, 10-200 days is standard.
- **RSI periods:** 7-21 bars. The standard is 14. Testing 7, 10, 14, 21 covers the reasonable range without excessive search.
- **RSI thresholds (overbought/oversold):** Overbought 65-80, Oversold 20-35, stepped by 5. Avoid very extreme values (>85 or <15) as they generate too few signals.
- **ATR multiplier (for SL/TP sizing):** 0.5x to 3.0x ATR, stepped by 0.25 or 0.5. Below 0.5x gives noise-triggered stops; above 3.0x gives unreasonably wide stops for intraday.
- **ATR period:** 10-20 bars. The standard is 14.
- **Buffer percentages (for entry/exit filters):** 0.1% to 1.0% of price, stepped by 0.1%. For options premiums, 1-5 premium points.
- **Wick ratios (for candlestick patterns):** 1.5x to 3.0x body-to-wick ratio, stepped by 0.5.
- **SL/TP in premium points:** Depends on the typical ATM option premium (for Nifty/BankNifty options trading at 100-400 points, SL of 10-50 points and TP of 15-100 points covers the practical range).

### Gaps
- No academic source provides definitive parameter ranges for Indian equity options specifically. The ranges above are inferred from general practice and need validation against typical Nifty/BankNifty option premium ranges.


## Detecting and Avoiding Curve-Fitting

### Takeaway
The key warning signs are: too many parameters for the sample size, unnaturally smooth equity curves, parameters without economic rationale, performance that depends on a single time window, and results that degrade sharply when test windows shift slightly.

### Cited Findings
- A strategy with many finely tuned inputs calibrated on a few hundred trades can fit noise easily. — [MQL5 Overfitting Article](https://www.mql5.com/en/blogs/post/772273)
- An unnaturally smooth equity curve with an exceptional Sharpe ratio and shallow drawdowns is a warning sign. Real edges experience drawdowns. — [MQL5 Overfitting Article](https://www.mql5.com/en/blogs/post/772273); [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- If moving the start or end date by a few weeks substantially changes results, the strategy likely depends on one specific historical sequence. — [MQL5 Overfitting Article](https://www.mql5.com/en/blogs/post/772273)
- Each round of tuning against the same history raises the chance that the strategy is converging on noise. — [MQL5 Overfitting Article](https://www.mql5.com/en/blogs/post/772273)
- Heavy iteration on the same data adds "researcher degrees of freedom." — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- Testing a very large number of candidates on one dataset raises the chance the winner is a statistical artifact. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- Performance that collapses after going live suggests the strategy "fails immediately upon going live." — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)

### Inferences
- For 9 strategies each with ~3-5 parameters, the total parameter space is manageable but still requires overfitting controls. With 900 days generating hundreds of trades per strategy, the parameter-to-trade ratio is favorable.
- Key defensive practices: (1) define parameter ranges before looking at results, (2) use coarse step sizes, (3) check that the optimal parameter sits in a "plateau" rather than a spike (parameter sensitivity analysis), (4) verify that nearby parameter values give similar results.
- A parameter sensitivity heatmap showing a narrow spike at the optimal value (rather than a broad plateau) is a strong overfitting indicator.

### Gaps
- No source provides quantitative thresholds for parameter-to-trade ratios beyond qualitative guidance.


## Minimum Number of Trades for Statistical Significance

### Takeaway
There is no single magic number, but power analysis provides a framework. For typical trading edges (Sharpe ratios of 0.5-2.0), a minimum of 100-300 trades is a rough lower bound, with more needed for smaller edges or higher confidence.

### Cited Findings
- Statistical power is the probability that a test correctly identifies a genuine trading signal when one exists. Power depends on effect size, sample size, significance level (alpha), and power (1-beta). — [QuestDB Statistical Power Analysis](https://questdb.com/glossary/statistical-power-analysis-in-backtesting-models/)
- The required sample size rises with the z-scores for chosen significance level and power, and falls as the minimum detectable effect size grows. Smaller edges need more trades to detect reliably. — [QuestDB Statistical Power Analysis](https://questdb.com/glossary/statistical-power-analysis-in-backtesting-models/)
- If testing many parameters or variants, divide alpha by the number of independent tests (alpha/m) to control false discoveries. — [QuestDB Statistical Power Analysis](https://questdb.com/glossary/statistical-power-analysis-in-backtesting-models/)
- Power analysis depends on estimating the effect size accurately, and results need periodic recalibration. — [QuestDB Statistical Power Analysis](https://questdb.com/glossary/statistical-power-analysis-in-backtesting-models/)

### Inferences
- For a strategy with Sharpe ratio ~1.0 (a moderate edge), standard power analysis (alpha=0.05, power=0.80) requires approximately T >= (z_alpha + z_beta)^2 / SR^2 = (1.96 + 0.84)^2 / 1.0^2 ~= 7.84, so about 8 years of daily returns, or equivalently ~250 independent daily observations per year x 8 = 2,000 daily returns. With 5-minute bars, the effective sample is much larger.
- At the trade level, the minimum depends on the win rate and profit factor. For a 55% win rate with 1:1 risk-reward, a binomial test requires ~400 trades to detect this as significantly different from 50% at p<0.05.
- For the 9-strategy case, with Bonferroni correction (alpha = 0.05/9 = 0.0056), the minimum increases. Roughly 600-800 trades per strategy would be needed for a moderate edge.
- With 900 days of intraday trading generating 2-10 trades per day, most strategies should produce 1,800-9,000 trades total, well above the minimum.

### Gaps
- Exact minimum trade counts depend heavily on the specific strategy's win rate and reward-to-risk ratio. No universal number exists.


## Multiple Comparisons Problem with 9 Strategies

### Takeaway
When testing 9 strategies simultaneously, the probability of at least one false positive rises from 5% to ~37% without correction. The Benjamini-Hochberg-Yekutieli (BHY) method controlling the false discovery rate is recommended over the stricter Bonferroni correction for trading strategy evaluation.

### Cited Findings
- Testing many strategies makes chance results look significant. In an example, 200 random strategies yielded a best Sharpe ratio of 0.92 (t-stat 2.91) from pure luck. — [Harvey & Liu, Duke University](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)
- "Two sigma is no longer an appropriate benchmark for evaluating trading strategies." — [Harvey & Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)
- Bonferroni correction: divide the significance level by the number of tests. For 10 tests, the t-statistic must be about 2.8; for 1,000 tests, about 4.1. It is simple but overly strict, ignoring correlation among tests. — [Harvey & Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)
- Holm method: sort p-values smallest to largest and compare each to a rank-based hurdle. Less strict than Bonferroni but still controls family-wise error rate. — [Harvey & Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)
- BHY (False Discovery Rate): controls the expected proportion of false discoveries rather than the chance of even one. The authors consider BHY the most appropriate approach for evaluating trading strategies. — [Harvey & Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)
- Haircutting Sharpe ratios: adjust the reported Sharpe ratio for the number of tests. A candidate's SR of 0.92 drops to about 0.08 after Bonferroni adjustment for 200 tests (~91% haircut). Using BHY on 484 strategies, top performers were haircut by about 37-100%. — [Harvey & Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)
- Count every strategy tried, including unreported ones, since the adjustment depends on the total number of tests. Account for correlation among tests: highly correlated tests act more like a single test. — [Harvey & Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P116_Evaluating_trading_strategies.pdf)

### Inferences
- For 9 strategies, Bonferroni requires alpha = 0.05/9 = 0.0056, corresponding to a t-statistic threshold of approximately 2.77 (up from the usual 1.96).
- Holm-Bonferroni is preferred since some strategies may be correlated (e.g., multiple momentum-based strategies). The effective number of independent tests may be lower than 9.
- The DSR is complementary: it adjusts the Sharpe ratio itself rather than the p-value threshold.
- For 9 strategies, the multiple comparisons penalty is moderate. The bigger risk is undercounting: if each strategy was optimized over many parameter combinations, the total number of trials is much larger (e.g., 9 strategies x 50 parameter combos = 450 effective trials).

### Gaps
- The exact haircut for 9 specific Indian equity options strategies would require computing their return correlation structure.


## Out-of-Sample (OOS) Decay

### Takeaway
OOS decay is the gap between backtested and live/forward-tested performance. It should be measured against pre-defined tolerance bands derived from the backtest's own variability, not against the average backtest performance. Measuring it requires Monte Carlo resampling of the backtest's trade sequence before deployment.

### Cited Findings
- Set tolerance bands before deployment by resampling the backtest's trade sequence (Monte Carlo) to see how large a drawdown or losing streak is plausible if the edge is intact. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- Compare live results to those bands, not to the average. The question is whether live performance is unusual given the backtest's own variability. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- Track rolling Sharpe ratio, expectancy, and slippage-adjusted average trade over the last N trades and plot them against the same rolling metrics from the backtest. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- Monitor inputs as well as outputs: fill quality, signal frequency, and average holding period drifting from historical norms can signal regime or microstructure change before the profit series does. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- Slippage-adjusted expectancy often weakens before win rate visibly moves. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- With few live trades, real decay and bad luck can look identical for a long time, so certainty arrives slowly. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- Rather than waiting for a binary kill decision, many practitioners scale exposure down as live evidence weakens. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)
- If you re-optimize a decaying strategy, do so on a schedule set in advance (walk-forward), not in reaction to losses. Re-tuning on recent data can chase noise. — [LuxAlgo Live Decay Tracking](https://www.luxalgo.com/library/concept/live-decay-tracking.md)

### Inferences
- OOS decay ratio = (OOS Sharpe) / (IS Sharpe). A ratio above 0.5 is generally considered acceptable; below 0.3 suggests overfitting. This is a common rule of thumb, though no single source provides a definitive threshold.
- For the 900-day dataset, compare the walk-forward OOS segments' average Sharpe against the IS Sharpe for each strategy. Strategies with consistent OOS/IS ratios across multiple windows are more robust.
- A practical decay monitoring setup: compute 60-day rolling Sharpe ratios both IS and OOS, and flag strategies where OOS rolling Sharpe falls below the 10th percentile of IS rolling Sharpe distribution.

### Gaps
- No source provides definitive numeric thresholds for acceptable OOS decay ratios. The 0.5 rule of thumb is widely cited in practitioner forums but not rigorously justified in academic literature.


## Probability of Backtest Overfitting (PBO)

### Takeaway
PBO quantifies the probability that the best in-sample strategy is a mediocre or poor performer out-of-sample. It is computed using Combinatorial Symmetric Cross-Validation (CSCV) and provides a single number summarizing overfitting risk across all possible train/test partitions.

### Cited Findings
- PBO is built with CSCV: the data is split into S subsets (typically 8 to 16), and all C(S, S/2) in-sample/out-of-sample combinations are tested. For each split, the best in-sample strategy's out-of-sample rank is recorded. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- A PBO near 0.5 indicates the best in-sample strategy is essentially randomly ranked out-of-sample. A PBO near 0 suggests the selection process reliably finds genuine leaders. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)
- PBO thresholds such as 0.1 or 0.2 should be treated as informal rules of thumb, not formal statistical cutoffs. — [MQL5 Unified Validation Pipeline](https://www.mql5.com/en/articles/21603)

### Inferences
- For 9 strategies over 900 days with S=8 subsets of ~112 days each, there are C(8,4)=70 in-sample/out-of-sample combinations. For each, the best IS strategy's OOS rank is recorded. If the best IS strategy ranks in the bottom half OOS more than ~20% of the time, the selection process is likely overfitting.
- PBO should be computed both for the strategy selection step (which of the 9 strategies?) and for the parameter optimization step within each strategy.

### Gaps
- None significant.


## Practical Implementation Roadmap (Pure Python)

### Takeaway
The full validation pipeline can be implemented in pure Python without pandas/numpy in production, using only standard library math and statistics modules plus list comprehensions for the core computations.

### Cited Findings
(No specific source; this section synthesizes the findings above into an implementation plan.)

### Inferences

**Step 1: Data Partitioning (before any optimization)**
- Reserve final 180 days (20%) as untouched holdout
- Use remaining 720 days for walk-forward and CPCV

**Step 2: Walk-Forward Optimization**
- Rolling window: 450 days train, 90 days test, 90-day step
- For each window: grid search over parameter ranges (coarse grid first, then refine)
- Record IS and OOS metrics for each parameter combination in each window

**Step 3: CPCV Validation**
- Divide 720 days into N=6 groups of 120 days
- Generate all C(6,2)=15 train/test splits
- Apply purge (1 day buffer) and embargo (1 day = ~75 five-minute bars)
- For each split, evaluate all 9 strategies with their optimized parameters
- Analyze the distribution of Sharpe ratios across 5 backtest paths

**Step 4: Statistical Significance Testing**
- Compute DSR for each strategy (N_trials = effective independent count among 9)
- Run Monte Carlo permutation test (10,000 permutations) for each strategy
- Compute bootstrap 95% confidence intervals for Sharpe ratio and max drawdown
- Apply BHY correction across all 9 p-values

**Step 5: Overfitting Audit**
- Compute PBO using CSCV with S=8 subsets
- Check parameter sensitivity (heatmaps for plateau vs spike)
- Compare OOS/IS Sharpe ratios across walk-forward windows
- Verify OOS decay ratio > 0.5

**Step 6: Final Holdout Test**
- Run the selected strategy(ies) on the reserved 180-day holdout
- Compare against pre-committed performance thresholds
- This test is performed exactly once

### Gaps
- Production implementation in pure Python without numpy will be slower for Monte Carlo simulations. Consider using the `array` module or `math.fsum` for numerical stability.
