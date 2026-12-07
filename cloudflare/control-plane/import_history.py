"""One-time staging-only D1 import through the scoped management API."""
import json
import os
import pathlib
import re
import sys
import urllib.request
import urllib.error

NAME = "algobani-paper-staging"
PIN = "9cfdc1d707a85a840d6b8bf886fde193f1309dff"

def load(path):
    obj = json.loads(pathlib.Path(path).read_text())
    summary, rows = obj["summary"], obj["rows"]
    if summary != {"source_sha":PIN,"days":5,"closed":3,"net_pnl":-964.72,"unresolved":1,"metadata_gaps":0,"ready_for_import":True}:
        raise ValueError("Source summary differs from approved preflight")
    if len(rows)!=5 or len({r["date"] for r in rows})!=5 or any(r["source_sha"]!=PIN for r in rows):
        raise ValueError("Source projection differs from approved preflight")
    return rows

def apply(query, rows):
    expected = {(r["date"],r["source_sha"]):r for r in rows}
    def read():
        out={}
        for item in query("SELECT session_date,source_sha,report FROM daily_snapshots ORDER BY session_date,source_sha",[]):
            key=(item["session_date"],item["source_sha"])
            if key in out:
                raise ValueError("Duplicate existing snapshot")
            out[key]=json.loads(item["report"])
        return out
    before=read()
    if any(k not in expected or expected[k]!=v for k,v in before.items()):
        raise ValueError("Existing staging data conflicts; no writes")
    missing=[(k,v) for k,v in expected.items() if k not in before]
    if missing:
        # Single statement for atomic insertion of all absent rows.
        placeholders=",".join("(?,?,?)" for _ in missing)
        params=[x for (day,sha),r in missing for x in (day,sha,json.dumps(r,separators=(",",":"),ensure_ascii=False))]
        query("INSERT INTO daily_snapshots(session_date,source_sha,report) VALUES "+placeholders+" ON CONFLICT(session_date,source_sha) DO NOTHING",params)
    if read()!=expected:
        raise ValueError("Readback mismatch; staging remains isolated")
    return len(missing)

def main():
    rows=load(sys.argv[1])
    account=os.environ.get("CLOUDFLARE_ACCOUNT_ID","")
    token=os.environ.get("CLOUDFLARE_API_TOKEN","")
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not token:
        raise SystemExit("Missing Cloudflare deployment credentials")
    base="https://api.cloudflare.com/client/v4/accounts/"+account
    def api(method,path,body=None):
        req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),method=method,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","User-Agent":"Algobani-Staging-Import/1.0"})
        try:
            with urllib.request.urlopen(req,timeout=30) as res:
                obj=json.load(res)
        except urllib.error.HTTPError as exc:
            raise RuntimeError("Cloudflare management HTTP "+str(exc.code)) from None
        if not obj.get("success"):
            raise RuntimeError("Cloudflare management API rejected request")
        return obj["result"]
    matches=[d for d in api("GET","/d1/database?name="+NAME+"&per_page=100") if d.get("name")==NAME]
    if len(matches)!=1 or not re.fullmatch(r"[a-fA-F0-9-]{36}",matches[0].get("uuid","")):
        raise SystemExit("Staging database identity not verified")
    db=matches[0]["uuid"]
    def query(sql,params):
        res=api("POST","/d1/database/"+db+"/query",{"sql":sql,"params":params})
        if not isinstance(res,list) or len(res)!=1 or not res[0].get("success"):
            raise RuntimeError("D1 query failed")
        return res[0].get("results",[])
    inserted=apply(query,rows)
    print("Verified staging D1: 5 dates, 3 closed, 1 unresolved, net INR -964.72; inserted",inserted)
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as out:
        out.write("Verified exact historical D1 readback: 5 dates, 3 closed, 1 unresolved, net INR -964.72. Existing production runner unchanged.\n")

if __name__=="__main__":
    main()
