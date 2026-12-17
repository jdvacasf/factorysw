#!/usr/bin/env python3
"""Parse and update role-specific checklist tasks in Spec Kit / OpenSpec `tasks.md`.

Role inference order for each pending checkbox:
  1. Explicit `[db]` / `[backend]` / `[frontend]` / `[qa]` tag in the task text.
  2. File paths inside the task (`db/`, `src/api/`, `tests/qa/`, `.tsx`, ...).
  3. Current `## Section` heading (`## Backend`, `## QA`, ...).

Spec Kit parallel/story markers (`[P]`, `[US1]`) are ignored on purpose.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

CHECKBOX_RE = re.compile(r"^(\s*[-*]\s+)\[([ xX])\](\s+)(.+)$")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$")
TAG_RE = re.compile(r"\[([a-z0-9_-]+)\]", re.IGNORECASE)

VALID_ROLES: tuple[str, ...] = (
    "db-agent",
    "backend-agent",
    "frontend-agent",
    "qa-grill-agent",
)

TAG_ROLE_MAP: dict[str, str] = {
    "db": "db-agent",
    "bbdd": "db-agent",
    "database": "db-agent",
    "migrations": "db-agent",
    "db-agent": "db-agent",
    "backend": "backend-agent",
    "be": "backend-agent",
    "backend-agent": "backend-agent",
    "frontend": "frontend-agent",
    "fe": "frontend-agent",
    "ui": "frontend-agent",
    "frontend-agent": "frontend-agent",
    "qa": "qa-grill-agent",
    "audit": "qa-grill-agent",
    "e2e": "qa-grill-agent",
    "qa-grill-agent": "qa-grill-agent",
}

SECTION_ROLE_WORDS: dict[str, tuple[str, ...]] = {
    "db-agent": (
        "db",
        "bbdd",
        "database",
        "databases",
        "datos",
        "migrations",
        "migration",
        "migraciones",
        "sql",
    ),
    "backend-agent": ("backend", "api", "apis", "server", "servidor"),
    "frontend-agent": ("frontend", "ui", "client", "cliente", "web"),
    "qa-grill-agent": ("qa", "audit", "auditoria", "auditoría", "e2e"),
}

# Palabras que pueden acompañar a un rol en un encabezado sin cambiar su significado
# (`## Phase 2: Backend`, `## Base de Datos`, `## QA Tests`, ...).
SECTION_FILLER_WORDS: frozenset[str] = frozenset(
    {
        "and",
        "base",
        "block",
        "bloque",
        "cambios",
        "capa",
        "changes",
        "de",
        "del",
        "design",
        "diseno",
        "diseño",
        "en",
        "etapa",
        "fase",
        "for",
        "impl",
        "implementation",
        "implementacion",
        "implementación",
        "in",
        "integration",
        "integracion",
        "integración",
        "layer",
        "of",
        "para",
        "part",
        "parte",
        "paso",
        "phase",
        "prueba",
        "pruebas",
        "seccion",
        "sección",
        "section",
        "stage",
        "step",
        "task",
        "tasks",
        "tarea",
        "tareas",
        "test",
        "testing",
        "tests",
        "the",
        "trabajo",
        "work",
        "y",
    }
)

SECTION_WORD_ROLE: dict[str, str] = {
    word: role for role, words in SECTION_ROLE_WORDS.items() for word in words
}

# Ordered by precedence: the first path family found wins.
PATH_ROLE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "db-agent",
        re.compile(r"(?:^|[^\w/])db/|\.sql\b|(?:^|[^\w/])migrations?/"),
    ),
    (
        "qa-grill-agent",
        re.compile(r"(?:^|[^\w/])(?:tests/qa/|qa-report)"),
    ),
    (
        "backend-agent",
        re.compile(r"(?:^|[^\w/])(?:src/(?:backend|api)|tests/backend)/"),
    ),
    (
        "frontend-agent",
        re.compile(r"(?:^|[^\w/])(?:src/frontend|tests/frontend)/|\.(?:tsx|jsx|css)\b"),
    ),
)


@dataclass(frozen=True)
class TaskItem:
    """A checklist line with its inferred role and raw Markdown parts."""

    index: int
    prefix: str
    sep: str
    state: str
    body: str
    role: str | None


def _detect_tag_role(text: str) -> str | None:
    """Return the role matching an explicit `[tag]` in a task line, if any."""
    for match in TAG_RE.finditer(text):
        role = TAG_ROLE_MAP.get(match.group(1).lower())
        if role is not None:
            return role
    return None


def _detect_path_role(text: str) -> str | None:
    """Infer a role from file paths or extensions mentioned in the task."""
    for role, pattern in PATH_ROLE_PATTERNS:
        if pattern.search(text):
            return role
    return None


def _detect_section_role(heading: str) -> str | None:
    """Infer a default role only from a heading dedicated to that role.

    A heading like `## Phase 3: User Story 1 - Review UI (P1)` merely mentions a
    role word; assigning every task below it to `frontend-agent` is a false
    positive. The heading must consist of role words plus neutral fillers
    (`## Phase 2: Backend`, `## Base de Datos`, `## QA Tests`); ambiguous
    headings that mix roles are ignored.
    """
    normalized = re.sub(r"[`*_]", " ", heading.lower())
    # Ignore metadata such as `(P1)`, `[US1]` or `[P]`.
    normalized = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", normalized)

    roles: set[str] = set()
    for token in re.findall(r"[a-záéíóúüñ0-9]+", normalized):
        if token.isdigit() or len(token) == 1 or token in SECTION_FILLER_WORDS:
            continue
        role = SECTION_WORD_ROLE.get(token)
        if role is None:
            return None
        roles.add(role)

    if len(roles) == 1:
        return roles.pop()
    return None


def _classify_lines(lines: list[str]) -> list[TaskItem]:
    """Classify every checkbox line, tracking the active Markdown section."""
    current_section_role: str | None = None
    items: list[TaskItem] = []

    for index, line in enumerate(lines):
        heading_match = HEADING_RE.match(line)
        if heading_match:
            current_section_role = _detect_section_role(heading_match.group(1))
            continue

        cb_match = CHECKBOX_RE.match(line)
        if not cb_match:
            continue

        prefix, state, sep, body = cb_match.groups()
        role = (
            _detect_tag_role(body)
            or _detect_path_role(body)
            or current_section_role
        )
        items.append(TaskItem(index, prefix, sep, state, body, role))

    return items


def _read_tasks(tasks_path: Path) -> list[str]:
    """Read `tasks.md` as UTF-8, raising a helpful error if it is missing."""
    if not tasks_path.is_file():
        raise FileNotFoundError(f"No existe el fichero de tareas: {tasks_path}")
    return tasks_path.read_text(encoding="utf-8").splitlines()


def process_tasks(tasks_path: Path, role: str, mark_done: bool = False) -> list[str]:
    """Return pending task descriptions for `role`, optionally marking them `[x]`."""
    if role not in VALID_ROLES:
        raise ValueError(f"Rol no soportado para tasks.md: '{role}'")

    lines = _read_tasks(tasks_path)
    pending = [
        item
        for item in _classify_lines(lines)
        if item.state == " " and item.role == role
    ]

    if mark_done and pending:
        for item in pending:
            lines[item.index] = f"{item.prefix}[x]{item.sep}{item.body}"
        tasks_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return [item.body.strip() for item in pending]


def coverage_counts(tasks_path: Path) -> tuple[int, int]:
    """Return `(pending_tasks, role_assigned_pending_tasks)` for `tasks.md`."""
    pending = [
        item for item in _classify_lines(_read_tasks(tasks_path)) if item.state == " "
    ]
    assigned = [item for item in pending if item.role is not None]
    return len(pending), len(assigned)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for extracting role tasks or checking role coverage."""
    parser = argparse.ArgumentParser(
        description="Extrae o marca tareas por rol en tasks.md."
    )
    parser.add_argument("tasks_path", type=Path, help="Ruta a tasks.md")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--role",
        choices=VALID_ROLES,
        help="Rol del agente (db-agent, backend-agent, frontend-agent, qa-grill-agent)",
    )
    group.add_argument(
        "--check-coverage",
        action="store_true",
        help="Falla si hay tareas pendientes y ninguna puede asignarse a un rol",
    )
    parser.add_argument(
        "--mark-done",
        action="store_true",
        help="Marca las tareas pendientes del rol como [x]",
    )
    args = parser.parse_args(argv)

    if args.mark_done and not args.role:
        parser.error("--mark-done requiere --role")

    try:
        if args.check_coverage:
            pending, assigned = coverage_counts(args.tasks_path)
            if pending == 0:
                print("✓ tasks.md sin tareas pendientes")
                return 0
            if assigned == 0:
                print(
                    f"Error tasks.md: {pending} tarea(s) pendientes y ninguna asignada "
                    "a un rol. Usa etiquetas [db]/[backend]/[frontend]/[qa], secciones "
                    "## DB/## Backend/## Frontend/## QA, o rutas como db/ o src/backend/.",
                    file=sys.stderr,
                )
                return 1
            if assigned < pending:
                print(
                    f"Aviso tasks.md: {pending - assigned} de {pending} tareas sin rol "
                    "asignado (no se despacharán).",
                    file=sys.stderr,
                )
            return 0

        tasks = process_tasks(args.tasks_path, args.role, mark_done=args.mark_done)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error tasks.md: {exc}", file=sys.stderr)
        return 1

    if not args.mark_done:
        for task in tasks:
            print(task)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
