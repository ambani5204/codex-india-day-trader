# Authenticated PAPER ingestion and D1 reports (CHG-20261210-0186)

No deployment is performed by this source change. The additive migration must be reviewed/applied by the deployment owner against a verified export before enabling writes. The target binding is `PAPER_DB`, database `algobani-paper-staging`, ID `e5ca82e2-500b-4808-973d-4c6e5ee3d5c0`. Imported and operational tables are unchanged. Existing closed-only `canonical_trades` cannot store OPENs: new native events use `paper_engine_events` plus trigger-maintained `paper_engine_trades`.

## Engine contract

`POST /api/engine/events`, `Authorization: Bearer <dedicated CF_ENGINE_INGEST_TOKEN>`; no generic `AUTH_TOKEN` fallback. Missing secret or D1 binding returns 503; wrong secret returns 401. The engine may use a client-side credential alias, but its value must be the same dedicated ingestion secret. Never place it in an APK or feed.

Envelope: `{"schema_version":1,"events":[...]}`. One to 100 events, maximum 262144 UTF-8 bytes. Every event requires `event_id`, `trade_id`, `engine_instance_id`, `session_id` (string or positive integer, normalized to string), `event_sequence` (contiguous positive integer starting at 1 per trade), `action` (`OPEN`, `SL_UPDATE`, `CLOSE`), `at` (aware ISO timestamp; `ts` alias accepted), `paper_only:true`, `strategy`, `market`, `symbol`, `side` (+1/-1), and positive integer `qty`. IDs are explicit, never inferred. Unknown payload fields are rejected; no raw logs/credentials are retained.

- OPEN: `entry_premium>0`, optional positive `sl`,`tp`.
- SL_UPDATE: positive `new_sl`, optional `old_sl` (must match the persisted current stop).
- CLOSE: `exit_premium>0`, optional `gross_pnl`,`fees`,`net_pnl`,`exit_type`; unknown financials stay null. `fees` accepts a finite numeric total or `{total:...}`. Known charges must be nonnegative; supplied gross/net/charges must agree. Supplied gross must agree with the persisted long-option premium difference times quantity (side is underlying direction, not a short-option multiplier).
- Optional `entry_time` must equal the persisted OPEN timestamp if supplied. Optional `signal_id` cannot contradict a provided OPEN signal ID. Canonical price/quantity/P&L aliases are accepted only when equal.

Timestamp normalization preserves up to nine fractional digits, normalizes UTC, validates calendar dates and offsets, and derives trade dates in IST. An event must not precede the prior event, even within one millisecond. A trade belongs to its OPEN date. No stops after CLOSE, repeated OPEN, changed contract/owner/quantity/side, regressive stop, changed replay, or skipped sequence is accepted. A native event cannot reuse an imported `order_id`.

ACK after the atomic `PAPER_DB.batch` completes:

```json
{"ok":true,"persisted":true,"acknowledged_event_ids":["..."],"source":"CLOUDFLARE_D1","paper_only":true}
```

Exact retries return the same successful ACK with no ledger/projection duplication. Unknown ordering/conflicting replay returns 409 and ACKs none. Validation returns 422; oversized input 413; unavailable schema/storage 503. The entire batch rolls back if any event fails. Engine retries must retain original IDs, sequences and payloads. SQLite triggers enforce admission and projection in the same transaction; immutable ledger UPDATE/DELETE is rejected. This is PAPER data persistence, not an order API.

## Read contract

`GET /feed/data.json[?date=YYYY-MM-DD]`, `daily_history.json`, `archived_history.json`, and `first_goal_report.json` read D1 only. Missing D1/schema fails closed with 503: there is no KV, GitHub or local financial fallback. Legacy feed PUT returns 405. Other former derived feeds return 410 until explicitly implemented from D1. GETs use `Cache-Control: no-store`.

Current canonical days contain `status`, `session_date`, `generated_at`, `day`, `report_day`, schema version 2, `report_revision`, DAY `report_scope`, `trade_records`, timelines and reconciliation metadata. `first_goal_report.json.sessions` contains the same daily views expected by the app. Imported `INFERRED_SESSION_SEQUENCE` identity is preserved; imported realized eligibility is always false, qualified net remains null, and recorded net is separately labeled. A TRAIL exit without actual persisted stop events does not synthesize SL updates. Historical aggregate-only snapshots do not invent closed rows. Historical snapshots remain explicitly legacy/unverified and source-coverage PENDING, retaining their amounts/counts; canonical rows replace snapshots for the same date, without count-based winners or double-counting.

`generated_at` is report generation time, not a heartbeat. `engine_activity_verified` is always false: no heartbeat/lease proof exists. `last_event_at`, when available, comes only from persisted events. OPEN/RUNNING describes a recorded lifecycle, never proof that an engine is active. Audit quarantine is reported as coverage and only marks imported days as recovery; it does not block unrelated valid future native days.

Reads currently scan the small persisted dataset in one eight-query transaction. Timeline grouping is not yet paginated/indexed in application memory; bound pagination and scalable aggregate materialization are required before substantially larger histories. Historical and imported coverage remains PENDING rather than independently reconciled.

## Safety and rollback

Existing operational tables are untouched. Separate `AUTH_TOKEN` now gates legacy manual-exit PUT/DELETE; absent control secret returns 503. Controls are not enabled by this change and no control secret belongs in the public app. Existing control KV data is nonfinancial; it is never read as execution history.

Rollback is to stop ingestion/disable its secret and restore a reviewed D1-capable Worker version while retaining the append-only native tables and events. Do not delete native events or drop operational/import tables. Returning to an old KV-financial Worker would violate the authoritative-path requirement and needs a separate explicit cutover decision. The deployment owner holds export, version/settings snapshot, restore rehearsal, migration application and remote verification.

Offline verification: `node --test tests/test_cloudflare_authoritative_backend.cjs`; `python -B -m unittest tests.test_cloudflare_authoritative_migration`. Setting `ALGOBANI_D1_EXPORT` to the private reviewed export additionally verifies every pre-existing table's row hash is unchanged, integrity is OK and foreign-key checks are empty. No private export/trade records are committed.

## Reset epoch contract

Set both Wrangler vars together at activation:
- PAPER_DATA_EPOCH = CHG-20261211-0190
- PAPER_HISTORY_START = exact fixed UTC timestamp ending Z, selected by parent.

The checked-in vars remain commented until that timestamp is known. Partial or
invalid configuration fails closed with 503. Neither var preserves legacy behavior.
Supported financial feed objects and their days carry data_epoch and history_start.
Empty fenced data.json returns 200 NO_SESSION for today IST, zero known recorded
P&L, empty history and engine_activity_verified=false; D1 errors remain 503.
Explicit dates before the reset IST day return 404.

Authenticated ingestion rejects any pre-cutoff event or declared entry timestamp
with 422 before the atomic batch. Optional envelope data_epoch must match when
supplied; omission does not bypass the timestamp fence. Existing validation,
authentication and execution identity gates remain mandatory.

Reads filter native/imported trade entry/exit times and event times against the
cutoff and require trade dates at or after the reset IST date. Legacy aggregate
snapshots are excluded while fenced because their embedded history lacks reliable
per-execution cutoff proof. This code neither deletes nor exports any database data.
Export, deletion, exact cutoff selection and deployment belong to the parent.

Local rollback: python cloudflare/worker/rollback_reset_epoch.py --to CHG-20261211-0190-WORKER
Audit/backups stay private; do not publish them as Worker assets.

## CHG-20261211-0192 operational heartbeat

POST /api/engine/heartbeat uses Authorization: Bearer CF_ENGINE_INGEST_TOKEN.
Body has exactly schema_version=1, paper_only=true, engine_instance_id,
session_id (positive native integer or identity string), session_date (IST YYYY-MM-DD),
observed_at (aware timestamp), status (RUNNING|COMPLETE|RECOVERY_REQUIRED),
phase (WARMING_UP|SCANNING|STOPPED|DATA_UNAVAILABLE), last_candle_at
({NIFTY: aware timestamp|null, SENSEX: aware timestamp|null}), data_healthy (boolean).
Non-running status requires STOPPED; RUNNING cannot use STOPPED. Unknown fields fail.
Observed time must be current IST day, not future, at most 90 seconds old and
at/after PAPER_HISTORY_START. Candles cannot be future, later than observed_at,
or before reset. Null/stale candles may record operational failure evidence.

Success acknowledgement: {ok:true,persisted:true,paper_only:true,heartbeat_at,
heartbeat_received_at,engine_instance_id,session_id}. Timestamp values are UTC;
heartbeat_at is normalized observed_at; heartbeat_received_at is server time.
D1 monotonic upsert keys engine/session; duplicate/out-of-order observations or
session-date reuse return 409 with persisted=false. Validation returns 422;
unauthorized returns 401; missing binding/token or failed persistence returns 503.

Only today's data.json may annotate activity. Verification requires both observed
and received ages 0..90 seconds, both candle ages 300..600 seconds (closed 5-minute
bars), RUNNING, WARMING_UP or SCANNING, data_healthy=true and no competing fresh
RUNNING identity. Latest received valid today's observation wins; simultaneous
fresh RUNNING engine/session identities set heartbeat_conflict=true and fail closed.
Explicit historical dates and history feeds never claim current activity.

Fields: engine_activity_verified, engine_phase, heartbeat_at,
heartbeat_received_at, heartbeat_status, heartbeat_read_status (OK|UNAVAILABLE),
heartbeat_conflict, heartbeat_fresh, heartbeat_engine_instance_id,
heartbeat_session_id, last_candle_at, data_healthy (last four present with evidence).
Missing/failed heartbeat reads never establish activity; unavailable is explicit.
A known heartbeat session can create an empty canonical today report without trades.
Verified warmup/scanning yields RUNNING; fresh completion yields COMPLETE; stale or
unhealthy known sessions yield STATUS_UNCONFIRMED. RECOVERY_REQUIRED financial
warnings always retain priority. Financial records and eligibility are unchanged.

Apply additive migration 0003 before activating this Worker (parent responsibility).
Rollback CHG-20261211-0192: restore prior Worker source and redeploy that version;
retain paper_engine_heartbeats and its records. Never drop/delete financial data.


## Explicit historical recovery (migration 0004)

Apply the additive migration before deploying this reader; missing tables fail closed.
`paper_recovery_runs(run_id TEXT PRIMARY KEY, manifest_sha256 TEXT, status TEXT,
source_dates_json TEXT, trade_count INTEGER, event_count INTEGER, created_at INTEGER)`
contains an source-evidence-checked lowercase SHA256 manifest and JSON date array.
Runs start STAGED and move only STAGED -> ACTIVE -> REVERSED or STAGED -> REVERSED; no reactivation or
status no-op UPDATE. An idempotent importer must read and skip an already matching
ACTIVE run, reject changed identity/payload and never INSERT OR REPLACE.

`paper_recovery_trades(trade_id TEXT PRIMARY KEY, run_id TEXT, trade_date TEXT,
record_json TEXT)` stores the imported TradeReport. `paper_recovery_events(event_id
TEXT PRIMARY KEY, run_id TEXT, trade_id TEXT, event_sequence INTEGER, action TEXT,
at TEXT, source_hash TEXT, payload_json TEXT)` has unique (trade_id,event_sequence)
and a composite run/trade FK. Enable foreign keys in local verification. JSON must
be objects, event source hashes lowercase SHA256; timestamps must be aware and
validated by the reader. Trades/events are immutable and insertable only in STAGED.
Activation requires declared counts to match. Reader independently validates counts,
record identities/types, date membership, ordered OPEN/[SL_UPDATE]/CLOSE lifecycle,
financial components and optional normalized event aliases. Nested original audit
payload is retained but is not authoritative identity. Missing intermediate stops
are never invented. OPEN records require null exit and realized accounting fields.

Only ACTIVE complete valid runs are read. Corrupt ACTIVE data returns 503, not
partial history. Manifest/source hashes are format checked; the reader cannot
recompute a source archive manifest from stored records. The importer owns source
verification and native-source equivalence exclusion. Worker rejects recovered
trade-ID collisions with native or legacy imports, including fenced-out identities.
Recovered records always have inferred imported provenance and are never eligible
native P&L. Explicit pre-reset dates require a readable recovered day; native reset
and ingestion guards remain unchanged. Dates are not limited to Dec 9 onward:
manifest source dates explicitly admit earlier decoded journal evidence too.

Rollback deactivates admission with ACTIVE -> REVERSED, retaining evidence and
all native financial/outbox/heartbeat state. Register and rehearse the operational
CHG rollback separately; source rollback alone does not reverse cloud state.


Additional admission guards: source date headers contain unique valid calendar dates;
staged records must match their table trade ID and approved date. ACTIVE transitions
recheck counts, record identity/date membership and aware event date/run/trade linkage.
Reader additionally checks gross premium arithmetic to 0.011 and last observed stop
against a non-null reported current stop. It rejects native original-source-ID and
same strategy/market/symbol/quantity/entry-premium/entry-time economic collisions.
Historical imports remain not independently execution-reconciled or qualified.
Exact SQL reruns must use INSERT SELECT WHERE NOT EXISTS with every immutable field
matching (status excluded from replay matching), then UPDATE only WHERE status='STAGED'.
Do not use INSERT OR IGNORE as a replay mechanism; identity guards intentionally abort.
