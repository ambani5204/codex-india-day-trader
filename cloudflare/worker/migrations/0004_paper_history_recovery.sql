-- Explicit imported-history admission; native tables and reset guards unchanged.
CREATE TABLE paper_recovery_runs (
 run_id TEXT PRIMARY KEY NOT NULL,
 manifest_sha256 TEXT NOT NULL CHECK(length(manifest_sha256)=64 AND manifest_sha256 NOT GLOB '*[^0-9a-f]*'),
 status TEXT NOT NULL CHECK(status IN ('STAGED','ACTIVE','REVERSED')),
 source_dates_json TEXT NOT NULL CHECK(json_valid(source_dates_json) AND json_type(source_dates_json)='array'),
 trade_count INTEGER NOT NULL CHECK(typeof(trade_count)='integer' AND trade_count>=0),
 event_count INTEGER NOT NULL CHECK(typeof(event_count)='integer' AND event_count>=0),
 created_at INTEGER NOT NULL DEFAULT(unixepoch())
);
CREATE TABLE paper_recovery_trades (
 trade_id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES paper_recovery_runs(run_id),
 trade_date TEXT NOT NULL,
 record_json TEXT NOT NULL CHECK(json_valid(record_json) AND json_type(record_json)='object'),
 UNIQUE(run_id,trade_id)
);
CREATE TABLE paper_recovery_events (
 event_id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL REFERENCES paper_recovery_runs(run_id),
 trade_id TEXT NOT NULL REFERENCES paper_recovery_trades(trade_id),
 event_sequence INTEGER NOT NULL CHECK(typeof(event_sequence)='integer' AND event_sequence>0),
 action TEXT NOT NULL CHECK(action IN ('OPEN','SL_UPDATE','CLOSE')), at TEXT NOT NULL,
 source_hash TEXT NOT NULL CHECK(length(source_hash)=64 AND source_hash NOT GLOB '*[^0-9a-f]*'),
 payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND json_type(payload_json)='object'),
 UNIQUE(trade_id,event_sequence),
 FOREIGN KEY(run_id,trade_id) REFERENCES paper_recovery_trades(run_id,trade_id)
);
CREATE TRIGGER paper_recovery_run_insert BEFORE INSERT ON paper_recovery_runs BEGIN
 SELECT RAISE(ABORT,'RECOVERY_IDENTITY_EXISTS') WHERE EXISTS(SELECT 1 FROM paper_recovery_runs WHERE run_id=NEW.run_id);
 SELECT RAISE(ABORT,'RECOVERY_STAGE_REQUIRED') WHERE NEW.status!='STAGED';
 SELECT RAISE(ABORT,'RECOVERY_DATES_INVALID') WHERE EXISTS(SELECT 1 FROM json_each(NEW.source_dates_json) WHERE type!='text' OR value NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(value,'+0 days') IS NOT value) OR (SELECT count(*) FROM json_each(NEW.source_dates_json))!=(SELECT count(DISTINCT value) FROM json_each(NEW.source_dates_json));
END;
CREATE TRIGGER paper_recovery_run_update BEFORE UPDATE ON paper_recovery_runs BEGIN
 SELECT RAISE(ABORT,'RECOVERY_RUN_IMMUTABLE') WHERE NEW.run_id IS NOT OLD.run_id OR NEW.manifest_sha256 IS NOT OLD.manifest_sha256 OR NEW.source_dates_json IS NOT OLD.source_dates_json OR NEW.trade_count IS NOT OLD.trade_count OR NEW.event_count IS NOT OLD.event_count OR NEW.created_at IS NOT OLD.created_at;
 SELECT RAISE(ABORT,'RECOVERY_STATUS_TRANSITION') WHERE NOT (OLD.status='STAGED' AND NEW.status IN ('ACTIVE','REVERSED') OR OLD.status='ACTIVE' AND NEW.status='REVERSED');
 SELECT RAISE(ABORT,'RECOVERY_COUNT_MISMATCH') WHERE NEW.status='ACTIVE' AND (NEW.trade_count!=(SELECT count(*) FROM paper_recovery_trades WHERE run_id=NEW.run_id) OR NEW.event_count!=(SELECT count(*) FROM paper_recovery_events WHERE run_id=NEW.run_id));
 SELECT RAISE(ABORT,'RECOVERY_RECORD_INVALID') WHERE NEW.status='ACTIVE' AND EXISTS(
  SELECT 1 FROM paper_recovery_trades t WHERE t.run_id=NEW.run_id AND
  (json_type(t.record_json,'$.trade_id') IS NOT 'text' OR json_extract(t.record_json,'$.trade_id') IS NOT t.trade_id
   OR NOT EXISTS(SELECT 1 FROM json_each(NEW.source_dates_json) WHERE type='text' AND value=t.trade_date)));
 SELECT RAISE(ABORT,'RECOVERY_EVENT_INVALID') WHERE NEW.status='ACTIVE' AND EXISTS(
  SELECT 1 FROM paper_recovery_events e LEFT JOIN paper_recovery_trades t ON t.trade_id=e.trade_id AND t.run_id=e.run_id
  WHERE e.run_id=NEW.run_id AND (t.trade_id IS NULL OR julianday(e.at) IS NULL OR substr(e.at,11,1)!='T'
   OR NOT (substr(e.at,-1)='Z' OR substr(e.at,-6,1) IN ('+','-') AND substr(e.at,-3,1)=':')
   OR date(e.at,'+330 minutes') IS NOT t.trade_date));
END;
CREATE TRIGGER paper_recovery_runs_no_delete BEFORE DELETE ON paper_recovery_runs BEGIN SELECT RAISE(ABORT,'RECOVERY_IMMUTABLE'); END;
CREATE TRIGGER paper_recovery_trades_stage BEFORE INSERT ON paper_recovery_trades BEGIN
 SELECT RAISE(ABORT,'RECOVERY_RECORD_INVALID') WHERE json_type(NEW.record_json,'$.trade_id') IS NOT 'text' OR json_extract(NEW.record_json,'$.trade_id') IS NOT NEW.trade_id;
 SELECT RAISE(ABORT,'RECOVERY_DATE_NOT_ADMITTED') WHERE NOT EXISTS(SELECT 1 FROM paper_recovery_runs r,json_each(r.source_dates_json) d WHERE r.run_id=NEW.run_id AND d.type='text' AND d.value=NEW.trade_date);
 SELECT RAISE(ABORT,'RECOVERY_STAGE_REQUIRED') WHERE NOT EXISTS(SELECT 1 FROM paper_recovery_runs WHERE run_id=NEW.run_id AND status='STAGED'); END;
CREATE TRIGGER paper_recovery_trades_no_update BEFORE UPDATE ON paper_recovery_trades BEGIN SELECT RAISE(ABORT,'RECOVERY_IMMUTABLE'); END;
CREATE TRIGGER paper_recovery_trades_no_delete BEFORE DELETE ON paper_recovery_trades BEGIN SELECT RAISE(ABORT,'RECOVERY_IMMUTABLE'); END;
CREATE TRIGGER paper_recovery_events_stage BEFORE INSERT ON paper_recovery_events BEGIN SELECT RAISE(ABORT,'RECOVERY_STAGE_REQUIRED') WHERE NOT EXISTS(SELECT 1 FROM paper_recovery_runs WHERE run_id=NEW.run_id AND status='STAGED'); END;
CREATE TRIGGER paper_recovery_events_no_update BEFORE UPDATE ON paper_recovery_events BEGIN SELECT RAISE(ABORT,'RECOVERY_IMMUTABLE'); END;
CREATE TRIGGER paper_recovery_events_no_delete BEFORE DELETE ON paper_recovery_events BEGIN SELECT RAISE(ABORT,'RECOVERY_IMMUTABLE'); END;
CREATE TRIGGER paper_recovery_trades_identity BEFORE INSERT ON paper_recovery_trades BEGIN SELECT RAISE(ABORT,'RECOVERY_IDENTITY_EXISTS') WHERE EXISTS(SELECT 1 FROM paper_recovery_trades WHERE trade_id=NEW.trade_id); END;
CREATE TRIGGER paper_recovery_events_identity BEFORE INSERT ON paper_recovery_events BEGIN SELECT RAISE(ABORT,'RECOVERY_IDENTITY_EXISTS') WHERE EXISTS(SELECT 1 FROM paper_recovery_events WHERE event_id=NEW.event_id); END;
