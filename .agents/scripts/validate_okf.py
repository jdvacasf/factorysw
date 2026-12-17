#!/usr/bin/env python3
"""Deterministic OKF knowledge graph quality gate.

Validates YAML frontmatter metadata, unique node IDs, `depends_on` references,
and relative Markdown links across `knowledge/`. If `okf_context` (from
`okf-retriever`) is available, also runs `OKFContextIndex.build` to include its
`quality_report` diagnostics.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


class OKFValidationError(Exception):
    """Raised when the OKF knowledge directory is missing or invalid."""


@dataclass(frozen=True)
class OKFNode:
    """Parsed metadata for an OKF Markdown document."""

    path: Path
    node_id: str | None
    domain: str | None
    updated_at: str | None
    depends_on: tuple[str, ...] = ()


@dataclass
class OKFQualityReport:
    """Summary of OKF graph validation results."""

    nodes_count: int = 0
    files_scanned: int = 0
    errors: list[str] = field(default_factory=list)
    okf_context_report: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report to a JSON-compatible dictionary."""
        return {
            "nodes_count": self.nodes_count,
            "files_scanned": self.files_scanned,
            "errors": self.errors,
            "okf_context_report": self.okf_context_report,
        }


def _parse_list_value(raw_value: str) -> list[str]:
    """Parse an inline YAML list like `[a, b]` into stripped strings."""
    inner = raw_value.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    return [item.strip().strip("'\"") for item in inner.split(",") if item.strip()]


def parse_frontmatter(content: str) -> dict[str, Any] | None:
    """Extract simple YAML frontmatter key-value pairs and lists."""
    match = FRONTMATTER_RE.match(content)
    if not match:
        return None

    data: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw_line in match.group(1).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- ") and current_list_key is not None:
            data[current_list_key].append(line[2:].strip().strip("'\""))
            continue
        current_list_key = None
        if ":" not in line:
            continue
        key, raw_val = line.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        if not val:
            data[key] = []
            current_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            data[key] = _parse_list_value(val)
        else:
            data[key] = val.strip("'\"")
    return data


def _extract_relative_links(content: str) -> list[str]:
    """Return relative file targets from Markdown links outside fenced code blocks."""
    stripped_body = FRONTMATTER_RE.sub("", content, count=1)
    stripped_body = FENCED_CODE_RE.sub("", stripped_body)
    targets: list[str] = []
    for raw_target in MD_LINK_RE.findall(stripped_body):
        target = raw_target.strip().split(" ", 1)[0]
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        target_path = target.split("#", 1)[0]
        if target_path:
            targets.append(target_path)
    return targets


def _run_optional_okf_context(root: Path, knowledge_dir: Path) -> dict[str, Any] | None:
    """Run `okf_context.OKFContextIndex.build` when `okf-retriever` is available."""
    retriever_dir = root / ".agents" / "skills" / "okf-retriever"
    if retriever_dir.is_dir() and str(retriever_dir) not in sys.path:
        sys.path.insert(0, str(retriever_dir))

    try:
        from okf_context import OKFContextConfig, OKFContextIndex  # type: ignore[import-not-found]
    except ImportError:
        return None

    config = OKFContextConfig(graph_root=knowledge_dir)
    index = OKFContextIndex.build(config)
    return index.quality_report.to_dict()


def validate_okf_corpus(root: Path) -> OKFQualityReport:
    """Validate all Markdown files under `<root>/knowledge`."""
    knowledge_dir = root / "knowledge"
    if not knowledge_dir.is_dir():
        raise OKFValidationError(f"No existe el directorio OKF: {knowledge_dir}")

    md_files = sorted(knowledge_dir.rglob("*.md"))
    report = OKFQualityReport(files_scanned=len(md_files))
    nodes_by_id: dict[str, OKFNode] = {}
    parsed_nodes: list[OKFNode] = []

    for md_file in md_files:
        rel_path = md_file.relative_to(root)
        content = md_file.read_text(encoding="utf-8")
        fm = parse_frontmatter(content)

        if md_file.name != "index.md" and fm is None:
            report.errors.append(f"{rel_path}: falta frontmatter YAML obligatorio")
        elif fm is not None:
            node_id = fm.get("id")
            domain = fm.get("domain")
            updated_at = fm.get("updated_at")
            raw_deps = fm.get("depends_on", [])
            deps = tuple(raw_deps) if isinstance(raw_deps, list) else (str(raw_deps),)

            if md_file.name != "index.md":
                for required_key, value in (("id", node_id), ("domain", domain), ("updated_at", updated_at)):
                    if not value:
                        report.errors.append(f"{rel_path}: falta campo obligatorio '{required_key}' en frontmatter")

            if isinstance(node_id, str) and node_id:
                if node_id in nodes_by_id:
                    existing_rel = nodes_by_id[node_id].path.relative_to(root)
                    report.errors.append(f"{rel_path}: id duplicado '{node_id}' (ya definido en {existing_rel})")
                else:
                    node = OKFNode(
                        path=md_file,
                        node_id=node_id,
                        domain=str(domain) if domain else None,
                        updated_at=str(updated_at) if updated_at else None,
                        depends_on=deps,
                    )
                    nodes_by_id[node_id] = node
                    parsed_nodes.append(node)

        for link_target in _extract_relative_links(content):
            resolved = (md_file.parent / link_target).resolve()
            if not resolved.exists():
                report.errors.append(f"{rel_path}: enlace relativo roto -> {link_target}")

    report.nodes_count = len(parsed_nodes)

    for node in parsed_nodes:
        rel_path = node.path.relative_to(root)
        for dep_id in node.depends_on:
            if dep_id not in nodes_by_id:
                report.errors.append(f"{rel_path}: depends_on apunta a id inexistente '{dep_id}'")

    okf_ctx_report = _run_optional_okf_context(root, knowledge_dir)
    if okf_ctx_report is not None:
        report.okf_context_report = okf_ctx_report
        for broken in okf_ctx_report.get("broken_links", []):
            report.errors.append(f"okf_context broken_link: {broken}")
        for rejected in okf_ctx_report.get("rejected_documents", []):
            report.errors.append(f"okf_context rejected_document: {rejected}")

    return report


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for OKF corpus quality validation."""
    parser = argparse.ArgumentParser(description="Valida el grafo de conocimiento OKF en knowledge/.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Raíz del repositorio")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Imprime el reporte en formato JSON")
    args = parser.parse_args(argv)

    try:
        report = validate_okf_corpus(args.root)
    except OKFValidationError as exc:
        print(f"Error OKF: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))

    if report.errors:
        for err in report.errors:
            print(f"Error OKF: {err}", file=sys.stderr)
        return 1

    if not args.as_json:
        print(f"✓ Grafo OKF válido ({report.files_scanned} archivo(s), {report.nodes_count} nodo(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
