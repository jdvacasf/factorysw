#!/usr/bin/env python3
"""Parse structured QA verdict (`qa-report.json`) for bounded retry loops.

Exit codes:
  0: QA status is PASS.
  1: QA status is REJECT.
  2: Missing file or invalid report structure.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

VALID_ROLES = frozenset({"db-agent", "backend-agent", "frontend-agent"})


def parse_qa_verdict(report_path: Path) -> tuple[str, list[str]]:
    """Load and validate `qa-report.json`, returning `(status, failed_roles)`."""
    if not report_path.is_file():
        raise FileNotFoundError(f"No existe el informe QA: {report_path}")

    with report_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    if not isinstance(data, dict):
        raise ValueError("El informe QA debe ser un objeto JSON")

    status = data.get("status")
    if status not in ("PASS", "REJECT"):
        raise ValueError(f"Estado QA inválido '{status}' (esperado: PASS o REJECT)")

    raw_roles = data.get("failed_roles", [])
    if not isinstance(raw_roles, list):
        raise ValueError("'failed_roles' debe ser una lista")

    failed_roles: list[str] = []
    for role in raw_roles:
        if not isinstance(role, str) or role not in VALID_ROLES:
            raise ValueError(f"Rol inválido en 'failed_roles': '{role}'")
        if role not in failed_roles:
            failed_roles.append(role)

    return status, failed_roles


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for parsing `qa-report.json`."""
    parser = argparse.ArgumentParser(description="Parsea el veredicto QA estructurado.")
    parser.add_argument("report_path", type=Path, help="Ruta a qa-report.json")
    parser.add_argument(
        "--print-roles",
        action="store_true",
        help="Imprime los roles fallidos (uno por línea) si status es REJECT",
    )
    args = parser.parse_args(argv)

    try:
        status, failed_roles = parse_qa_verdict(args.report_path)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error QA verdict: {exc}", file=sys.stderr)
        return 2

    if status == "PASS":
        return 0

    if args.print_roles:
        for role in failed_roles:
            print(role)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
