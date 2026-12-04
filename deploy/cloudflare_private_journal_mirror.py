"""Private immutable paper journal archive, no public API."""
import base64, hashlib, json, os, re, urllib.request, urllib.error
REPO="ambani5204/codex-trading-journals"
PIN="2dbb91cb9ea602e1810c70024a68110e143cc2e5"
DB="algobani-paper-journals-staging"
CHUNK=24000
SCHEMA=[
"CREATE TABLE IF NOT EXISTS journal_chunks (path TEXT NOT NULL, git_sha TEXT NOT NULL, seq INTEGER NOT NULL CHECK(seq>=0), content TEXT NOT NULL, PRIMARY KEY(path,git_sha,seq))",
"CREATE TABLE IF NOT EXISTS journal_manifests (path TEXT NOT NULL, git_sha TEXT NOT NULL, sha256 TEXT NOT NULL, byte_count INTEGER NOT NULL, chunk_count INTEGER NOT NULL, source_commit TEXT NOT NULL, PRIMARY KEY(path,git_sha))",
]
for table in ("journal_chunks","journal_manifests"):
    for action in ("UPDATE","DELETE"):
        SCHEMA.append(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END")
def blob_sha(data):
    return hashlib.sha1(("blob "+str(len(data))+"\0").encode()+data).hexdigest()
def verify_input(path,sha,data):
    if not re.fullmatch(r"journals/\d{4}-\d{2}-\d{2}/[A-Za-z0-9_.-]+\.jsonl",path) or not path.split("/")[-1].startswith(path.split("/")[1]+"_") or not re.fullmatch(r"[a-f0-9]{40}",sha) or not 0<len(data)<=5_000_000 or blob_sha(data)!=sha:
        raise ValueError("Journal identity or bytes invalid")
    try:
        for line in data.splitlines():
            if not isinstance(json.loads(line),dict):raise ValueError()
    except (ValueError,UnicodeError):raise ValueError("Invalid journal event") from None
def mirror(query,path,sha,data):
    verify_input(path,sha,data)
    chunks=[base64.b64encode(data[i:i+CHUNK]).decode() for i in range(0,len(data),CHUNK)]
    digest=hashlib.sha256(data).hexdigest()
    manifest={"sha256":digest,"byte_count":len(data),"chunk_count":len(chunks),"source_commit":PIN}
    def read_chunks():
        return query("SELECT seq,content FROM journal_chunks WHERE path=? AND git_sha=? ORDER BY seq",[path,sha])
    def read_manifest():
        return query("SELECT sha256,byte_count,chunk_count,source_commit FROM journal_manifests WHERE path=? AND git_sha=?",[path,sha])
    before=read_chunks()
    if any(type(r["seq"]) is not int or not 0<=r["seq"]<len(chunks) or r["content"]!=chunks[r["seq"]] for r in before):raise ValueError("Conflicting archived chunk")
    prev=read_manifest()
    if prev and (prev!=[manifest] or len(before)!=len(chunks)):raise ValueError("Conflicting completed archive")
    present={r["seq"] for r in before}
    for i,chunk in enumerate(chunks):
        if i not in present:query("INSERT INTO journal_chunks(path,git_sha,seq,content) VALUES(?,?,?,?) ON CONFLICT DO NOTHING",[path,sha,i,chunk])
    after=read_chunks()
    if [r["seq"] for r in after]!=list(range(len(chunks))) or b"".join(base64.b64decode(r["content"],validate=True) for r in after)!=data:raise ValueError("Journal readback mismatch")
    if not prev:query("INSERT INTO journal_manifests(path,git_sha,sha256,byte_count,chunk_count,source_commit) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",[path,sha,digest,len(data),len(chunks),PIN])
    if read_manifest()!=[manifest]:raise ValueError("Manifest readback mismatch")
    return len(data)
def request(base,path,token,body=None):
    req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Authorization":"Bearer "+token,"Accept":"application/json","Content-Type":"application/json","User-Agent":"Algobani-Private-Mirror/1.0"})
    try:
        with urllib.request.urlopen(req,timeout=45) as res:return json.load(res)
    except urllib.error.HTTPError as e:raise RuntimeError("Provider HTTP "+str(e.code)) from None
def main():
    gh=os.environ.get("JOURNAL_REPO_TOKEN","");cf=os.environ.get("CLOUDFLARE_API_TOKEN","");acc=os.environ.get("CLOUDFLARE_ACCOUNT_ID","")
    if not gh or not cf or not re.fullmatch(r"[a-fA-F0-9]{32}",acc):raise SystemExit("Missing scoped credentials")
    def github(p):return request("https://api.github.com","/repos/"+REPO+p,gh)
    meta=github("")
    if meta.get("private") is not True or meta.get("full_name","").lower()!=REPO.lower():raise RuntimeError("Source privacy unverified")
    tree=github("/git/trees/"+PIN+"?recursive=1")
    if tree.get("truncated"):raise RuntimeError("Truncated inventory")
    files=[f for f in tree["tree"] if f["type"]=="blob" and f["path"].startswith("journals/") and f["path"].endswith(".jsonl")]
    if len(files)!=24 or sum(f["size"] for f in files)!=603366:raise RuntimeError("Pinned inventory mismatch")
    payloads=[]
    for f in files:
        b=github("/git/blobs/"+f["sha"])
        if b.get("encoding")!="base64":raise RuntimeError("Invalid blob encoding")
        data=base64.b64decode("".join(b["content"].split()),validate=True)
        verify_input(f["path"],f["sha"],data)
        if len(data)!=f["size"]:raise RuntimeError("Blob size mismatch")
        payloads.append((f["path"],f["sha"],data))
    def cloud(p,body=None):
        v=request("https://api.cloudflare.com/client/v4/accounts/"+acc,p,cf,body)
        if not v.get("success"):raise RuntimeError("Cloudflare API rejected request")
        return v["result"]
    matches=[x for x in cloud("/d1/database?name="+DB+"&per_page=100") if x.get("name")==DB]
    if len(matches)>1:raise RuntimeError("Ambiguous database")
    db=matches[0] if matches else cloud("/d1/database",{"name":DB})
    uid=db.get("uuid","")
    if not re.fullmatch(r"[a-fA-F0-9-]{36}",uid):raise RuntimeError("Invalid database identity")
    def query(sql,params=()):
        r=cloud("/d1/database/"+uid+"/query",{"sql":sql,"params":list(params)})
        if len(r)!=1 or not r[0].get("success"):raise RuntimeError("D1 query failed")
        return r[0].get("results",[])
    tables={x["name"] for x in query("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables-{"journal_chunks","journal_manifests","_cf_KV","_cf_METADATA","sqlite_sequence"}:raise RuntimeError("Unexpected staging schema")
    for sql in SCHEMA:query(sql)
    known={(p,s) for p,s,_ in payloads}
    for table in ("journal_chunks","journal_manifests"):
        if any((r["path"],r["git_sha"]) not in known for r in query("SELECT DISTINCT path,git_sha FROM "+table)):raise RuntimeError("Unexpected archive identity")
    total=sum(mirror(query,*row) for row in payloads)
    manifests=query("SELECT path,git_sha,byte_count FROM journal_manifests")
    if len(manifests)!=24 or sum(r["byte_count"] for r in manifests)!=total:raise RuntimeError("Final inventory mismatch")
    print("Verified private D1 journal archive:",len(manifests),"files,",total,"bytes; GitHub retained")
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as out:out.write("Private D1 mirror: 24 files, 603366 bytes, exact byte and checksum readback. GitHub backup retained. No production cutover.\n")
if __name__=="__main__":main()
