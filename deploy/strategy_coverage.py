"""Observed strategy coverage, separate research books, not portfolio P&L."""
import math,json
from pathlib import Path
from deploy.strategy_journal_archive import KINDS,PHASES,ROOT,phase,complete_bytes
# Derived from the live roster, never restated. This list used to be typed out
# here and stopped at S9, so S10/S11/S12 were invisible to coverage: observe()
# returns None for anything outside SUITE, so they never reached the monitor's
# strategy list however many trades they took. Reading the roster that actually
# runs keeps the two from drifting again.
try:
    from india_trader.strategies.suite_live_sidecar import RISK as _LIVE_ROSTER
    SUITE=tuple(sorted(_LIVE_ROSTER, key=lambda s:(int(s.split("_")[0][1:]), s)))
except Exception:  # keep coverage working if the engine package is unavailable
    SUITE=("S1_orb","S2_supertrend_sma","S3_utbot_macd","S4_buffer_breakout","S5_sma_rsi","S6_equity_rsima_scanner","S7_reversal_v1","S8_ema9_ema15_v2","S9_three_candle_v2","S10_st1_approx","S11_nifty_1000_reversal","S12_st1_v2")
ROSTER={s:"suite" for s in SUITE}
ROSTER.update({"S8_ema9_ema15_v2":"ema915","S9_three_candle_v2":"three","EMA9_FIB_V2":"ema9fib"})
MAIN=("EMA_8_21_CROSS","MEAN_REVERSION","OPENING_RANGE_BREAKOUT","OPENING_RANGE_FAKEOUT","OPENING_RANGE_TRAP")
def number(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def observe(events,strategy,kind,local):
    if not events or events[0].get("event")!="SESSION_START":return None
    start=events[0]
    if kind=="suite" and strategy not in start.get("enabled",[]):return None
    scans=any(e.get("event")=="STRATEGY_SCAN" for e in events)
    summary=events[-1].get("event")=="SESSION_SUMMARY"
    relevant=[e for e in events if kind!="suite" or e.get("strategy")==strategy]
    count_signals=kind!="suite" or start.get("signal_observation_version")==1
    signals=0;closed=0;blocked=0;net=0.;bad=False;opened={};entry_count=0
    for e in relevant:
        ev=e.get("event");a=e.get("action")
        if kind=="ema9fib" and e.get("track")=="INTRADAY":
            if ev=="INDEX_PAPER_OPEN":signals+=1
            continue
        if ev=="INDEX_SIGNAL" or ev=="SUITE_AUDIT" and a=="SIGNAL_OBSERVED":signals+=1
        if ev in ("ENTRY_BLOCKED","OPTION_ENTRY_BLOCKED") or ev=="SUITE_AUDIT" and a in ("OPEN_BLOCKED","OPEN_SKIPPED"):blocked+=1
        key=(e.get("market") or e.get("underlying"),e.get("symbol"))
        if ev=="OPTION_PAPER_OPEN" or ev=="SUITE_AUDIT" and a=="OPEN":
            if key in opened or not all(key):bad=True
            opened[key]=e
            entry_count+=1
        if ev in ("OPTION_PAPER_CLOSED","PAPER_TRADE_CLOSED") or ev=="SUITE_AUDIT" and a=="CLOSE":
            if kind=="ema9fib" and e.get("track")!="OPTION_BUY":continue
            closed+=1;prior=opened.pop(key,None)
            entry=e.get("entry_price",e.get("entry_premium"));exit=e.get("exit_price",e.get("exit_premium"));qty=e.get("quantity",e.get("qty"));fee=e.get("fees_inr",e.get("fees"));pnl=e.get("net_pnl_inr",e.get("net_pnl"))
            if prior is None or not all(number(v) for v in (entry,exit,qty,fee,pnl)) or qty<=0 or fee<0 or entry<=0 or exit<=0 or abs((exit-entry)*qty-fee-pnl)>.011:bad=True
            else:
                prior_entry=prior.get("entry_price",prior.get("entry_premium",prior.get("premium")));prior_qty=prior.get("quantity",prior.get("qty"))
                if prior_entry!=entry or prior_qty!=qty:bad=True
                else:net+=pnl
    if any(e.get("event")=="UNRESOLVED_POSITION" for e in relevant):bad=True
    evidence=scans or signals or closed or opened or blocked
    if bad or summary and opened or not local and not summary:status="RECOVERY_REQUIRED"
    elif any(e.get("event")=="DATA_ERROR" for e in events):status="DATA_ERROR"
    elif not evidence:status="AWAITING_DATA"
    elif summary:status="COMPLETE"
    else:status="RUNNING"
    return {"status":status,"opened":entry_count if evidence else None,"signals":signals if evidence and count_signals else None,"closed":closed if evidence else None,"blocked":blocked if evidence else None,"net_pnl":round(net,2) if evidence and not bad else None}
def coverage(day,main_feed=None,include_local=True,root=Path("trader"),archive=ROOT):
    source={}
    for ph in PHASES:
        for kind,folder in KINDS.items():
            p=archive/day/ph/(kind+".jsonl")
            if p.is_file():source[(ph,kind)]=(p,False)
            local=root/folder/(day+".jsonl")
            if include_local and ph==phase() and local.is_file():source[(ph,kind)]=(local,True)
    rows=[]
    for strat,kind in ROSTER.items():
        parts=[]
        for ph in PHASES:
            value=source.get((ph,kind))
            if value is None:continue
            try:
                p,local=value
                r=observe([json.loads(x) for x in complete_bytes(p).splitlines()],strat,kind,local)
                if r:parts.append(r)
            except (ValueError,OSError,TypeError,KeyError):parts.append({"status":"DATA_ERROR","signals":None,"closed":None,"blocked":None,"net_pnl":None})
        if not parts:
            row={"status":"NOT_SCHEDULED" if strat=="S6_equity_rsima_scanner" else "NOT_OBSERVED","signals":None,"closed":None,"blocked":None,"net_pnl":None}
        else:
            states={p["status"] for p in parts}
            status=next((s for s in ("RECOVERY_REQUIRED","DATA_ERROR","AWAITING_DATA","RUNNING") if s in states),"COMPLETE")
            if kind=="suite" and "full" not in {ph for ph,k in source if k==kind} and len(parts)<2 and status=="COMPLETE":status="PARTIAL"
            row={"status":status}
            for field in ("opened","signals","closed","blocked","net_pnl"):
                vals=[p.get(field) for p in parts];row[field]=round(sum(vals),2) if all(number(v) for v in vals) else None
        rows.append({"strategy":strat,"scope":"SEPARATE_PAPER_BOOK",**row})
    if main_feed:
        signals={r["strategy"]:r["count"] for r in main_feed.get("signals_by_strategy",[])}
        closed={r["name"]:r for r in main_feed.get("strategies",[])}
        orders={r["strategy"]:r for r in main_feed.get("orders_by_strategy",[])}
        observed=main_feed.get("status") in ("RUNNING","COMPLETE")
        for strat in MAIN:
            c=closed.get(strat);o=orders.get(strat,{})
            rows.append({"strategy":strat,"scope":"MAIN_PAPER_BOOK","status":"REPORTED" if observed else "NOT_OBSERVED","signals":signals.get(strat,0) if observed else None,"closed":c["trades"] if c else 0 if observed else None,"blocked":o.get("blocked",0) if observed else None,"net_pnl":c["pnl"] if c and main_feed.get("day",{}).get("pnl_coverage")==main_feed.get("day",{}).get("trades") else 0 if observed and not c else None})
    return rows
