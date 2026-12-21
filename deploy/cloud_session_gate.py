"""Fail-closed startup gate shared by both paper-only GitHub workflows."""
from __future__ import annotations
import datetime as dt
import json
import os
import urllib.request
import urllib.parse
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
WORKFLOWS = {
    "Cloud CE-PE paper split morning afternoon (NO REAL ORDERS)": "cloud-ce-pe-paper-split.yml",
}
SESSION_STEPS = ("Run live option-quote CE/PE paper session", "Run morning paper session", "Run afternoon paper session")

def get_json(url,token):
    req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","User-Agent":"Cloud-Paper-Session-Dedup"})
    with urllib.request.urlopen(req,timeout=20) as response:
        return json.loads(response.read())

def completed_run_executed_session(repo: str, run_id: int, token: str) -> bool:
    data=get_json(f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100",token)
    jobs=data.get("jobs")
    if not isinstance(jobs,list) or not jobs or data.get("total_count",len(jobs))>len(jobs):
        return True
    # Session steps use continue-on-error, so their API conclusion is "success"
    # even when they crash on init. Check if the containing job itself failed —
    # the workflow's final assertion step (no continue-on-error) exits 1 when the
    # session outcome != success, making the job conclusion "failure".
    session_jobs=[j for j in jobs if any(s.get("name","").startswith(SESSION_STEPS) for s in j.get("steps",[]))]
    if session_jobs and all(j.get("conclusion")=="failure" for j in session_jobs):
        return False  # job failed → session crashed, safe to retry (paper only)
    steps=[s for j in jobs for s in j.get("steps",[]) if s.get("name","").startswith(SESSION_STEPS)]
    # Only explicit skipped steps establish non-execution. Missing/unknown lineage blocks.
    return not steps or any(s.get("conclusion")!="skipped" for s in steps)

def prior_run_blocks_new_session(run: dict, repo: str, token: str) -> bool:
    if run.get("status") != "completed":
        return True
    return completed_run_executed_session(repo,int(run["id"]),token)

def competing_runs(runs, repo, token, run_id, now):
    result=[]
    for run in runs:
        if run.get("name") not in WORKFLOWS or int(run["id"])==run_id:
            continue
        created=dt.datetime.fromisoformat(run["created_at"].replace("Z","+00:00")).astimezone(IST)
        if run.get("status")=="completed":
            if created.date()==now.date() and prior_run_blocks_new_session(run,repo,token):
                result.append(run["id"])
        # Higher-ID queued contenders cannot have executed; avoid circular waits.
        elif run.get("status")=="in_progress" or int(run["id"])<run_id:
            result.append(run["id"])
    return result

def main():
    repo=os.environ["GITHUB_REPOSITORY"]
    run_id=int(os.environ["GITHUB_RUN_ID"])
    token=os.environ["GITHUB_TOKEN"]
    now=dt.datetime.now(IST)
    this_workflow=os.environ.get("GITHUB_WORKFLOW","")
    cutoff=dt.time(12,5) if this_workflow=="Cloud CE-PE paper split morning afternoon (NO REAL ORDERS)" else dt.time(15, 25)
    def finish(value,message):
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as h:h.write(f"should_run={'true' if value else 'false'}\n")
        print(message)
    if os.environ.get("GITHUB_REF")!="refs/heads/main" or this_workflow not in WORKFLOWS:
        return finish(False,"Skipping non-production paper workflow ref")
    if now.weekday()>=5 or not dt.time(8,45)<=now.time()<cutoff:
        return finish(False,"Skipping outside paper startup window")
    start=(now-dt.timedelta(days=1)).date().isoformat()
    runs=[]
    for workflow in WORKFLOWS.values():
        q=urllib.parse.urlencode({"per_page":100,"created":">="+start})
        data=get_json(f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/runs?{q}",token)
        rows=data.get("workflow_runs")
        if not isinstance(rows,list) or data.get("total_count",len(rows))>len(rows):
            raise RuntimeError("Incomplete workflow inventory; refusing startup")
        runs.extend(rows)
    blocked=competing_runs(runs,repo,token,run_id,now)
    return finish(not blocked,"Paper session allowed" if not blocked else "Skipping competing paper session")

if __name__=="__main__":main()
