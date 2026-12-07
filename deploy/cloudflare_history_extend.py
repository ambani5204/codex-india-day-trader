"""Append the approved Dec 4 historical projection without rewriting prior dates."""
import json
import os
import pathlib
import re
import sys
import urllib.request
import urllib.error

PIN="f1c8ddf7055929fbed9b281b16326e92f08986ec"
OLD="9cfdc1d707a85a840d6b8bf886fde193f1309dff"
DATES=["2026-11-27","2026-11-30","2026-12-01","2026-12-02","2026-12-03","2026-12-04"]
def load(path):
    obj=json.loads(pathlib.Path(path).read_text())
    if obj["summary"]!={"source_sha":PIN,"days":6,"closed":9,"net_pnl":-23440.08,"unresolved":1,"metadata_gaps":0,"ready_for_import":True}:
        raise ValueError("Approved archive summary differs")
    rows=obj["rows"]
    if sorted(r["date"] for r in rows)!=DATES or any(r["source_sha"]!=PIN for r in rows):
        raise ValueError("Approved projection differs")
    return rows

def apply(query,rows):
    expected={r["date"]:r for r in rows}
    def semantic(r):return {k:v for k,v in r.items() if k!="source_sha"}
    def read():
        out={}
        for item in query("SELECT session_date,source_sha,report FROM daily_snapshots ORDER BY session_date",[]):
            day=item["session_date"];sha=item["source_sha"];r=json.loads(item["report"])
            if day in out or r.get("date")!=day or r.get("source_sha")!=sha or day not in expected or sha not in (OLD,PIN):
                raise ValueError("Unexpected or duplicate stored record")
            if semantic(r)!=semantic(expected[day]):
                raise ValueError("Stored date conflicts with approved archive")
            out[day]=(sha,r)
        return out
    before=read()
    if not set(DATES[:-1])<=set(before):
        raise ValueError("Original five dates missing; no write")
    missing=[r for day,r in expected.items() if day not in before]
    if missing:
        query("INSERT INTO daily_snapshots(session_date,source_sha,report) VALUES "+",".join("(?,?,?)" for _ in missing)+" ON CONFLICT(session_date,source_sha) DO NOTHING",
              [v for r in missing for v in (r["date"],r["source_sha"],json.dumps(r,separators=(",",":"),ensure_ascii=False))])
    after=read()
    if set(after)!=set(expected) or any(after[k]!=v for k,v in before.items()) or any(after[r["date"]]!=(PIN,r) for r in missing):
        raise ValueError("Readback failed; preserve evidence")
    return len(missing)

def main():
    rows=load(sys.argv[1])
    account=os.environ.get("CLOUDFLARE_ACCOUNT_ID","")
    token=os.environ.get("CLOUDFLARE_API_TOKEN","")
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not token:
        raise RuntimeError("Missing scoped deployment credential")
    base="https://api.cloudflare.com/client/v4/accounts/"+account
    def api(path,body=None):
        request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","User-Agent":"Algobani-History-Extension/1.0"})
        try:
            with urllib.request.urlopen(request,timeout=30) as res:obj=json.load(res)
        except urllib.error.HTTPError as exc:raise RuntimeError("Cloudflare HTTP "+str(exc.code)) from None
        if not obj.get("success"):raise RuntimeError("Cloudflare API rejected request")
        return obj["result"]
    matches=[d for d in api("/d1/database?name=algobani-paper-staging&per_page=100") if d.get("name")=="algobani-paper-staging"]
    if len(matches)!=1 or not re.fullmatch(r"[a-fA-F0-9-]{36}",matches[0].get("uuid","")):
        raise RuntimeError("Staging database identity not verified")
    def query(sql,params):
        result=api("/d1/database/"+matches[0]["uuid"]+"/query",{"sql":sql,"params":params})
        if not isinstance(result,list) or len(result)!=1 or not result[0].get("success"):raise RuntimeError("D1 query failed")
        return result[0].get("results",[])
    n=apply(query,rows)
    print("VERIFIED_HISTORY_EXTENSION dates=6 closed=9 unresolved=1 net_inr=-23440.08 inserted="+str(n))
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write("Verified six historical dates, nine closed trades, one unresolved position. Original five dates unchanged.\n")
if __name__=="__main__":main()
