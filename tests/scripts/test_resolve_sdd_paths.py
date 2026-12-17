"""Tests for .agents/scripts/resolve_sdd_paths.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RESOLVE_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "resolve_sdd_paths.py"


class TestResolveSDDPaths(unittest.TestCase):
    """Verify path resolution across okf, speckit, and openspec providers."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run(self, feature: str, provider: str | None = None) -> dict[str, str]:
        cmd = [
            sys.executable,
            str(RESOLVE_SCRIPT),
            "--feature",
            feature,
            "--root",
            str(self.root),
            "--format",
            "json",
        ]
        if provider is not None:
            cmd.extend(["--provider", provider])
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        return json.loads(result.stdout)

    def test_default_provider_is_okf(self) -> None:
        paths = self._run("feat-105")
        self.assertEqual(paths["SDD_PROVIDER"], "okf")
        self.assertEqual(paths["SDD_SPEC_FILE"], "knowledge/specs/feat-105/spec.md")
        self.assertEqual(paths["SDD_PLAN_FILE"], "knowledge/specs/feat-105/plan.md")
        self.assertEqual(paths["SDD_TASKS_FILE"], "knowledge/specs/feat-105/plan.md")
        self.assertEqual(paths["SDD_STATUS_FILE"], "knowledge/specs/feat-105/status.md")

    def test_speckit_resolves_prefixed_spec_dir_and_constitution(self) -> None:
        spec_dir = self.root / "specs" / "001-cancel-order"
        spec_dir.mkdir(parents=True)
        const_file = self.root / ".specify" / "memory" / "constitution.md"
        const_file.parent.mkdir(parents=True)
        const_file.write_text("# Constitution\n", encoding="utf-8")

        paths = self._run("001", provider="speckit")
        self.assertEqual(paths["SDD_PROVIDER"], "speckit")
        self.assertEqual(paths["SDD_SPEC_DIR"], "specs/001-cancel-order")
        self.assertEqual(paths["SDD_SPEC_FILE"], "specs/001-cancel-order/spec.md")
        self.assertEqual(paths["SDD_PLAN_FILE"], "specs/001-cancel-order/plan.md")
        self.assertEqual(paths["SDD_TASKS_FILE"], "specs/001-cancel-order/tasks.md")
        self.assertEqual(paths["SDD_STATUS_FILE"], "knowledge/specs/001/status.md")
        self.assertEqual(paths["SDD_CONSTITUTION_FILE"], ".specify/memory/constitution.md")

    def test_openspec_resolves_proposal_design_tasks(self) -> None:
        paths = self._run("cancel-order", provider="openspec")
        self.assertEqual(paths["SDD_PROVIDER"], "openspec")
        self.assertEqual(paths["SDD_SPEC_DIR"], "openspec/changes/cancel-order")
        self.assertEqual(paths["SDD_SPEC_FILE"], "openspec/changes/cancel-order/proposal.md")
        self.assertEqual(paths["SDD_PLAN_FILE"], "openspec/changes/cancel-order/design.md")
        self.assertEqual(paths["SDD_TASKS_FILE"], "openspec/changes/cancel-order/tasks.md")
        self.assertEqual(paths["SDD_STATUS_FILE"], "knowledge/specs/cancel-order/status.md")

    def test_ambiguous_speckit_prefix_fails_with_candidates(self) -> None:
        (self.root / "specs" / "001-demo").mkdir(parents=True)
        (self.root / "specs" / "001-otra").mkdir()
        result = subprocess.run(
            [
                sys.executable,
                str(RESOLVE_SCRIPT),
                "--feature",
                "001",
                "--provider",
                "speckit",
                "--root",
                str(self.root),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("001-demo", result.stderr)
        self.assertIn("001-otra", result.stderr)

    def test_invalid_provider_fails(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(RESOLVE_SCRIPT),
                "--feature",
                "feat-1",
                "--provider",
                "invalid",
                "--root",
                str(self.root),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid", result.stderr)


if __name__ == "__main__":
    unittest.main()
