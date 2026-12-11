
-- Additive operational evidence only. Rollback: deploy previous Worker, retain this table.
CREATE TABLE IF NOT EXISTS paper_engine_heartbeats (
 engine_instance_id TEXT NOT NULL,
 session_id TEXT NOT NULL,
 session_date TEXT NOT NULL,
 observed_at TEXT NOT NULL,
 received_at TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('RUNNING','COMPLETE','RECOVERY_REQUIRED')),
 phase TEXT NOT NULL CHECK(phase IN ('WARMING_UP','SCANNING','STOPPED','DATA_UNAVAILABLE')),
 nifty_candle_at TEXT,
 sensex_candle_at TEXT,
 data_healthy INTEGER NOT NULL CHECK(data_healthy IN (0,1)),
 paper_only INTEGER NOT NULL CHECK(paper_only=1),
 PRIMARY KEY(engine_instance_id,session_id)
);
CREATE INDEX IF NOT EXISTS paper_heartbeat_today ON paper_engine_heartbeats(session_date,received_at DESC);
