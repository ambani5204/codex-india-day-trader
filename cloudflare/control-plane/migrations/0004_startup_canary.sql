CREATE TABLE IF NOT EXISTS startup_canary_claims(test_date TEXT PRIMARY KEY,claimed_at INTEGER NOT NULL,guard_sha TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS startup_canary_outcomes(test_date TEXT PRIMARY KEY,recorded_at INTEGER NOT NULL,outcome TEXT NOT NULL,http_status INTEGER,FOREIGN KEY(test_date) REFERENCES startup_canary_claims(test_date));
CREATE TRIGGER IF NOT EXISTS canary_claims_no_update BEFORE UPDATE ON startup_canary_claims BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS canary_claims_no_delete BEFORE DELETE ON startup_canary_claims BEGIN SELECT RAISE(ABORT,'archive required'); END;
CREATE TRIGGER IF NOT EXISTS canary_outcomes_no_update BEFORE UPDATE ON startup_canary_outcomes BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS canary_outcomes_no_delete BEFORE DELETE ON startup_canary_outcomes BEGIN SELECT RAISE(ABORT,'archive required'); END;