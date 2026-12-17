"""Tests for .agents/scripts/parse_qa_verdict.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PARSE_QA_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "parse_qa_verdict.py"


class TestParseQAVerdict(unittest.TestCase):
    """Verify structured QA verdict parsing for the bounded retry loop."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.report_path = Path(self.temp_dir.name) / "qa-report.json"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(PARSE_QA_SCRIPT), str(self.report_path), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_pass_verdict_returns_zero(self) -> None:
        self.report_path.write_text(
            json.dumps({"status": "PASS", "failed_roles": []}),
            encoding="utf-8",
        )
        result = self._run()
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_reject_verdict_returns_one_and_prints_roles(self) -> None:
        self.report_path.write_text(
            json.dumps({"status": "REJECT", "failed_roles": ["backend-agent", "frontend-agent"]}),
            encoding="utf-8",
        )
        result = self._run("--print-roles")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip().splitlines(), ["backend-agent", "frontend-agent"])

    def test_invalid_role_fails_with_code_two(self) -> None:
        self.report_path.write_text(
            json.dumps({"status": "REJECT", "failed_roles": ["unknown-role"]}),
            encoding="utf-8",
        )
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown-role", result.stderr)

    def test_missing_file_returns_two(self) -> None:
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("No existe", result.stderr)


if __name__ == "__main__":
    unittest.main()
