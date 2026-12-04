// Read-only preflight for the approved paper archive; does not contact Cloudflare.
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {pathToFileURL} from "node:url";
import {validateSnapshot} from "../cloudflare/control-plane/src/worker.mjs";

export function reconcile(raw, expectedSha) {
  const sha=createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex");
  if(sha!==expectedSha)throw Error("Archive Git blob hash mismatch");
  const archive=JSON.parse(raw.toString("utf8"));
  if(!Array.isArray(archive.days)||!archive.days.length)throw Error("No archived dates");
  const seen=new Set(), result={source_sha:sha,days:0,closed:0,net_pnl:0,unresolved:0,metadata_gaps:0};
  for(const d of archive.days){
    if(seen.has(d.date))throw Error("Duplicate date");
    seen.add(d.date);
    const u=d.unresolved_positions??[];
    const staged=validateSnapshot({...d,source_sha:sha});
    if(!staged||staged.trades!==d.trades||staged.unresolved_positions.length!==u.length||
       (d.opened_trades!==undefined&&d.opened_trades!==staged.opened_trades))
      throw Error("Unreconciled historical snapshot");
    const src=new Map((d.strategies??[]).map(s=>[s.name,s]));
    if(src.size!==staged.strategies.length)throw Error("Strategy count mismatch");
    for(const g of staged.strategies){
      const s=src.get(g.name);
      if(!s||s.trades!==g.trades||s.wins!==g.wins||Math.abs(s.pnl-g.pnl)>.011)
        throw Error("Strategy reconciliation failure");
    }
    for(let i=0;i<u.length;i++){
      for(const k of ["time","sl","tp"]){
        if(u[i][k]!=null && u[i][k]!==staged.unresolved_positions[i][k])result.metadata_gaps++;
      }
    }
    result.days++;result.closed+=d.trades;result.net_pnl+=d.net_pnl;result.unresolved+=u.length;
  }
  result.net_pnl=Math.round(result.net_pnl*100)/100;
  return {...result,ready_for_import:result.metadata_gaps===0};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const [path,sha]=process.argv.slice(2);
  if(!path||!sha)throw Error("Usage: node deploy/cloudflare_history_preflight.mjs archive.json git-blob-sha");
  console.log(JSON.stringify(reconcile(readFileSync(path),sha)));
}
