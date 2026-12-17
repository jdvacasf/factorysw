#!/usr/bin/env python3
"""Resolve SDD specification/plan/task paths for `okf`, `speckit`, or `openspec`."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

VALID_PROVIDERS = frozenset({"okf", "speckit", "openspec"})


def _resolve_speckit_dir(root: Path, feature_id: str) -> str:
    """Resolve `specs/<feature-id>` or a unique `specs/<feature-id>-*` match."""
    specs_root = root / "specs"
    exact = specs_root / feature_id
    if exact.is_dir() or not specs_root.is_dir():
        return f"specs/{feature_id}"

    matches = sorted(
        p.name for p in specs_root.iterdir()
        if p.is_dir() and p.name.startswith(f"{feature_id}-")
    )
    if len(matches) == 1:
        return f"specs/{matches[0]}"
    if len(matches) > 1:
        raise ValueError(
            f"Directorio Spec Kit ambiguo para '{feature_id}': "
            f"{', '.join(matches)} (deje una sola coincidencia o cree specs/{feature_id})"
        )
    return f"specs/{feature_id}"


def resolve_sdd_paths(feature_id: str, provider: str, root: Path) -> dict[str, str]:
    """Return a dictionary of SDD paths for the requested provider."""
    if provider not in VALID_PROVIDERS:
        raise ValueError(
            f"Proveedor SDD '{provider}' no soportado (use: okf, speckit, openspec)"
        )

    state_dir = f"knowledge/specs/{feature_id}"
    status_file = f"{state_dir}/status.md"
    qa_report_file = f"{state_dir}/qa-report.json"
    retrospective_file = f"{state_dir}/retrospective.md"

    if provider == "okf":
        spec_dir = state_dir
        spec_file = f"{spec_dir}/spec.md"
        plan_file = f"{spec_dir}/plan.md"
        tasks_file = plan_file
        constitution_file = ""
    elif provider == "speckit":
        spec_dir = _resolve_speckit_dir(root, feature_id)
        spec_file = f"{spec_dir}/spec.md"
        plan_file = f"{spec_dir}/plan.md"
        tasks_file = f"{spec_dir}/tasks.md"
        const_path = root / ".specify" / "memory" / "constitution.md"
        constitution_file = ".specify/memory/constitution.md" if const_path.is_file() else ""
    else:  # openspec
        spec_dir = f"openspec/changes/{feature_id}"
        spec_file = f"{spec_dir}/proposal.md"
        plan_file = f"{spec_dir}/design.md"
        tasks_file = f"{spec_dir}/tasks.md"
        constitution_file = ""

    return {
        "SDD_PROVIDER": provider,
        "SDD_SPEC_DIR": spec_dir,
        "SDD_SPEC_FILE": spec_file,
        "SDD_PLAN_FILE": plan_file,
        "SDD_TASKS_FILE": tasks_file,
        "SDD_STATE_DIR": state_dir,
        "SDD_STATUS_FILE": status_file,
        "SDD_QA_REPORT_FILE": qa_report_file,
        "SDD_RETROSPECTIVE_FILE": retrospective_file,
        "SDD_CONSTITUTION_FILE": constitution_file,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint outputting either JSON or shell variable assignments."""
    parser = argparse.ArgumentParser(description="Resuelve rutas SDD según el proveedor.")
    parser.add_argument("--feature", required=True, help="Identificador de la feature")
    parser.add_argument(
        "--provider",
        default=os.environ.get("SDD_PROVIDER", "okf"),
        help="Proveedor SDD: okf | speckit | openspec",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Raíz del repositorio")
    parser.add_argument("--format", choices=("env", "json"), default="env", help="Formato de salida")
    args = parser.parse_args(argv)

    try:
        resolved = resolve_sdd_paths(args.feature, args.provider, args.root)
    except ValueError as exc:
        print(f"Error SDD: {exc}", file=sys.stderr)
        return 1

    if args.format == "json":
        print(json.dumps(resolved, indent=2, ensure_ascii=False))
    else:
        for key, value in resolved.items():
            print(f"{key}={shlex.quote(value)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
