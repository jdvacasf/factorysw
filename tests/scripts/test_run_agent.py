"""Tests for .agents/scripts/run_agent.sh portable agent runner."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RUN_AGENT_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "run_agent.sh"


def _create_mock_cli(bin_dir: Path, name: str, log_file: Path) -> None:
    """Create a mock CLI executable that logs its invocation args and env."""
    script_path = bin_dir / name
    script_path.write_text(
        f"""#!/usr/bin/env python3
import json
import os
import sys

with open({str(log_file)!r}, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "cli": {name!r},
        "args": sys.argv[1:],
        "env": {{
            "AGENT_ROLE": os.environ.get("AGENT_ROLE"),
            "AGENT_PROFILE_PATH": os.environ.get("AGENT_PROFILE_PATH"),
            "AGENT_PROMPT": os.environ.get("AGENT_PROMPT"),
        }},
    }}) + "\\n")
""",
        encoding="utf-8",
    )
    script_path.chmod(script_path.stat().st_mode | stat.S_IEXEC)


class TestRunAgent(unittest.TestCase):
    """Verify portable agent dispatch behavior across runners."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.log_file = self.root / "invocations.jsonl"
        self.profile_path = self.root / "backend-agent.md"
        self.profile_path.write_text("# Profile\nRole rules here.\n", encoding="utf-8")

        for cli in ("codex", "claude", "gemini", "agy", "docker"):
            _create_mock_cli(self.bin_dir, cli, self.log_file)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run(
        self,
        args: list[str],
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:{env.get('PATH', '')}"
        for key in list(env):
            if key.startswith("AGENT_RUNNER") or key in ("AGENT_CMD", "AGENT_SANDBOX", "AGENT_DOCKER_IMAGE", "AGENT_DOCKER_NETWORK", "AGENT_LOG_DIR"):
                del env[key]
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["bash", str(RUN_AGENT_SCRIPT), *args],
            env=env,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_missing_arguments_fails(self) -> None:
        result = self._run(["backend-agent"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Uso:", result.stderr)

    def test_missing_profile_fails(self) -> None:
        missing_profile = self.root / "does-not-exist.md"
        result = self._run(["backend-agent", str(missing_profile), "Do task"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No existe el perfil", result.stderr)

    def test_default_runner_uses_codex(self) -> None:
        result = self._run(["backend-agent", str(self.profile_path), "Implement T1"])
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8").strip()
        self.assertIn('"cli": "codex"', log)
        self.assertIn('"exec"', log)
        self.assertIn(str(self.profile_path), log)
        self.assertIn("Implement T1", log)

    def test_role_specific_override_takes_precedence(self) -> None:
        result = self._run(
            ["qa-grill-agent", str(self.profile_path), "Audit feature"],
            extra_env={
                "AGENT_RUNNER": "codex",
                "AGENT_RUNNER_QA_GRILL_AGENT": "claude",
            },
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8").strip()
        self.assertIn('"cli": "claude"', log)
        self.assertIn("Audit feature", log)
        self.assertIn("Role rules here.", log)

    def test_gemini_runner_combines_profile_and_prompt(self) -> None:
        result = self._run(
            ["frontend-agent", str(self.profile_path), "Build UI"],
            extra_env={"AGENT_RUNNER": "gemini"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8").strip()
        self.assertIn('"cli": "gemini"', log)
        self.assertIn("Role rules here.", log)
        self.assertIn("Build UI", log)

    def test_agy_runner_invokes_print_auto_mode(self) -> None:
        result = self._run(
            ["db-agent", str(self.profile_path), "Add migration"],
            extra_env={"AGENT_RUNNER": "agy"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8").strip()
        self.assertIn('"cli": "agy"', log)
        self.assertIn("--print", log)
        self.assertIn("--mode", log)
        self.assertIn("auto", log)
        self.assertIn("Add migration", log)

    def test_custom_runner_executes_agent_cmd_with_env(self) -> None:
        custom_out = self.root / "custom.txt"
        result = self._run(
            ["backend-agent", str(self.profile_path), "Custom task"],
            extra_env={
                "AGENT_RUNNER": "custom",
                "AGENT_CMD": f'printf "%s|%s" "$AGENT_ROLE" "$AGENT_PROMPT" > {custom_out}',
            },
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(custom_out.read_text(encoding="utf-8"), "backend-agent|Custom task")

    def test_custom_runner_without_agent_cmd_fails(self) -> None:
        result = self._run(
            ["backend-agent", str(self.profile_path), "Custom task"],
            extra_env={"AGENT_RUNNER": "custom"},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("AGENT_CMD", result.stderr)

    def test_manual_runner_prints_instructions_without_executing_cli(self) -> None:
        result = self._run(
            ["orchestrator", str(self.profile_path), "Plan feature"],
            extra_env={"AGENT_RUNNER": "manual"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertFalse(self.log_file.exists())
        self.assertIn("orchestrator", result.stdout)
        self.assertIn(str(self.profile_path), result.stdout)
        self.assertIn("Plan feature", result.stdout)

    def test_unknown_runner_fails(self) -> None:
        result = self._run(
            ["backend-agent", str(self.profile_path), "Task"],
            extra_env={"AGENT_RUNNER": "nonexistent-cli"},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no soportado", result.stderr)

    def test_check_mode_succeeds_when_cli_present(self) -> None:
        result = self._run(["--check", "backend-agent"], extra_env={"AGENT_RUNNER": "codex"})
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_check_mode_fails_when_cli_missing_from_path(self) -> None:
        env = os.environ.copy()
        env["PATH"] = "/nonexistent-bin-dir"
        env["AGENT_RUNNER"] = "codex"
        result = subprocess.run(
            ["/usr/bin/bash", str(RUN_AGENT_SCRIPT), "--check", "backend-agent"],
            env=env,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("codex", result.stderr)

    def test_check_mode_manual_succeeds_without_cli(self) -> None:
        env = os.environ.copy()
        env["PATH"] = "/nonexistent-bin-dir"
        env["AGENT_RUNNER_QA_GRILL_AGENT"] = "manual"
        result = subprocess.run(
            ["/usr/bin/bash", str(RUN_AGENT_SCRIPT), "--check", "qa-grill-agent"],
            env=env,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_agent_log_dir_writes_log_and_meta_json(self) -> None:
        log_dir = self.root / "logs"
        result = self._run(
            ["backend-agent", str(self.profile_path), "Logged task"],
            extra_env={
                "AGENT_RUNNER": "custom",
                "AGENT_CMD": "echo hello-from-agent",
                "AGENT_LOG_DIR": str(log_dir),
            },
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log_file = log_dir / "backend-agent.log"
        meta_file = log_dir / "backend-agent.meta.json"
        self.assertTrue(log_file.is_file())
        self.assertTrue(meta_file.is_file())
        self.assertIn("hello-from-agent", log_file.read_text(encoding="utf-8"))
        import json
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        self.assertEqual(meta["role"], "backend-agent")
        self.assertEqual(meta["runner"], "custom")
        self.assertEqual(meta["exit_code"], 0)
        self.assertIsInstance(meta["duration_seconds"], int)

    def test_agent_log_dir_preserves_nonzero_exit_code(self) -> None:
        log_dir = self.root / "logs"
        result = self._run(
            ["backend-agent", str(self.profile_path), "Failing task"],
            extra_env={
                "AGENT_RUNNER": "custom",
                "AGENT_CMD": "echo boom >&2; exit 42",
                "AGENT_LOG_DIR": str(log_dir),
            },
        )
        self.assertEqual(result.returncode, 42)
        import json
        meta = json.loads((log_dir / "backend-agent.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["exit_code"], 42)

    def test_sandbox_cli_passes_flag_to_agy(self) -> None:
        result = self._run(
            ["backend-agent", str(self.profile_path), "Sandboxed agy"],
            extra_env={"AGENT_RUNNER": "agy", "AGENT_SANDBOX": "cli"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8")
        self.assertIn('"cli": "agy"', log)
        self.assertIn("--sandbox", log)

    def test_sandbox_cli_passes_workspace_write_to_codex(self) -> None:
        result = self._run(
            ["backend-agent", str(self.profile_path), "Sandboxed codex"],
            extra_env={"AGENT_RUNNER": "codex", "AGENT_SANDBOX": "cli"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8")
        self.assertIn('"cli": "codex"', log)
        self.assertIn("--sandbox", log)
        self.assertIn("workspace-write", log)

    def test_sandbox_docker_wraps_execution_with_network_none(self) -> None:
        result = self._run(
            ["backend-agent", str(self.profile_path), "Docker task"],
            extra_env={"AGENT_RUNNER": "codex", "AGENT_SANDBOX": "docker"},
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        log = self.log_file.read_text(encoding="utf-8")
        self.assertIn('"cli": "docker"', log)
        self.assertIn("--network", log)
        self.assertIn("none", log)
        self.assertIn("/workspace", log)

    def test_invalid_sandbox_mode_fails(self) -> None:
        result = self._run(
            ["backend-agent", str(self.profile_path), "Task"],
            extra_env={"AGENT_RUNNER": "codex", "AGENT_SANDBOX": "unknown"},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("AGENT_SANDBOX", result.stderr)


if __name__ == "__main__":
    unittest.main()
