"""Rebuild completed-date paper history from verified private journals.
Do not publish raw journals. Use the previously approved paper trade row schema.
"""
import datetime as dt
import json
import os
from pathlib import Path
from deploy.private_journal_sync import call, DEST
from deploy.private_journal_restore import restore
from deploy.daily_history import day_record
from india_trader.core import IST

def archive(token, today=None):
    repo = call("/repos/" + DEST, token)
    if repo.get("private") is not True or repo.get("full_name","").lower()!=DEST.lower():
        raise RuntimeError("Private archive not verified")
    today = today or dt.datetime.now(IST).date()
    listing = call("/repos/" + DEST + "/contents/journals", token)
    if not isinstance(listing,list):
        raise RuntimeError("Invalid journal listing")
    days=[]
    for item in sorted(listing,key=lambda x:x.get("name","")):
        if item.get("type")!="dir": continue
        date=item.get("name","")
        try: parsed=dt.date.fromisoformat(date)
        except ValueError: continue
        if parsed>=today: continue
        if restore(day=date,token=token):
            row=day_record("trader/paper_upstox",date)
            if row["trades"]!=len(row["trades_detail"]):
                raise RuntimeError("Trade count mismatch: "+date)
            days.append(row)
    return {"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"days":days}

def main():
    report=archive(os.environ["JOURNAL_REPO_TOKEN"])
    Path("archived_history.json").write_text(json.dumps(report,indent=2))
    print("Completed archive days:",len(report["days"]))

if __name__=="__main__": main()
