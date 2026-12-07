"""Append-prefix private archive of isolated paper strategy journals."""
import argparse,base64,datetime as dt,json,os,urllib.error
from pathlib import Path
from india_trader.core import IST
KINDS={"suite":"strategy_suite_live","ema915":"ema9_ema15_live","three":"three_candle_live","ema9fib":"ema9_v2_live"}
PHASES=("morning","afternoon","full")
ROOT=Path("trader/strategy_report_archive")
def phase():
    value=os.environ.get("STRATEGY_REPORT_PHASE","full")
    if value not in PHASES:raise ValueError("Invalid strategy report phase")
    return value
def complete_bytes(path):
    raw=path.read_bytes()
    if len(raw)>5_000_000:raise ValueError("Journal too large")
    if raw and not raw.endswith(b"\n"):raw=raw[:raw.rfind(b"\n")+1]
    if any(not isinstance(json.loads(line),dict) for line in raw.splitlines()):raise ValueError("Invalid strategy journal")
    return raw
def decode(doc):
    if doc.get("encoding","base64")!="base64":raise ValueError("Unexpected encoding")
    return base64.b64decode("".join(doc["content"].split()),validate=True)
def sync_sidecars(day,token,call,dest,root=Path("trader")):
    repo=call("/repos/"+dest,token)
    if repo.get("private") is not True or repo.get("full_name","").lower()!=dest.lower():raise RuntimeError("Private archive not verified")
    n=0
    for kind,folder in KINDS.items():
        path=root/folder/(day+".jsonl")
        if not path.is_file():continue
        raw=complete_bytes(path)
        if not raw:continue
        endpoint=f"/repos/{dest}/contents/strategy_journals/{day}/{phase()}/{kind}.jsonl"
        payload={"message":"Append private strategy journal","content":base64.b64encode(raw).decode("ascii")}
        try:
            old=call(endpoint,token); prior=decode(old)
            if prior==raw:continue
            if not raw.startswith(prior):raise RuntimeError("Strategy journal archive conflict")
            payload["sha"]=old["sha"]
        except urllib.error.HTTPError as exc:
            if exc.code!=404:raise
        call(endpoint,token,"PUT",payload)
        if decode(call(endpoint,token))!=raw:raise RuntimeError("Strategy journal readback mismatch")
        n+=1
    print("PRIVATE_STRATEGY_JOURNALS_APPENDED="+str(n),flush=True)
    return n
def restore_sidecars(day,token,call,dest,root=ROOT):
    repo=call("/repos/"+dest,token)
    if repo.get("private") is not True or repo.get("full_name","").lower()!=dest.lower():raise RuntimeError("Private archive not verified")
    for ph in PHASES:
        for kind in KINDS:
            endpoint=f"/repos/{dest}/contents/strategy_journals/{day}/{ph}/{kind}.jsonl"
            try:raw=decode(call(endpoint,token))
            except urllib.error.HTTPError as exc:
                if exc.code==404:continue
                raise
            if not raw or len(raw)>5_000_000 or not raw.endswith(b"\n") or any(not isinstance(json.loads(line),dict) for line in raw.splitlines()):raise ValueError("Invalid archived sidecar")
            path=root/day/ph/(kind+".jsonl")
            path.parent.mkdir(parents=True,exist_ok=True)
            if path.exists():
                old=path.read_bytes()
                if old==raw:continue
                if not raw.startswith(old):raise RuntimeError("Archived strategy conflict")
            path.write_bytes(raw)
def main():
    from deploy.private_journal_sync import call,DEST
    p=argparse.ArgumentParser();p.add_argument("--restore",action="store_true",required=True);p.add_argument("--and-previous",action="store_true");a=p.parse_args()
    today=dt.datetime.now(IST).date();days=[today]
    if a.and_previous:
        previous=today-dt.timedelta(days=1)
        while previous.weekday()>=5:previous-=dt.timedelta(days=1)
        days.append(previous)
    for d in days:restore_sidecars(d.isoformat(),os.environ["JOURNAL_REPO_TOKEN"],call,DEST)
if __name__=="__main__":main()
