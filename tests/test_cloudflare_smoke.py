"""Smoke check preserves the exact fail-closed acceptance gate."""
import importlib.util
import io
import pathlib
import unittest
from unittest.mock import Mock, MagicMock
from urllib.error import HTTPError, URLError
p=pathlib.Path(__file__).resolve().parents[1]/"cloudflare/control-plane/smoke_staging.py"
spec=importlib.util.spec_from_file_location("smoke_staging",p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class CloudflareSmoke(unittest.TestCase):
    def test_only_expected_401_passes(self):
        for code,body,ok in [(401,b'{"error":"unauthorized"}',True),(401,b'bad',False),(401,b'{"error":"other"}',False),(403,b'{}',False),(404,b'{}',False),(302,b'{}',False),(500,b'{}',False)]:
            with self.subTest(code=code,body=body):
                opener=Mock();opener.open.side_effect=HTTPError("https://example.test",code,"",{},io.BytesIO(body))
                self.assertEqual(m.check("https://example.test",opener)[0],ok)
    def test_network_error_does_not_pass(self):
        opener=Mock();opener.open.side_effect=URLError("test")
        self.assertFalse(m.check("https://example.test",opener)[0])
    def test_success_response_does_not_pass(self):
        opener=MagicMock();opener.open.return_value.__enter__.return_value.status=200
        self.assertFalse(m.check("https://example.test",opener)[0])
