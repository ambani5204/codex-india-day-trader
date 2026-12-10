"""Synthetic offline phase-source preservation regressions for CHG0179."""
import datetime as dt
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from deploy import archive_monitor_history as archive
from deploy import monitor_feed

DAY = "2026-12-09"
ROOT = Path(__file__).resolve().parents[1]
def trade(identity, minute, net=-90):
    base = dict(event="SUITE_AUDIT", trade_id=identity, session_id=1,
                strategy="S1", underlying="NIFTY", symbol="NFO:TEST", qty=65, entry_premium=100)
    return [{**base,"action":"OPEN","ts":f"{DAY}T10:{minute:02}:00+05:30"},
            {**base,"action":"CLOSE","ts":f"{DAY}T10:{minute+1:02}:00+05:30",
             "exit_premium":99,"gross_pnl":net+25,"fees":25,"net_pnl":net,"exit_type":"SL"}]

class PhaseSources(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sources = self.root / "archive"
        self.stage = self.root / "reporting"
        self.live = self.root / "live"
    def write(self, phase, rows, kind="suite", day=DAY):
        path = self.sources / day / phase / (kind+".jsonl")
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("\n".join(json.dumps(r) for r in rows)+"\n",encoding="utf-8")
        return path
    def hashes(self):
        return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.sources.rglob("*.jsonl")}
    def prepare(self):
        self.write("morning", trade("A",1))
        self.write("afternoon", trade("B",3,-120))
        self.write("full", trade("A",1))
    def directories(self, **kw):
        from deploy.reporting_sources import report_directories
        return report_directories(archive_root=self.sources, stage_root=self.stage,
                                  journal_dirs=[self.live], **kw)
    def test_every_phase_and_replay_preserved_without_original_mutation(self):
        self.prepare()
        before = self.hashes()
        dirs = self.directories()
        self.assertEqual(len(dirs),3)
        report = monitor_feed.build(dirs,DAY)
        self.assertEqual(report["day"]["trades"],2)
        self.assertEqual(report["report_day"]["net_pnl"],-210)
        self.assertEqual({r["trade_id"] for r in report["trade_records"]},{"A","B"})
        self.assertEqual(before,self.hashes())
        self.assertFalse(self.live.exists())
        self.assertEqual(dirs,self.directories())
    def test_all_kinds_and_date_filter(self):
        for kind in ("suite","three","ema915","ema9fib"):
            self.write("morning",trade(kind,1),kind=kind)
        self.write("morning",trade("old",1),day="2026-12-08")
        dirs=self.directories(dates=[DAY])
        self.assertEqual(len(dirs),4)
        self.assertEqual(monitor_feed.build(dirs,DAY)["day"]["trades"],4)
        self.assertTrue(all(p.name.startswith(DAY) for d in dirs for p in Path(d).glob("*.jsonl")))
    def test_unidentified_legacy_rows_are_never_guessed_duplicates(self):
        rows=trade(None,1)
        self.write("morning",rows)
        self.write("afternoon",rows)
        report=monitor_feed.build(self.directories(),DAY)
        self.assertEqual(report["day"]["trades"],2)
        self.assertEqual(report["report_day"]["recorded_net_pnl"],-180)
        self.assertEqual(len(report["trade_records"]),4)
    def test_same_id_conflicting_phases_remain_conflicted(self):
        self.write("morning",trade("A",1))
        self.write("afternoon",trade("A",1,-120))
        report=monitor_feed.build(self.directories(),DAY)
        self.assertEqual(report["reconciliation"]["status"],"CONFLICT")
        self.assertIsNone(report["report_day"]["net_pnl"])
    def test_existing_live_source_is_retained_and_untouched(self):
        self.prepare()
        self.live.mkdir()
        path=self.live/(DAY+".jsonl")
        path.write_text("\n".join(json.dumps(r) for r in trade("C",5))+"\n")
        before=path.read_bytes()
        dirs=self.directories()
        self.assertIn(str(self.live),dirs)
        self.assertEqual(monitor_feed.build(dirs,DAY)["day"]["trades"],3)
        self.assertEqual(path.read_bytes(),before)
    def test_stage_cannot_be_inside_source_tree(self):
        from deploy.reporting_sources import report_directories
        self.prepare()
        before=self.hashes()
        with self.assertRaises(ValueError):
            report_directories(archive_root=self.sources,stage_root=self.sources/"staged",journal_dirs=[])
        self.assertEqual(before,self.hashes())
    def test_staging_conflict_never_overwrites_existing_copy(self):
        self.prepare()
        dirs=self.directories()
        copied=next(Path(dirs[0]).glob("*.jsonl"))
        copied.write_text("sentinel")
        with self.assertRaises(RuntimeError):
            self.directories()
        self.assertEqual(copied.read_text(),"sentinel")
    def test_archive_uses_all_phase_sources_without_live_copy(self):
        self.prepare()
        before=self.hashes()
        with patch.object(archive,"call",side_effect=[{"private":True,"full_name":archive.DEST},
                [{"type":"dir","name":DAY}]]), \
             patch.object(archive,"restore",return_value=1), \
             patch.object(archive,"restore_sidecars"), \
             patch.object(archive,"SIDECAR_ROOT",self.sources), \
             patch.object(archive,"_ALL_JOURNAL_DIRS",[str(self.live)]), \
             patch.object(archive,"_copy_sidecar_to_live",create=True):
            result=archive.archive("fake",dt.date(2026,12,10))
        self.assertEqual(result["days"][0]["trades"],2)
        self.assertEqual(result["days"][0]["net_pnl"],-210)
        self.assertEqual(before,self.hashes())
        self.assertFalse(self.live.exists())
    def test_cli_and_workflow_use_common_phase_safe_discovery(self):
        self.prepare()
        result=subprocess.run([sys.executable,"-B","-m","deploy.reporting_sources",
            "--archive-root",str(self.sources),"--stage-root",str(self.stage),"--journal-dir",str(self.live)],
            cwd=ROOT,capture_output=True,text=True,check=True)
        dirs=result.stdout.splitlines()
        self.assertEqual(monitor_feed.build(dirs,DAY)["day"]["trades"],2)
        workflow=(ROOT/".github/workflows/publish-monitor-data.yml").read_text(encoding="utf-8")
        self.assertIn("deploy.reporting_sources",workflow)
        self.assertIn('"${DIRS[@]}"',workflow)
        self.assertNotIn("cp -n",workflow)
        self.assertNotIn("for phase in full afternoon morning",workflow)

    def test_cli_no_sources_returns_empty_directory_list_safely(self):
        result=subprocess.run([sys.executable,"-B","-m","deploy.reporting_sources",
            "--archive-root",str(self.sources),"--stage-root",str(self.stage),
            "--journal-dir",str(self.live)],cwd=ROOT,capture_output=True,text=True,check=True)
        self.assertEqual(result.stdout,"")
        self.assertEqual(result.stderr,"")
        self.assertFalse(self.sources.exists())
        self.assertFalse(self.live.exists())
        workflow=(ROOT/".github/workflows/publish-monitor-data.yml").read_text(encoding="utf-8")
        self.assertIn('if [ "${#DIRS[@]}" -eq 0 ]; then',workflow)
        self.assertIn('DIRS=("$REPORT_SOURCE_ROOT/empty")',workflow)
    def test_workflow_preserves_utf8_publication_messages_without_git_history(self):
        # Actions checks out a shallow tree; a local unpublished commit is not
        # part of this contract. Keep the actual user-facing text uncorrupted.
        current=(ROOT/".github/workflows/publish-monitor-data.yml").read_text(encoding="utf-8")
        for message in ("\u2014 keeping branch data.json + daily_history.json",
                        "\u2713 fetched archived_history.json",
                        "\u26a0 archived_history.json not available",
                        "\u2713 $f uploaded", "\u2717 $f failed (non-fatal)"):
            self.assertIn(message,current)
        self.assertNotIn("\u00e2\u20ac",current)
        self.assertNotIn("\u00e2\u0153",current)

    def test_failed_phase_restore_retains_amounts_and_marks_incomplete_source(self):
        for malformed in (False, True):
            with self.subTest(malformed=malformed):
                self.prepare()
                if malformed:
                    path=self.sources/DAY/"full"/"suite.jsonl"
                    with path.open("a",encoding="utf-8") as output:
                        output.write("not-json\n")
                before=self.hashes()
                with patch.object(archive,"call",side_effect=[{"private":True,"full_name":archive.DEST},
                        [{"type":"dir","name":DAY}]]), \
                     patch.object(archive,"restore",return_value=1), \
                     patch.object(archive,"restore_sidecars",side_effect=RuntimeError("secret-sentinel")), \
                     patch.object(archive,"SIDECAR_ROOT",self.sources), \
                     patch.object(archive,"_ALL_JOURNAL_DIRS",[str(self.live)]):
                    result=archive.archive("fake",dt.date(2026,12,10))
                row=result["days"][0]
                self.assertEqual(row["trades"],2)
                self.assertEqual(row["net_pnl"],-210)
                self.assertEqual(row["report_day"]["net_pnl"],-210)
                self.assertEqual(len(row["trades_detail"]),2)
                self.assertEqual(row["reconciliation"]["status"],"REQUIRED")
                self.assertIn("SOURCE_RESTORE_INCOMPLETE",row["reconciliation"]["reasons"])
                if malformed:
                    self.assertIn("INVALID_SOURCE_RECORDS",row["reconciliation"]["reasons"])
                self.assertEqual(row["report_status"],"RECOVERY_REQUIRED")
                self.assertNotIn("secret-sentinel",json.dumps(row))
                self.assertEqual(before,self.hashes())
                self.assertFalse(self.live.exists())
                from deploy.monitor_feed import _REPORT_METADATA
                fields=(*_REPORT_METADATA,"report_events","report_day","report_status","report_source_status")
                digest=hashlib.sha256(json.dumps({key:row[key] for key in fields if key!="report_digest"},
                                               sort_keys=True,default=str).encode()).hexdigest()
                self.assertEqual(row["report_digest"],digest)
