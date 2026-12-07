// Project only reconciled, source-pinned historical records; no network access.
import {readFileSync,writeFileSync} from "node:fs";
import {reconcile} from "./cloudflare_history_preflight.mjs";
import {validateSnapshot} from "../cloudflare/control-plane/src/worker.mjs";
const [input,sha,output]=process.argv.slice(2);
if(!input||!sha||!output)throw Error("Missing import inputs");
const raw=readFileSync(input), summary=reconcile(raw,sha);
if(!summary.ready_for_import)throw Error("Metadata gaps");
const rows=JSON.parse(raw.toString("utf8")).days.map(d=>validateSnapshot({...d,source_sha:sha}));
if(rows.some(d=>!d)||rows.length!==summary.days)throw Error("Projection mismatch");
writeFileSync(output,JSON.stringify({summary,rows}),{mode:0o600});
console.log("Reconciled projection:",summary.days,"dates;",summary.closed,"closed;",summary.unresolved,"unresolved");
