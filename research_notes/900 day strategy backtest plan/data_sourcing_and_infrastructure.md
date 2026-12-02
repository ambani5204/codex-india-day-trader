# 900-Day NIFTY/SENSEX 5-Minute Intraday Data Sourcing and Backtest Infrastructure

## Upstox API v3 Historical Candle Data Limits

### Takeaway
Upstox v3 provides 5-minute candle data from January 2022 only (~3.5 years as of mid-2025, ~4.5 years as of late 2026), with a 1-month max date range per request. It can cover 900 trading days if you paginate across monthly windows, but only for data from Jan 2022 onward.

### Cited Findings
- 5-minute candles (1-15 min intervals) allow a maximum of 1 month of data per request. Intervals above 15 min allow 1 quarter per request. — [Upstox Historical Candle Data V3 Docs](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data)
- Minute and hour data is available from January 2022 onward. Daily/weekly/monthly data goes back to January 2000. — [Upstox Historical Candle Data V3 Docs](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data)
- Rate limits: 50 requests/second, 500 requests/minute, 2,000 requests/30 minutes. — [Upstox Historical Candle Data V3 Docs](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data)
- The per-request caps were introduced as a restriction (not an extension) after users requesting very large datasets (e.g., 6 years of 1-min data) slowed their platforms. — [Upstox Community: New Update to Historical Market Data APIs](https://community.upstox.com/t/new-update-to-historical-market-data-apis/10477)
- Expired instrument data requires a Plus subscription. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)

### Inferences
- To get 900 days of 5-min data, you need ~42 monthly API requests (900 days / ~21 trading days per month). At 50 req/s this is trivially within rate limits.
- Jan 2022 to Dec 2026 gives approximately 1,200+ trading days, so 900 days is achievable from Upstox alone if the period starts in 2022 or later.
- For data before January 2022, Upstox is not an option for intraday candles.

### Gaps
- No clear documentation on whether Upstox data includes pre-open session candles (9:00-9:15) or only regular session (9:15-15:30).
- Upstox documentation does not specify how corporate actions or stock splits affect index candle data (likely irrelevant for indices but not confirmed).

---

## Other Free or Cheap Sources for NIFTY/SENSEX 5-Min Intraday Data

### Takeaway
Multiple broker APIs offer 5-min intraday data with varying lookback periods. FYERS offers the deepest free lookback (1 year free, 5+ years on Prime), while Zerodha Kite Connect offers 100 days per request for 5-min candles with multi-year availability. DhanHQ offers 5 years but requires a paid subscription. No single free source provides 900 days in one shot; combining sources or using a paid provider like FYERS Prime or TrueData is the most practical path.

### Cited Findings

**Zerodha Kite Connect:**
- Per-request limits: 1 min = 60 days; 3/5/10 min = 100 days; 15/30 min = 200 days; 60 min = 400 days (from a May 2020 staff reply). — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)
- Pricing: Rs 500/month per app for the Connect plan. The Personal plan excludes historical data access. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)
- Kite's continuous facility covers only daily data for expired NFO/MCX futures, not intraday options. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)

**FYERS:**
- Standard (free) plan: intraday data lookback of 1 year. Prime (paid) plan: 5+ years of intraday data. — [FYERS API Plans & Limits](https://fyers.in/api-docs/v3/getting-started/plans-and-limits/)
- Minute data available from 3 July 2017 onward. Per-request limit for minute data: 100 days. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)
- Standard rate limits: 5 req/s, 50 req/min, 5,000 req/day. Prime: 10 req/s, 500 req/min, 500,000 req/day. — [FYERS API Plans & Limits](https://fyers.in/api-docs/v3/getting-started/plans-and-limits/)
- Exceeding per-minute rate limit >3 times in a day blocks the user for the rest of the day. — [FYERS API Plans & Limits](https://fyers.in/api-docs/v3/getting-started/plans-and-limits/)

**DhanHQ:**
- Intraday data for the last 5 years for active instruments. Per-request limit: 90 days. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)
- Requires Data API subscription at Rs 499 plus taxes, renewed every 30 days. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)
- For expired options, lookback up to 5 years, up to 30 days per call. Strikes are relative to spot (dynamic). — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)

**Angel One SmartAPI:**
- Returns a max of 500 candles per request. — [Angel One SmartAPI Forum](https://smartapi.angelone.in/smartapi/forum/post/10902)
- Forum posts suggest data may not be available before April 2021 for some instruments. — [Angel One SmartAPI Forum](https://smartapi.angelone.in/smartapi/forum/post/13327)
- Free to use with an Angel One demat account.

**ICICI Direct Breeze:**
- Claims 3 years of second-level LTP data (product page) vs 10 years including 1-sec OHLCV (Python package) -- conflicting lookback claims. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)
- 1,000 candles per request. Free with ICICI Direct account. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)

**5paisa:**
- Offers historical data APIs. — [5paisa Developer APIs](https://invest.5paisa.com/DeveloperAPI/HistoricalData)

**NSE/BSE Bhav Copies:**
- Daily end-of-day data only; no intraday candles. Free download, personal/educational use with acknowledgement. — [OneTradeJournal: Historical Data API India](https://onetradejournal.com/trading-apis/historical-data-api-india)

**TrueData / Global Datafeeds:**
- Commercial data vendor offering real-time and historical data. Pricing page exists but specific intraday lookback not confirmed from search results. — [TrueData Pricing](https://www.truedata.in/workspace/pricing)

### Inferences
- **Best free option for 900 days**: FYERS Standard gives 1 year free; to reach 900 days you would need FYERS Prime (paid) which offers 5+ years from July 2017. At ~Rs 1,000-2,000/month this is likely the cheapest deep-lookback option.
- **Best budget combination**: Use Upstox (free, Jan 2022+) for the most recent ~3-4 years, supplemented by FYERS Prime for data back to July 2017 if needed.
- **Zerodha Kite** requires paginating in 100-day chunks for 5-min data, requiring ~9 requests for 900 days. The Rs 500/month subscription adds up but data quality is well-regarded.
- **DhanHQ** at Rs 499/month offers 5 years, making it another viable paid option.
- **Yahoo Finance / Google Finance** do not reliably offer 5-min intraday data for Indian indices beyond a few days. These are not viable for 900-day lookback.

### Gaps
- Angel One SmartAPI exact lookback period for 5-min candles could not be confirmed (forum requires login).
- TrueData/Global Datafeeds specific intraday lookback and pricing tiers could not be confirmed from public pages.
- No free source confirmed for 5-min SENSEX (BSE index) data specifically; most APIs focus on NSE instruments. BSE data availability needs separate verification.

---

## Data Quality Issues to Watch For

### Takeaway
Indian market intraday data has several unique quality challenges: pre-open/auction session candles, NSE-specific holiday calendar, circuit breaker days, F&O expiry effects, and inconsistent timestamps across providers. Corporate action adjustments are less relevant for index-level data but critical for stock-level backtests.

### Cited Findings
- NSE/BSE historical data is often fragmented, with gaps, inconsistent timestamps, and adjusted/unadjusted price mismatches. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- Corporate actions (splits, bonus issues, dividends) must be handled through price adjustment or results are corrupted. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- Circuit breaker days, when a stock is frozen at its upper or lower limit, need special treatment. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- The holiday calendar is not static and should be updated rather than hardcoded. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- F&O expiry effects matter for index derivatives strategies. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)

### Inferences
- **Pre-open session (9:00-9:15)**: Some APIs include pre-open candles, others don't. For consistency, filter to regular session (9:15-15:30) only, which yields ~75 five-minute candles per day.
- **Post-close session**: NSE has a closing session (15:30-15:40) for price discovery. Decide whether to include this.
- **Auction candles**: Special pre-open auction prices can produce misleading OHLC values if included.
- **Muhurat trading**: One evening session per year during Diwali needs special handling.
- **Weekend/holiday gaps**: Saturday/Sunday and NSE holidays produce gaps that shouldn't be treated as missing data.
- **Index rebalancing**: NIFTY 50 constituents change semi-annually; the index value itself is adjusted by NSE, so index-level OHLCV doesn't need survivorship bias correction (but options strategies on constituents do).

### Gaps
- No source confirmed whether Upstox/FYERS/Kite include or exclude pre-open session in 5-min candle data.
- Handling of circuit-halted trading sessions for index derivatives (not the index itself) is not documented by any API.

---

## Backtest Cache Structure for Reproducibility

### Takeaway
Use a date-partitioned Parquet file structure with metadata versioning. Each data download should be checksummed and timestamped to ensure reproducibility. Deduplication should happen at the (timestamp, instrument) level.

### Cited Findings
- CrackTrader documentation recommends caching strategies that separate raw data retrieval from processing, with versioned cache keys. — [CrackTrader Caching Guide](https://cracktrader.github.io/docs/performance/caching_guide)
- RustyBT organizes backtest outputs by strategy name, parameter set, and date range, with separate directories for trades, equity curves, and configuration snapshots. — [RustyBT Backtest Output Organization](https://rustybt.readthedocs.io/en/latest/guides/backtest-output-organization/)

### Inferences
- **Recommended file format**: Apache Parquet (columnar, compressed, fast reads, schema-enforced). For simpler setups, gzipped CSV with a header row works but is slower.
- **Directory structure**:
  ```
  data/
    raw/                          # Immutable downloaded data
      nifty50/
        5min/
          2022-01.parquet         # Monthly partitions
          2022-02.parquet
          ...
      sensex/
        5min/
          2022-01.parquet
    processed/                    # Cleaned, deduplicated, session-filtered
      nifty50/
        5min/
          v1/                     # Version tag
            2022-01.parquet
    metadata/
      download_log.json           # When each file was fetched, source, checksum
      schema_version.json         # Data schema version
  ```
- **Deduplication**: Use (timestamp, instrument_key) as the unique key. Some APIs return overlapping data at month boundaries.
- **Versioning**: Tag processed data with a version number. When you change cleaning logic (e.g., start filtering pre-open candles), increment the version and reprocess from raw.
- **Checksums**: Store SHA-256 of each raw file at download time. Before a backtest run, verify checksums match to detect accidental edits.

### Gaps
- No well-established open-source standard for Indian market backtest data caching was found. The recommendations above are synthesized from general quant best practices.

---

## Walk-Forward Backtest Engine Structure

### Takeaway
A walk-forward engine splits data into sequential train/test folds, trains on past data only, tests on the next unseen period, and rolls forward. For 900 days of 5-min data, use 6-12 month training windows with 1-3 month test windows, advancing by the test window size. Always include a purge gap between train and test to prevent label leakage.

### Cited Findings
- Walk-forward backtesting uses folds where "each fold uses only past data for training. No future data leaks." Training windows can be fixed (sliding) or expanding (anchored). — [DEV Community: Walk-Forward OOS Backtesting for Nifty](https://dev.to/shaktitiwari/walk-forward-out-of-sample-backtesting-for-nifty-no-lookahead-bias-python-guide-3ji7)
- A regular NSE session of 9:15 to 15:30 has about 75 five-minute bars per day, not 120 as some implementations incorrectly assume. — [DEV Community: Walk-Forward OOS Backtesting for Nifty](https://dev.to/shaktitiwari/walk-forward-out-of-sample-backtesting-for-nifty-no-lookahead-bias-python-guide-3ji7)
- The last training row's label can use the first test bar's price, creating a small look-ahead leak at the boundary. A purge gap of at least one bar between train and test fixes this. — [DEV Community: Walk-Forward OOS Backtesting for Nifty](https://dev.to/shaktitiwari/walk-forward-out-of-sample-backtesting-for-nifty-no-lookahead-bias-python-guide-3ji7)
- Best practices suggest at least 2-3 years of data, roughly 70/30 train/test split, with quarterly re-runs. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)

### Inferences
- **Anchored (expanding) window**: Training starts from a fixed date and grows. Better for strategies that benefit from more data. Risk: older data may not be representative.
- **Sliding (fixed-length) window**: Training window is a fixed size that slides forward. Better for regime-adaptive strategies. Risk: loses older patterns.
- **Purge and embargo**: Following Lopez de Prado's methodology, include a purge gap equal to the label horizon between train and test, and an embargo period after the test set before retraining.
- **For 900 days**: With 75 bars/day, that's 67,500 five-minute bars total. A reasonable configuration:
  - Training: 450 days (33,750 bars)
  - Purge gap: 5 days (375 bars)
  - Test: 90 days (6,750 bars)
  - Step: 90 days forward
  - This yields ~5 non-overlapping folds

### Gaps
- No Indian-market-specific walk-forward framework was found as an open-source project. General frameworks (Zipline, Backtrader, VectorBT) support walk-forward but need manual configuration for NSE session times and holidays.

---

## Survivorship Bias and Lookahead Bias in Indian Market Backtesting

### Takeaway
For index-level (NIFTY/SENSEX) backtesting, survivorship bias is minimal since the index value itself accounts for constituent changes. However, options strategies that trade individual constituents or use constituent-level signals must track historical index membership. Lookahead bias is the more critical risk and requires strict temporal separation in data processing.

### Cited Findings
- Testing only on stocks currently in the Nifty 50 leaves out companies that were dropped for poor performance, inflating results (survivorship bias). — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- Look-ahead bias: spotting a pattern on a chart and backtesting it by eye lets future prices shape judgment. A proper engine enforces chronological order and applies rules mechanically. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- Overfitting: a strategy refined on the same historical data may be tuned to past noise rather than a real signal. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- Ignoring slippage and costs can make a strategy look profitable. Conservative slippage of at least 0.05-0.1% per trade for large caps is recommended, plus brokerage, STT, exchange fees, and GST. — [DEV Community: Backtesting on NSE Data](https://dev.to/trademineai/backtesting-trading-strategies-on-nse-data-what-retail-traders-actually-need-to-know-2n8k)
- Scaling or normalization should be fit on training data only to prevent leakage. — [DEV Community: Walk-Forward OOS Backtesting for Nifty](https://dev.to/shaktitiwari/walk-forward-out-of-sample-backtesting-for-nifty-no-lookahead-bias-python-guide-3ji7)

### Inferences
- **For pure NIFTY 50 / SENSEX index options strategies**: The index itself is free of survivorship bias (NSE/BSE rebalances it). Your backtest on index OHLCV candles doesn't need constituent-level adjustment.
- **Lookahead bias prevention checklist**:
  1. All indicators computed on data available at the time of signal generation only
  2. No future data in feature engineering (use `.shift()` correctly)
  3. Purge gap between train and test sets
  4. Parameter optimization done only on training data
  5. Order fills use next-bar open, not current-bar close
  6. Transaction costs applied at time of fill
- **Indian-specific costs to model**:
  - Brokerage (flat Rs 20/order for discount brokers)
  - STT: 0.05% on sell side for intraday equity; 0.0125% on options sell side
  - Exchange transaction charges: ~0.00325% (NSE)
  - GST: 18% on brokerage + transaction charges
  - SEBI turnover fee: 0.0001%
  - Stamp duty: varies by state, ~0.003% on buy side
  - Slippage: 0.05-0.1% for liquid instruments like NIFTY options

### Gaps
- Historical NIFTY 50 constituent lists by date are available from NSE but require scraping; no clean API for this was found.
- No source provided specific slippage estimates for NIFTY index options (ATM vs OTM) based on empirical data.

---

## Realistic Maximum Lookback Period by Data Source

### Takeaway
The deepest free intraday lookback is FYERS Standard at 1 year. For 900 days (3.5 years), paid options include FYERS Prime (5+ years from July 2017), DhanHQ (5 years), Upstox (free, from Jan 2022 = ~4.5 years as of late 2026), and Zerodha Kite Connect (multi-year, Rs 500/month).

### Cited Findings

| Source | 5-Min Lookback | Per-Request Limit | Cost | Notes |
|--------|---------------|-------------------|------|-------|
| **Upstox v3** | From Jan 2022 (~4.5 yr as of Dec 2026) | 1 month | Free (Plus for expired instruments) | [Upstox Docs](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data) |
| **FYERS Standard** | 1 year | 100 days | Free | [FYERS Plans](https://fyers.in/api-docs/v3/getting-started/plans-and-limits/) |
| **FYERS Prime** | 5+ years (from Jul 2017) | 100 days | Paid subscription | [FYERS Plans](https://fyers.in/api-docs/v3/getting-started/plans-and-limits/) |
| **Zerodha Kite** | Multi-year (exact unconfirmed) | 100 days | Rs 500/month | [OneTradeJournal](https://onetradejournal.com/trading-apis/historical-data-api-india) |
| **DhanHQ** | 5 years | 90 days | Rs 499/month | [OneTradeJournal](https://onetradejournal.com/trading-apis/historical-data-api-india) |
| **Angel One SmartAPI** | Likely from Apr 2021 | 500 candles | Free (with account) | [Angel One Forum](https://smartapi.angelone.in/smartapi/forum/post/13327) |
| **ICICI Breeze** | 3-10 years (conflicting) | 1,000 candles | Free (with account) | [OneTradeJournal](https://onetradejournal.com/trading-apis/historical-data-api-india) |
| **NSE Bhavcopy** | N/A (daily EOD only) | N/A | Free | [OneTradeJournal](https://onetradejournal.com/trading-apis/historical-data-api-india) |

### Inferences
- **Recommended approach for 900 days of NIFTY 5-min data on a budget**:
  1. **Primary**: Upstox v3 (free, Jan 2022 onward). As of Dec 2026, this provides ~1,200 trading days -- sufficient for 900 days.
  2. **Validation/cross-check**: FYERS Standard (free, last 1 year) to validate recent data matches.
  3. **Deep history if needed**: FYERS Prime or DhanHQ for data before Jan 2022.
- **For SENSEX**: Fewer APIs explicitly confirm BSE index support. Upstox and FYERS support BSE instruments, but SENSEX 5-min candle availability should be verified per-API.
- **Data collection strategy**: Build a downloader that paginates across monthly windows (Upstox) or 90-100 day windows (FYERS/Dhan/Kite), respects rate limits with exponential backoff, and saves raw responses as immutable Parquet files.

### Gaps
- SENSEX (BSE index) specific 5-min data availability is not explicitly confirmed by most API documentation pages. It likely works via BSE instrument keys but needs testing.
- Yahoo Finance and Google Finance were not evaluated in detail as they are known to not reliably serve Indian intraday data beyond a few days.
- TrueData pricing and exact intraday lookback could not be confirmed from public pages.
