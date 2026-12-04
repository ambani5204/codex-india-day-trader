"""Regression for range-only workbook and archived unresolved row semantics."""
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class RangeSingleExport(unittest.TestCase):
    def test_range_only_export(self):
        src=(ROOT/"mobile/www/index.html").read_text()
        self.assertNotIn("function exportRangeTrade(",src)
        self.assertIn('workbook',src.lower())
        self.assertIn('book_append_sheet(wb,overview,"Overall Performance")',src)
        self.assertIn('book_append_sheet(wb,detail,"Trade Details")',src)
        self.assertIn('RECOVERY_REQUIRED',src)
        self.assertIn('if(ds>todayIST())return;',src)
        self.assertIn('CapacitorHttp',src)
        self.assertIn('const available=_seg==="today"?current:daysInRange().length>0;',src)
