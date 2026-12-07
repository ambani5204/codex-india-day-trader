"""Option-P&L backtest over REAL historical index candles — ALL 9 strategies.

Fetches real Upstox 5-min index candles (via historical_backtest.load_historical_index),
runs EVERY strategy detector (S1–S9) per session, and models ATM option P&L with
Black-Scholes greeks along the real index path, through the paper execution
engine (SL/TP in premium points, decay, real round-trip fees, EOD).

PREMIUM MODEL (regime-aware Black-Scholes):
  - ATM strike = round(spot / step) * step
  - IV mapped from realized volatility regime (proxy for India VIX):
      RV < 10%  → IV 12%  (low vol)
      RV 10-15% → IV 15%  (normal)
      RV 15-22% → IV 22%  (elevated)
      RV > 22%  → IV 28%  (high vol)
  - DTE = calendar days to next weekly expiry + intraday fraction
  - Theta decays continuously: T recalculated at each 5-min bar
  - Slippage: 1.0 point per side (2.0 round trip)
  - Fees: ~1.5 premium points per round trip (~Rs 73/lot NIFTY)
  - Total friction: ~3.5 premium points per trade

HONEST SCOPE: index path is REAL; option premiums are MODELLED. P&L is a
MODEL ESTIMATE — approximate, sensitive to IV, NOT broker-verified.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from pathlib import Path
from typing import Dict, List, Sequence, Optional

from ..historical_backtest import load_historical_index
from ..options_pricing import price
from ..upstox import UpstoxReader
from .backtest import metrics_from_closes, run_session
from .common import LONG, OPEN, SHORT, SignalEvent
from .paper_exec import OptionQuote, RiskParams

# ── Constants ──────────────────────────────────────────────────────────
R = 0.065  # annual risk-free rate (India 10Y ~6.5%)
STEP = {"NIFTY": 50, "SENSEX": 100}
EXCH = {"NIFTY": "NFO", "SENSEX": "BFO"}

# Risk params per strategy from ROSTER (suite_live_sidecar.py)
RISK = {
    "S1_orb":                  RiskParams(30, 70, 4, 65, "NFO"),
    "S2_supertrend_sma":       RiskParams(30, 50, 5, 65, "NFO"),
    "S3_utbot_macd":           RiskParams(30, 50, 4, 65, "NFO"),
    "S4_buffer_breakout":      RiskParams(30, 60, 4, 65, "NFO"),
    "S5_sma_rsi":              RiskParams(30, 50, 4, 65, "NFO"),
    "S6_equity_rsima_scanner": RiskParams(30, 50, 1, 65, "NFO"),
    "S7_reversal_v1":          RiskParams(30, 60, 3, 65, "NFO"),
    "S8_ema9_ema15_v2":        RiskParams(30, 60, 4, 65, "NFO"),
    "S9_three_candle_v2":      RiskParams(30, 60, 2, 65, "NFO"),
}

# SENSEX risk overrides
RISK_SENSEX = {
    "S1_orb":                  RiskParams(30, 70, 4, 20, "BFO"),
    "S2_supertrend_sma":       RiskParams(30, 50, 5, 20, "BFO"),
    "S3_utbot_macd":           RiskParams(30, 50, 4, 20, "BFO"),
    "S4_buffer_breakout":      RiskParams(30, 60, 4, 20, "BFO"),
    "S5_sma_rsi":              RiskParams(30, 50, 4, 20, "BFO"),
    "S6_equity_rsima_scanner": RiskParams(30, 50, 1, 20, "BFO"),
    "S7_reversal_v1":          RiskParams(30, 60, 3, 20, "BFO"),
    "S8_ema9_ema15_v2":        RiskParams(30, 60, 4, 20, "BFO"),
    "S9_three_candle_v2":      RiskParams(30, 60, 2, 20, "BFO"),
}


# ── Regime-aware IV estimation ─────────────────────────────────────────
def _realized_vol(closes: List[float], window: int = 20) -> float:
    """Annualized realized volatility from recent log returns (20-bar default).
    Returns annualized percentage (e.g. 0.15 for 15%).
    Uses 75 bars/day * 252 days for annualization of 5-min data."""
    if len(closes) < window + 1:
        return 0.15  # fallback to normal IV
    returns = []
    for i in range(len(closes) - window, len(closes)):
        if closes[i - 1] > 0:
            returns.append(math.log(closes[i] / closes[i - 1]))
    if not returns:
        return 0.15
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / len(returns)
    # 75 bars per day, 252 trading days per year
    annualized = math.sqrt(var * 75 * 252)
    return annualized


def _regime_iv(realized_vol: float) -> float:
    """Map realized volatility to regime-aware IV assumption.
    Based on India VIX historical distribution (avg 14.47, range 8.72-28.91)."""
    if realized_vol < 0.10:
        return 0.12   # low vol regime
    elif realized_vol < 0.15:
        return 0.15   # normal regime
    elif realized_vol < 0.22:
        return 0.22   # elevated regime
    else:
        return 0.28   # high vol regime


# ── DTE calculation ────────────────────────────────────────────────────
def _next_expiry(d: dt.date) -> dt.date:
    """Find next weekly expiry date.
    Pre-Sep 2025: Thursday expiry.
    Post-Sep 2025: Tuesday expiry (SEBI change).
    """
    # SEBI moved NIFTY weekly expiry from Thursday to Tuesday in Sep 2025
    expiry_shift_date = dt.date(2025, 9, 1)
    if d < expiry_shift_date:
        # Thursday expiry
        target_weekday = 3  # Thursday
    else:
        # Tuesday expiry
        target_weekday = 1  # Tuesday

    days_ahead = target_weekday - d.weekday()
    if days_ahead < 0:
        days_ahead += 7
    if days_ahead == 0:
        # Today is expiry day — use today
        return d
    return d + dt.timedelta(days=days_ahead)


def _dte_fraction(now: dt.datetime, expiry: dt.date) -> float:
    """Calendar DTE with intraday fraction for continuous theta decay.
    Returns time-to-expiry in years for B-S.
    Market hours: 09:15 to 15:30 IST."""
    cal_days = (expiry - now.date()).days
    # Intraday fraction: how much of today remains
    market_start = dt.time(9, 15)
    market_end = dt.time(15, 30)
    t = now.time()
    total_minutes = 375.0  # 09:15 to 15:30
    if t <= market_start:
        intraday = 1.0
    elif t >= market_end:
        intraday = 0.0
    else:
        elapsed = (t.hour * 60 + t.minute) - (9 * 60 + 15)
        intraday = max(0.0, 1.0 - elapsed / total_minutes)

    T = (cal_days + intraday) / 365.0
    return max(T, 1e-6)  # never zero


# ── Lot size handling (SEBI Nov 2024 change) ───────────────────────────
def _lot_size(market: str, trade_date: dt.date) -> int:
    """Dynamic lot size based on SEBI Nov 2024 change.
    NIFTY: 25 → 75 (we use 65 as standard for the larger period)
    SENSEX: 10 → 20
    """
    sebi_lot_change = dt.date(2024, 11, 20)
    if market == "NIFTY":
        return 75 if trade_date >= sebi_lot_change else 25
    else:  # SENSEX
        return 20 if trade_date >= sebi_lot_change else 10


# ── Upgraded BSProvider ────────────────────────────────────────────────
class BSProvider:
    """Models ATM option premiums via Black-Scholes with regime-aware IV
    and continuous intraday theta decay along the real index path."""

    SLIPPAGE_PER_SIDE = 1.0  # premium points

    def __init__(self, market: str, iv_override: Optional[float] = None,
                 spread_pct: float = 0.5, all_closes: Optional[List[float]] = None):
        self.market = market
        self.iv_override = iv_override  # None = use regime-aware
        self.spread = spread_pct / 100.0
        self.step = STEP[market]
        self.ex = EXCH[market]
        self.spot = None
        self.now = None
        self.opened = {}
        # For regime-aware IV: running list of recent closes
        self._closes = list(all_closes) if all_closes else []
        self._current_iv = iv_override or 0.15

    def set(self, spot: float, now: dt.datetime):
        self.spot = spot
        self.now = now
        self._closes.append(spot)
        if self.iv_override is None:
            rv = _realized_vol(self._closes, window=20)
            self._current_iv = _regime_iv(rv)

    def atm(self, underlying, side, signal_price, now):
        call = side == LONG
        strike = round(signal_price / self.step) * self.step
        expiry = _next_expiry(now.date())
        T = _dte_fraction(now, expiry)
        prem = price(signal_price, strike, T, R, self._current_iv, call)
        if prem < 1.0:
            return None
        sym = f"{underlying}-{strike}-{'CE' if call else 'PE'}-{now.date().isoformat()}"
        self.opened[sym] = (strike, call, now, expiry)
        # Slippage: buy at ask (premium + slippage)
        return OptionQuote(
            sym,
            bid=prem - self.SLIPPAGE_PER_SIDE,
            ask=prem + self.SLIPPAGE_PER_SIDE,
            exchange=self.ex,
            delta=0.5,
        )

    def quote(self, sym, now):
        strike, call, opened, expiry = self.opened[sym]
        T = _dte_fraction(now, expiry)
        prem = max(price(self.spot, strike, T, R, self._current_iv, call), 0.05)
        return OptionQuote(
            sym,
            bid=prem - self.SLIPPAGE_PER_SIDE,
            ask=prem + self.SLIPPAGE_PER_SIDE,
            exchange=self.ex,
        )


# ── Strategy detector wrappers ─────────────────────────────────────────
def _s1_orb(bars, market):
    from . import orb as _orb
    return _orb.signals(bars)


def _s2_supertrend_sma(bars, market):
    from . import supertrend_sma
    return supertrend_sma.signals(bars)


def _s3_utbot_macd(bars, market):
    from . import utbot_macd
    return utbot_macd.signals(bars)


def _s4_buffer_breakout(bars, market):
    from . import buffer_breakout
    return buffer_breakout.signals(bars)


def _s5_sma_rsi(bars, market):
    from . import sma_rsi
    return sma_rsi.signals(bars)


def _s6_rsima_scanner(bars, market):
    from . import rsima_scanner
    return rsima_scanner.signals(bars)


def _s7_reversal(bars, market):
    from . import reversal_v1
    return reversal_v1.signals(bars)


def _s8_ema9_ema15(bars, market):
    from . import ema9_ema15
    return ema9_ema15.signals(bars)


def _s9_three_candle(bars, market):
    from . import three_candle
    # Three-candle needs prior day bars; in backtest we pass them via module state
    return three_candle.signals(bars, market=market)


# All 9 strategies
DETECTORS = {
    "S1_orb":                  _s1_orb,
    "S2_supertrend_sma":       _s2_supertrend_sma,
    "S3_utbot_macd":           _s3_utbot_macd,
    "S4_buffer_breakout":      _s4_buffer_breakout,
    "S5_sma_rsi":              _s5_sma_rsi,
    "S6_equity_rsima_scanner": _s6_rsima_scanner,
    "S7_reversal_v1":          _s7_reversal,
    "S8_ema9_ema15_v2":        _s8_ema9_ema15,
    "S9_three_candle_v2":      _s9_three_candle,
}


# ── Extended metrics ───────────────────────────────────────────────────
def _extended_metrics(closed_trades: List[dict], lot_size: int) -> dict:
    """Compute comprehensive metrics including profit %, Sharpe, Sortino,
    max drawdown, profit factor, and per-trade R-multiple."""
    base = metrics_from_closes(closed_trades)
    if not closed_trades:
        base.update({
            "total_pnl_rs": 0.0,
            "profit_pct": None,
            "sharpe_ratio": None,
            "sortino_ratio": None,
            "calmar_ratio": None,
            "avg_win_rs": None,
            "avg_loss_rs": None,
            "max_win_rs": None,
            "max_loss_rs": None,
            "expectancy_per_trade_rs": None,
            "avg_hold_bars": None,
            "total_fees_rs": 0.0,
            "total_slippage_rs": 0.0,
        })
        return base

    nets = [t["net_pnl"] for t in closed_trades]
    wins_rs = [n for n in nets if n > 0]
    losses_rs = [n for n in nets if n < 0]
    total_pnl_rs = sum(nets)
    total_fees_rs = sum(t.get("fees", 0) for t in closed_trades)

    # Capital invested per trade = entry premium * lot_size
    capital_per_trade = []
    for t in closed_trades:
        entry_prem = t.get("entry_premium", 0)
        if entry_prem > 0:
            capital_per_trade.append(entry_prem * t["qty"])

    avg_capital = sum(capital_per_trade) / len(capital_per_trade) if capital_per_trade else 1.0

    # Profit % = total P&L / (avg capital per trade * number of trades)
    total_capital_deployed = avg_capital * len(closed_trades)
    profit_pct = (total_pnl_rs / total_capital_deployed * 100) if total_capital_deployed > 0 else None

    # Daily returns for Sharpe/Sortino
    daily_pnl: Dict[str, float] = {}
    for t in closed_trades:
        day_key = str(t.get("ts", t.get("close_time", t.get("open_time", ""))))[:10]
        daily_pnl[day_key] = daily_pnl.get(day_key, 0) + t["net_pnl"]

    daily_returns = list(daily_pnl.values())
    n_days = len(daily_returns)

    sharpe = sortino = calmar = None
    if n_days >= 5:
        mean_r = sum(daily_returns) / n_days
        var_r = sum((r - mean_r) ** 2 for r in daily_returns) / n_days
        std_r = math.sqrt(var_r) if var_r > 0 else 1e-9
        sharpe = round((mean_r / std_r) * math.sqrt(252), 2) if std_r > 0 else None

        # Sortino: only downside deviation
        downside = [r for r in daily_returns if r < 0]
        if downside:
            down_var = sum(r ** 2 for r in downside) / n_days
            down_std = math.sqrt(down_var) if down_var > 0 else 1e-9
            sortino = round((mean_r / down_std) * math.sqrt(252), 2)

    # Max drawdown in Rs
    equity = 0.0
    peak = 0.0
    max_dd_rs = 0.0
    for n in nets:
        equity += n
        peak = max(peak, equity)
        max_dd_rs = max(max_dd_rs, peak - equity)

    if max_dd_rs > 0 and n_days >= 5:
        annual_return = total_pnl_rs * (252 / n_days) if n_days > 0 else 0
        calmar = round(annual_return / max_dd_rs, 2) if max_dd_rs > 0 else None

    base.update({
        "total_pnl_rs": round(total_pnl_rs, 2),
        "profit_pct": round(profit_pct, 2) if profit_pct is not None else None,
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "calmar_ratio": calmar,
        "max_drawdown_rs": round(max_dd_rs, 2),
        "avg_win_rs": round(sum(wins_rs) / len(wins_rs), 2) if wins_rs else None,
        "avg_loss_rs": round(sum(losses_rs) / len(losses_rs), 2) if losses_rs else None,
        "max_win_rs": round(max(wins_rs), 2) if wins_rs else None,
        "max_loss_rs": round(min(losses_rs), 2) if losses_rs else None,
        "expectancy_per_trade_rs": round(total_pnl_rs / len(closed_trades), 2),
        "total_fees_rs": round(total_fees_rs, 2),
        "last_session_lot_size": lot_size,
        "avg_capital_per_trade_rs": round(avg_capital, 2),
        "trading_days": n_days,
    })
    return base


def causal_warmups(by_day):
    history = []
    result = {}
    for day in sorted(by_day):
        result[day] = tuple(history[-20:])
        history.extend(b.close for b in sorted(by_day[day], key=lambda b: b.time))
    return result


# ── Main backtest runner ───────────────────────────────────────────────
def run(market: str, days: int, iv: Optional[float] = None,
        strategies: Optional[List[str]] = None) -> dict:
    """Run the full option-premium backtest for the given market.

    Args:
        market: NIFTY or SENSEX
        days: lookback calendar days (e.g. 1300 for ~900 trading days)
        iv: override IV (None = regime-aware from realized vol)
        strategies: list of strategy names to run (None = all 9)
    """
    reader = UpstoxReader()
    end = dt.date.today() - dt.timedelta(days=1)  # yesterday (complete data)
    start = end - dt.timedelta(days=days)
    bars = load_historical_index(reader, market, start, end, "trader/backtest_cache")

    # Group bars by trading day
    by_day: Dict[dt.date, list] = {}
    for b in bars:
        by_day.setdefault(b.time.date(), []).append(b)
    sessions = sorted(by_day.keys())

    if not sessions:
        raise RuntimeError("No historical index sessions; research unavailable")
    # Causal history: each session receives only closes from strictly earlier dates.
    warmups = causal_warmups(by_day)

    # Select detectors
    det_names = strategies or list(DETECTORS.keys())
    risk_map = RISK if market == "NIFTY" else RISK_SENSEX

    results = {}
    for name in det_names:
        detect = DETECTORS.get(name)
        if detect is None:
            print(f"  SKIP unknown strategy: {name}")
            continue
        risk = risk_map.get(name, RISK.get(name))
        if risk is None:
            print(f"  SKIP no risk params for: {name}")
            continue

        all_closed = []
        prev_day_bars = []  # for S9 three-candle

        for d_idx, d in enumerate(sessions):
            sbars = sorted(by_day[d], key=lambda x: x.time)
            if len(sbars) < 22:
                prev_day_bars = sbars
                continue

            # Set prior-day bars for S9
            if name == "S9_three_candle_v2":
                from . import three_candle
                three_candle.set_prior_bars(market, prev_day_bars)

            try:
                evs = detect(sbars, market)
            except Exception as e:
                raise RuntimeError(f"Detector failed: {name} {market} {d}") from e
            if not evs:
                prev_day_bars = sbars
                continue

            # Build BSProvider with closes up to this session for IV regime
            prov = BSProvider(market, iv_override=iv, all_closes=warmups[d])

            # Tag signals with strategy name
            evs = [SignalEvent(e.bar_time, e.action, e.side, e.price, e.reason, name) for e in evs]

            # Dynamic lot size
            lot = _lot_size(market, d)
            session_risk = RiskParams(risk.sl_points, risk.tp_points, risk.max_trades,
                                      lot, risk.exchange)

            closed = run_session(evs, sbars, prov, market, session_risk)
            all_closed.extend(closed)
            prev_day_bars = sbars

        # Compute extended metrics
        # Use the most common lot size for Rs calculations
        lot = _lot_size(market, sessions[-1]) if sessions else 65
        results[name] = _extended_metrics(all_closed, lot)
        t = results[name]["trades"]
        pnl = results[name]["total_pnl_rs"]
        wr = results[name]["win_rate_pct"]
        pf = results[name]["profit_factor"]
        pp = results[name]["profit_pct"]
        print(f"  {name}: {t} trades, P&L ₹{pnl:,.0f}, "
              f"Win {wr}%, PF {pf}, Profit% {pp}%")

    return {
        "market": market,
        "research_class": "PROXY RESEARCH",
        "qualified": False,
        "deployment_eligible": False,
        "qualification_reason": "Modelled option premiums, not historical tradable contract quotes",
        "lookback_days": days,
        "trading_sessions": len(sessions),
        "date_range": f"{sessions[0]} to {sessions[-1]}" if sessions else "N/A",
        "iv_mode": f"fixed_{iv}" if iv else "regime_aware",
        "premium_model": "Black-Scholes ATM with regime-aware IV, continuous theta decay",
        "slippage_per_side": BSProvider.SLIPPAGE_PER_SIDE,
        "total_friction_pts": 3.5,
        "model_note": (
            "REAL Upstox 5-min index candles; MODELLED Black-Scholes option premiums "
            "with regime-aware IV (realized vol → India VIX proxy). P&L is an "
            "approximate model estimate, sensitive to IV assumption, NOT broker-verified. "
            "PROXY RESEARCH only; cannot qualify any strategy for deployment."
        ),
        "strategies": results,
    }


# ── Summary printer ───────────────────────────────────────────────────
def print_summary(result: dict):
    """Pretty-print the backtest results."""
    print(f"\n{'='*80}")
    print(f"ALGOBANI PROXY RESEARCH — {result['market']}")
    print(f"{'='*80}")
    print(f"Period:  {result['date_range']}")
    print(f"Sessions: {result['trading_sessions']}")
    print(f"IV Mode: {result['iv_mode']}")
    print(f"Premium: {result['premium_model']}")
    print(f"Friction: {result['total_friction_pts']} pts/trade")
    print(f"\n{'─'*80}")
    print(f"{'Strategy':<25} {'Trades':>7} {'Win%':>7} {'PF':>7} "
          f"{'P&L (₹)':>12} {'Profit%':>9} {'Sharpe':>8} {'Sortino':>8} "
          f"{'MaxDD (₹)':>12}")
    print(f"{'─'*80}")

    total_pnl = 0
    total_trades = 0
    for name, m in result["strategies"].items():
        t = m["trades"]
        wr = m["win_rate_pct"] or 0
        pf = m["profit_factor"] or 0
        pnl = m["total_pnl_rs"]
        pp = m["profit_pct"] or 0
        sh = m["sharpe_ratio"] or 0
        so = m["sortino_ratio"] or 0
        dd = m.get("max_drawdown_rs", 0)
        total_pnl += pnl
        total_trades += t
        print(f"{name:<25} {t:>7} {wr:>6.1f}% {pf:>6.2f} "
              f"{'₹':>1}{pnl:>11,.0f} {pp:>8.2f}% {sh:>7.2f} {so:>7.2f} "
              f"{'₹':>1}{dd:>11,.0f}")

    print(f"{'─'*80}")
    print(f"{'TOTAL':<25} {total_trades:>7} {'':>7} {'':>7} "
          f"{'₹':>1}{total_pnl:>11,.0f}")
    print(f"{'='*80}")
    print(f"\n{result['model_note']}\n")


# ── CLI ────────────────────────────────────────────────────────────────
def main(argv=None):
    p = argparse.ArgumentParser(
        description="Algobani 900-day option backtest (all 9 strategies)")
    p.add_argument("--market", choices=["NIFTY", "SENSEX"], required=True)
    p.add_argument("--days", type=int, default=1300,
                   help="Lookback calendar days (1300 ≈ 900 trading days)")
    p.add_argument("--iv", type=float, default=None,
                   help="Override IV (omit for regime-aware)")
    p.add_argument("--strategies", nargs="*", default=None,
                   help="Strategy names to run (omit for all 9)")
    p.add_argument("--out", required=True,
                   help="Output JSON path")
    a = p.parse_args(argv)

    print(f"\nAlgobani Option Backtest: {a.market}, {a.days} days, "
          f"IV={'regime-aware' if a.iv is None else a.iv}")
    print(f"Running strategies: {a.strategies or 'ALL 9'}\n")

    out = run(a.market, a.days, a.iv, a.strategies)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=2, default=str))

    print_summary(out)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
