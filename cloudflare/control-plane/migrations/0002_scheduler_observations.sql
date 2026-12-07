-- Append-only independent observation records; no order or position writes.
CREATE TABLE IF NOT EXISTS scheduler_observations (
 scheduled_at INTEGER PRIMARY KEY, observed_at INTEGER NOT NULL, market_date TEXT NOT NULL,
 status TEXT NOT NULL, workflow_status TEXT, feed_date TEXT, feed_age_seconds INTEGER
);
CREATE TRIGGER IF NOT EXISTS scheduler_no_update BEFORE UPDATE ON scheduler_observations BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS scheduler_no_delete BEFORE DELETE ON scheduler_observations BEGIN SELECT RAISE(ABORT,'archive required'); END;
