"""Tests for .agents/scripts/extract_qa_learnings.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXTRACT_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "extract_qa_learnings.py"


class TestExtractQALearnings(unittest.TestCase):
    """Verify deterministic extraction of QA learnings into retrospective.md."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.report_path = self.root / "qa-report.json"
        self.output_path = self.root / "knowledge" / "specs" / "feat-105" / "retrospective.md"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(EXTRACT_SCRIPT),
                str(self.report_path),
                "--feature",
                "feat-105",
                "--output",
                str(self.output_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_empty_learnings_exits_zero_without_creating_file(self) -> None:
        self.report_path.write_text(
            json.dumps({"status": "PASS", "failed_roles": [], "learnings": []}),
            encoding="utf-8",
        )
        result = self._run()
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertFalse(self.output_path.exists())

    def test_valid_learnings_generates_okf_retrospective(self) -> None:
        self.report_path.write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "failed_roles": [],
                    "learnings": [
                        {
                            "domain": "inventory",
                            "type": "business_rule",
                            "title": "BR-INV-012: Reserva no puede exceder stock",
                            "detail": "Faltaba validar concurrencia.",
                            "regression_test": "tests/qa/test_feat_105_stock.py",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        result = self._run()
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertTrue(self.output_path.is_file())
        content = self.output_path.read_text(encoding="utf-8")
        self.assertIn("id: feat-105-retrospective", content)
        self.assertIn("domain: specs", content)
        self.assertIn("BR-INV-012: Reserva no puede exceder stock", content)
        self.assertIn("knowledge/domain/inventory/business-rules.md", content)
        self.assertIn("tests/qa/test_feat_105_stock.py", content)

    def test_invalid_learning_type_fails_with_code_two(self) -> None:
        self.report_path.write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "learnings": [
                        {
                            "domain": "inventory",
                            "type": "invalid_type",
                            "title": "Bad",
                            "detail": "Bad",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid_type", result.stderr)

    def test_missing_report_file_fails_with_code_two(self) -> None:
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("No existe", result.stderr)


if __name__ == "__main__":
    unittest.main()
