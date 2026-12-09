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
from deploy.strategy_journal_archive import KINDS, PHASES, restore_sidecars, ROOT as SIDECAR_ROOT
from india_trader.core import IST

# Map sidecar archive kind names to their live directory names.
_SIDECAR_DIR = {"suite": "strategy_suite_live", "three": "three_candle_live",
                "ema915": "ema9_ema15_live", "ema9fib": "ema9_v2_live"}
_ALL_JOURNAL_DIRS = ["trader/paper_upstox", "trader/strategy_suite_live",
                     "trader/three_candle_live", "trader/ema9_ema15_live",
                     "trader/ema9_v2_live"]


def _copy_sidecar_to_live(date: str):
    """Copy restored sidecar journals from strategy_report_archive to flat dirs."""
    for phase in PHASES:
        for kind, folder in _SIDECAR_DIR.items():
            src = SIDECAR_ROOT / date / phase / (kind + ".jsonl")
            if not src.is_file():
                continue
            dst_dir = Path("trader") / folder
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / (date + ".jsonl")
            if not dst.exists():
                dst.write_bytes(src.read_bytes())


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
            # Also restore and copy sidecar journals so strategy-suite trades
            # appear in the archive.
            try:
                restore_sidecars(date, token, call, DEST)
                _copy_sidecar_to_live(date)
            except Exception:
                pass  # sidecar journals are best-effort
            journal_dirs = [d for d in _ALL_JOURNAL_DIRS if Path(d).exists()]
            row=day_record(journal_dirs or "trader/paper_upstox", date)
            if row["trades"]!=len(row["trades_detail"]):
                raise RuntimeError("Trade count mismatch: "+date)
            days.append(row)
    return {"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"days":days}

def main():
    report=archive(os.environ["JOURNAL_REPO_TOKEN"])
    Path("archived_history.json").write_text(json.dumps(report,indent=2))
    print("Completed archive days:",len(report["days"]))

if __name__=="__main__": main()
