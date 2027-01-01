-- Latest observed price of each OPEN paper trade. Display only: never used for realised results.
-- Rollback: deploy previous Worker, retain this table.
CREATE TABLE IF NOT EXISTS paper_engine_marks (
 trade_id TEXT PRIMARY KEY,
 session_date TEXT NOT NULL,
 observed_at TEXT NOT NULL,
 quote_at TEXT NOT NULL,
 last_price REAL NOT NULL,
 bid REAL NOT NULL,
 unrealized_net REAL NOT NULL,
 paper_only INTEGER NOT NULL CHECK(paper_only=1)
);
CREATE INDEX IF NOT EXISTS paper_marks_day ON paper_engine_marks(session_date);
