import datetime as dt
import unittest
from unittest.mock import Mock
from india_trader.core import IST
from india_trader.paper_sim import PaperEngine,Quote
from india_trader.manual_paper_exit import position_id,request_manual_exit
class ManualPaperExit(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,4,12,0,tzinfo=IST)
        self.engine=PaperEngine("NFO:NIFTY26DEC25000CE",65,50000,5000,latency_ms=750)
        self.engine.position={"buy_time":(self.now-dt.timedelta(minutes=5)).isoformat(),"buy_price":100,"quantity":65,"stop_price":80,"target_price":130,"entry_spread_pct":0.4}
        self.contract={"symbol":self.engine.symbol,"lot_size":65,"instrument_key":"NSE_FO|TEST"}
        self.reader=Mock()
        self.reader.full_quote.return_value=Quote(self.now,104,105,65,65)
        self.settings={"paper":True,"allow_derivatives":True,"allow_live_orders":False}
        self.command={"kind":"EXIT_POSITION","payload":{"position_id":position_id("session",self.contract["instrument_key"],self.engine)}}
    def call(self):
        return request_manual_exit(command=self.command,session="session",contract=self.contract,engine=self.engine,settings=self.settings,reader=self.reader,now=self.now)
    def test_signal_then_cost_aware_close(self):
        result=self.call();self.assertEqual(result["status"],"EXIT_SIGNALLED_NOT_EXECUTED")
        self.assertFalse(result["executed"]);self.assertIsNotNone(self.engine.position)
        self.assertEqual(self.call()["status"],"PENDING_EXISTING_EXIT")
        tick=self.now+dt.timedelta(seconds=1)
        event=self.engine.process(Quote(tick,104,105,65,65),now=tick,max_age_seconds=20)
        self.assertEqual(event["event"],"PAPER_TRADE_CLOSED");self.assertEqual(event["reason"],"MANUAL_EXIT")
        self.assertTrue(event["simulated"]);self.assertGreater(event["options_charges"],0);self.assertIsNone(self.engine.position)
    def test_insufficient_depth_does_not_close(self):
        self.call();tick=self.now+dt.timedelta(seconds=1)
        event=self.engine.process(Quote(tick,104,105,1,65),now=tick,max_age_seconds=20)
        self.assertEqual(event["event"],"EXIT_UNFILLED");self.assertIsNotNone(self.engine.position)
    def test_wrong_position_and_lot_and_live_fail_closed(self):
        original=self.command["payload"]["position_id"];self.command["payload"]["position_id"]="bad"
        self.assertEqual(self.call()["reason"],"POSITION_MISMATCH")
        self.command["payload"]["position_id"]=original;self.contract["lot_size"]=130
        self.assertEqual(self.call()["reason"],"ONE_LOT_CONTRACT_REQUIRED")
        self.settings["allow_live_orders"]=True
        self.assertEqual(self.call()["reason"],"PAPER_MODE_REQUIRED");self.reader.full_quote.assert_not_called()
    def test_stale_quote_does_not_signal(self):
        self.reader.full_quote.return_value=Quote(self.now-dt.timedelta(seconds=25),104,105,65,65)
        self.assertEqual(self.call()["reason"],"STALE_OR_FUTURE_QUOTE");self.assertIsNone(self.engine.pending)
