# India Market Considerations and Regime Detection for 900-Day Intraday Options Backtest

## NSE/BSE Trading Holidays (Jan 2023 – Dec 2026)

### Takeaway
NSE typically observes 14–16 trading holidays per year. Official holiday lists are published annually via SEBI/NSE circulars. Programmatic access is available through NSE's website and third-party APIs.

### Cited Findings

**2023 NSE Trading Holidays (15 holidays):**
1. Jan 26 (Thu) – Republic Day
2. Mar 7 (Tue) – Holi
3. Mar 30 (Thu) – Ram Navami
4. Apr 4 (Tue) – Mahavir Jayanti
5. Apr 7 (Fri) – Good Friday
6. Apr 14 (Fri) – Dr. Ambedkar Jayanti
7. May 1 (Mon) – Maharashtra Day
8. Jun 28 (Wed) – Bakri Id
9. Aug 15 (Tue) – Independence Day
10. Sep 19 (Tue) – Ganesh Chaturthi
11. Oct 2 (Mon) – Mahatma Gandhi Jayanti
12. Oct 24 (Tue) – Dussehra
13. Nov 14 (Tue) – Diwali-Balipratipada
14. Nov 27 (Mon) – Gurunanak Jayanti
15. Dec 25 (Mon) – Christmas
— [ClearTax](https://cleartax.in/s/stock-market-holidays-2023)

**2024 NSE Trading Holidays (approx. 14–15 holidays):**
Specific dates not fully confirmed from a single source during research. Official NSE circular CD65903 is available at [NSE Archives](https://nsearchives.nseindia.com/content/circulars/CD65903.pdf). Key holidays include Republic Day (Jan 26), Holi, Ram Navami, Mahavir Jayanti, Good Friday, Maharashtra Day, Independence Day (Aug 15), Ganesh Chaturthi, Gandhi Jayanti (Oct 2), Dussehra, Diwali, Guru Nanak Jayanti, Christmas (Dec 25).

**2025 NSE Trading Holidays (14 weekday holidays):**
1. Feb 26 (Wed) – Maha Shivaratri
2. Mar 14 (Fri) – Holi
3. Mar 31 (Mon) – Id-ul-Fitr
4. Apr 10 (Thu) – Mahavir Jayanti
5. Apr 14 (Mon) – Dr. Ambedkar Jayanti
6. Apr 18 (Fri) – Good Friday
7. May 1 (Thu) – Maharashtra Day
8. Aug 15 (Fri) – Independence Day
9. Aug 27 (Wed) – Ganesh Chaturthi
10. Oct 2 (Thu) – Dussehra / Gandhi Jayanti
11. Oct 21 (Tue) – Diwali-Laxmi Pujan
12. Nov 5 (Wed) – Prakash Gurpurb (some segments)
13. Dec 25 (Thu) – Christmas
— [ClearTax](https://cleartax.in/s/stock-market-holidays-2025)
Note: Republic Day (Jan 26) fell on Sunday; Ram Navami (Apr 6) on Sunday; Eid-ul-Adha (Jun 7) on Saturday; Muharram (Jul 6) on Sunday — these did not reduce trading days.

**2026 NSE Trading Holidays (15 holidays):**
1. Jan 26 (Mon) – Republic Day
2. Mar 3 (Tue) – Holi
3. Mar 26 (Thu) – Shri Ram Navami
4. Mar 31 (Tue) – Shri Mahavir Jayanti
5. Apr 3 (Fri) – Good Friday
6. Apr 14 (Tue) – Dr. Ambedkar Jayanti
7. May 1 (Fri) – Maharashtra Day
8. May 28 (Thu) – Bakri Id
9. Jun 26 (Fri) – Muharram
10. Sep 14 (Mon) – Ganesh Chaturthi
11. Oct 2 (Fri) – Mahatma Gandhi Jayanti
12. Oct 20 (Tue) – Dussehra
13. Nov 10 (Tue) – Diwali-Balipratipada
14. Nov 24 (Tue) – Prakash Gurpurb Sri Guru Nanak Dev
15. Dec 25 (Fri) – Christmas
— [Latestly](https://www.latestly.com/india/information/stock-market-holidays-in-2026-nse-to-observe-15-non-trading-days-in-coming-year-check-full-list-here-7249810.html/amp)

**Programmatic Access:**
- NSE publishes official holiday circulars at [nsearchives.nseindia.com](https://nsearchives.nseindia.com) in PDF format, typically under `/content/circulars/` paths
- NSE's market data page: [nseindia.com/products-services/equity-market-timings-holidays](https://www.nseindia.com/products-services/equity-market-timings-holidays)
- Third-party APIs: Zerodha's holiday calendar endpoint, Angel One, 5Paisa all publish machine-readable holiday lists
- Python libraries: `exchange_calendars` package supports NSE (XNSE exchange code) and provides holiday lists programmatically
- Upstox and Zerodha maintain curated holiday pages updated annually — [Zerodha](https://zerodha.com/z-connect/traders-zone/holidays/trading-holidays-2015-nse-bse-mcx)

### Inferences
- Over 900 trading days (Jan 2023 – Dec 2026), approximately 56–60 holidays reduce the total. With ~252 potential trading days/year × 4 years = ~1008 days minus ~58 holidays minus weekends already excluded = approximately 950 actual trading days. So 900 trading days covers roughly Jan 2023 to roughly mid-Oct 2026.
- Holidays often cluster around Oct-Nov (festival season: Dussehra, Diwali, Guru Nanak Jayanti) creating shorter trading weeks with altered liquidity.
- When holidays fall on Tuesday or Thursday, traders get long weekends (Mon-Tue off or Thu-Fri off), creating gap risk for overnight options positions.

### Gaps
- Full confirmed 2024 holiday list was not retrieved from a single definitive source during this research. The NSE circular PDF should be downloaded directly for exact dates.


## Weekly and Monthly Option Expiry Day Effects

### Takeaway
Weekly expiry days exhibit heightened intraday volatility due to rapid theta decay and gamma exposure. A major structural change occurred in Nov 2024 (SEBI limited weekly expiries to one benchmark per exchange) and Sep 2025 (NSE moved NIFTY weekly expiry from Thursday to Tuesday).

### Cited Findings

**Expiry Day Structure (Historical and Current):**
- Pre-Nov 2024: NSE offered weekly expiries on NIFTY (Thursday), BankNifty (Wednesday), FinNifty (Tuesday), Midcap Select (Monday) — [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- Nov 20, 2024: SEBI limited weekly expiries to one benchmark index per exchange. NSE retained only NIFTY weekly expiry; BSE retained only SENSEX weekly expiry. BankNifty, FinNifty, Midcap Select weekly expiries were discontinued — [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- Sep 2025: NSE moved NIFTY weekly expiry from Thursday to Tuesday. BSE took the Thursday slot for SENSEX — [IndMoney](https://www.indmoney.com/blog/stocks/nse-weekly-expiry-tuesday-traders-strategy-impact)

**Volatility Effects on Expiry Day:**
- Options experience accelerated theta decay on expiry day, especially in the last 2-3 hours of trading — [5Paisa](https://www.5paisa.com/stock-market-guide/derivatives-trading-basics/option-greeks-for-weekly-expiry-trading-nifty-and-bank-nifty-focus)
- Monday and Tuesday became the most volatile sessions under the new Tuesday expiry regime, as weekend gap risk directly feeds into expiry day — [IndMoney](https://www.indmoney.com/blog/stocks/nse-weekly-expiry-tuesday-traders-strategy-impact)
- Faster theta decay occurs because Friday's close leaves Monday as "just one day before expiry," causing sharp premium erosion over the weekend — [IndMoney](https://www.indmoney.com/blog/stocks/nse-weekly-expiry-tuesday-traders-strategy-impact)
- Monthly expiry (last Thursday of month) historically shows higher volumes and wider price swings than weekly expiry — [HDFC Sky](https://hdfcsky.com/blogs/market-wtf-by-sky/the-fo-expiry-rally-why-markets-often-move-upon-thursdays)

**Key Implications for Options Buying Strategies:**
- On expiry day, out-of-the-money (OTM) options can move 300-500% if the underlying makes a sharp directional move, creating high reward-to-risk setups for buyers
- Conversely, time decay destroys OTM option value rapidly; options bought in the morning can lose 50-80% of their value by afternoon even with minimal underlying movement
- The "pin risk" phenomenon: NIFTY often gravitates toward the strike with maximum open interest on expiry, leading to sideways chop that kills option buyers

### Inferences
- For backtesting: the expiry day regime must be treated separately. Strategy parameters (stop-loss %, target %, time-based exit) likely need different values on expiry days vs. non-expiry days.
- The Sep 2025 shift from Thursday to Tuesday expiry creates a structural break in the data. Any backtest spanning this period needs to handle the expiry day change explicitly.
- For options buying strategies specifically, expiry day trades should use ATM or slightly ITM options to avoid theta ravage, or the system should recognize and trade the gamma-scalping opportunity.

### Gaps
- Quantitative data on average intraday range on expiry vs. non-expiry days was not found with specific numbers.


## Calendar Effects in Indian Markets

### Takeaway
Indian markets are heavily affected by Union Budget day, RBI Monetary Policy days, election result days, and global events (FOMC). These create predictable volatility spikes that must be accounted for in backtesting.

### Cited Findings

**Budget Day (typically Feb 1):**
- Budget day historically produces some of the largest single-day moves in NIFTY. India VIX typically rises 20-40% in the week leading up to Budget — [ClearTax](https://cleartax.in/s/budget-day-market-movement-history-in-india)
- Options premiums inflate significantly 2-3 days before Budget due to implied volatility expansion; post-Budget IV crush can destroy long premium positions even if direction is correct — [5Paisa](https://www.5paisa.com/news/nifty-trends-sector-growth-expectations-for-union-budget-2025-26)

**RBI Monetary Policy Days (bi-monthly, typically around Feb, Apr, Jun, Aug, Oct, Dec):**
- RBI policy announcements occur at 10:00 AM IST, creating a known event window
- Markets often show compressed ranges before the announcement and expansion after
- India VIX rises in the days leading up to RBI policy and falls after the event passes

**Election Result Days:**
- India VIX spiked to 26.75 on June 4, 2024, coinciding with the 2024 Lok Sabha election results — [TapeTide](https://tapetide.com/insight/market-valuation/india-vix-history)
- Election-related uncertainty can persist for weeks; the 2024 election saw VIX elevated for 16 days above 20 — [TapeTide](https://tapetide.com/insight/market-valuation/india-vix-history)

**FOMC Impact:**
- US Federal Reserve rate decisions (FOMC meetings, ~8 per year) affect Indian markets the following morning due to the time zone difference
- FOMC decisions at 2:30 PM ET (12:00 AM IST next day) create gap-up/gap-down openings in Indian markets
- The 9:15 AM IST opening candle on post-FOMC days often shows the largest gap of the week

**Other Calendar Effects:**
- Muhurat trading (Diwali evening): 1-hour special session with historically bullish bias
- F&O expiry week: Premium writers roll positions, creating unusual flows especially on Wednesday-Thursday (now Monday-Tuesday)
- Quarter-end (Mar 31, Jun 30, Sep 30, Dec 31): FII/DII window-dressing creates directional flows
- Advance tax payment deadlines (Jun 15, Sep 15, Dec 15, Mar 15): Market often sees selling pressure as corporates liquidate to pay taxes

### Inferences
- A robust backtest should tag each trading day with event flags (budget_day, rbi_policy, election_day, fomc_next_day, expiry_day, quarter_end) and either exclude these from strategy performance metrics or treat them as a separate regime.
- Options buying strategies may actually benefit from pre-event volatility expansion, but backtesting must correctly model the IV levels prevailing at trade entry.

### Gaps
- Exact quantitative impact of each calendar event (average move in points, win rate change) was not found in a single consolidated source.


## Pre-Open Session (09:00–09:15) and Candle Data Impact

### Takeaway
The NSE pre-open session runs from 9:00 to 9:15 AM and determines the opening price through a call auction mechanism. The first "trading candle" should start at 9:15, not 9:00. Pre-open data requires special handling in backtesting.

### Cited Findings

**Pre-Open Session Structure:**
- 9:00–9:08 AM: Order entry/modification/cancellation period — orders can be placed but no matching occurs — [NSE India](https://www.nseindia.com/products-services/equity-market-pre-open)
- 9:08–9:12 AM: Order matching and trade confirmation — a single equilibrium price is determined through call auction — [NSE India](https://www.nseindia.com/products-services/equity-market-pre-open)
- 9:12–9:15 AM: Buffer period / transition to continuous trading — [NSE India](https://www.nseindia.com/products-services/equity-market-pre-open)
- 9:15 AM: Continuous trading begins

**Impact on Candle Data:**
- The 9:15 AM candle in most data feeds includes the opening trade from the pre-open auction, which can create misleading wicks
- Some data providers include a "pre-open" candle from 9:00-9:15 that shows the auction price discovery; this should be excluded from intraday strategy signals
- The opening price at 9:15 is determined by the call auction, not by continuous trading, so the first few seconds of the 9:15 candle can show significant volume but not genuine price discovery

**Algo Trading Implications:**
- Order placement is possible from 9:00 AM, but orders entered during pre-open may get modified auction prices
- For F&O (derivatives), there is no pre-open session for most contracts — continuous trading starts at 9:15 AM — [NSE India](https://www.nseindia.com/static/products-services/equity-derivatives-pre-open-session)
- Backtesting should use 9:15 AM as the first actionable candle for derivatives strategies
- The first 5-minute candle (9:15-9:20) often has the highest volume and widest range of the day due to overnight order accumulation

### Inferences
- For 5-minute candle backtesting of options: start the data at 9:15 AM. Any data before 9:15 is pre-open auction data for equities (no pre-open exists for F&O).
- The 9:15-9:20 candle is noisy — strategies that trade immediately at open should account for wider spreads and potential slippage during this period.
- Market closes at 3:30 PM IST for equity and F&O. The last 5-minute candle (3:25-3:30) can also show closing auction effects.

### Gaps
- Specific data on how different brokers/data providers handle the pre-open session in their candle feeds was not systematically documented.


## India VIX Historical Regime Changes (2023–2026)

### Takeaway
India VIX has shown distinct regimes over the backtesting period, ranging from extreme lows (~9-10) during calm bull markets to spikes above 25 during election and macro stress. The average has drifted between 12-15.

### Cited Findings

**India VIX Annual Summary:**

| Year | High | Low | Average | Days > 20 |
|---|---|---|---|---|
| 2023 | 17.71 (Jan 30) | 10.14 (Jul 28) | 12.44 | 0 |
| 2024 | 26.75 (Jun 4) | 10.20 (Apr 23) | 14.67 | 16 |
| 2025 | 22.79 (Apr 7) | 9.15 (Dec 26) | 13.38 | 6 |
| 2026 YTD | 27.89 (Mar 30) | 9.19 (Jan 1) | 15.08 | 19 |
— [TapeTide](https://tapetide.com/insight/market-valuation/india-vix-history)

**VIX Level Interpretations for Strategy Use:**
- VIX 10-15: Calm/bullish regime, standard position sizing appropriate. Breakout strategies face more false signals; mean-reversion/range strategies perform better — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)
- VIX 15-25: Elevated caution zone. Reduce position size. Often coincides with upcoming events (elections, budget, RBI) — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)
- VIX >25: Extreme fear/panic. Breakout strategies more likely to follow through. Major crashes or spikes often accompany VIX above 25 — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)

**Notable VIX Regime Changes:**
- 2023: Remarkably calm year — VIX never exceeded 20. Persistent low-vol bull market. Options buying strategies likely underperformed due to theta decay in low-IV environments.
- Jun 2024: Election-driven VIX spike to 26.75 — 16 days above 20 in the year. This represents the kind of regime shift that can either make or destroy options buying strategies depending on positioning.
- Apr 2025: VIX spiked to 22.79, likely related to global macro concerns. VIX then collapsed to record lows of 9.15 by Dec 2025 — [TapeTide](https://tapetide.com/insight/market-valuation/india-vix-history)
- Mar 2026: Highest VIX of the period at 27.89, with 19 days above 20 YTD — the most volatile year in the backtest window — [TapeTide](https://tapetide.com/insight/market-valuation/india-vix-history)

**VIX-Nifty Correlation Signals:**
- VIX and Nifty moving up together: Options traders buying protection despite rally — move may be unsustainable — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)
- VIX flat or falling while Nifty drops: Possible panic exhaustion, potential short-covering bounce — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)
- VIX mean reversion: Above 25-30 tends to revert over days/weeks. Sharp VIX decline with Nifty recovery may signal high-probability long entry — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)

### Inferences
- India VIX is a strong regime filter for options buying strategies. A VIX-based filter (e.g., trade only when VIX > 13 or VIX < 22) can significantly improve win rates by avoiding low-volatility chop (where options bleed theta) and extreme volatility (where stops get blown).
- The 2023 all-year-below-20 VIX regime suggests that any options buying strategy must have a "low vol mode" — either sit out or use tighter targets and faster time-based exits.
- For backtesting, India VIX historical data can be downloaded from NSE India: [nseindia.com/products-services/indices-indiavix-index](https://www.nseindia.com/products-services/indices-indiavix-index)

### Gaps
- Specific causes of the Apr 2025 and Mar 2026 VIX spikes were not identified in the sources retrieved.
- Intraday India VIX data (5-minute granularity) availability for backtesting was not confirmed.


## Regime Detection Methods for 5-Minute Intraday Data

### Takeaway
Effective regime detection for 5-minute data combines ATR-based volatility classification with ADX trend strength. The Hurst exponent offers theoretical value but limited practical results on intraday Indian market data. A multi-factor regime classifier using ADX + ATR ratio is the most practical approach.

### Cited Findings

**ADX + ATR Regime Classifier (Most Practical):**
Four-regime model using ADX (period 14, threshold 25) and ATR ratio (current ATR / long-term average ATR):

| Regime | Condition | Strategy Implication |
|---|---|---|
| Trending | ADX ≥ 25 | Momentum/breakout strategies — follow the trend |
| Ranging | ADX < 25, ATR ratio ≤ 0.6 | Mean-reversion/scalping — fade extremes |
| Volatile | ADX < 25, ATR ratio ≥ 1.4 | Avoid or use wider stops — erratic movement |
| Neutral | ADX < 25, 0.6 < ATR ratio < 1.4 | Transition state — reduce position size |
— [TradingView Regime Classifier](https://www.tradingview.com/script/FY9s2d7D-Regime-Classifier-JOAT/)

**ATR-Based Chop Filter:**
- Calculate ATR(14) on 5-minute candles
- Compare current ATR to its 50-period or 100-period moving average
- If ATR < 0.6 × average ATR → choppy/low-vol regime → avoid trading
- If ATR > 1.4 × average ATR → high-vol regime → trade with caution or adjusted parameters
- This is the simplest and most robust filter for intraday use

**ADX (Average Directional Index):**
- ADX > 25 on 5-min timeframe indicates trending conditions
- ADX < 20 indicates ranging/choppy conditions
- Use +DI/-DI crossovers for trend direction within trending regime
- Lag is a concern on 5-minute data; consider using ADX(10) instead of ADX(14) for faster response

**Hurst Exponent:**
- Moving Hurst indicator compares H100 and H150 windows; crossover signals showed statistically significant profits vs. moving average on select Indian stocks (Cipla: +296 units vs. +25; UltraTech: +8,824 vs. +4,763) — [MDPI](https://mdpi.com/1911-8074/17/9/390)
- However, the study used daily data, not intraday, and tested only 3 stocks out of 50 — [MDPI](https://mdpi.com/1911-8074/17/9/390)
- H > 0.5 → trending (persistent); H < 0.5 → mean-reverting; H ≈ 0.5 → random walk
- Computing Hurst on rolling 100-bar windows of 5-min data is computationally expensive and may produce noisy signals

**Realized vs. Implied Volatility Ratio:**
- RV/IV ratio > 1.0 → realized volatility exceeds what options are pricing → options are "cheap" → favorable for buying
- RV/IV ratio < 0.8 → options are expensive relative to actual moves → unfavorable for buying
- For Indian markets, compare intraday realized vol (from 5-min returns) against prevailing ATM IV from option chain

### Inferences
- **Recommended primary regime filter:** ADX(14) + ATR ratio on 5-minute NIFTY/SENSEX data. This is simple, well-understood, and computationally cheap. Classify into 4 regimes and use different strategy parameters for each.
- **Secondary filter:** India VIX level as a daily regime overlay (see VIX section above).
- **Tertiary filter:** RV/IV ratio to decide whether options are fairly priced for buying.
- Hurst exponent is academically interesting but impractical for real-time 5-minute intraday use due to computational cost and noise.
- For implementation, pre-compute regime labels for each 5-min bar in the historical data before running strategy backtests.

### Gaps
- No study was found that specifically tested regime detection methods on 5-minute NIFTY index data.
- Optimal ADX/ATR parameters for Indian market 5-minute data have not been published — the defaults (14-period, 25 threshold, 0.6/1.4 multipliers) are starting points that need optimization.


## Market Regime Classification Framework

### Takeaway
A five-regime classification (trending up, trending down, range-bound, high volatility, low volatility) can be implemented using a combination of moving average slope, ADX, and ATR relative to its historical average.

### Cited Findings

**Proposed Classification Logic for 5-Minute NIFTY/SENSEX Data:**

| Regime | Detection Method | Options Buying Implication |
|---|---|---|
| **Trending Up** | ADX > 25 AND +DI > -DI AND price > EMA(20) | Buy calls on pullbacks to EMA; momentum entries |
| **Trending Down** | ADX > 25 AND -DI > +DI AND price < EMA(20) | Buy puts on rallies to EMA; momentum entries |
| **Range-Bound/Choppy** | ADX < 20 AND ATR ratio < 0.8 | Avoid options buying; theta decay dominates |
| **High Volatility** | ATR ratio > 1.4 (regardless of ADX) | Wider stops; use ATM/ITM options; event-driven trades |
| **Low Volatility** | ATR ratio < 0.6 AND ADX < 20 | Sit out or use very tight scalping targets |

**Persistence and Quality Metrics:**
- Regime persistence (consecutive bars in same regime) is important — a regime that just started is less reliable than one that has persisted for 10+ bars — [TradingView Regime Classifier](https://www.tradingview.com/script/FY9s2d7D-Regime-Classifier-JOAT/)
- Quality metric (how clearly the market fits the current regime classification) can be computed as a composite of ADX quality and ATR quality — [TradingView Regime Classifier](https://www.tradingview.com/script/FY9s2d7D-Regime-Classifier-JOAT/)

### Inferences
- For the backtesting engine, label each 5-minute bar with one of these five regimes. Then compute strategy performance metrics per-regime to identify which regimes the strategy thrives in and which it should avoid.
- A "regime transition" flag (regime changed in last 3 bars) is useful — strategies should reduce size or sit out during regime transitions.
- Options buying strategies inherently need directional movement to profit. The range-bound and low-volatility regimes are where most options buying losses accumulate.

### Gaps
- Optimal EMA period, ADX period, and ATR lookback for Indian market 5-minute data have not been empirically validated in published research.


## India VIX as a Regime Filter

### Takeaway
India VIX is effective as a daily regime overlay filter for options strategies. VIX levels correlate with strategy mode: low VIX favors mean-reversion, high VIX favors trend-following. VIX cannot be used as a 5-minute intraday signal due to data granularity, but as a daily pre-market filter it adds significant value.

### Cited Findings

**VIX-Based Strategy Mode Selection:**
- Low VIX (10-13): Support/resistance levels hold firmly; false breakouts common. Favor range-bound strategies or avoid options buying entirely — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)
- Moderate VIX (13-18): Normal conditions; standard strategy parameters
- Elevated VIX (18-25): Increased opportunity for directional moves; breakouts more reliable. Widen stops and use larger targets — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)
- Extreme VIX (>25): Very high follow-through on breakouts but also whipsaws. Event-driven days (RBI, elections, budget). Consider sitting out or using defined-risk structures — [5Paisa](https://www.5paisa.com/blog/using-india-vix-for-intraday-trading)

**VIX Data Availability:**
- India VIX historical daily data: Available from NSE India — [nseindia.com](https://www.nseindia.com/products-services/indices-indiavix-index)
- India VIX is computed from NIFTY option prices using a modified CBOE VIX methodology
- VIX is updated every 15 seconds during market hours by NSE

### Inferences
- **Recommended implementation:** Download India VIX daily close data for the entire backtest period. Tag each trading day as Low-Vol (VIX < 13), Normal (13-18), Elevated (18-25), or Extreme (>25). Run strategy performance analysis segmented by these VIX regimes.
- **Options buying sweet spot:** VIX between 14-22 likely offers the best environment — high enough that directional moves generate meaningful option price changes, but not so high that premiums are prohibitively expensive.
- For true intraday use, the RV/IV ratio computed from 5-min data is a better proxy than VIX (which updates only every 15 seconds and represents expected 30-day vol, not intraday vol).

### Gaps
- Exact correlation coefficients between India VIX levels and options buying strategy returns have not been published for the 2023-2026 period.


## SENSEX Options vs. NIFTY Options: Backtesting Challenges

### Takeaway
SENSEX options (traded on BSE's BFO segment) have significantly lower liquidity than NIFTY options (NSE's NFO segment), making historical backtesting of SENSEX less reliable. Lot size and exchange differences create practical challenges.

### Cited Findings

**Key Differences:**

| Feature | NIFTY (NSE/NFO) | SENSEX (BSE/BFO) |
|---|---|---|
| Lot Size (post Nov 2024) | 75 | 20 |
| Lot Size (pre Nov 2024) | 25 | 10 |
| Weekly Expiry Day (post Sep 2025) | Tuesday | Thursday |
| Weekly Expiry Day (pre Sep 2025) | Thursday | Friday |
| Liquidity | Very high; dominant index | Significantly lower |
| Bid-Ask Spread | Tight (1-2 points for ATM) | Wider due to lower liquidity |
— Lot sizes from [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)

**Liquidity Issues:**
- SENSEX options described as "illiquid" with most F&O volume concentrated in NIFTY and BankNifty on NSE — [TradingQnA](https://tradingqna.com/t/why-sensex-options-feel-inefficient-compared-to-nifty/186986)
- SENSEX option pricing sometimes doesn't react proportionally to spot movement — premiums can lag or mismatch due to thin market-making — [TradingQnA](https://tradingqna.com/t/why-sensex-options-feel-inefficient-compared-to-nifty/186986)
- Mispricings in SENSEX options persist longer than in NIFTY because fewer participants and market makers correct them — [TradingQnA](https://tradingqna.com/t/why-sensex-options-feel-inefficient-compared-to-nifty/186986)

**SEBI Lot Size Changes (Nov 2024):**
- NIFTY lot size increased from 25 to 75 (contract value ~₹15-20 lakh from ~₹5-10 lakh) — [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- SENSEX lot size increased from 10 to 20 — [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- This change materially affects position sizing and risk management in backtests spanning Nov 2024

**Settlement:**
- Both are European-style (exercised only at expiry) and cash-settled
- NIFTY settles based on the closing price of the NIFTY 50 index
- SENSEX settles based on the closing price of the S&P BSE SENSEX

### Inferences
- **For backtesting:** NIFTY options should be the primary instrument. SENSEX options can be tested as a secondary/validation instrument but backtested results will overstate actual performance due to wider bid-ask spreads in reality.
- **Slippage modeling:** NIFTY options slippage can be modeled at 1-2 points per trade for ATM options. SENSEX slippage should be modeled at 3-5 points minimum.
- **Data quality:** SENSEX option tick/candle data may have gaps due to illiquidity, particularly for OTM strikes. This creates survivorship bias issues in backtesting.
- **Lot size change impact:** Backtests must handle the Nov 2024 lot size change. Position sizing logic should use dynamic lot sizes based on the trade date.

### Gaps
- Exact bid-ask spread statistics for SENSEX vs. NIFTY options were not found in quantitative form.
- Historical SENSEX option volume data to quantify the liquidity gap was not retrieved.


## FII/DII Flows and Intraday Momentum

### Takeaway
FII (Foreign Institutional Investor) and DII (Domestic Institutional Investor) flows are a significant driver of NIFTY direction, but are reported with a one-day lag, limiting their real-time intraday utility. They serve better as a daily regime indicator.

### Cited Findings

**Flow Dynamics:**
- FII and DII data is published by NSDL/CDSL and exchanges after market close, with a one-day lag — this limits real-time intraday use
- Persistent FII selling with DII buying creates range-bound markets; when both are selling, sharp drawdowns occur; when both are buying, strong rallies happen
- FII flows tend to follow global risk-on/risk-off cycles (correlated with US dollar strength, US bond yields, and emerging market sentiment)

**Impact Patterns:**
- Heavy FII selling (>₹2,000 crore/day sustained) tends to create trending-down intraday regimes with momentum favoring put buying — [TradingView](https://in.tradingview.com/chart/NIFTY/jlq9Qw2D-How-FII-DII-Flows-Impact-Nifty-BankNifty-Daily-Moves)
- DII buying can cushion markets during FII outflows, creating choppy range-bound conditions rather than clean trends
- Net FII/DII data for the previous day can be used as a morning-of regime indicator

**Programmatic Access:**
- FII/DII daily data: Available from NSE India's FII/DII statistics page
- Moneycontrol, Trendlyne, and other portals provide historical FII/DII data
- NSE provides derivative-specific FII/DII data (index futures, index options, stock futures, stock options segments)

### Inferences
- **For backtesting:** Download daily FII/DII net flow data. Create a rolling 5-day and 20-day cumulative flow metric. Use this as a daily regime filter: strong net buying (>₹5,000 cr cumulative 5-day) = bullish bias; strong net selling (< -₹5,000 cr) = bearish bias; mixed = neutral.
- FII/DII is NOT useful as an intraday signal (data arrives too late) but IS useful as a daily bias indicator that informs which direction to trade.
- Combining FII/DII flow direction with India VIX level creates a 2-dimensional regime map that could significantly improve strategy selection.

### Gaps
- Quantitative studies correlating FII/DII flow magnitudes with same-day or next-day NIFTY intraday range/direction were not found in peer-reviewed sources.
- Real-time intraday FII/DII proxy indicators (e.g., FII-heavy stock baskets) have not been systematically documented.


## SEBI Regulatory Changes Affecting Options Trading (2023–2026)

### Takeaway
SEBI's October 2024 circular introduced the most significant structural changes to Indian derivatives trading in a decade. These changes create multiple structural breaks in the backtesting data that must be handled explicitly.

### Cited Findings

**Key Regulatory Changes (Chronological):**

| Date | Change | Impact on Backtesting |
|---|---|---|
| Oct 1, 2024 | SEBI circular issued | Framework announcement |
| Nov 20, 2024 | Weekly expiries limited to one benchmark per exchange | Only NIFTY (NSE) and SENSEX (BSE) retain weekly expiry |
| Nov 20, 2024 | 2% additional ELM on short options on expiry day | Affects option sellers, indirectly reduces selling pressure and may change expiry day dynamics |
| Nov 21, 2024 | Revised lot sizes: NIFTY 25→75, BankNifty 15→30, SENSEX 10→20 | Position sizing must change; affects notional value per trade |
| Feb 10, 2025 | No calendar spread margin benefit on expiry day | Affects hedged positions on expiry day |
| Apr 1, 2025 | Intraday position limit monitoring | 5% client limit and 15% broker limit monitored multiple times/day |
| Sep 2025 | NIFTY weekly expiry moved from Thursday to Tuesday | Fundamental change in weekly rhythm of options market |
— [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing); [IndMoney](https://www.indmoney.com/blog/stocks/nse-weekly-expiry-tuesday-traders-strategy-impact)

**Impact on Options Buying Strategies:**
- Upfront premium collection for buyers: SEBI mandated full premium payment upfront for option buyers, eliminating any leverage — [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- Lot size increase means higher capital per trade: NIFTY 75 lot × ~₹200 premium = ₹15,000 per lot vs. old 25 lot × ~₹200 = ₹5,000
- Reduction in weekly expiry products means higher concentration of volume on NIFTY weekly expiry → potentially tighter spreads but also more competition

### Inferences
- **Critical for backtesting:** The Nov 2024 and Sep 2025 changes are structural breaks. Performance metrics should be reported for three sub-periods: (1) Pre-Nov 2024, (2) Nov 2024–Sep 2025, (3) Post-Sep 2025.
- Lot size changes affect position sizing but not strategy signals. The backtest engine should dynamically adjust lot size based on trade date.
- The concentration of weekly expiry to only NIFTY and SENSEX may have improved liquidity on these products, potentially improving execution quality post-Nov 2024.

### Gaps
- Any additional SEBI circulars from 2023 specifically affecting options trading were not retrieved in this research. A comprehensive search of SEBI circular archives would be needed.


## Practical Implementation Notes for the Backtest Engine

### Data Requirements
1. **NIFTY 50 spot**: 5-minute OHLCV candles, 9:15 AM to 3:30 PM IST, ~75 candles/day
2. **SENSEX spot**: 5-minute OHLCV candles, same timeframe
3. **NIFTY options**: 5-minute OHLCV candles for ATM ±5 strikes, all active expiries
4. **SENSEX options**: Same (but expect data quality issues for OTM strikes)
5. **India VIX**: Daily close (minimum); 15-second data if available for intraday use
6. **FII/DII flows**: Daily net buy/sell data for cash and derivatives segments
7. **Holiday calendar**: Machine-readable list for all years in scope
8. **Event calendar**: Budget day, RBI policy dates, election dates, FOMC dates

### Regime Detection Pipeline (Per 5-Min Bar)
```
1. Compute ATR(14) on 5-min data
2. Compute ATR ratio = ATR(14) / SMA(ATR(14), 50)
3. Compute ADX(14) with +DI/-DI on 5-min data
4. Classify regime:
   - ADX ≥ 25 AND +DI > -DI → Trending Up
   - ADX ≥ 25 AND -DI > +DI → Trending Down
   - ADX < 20 AND ATR ratio < 0.6 → Low Volatility (avoid)
   - ADX < 20 AND ATR ratio < 0.8 → Range-Bound (avoid)
   - ATR ratio > 1.4 → High Volatility (caution)
   - Otherwise → Neutral
5. Apply daily overlay filters:
   - India VIX level (Low/Normal/Elevated/Extreme)
   - FII/DII cumulative flow direction
   - Calendar event flags
```

### Structural Break Dates to Handle
- **Nov 20, 2024**: Weekly expiry change + ELM change
- **Nov 21, 2024**: Lot size change
- **Sep 2025**: Expiry day moved Thursday → Tuesday
- **Any intra-period lot size revisions**: Check NSE circulars for interim changes

### Expected Trading Days in 900-Day Window
- 2023: ~252 - 15 holidays = ~237 trading days
- 2024: ~252 - 14 holidays = ~238 trading days
- 2025: ~252 - 14 holidays = ~238 trading days
- 2026 (partial): ~187 days needed to reach 900 total (covers Jan–Sep 2026 approximately)
- Total: ~900 trading days from Jan 2, 2023 to approximately Sep-Oct 2026
