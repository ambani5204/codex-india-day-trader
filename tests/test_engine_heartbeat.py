import datetime as dt
import http.client
import json
import threading
import unittest
from unittest.mock import Mock, patch

from india_trader.core import IST, Bar
from india_trader.data_hub import MarketDataHub
from india_trader.engine_outbox import EngineTransport, TransportError
from india_trader.live_publisher import LivePublisher
from india_trader.session_runner import SessionRunner
from india_trader.upstox import _json_request, UpstoxError


class EngineHeartbeatTests(unittest.TestCase):
    def test_broker_disconnect_is_sanitized_and_retryable(self):
        for error in (http.client.RemoteDisconnected('private-body'), ConnectionResetError('private-body')):
            with self.subTest(error=type(error).__name__), patch('india_trader.upstox.urlopen', side_effect=error):
                with self.assertRaises(UpstoxError) as caught:
                    _json_request('https://example.invalid', 'private-token')
                self.assertNotIn('private', str(caught.exception))

    def test_hub_recovers_after_transient_fetch_failure(self):
        api=Mock();db=Mock()
        hub=MarketDataHub(api,db,1,markets=('NIFTY',),poll_interval=0)
        now=dt.datetime.now(IST)
        bar=Bar(now-dt.timedelta(minutes=6),1,2,1,2,10)
        calls=[]
        def candles(key):
            calls.append(key)
            if len(calls)==1:raise UpstoxError('temporary connection loss')
            hub._stop.set()
            return [bar]
        api.candles.side_effect=candles
        hub._fetch_loop()
        self.assertEqual(len(calls),2)
        db.record_event.assert_called_once()
        db.upsert_candles.assert_called_once()
        self.assertEqual(hub.bars('NIFTY'),[bar])
        self.assertEqual(hub._consecutive_errors['NIFTY'],0)

    def test_health_requires_live_thread_current_fetch_and_all_markets(self):
        hub=MarketDataHub(Mock(),Mock(),1)
        now=dt.datetime.now(IST)
        hub._thread=Mock();hub._thread.is_alive.return_value=True
        for market in hub.markets:
            hub._last_success[market]=now
            hub._last_bar_time[market]=now-dt.timedelta(minutes=6)
        self.assertTrue(hub.health_snapshot(now)['data_healthy'])
        hub._last_success['SENSEX']=now-dt.timedelta(seconds=46)
        self.assertFalse(hub.health_snapshot(now)['data_healthy'])
        hub._last_success['SENSEX']=now
        hub._thread.is_alive.return_value=False
        self.assertFalse(hub.health_snapshot(now)['data_healthy'])
        hub._thread.is_alive.return_value=True
        hub._consecutive_errors['NIFTY']=1
        self.assertFalse(hub.health_snapshot(now)['data_healthy'])

    def test_publisher_heartbeat_independent_of_trades_throttled_and_bounded(self):
        transport=Mock();heartbeat=Mock(return_value={'status':'RUNNING'})
        publisher=LivePublisher(Mock(),'2026-12-11',transport=transport,heartbeat=heartbeat)
        with patch('india_trader.live_publisher.time.monotonic',return_value=100):
            publisher._do_heartbeat();publisher._do_heartbeat()
            self.assertEqual(transport.send_heartbeat.call_count,1)
            publisher._do_heartbeat(force=True)
        self.assertEqual(transport.send_heartbeat.call_count,2)
        transport.send_heartbeat.side_effect=RuntimeError('private')
        publisher._do_heartbeat(force=True)
        self.assertEqual(publisher.stats['heartbeat_errors'],1)
        publisher.outbox.deliver.assert_not_called()

    def test_session_phase_tracks_real_hub_health_and_shutdown(self):
        runner=SessionRunner();runner.session_id=2;runner.hub=Mock()
        snapshot={'data_healthy':True,'warming_up':True,'last_candle_at':{'NIFTY':None,'SENSEX':None}}
        runner.hub.health_snapshot.return_value=snapshot
        self.assertEqual(runner._heartbeat()['phase'],'WARMING_UP')
        snapshot['warming_up']=False
        self.assertEqual(runner._heartbeat()['phase'],'SCANNING')
        snapshot['data_healthy']=False
        self.assertEqual(runner._heartbeat()['phase'],'DATA_UNAVAILABLE')
        runner._session_status='RECOVERY_REQUIRED'
        self.assertEqual(runner._heartbeat()['phase'],'STOPPED')

    def test_heartbeat_candle_times_match_the_ingest_contract(self):
        # The Worker rejects last_candle_at unless it holds exactly NIFTY and
        # SENSEX. Adding BANKNIFTY to MARKETS (CHG-0169) added a third key and
        # silently killed every heartbeat for four sessions, because the
        # rejection is swallowed into a counter. Pin the shape so a fourth
        # market cannot do it again.
        runner = SessionRunner()
        runner.hub = Mock()
        runner.session_id = 9
        runner._session_status = "RUNNING"
        runner.hub.health_snapshot.return_value = {
            "data_healthy": True, "warming_up": False,
            "last_candle_at": {"NIFTY": "2026-12-22T09:30:00+05:30",
                               "SENSEX": "2026-12-22T09:30:00+05:30",
                               "BANKNIFTY": "2026-12-22T09:30:00+05:30"}}
        candles = runner._heartbeat()["last_candle_at"]
        self.assertEqual(set(candles), {"NIFTY", "SENSEX"})
        self.assertEqual(candles["NIFTY"], "2026-12-22T09:30:00+05:30")
        # A market the hub never reported becomes an explicit null, not a
        # missing key: the contract requires both to be present.
        runner.hub.health_snapshot.return_value = {
            "data_healthy": True, "warming_up": False, "last_candle_at": {"NIFTY": None}}
        self.assertEqual(runner._heartbeat()["last_candle_at"], {"NIFTY": None, "SENSEX": None})

    def test_transport_heartbeat_is_authenticated_separate_from_trades(self):
        response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.status=200;response.read.return_value=b'{"ok":true,"persisted":true}'
        opener=Mock(return_value=response)
        transport=EngineTransport('https://example.invalid/api/engine/events','synthetic-token',opener=opener,allowed_hosts={'example.invalid'})
        transport.send_heartbeat({'schema_version':1,'paper_only':True})
        request=opener.call_args.args[0]
        self.assertEqual(request.full_url,'https://example.invalid/api/engine/heartbeat')
        self.assertEqual(request.get_header('Authorization'),'Bearer synthetic-token')
        self.assertEqual(json.loads(request.data),{'schema_version':1,'paper_only':True})
        response.read.return_value=b'{"ok":true,"persisted":false}'
        with self.assertRaises(TransportError):transport.send_heartbeat({})


if __name__=='__main__':unittest.main()
