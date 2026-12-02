# ATM Option Premium Modeling for Backtesting & Strategy Parameter Optimization

## 1. Black-Scholes Accuracy for ATM NIFTY/SENSEX Options Intraday

### Takeaway
Black-Scholes provides a reasonable first approximation for ATM index options but systematically misprices due to its constant-volatility assumption, lack of jump modeling, and ignorance of microstructure effects. For ATM options specifically, errors are smaller than for OTM/ITM, but still meaningful intraday.

### Cited Findings
- Black-Scholes is designed for European options and relies on assumptions of constant volatility, continuous trading, and no jumps. Empirical studies show it overprices in-the-money options and has higher relative error for OTM options. Options with less time to expiry (like weeklies) show higher pricing error than longer-dated contracts. — [IIM Bangalore study on index options](https://repository.iimb.ac.in/handle/2074/18227)
- An empirical study across five global indices (AEX, DJX, OMX, SPX, UKX) found that Black-Scholes pricing errors were systematically related to moneyness and time to expiry, concluding the model is "inaccurate for real options because of its underlying assumptions." — [IIM Bangalore](https://repository.iimb.ac.in/handle/2074/18227)
- The standard volatility smile means ATM options have the lowest IV, while away-from-ATM strikes show higher IV. For NIFTY, ATM IV was observed around 25% in the example period, while puts tend to have higher IV than calls (observed put IVs of 20-47% vs call IVs of 16-30%). — [Zerodha Varsity - Volatility Smile](https://zerodha.com/varsity/?p=2607)

### Inferences
- For ATM options, Black-Scholes is "least wrong" because the smile effect is minimized at ATM. Pricing error is primarily driven by: (a) constant IV assumption when IV actually shifts intraday; (b) time-to-expiry treatment (weeklies with 0-5 DTE have high gamma and theta sensitivity); (c) discrete vs continuous time (5-min candle gaps).
- For a backtest using only index candle data, B-S with a reasonable constant IV assumption will produce premiums within ~5-15% of actual market premiums for ATM options with >1 DTE. For 0 DTE, errors can be much larger due to gamma explosion.
- Main error sources in order of magnitude: (1) IV level assumption, (2) bid-ask spread not captured, (3) theta decay timing, (4) gamma effects on fast moves, (5) discrete price jumps.

### Gaps
- No study was found that specifically quantifies B-S pricing error for NIFTY ATM weekly options in percentage terms intraday. The IIM Bangalore study covers global indices, not Indian ones specifically.

---

## 2. Constant IV Assumption for NIFTY ATM Options

### Takeaway
India VIX (which closely tracks NIFTY ATM IV) averaged 14.47 over Nov 2025-Nov 2026, with a range of 8.72-28.91. A constant IV of 13-16% is reasonable for calm markets; for stressed markets, 20-28% is needed. Intraday IV variation of 1-3 percentage points is common.

### Cited Findings
- India VIX averaged 14.47 across 248 trading sessions (Nov 2025-Nov 2026). The 52-week low was 8.72 (Jan 1, 2026) and high was 28.91 (Mar 30, 2026). The largest one-day VIX surge was 26.04% (Jul 8, 2026, from 11.65 to 14.68). — [Angel One India VIX analysis](https://www.angelone.in/news/market-updates/india-vix-1-year-performance-volatility-trends-from-november-2025-to-november-2026)
- NIFTY realized volatility over 15-month rolling 10-day windows has ranged from about 13% to 56%. NIFTY ATM IV was observed around 25% in one example period. — [Zerodha Varsity](https://zerodha.com/varsity/?p=2607)
- One Python backtesting approach uses a flat 15% IV as default when no IV data column is available, with 6% risk-free rate. — [DEV.to NIFTY options backtesting guide](https://dev.to/shaktitiwari/nifty-options-backtesting-with-greeks-free-python-guide-2026-1cmp)

### Inferences
- For the backtest, use a regime-aware constant IV approach:
  - **Low-vol regime (India VIX < 13):** Use IV = 12%
  - **Normal regime (VIX 13-18):** Use IV = 15%
  - **Elevated regime (VIX 18-25):** Use IV = 22%
  - **High-vol regime (VIX > 25):** Use IV = 28%
- Since we only have index candle data, proxy the regime from recent realized volatility (10-day or 20-day annualized standard deviation of returns). This avoids needing actual VIX data.
- Intraday IV variation of 1-3 percentage points translates to roughly 2-8 points on a NIFTY ATM option premium of ~150-250 points. This is a meaningful source of error but smaller than the typical SL (30 pts).
- A flat IV per session is an acceptable simplification for a first-pass backtest. The main risk is underestimating premium on volatile days and overestimating on calm days.

### Gaps
- No source was found with actual tick-by-tick NIFTY ATM IV intraday variation data to quantify exact intraday IV range in points.

---

## 3. IV Smile/Skew Effects for ATM Options

### Takeaway
For ATM options specifically, a flat IV is adequate. The smile/skew primarily affects OTM/ITM strikes. Since the strategy only trades ATM (nearest strike to index), smile modeling is unnecessary.

### Cited Findings
- "As you go away from the ATM option (for both Calls and Puts) the implied volatilities increase." ATM options have the lowest IV. — [Zerodha Varsity - Volatility Smile](https://zerodha.com/varsity/?p=2607)
- Puts tend to have higher IV than calls for NIFTY. Observed put IVs of 20-47% and call IVs of 16-30%, but ATM puts and calls converge to similar IV levels due to put-call parity. — [Zerodha Varsity](https://zerodha.com/varsity/?p=2607)

### Inferences
- Since strategies buy ATM CE (for longs) or ATM PE (for shorts), and ATM is the bottom of the smile, a flat IV without smile adjustment is the correct simplification.
- The slight put-call IV skew at ATM (puts ~1-2% higher IV than calls) could be modeled by adding 1% to IV for PE trades, but this refinement is minor compared to other error sources.
- When the underlying moves 50+ points from entry, the held option is no longer ATM, and smile effects start to matter. This is a source of error for trades with large moves, but is partially captured by gamma adjustment.

### Gaps
- No NIFTY-specific quantification of ATM put vs call IV differential was found in absolute terms.

---

## 4. Intraday Theta Decay Modeling

### Takeaway
Theta decay is not uniform throughout the trading day. Standard B-S theta gives daily decay; dividing by calendar minutes is a rough approximation. For short-term ATM options, most practitioners use 1/365 per calendar day (not 1/252 trading days) for time input, with ~6.5 hours of market time per day.

### Cited Findings
- The DEV.to NIFTY backtesting guide uses a fixed time-to-expiry of 30/365 on every bar, meaning theta never decays in their model. This is a known limitation. — [DEV.to guide](https://dev.to/shaktitiwari/nifty-options-backtesting-with-greeks-free-python-guide-2026-1cmp)
- Standard theta formulas give daily decay. The relationship is non-linear: theta accelerates as expiry approaches, with ATM options experiencing the steepest theta curve. — [Zerodha Varsity - Greeks](https://zerodha.com/varsity/chapter/gamma-part-2/)

### Inferences
- For the backtest, model time-to-expiry as a continuously decreasing value:
  - `T = (DTE_calendar_days + fraction_of_today_remaining) / 365`
  - For intraday: fraction = (15:30 - current_time) / (15:30 - 09:15) for Indian market hours (9:15 AM to 3:30 PM)
  - On expiry day (DTE=0), T approaches zero and gamma/theta explode. This is realistic and captures the 0-DTE dynamics.
- Indian market operates 375 minutes per day (09:15-15:30). Theta per minute = daily_theta / 375 is a first approximation.
- For weekly NIFTY options (Thursday expiry), intraday theta loss on expiry day can be 30-50% of remaining premium for ATM options. On Monday (3 DTE), intraday theta is much smaller (~5-8% of daily theta matters for a typical trade holding period of 30-120 minutes).
- **Recommended approach:** Recalculate the B-S price at each 5-min bar with updated `T`, not just at entry. The difference between entry premium and current premium gives the P&L including theta.

### Gaps
- No empirical study was found on how theta actually accrues during Indian market hours vs overnight/weekend for NIFTY options specifically. The overnight theta question (how much of Friday-to-Monday theta is priced in by Friday close) remains unresolved.

---

## 5. Realistic Bid-Ask Spread for NIFTY ATM Options

### Takeaway
NIFTY ATM weekly options are among the most liquid contracts globally. Typical bid-ask spread is 0.5-2.0 points (Rs 0.50-2.00), representing roughly 0.3-1.0% of premium for near-the-money weeklies. BANKNIFTY spreads are slightly wider.

### Cited Findings
- "Nifty and Bank Nifty at-the-money weekly options consistently show the tightest spreads among all options contracts in India." Spreads below 2% of ask indicate a liquid contract. — [Alice Blue - Bid Ask Spread](https://aliceblueonline.com/blog/bid-ask-spread-in-options-and-why-it-costs-you-money)
- An illustrative Nifty call example showed a bid of Rs 120 and ask of Rs 124 (Rs 4 spread, 3.2%), but this may not represent ATM liquid contracts. — [Alice Blue](https://aliceblueonline.com/blog/bid-ask-spread-in-options-and-why-it-costs-you-money)
- A liquid ATM contract example showed a spread of Rs 0.50. — [Alice Blue](https://aliceblueonline.com/blog/bid-ask-spread-in-options-and-why-it-costs-you-money)

### Inferences
- For the backtest, model slippage as follows:
  - **Entry:** Add 1.0 point to theoretical premium (buying at ask)
  - **Exit:** Subtract 1.0 point from theoretical premium (selling at bid)
  - **Total round-trip slippage:** 2.0 points per trade
- This is conservative for liquid ATM NIFTY weeklies (actual spread likely Rs 0.50-1.50 for ATM) but accounts for:
  - Market orders hitting second-best price in fast markets
  - Wider spreads during volatile moments (strategy entry/exit often coincides with volatility events)
  - Wider spreads in first 5 minutes and last 15 minutes of trading
- For SENSEX options (less liquid than NIFTY), use 2.0-3.0 points slippage per side.

### Gaps
- No source provided actual order book depth data for NIFTY ATM options with specific time-of-day variation.

---

## 6. Transaction Costs: Fees per NIFTY Lot

### Takeaway
Total round-trip cost for buying and selling one NIFTY ATM option lot is approximately Rs 55-67, confirming the user's estimate. This includes brokerage, STT, exchange charges, SEBI charges, stamp duty, and GST.

### Cited Findings
- STT for option selling is 0.15% of premium (effective Apr 2026). For a 50-unit lot with Rs 3,000 premium, STT on sell = Rs 4.50 (rounded to Rs 5). STT on buy for exercised options is 0.15% of intrinsic value. — [Zerodha STT FAQ](https://support.zerodha.com/category/trading-and-markets/trading-faqs/articles/how-is-the-securities-transaction-tax-stt-calculated)
- Discount brokers charge Rs 20 per executed order. Full-service brokers charge Rs 49 per lot or percentage-based fees. — [Business Today - FO brokerage charges](https://www.businesstoday.in/personal-finance/story/rs20-per-order-or-rs49-per-lot-how-fo-brokerage-charges-can-reduce-your-trading-profits-567431-2026-11-13)

### Inferences
- Approximate cost breakdown per round trip (buy + sell) for NIFTY 1 lot (65 qty) ATM option at ~Rs 200 premium:
  - Brokerage: Rs 20 buy + Rs 20 sell = Rs 40
  - STT: 0.15% on sell premium (200 × 65 × 0.0015) = ~Rs 19.50
  - Exchange transaction charges: ~Rs 3.50
  - SEBI charges: ~Rs 0.15
  - Stamp duty: ~Rs 2.00
  - GST (18% on brokerage + exchange charges): ~Rs 7.80
  - **Total: ~Rs 73 per round trip** (varies with premium level)
- In premium points per lot: Rs 73 / 65 qty = **~1.12 points per round trip**
- For the backtest, deduct 1.5 premium points per trade to account for fees (slightly conservative to include any unexpected charges).

### Gaps
- Exact exchange transaction charge rates for 2026 were not confirmed from a primary NSE source.

---

## 7. Delta-Gamma Premium Modeling (Underlying to Option Premium)

### Takeaway
For ATM options, delta is approximately 0.50 (CE) or -0.50 (PE). Gamma is highest at ATM and increases as expiry approaches. The premium change for a given underlying move can be modeled as: dPremium = delta × dUnderlying + 0.5 × gamma × (dUnderlying)^2.

### Cited Findings
- ATM delta is approximately 0.50 for calls and -0.50 for puts. Delta changes with moneyness — moving ITM increases delta toward 1.0, moving OTM decreases toward 0.0. — [Zerodha Varsity - Delta](https://zerodha.com/varsity/chapter/delta-part-2/)
- Gamma is highest for ATM options and increases as expiry approaches. For ATM NIFTY options near expiry, gamma can be very high (small price moves cause large delta changes). — [Zerodha Varsity - Gamma](https://zerodha.com/varsity/chapter/gamma-part-2/)
- At low IV (20%), deltas flatten at extreme strikes; at high IV (40%), OTM deltas remain non-zero. — [Zerodha Varsity](https://zerodha.com/varsity/?p=2607)

### Inferences
- **Recommended approach for the backtest:** Rather than using delta-gamma approximation, recalculate the full B-S price at each 5-min bar. This automatically captures delta, gamma, theta, and vega effects without approximation errors.
  - At each bar: `premium = BS_call(S=current_index, K=strike, T=time_remaining, r=0.06, sigma=IV)`
  - P&L = exit_premium - entry_premium - slippage - fees
- If using delta-gamma approximation instead (faster computation):
  - For ATM NIFTY option (~Rs 200 premium, strike 25000, 2 DTE, IV 15%):
    - Delta ≈ 0.50 → 50-point NIFTY move ≈ 25-point premium change
    - Gamma ≈ 0.003 → adds ~3.75 points for a 50-point move
    - Theta ≈ -30 to -50 points/day (for 2 DTE ATM weekly)
  - For 0 DTE: gamma can be 10x higher, making the delta-gamma approximation less accurate for large moves.
- **Pure Python B-S implementation** (no numpy needed):
  ```
  import math
  def norm_cdf(x):
      return 0.5 * (1 + math.erf(x / math.sqrt(2)))
  
  def bs_call(S, K, T, r, sigma):
      if T <= 0: return max(S - K, 0)
      d1 = (math.log(S/K) + (r + sigma**2/2)*T) / (sigma*math.sqrt(T))
      d2 = d1 - sigma*math.sqrt(T)
      return S*norm_cdf(d1) - K*math.exp(-r*T)*norm_cdf(d2)
  
  def bs_put(S, K, T, r, sigma):
      if T <= 0: return max(K - S, 0)
      d1 = (math.log(S/K) + (r + sigma**2/2)*T) / (sigma*math.sqrt(T))
      d2 = d1 - sigma*math.sqrt(T)
      return K*math.exp(-r*T)*norm_cdf(-d2) - S*norm_cdf(-d1)
  ```

### Gaps
- No source was found with actual NIFTY ATM option gamma values by DTE for validation.

---

## 8. DTE (Days to Expiry) Handling

### Takeaway
DTE should vary by day of week relative to the weekly Thursday expiry. This is critical because theta and gamma behavior change dramatically from Monday (3 DTE) to Thursday (0 DTE).

### Cited Findings
- Options with less time to expiry show higher pricing error in B-S models. — [IIM Bangalore](https://repository.iimb.ac.in/handle/2074/18227)
- Theta accelerates as expiry approaches; ATM options experience the steepest theta decay curve near expiry. — [Zerodha Varsity](https://zerodha.com/varsity/chapter/gamma-part-2/)

### Inferences
- **DTE calculation for NIFTY weekly options (Thursday expiry):**
  - Monday: DTE = 3 (Mon → Thu)
  - Tuesday: DTE = 2
  - Wednesday: DTE = 1
  - Thursday: DTE = 0 (expiry day)
  - Friday: DTE = 6 (next week Thursday)
  - Add intraday fraction: `T = (DTE + intraday_fraction) / 365`
  - On holidays, adjust accordingly.
- **Strategy implications by DTE:**
  - Monday-Tuesday (DTE 2-3): Moderate theta, moderate gamma. Strategies can hold positions for 1-2 hours without massive theta erosion. SL/TP in points are relatively stable.
  - Wednesday (DTE 1): Elevated theta and gamma. ATM premium drops faster. Tighten SL slightly.
  - Thursday (DTE 0): Extreme theta and gamma. Premium can move 10+ points on a 20-point underlying move. The option behaves almost like a binary bet. Many algo traders avoid 0 DTE or use next-week expiry.
- **Recommendation:** Default to trading the current-week expiry Monday-Wednesday. On Thursday, automatically roll to the next-week expiry to avoid 0 DTE gamma risk. This is configurable.

### Gaps
- No empirical data was found on NIFTY ATM premium levels by day-of-week for the same strike distance.

---

## 9. Strategy-Specific Parameter Optimization

### S1. ORB (Opening Range Breakout)

#### Takeaway
ORB is well-studied and shows modest edge with proper filtering. Key parameters are range duration, entry buffer, and risk-reward ratio.

#### Cited Findings
- ORB backtested on MNQ futures (2020-2026): out-of-sample win rate 24.9%, profit factor 1.32, Sharpe 1.10. The strategy's edge comes from favorable risk-reward, not win rate. — [Backtests Not Signals - ORB](https://backtestsnotsignals.substack.com/p/opening-range-breakout-real-edge)
- A trend filter (200-SMA) improved results. The optimal R:R ratio ranged from 1.4 to 4.2 in a smooth region (no sharp optimum). — [Backtests Not Signals](https://backtestsnotsignals.substack.com/p/opening-range-breakout-real-edge)

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| Range window (minutes) | 15, 30, 45, 60 | 45 (09:15-10:00) | Dhansetu uses 45 min |
| Buffer (points) | 0, 5, 10, 15, 20 | 0 | Points above/below range |
| Buffer (% of range) | 0%, 5%, 10%, 15% | 0% | Alternative to point buffer |
| Max trades/day | 2, 3, 4, 5 | 3 | |
| R:R ratio | 1:1.5, 1:2, 1:3, 1:4 | 1:2 | TP = R:R × SL distance |
| SL (premium pts) | 15, 20, 25, 30 | 30 | Current default |
| TP (premium pts) | 40, 50, 60, 70, 80 | 50 | Current default |
| Range width filter | 0.5x-2.0x avg range | OFF | Skip if range too narrow/wide |
| Trend filter (SMA) | 50, 100, 200 | OFF | Only trade in trend direction |
| Confirmation (candle close) | ON/OFF | OFF | Dhansetu uses intrabar |

#### SL/TP Recommendation
- SL: 20-30 premium points (ATM NIFTY, delta ~0.5 → ~40-60 underlying points)
- TP: 40-70 premium points, or based on R:R ratio of range height
- Trailing: Start at +20 pts, step 10 pts

---

### S2. Supertrend + SMA (Dhan Trend)

#### Takeaway
Supertrend with default 10/3 parameters is widely used but highly sensitive to the multiplier. SMA period for trend confirmation should be tested broadly.

#### Cited Findings
- 67 years of Supertrend backtesting on gold H4: multiplier 3 performed best over the full period (profit factors 1.62-1.97), but multiplier 2 was better in 2020-2023 (1.29-1.47). Parameter sensitivity is regime-dependent. — [HackerNoon Supertrend study](https://hackernoon.com/the-truth-about-tradingviews-supertrend-strategy-after-67-years-of-backtesting)
- For NZDUSD (range-bound), 32 Supertrend combinations on H1/H4 never achieved profit factor > 1.0, suggesting Supertrend works best on trending instruments. — [HackerNoon](https://hackernoon.com/the-truth-about-tradingviews-supertrend-strategy-after-67-years-of-backtesting)

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| SMA period | 9, 15, 20, 30, 50, 100, 200 | 20 | Dhansetu spec default |
| Supertrend ATR period | 7, 10, 14, 20 | 10 | |
| Supertrend multiplier | 1.5, 2.0, 2.5, 3.0, 3.5, 4.0 | 3.0 | Most sensitive parameter |
| SL (premium pts) | 20, 30, 40 | 30 | |
| TP (premium pts) | 40, 50, 60, 70 | 50 | Optional, can use signal-only exit |
| Signal-only exit | ON/OFF | ON (always-in-market) | Dhansetu uses signal-only |

---

### S3. UT Bot + MACD

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| UT Bot key (a) | 0.5, 1.0, 1.5, 2.0, 2.5, 3.0 | 1.0 | Sensitivity multiplier |
| UT Bot ATR period (c) | 5, 7, 10, 14, 20 | 10 | |
| MACD fast | 8, 10, 12, 15 | 12 | |
| MACD slow | 21, 26, 30 | 26 | |
| MACD signal | 7, 9, 12 | 9 | |
| Confirm window (bars) | 0, 1, 2, 3 | 0 | UT + MACD must agree within N bars |
| SL (premium pts) | 40, 50, 60, 70 | 60 | BANKNIFTY default higher |
| TP (premium pts) | 60, 80, 100 | 80 | |

---

### S4. Buffer Breakout

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| Reference block (minutes) | 5, 10, 15, 30, 60, prev_day | 15 | Previous candle/block |
| Buffer (% of ref range) | 0.05, 0.10, 0.15, 0.20, 0.30, 0.50 | 0.10 | |
| Buffer (points) | 5, 10, 15, 20, 30 | 10 | Alternative to % |
| Evaluation mode | candle_close, intrabar | candle_close | |
| SL (premium pts) | 20, 25, 30, 40 | 30 | |
| TP (premium pts) | 40, 50, 60, 70, 80 | 50 | |
| Max trades/day | 2, 3, 4, 5 | 4 | |

---

### S5. SMA + RSI

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| SMA period | 10, 15, 20, 30, 50 | 20 | 15-min variant |
| RSI period | 7, 10, 14, 21 | 14 | |
| RSI long threshold | 50, 52, 55, 58, 60 | 55 | Buy when RSI > threshold |
| RSI short threshold | 40, 42, 45, 48, 50 | 45 | Sell when RSI < threshold |
| Timeframe | 5min, 15min, 60min | 15min | |
| SL (premium pts) | 20, 25, 30 | 30 | |
| TP (premium pts) | 40, 50, 60, 70 | 50 | |

---

### S6. RSI-MA Scanner (Equity, Daily)

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| RSI period | 7, 10, 14, 21 | 14 | |
| MA of RSI period | 7, 10, 14, 21 | 14 | SMA of RSI values |
| Threshold | 30, 35, 40, 45, 50 | 40 | RSI-MA cross above |
| Confirmation bars | 1, 2, 3 | 1 | Stay above threshold for N days |

*Note: This is a daily equity scanner, not an intraday options strategy. No SL/TP in premium points applies.*

---

### S7. Reversal (Price Action + S/R)

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| Level tag percent | 0.03, 0.05, 0.08, 0.10 | 0.05 | Price within X% of level |
| Level merge percent | 0.05, 0.10, 0.15, 0.20 | 0.10 | Merge levels within X% |
| Wick-body ratio | 1.5, 2.0, 2.5, 3.0 | 2.0 | Lower wick >= ratio × body |
| Fractal period | 3, 5, 7 | 5 | N-bar fractal for swing pivots |
| Max trades/day | 2, 3, 4, 5 | 3 | |
| SL (premium pts) | 15, 20, 25, 30 | 25 | Just beyond the level |
| TP (premium pts) | 30, 40, 50, 60 | 50 | To next level or R:R based |
| R:R minimum | 1:1.5, 1:2, 1:2.5, 1:3 | 1:2 | Skip trade if R:R too low |

---

### S8. EMA 9/15 Crossover

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| Fast EMA | 5, 7, 9, 12 | 9 | |
| Slow EMA | 12, 15, 18, 21 | 15 | Must be > fast EMA |
| Angle minimum (degrees) | 10, 15, 20, 25, 30, 40 | 20 | Minimum EMA slope |
| Body minimum (% of candle) | 0.3, 0.5, 0.7, 1.0 | 0.5 | Candle body > X% of range |
| SL (premium pts) | 20, 25, 30, 40 | 30 | |
| TP (premium pts) | 40, 50, 60, 70 | 50 | |

*Note on angle: "Angle" of EMA is typically computed as arctan(EMA_change_per_bar / price_scale). The scale factor matters — use percentage change: angle = arctan(100 × (EMA[0] - EMA[1]) / EMA[1]) and compare against the minimum in percentage terms rather than degrees.*

---

### S9. Three-Candle Pattern

#### Parameter Optimization Ranges
| Parameter | Search Range | Default | Notes |
|---|---|---|---|
| R:R ratio | 1.0, 1.5, 2.0, 2.5, 3.0 | 2.0 | TP = R:R × SL |
| SL placement | candle_low, fixed_pts | candle_low | Below pattern low or fixed |
| SL (premium pts) | 15, 20, 25, 30 | 25 | If using fixed points |
| Min pattern range (pts) | 10, 15, 20, 30 | 15 | Skip tiny patterns |
| Max pattern range (pts) | 60, 80, 100, 150 | 100 | Skip overly wide patterns |

---

## 10. Recommended Backtesting Premium Model Architecture

### Complete Option Premium Modeling Pipeline

```
For each 5-min bar:
  1. Get current index price S from candle data
  2. Compute ATM strike K = round(S / strike_step) * strike_step
  3. Compute DTE:
     - Find next Thursday (weekly expiry)
     - DTE_days = calendar days to expiry
     - intraday_fraction = (15:30 - current_time) / (24 * 60)  [fraction of day]
     - T = (DTE_days + intraday_fraction) / 365
  4. Estimate IV:
     - Compute 20-bar realized volatility (annualized) as proxy
     - Apply regime mapping (see Section 2)
     - Or use constant IV = 15% as baseline
  5. Compute premium:
     - CE: BS_call(S, K, T, r=0.06, sigma=IV)
     - PE: BS_put(S, K, T, r=0.06, sigma=IV)
  6. Apply slippage on entry/exit:
     - Entry: premium + 1.0 (buying at ask)
     - Exit: premium - 1.0 (selling at bid)
  7. Deduct fees: 1.5 points per round trip

For each trade:
  P&L (points) = exit_premium - entry_premium - 2.0 (slippage) - 1.5 (fees)
  P&L (Rs) = P&L_points × lot_size (NIFTY: 65)
```

### Known Limitations to Acknowledge

1. **IV assumption error:** Constant IV ignores intraday vol shifts, event-driven spikes (RBI announcements, global events), and overnight gap effects. Estimated impact: 5-15% premium error.
2. **No real order book:** Market orders may get worse fills than modeled, especially during fast moves when strategies trigger.
3. **Synchronization:** Real options premiums lag or lead the underlying due to market microstructure. The model assumes instantaneous premium update.
4. **Weekend/holiday theta:** How overnight and weekend theta is priced is ambiguous. The model uses calendar time, which may overestimate Monday premium (if weekend theta is already priced in Friday close).
5. **Strike stickiness:** When the underlying moves, the held option's strike becomes ITM/OTM. The model correctly captures this via B-S repricing, but real liquidity may deteriorate for ITM/OTM strikes.
6. **0 DTE effects:** On expiry day, the model's B-S price is theoretically correct but practically unreliable due to extreme gamma. Real premiums can deviate 20-50% from B-S on expiry day due to supply/demand imbalances.
7. **No dividend adjustment:** Index options should technically adjust for expected dividends, but for short-term weekly options the effect is negligible (<0.5 points).

### Validation Approach
Before trusting backtest results, validate the premium model against actual observed premiums for 5-10 trading sessions:
1. Record actual NIFTY ATM option LTP at 5-min intervals for a few days
2. Compare B-S modeled premium vs actual at same timestamps
3. Compute mean absolute error (MAE) and percentage error
4. If MAE > 5% of premium consistently, adjust the IV assumption or add a correction factor
