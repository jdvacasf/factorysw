"""Tests for .agents/scripts/parse_sdd_tasks.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PARSE_TASKS_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "parse_sdd_tasks.py"


class TestParseSDDTasks(unittest.TestCase):
    """Verify extraction and completion marking of role-specific tasks in tasks.md."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tasks_file = Path(self.temp_dir.name) / "tasks.md"
        self.tasks_file.write_text(
            "# Tasks\n\n"
            "## DB\n"
            "- [ ] T001 [db] Create orders migration\n"
            "- [x] T000 [db] Already done\n\n"
            "## Backend\n"
            "- [ ] T002 Implement cancel endpoint\n"
            "- [ ] T003 [frontend] Add cancel button\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(PARSE_TASKS_SCRIPT), str(self.tasks_file), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_extracts_pending_tasks_by_tag_and_section(self) -> None:
        db_res = self._run("--role", "db-agent")
        self.assertEqual(db_res.returncode, 0, msg=db_res.stderr)
        self.assertEqual(db_res.stdout.strip().splitlines(), ["T001 [db] Create orders migration"])

        be_res = self._run("--role", "backend-agent")
        self.assertEqual(be_res.returncode, 0, msg=be_res.stderr)
        self.assertEqual(be_res.stdout.strip().splitlines(), ["T002 Implement cancel endpoint"])

        fe_res = self._run("--role", "frontend-agent")
        self.assertEqual(fe_res.returncode, 0, msg=fe_res.stderr)
        self.assertEqual(fe_res.stdout.strip().splitlines(), ["T003 [frontend] Add cancel button"])

    def test_mark_done_checks_only_target_role_tasks(self) -> None:
        res = self._run("--role", "backend-agent", "--mark-done")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        updated = self.tasks_file.read_text(encoding="utf-8")
        self.assertIn("- [x] T002 Implement cancel endpoint", updated)
        self.assertIn("- [ ] T001 [db] Create orders migration", updated)
        self.assertIn("- [ ] T003 [frontend] Add cancel button", updated)

    def _write(self, content: str) -> None:
        self.tasks_file.write_text(content, encoding="utf-8")

    def test_native_speckit_tasks_are_inferred_from_paths(self) -> None:
        self._write(
            "# Tasks\n\n"
            "## Phase 1: Setup\n"
            "- [ ] T001 Create project structure\n"
            "- [ ] T002 [P] Add FastAPI dependency\n\n"
            "## Phase 3.1: Tests\n"
            "- [ ] T010 [P] [US1] Contract test in tests/contract/\n\n"
            "## Phase 4: Implementation\n"
            "- [ ] T020 [US1] Implement endpoint in src/api/orders.py\n"
            "- [ ] T021 [P] Implement button in src/frontend/Cancel.tsx\n"
        )
        self.assertEqual(self._run("--role", "backend-agent").stdout.strip().splitlines(), [
            "T020 [US1] Implement endpoint in src/api/orders.py"
        ])
        self.assertEqual(self._run("--role", "frontend-agent").stdout.strip().splitlines(), [
            "T021 [P] Implement button in src/frontend/Cancel.tsx"
        ])
        self.assertEqual(self._run("--role", "db-agent").stdout.strip(), "")
        self.assertEqual(self._run("--role", "qa-grill-agent").stdout.strip(), "")

        coverage = self._run("--check-coverage")
        self.assertEqual(coverage.returncode, 0, msg=coverage.stderr)
        self.assertIn("sin rol asignado", coverage.stderr)

    def test_explicit_tag_wins_over_section(self) -> None:
        self._write("## Backend\n- [ ] [frontend] Add cancel button\n")
        res = self._run("--role", "frontend-agent")
        self.assertEqual(res.stdout.strip(), "[frontend] Add cancel button")
        self.assertEqual(self._run("--role", "backend-agent").stdout.strip(), "")

    def test_path_wins_over_section(self) -> None:
        self._write("## Backend\n- [ ] Adjust src/frontend/App.tsx\n")
        self.assertEqual(
            self._run("--role", "frontend-agent").stdout.strip(),
            "Adjust src/frontend/App.tsx",
        )
        self.assertEqual(self._run("--role", "backend-agent").stdout.strip(), "")

    def test_generic_heading_mentioning_a_role_is_not_a_role_section(self) -> None:
        self._write(
            "# Tasks\n\n"
            "## Phase 3: User Story 1 - Review UI (P1)\n"
            "- [ ] T001 Prepare release notes\n\n"
            "## Performance checklist\n"
            "- [ ] T002 Profile the API\n"
        )
        for role in ("db-agent", "backend-agent", "frontend-agent", "qa-grill-agent"):
            self.assertEqual(self._run("--role", role).stdout.strip(), "")

        coverage = self._run("--check-coverage")
        self.assertNotEqual(coverage.returncode, 0)
        self.assertIn("ninguna asignada", coverage.stderr)

    def test_heading_mixing_roles_is_ignored(self) -> None:
        self._write("## API and UI integration\n- [ ] T001 Wire the cancel flow\n")
        self.assertEqual(self._run("--role", "backend-agent").stdout.strip(), "")
        self.assertEqual(self._run("--role", "frontend-agent").stdout.strip(), "")

    def test_role_dedicated_headings_still_assign_a_role(self) -> None:
        self._write(
            "## Base de Datos\n- [ ] T001 Create migration\n\n"
            "## API\n- [ ] T002 Add endpoint\n\n"
            "## UI\n- [ ] T003 Add button\n\n"
            "## QA Tests\n- [ ] T004 Write adversarial tests\n\n"
            "## Phase 2: Backend\n- [ ] T005 Add service\n\n"
            "## Bloque B: Backend\n- [ ] T006 Add handler\n"
        )
        self.assertEqual(
            self._run("--role", "db-agent").stdout.strip().splitlines(),
            ["T001 Create migration"],
        )
        self.assertEqual(
            self._run("--role", "backend-agent").stdout.strip().splitlines(),
            ["T002 Add endpoint", "T005 Add service", "T006 Add handler"],
        )
        self.assertEqual(
            self._run("--role", "frontend-agent").stdout.strip().splitlines(),
            ["T003 Add button"],
        )
        self.assertEqual(
            self._run("--role", "qa-grill-agent").stdout.strip().splitlines(),
            ["T004 Write adversarial tests"],
        )
        coverage = self._run("--check-coverage")
        self.assertEqual(coverage.returncode, 0, msg=coverage.stderr)
        self.assertNotIn("sin rol asignado", coverage.stderr)

    def test_check_coverage_fails_when_no_task_maps_to_a_role(self) -> None:
        self._write("## Implementation\n- [ ] 1.1 Update the auth service\n")
        res = self._run("--check-coverage")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("ninguna asignada", res.stderr)

    def test_check_coverage_passes_when_nothing_is_pending(self) -> None:
        self._write("## Implementation\n- [x] 1.1 Update the auth service\n")
        res = self._run("--check-coverage")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("sin tareas pendientes", res.stdout)


if __name__ == "__main__":
    unittest.main()
