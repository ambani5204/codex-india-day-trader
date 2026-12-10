# Cloudflare trade data ownership

The engine sends recorded PAPER execution events to the authenticated Worker. D1 stores immutable events and one execution projection per explicit engine/trade identity. Web and Android clients request reports exclusively through the Cloudflare Worker.

The device may retain an offline copy of a Cloudflare response, identified as cached. GitHub files, release assets, relative files and laptop SQLite are not app report sources. The new device cache namespace excludes responses cached under the prior mixed-source implementation.

The engine retains a local durable outbox for delivery recovery. A queued event is acknowledged only after cloud persistence succeeds. Replaying the same immutable event must be idempotent; a changed payload for an existing identity must fail rather than overwrite history. Network failures must not report successful delivery.

## Imported history

The December10 import contains188 completed session-sequence-inferred executions,376 opening/closing events and16 blocked/skipped observations outside trade totals.47 closes have exit typeTRAIL. These47 rows are exits, not intermediate stop adjustments. Intermediate stop history is unavailable from that source and must not be invented. The recorded close sum12262.07 is a historical PAPER observation, not qualified strategy performance. Repeated engine sessions remain distinct unless execution identity proves a replay.

The other D1 tables retain8 daily snapshots and150 intraday snapshots. Their legacy identity and completeness limitations remain visible. D1 import does not by itself connect an app or activate continuous engine delivery.

## Rollout gates

Before deployment: run source tests and rollback rehearsal, export remote D1 and verify a local restore, record current Worker version/bindings, apply only additive migrations, configure an ingestion secret privately, verify authenticated event replay/conflict behavior, and check read endpoints against stored history. Deploy the Android package with a higher versionCode after server compatibility is verified.

Do not run the old engine against the manually canonicalized laptop reporting table: its required order/source-close fields are incompatible with inserting a newly opened trade. Engine initialization must fail clearly or use an explicitly configured writable engine spool with its own original schema. No historical records should be guessed, dropped, or rewritten to bypass this check.

## Restore point for CHG-20261210-0186

Source baseline5f2419e14a9fdbec62ec7246f8ce8dbbd7231bd7 has the same release tree as deployeddb4bf17295ff6c128ccfac9fa79acdd2a4a3d7c4. Before-change Worker version64cfe54a-09f0-4af4-809e-cd6f1f076fd4 serves KV only. A private D1 export was restored locally with integrityok,188trades376events8daily150intraday and no foreign-key errors. ExportSHA2561CFBDBE5DECF44401A9149FE4AB894191731BC0CE9A554E9ADC044711E7D574C. Retain the export and existing runtime assets through rollout; migration rollback must not delete accepted execution events.
