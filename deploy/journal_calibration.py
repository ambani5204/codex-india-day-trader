"""Research-only calibration from observed, matched paper option fills.

Historical executed opportunities only. Filters cannot model missed signals,
different fills, changed exits or portfolio interactions. Never deploy from this report.
"""
from __future__ import annotations
import argparse, collections, datetime as dt, json, math
from pathlib import Path
from deploy.strategy_coverage import ROSTER,MAIN
MARKETS=("NIFTY","SENSEX")
STRATEGIES=tuple(dict.fromkeys((*MAIN,*ROSTER)))
FILTERS=(("BASELINE",0.,100.),("RR_1_0",1.,100.),("RR_1_5",1.5,100.),("RR_1_5_SPREAD_0_5",1.5,.5))
MIN_TRAIN=30
MIN_TEST=20

def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def metrics(rows):
    pnls=[r["net"] for r in rows];peak=equity=dd=0.
    for n in pnls:
        equity+=n;peak=max(peak,equity);dd=max(dd,peak-equity)
    wins=sum(n>0 for n in pnls);loss=-sum(n for n in pnls if n<0)
    return {"trades":len(rows),"net_pnl":round(sum(pnls),2) if rows else None,
            "win_rate_pct":round(100*wins/len(rows),2) if rows else None,
            "profit_factor":round(sum(n for n in pnls if n>0)/loss,3) if loss else None,
            "drawdown":round(dd,2) if rows else None}

def read_journals(root):
    groups=collections.defaultdict(list);counts=collections.Counter();days=set()
    for p in sorted((root/"journals").glob("*/*.jsonl")):
        day=p.parent.name;dt.date.fromisoformat(day);days.add(day);counts["files"]+=1
        events=[json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        if not events or events[0].get("event")!="SESSION_START":raise ValueError("Missing start record")
        signal=None;contract=None;opened={}
        for e in events:
            counts["events"]+=1
            ev=e.get("event")
            if ev=="INDEX_SIGNAL":signal=e;counts["signals"]+=1
            if ev=="MARKET_DATA_ERROR":counts["market_data_errors"]+=1
            if ev=="OPTION_SELECTION":contract=e.get("contract")
            if ev=="PAPER_BUY_FILLED":
                if e.get("symbol") in opened:raise ValueError("Duplicate open identity")
                opened[e.get("symbol")]=(e,signal,contract)
            if ev!="PAPER_TRADE_CLOSED":continue
            counts["recorded_closes"]+=1
            pair=opened.pop(e.get("symbol"),None)
            if pair is None:counts["unmatched_or_invalid"]+=1;continue
            buy,sig,c=pair
            if not isinstance(sig,dict) or not isinstance(c,dict):counts["unmatched_or_invalid"]+=1;continue
            qty=e.get("quantity");lot=c.get("lot_size");price=e.get("buy_price");exit=e.get("sell_price");net=e.get("net_pnl");fee=e.get("options_charges");gross=e.get("gross_pnl")
            market=e.get("market");strategy=sig.get("strategy")
            try:
                bt=dt.datetime.fromisoformat(buy["timestamp"]);et=dt.datetime.fromisoformat(e["timestamp"]);st=dt.datetime.fromisoformat(sig["timestamp"])
                chronology=st<=bt<=et and bt.date().isoformat()==day and et.date().isoformat()==day
            except (KeyError,ValueError,TypeError):chronology=False
            if not (chronology and market in MARKETS and sig.get("market")==market and strategy in STRATEGIES and c.get("symbol")==e.get("symbol") and buy.get("timestamp")==e.get("buy_time") and buy.get("quantity")==qty and buy.get("price")==price and e.get("simulated") is True and buy.get("simulated") is True and all(finite(x) for x in (qty,lot,price,exit,net,fee,gross)) and qty>0 and lot>0 and price>0 and exit>0 and fee>=0 and abs((exit-price)*qty-gross)<=.011 and abs(gross-fee-net)<=.011):
                counts["unmatched_or_invalid"]+=1;continue
            counts["matched_closes"]+=1
            if qty!=lot:counts["not_one_lot"]+=1;continue
            counts["one_lot_closes"]+=1
            rr=(c.get("risk_plan") or {}).get("net_reward_risk");spread=buy.get("spread_pct")
            groups[(strategy,market)].append({"date":day,"time":e["timestamp"],"net":net,"rr":rr,"spread":spread})
        counts["unresolved_opens"]+=len(opened)
    # Sidecars are independently archived; report presence, not comparable main-engine training samples.
    counts["sidecar_files"]=sum(1 for _ in (root/"strategy_journals").glob("*/*/*.jsonl"))
    return sorted(days),groups,dict(counts)

def apply_filter(rows,candidate):
    name,rr,spread=candidate
    if name=="BASELINE":return list(rows)
    return [r for r in rows if finite(r["rr"]) and finite(r["spread"]) and r["rr"]>=rr and 0<=r["spread"]<=spread]

def evaluate(days,groups):
    cut=max(1,len(days)*2//3);train_days=set(days[:cut]);test_days=set(days[cut:])
    result=[]
    for strat in STRATEGIES:
        for market in MARKETS:
            rows=sorted(groups.get((strat,market),[]),key=lambda r:r["time"])
            train=[r for r in rows if r["date"] in train_days];test=[r for r in rows if r["date"] in test_days]
            candidates=[{"name":c[0],"train":metrics(apply_filter(train,c))} for c in FILTERS]
            eligible=[c for c in candidates if c["train"]["trades"]>=MIN_TRAIN and c["train"]["net_pnl"]>0 and (c["train"]["profit_factor"] or 0)>=1.2]
            # No selection based on holdout results. No selection at all on inadequate samples.
            chosen=max(eligible,key=lambda c:(c["train"]["net_pnl"],c["train"]["trades"])) if eligible else None
            heldout=metrics(apply_filter(test,next(c for c in FILTERS if c[0]==chosen["name"]))) if chosen else None
            result.append({"strategy":strat,"market":market,"train_baseline":metrics(train),"holdout_baseline":metrics(test),
                           "train_candidates":candidates,"selected":chosen["name"] if chosen else None,
                           "selected_holdout":heldout,"status":"INSUFFICIENT_DATA" if len(train)<MIN_TRAIN or len(test)<MIN_TEST else "RESEARCH_ONLY",
                           "deployment_eligible":False})
    return {"research_class":"OBSERVED PAPER FILLS ONLY — NO COUNTERFACTUAL BACKTEST",
            "train_dates":days[:cut],"holdout_dates":days[cut:],"min_train":MIN_TRAIN,"min_test":MIN_TEST,
            "deployment_eligible":False,"strategies":result}

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive",type=Path,required=True);p.add_argument("--source",required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    days,groups,counts=read_journals(a.archive)
    if not days:raise RuntimeError("No journal days")
    result=evaluate(days,groups);result["source_sha"]=a.source;result["inventory"]=counts
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("JOURNAL_INVENTORY",json.dumps(counts,sort_keys=True))
    print("TRAIN_DATES",len(result["train_dates"]),"HOLDOUT_DATES",len(result["holdout_dates"]))
    for r in result["strategies"]:
        if r["train_baseline"]["trades"] or r["holdout_baseline"]["trades"]:print("RESEARCH_RESULT",json.dumps(r,allow_nan=False))
    print("STRATEGY_MARKET_PAIRS",len(result["strategies"]),"QUALIFIED",0)
if __name__=="__main__":main()
