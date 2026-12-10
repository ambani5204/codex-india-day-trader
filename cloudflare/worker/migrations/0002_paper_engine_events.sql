-- Additive only: imported inference and existing operational tables stay intact.
CREATE TABLE IF NOT EXISTS paper_engine_trades (
 trade_id TEXT PRIMARY KEY NOT NULL, trade_date TEXT NOT NULL,
 engine_instance_id TEXT NOT NULL, session_id TEXT NOT NULL,
 strategy TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL,
 side INTEGER NOT NULL CHECK(side IN (-1,1)), qty INTEGER NOT NULL CHECK(qty>0),
 entry_price REAL NOT NULL CHECK(entry_price>0), entry_at TEXT NOT NULL, entry_ms INTEGER NOT NULL,
 current_sl REAL, target REAL, status TEXT NOT NULL CHECK(status IN ('OPEN','CLOSED')),
 exit_price REAL, exit_at TEXT, exit_reason TEXT, gross_pnl REAL, fees REAL, net_pnl REAL,
 last_sequence INTEGER NOT NULL, last_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_engine_events (
 event_id TEXT PRIMARY KEY NOT NULL, trade_id TEXT NOT NULL,
 event_sequence INTEGER NOT NULL CHECK(event_sequence>0),
 action TEXT NOT NULL CHECK(action IN ('OPEN','SL_UPDATE','CLOSE')),
 at TEXT NOT NULL, at_ms INTEGER NOT NULL, trade_date TEXT NOT NULL,
 engine_instance_id TEXT NOT NULL, session_id TEXT NOT NULL,
 strategy TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL,
 side INTEGER NOT NULL CHECK(side IN (-1,1)), qty INTEGER NOT NULL CHECK(qty>0),
 entry_price REAL, entry_time TEXT, exit_price REAL, sl REAL, tp REAL, old_sl REAL, new_sl REAL,
 gross_pnl REAL, fees REAL, net_pnl REAL, exit_reason TEXT,
 paper_only INTEGER NOT NULL CHECK(paper_only=1),
 fingerprint TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload)),
 received_at INTEGER NOT NULL DEFAULT(unixepoch()), UNIQUE(trade_id,event_sequence)
);
CREATE INDEX IF NOT EXISTS paper_engine_trade_date ON paper_engine_trades(trade_date);
CREATE INDEX IF NOT EXISTS paper_engine_event_trade ON paper_engine_events(trade_id,event_sequence);
CREATE TRIGGER IF NOT EXISTS paper_event_admission BEFORE INSERT ON paper_engine_events BEGIN
 SELECT RAISE(IGNORE) WHERE EXISTS(SELECT 1 FROM paper_engine_events WHERE event_id=NEW.event_id AND fingerprint=NEW.fingerprint);
 SELECT RAISE(ABORT,'EVENT_REPLAY_CONFLICT') WHERE EXISTS(SELECT 1 FROM paper_engine_events WHERE event_id=NEW.event_id);
 SELECT RAISE(ABORT,'IMPORTED_IDENTITY_COLLISION') WHERE EXISTS(SELECT 1 FROM canonical_trades WHERE order_id=NEW.trade_id);
 SELECT RAISE(ABORT,'OPEN_REQUIRED') WHERE NOT EXISTS(SELECT 1 FROM paper_engine_trades WHERE trade_id=NEW.trade_id) AND (NEW.action!='OPEN' OR NEW.event_sequence!=1);
 SELECT RAISE(ABORT,'ENTRY_REQUIRED') WHERE NEW.action='OPEN' AND (NEW.entry_price IS NULL OR NEW.entry_price<=0);
 SELECT RAISE(ABORT,'SEQUENCE_CONFLICT') WHERE EXISTS(SELECT 1 FROM paper_engine_trades WHERE trade_id=NEW.trade_id AND (NEW.action='OPEN' OR NEW.event_sequence!=last_sequence+1 OR status='CLOSED' OR NEW.at_ms<last_ms OR NEW.at<(SELECT at FROM paper_engine_events WHERE trade_id=NEW.trade_id ORDER BY event_sequence DESC LIMIT 1)));
 SELECT RAISE(ABORT,'IDENTITY_CONFLICT') WHERE EXISTS(SELECT 1 FROM paper_engine_trades WHERE trade_id=NEW.trade_id AND
   (engine_instance_id!=NEW.engine_instance_id OR session_id!=NEW.session_id OR strategy!=NEW.strategy OR market!=NEW.market OR symbol!=NEW.symbol OR side!=NEW.side OR qty!=NEW.qty OR (NEW.entry_price IS NOT NULL AND entry_price!=NEW.entry_price) OR (NEW.entry_time IS NOT NULL AND entry_at!=NEW.entry_time)));
 SELECT RAISE(ABORT,'IDENTITY_CONFLICT') WHERE EXISTS(SELECT 1 FROM paper_engine_events WHERE trade_id=NEW.trade_id AND action='OPEN' AND json_extract(payload,'$.signal_id') IS NOT NULL AND json_extract(NEW.payload,'$.signal_id') IS NOT NULL AND json_extract(payload,'$.signal_id')!=json_extract(NEW.payload,'$.signal_id'));
 SELECT RAISE(ABORT,'STOP_CONFLICT') WHERE NEW.action='SL_UPDATE' AND
   (NEW.new_sl IS NULL OR NEW.new_sl<=0 OR EXISTS(SELECT 1 FROM paper_engine_trades WHERE trade_id=NEW.trade_id AND ((current_sl IS NOT NULL AND NEW.new_sl<current_sl) OR (NEW.old_sl IS NOT NULL AND (current_sl IS NULL OR NEW.old_sl!=current_sl)))));
 SELECT RAISE(ABORT,'EXIT_REQUIRED') WHERE NEW.action='CLOSE' AND (NEW.exit_price IS NULL OR NEW.exit_price<=0);
 SELECT RAISE(ABORT,'COST_CONFLICT') WHERE NEW.fees<0 OR (NEW.gross_pnl IS NOT NULL AND NEW.fees IS NOT NULL AND NEW.net_pnl IS NOT NULL AND abs(NEW.gross_pnl-NEW.fees-NEW.net_pnl)>0.011);
 SELECT RAISE(ABORT,'GROSS_CONFLICT') WHERE NEW.action='CLOSE' AND NEW.gross_pnl IS NOT NULL AND EXISTS(SELECT 1 FROM paper_engine_trades WHERE trade_id=NEW.trade_id AND abs(NEW.gross_pnl-(NEW.exit_price-entry_price)*qty)>0.011);
END;
CREATE TRIGGER IF NOT EXISTS paper_event_projection AFTER INSERT ON paper_engine_events BEGIN
 INSERT INTO paper_engine_trades(trade_id,trade_date,engine_instance_id,session_id,strategy,market,symbol,side,qty,entry_price,entry_at,entry_ms,current_sl,target,status,last_sequence,last_ms)
 SELECT NEW.trade_id,NEW.trade_date,NEW.engine_instance_id,NEW.session_id,NEW.strategy,NEW.market,NEW.symbol,NEW.side,NEW.qty,NEW.entry_price,NEW.at,NEW.at_ms,NEW.sl,NEW.tp,'OPEN',NEW.event_sequence,NEW.at_ms WHERE NEW.action='OPEN';
 UPDATE paper_engine_trades SET current_sl=CASE WHEN NEW.action='SL_UPDATE' THEN NEW.new_sl ELSE current_sl END,
  status=CASE WHEN NEW.action='CLOSE' THEN 'CLOSED' ELSE status END,
  exit_price=CASE WHEN NEW.action='CLOSE' THEN NEW.exit_price ELSE exit_price END,
  exit_at=CASE WHEN NEW.action='CLOSE' THEN NEW.at ELSE exit_at END,
  exit_reason=CASE WHEN NEW.action='CLOSE' THEN NEW.exit_reason ELSE exit_reason END,
  gross_pnl=CASE WHEN NEW.action='CLOSE' THEN NEW.gross_pnl ELSE gross_pnl END,
  fees=CASE WHEN NEW.action='CLOSE' THEN NEW.fees ELSE fees END,
  net_pnl=CASE WHEN NEW.action='CLOSE' THEN NEW.net_pnl ELSE net_pnl END,
  last_sequence=NEW.event_sequence,last_ms=NEW.at_ms WHERE trade_id=NEW.trade_id AND NEW.action!='OPEN';
END;
CREATE TRIGGER IF NOT EXISTS paper_events_no_update BEFORE UPDATE ON paper_engine_events BEGIN SELECT RAISE(ABORT,'IMMUTABLE_EVENT'); END;
CREATE TRIGGER IF NOT EXISTS paper_events_no_delete BEFORE DELETE ON paper_engine_events BEGIN SELECT RAISE(ABORT,'IMMUTABLE_EVENT'); END;
