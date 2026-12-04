"""Strict staging endpoint smoke test. No token, response body or URL output."""
import json
import os
import re
import time
import urllib.error
import urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def check(endpoint, opener=None):
    opener = opener or urllib.request.build_opener(NoRedirect())
    try:
        request = urllib.request.Request(endpoint, headers={"User-Agent": "Algobani-Staging-Smoke/1.0", "Accept": "application/json"})
        with opener.open(request, timeout=15) as response:
            return False, "unexpected HTTP " + str(response.status)
    except urllib.error.HTTPError as exc:
        if exc.code != 401:
            raw=exc.read(4096).decode("utf-8","replace").lower()
            category="unclassified"
            if exc.headers.get("cf-mitigated","")=="challenge": category="cloudflare challenge"
            elif "error 1010" in raw or "error code: 1010" in raw: category="browser integrity"
            elif "error 1020" in raw or "error code: 1020" in raw: category="access rule"
            elif "cloudflare access" in raw: category="access gateway"
            elif "error 1003" in raw: category="direct IP restriction"
            elif "cloudflare" in raw: category="cloudflare response"
            return False, "unexpected HTTP " + str(exc.code) + " (" + category + ")"
        try:
            parsed = json.loads(exc.read(4096))
        except (ValueError, OSError):
            return False, "HTTP 401 without expected JSON"
        if isinstance(parsed, dict) and parsed.get("error") == "unauthorized":
            return True, "HTTP 401: verified unauthorized"
        return False, "HTTP 401 with unexpected response"
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, "network or DNS error"

def main():
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    url = "https://api.cloudflare.com/client/v4/accounts/" + account + "/workers/subdomain"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = json.load(response)
    sub = data.get("result", {}).get("subdomain", "")
    if not data.get("success") or not re.fullmatch(r"[a-z0-9-]+", sub):
        raise SystemExit("Unable to verify account Workers subdomain")
    script_url="https://api.cloudflare.com/client/v4/accounts/"+account+"/workers/scripts/algobani-paper-staging/subdomain"
    script_req=urllib.request.Request(script_url,headers={"Authorization":"Bearer "+token})
    try:
        with urllib.request.urlopen(script_req,timeout=30) as response:
            settings=json.load(response)
        enabled=settings.get("result",{}).get("enabled")
        print("Script workers.dev route enabled:",enabled if isinstance(enabled,bool) else "unknown",flush=True)
    except urllib.error.HTTPError as exc:
        print("Script route diagnostic HTTP",exc.code,flush=True)
    endpoint = "https://algobani-paper-staging." + sub + ".workers.dev/health"
    for attempt in range(12):
        ok, reason = check(endpoint)
        print("Attempt", attempt+1, reason, flush=True)
        if ok:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
                out.write("Staging Worker denies unauthenticated requests with verified HTTP 401 JSON. Runtime authentication not configured. No production migration.\n")
            return
        if attempt < 11:
            time.sleep(10)
    raise SystemExit("Strict endpoint verification failed; review HTTP classification above")

if __name__ == "__main__":
    main()
