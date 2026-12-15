import csv, datetime as dt, io, tempfile, unittest
from pathlib import Path

from india_trader.tick_recorder import (FIELDS, SecondSnapshots, compact_chain, parse_feed,
                                        select_option_keys, split_file)


def rec(key, typ, strike, expiry):
    return {'segment': 'NSE_FO', 'instrument_type': typ, 'underlying_symbol': 'NIFTY', 'instrument_key': key,
            'strike_price': strike, 'expiry': expiry, 'trading_symbol': f'NIFTY {strike} {typ}', 'lot_size': 65}


class SelectTests(unittest.TestCase):
    def test_nearest_two_expiries_and_strike_band(self):
        recs = []
        for exp in ('2026-12-15', '2026-12-22', '2026-12-29', '2026-12-08'):
            for k in range(25500, 26501, 50):
                for t in ('CE', 'PE'):
                    recs.append(rec(f'NSE_FO|{exp}{k}{t}', t, k, exp))
        keys, meta, exps = select_option_keys(recs, 25987.0, dt.date(2026, 12, 15), strikes_each_side=2)
        self.assertEqual(exps, ['2026-12-15', '2026-12-22'])           # includes expiry day, skips expired
        strikes = sorted({m['strike'] for m in meta.values()})
        self.assertEqual(strikes, [25900.0, 25950.0, 26000.0, 26050.0, 26100.0])  # ATM 26000 +/- 2
        self.assertEqual(len(keys), 2 * 5 * 2)

    def test_rejects_bad_spot(self):
        with self.assertRaises(ValueError):
            select_option_keys([], 0, dt.date(2026, 12, 15))


class ParseTests(unittest.TestCase):
    def test_option_full_feed(self):
        feed = {'fullFeed': {'marketFF': {'ltpc': {'ltp': 101.5, 'ltt': '1765790000000', 'ltq': '65'},
                'marketLevel': {'bidAskQuote': [{'bidQ': '130', 'bidP': 101.4, 'askQ': '65', 'askP': 101.6}]},
                'optionGreeks': {'delta': 0.52}, 'oi': 1200000.0, 'iv': 0.13, 'vtt': '987650'}}}
        p = parse_feed(feed)
        self.assertEqual((p['ltp'], p['bid'], p['ask'], p['delta'], p['oi']), (101.5, 101.4, 101.6, 0.52, 1200000.0))

    def test_index_feed_has_ltp_only(self):
        p = parse_feed({'fullFeed': {'indexFF': {'ltpc': {'ltp': 25990.1, 'ltt': '1'}}}})
        self.assertEqual(p['ltp'], 25990.1); self.assertNotIn('bid', p)


class SnapshotTests(unittest.TestCase):
    def test_one_row_per_updated_key_per_second(self):
        buf = io.StringIO(); w = csv.writer(buf); s = SecondSnapshots(w)
        s.on_message({'feeds': {'A': {'ltpc': {'ltp': 1}}, 'B': {'ltpc': {'ltp': 2}}}})
        s.on_message({'feeds': {'A': {'ltpc': {'ltp': 3}}}})
        self.assertEqual(s.flush(1000), 2)
        self.assertEqual(s.flush(2000), 0)          # nothing new -> nothing written
        rows = list(csv.reader(io.StringIO(buf.getvalue())))
        self.assertEqual([r[:3] for r in rows], [['1000', 'A', '3.0'], ['1000', 'B', '2.0']])
        self.assertEqual(len(FIELDS), len(rows[0]))


class ChainAndSplitTests(unittest.TestCase):
    def test_compact_chain(self):
        rows = compact_chain([{'strike_price': 26000, 'underlying_spot_price': 25990, 'pcr': 0.9,
                               'call_options': {'market_data': {'ltp': 120, 'oi': 10}, 'option_greeks': {'iv': 12.5, 'delta': 0.5}},
                               'put_options': {'market_data': {'ltp': 110, 'oi': 12}, 'option_greeks': {'iv': 13.0, 'delta': -0.5}}}], 'T')
        self.assertEqual((rows[0]['ce_oi'], rows[0]['pe_iv'], rows[0]['strike']), (10, 13.0, 26000))

    def test_split_rejoins(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x.gz'; p.write_bytes(bytes(range(256)) * 10)
            parts = split_file(p, limit=1000)
            self.assertEqual(len(parts), 3)
            self.assertEqual(b''.join(x.read_bytes() for x in parts), p.read_bytes())
            self.assertEqual(split_file(p, limit=10 ** 6), [p])


if __name__ == '__main__':
    unittest.main()
