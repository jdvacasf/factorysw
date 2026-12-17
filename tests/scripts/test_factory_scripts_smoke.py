"""End-to-end smoke tests for the factory orchestration scripts.

Each test runs the real scripts inside a throwaway copy of the repository with
`AGENT_RUNNER=manual`, so no external CLI or network access is required.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
INIT_SCRIPT = ".agents/scripts/orchestrator_init.sh"
DISPATCH_SCRIPT = ".agents/scripts/dispatch_all.sh"
WORKTREE_SCRIPT = ".agents/scripts/dispatch_worktree.sh"


class _RepoCopyTestCase(unittest.TestCase):
    """Base fixture: a committed copy of the repository with fake OKF skills."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.repo = Path(self.temp_dir.name) / "repo"
        shutil.copytree(
            REPO_ROOT,
            self.repo,
            ignore=shutil.ignore_patterns(".git", ".worktrees", "__pycache__", "*.pyc"),
        )
        # dispatch_worktree.sh only checks that these directories exist.
        for skill in ("okf-official", "okf-retriever"):
            (self.repo / ".agents" / "skills" / skill).mkdir(parents=True)
        self._git("init", "-q", "-b", "main")
        self._git("add", "-A")
        self._git(
            "-c",
            "user.name=Smoke",
            "-c",
            "user.email=smoke@local",
            "commit",
            "-q",
            "-m",
            "baseline",
        )
        self._git("config", "user.name", "Smoke")
        self._git("config", "user.email", "smoke@local")

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=True,
        )

    def _commit_all(self, message: str) -> None:
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message)

    def _run_script(
        self,
        script: str,
        *args: str,
        env_overrides: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop("SDD_PROVIDER", None)
        env["AGENT_RUNNER"] = "manual"
        if env_overrides:
            env.update(env_overrides)
        return subprocess.run(
            ["bash", script, *args],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )


class OrchestratorInitSmokeTest(_RepoCopyTestCase):
    """Verify draft creation and provider adoption in `orchestrator_init.sh`."""

    def test_okf_default_creates_drafts_and_worktree(self) -> None:
        result = self._run_script(
            INIT_SCRIPT, "feat-900", "Cancelar pedido", "inventory", "main"
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        spec = self.repo / "knowledge" / "specs" / "feat-900" / "spec.md"
        self.assertTrue(spec.is_file())
        self.assertIn("id: spec-feat-900", spec.read_text(encoding="utf-8"))
        self.assertTrue((self.repo / ".worktrees" / "feat-900" / "orchestrator").is_dir())

        # Los borradores ya están commiteados y son visibles dentro del worktree.
        worktree_spec = (
            self.repo
            / ".worktrees"
            / "feat-900"
            / "orchestrator"
            / "knowledge"
            / "specs"
            / "feat-900"
            / "spec.md"
        )
        self.assertTrue(worktree_spec.is_file())
        self.assertEqual(self._git("status", "--porcelain").stdout.strip(), "")
        log = self._git("log", "--oneline")
        self.assertIn("scaffold feat-900 specification", log.stdout)

    def test_speckit_from_existing_adopts_spec_without_overwrite(self) -> None:
        spec_dir = self.repo / "specs" / "001-demo"
        spec_dir.mkdir(parents=True)
        original = "# Spec Kit spec\n\n## User Scenarios\n"
        (spec_dir / "spec.md").write_text(original, encoding="utf-8")
        (spec_dir / "plan.md").write_text("# Plan\n", encoding="utf-8")
        (spec_dir / "tasks.md").write_text(
            "## DB\n- [ ] T001 [db] Create migration\n", encoding="utf-8"
        )
        self._commit_all("seed speckit spec")

        result = self._run_script(
            INIT_SCRIPT,
            "001",
            "Cancelar pedido",
            "inventory",
            "main",
            "--sdd",
            "speckit",
            "--from-existing",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual((spec_dir / "spec.md").read_text(encoding="utf-8"), original)
        self.assertTrue((self.repo / "knowledge" / "specs" / "001" / "status.md").is_file())
        worktree_status = (
            self.repo
            / ".worktrees"
            / "001"
            / "orchestrator"
            / "knowledge"
            / "specs"
            / "001"
            / "status.md"
        )
        self.assertTrue(worktree_status.is_file())
        self.assertEqual(self._git("status", "--porcelain").stdout.strip(), "")

    def test_speckit_without_spec_fails_without_creating_state(self) -> None:
        result = self._run_script(
            INIT_SCRIPT, "002", "Cancelar pedido", "inventory", "main", "--sdd", "speckit"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no existe", result.stderr)
        self.assertIn("plantillas OKF", result.stderr)
        self.assertFalse((self.repo / "specs" / "002" / "spec.md").exists())
        self.assertFalse(
            (self.repo / "knowledge" / "specs" / "002" / "status.md").exists()
        )

    def test_openspec_without_proposal_fails_without_creating_state(self) -> None:
        result = self._run_script(
            INIT_SCRIPT, "003", "Cancelar pedido", "inventory", "main", "--sdd", "openspec"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("openspec/changes/003/proposal.md", result.stderr)
        self.assertFalse(
            (self.repo / "knowledge" / "specs" / "003" / "status.md").exists()
        )

    def test_speckit_does_not_scaffold_okf_templates(self) -> None:
        spec_dir = self.repo / "specs" / "004-solo-spec"
        spec_dir.mkdir(parents=True)
        (spec_dir / "spec.md").write_text("# Native spec\n", encoding="utf-8")
        self._commit_all("seed spec only")

        result = self._run_script(
            INIT_SCRIPT, "004", "Cancelar pedido", "inventory", "main", "--sdd", "speckit"
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("Adoptando especificación existente", result.stdout)
        self.assertFalse((spec_dir / "plan.md").exists())
        self.assertFalse((spec_dir / "tasks.md").exists())

        status = (
            self.repo / "knowledge" / "specs" / "004" / "status.md"
        ).read_text(encoding="utf-8")
        self.assertIn("depends_on: []", status)
        self.assertIn("| DB | db-agent |", status)
        self.assertIn("| QA | qa-grill-agent |", status)
        self.assertNotIn("| A.1 |", status)

        okf = subprocess.run(
            [sys.executable, ".agents/scripts/validate_okf.py", "--root", "."],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(okf.returncode, 0, msg=okf.stderr)


class DispatchAllSmokeTest(_RepoCopyTestCase):
    """Verify `dispatch_all.sh` persists Spec Kit task marks in Git."""

    def test_speckit_dispatch_persists_task_marks(self) -> None:
        tasks_dir = self.repo / "specs" / "feat-900"
        tasks_dir.mkdir(parents=True)
        tasks_file = tasks_dir / "tasks.md"
        tasks_file.write_text(
            "## DB\n- [ ] T001 [db] Create migration\n\n"
            "## Backend\n- [ ] T002 [backend] Add endpoint\n\n"
            "## Frontend\n- [ ] T003 [frontend] Add button\n",
            encoding="utf-8",
        )
        self._commit_all("seed tasks")
        self._git("branch", "factory/feat-900-base", "main")

        result = self._run_script(
            DISPATCH_SCRIPT, "feat-900", "--sdd", "speckit"
        )
        self.assertEqual(
            result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}"
        )
        self.assertIn("QA APROBADO", result.stdout)

        content = tasks_file.read_text(encoding="utf-8")
        for task_id in ("T001", "T002", "T003"):
            self.assertIn(f"- [x] {task_id}", content)

        tasks_status = self._git(
            "status", "--porcelain", "--", "specs/feat-900/tasks.md"
        )
        self.assertEqual(tasks_status.stdout.strip(), "")

        log = self._git("log", "--oneline")
        for role in ("db-agent", "backend-agent", "frontend-agent"):
            self.assertIn(f"mark {role} tasks done", log.stdout)

        status = (
            self.repo / "knowledge" / "specs" / "feat-900" / "status.md"
        ).read_text(encoding="utf-8")
        self.assertIn("| DB | db-agent |", status)
        self.assertIn("| Backend | backend-agent |", status)
        self.assertIn("| Frontend | frontend-agent |", status)
        self.assertIn("| QA | qa-grill-agent |", status)
        self.assertNotIn("| A.1 |", status)

        branch = self._git("rev-parse", "--abbrev-ref", "HEAD")
        self.assertEqual(branch.stdout.strip(), "factory/feat-900-rc")

        # status.md is committed on the RC (no untracked state left behind).
        status_dirty = self._git(
            "status", "--porcelain", "--", "knowledge/specs/feat-900"
        )
        self.assertEqual(status_dirty.stdout.strip(), "")
        for phase in ("bloque-a", "rc", "qa-pass"):
            self.assertIn(f"update feat-900 status ({phase})", log.stdout)

        # QA se despacha desde la RC, así que su worktree contiene backend/frontend
        # y su HEAD es ancestro de la RC final (que además guarda el estado QA).
        qa_worktree = self.repo / ".worktrees" / "feat-900" / "qa-grill-agent"
        qa_head = subprocess.run(
            ["git", "-C", str(qa_worktree), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        rc_head = self._git("rev-parse", "factory/feat-900-rc").stdout.strip()
        ancestor = subprocess.run(
            ["git", "merge-base", "--is-ancestor", qa_head, rc_head],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ancestor.returncode, 0, msg="QA HEAD no es ancestro de la RC")


class QaIntegrationSmokeTest(_RepoCopyTestCase):
    """Verify the QA branch (tests + report) is merged into the RC on PASS."""

    def test_qa_branch_is_merged_into_rc(self) -> None:
        spec_dir = self.repo / "specs" / "feat-901"
        spec_dir.mkdir(parents=True)
        (spec_dir / "tasks.md").write_text(
            "## DB\n- [ ] T001 [db] Create migration\n\n"
            "## Backend\n- [ ] T002 [backend] Add endpoint\n\n"
            "## Frontend\n- [ ] T003 [frontend] Add button\n",
            encoding="utf-8",
        )
        self._commit_all("seed tasks")
        self._git("branch", "factory/feat-901-base", "main")

        qa_cmd = (
            "mkdir -p tests/qa knowledge/specs/feat-901 && "
            "printf 'def test_acceptance():\\n    assert True\\n' "
            "> tests/qa/test_acceptance.py && "
            "printf '{\"status\":\"PASS\",\"failed_roles\":[]}\\n' "
            "> knowledge/specs/feat-901/qa-report.json && "
            "git add tests/qa knowledge/specs/feat-901/qa-report.json && "
            "git -c user.name=QA -c user.email=qa@local "
            "commit -q -m 'test(qa): adversarial audit'"
        )
        result = self._run_script(
            DISPATCH_SCRIPT,
            "feat-901",
            "--sdd",
            "speckit",
            env_overrides={
                "AGENT_RUNNER_QA_GRILL_AGENT": "custom",
                "AGENT_CMD": qa_cmd,
            },
        )
        self.assertEqual(
            result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}"
        )
        self.assertIn("QA APROBADO", result.stdout)

        # Los tests y el informe del QA viajan con la RC.
        self.assertTrue((self.repo / "tests" / "qa" / "test_acceptance.py").is_file())
        report = self.repo / "knowledge" / "specs" / "feat-901" / "qa-report.json"
        self.assertTrue(report.is_file())
        log = self._git("log", "--oneline")
        self.assertIn("test(qa): adversarial audit", log.stdout)
        self.assertIn("merge: qa audit for feat-901", log.stdout)
        self.assertIn("update feat-901 status (qa-pass)", log.stdout)
        tracked = self._git(
            "ls-files", "--error-unmatch", str(report.relative_to(self.repo))
        )
        self.assertEqual(tracked.returncode, 0)

        self.assertEqual(self._git("status", "--porcelain").stdout.strip(), "")


class QaLoopSmokeTest(_RepoCopyTestCase):
    """Verify the bounded REJECT -> retry -> PASS QA loop end to end."""

    def test_reject_then_pass_retries_the_failed_role(self) -> None:
        feature = "feat-902"
        spec_dir = self.repo / "specs" / feature
        spec_dir.mkdir(parents=True)
        (spec_dir / "tasks.md").write_text(
            "## DB\n- [ ] T001 [db] Create migration\n\n"
            "## Backend\n- [ ] T002 [backend] Add endpoint\n\n"
            "## Frontend\n- [ ] T003 [frontend] Add button\n",
            encoding="utf-8",
        )
        self._commit_all("seed tasks")
        self._git("branch", f"factory/{feature}-base", "main")

        agent_script = Path(self.temp_dir.name) / "fake_agent.sh"
        agent_script.write_text(
            """#!/usr/bin/env bash
set -euo pipefail
case "$AGENT_ROLE" in
  qa-grill-agent)
    count=0
    [[ -f "$QA_COUNTER_FILE" ]] && count="$(cat "$QA_COUNTER_FILE")"
    count=$((count + 1))
    printf '%s\\n' "$count" > "$QA_COUNTER_FILE"
    mkdir -p "tests/qa" "knowledge/specs/feat-902"
    printf 'def test_acceptance():\\n    assert True\\n' > "tests/qa/test_acceptance.py"
    # El segundo PASS exige ver el fix: detecta un worktree de QA obsoleto.
    if [[ "$count" -eq 1 || ! -f "src/backend/fix.py" ]]; then
      printf '{"status":"REJECT","failed_roles":["backend-agent"]}\\n' \\
        > "knowledge/specs/feat-902/qa-report.json"
    else
      printf '{"status":"PASS","failed_roles":[]}\\n' \\
        > "knowledge/specs/feat-902/qa-report.json"
    fi
    git add "tests/qa" "knowledge/specs/feat-902/qa-report.json"
    git -c user.name=QA -c user.email=qa@local commit -q -m "test(qa): audit iteration ${count}"
    ;;
  backend-agent)
    # La primera pasada (Bloque B) no hace nada, como el runner manual.
    case "$AGENT_PROMPT" in
      *"No rehagas tareas ya marcadas [x]"*) ;;
      *) exit 0 ;;
    esac
    printf '%s\\n' "$AGENT_PROMPT" >> "$RETRY_PROMPT_FILE"
    mkdir -p src/backend
    printf 'print("fixed")\\n' > src/backend/fix.py
    git add src/backend/fix.py
    git -c user.name=Backend -c user.email=backend@local \\
      commit -q -m "fix(backend): address qa findings"
    ;;
  *)
    echo "Rol inesperado en el agente falso: $AGENT_ROLE" >&2
    exit 1
    ;;
esac
""",
            encoding="utf-8",
        )

        counter = Path(self.temp_dir.name) / "qa-count.txt"
        retry_prompt = Path(self.temp_dir.name) / "retry-prompt.txt"
        result = self._run_script(
            DISPATCH_SCRIPT,
            feature,
            "--sdd",
            "speckit",
            env_overrides={
                "AGENT_RUNNER_QA_GRILL_AGENT": "custom",
                "AGENT_RUNNER_BACKEND_AGENT": "custom",
                "AGENT_CMD": f"bash {shlex.quote(str(agent_script))}",
                "QA_COUNTER_FILE": str(counter),
                "RETRY_PROMPT_FILE": str(retry_prompt),
            },
        )
        self.assertEqual(
            result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}"
        )
        self.assertIn("QA rechazó la entrega", result.stdout)
        self.assertIn("Iteración QA 2/2", result.stdout)
        self.assertIn("QA APROBADO", result.stdout)
        self.assertEqual(counter.read_text(encoding="utf-8").strip(), "2")

        # El reintento recibe tasks.md + qa-report.json, no un ancla de plan.md.
        prompt = retry_prompt.read_text(encoding="utf-8")
        self.assertIn(f"specs/{feature}/tasks.md", prompt)
        self.assertIn("qa-report.json", prompt)
        self.assertIn("No rehagas tareas ya marcadas [x]", prompt)
        self.assertIn("backend-agent", prompt)
        self.assertNotIn("qa-fix-", prompt)

        log = self._git("log", "--oneline")
        self.assertIn("fix(backend): address qa findings", log.stdout)
        self.assertIn(
            f"merge: qa fix (backend-agent iter 1) for {feature}", log.stdout
        )
        self.assertIn("test(qa): audit iteration 2", log.stdout)
        self.assertIn(f"merge: qa audit for {feature}", log.stdout)

        report = json.loads(
            (self.repo / "knowledge" / "specs" / feature / "qa-report.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(self._git("status", "--porcelain").stdout.strip(), "")


class DispatchWorktreeSmokeTest(_RepoCopyTestCase):
    """Verify the optional base ref and forced worktree reset."""

    def test_base_ref_and_worktree_reset(self) -> None:
        self._git("branch", "factory/feat-900-base", "main")
        self._git("checkout", "-q", "-b", "factory/feat-900-rc")
        (self.repo / "rc-marker.txt").write_text("rc\n", encoding="utf-8")
        self._commit_all("rc marker")
        self._git("checkout", "-q", "main")

        result = self._run_script(
            WORKTREE_SCRIPT,
            "feat-900",
            "qa-grill-agent",
            "--mode audit",
            "factory/feat-900-rc",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        worktree = self.repo / ".worktrees" / "feat-900" / "qa-grill-agent"
        self.assertTrue((worktree / "rc-marker.txt").is_file())
        head = subprocess.run(
            ["git", "-C", str(worktree), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        rc_head = self._git("rev-parse", "factory/feat-900-rc").stdout.strip()
        self.assertEqual(head, rc_head)

        (worktree / "stale.txt").write_text("stale\n", encoding="utf-8")
        reset = self._run_script(
            WORKTREE_SCRIPT,
            "feat-900",
            "qa-grill-agent",
            "--mode audit",
            "factory/feat-900-rc",
            env_overrides={"WORKTREE_RESET": "1"},
        )
        self.assertEqual(reset.returncode, 0, msg=reset.stderr)
        self.assertFalse((worktree / "stale.txt").exists())


if __name__ == "__main__":
    unittest.main()
