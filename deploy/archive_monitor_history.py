"""Rebuild completed-date paper history from verified private journals.
Do not publish raw journals. Use the previously approved paper trade row schema.
"""
import datetime as dt
import hashlib
import json
import os
import tempfile
from pathlib import Path
from deploy.private_journal_sync import call, DEST
from deploy.private_journal_restore import restore
from deploy.daily_history import day_record
from deploy.monitor_feed import _REPORT_METADATA
from deploy.strategy_journal_archive import restore_sidecars, ROOT as SIDECAR_ROOT
from deploy.reporting_sources import DEFAULT_JOURNAL_DIRS, report_directories
from india_trader.core import IST

_ALL_JOURNAL_DIRS = DEFAULT_JOURNAL_DIRS


def archive(token, today=None):
    with tempfile.TemporaryDirectory(prefix="monitor-history-phases-") as stage:
        return _archive(token, today, Path(stage))


def _archive(token, today, stage):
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
            # Restore sidecars separately; never flatten competing phases into live files.
            restore_incomplete = False
            try:
                restore_sidecars(date, token, call, DEST)
            except Exception:
                # Preserve readable evidence, but never claim complete source coverage.
                # Exception text can contain private request details; do not publish it.
                restore_incomplete = True
            journal_dirs = report_directories(stage_root=stage, archive_root=SIDECAR_ROOT,
                                               journal_dirs=_ALL_JOURNAL_DIRS, dates=[date])
            row=day_record(journal_dirs, date)
            if restore_incomplete:
                reconciliation = row.setdefault("reconciliation", {})
                reconciliation["reasons"] = sorted(set(reconciliation.get("reasons", []))
                                                     | {"SOURCE_RESTORE_INCOMPLETE"})
                if reconciliation.get("status") != "CONFLICT":
                    reconciliation["status"] = "REQUIRED"
                row["report_status"] = "RECOVERY_REQUIRED"
                if "report_digest" in row:
                    fields = (*_REPORT_METADATA, "report_events", "report_day",
                              "report_status", "report_source_status")
                    metadata = {key: row[key] for key in fields if key != "report_digest" and key in row}
                    row["report_digest"] = hashlib.sha256(json.dumps(
                        metadata, sort_keys=True, default=str).encode()).hexdigest()
            if row["trades"]!=len(row["trades_detail"]):
                raise RuntimeError("Trade count mismatch: "+date)
            days.append(row)
    return {"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"days":days}

def main():
    report=archive(os.environ["JOURNAL_REPO_TOKEN"])
    Path("archived_history.json").write_text(json.dumps(report,indent=2))
    print("Completed archive days:",len(report["days"]))

if __name__=="__main__": main()
