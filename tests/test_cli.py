"""Tests for the PowerRoam CLI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from powerroam.cli import main, sample_scenario


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, payload: dict) -> Path:
        path = self.dir / "scenario.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_sample_writes_file(self):
        out = self.dir / "sample.json"
        rc = main(["sample", "--output", str(out)])
        self.assertEqual(rc, 0)
        self.assertTrue(out.exists())

    def test_sample_scenario_is_viable(self):
        path = self._write(sample_scenario())
        rc = main(["dispatch", "--input", str(path)])
        self.assertEqual(rc, 0)

    def test_dispatch_blocked_exits_one(self):
        payload = {
            "policy": {},
            "nodes": [{"node_id": "far", "power_price": 0.01, "latency_ms": 900.0, "capacity_units": 100.0}],
            "jobs": [{"job_id": "j", "compute_units": 10.0, "latency_budget_ms": 10.0, "baseline_price": 0.05}],
        }
        path = self._write(payload)
        rc = main(["dispatch", "--input", str(path)])
        self.assertEqual(rc, 1)

    def test_report_writes_markdown(self):
        path = self._write(sample_scenario())
        out = self.dir / "report.md"
        rc = main(["report", "--input", str(path), "--output", str(out)])
        self.assertEqual(rc, 0)
        text = out.read_text(encoding="utf-8")
        self.assertIn("PowerRoam Dispatch Report", text)
        self.assertIn("Verdict: VIABLE", text)
        self.assertIn("Evidence Trail", text)
        self.assertIn("not a production scheduler", text)

    def test_missing_file_exits_two(self):
        rc = main(["dispatch", "--input", str(self.dir / "nope.json")])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
