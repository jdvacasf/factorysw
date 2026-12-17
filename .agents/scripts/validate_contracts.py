#!/usr/bin/env python3
"""Deterministic validator for executable contracts in Block A.

Validates OpenAPI 3.x JSON contracts (`knowledge/contracts/*.openapi.json`),
JSON Schema files (`knowledge/contracts/*.schema.json`), and SQL migrations
(`db/migrations/*.sql`) before Block B specialists start in parallel.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "options", "head", "trace"})


class ContractValidationError(Exception):
    """Raised when a contract or migration file fails structural validation."""


def _load_json_object(path: Path) -> dict[str, Any]:
    """Load and parse a JSON file, ensuring the root value is a JSON object."""
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ContractValidationError(f"{path}: JSON inválido ({exc})") from exc

    if not isinstance(data, dict):
        raise ContractValidationError(f"{path}: la raíz del contrato debe ser un objeto JSON")
    return data


def validate_openapi_contract(path: Path) -> None:
    """Validate structural requirements of an OpenAPI 3.x JSON specification."""
    spec = _load_json_object(path)

    version = spec.get("openapi")
    if not isinstance(version, str) or not version.startswith("3."):
        raise ContractValidationError(f"{path}: el campo 'openapi' debe ser una cadena '3.x'")

    info = spec.get("info")
    if not isinstance(info, dict) or not info.get("title") or not info.get("version"):
        raise ContractValidationError(f"{path}: 'info.title' e 'info.version' son obligatorios")

    paths = spec.get("paths")
    if not isinstance(paths, dict):
        raise ContractValidationError(f"{path}: el campo 'paths' debe ser un objeto")

    for route, path_item in paths.items():
        if not isinstance(route, str) or not route.startswith("/"):
            raise ContractValidationError(f"{path}: la ruta '{route}' debe empezar por '/'")
        if not isinstance(path_item, dict):
            raise ContractValidationError(f"{path}: el nodo de ruta '{route}' debe ser un objeto")

        for method, operation in path_item.items():
            if method.lower() not in HTTP_METHODS:
                continue
            if not isinstance(operation, dict):
                raise ContractValidationError(f"{path}: {method.upper()} {route} debe ser un objeto")
            responses = operation.get("responses")
            if not isinstance(responses, dict) or not responses:
                raise ContractValidationError(
                    f"{path}: {method.upper()} {route} debe definir 'responses' no vacío"
                )
            for status_code, response_obj in responses.items():
                if not isinstance(response_obj, dict) or "description" not in response_obj:
                    raise ContractValidationError(
                        f"{path}: respuesta '{status_code}' en {method.upper()} {route} requiere 'description'"
                    )


def validate_json_schema(path: Path) -> None:
    """Validate structural requirements of a JSON Schema file."""
    schema = _load_json_object(path)
    if not any(key in schema for key in ("$schema", "type", "properties", "$defs", "definitions")):
        raise ContractValidationError(
            f"{path}: esquema JSON sin 'type', 'properties', '$schema' ni definiciones"
        )


def validate_sql_migration(path: Path) -> None:
    """Ensure SQL migration files contain at least one non-comment SQL statement."""
    with path.open("r", encoding="utf-8") as fh:
        lines = fh.readlines()

    meaningful_lines = [
        line.strip()
        for line in lines
        if line.strip() and not line.strip().startswith("--")
    ]
    if not meaningful_lines:
        raise ContractValidationError(f"{path}: la migración SQL está vacía o solo contiene comentarios")


def validate_repository_contracts(root: Path, require_contracts: bool = False) -> list[Path]:
    """Validate all executable contracts and SQL migrations under the given root."""
    contracts_dir = root / "knowledge" / "contracts"
    migrations_dir = root / "db" / "migrations"

    openapi_files = sorted(contracts_dir.glob("*.openapi.json")) if contracts_dir.is_dir() else []
    schema_files = sorted(contracts_dir.glob("*.schema.json")) if contracts_dir.is_dir() else []
    sql_files = sorted(migrations_dir.glob("*.sql")) if migrations_dir.is_dir() else []

    if require_contracts and not (openapi_files or schema_files):
        raise ContractValidationError(
            f"No se encontraron contratos ejecutables (*.openapi.json / *.schema.json) en {contracts_dir}"
        )

    validated: list[Path] = []
    for openapi_file in openapi_files:
        validate_openapi_contract(openapi_file)
        validated.append(openapi_file)

    for schema_file in schema_files:
        validate_json_schema(schema_file)
        validated.append(schema_file)

    for sql_file in sql_files:
        validate_sql_migration(sql_file)
        validated.append(sql_file)

    return validated


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for executable contract validation."""
    parser = argparse.ArgumentParser(description="Valida contratos ejecutables (OpenAPI, JSON Schema y SQL).")
    parser.add_argument("--root", type=Path, default=Path("."), help="Raíz del repositorio")
    parser.add_argument(
        "--require-contracts",
        action="store_true",
        help="Falla si no existe ningún archivo *.openapi.json o *.schema.json en knowledge/contracts/",
    )
    args = parser.parse_args(argv)

    try:
        validated = validate_repository_contracts(args.root, require_contracts=args.require_contracts)
    except ContractValidationError as exc:
        print(f"Error de contrato: {exc}", file=sys.stderr)
        return 1

    print(f"✓ Contratos validados correctamente ({len(validated)} archivo(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
