CREATE TABLE IF NOT EXISTS startup_claims (
 market_date TEXT PRIMARY KEY NOT NULL, claimed_at INTEGER NOT NULL, guard_sha TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS startup_outcomes (
 market_date TEXT PRIMARY KEY NOT NULL, recorded_at INTEGER NOT NULL, outcome TEXT NOT NULL, http_status INTEGER,
 FOREIGN KEY(market_date) REFERENCES startup_claims(market_date)
);
CREATE TRIGGER IF NOT EXISTS startup_claims_no_update BEFORE UPDATE ON startup_claims BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS startup_claims_no_delete BEFORE DELETE ON startup_claims BEGIN SELECT RAISE(ABORT,'archive required'); END;
CREATE TRIGGER IF NOT EXISTS startup_outcomes_no_update BEFORE UPDATE ON startup_outcomes BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS startup_outcomes_no_delete BEFORE DELETE ON startup_outcomes BEGIN SELECT RAISE(ABORT,'archive required'); END;
