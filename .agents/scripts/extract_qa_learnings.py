#!/usr/bin/env python3
"""Extract structured QA learnings from `qa-report.json` into OKF `retrospective.md`.

Generates a reviewable draft for the Orchestrator without mutating domain
`business-rules.md` files automatically.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

VALID_LEARNING_TYPES = frozenset({"business_rule", "regression_test"})


@dataclass(frozen=True)
class LearningEntry:
    """Validated learning item extracted from `qa-report.json`."""

    domain: str
    learning_type: str
    title: str
    detail: str
    regression_test: str | None = None


def load_learnings(report_path: Path) -> list[LearningEntry]:
    """Load and validate optional `learnings` from `qa-report.json`."""
    if not report_path.is_file():
        raise FileNotFoundError(f"No existe el informe QA: {report_path}")

    with report_path.open("r", encoding="utf-8") as fh:
        data: Any = json.load(fh)

    if not isinstance(data, dict):
        raise ValueError("El informe QA debe ser un objeto JSON")

    raw_learnings = data.get("learnings", [])
    if not isinstance(raw_learnings, list):
        raise ValueError("'learnings' debe ser una lista")

    entries: list[LearningEntry] = []
    for idx, item in enumerate(raw_learnings):
        if not isinstance(item, dict):
            raise ValueError(f"learnings[{idx}] debe ser un objeto JSON")
        domain = item.get("domain")
        learning_type = item.get("type")
        title = item.get("title")
        detail = item.get("detail")
        regression_test = item.get("regression_test")

        if not isinstance(domain, str) or not domain.strip():
            raise ValueError(f"learnings[{idx}] requiere 'domain' no vacío")
        if learning_type not in VALID_LEARNING_TYPES:
            raise ValueError(
                f"learnings[{idx}] tiene 'type' inválido '{learning_type}' "
                "(esperado: business_rule o regression_test)"
            )
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"learnings[{idx}] requiere 'title' no vacío")
        if not isinstance(detail, str) or not detail.strip():
            raise ValueError(f"learnings[{idx}] requiere 'detail' no vacío")
        if regression_test is not None and not isinstance(regression_test, str):
            raise ValueError(f"learnings[{idx}].regression_test debe ser una cadena")

        entries.append(
            LearningEntry(
                domain=domain.strip(),
                learning_type=learning_type,
                title=title.strip(),
                detail=detail.strip(),
                regression_test=regression_test.strip() if regression_test else None,
            )
        )
    return entries


def render_retrospective(feature_id: str, entries: list[LearningEntry]) -> str:
    """Render an OKF-compliant `retrospective.md` grouped by domain."""
    today = date.today().isoformat()
    by_domain: dict[str, list[LearningEntry]] = defaultdict(list)
    for entry in entries:
        by_domain[entry.domain].append(entry)

    lines = [
        "---",
        f"id: {feature_id}-retrospective",
        "domain: specs",
        "owner: orchestrator",
        f"tags: [retrospective, {feature_id}, learnings]",
        f"updated_at: {today}",
        "---",
        f"# Retrospectiva QA: {feature_id}",
        "",
        "Borrador generado automáticamente desde `qa-report.json` para revisión del Orquestador antes de consolidar en `main`.",
        "",
    ]

    for domain in sorted(by_domain):
        lines.append(f"## Dominio: `{domain}`")
        lines.append(f"- Reglas objetivo: `knowledge/domain/{domain}/business-rules.md`")
        lines.append("")
        for entry in by_domain[domain]:
            lines.append(f"### [{entry.learning_type}] {entry.title}")
            lines.append(f"- Detalle: {entry.detail}")
            if entry.regression_test:
                lines.append(f"- Test de regresión: `{entry.regression_test}`")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for extracting QA learnings."""
    parser = argparse.ArgumentParser(description="Extrae aprendizajes de qa-report.json a retrospective.md.")
    parser.add_argument("report_path", type=Path, help="Ruta a qa-report.json")
    parser.add_argument("--feature", required=True, help="Identificador de la feature")
    parser.add_argument("--output", required=True, type=Path, help="Ruta de salida retrospective.md")
    args = parser.parse_args(argv)

    try:
        entries = load_learnings(args.report_path)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error QA learnings: {exc}", file=sys.stderr)
        return 2

    if not entries:
        print("✓ Sin aprendizajes nuevos en qa-report.json")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_retrospective(args.feature, entries), encoding="utf-8")
    print(f"✓ Retrospectiva generada en {args.output} ({len(entries)} aprendizaje(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
