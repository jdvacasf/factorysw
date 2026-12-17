"""Tests for .agents/scripts/validate_contracts.py executable contract gate."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VALIDATE_SCRIPT = REPO_ROOT / ".agents" / "scripts" / "validate_contracts.py"


class TestValidateContracts(unittest.TestCase):
    """Verify deterministic validation of OpenAPI, JSON Schema, and SQL migrations."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.contracts_dir = self.root / "knowledge" / "contracts"
        self.migrations_dir = self.root / "db" / "migrations"
        self.contracts_dir.mkdir(parents=True)
        self.migrations_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run_validator(self, *extra_args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(VALIDATE_SCRIPT), "--root", str(self.root), *extra_args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_empty_contracts_dir_passes_by_default(self) -> None:
        result = self._run_validator()
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_empty_contracts_dir_fails_when_required(self) -> None:
        result = self._run_validator("--require-contracts")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No se encontraron contratos", result.stderr)

    def test_valid_openapi_contract_passes(self) -> None:
        spec = {
            "openapi": "3.1.0",
            "info": {"title": "Orders API", "version": "1.0.0"},
            "paths": {
                "/orders": {
                    "get": {
                        "responses": {
                            "200": {"description": "List orders"},
                        }
                    }
                }
            },
        }
        (self.contracts_dir / "orders.openapi.json").write_text(
            json.dumps(spec), encoding="utf-8"
        )
        result = self._run_validator("--require-contracts")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_invalid_openapi_missing_responses_fails(self) -> None:
        spec = {
            "openapi": "3.0.3",
            "info": {"title": "Orders API", "version": "1.0.0"},
            "paths": {
                "/orders": {
                    "post": {"summary": "Create order"}
                }
            },
        }
        (self.contracts_dir / "orders.openapi.json").write_text(
            json.dumps(spec), encoding="utf-8"
        )
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("responses", result.stderr)

    def test_invalid_openapi_bad_path_prefix_fails(self) -> None:
        spec = {
            "openapi": "3.0.3",
            "info": {"title": "Orders API", "version": "1.0.0"},
            "paths": {
                "orders": {
                    "get": {"responses": {"200": {"description": "OK"}}}
                }
            },
        }
        (self.contracts_dir / "orders.openapi.json").write_text(
            json.dumps(spec), encoding="utf-8"
        )
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("debe empezar por '/'", result.stderr)

    def test_valid_json_schema_passes(self) -> None:
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {"id": {"type": "string"}},
        }
        (self.contracts_dir / "order.schema.json").write_text(
            json.dumps(schema), encoding="utf-8"
        )
        result = self._run_validator("--require-contracts")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_empty_sql_migration_fails(self) -> None:
        (self.migrations_dir / "001_empty.sql").write_text(
            "-- only a comment\n   \n", encoding="utf-8"
        )
        result = self._run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("001_empty.sql", result.stderr)


if __name__ == "__main__":
    unittest.main()
