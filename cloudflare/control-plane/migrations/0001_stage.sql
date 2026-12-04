-- Isolated staging schema. Append-only, no trading execution.
CREATE TABLE IF NOT EXISTS daily_snapshots (
  id INTEGER PRIMARY KEY,
  session_date TEXT NOT NULL CHECK(length(session_date)=10),
  source_sha TEXT NOT NULL CHECK(length(source_sha)=40),
  report TEXT NOT NULL CHECK(json_valid(report)),
  created_at INTEGER NOT NULL DEFAULT (unixepoch()),
  UNIQUE(session_date,source_sha)
);
CREATE INDEX IF NOT EXISTS snapshot_date ON daily_snapshots(session_date,id);
CREATE TABLE IF NOT EXISTS paper_commands (
  id TEXT PRIMARY KEY NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('EXIT_POSITION','UPDATE_STRATEGY_SETTINGS')),
  payload TEXT NOT NULL CHECK(json_valid(payload)),
  created_at INTEGER NOT NULL DEFAULT (unixepoch()),
  status TEXT NOT NULL DEFAULT 'STAGED' CHECK(status='STAGED'),
  CHECK(json_extract(payload,'$.lots') IS NULL OR (json_type(payload,'$.lots')='integer' AND json_extract(payload,'$.lots')=1))
);
CREATE TRIGGER IF NOT EXISTS snapshot_no_update BEFORE UPDATE ON daily_snapshots BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS snapshot_no_delete BEFORE DELETE ON daily_snapshots BEGIN SELECT RAISE(ABORT,'archive required'); END;
CREATE TRIGGER IF NOT EXISTS command_no_update BEFORE UPDATE ON paper_commands BEGIN SELECT RAISE(ABORT,'staging only'); END;
CREATE TRIGGER IF NOT EXISTS command_no_delete BEFORE DELETE ON paper_commands BEGIN SELECT RAISE(ABORT,'archive required'); END;
