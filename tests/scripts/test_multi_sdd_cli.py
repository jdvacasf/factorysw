"""Contract tests for `--sdd` handling in the orchestration shell scripts."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ORCH_INIT = REPO_ROOT / ".agents" / "scripts" / "orchestrator_init.sh"
DISPATCH_ALL = REPO_ROOT / ".agents" / "scripts" / "dispatch_all.sh"


def _run(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("SDD_PROVIDER", None)
    env["AGENT_RUNNER"] = "manual"
    return subprocess.run(
        ["bash", str(script), *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class TestSDDFlagHandling(unittest.TestCase):
    """Verify that invalid `--sdd` usage fails cleanly, without shell side effects."""

    def assert_clean_sdd_failure(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Proveedor SDD", result.stderr)
        self.assertNotIn("SDD_SPEC_DIR", result.stderr)
        self.assertNotIn("SDD_PLAN_FILE", result.stderr)

    def test_orchestrator_init_rejects_unknown_provider_cleanly(self) -> None:
        result = _run(ORCH_INIT, "feat-x", "demo", "inventory", "main", "--sdd", "bogus")
        self.assert_clean_sdd_failure(result)

    def test_dispatch_all_rejects_unknown_provider_cleanly(self) -> None:
        result = _run(DISPATCH_ALL, "feat-x", "--sdd", "bogus")
        self.assert_clean_sdd_failure(result)

    def test_orchestrator_init_requires_value_after_sdd(self) -> None:
        result = _run(ORCH_INIT, "feat-x", "demo", "inventory", "main", "--sdd")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--sdd", result.stderr)

    def test_dispatch_all_requires_value_after_sdd(self) -> None:
        result = _run(DISPATCH_ALL, "feat-x", "--sdd")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--sdd", result.stderr)

    def test_dispatch_all_speckit_requires_tasks_file(self) -> None:
        result = _run(DISPATCH_ALL, "feat-nonexistent-sdd", "--sdd", "speckit")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tasks.md", result.stderr)

    def test_dispatch_all_openspec_requires_tasks_file(self) -> None:
        result = _run(DISPATCH_ALL, "feat-nonexistent-sdd", "--sdd", "openspec")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tasks.md", result.stderr)

    def test_dispatch_all_fails_when_tasks_cannot_be_assigned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".agents").symlink_to(REPO_ROOT / ".agents")
            tasks_dir = root / "specs" / "feat-ghost"
            tasks_dir.mkdir(parents=True)
            (tasks_dir / "tasks.md").write_text(
                "## Implementation\n- [ ] 1.1 Update the auth service\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.pop("SDD_PROVIDER", None)
            env["AGENT_RUNNER"] = "manual"
            result = subprocess.run(
                ["bash", str(DISPATCH_ALL), "feat-ghost", "--sdd", "speckit"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ninguna asignada", result.stderr)
        self.assertIn("no permite asignar", result.stderr)


if __name__ == "__main__":
    unittest.main()
