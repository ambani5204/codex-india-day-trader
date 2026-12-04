# ALGOBANI Cloudflare staging — CHG-20261204-1450

Free-first migration, no fixed rupee ceiling; paid activation is not automatic. Existing Python runner remains the only executor; one exchange-defined lot per new paper trade. Staging API cannot execute orders, change strategy settings or claim a fill. No fabricated reconciliation.

## One-time owner authorization
Create or sign into https://dash.cloudflare.com/ and stay on Free for staging. Create a dedicated staging D1 database and a workers.dev subdomain. Use Wrangler login directly in a trusted terminal, or configure scoped Workers/D1 credentials through GitHub Actions secrets, never in chat or Git. Cloudflare account authorization is not available through the current connector. No production credentials in the staging Worker.

## Local checks and explicit staging deployment
From repository root:
```sh
node --test cloudflare/control-plane/worker.test.mjs
cd cloudflare/control-plane
npx wrangler@4 login
npx wrangler@4 d1 create algobani-paper-staging
# Replace the placeholder database_id in wrangler.toml locally with the returned ID.
npx wrangler@4 d1 migrations apply DB --local
npx wrangler@4 d1 migrations apply DB --remote
npx wrangler@4 deploy
npx wrangler@4 secret put OWNER_TOKEN
npx wrangler@4 secret put IMPORT_TOKEN
```
Generate distinct random URL-safe tokens with at least 32 bytes entropy; store securely; do not embed in APK. API fails closed until both exist. Temporary staging tokens must be rotated before production, replaced by authenticated owner identity / short-lived session and dedicated workload credentials. No paid subscription needed for this staging test. CLI commands require an authorized account, no automated invocation is claimed.

## Cutover gates
1. Verify schema and authenticated staging endpoints; import verified journal-derived snapshots only with source SHA; compare date/strategy totals and unresolved positions. No zero-filled missing data.
2. Add authenticated mobile session and worker acknowledgement protocol with unique position ID, expiring idempotent commands and verified exit quote/fill. Never execute staged commands automatically. Validate SL/TP and hard risk controls independently; existing position unchanged.
3. Benchmark existing Python Docker engine in a Cloudflare Container (Workers Paid required; owner must enable billing directly), persist state to durable DB/storage before restart. Retain single writer/lease and existing GitHub runner as recovery path. No parallel active execution. Separate research.
4. Verify backup/restore and actual broker data auth, dry-run at one lot, CI and independent reviewer; switch only at flat market boundary after reconciliation. Keep old journals, immutable APKs and source. No live orders.

## Rollback
Before merge/deployment: leave isolated branch/PR inactive. After merge register exact single-parent SHA in ops/rollback_manifest.json and use python scripts/rollback --to CHG-20261204-1450 after rehearsing. Source rollback is not cloud/database rollback. Before future production changes export D1 and verify restore; roll Worker back to last verified deployment and do not delete data. No resources provisioned by this change.
