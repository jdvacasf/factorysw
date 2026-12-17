"""Tests for .agents/scripts/update_status.py deterministic status.md updater."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
UPDATE_STATUS_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "update_status.py"


class TestUpdateStatus(unittest.TestCase):
    """Verify deterministic creation and row updates in status.md."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.status_file = Path(self.temp_dir.name) / "knowledge" / "specs" / "feat-105" / "status.md"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(UPDATE_STATUS_SCRIPT), str(self.status_file), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_creates_status_file_with_okf_frontmatter_and_row(self) -> None:
        result = self._run(
            "--feature", "feat-105",
            "--task", "A.1",
            "--agent", "db-agent",
            "--state", "✅ Completado",
            "--branch", "factory/feat-105-db-agent",
            "--notes", "Migración 001",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        content = self.status_file.read_text(encoding="utf-8")
        self.assertIn("id: feat-105-status", content)
        self.assertIn("| A.1 | db-agent | ✅ Completado | factory/feat-105-db-agent | Migración 001 |", content)

    def test_updates_existing_row_in_place_without_duplication(self) -> None:
        self._run(
            "--feature", "feat-105",
            "--task", "B.1",
            "--agent", "backend-agent",
            "--state", "🔄 Ejecutando",
            "--branch", "factory/feat-105-backend-agent",
        )
        result = self._run(
            "--feature", "feat-105",
            "--task", "B.1",
            "--agent", "backend-agent",
            "--state", "✅ Completado",
            "--branch", "factory/feat-105-backend-agent",
            "--notes", "Tests OK",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        content = self.status_file.read_text(encoding="utf-8")
        self.assertEqual(content.count("| B.1 | backend-agent |"), 1)
        self.assertIn("| B.1 | backend-agent | ✅ Completado | factory/feat-105-backend-agent | Tests OK |", content)


if __name__ == "__main__":
    unittest.main()
