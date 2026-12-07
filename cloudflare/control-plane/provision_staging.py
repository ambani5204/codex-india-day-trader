"""Provision only the isolated ALGOBANI staging database. No credential output."""
import json
import os
import pathlib
import re
import urllib.request
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parent
NAME = "algobani-paper-staging"
account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
if not re.fullmatch(r"[a-fA-F0-9]{32}", account) or not token:
    raise SystemExit("Missing or malformed Cloudflare credentials in Actions secrets")
base = "https://api.cloudflare.com/client/v4/accounts/" + account

def api(method, path, body=None):
    request = urllib.request.Request(
        base + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            codes = [str(int(e["code"])) for e in json.load(error).get("errors", [])]
        except Exception:
            codes = []
        raise SystemExit("Cloudflare API failed: HTTP " + str(error.code) + ", codes " + ",".join(codes))
    if not result.get("success"):
        raise SystemExit("Cloudflare API returned unsuccessful status")
    return result["result"]

databases = api("GET", "/d1/database?name=" + NAME + "&per_page=100")
matches = [d for d in databases if d.get("name") == NAME]
if len(matches) > 1:
    raise SystemExit("Ambiguous staging database")
if matches:
    db = matches[0]
    print("Verified named staging D1 database exists")
else:
    db = api("POST", "/d1/database", {"name": NAME})
    print("Created staging D1 database")
db_id = db.get("uuid")
if not isinstance(db_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", db_id):
    raise SystemExit("Invalid D1 database identifier")
result = api("POST", "/d1/database/" + db_id + "/query", {"sql": "SELECT name FROM sqlite_master WHERE type='table'"})
tables = {r["name"] for q in result for r in q.get("results", [])}
allowed = {"daily_snapshots", "paper_commands", "scheduler_observations", "startup_claims", "startup_outcomes", "startup_canary_claims", "startup_canary_outcomes", "intraday_snapshots", "d1_migrations", "sqlite_sequence", "_cf_KV", "_cf_METADATA"}
if tables - allowed:
    raise SystemExit("Unexpected existing staging tables; no migration applied")
if bool(tables & {"daily_snapshots","paper_commands"}) and not {"daily_snapshots","paper_commands"} <= tables:
    raise SystemExit("Partial existing schema; no migration applied")
config = (ROOT/"wrangler.toml").read_text()
assert config.count("REPLACE_WITH_STAGING_D1_ID") == 1
(ROOT/"wrangler.toml").write_text(config.replace("REPLACE_WITH_STAGING_D1_ID", db_id))
print("D1 authentication and schema preflight passed")
