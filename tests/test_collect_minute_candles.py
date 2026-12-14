import datetime as dt
import tempfile
import unittest
from pathlib import Path
from deploy.collect_minute_candles import connect, collect, normalize
from india_trader.core import IST

DAY = dt.date(2026,12,14)
NOW = dt.datetime(2026,12,14,9,17,30,tzinfo=IST)
ROW = ["2026-12-14T09:15:00+05:30",100,105,99,104,0,0]

class API:
    def __init__(self, rows):
        self.rows = rows
    def get(self, path):
        self.path = path
        return {"candles":self.rows}

class TestMinuteArchive(unittest.TestCase):
    def test_unclosed_and_naive(self):
        self.assertIsNone(normalize(["2026-12-14T09:17:00+05:30",*ROW[1:]],NOW,DAY,DAY))
        with self.assertRaises(ValueError):
            normalize(["2026-12-14T09:15:00",*ROW[1:]],NOW,DAY,DAY)
    def test_invalid_prices(self):
        with self.assertRaises(ValueError):
            normalize([ROW[0],100,99,98,104,0,0],NOW,DAY,DAY)
    def test_idempotency_and_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = connect(Path(tmp)/"test.sqlite3")
            try:
                api = API([ROW])
                collect(db,api,"NSE_INDEX|Nifty 50",DAY,NOW)
                self.assertTrue(api.path.endswith("/minutes/1"))
                collect(db,api,"NSE_INDEX|Nifty 50",DAY,NOW)
                api.rows = [[ROW[0],100,106,99,104,0,0]]
                collect(db,api,"NSE_INDEX|Nifty 50",DAY,NOW)
                collect(db,api,"NSE_INDEX|Nifty 50",DAY,NOW)
                self.assertEqual(db.execute("SELECT count(*),max(high) FROM candles").fetchone(),(1,105))
                self.assertEqual(db.execute("SELECT count(*) FROM candle_revisions").fetchone()[0],1)
            finally:
                db.close()
    def test_conflicting_response_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = connect(Path(tmp)/"test.sqlite3")
            try:
                with self.assertRaises(ValueError):
                    collect(db,API([ROW,[ROW[0],100,106,99,104,0,0]]),"TEST",DAY,NOW)
                self.assertEqual(db.execute("SELECT count(*) FROM candles").fetchone()[0],0)
            finally:
                db.close()
if __name__ == "__main__":
    unittest.main()
