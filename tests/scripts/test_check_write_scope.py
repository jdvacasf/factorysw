"""Tests for .agents/scripts/check_write_scope.sh deterministic role guardrails."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECK_SCOPE_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "check_write_scope.sh"


class TestCheckWriteScope(unittest.TestCase):
    """Verify per-role write-scope validation using temporary Git branches."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp_dir.name)
        self._git("init", "-b", "main")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        (self.repo / "README.md").write_text("init\n", encoding="utf-8")
        self._git("add", "README.md")
        self._git("commit", "-m", "chore: initial commit")
        self._git("checkout", "-b", "base")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _git(self, *args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        )

    def _commit_on_branch(self, branch: str, files: dict[str, str]) -> None:
        self._git("checkout", "-B", branch, "base")
        for rel_path, content in files.items():
            full_path = self.repo / rel_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content, encoding="utf-8")
            self._git("add", rel_path)
        self._git("commit", "-m", f"test: changes on {branch}")

    def _run_check(
        self,
        role: str,
        base_ref: str,
        target_ref: str,
        sdd_provider: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        import os
        env = os.environ.copy()
        if sdd_provider is not None:
            env["SDD_PROVIDER"] = sdd_provider
        else:
            env.pop("SDD_PROVIDER", None)
        return subprocess.run(
            ["bash", str(CHECK_SCOPE_SCRIPT), role, base_ref, target_ref],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_missing_arguments_fails(self) -> None:
        result = self._run_check("backend-agent", "base", "")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Uso:", result.stderr)

    def test_unknown_role_fails(self) -> None:
        result = self._run_check("unknown-role", "base", "base")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no reconocido", result.stderr)

    def test_db_agent_allowed_paths_pass(self) -> None:
        self._commit_on_branch(
            "role-db",
            {
                "db/migrations/001_init.sql": "CREATE TABLE t (id INT);",
                "db/seeds/001_seed.sql": "INSERT INTO t VALUES (1);",
                "knowledge/domain/orders/data-contracts.md": "# Contract",
                "knowledge/contracts/orders.openapi.json": '{"openapi":"3.1.0"}',
            },
        )
        result = self._run_check("db-agent", "base", "role-db")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_db_agent_touching_backend_fails(self) -> None:
        self._commit_on_branch(
            "role-db-bad",
            {
                "db/migrations/001_init.sql": "CREATE TABLE t (id INT);",
                "src/backend/app.py": "print('oops')",
            },
        )
        result = self._run_check("db-agent", "base", "role-db-bad")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("src/backend/app.py", result.stderr)

    def test_backend_agent_allowed_paths_pass(self) -> None:
        self._commit_on_branch(
            "role-be",
            {
                "src/backend/service.py": "def ok(): return True",
                "tests/backend/test_service.py": "def test_ok(): assert True",
            },
        )
        result = self._run_check("backend-agent", "base", "role-be")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_backend_agent_touching_frontend_fails(self) -> None:
        self._commit_on_branch(
            "role-be-bad",
            {
                "src/backend/service.py": "def ok(): return True",
                "src/frontend/App.tsx": "export const App = () => null;",
            },
        )
        result = self._run_check("backend-agent", "base", "role-be-bad")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("src/frontend/App.tsx", result.stderr)

    def test_frontend_agent_allowed_paths_pass(self) -> None:
        self._commit_on_branch(
            "role-fe",
            {
                "src/frontend/App.tsx": "export const App = () => null;",
                "tests/frontend/App.test.tsx": "test('ok', () => {});",
            },
        )
        result = self._run_check("frontend-agent", "base", "role-fe")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_qa_agent_touching_src_fails(self) -> None:
        self._commit_on_branch(
            "role-qa-bad",
            {
                "tests/qa/test_e2e.py": "assert True",
                "src/backend/fix.py": "x = 1",
            },
        )
        result = self._run_check("qa-grill-agent", "base", "role-qa-bad")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("src/backend/fix.py", result.stderr)

    def test_qa_agent_allowed_paths_pass(self) -> None:
        self._commit_on_branch(
            "role-qa",
            {
                "tests/qa/test_e2e.py": "assert True",
                "knowledge/specs/feat-105/status.md": "PASS",
            },
        )
        result = self._run_check("qa-grill-agent", "base", "role-qa")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_orchestrator_allowed_paths_pass(self) -> None:
        self._commit_on_branch(
            "role-orch",
            {
                "knowledge/specs/feat-105/spec.md": "# Spec",
                "knowledge/index.md": "# Index",
            },
        )
        result = self._run_check("orchestrator", "base", "role-orch")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_speckit_provider_allows_orchestrator_in_specs_dir(self) -> None:
        self._commit_on_branch(
            "role-orch-sk",
            {
                "specs/001-demo/spec.md": "# Spec",
                "knowledge/specs/001/status.md": "# Status",
            },
        )
        blocked = self._run_check("orchestrator", "base", "role-orch-sk", sdd_provider="okf")
        self.assertNotEqual(blocked.returncode, 0)
        allowed = self._run_check("orchestrator", "base", "role-orch-sk", sdd_provider="speckit")
        self.assertEqual(allowed.returncode, 0, msg=allowed.stderr)

    def test_openspec_provider_allows_orchestrator_in_openspec_dir(self) -> None:
        self._commit_on_branch(
            "role-orch-os",
            {
                "openspec/changes/demo/proposal.md": "# Proposal",
                "knowledge/specs/demo/status.md": "# Status",
            },
        )
        allowed = self._run_check("orchestrator", "base", "role-orch-os", sdd_provider="openspec")
        self.assertEqual(allowed.returncode, 0, msg=allowed.stderr)


if __name__ == "__main__":
    unittest.main()
