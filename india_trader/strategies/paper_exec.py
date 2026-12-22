"""Shared PAPER execution engine for ALGOBANI strategies (strategy-spec-dhansetu-v1).

Turns strategy SignalEvents into paper option trades and manages them:
ATM option (options BUYING only), SL/TP in premium points, optional trailing,
per-strategy/per-underlying trade cap and day max-loss / max-profit, global +
per-strategy kill switch, EOD square-off. Every state change is recorded as an
audit dict (signal→decision→fill timestamps, exit type, premiums, P&L, fees).

NO REAL ORDERS. Paper fills use the OBSERVED quote passed in (bid to sell, ask
to buy) — never invented. Quotes come from an injected provider so the engine is
unit-testable with synthetic quotes; the live sidecar supplies a real Upstox
read-only provider. Fees use india_trader.paper_sim.option_fees (round-trip).
"""
from __future__ import annotations

import datetime as dt
import math
import json as _json
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ..paper_sim import option_fees
from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent, hhmm


@dataclass(frozen=True)
class OptionQuote:
    symbol: str
    bid: float
    ask: float
    exchange: str          # NFO | BFO
    delta: float = 0.5
    lot_size: Optional[int] = None  # verified contract master size for live paper


@dataclass
class RiskParams:
    sl_points: float
    tp_points: float
    max_trades: int
    qty: int
    exchange: str
    trail_start: Optional[float] = None   # premium points of profit to arm trailing
    trail_step: Optional[float] = None    # points the stop trails behind the high
    day_max_loss: Optional[float] = None  # rupees (positive number); stop strategy for the day
    day_max_profit: Optional[float] = None
    # PERCENTAGE SL/TP: when set, override the *_points above. Dhansetu's stock-
    # option configs use this (e.g. HEROMOTOCO 20% SL / 60% TP on premium).
    # Expressed as percent of entry premium: 20 = 20%. Either both or neither.
    sl_percent: Optional[float] = None
    tp_percent: Optional[float] = None


@dataclass
class Position:
    strategy: str
    underlying: str
    side: int
    symbol: str
    exchange: str
    entry: float          # premium paid (ask)
    qty: int
    open_time: str
    sl: float             # premium stop level (absolute premium)
    tp: float             # premium target level
    high_watermark: float
    trail_armed: bool = False
    trade_id: str = ""    # unique ID linking OPEN → SL updates → CLOSE


@dataclass
class Book:
    """Per (strategy, underlying) state for one trading day."""
    trades_today: int = 0
    realized_pnl: float = 0.0
    stopped_reason: Optional[str] = None   # DAY_MAX_LOSS | DAY_MAX_PROFIT | KILL | CONSECUTIVE_LOSSES
    position: Optional[Position] = None
    # Dhansetu 1-Dec lesson: 5 of 6 trades were whipsaw losers. Track
    # consecutive losers to pause the strategy, and a cooldown timestamp
    # that blocks re-entries right after a stop-out.
    consecutive_losses: int = 0
    cooldown_until: Optional[dt.datetime] = None


class PaperExecutionEngine:
    def __init__(self, provider, square_off_ist: str = "1505",
                 clock: Callable[[], dt.datetime] = None,
                 capital_inr: float = 0.0):
        """`capital_inr`: shared capital pool. 0 = no cap enforcement (research
        mode, each strategy's book is independent). > 0 = a new OPEN is BLOCKED
        when premium*qty + currently-committed premium > capital, to keep paper
        honest about real-money viability. Nothing is fabricated; blocked trades
        are logged with reason='INSUFFICIENT_CAPITAL'."""
        self.provider = provider
        self.square_off = hhmm(square_off_ist)
        self.clock = clock
        self.books: Dict[str, Book] = {}
        self.audit: List[dict] = []
        self.global_kill = False
        self.persistence_unsafe = False
        self._live_journal = None  # set by sidecar for real-time event streaming
        self._ledger_path: Optional[Path] = None  # append-only trade ledger
        self.capital_inr = float(capital_inr)
        self._committed_inr = 0.0   # sum of entry_premium * qty across all open positions
        # Per-(strategy|underlying) rules beyond RiskParams (which is per-signal).
        # Set via set_rules(); defaults mean the rule is OFF, preserving existing
        # behaviour for tests that don't opt in.
        self._rules: Dict[str, dict] = {}

    def set_ledger(self, path: str | Path):
        """Set path for the append-only trade ledger (JSONL).

        Every OPEN, SL_UPDATE (trailing stop changes), and CLOSE event is written
        here with a trade_id that links related rows. The ledger never overwrites —
        it only appends — so historical data is never lost."""
        self._ledger_path = Path(path)
        self._ledger_path.parent.mkdir(parents=True, exist_ok=True)

    def _write_ledger(self, row: dict):
        """Append one row to the trade ledger. Best-effort, never crashes."""
        if self._ledger_path is None:
            return
        try:
            with open(self._ledger_path, "a") as f:
                f.write(_json.dumps(row, default=str) + "\n")
        except (OSError, ValueError):
            self.persistence_unsafe = True

    @staticmethod
    def _valid_quote(quote, symbol=None):
        if quote is None or (symbol is not None and quote.symbol != symbol):
            return False
        try:
            return (math.isfinite(quote.bid) and math.isfinite(quote.ask)
                    and 0 < quote.bid <= quote.ask)
        except (TypeError, ValueError):
            return False

    def set_rules(self, strategy: str, underlying: str,
                  max_consecutive_losses: Optional[int] = None,
                  cooldown_bars_after_sl: Optional[int] = None,
                  bar_seconds: int = 300):
        """Dhansetu-lesson rules. max_consecutive_losses pauses the strategy
        for the day after N losers in a row. cooldown_bars_after_sl blocks
        re-entries for N bars (bar_seconds long) after any SL/loss close."""
        self._rules[self._key(strategy, underlying)] = {
            "max_consec": max_consecutive_losses,
            "cooldown_bars": cooldown_bars_after_sl,
            "bar_seconds": bar_seconds,
        }

    # ------------------------------------------------------------------ utils
    def _key(self, strategy, underlying):
        return f"{strategy}|{underlying}"

    def book(self, strategy, underlying) -> Book:
        return self.books.setdefault(self._key(strategy, underlying), Book())

    def _record(self, **row):
        self.audit.append(row)
        # Stream event to live journal for real-time Firestore updates
        if self._live_journal:
            import json as _json
            try:
                self._live_journal.write(_json.dumps({"event": "SUITE_AUDIT", **row}, default=str) + "\n")
                self._live_journal.flush()
            except (OSError, ValueError):
                self.persistence_unsafe = True

    def set_kill(self, on: bool = True, strategy: Optional[str] = None):
        """Global kill (strategy=None) or per-strategy kill."""
        if strategy is None:
            self.global_kill = on
        else:
            for k, b in self.books.items():
                if k.split("|")[0] == strategy and on and b.position is None:
                    b.stopped_reason = "KILL"

    def _killed(self, strategy) -> bool:
        return self.global_kill

    # --------------------------------------------------------------- lifecycle
    def on_signal(self, event: SignalEvent, underlying: str, risk: RiskParams, now: dt.datetime):
        b = self.book(event.strategy, underlying)
        if event.action == CLOSE:
            if b.position is not None:
                self._close(b, underlying, now, reason=event.reason, signal_time=event.bar_time)
            return
        # OPEN: preserve protective exits above even when persistence is unsafe.
        if self.persistence_unsafe:
            self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                         action="OPEN_BLOCKED", reason="PERSISTENCE_UNSAFE",
                         signal_time=event.bar_time)
            return
        if self._killed(event.strategy) or b.stopped_reason:
            self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                         action="OPEN_BLOCKED", reason=b.stopped_reason or "KILL", signal_time=event.bar_time)
            return
        if b.position is not None:
            return  # already in a position (reversals close first via a prior CLOSE event)
        if b.trades_today >= risk.max_trades:
            self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                         action="OPEN_BLOCKED", reason="MAX_TRADES", signal_time=event.bar_time)
            return
        # Cooldown after a stop-out: block any re-entry while within window.
        if b.cooldown_until is not None and now < b.cooldown_until:
            self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                         action="OPEN_BLOCKED", reason="COOLDOWN_AFTER_SL",
                         cooldown_until=b.cooldown_until.isoformat(),
                         signal_time=event.bar_time)
            return
        if now.time() >= self.square_off:
            return
        q = self.provider.atm(underlying, event.side, event.price, now)
        if not self._valid_quote(q):
            self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                         action="OPEN_SKIPPED", reason="NO_QUOTE", signal_time=event.bar_time)
            return
        entry = q.ask  # buying the option
        qty = q.lot_size if q.lot_size is not None else risk.qty
        trade_cost = entry * qty
        # Capital gate: shared pool across all strategies/markets. Block, never fabricate.
        if self.capital_inr > 0 and self._committed_inr + trade_cost > self.capital_inr:
            self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                         action="OPEN_BLOCKED", reason="INSUFFICIENT_CAPITAL",
                         required_inr=round(trade_cost, 2),
                         committed_inr=round(self._committed_inr, 2),
                         capital_inr=self.capital_inr,
                         signal_time=event.bar_time)
            return
        # SL/TP absolute premium levels. PERCENTAGE mode (Dhansetu stock-option
        # style) overrides points when both percents are provided.
        if risk.sl_percent is not None and risk.tp_percent is not None:
            sl_lvl = entry * (1.0 - risk.sl_percent / 100.0)
            tp_lvl = entry * (1.0 + risk.tp_percent / 100.0)
        else:
            # Premium can never trade below zero, so a points stop wider than the
            # premium itself (e.g. S11 index-stop strategies: 200pt stop on a 97.9
            # premium) would yield a negative level. That is rejected by
            # prepare_native(positive=True), which aborts persistence and trips
            # persistence_unsafe, blocking every later signal in the session.
            # Clamp to a small positive floor: economically 'no premium stop',
            # leaving the detector's index stop to do the real work.
            sl_lvl = max(entry - risk.sl_points, 0.05)
            tp_lvl = entry + risk.tp_points
        trade_id = uuid.uuid4().hex[:12]
        pos = Position(event.strategy, underlying, event.side, q.symbol, q.exchange, entry,
                       qty, now.isoformat(), sl_lvl, tp_lvl, entry, trade_id=trade_id)
        b.position = pos
        b.trades_today += 1
        self._committed_inr += trade_cost
        self._record(ts=now.isoformat(), strategy=event.strategy, underlying=underlying,
                     action="OPEN", grammar=event.grammar(), side=event.side, symbol=q.symbol,
                     exchange=q.exchange, entry_premium=entry, qty=qty,
                     sl=pos.sl, tp=pos.tp,
                     capital_committed_inr=round(trade_cost, 2),
                     capital_total_committed_inr=round(self._committed_inr, 2),
                     signal_time=event.bar_time, signal_price=event.price,
                     trade_id=trade_id)
        # Write to append-only trade ledger
        self._write_ledger({
            "type": "OPEN", "trade_id": trade_id,
            "ts": now.isoformat(), "strategy": event.strategy,
            "underlying": underlying, "side": event.side,
            "symbol": q.symbol, "exchange": q.exchange,
            "buy_price": entry, "qty": qty,
            "sl": round(pos.sl, 2), "tp": round(pos.tp, 2),
        })

    def on_tick(self, now: dt.datetime, risk_by: Dict[str, RiskParams]):
        """Check SL/TP/trail/EOD for every open position. risk_by[key]=RiskParams."""
        for key, b in list(self.books.items()):
            if b.position is None:
                continue
            strategy, underlying = key.split("|")
            if now.time() >= self.square_off:
                self._close(b, underlying, now, reason="EOD")
                continue
            if self.global_kill:
                self._close(b, underlying, now, reason="KILL")
                continue
            q = self.provider.quote(b.position.symbol, now)
            if not self._valid_quote(q, b.position.symbol):
                self._record(ts=now.isoformat(), strategy=strategy, underlying=underlying,
                             action="QUOTE_REJECTED", reason="NO_VALID_OPTION_QUOTE",
                             trade_id=b.position.trade_id)
                continue
            prem = q.bid  # we would sell at bid
            pos = b.position
            risk = risk_by.get(key)
            # trailing
            if risk and risk.trail_start is not None and risk.trail_step is not None:
                if prem > pos.high_watermark:
                    pos.high_watermark = prem
                if not pos.trail_armed and prem - pos.entry >= risk.trail_start:
                    pos.trail_armed = True
                if pos.trail_armed:
                    new_sl = max(pos.sl, pos.high_watermark - risk.trail_step)
                    if new_sl > pos.sl:
                        old_sl = pos.sl
                        pos.sl = new_sl
                        self._write_ledger({
                            "type": "SL_UPDATE", "trade_id": pos.trade_id,
                            "ts": now.isoformat(), "strategy": pos.strategy,
                            "symbol": pos.symbol,
                            "old_sl": round(old_sl, 2),
                            "new_sl": round(new_sl, 2),
                            "high_watermark": round(pos.high_watermark, 2),
                            "current_premium": round(prem, 2),
                        })
                        self._record(ts=now.isoformat(), strategy=pos.strategy,
                                     underlying=underlying, action="SL_UPDATE",
                                     trade_id=pos.trade_id, symbol=pos.symbol,
                                     old_sl=old_sl, new_sl=new_sl,
                                     high_watermark=pos.high_watermark,
                                     current_premium=prem)
                    else:
                        pos.sl = new_sl
            if prem <= pos.sl:
                self._close(b, underlying, now, reason="TRAIL" if pos.trail_armed else "SL", exit_prem=prem)
            elif prem >= pos.tp:
                self._close(b, underlying, now, reason="TP", exit_prem=prem)

    def _close(self, b: Book, underlying: str, now: dt.datetime, reason: str,
               exit_prem: Optional[float] = None, signal_time: Optional[str] = None):
        pos = b.position
        if pos is None:
            return
        if exit_prem is None:
            q = self.provider.quote(pos.symbol, now)
            if not self._valid_quote(q, pos.symbol):
                self._record(ts=now.isoformat(), strategy=pos.strategy, underlying=underlying,
                             action="EXIT_UNFILLED", reason="NO_VALID_OPTION_QUOTE",
                             exit_type=reason, symbol=pos.symbol)
                return
            exit_prem = q.bid
        if not math.isfinite(exit_prem) or exit_prem <= 0:
            self._record(ts=now.isoformat(), strategy=pos.strategy, underlying=underlying,
                         action="EXIT_UNFILLED", reason="NO_VALID_OPTION_QUOTE",
                         exit_type=reason, symbol=pos.symbol, trade_id=pos.trade_id)
            return
        gross = (exit_prem - pos.entry) * pos.qty  # long option: sell - buy
        fees = option_fees(pos.entry, max(exit_prem, 0.05), pos.qty, pos.exchange, "UPSTOX")["total"]
        net = round(gross - fees, 2)
        b.realized_pnl = round(b.realized_pnl + net, 2)
        # Release committed capital back to the shared pool.
        freed = pos.entry * pos.qty
        self._committed_inr = max(0.0, self._committed_inr - freed)
        self._record(ts=now.isoformat(), strategy=pos.strategy, underlying=underlying,
                     action="CLOSE", exit_type=reason, symbol=pos.symbol, entry_premium=pos.entry,
                     entry_time=pos.open_time,
                     exit_premium=exit_prem, qty=pos.qty, gross_pnl=round(gross, 2), fees=fees,
                     options_charges=fees,
                     net_pnl=net, day_realized=b.realized_pnl,
                     capital_freed_inr=round(freed, 2),
                     capital_total_committed_inr=round(self._committed_inr, 2),
                     signal_time=signal_time,
                     trade_id=pos.trade_id)
        # Write to append-only trade ledger
        self._write_ledger({
            "type": "CLOSE", "trade_id": pos.trade_id,
            "ts": now.isoformat(), "strategy": pos.strategy,
            "underlying": pos.underlying, "symbol": pos.symbol,
            "buy_price": round(pos.entry, 2),
            "sell_price": round(exit_prem, 2),
            "qty": pos.qty, "exit_reason": reason,
            "gross_pnl": round(gross, 2), "fees": round(fees, 2),
            "net_pnl": net,
        })
        b.position = None
        # Dhansetu lesson: track loser streaks + arm cooldown after any SL/loss.
        rules = self._rules.get(self._key(pos.strategy, underlying)) or {}
        if net < 0:
            b.consecutive_losses += 1
            cd_bars = rules.get("cooldown_bars")
            if cd_bars and cd_bars > 0:
                bar_sec = int(rules.get("bar_seconds") or 300)
                b.cooldown_until = now + dt.timedelta(seconds=cd_bars * bar_sec)
        else:
            b.consecutive_losses = 0
            b.cooldown_until = None
        max_consec = rules.get("max_consec")
        if max_consec and b.consecutive_losses >= max_consec and not b.stopped_reason:
            b.stopped_reason = "CONSECUTIVE_LOSSES"
            self._record(ts=now.isoformat(), strategy=pos.strategy, underlying=underlying,
                         action="STRATEGY_STOPPED", reason="CONSECUTIVE_LOSSES",
                         consecutive_losses=b.consecutive_losses,
                         day_realized=b.realized_pnl)
        self._apply_day_caps(b, pos.strategy, underlying, now)

    def _apply_day_caps(self, b: Book, strategy, underlying, now):
        # caps are enforced via risk params at close time by the caller passing them in on_signal;
        # here we only mark a stop if realized crosses a cap recorded on the book.
        if getattr(b, "_day_max_loss", None) is not None and b.realized_pnl <= -b._day_max_loss:
            b.stopped_reason = "DAY_MAX_LOSS"
            self._record(ts=now.isoformat(), strategy=strategy, underlying=underlying,
                         action="STRATEGY_STOPPED", reason="DAY_MAX_LOSS", day_realized=b.realized_pnl)
        elif getattr(b, "_day_max_profit", None) is not None and b.realized_pnl >= b._day_max_profit:
            b.stopped_reason = "DAY_MAX_PROFIT"
            self._record(ts=now.isoformat(), strategy=strategy, underlying=underlying,
                         action="STRATEGY_STOPPED", reason="DAY_MAX_PROFIT", day_realized=b.realized_pnl)

    def set_day_caps(self, strategy, underlying, max_loss=None, max_profit=None):
        b = self.book(strategy, underlying)
        b._day_max_loss = max_loss
        b._day_max_profit = max_profit

    def manual_exit(self, strategy: str, symbol: str, now: dt.datetime) -> bool:
        """Close a specific open position by strategy+symbol.

        Called when the monitor app requests a manual exit via CF KV.
        Returns True if a matching position was found and closed.
        """
        for key, b in list(self.books.items()):
            if b.position is None:
                continue
            if b.position.strategy == strategy and b.position.symbol == symbol:
                underlying = key.split("|")[1]
                self._close(b, underlying, now, reason="MANUAL_EXIT")
                return b.position is None
        return False

    def summary(self) -> dict:
        return {k: {"trades": b.trades_today, "realized_pnl": b.realized_pnl,
                    "stopped": b.stopped_reason, "open": b.position is not None}
                for k, b in self.books.items()}
