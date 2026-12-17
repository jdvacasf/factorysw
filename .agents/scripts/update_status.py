#!/usr/bin/env python3
"""Deterministic updater for OKF `knowledge/specs/<feature-id>/status.md`."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

TABLE_HEADER = "| Tarea | Agente | Estado | Rama | Notas |"
TABLE_SEP = "|-------|--------|--------|------|-------|"


def _build_initial_status(feature_id: str, today: str) -> str:
    """Create initial OKF-compliant `status.md` content."""
    return (
        "---\n"
        f"id: {feature_id}-status\n"
        "domain: specs\n"
        "owner: orchestrator\n"
        f"tags: [status, {feature_id}]\n"
        f"updated_at: {today}\n"
        "---\n"
        f"# Estado de Ejecución: {feature_id}\n\n"
        f"{TABLE_HEADER}\n"
        f"{TABLE_SEP}\n"
    )


def update_status_file(
    status_path: Path,
    feature_id: str,
    task: str,
    agent: str,
    state: str,
    branch: str,
    notes: str = "",
) -> None:
    """Insert or update a `(task, agent)` row in `status.md` deterministically."""
    today = date.today().isoformat()
    status_path.parent.mkdir(parents=True, exist_ok=True)

    if status_path.is_file():
        content = status_path.read_text(encoding="utf-8")
    else:
        content = _build_initial_status(feature_id, today)

    safe_notes = notes.replace("|", "\\|").strip()
    new_row = f"| {task} | {agent} | {state} | {branch} | {safe_notes} |"
    row_prefix = f"| {task} | {agent} |"

    lines = content.splitlines()
    updated_lines: list[str] = []
    replaced = False

    for line in lines:
        if line.startswith(row_prefix):
            updated_lines.append(new_row)
            replaced = True
        elif line.startswith("updated_at:"):
            updated_lines.append(f"updated_at: {today}")
        else:
            updated_lines.append(line)

    if not replaced:
        if TABLE_HEADER not in updated_lines:
            if updated_lines and updated_lines[-1] != "":
                updated_lines.append("")
            updated_lines.extend([TABLE_HEADER, TABLE_SEP])
        updated_lines.append(new_row)

    status_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for updating `status.md`."""
    parser = argparse.ArgumentParser(description="Actualiza una fila en status.md.")
    parser.add_argument("status_path", type=Path, help="Ruta a status.md")
    parser.add_argument("--feature", required=True, help="Identificador de la feature")
    parser.add_argument("--task", required=True, help="Identificador de tarea (ej. A.1)")
    parser.add_argument("--agent", required=True, help="Rol del agente")
    parser.add_argument("--state", required=True, help="Estado de la tarea")
    parser.add_argument("--branch", required=True, help="Rama de trabajo")
    parser.add_argument("--notes", default="", help="Notas adicionales")
    args = parser.parse_args(argv)

    update_status_file(
        status_path=args.status_path,
        feature_id=args.feature,
        task=args.task,
        agent=args.agent,
        state=args.state,
        branch=args.branch,
        notes=args.notes,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
