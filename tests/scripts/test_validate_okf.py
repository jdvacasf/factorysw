"""Tests for .agents/scripts/validate_okf.py OKF knowledge graph quality gate."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VALIDATE_OKF_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "validate_okf.py"


class TestValidateOKF(unittest.TestCase):
    """Verify deterministic OKF frontmatter, dependency, and link validation."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.knowledge_dir = self.root / "knowledge"
        self.knowledge_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _write_md(self, rel_path: str, content: str) -> Path:
        path = self.knowledge_dir / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def _run_validator(self, *extra_args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(VALIDATE_OKF_SCRIPT), "--root", str(self.root), *extra_args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_valid_okf_corpus_passes(self) -> None:
        self._write_md("index.md", "# Root\n\n- [Core](domain/core/rules.md)\n")
        self._write_md(
            "domain/core/rules.md",
            "---\nid: core-rules\ndomain: core\nupdated_at: 2026-12-14\n---\n# Core\n",
        )
        self._write_md(
            "domain/auth/rules.md",
            "---\nid: auth-rules\ndomain: auth\ndepends_on: [core-rules]\nupdated_at: 2026-12-14\n---\n"
            "# Auth\nSee [Core](../core/rules.md#section).\n",
        )
        result = self._run_validator("--json")
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["nodes_count"], 2)
        self.assertEqual(report["errors"], [])

    def test_duplicate_node_id_fails(self) -> None:
        self._write_md(
            "a.md",
            "---\nid: dup-id\ndomain: core\nupdated_at: 2026-12-14\n---\n# A\n",
        )
        self._write_md(
            "b.md",
            "---\nid: dup-id\ndomain: auth\nupdated_at: 2026-12-14\n---\n# B\n",
        )
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dup-id", result.stderr)

    def test_missing_frontmatter_on_non_index_fails(self) -> None:
        self._write_md("domain/core/rules.md", "# No frontmatter\n")
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("frontmatter", result.stderr.lower())

    def test_broken_depends_on_fails(self) -> None:
        self._write_md(
            "domain/auth/rules.md",
            "---\nid: auth-rules\ndomain: auth\ndepends_on: [missing-node]\nupdated_at: 2026-12-14\n---\n# Auth\n",
        )
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing-node", result.stderr)

    def test_broken_relative_markdown_link_fails(self) -> None:
        self._write_md("index.md", "# Root\n- [Missing](domain/missing.md)\n")
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("domain/missing.md", result.stderr)

    def test_links_inside_code_blocks_are_ignored(self) -> None:
        self._write_md(
            "index.md",
            "# Root\n```markdown\n[Example](does/not/exist.md)\n```\n",
        )
        result = self._run_validator()
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_missing_knowledge_directory_fails(self) -> None:
        self.knowledge_dir.rmdir()
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("knowledge", result.stderr)


if __name__ == "__main__":
    unittest.main()
