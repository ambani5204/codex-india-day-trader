CREATE TABLE IF NOT EXISTS intraday_snapshots(
 session_date TEXT NOT NULL,generated_at INTEGER NOT NULL,observed_at INTEGER NOT NULL,source_sha256 TEXT NOT NULL,report TEXT NOT NULL CHECK(json_valid(report)),
 PRIMARY KEY(session_date,generated_at)
);
CREATE INDEX IF NOT EXISTS intraday_generated ON intraday_snapshots(generated_at);
CREATE TRIGGER IF NOT EXISTS intraday_no_update BEFORE UPDATE ON intraday_snapshots BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS intraday_no_delete BEFORE DELETE ON intraday_snapshots BEGIN SELECT RAISE(ABORT,'archive required'); END;
