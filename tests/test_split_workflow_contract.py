"""Contract: the two-job split workflow + reusable session script are wired
correctly so a full market day fits GitHub's per-job cap (CHG-20261127-1625).
PAPER-ONLY; no real orders."""
import os
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github/workflows/cloud-ce-pe-paper-split.yml"
SCRIPT = ROOT / "scripts/run_paper_session.sh"


class SplitWorkflow(unittest.TestCase):
    def test_script_exists_executable_and_paper_only(self):
        self.assertTrue(SCRIPT.exists())
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        src = SCRIPT.read_text()
        self.assertIn("cloud_paper_session", src)
        self.assertIn("RUN_SIDECARS", src)
        # guard: sidecar launches only when RUN_SIDECARS=1
        self.assertIn('if [ "$RUN_SIDECARS" = "1" ]', src)
        # never an order endpoint
        for forbidden in ("place_order", "place-order", "allow_live_orders=True"):
            self.assertNotIn(forbidden, src)

    @unittest.skipIf(yaml is None, "pyyaml not installed")
    def test_two_sequential_jobs_each_under_cap(self):
        d = yaml.safe_load(WF.read_text())
        jobs = d["jobs"]
        self.assertEqual(set(jobs), {"paper_morning", "paper_afternoon"})
        self.assertEqual(jobs["paper_afternoon"]["needs"], "paper_morning")
        self.assertIn("should_run", jobs["paper_afternoon"]["if"])
        for name, job in jobs.items():
            self.assertLessEqual(job["timeout-minutes"], 355, name)
        m, a = jobs["paper_morning"]["env"], jobs["paper_afternoon"]["env"]
        # PAPER_SESSION_END / PAPER_FLAT_BY moved from job-env to step-env so they
        # don't leak into the test step (CHG-20261130-1050). Check them at the
        # session step instead.
        self.assertEqual(str(m["RUN_SIDECARS"]), "1")
        self.assertEqual(str(a["RUN_SIDECARS"]), "0")
        def _session_env(job):
            for step in job["steps"]:
                if "session" == step.get("id"):
                    return step.get("env", {})
            return {}
        m_sess, a_sess = _session_env(jobs["paper_morning"]), _session_env(jobs["paper_afternoon"])
        self.assertEqual((m_sess["PAPER_SESSION_END"], m_sess["PAPER_FLAT_BY"]), ("1220", "1215"))
        self.assertEqual((a_sess["PAPER_SESSION_END"], a_sess["PAPER_FLAT_BY"]), ("1522", "1520"))
        # morning end < afternoon end => real split, afternoon continues the day
        self.assertLess(m_sess["PAPER_SESSION_END"], a_sess["PAPER_SESSION_END"])

    @unittest.skipIf(yaml is None, "pyyaml not installed")
    def test_split_is_the_scheduled_runner_and_single_job_is_not(self):
        # After cutover (CHG-20261127-1630) the split is the scheduled full-day
        # runner; the single-job workflow must have NO crons so it can never
        # double-run a market day alongside the split.
        split = yaml.safe_load(WF.read_text())
        son = split.get(True, split.get("on"))
        self.assertIn("workflow_dispatch", son)
        self.assertIn("schedule", son)
        single = yaml.safe_load((ROOT / ".github/workflows/cloud-ce-pe-paper.yml").read_text())
        gon = single.get(True, single.get("on"))
        self.assertNotIn("schedule", gon if isinstance(gon, dict) else {})


if __name__ == "__main__":
    unittest.main()
