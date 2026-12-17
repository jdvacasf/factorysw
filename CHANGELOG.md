# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- `.agents/scripts/resolve_sdd_paths.py` path resolver supporting `SDD_PROVIDER` (`okf`, `speckit`, `openspec`) while keeping `knowledge/specs/<id>/` for operational state (`status.md`, `qa-report.json`, `retrospective.md`).
- `.agents/scripts/parse_sdd_tasks.py` role-based checklist parser and `--mark-done` updater for Spec Kit / OpenSpec `tasks.md`.
- `tests/scripts/test_resolve_sdd_paths.py`, `tests/scripts/test_parse_sdd_tasks.py`, and SDD provider scope tests in `tests/scripts/test_check_write_scope.py`.
- `.agents/scripts/extract_qa_learnings.py` deterministic extractor generating OKF `knowledge/specs/<feature-id>/retrospective.md` drafts from `qa-report.json` `learnings`.
- `tests/scripts/test_extract_qa_learnings.py` unit tests for QA retrospective extraction.
- `AGENT_SANDBOX` isolation support (`none`, `cli`, `docker`) in `.agents/scripts/run_agent.sh`, with unit tests in `tests/scripts/test_run_agent.py`.
- `.agents/scripts/update_status.py` deterministic OKF `status.md` table updater by `(task, agent)` row.
- `tests/scripts/test_update_status.py` unit tests for `status.md` updates, plus `AGENT_LOG_DIR` logging/metadata tests in `tests/scripts/test_run_agent.py`.
- `.agents/scripts/parse_qa_verdict.py` structured QA verdict parser (`PASS`/`REJECT` and `failed_roles`) for bounded retry loops.
- `tests/scripts/test_parse_qa_verdict.py` unit tests for QA verdict parsing, plus `--check` pre-flight tests in `tests/scripts/test_run_agent.py`.
- `.agents/scripts/validate_okf.py` OKF knowledge graph quality gate validating YAML frontmatter, unique IDs, `depends_on` references, relative Markdown links, and optional `okf_context` index diagnostics.
- `tests/scripts/test_validate_okf.py` unit tests for OKF graph validation.
- `.agents/scripts/validate_contracts.py` deterministic validator for OpenAPI 3.x JSON contracts, JSON Schema files (`knowledge/contracts/`), and SQL migrations (`db/migrations/`).
- `tests/scripts/test_validate_contracts.py` unit tests for executable contract validation.
- `.agents/scripts/check_write_scope.sh` deterministic write-scope guardrail validating modified paths per agent role before merge.
- `tests/scripts/test_check_write_scope.py` unit tests for per-role write-scope validation.
- `.agents/scripts/run_agent.sh` portable agent runner supporting `codex`, `claude`, `gemini`, `agy`, `custom` (`AGENT_CMD`), `manual`, and per-role overrides (`AGENT_RUNNER_<ROLE>`).
- `tests/scripts/test_run_agent.py` unit tests covering runner selection, overrides, and error handling.
- `.agents/profiles/orchestrator.md` profile for the factory orchestrator role.
- `.gitignore` ignoring temporary `.worktrees/` directories.
- `CHANGELOG.md` following Keep a Changelog conventions.

### Changed
- `.agents/scripts/orchestrator_init.sh`, `dispatch_all.sh`, `dispatch_worktree.sh`, and `check_write_scope.sh` now support `--sdd <okf|speckit|openspec>` / `SDD_PROVIDER` (default `okf`), `--from-existing`, constitution injection for Spec Kit, and automatic OpenSpec archiving on QA `PASS`.
- `.agents/scripts/run_agent.sh` now supports `AGENT_SANDBOX` (`none`, `cli`, `docker` with `--network none`), `AGENT_LOG_DIR` (`<role>.log` and `<role>.meta.json`), and `--check <role>` for pre-flight CLI verification without external `tr` dependency.
- `.agents/scripts/dispatch_worktree.sh` and `.agents/scripts/orchestrator_init.sh` now export `AGENT_LOG_DIR=.worktrees/<feature-id>/logs` and delegate CLI execution to `.agents/scripts/run_agent.sh`.
- `README.md` updated with prerequisites, Git initialization, full repository layout (`db/`, `src/`, `tests/`, `knowledge/`), factory self-checks, observability/sandbox env vars, valid domain example (`inventory`), and Phase 4 retrospective workflow.
- `.agents/scripts/dispatch_all.sh` now extracts QA learnings via `extract_qa_learnings.py`, updates `status.md` via `update_status.py`, runs pre-flight checks, and runs a bounded QA retry loop (`MAX_QA_ITERATIONS`, default `2`) driven by `parse_qa_verdict.py`.
- `.agents/profiles/qa-grill-agent.md` and `.agents/profiles/orchestrator.md` updated with structured `qa-report.json` learnings and Phase 4 OKF retrospective feedback workflow.
- `.agents/scripts/orchestrator_init.sh` and `.agents/scripts/dispatch_all.sh` now run `validate_okf.py` as an entry/exit OKF quality gate.
- `.agents/scripts/dispatch_all.sh` now runs `validate_contracts.py` as a Block A gate before launching Block B, and runs `check_write_scope.sh` before merging `db-agent`, `backend-agent`, `frontend-agent`, and after `qa-grill-agent`.
- `.agents/scripts/check_write_scope.sh` now allows `db-agent` to write executable contracts under `knowledge/contracts/`.
- `.agents/profiles/db-agent.md`, `backend-agent.md`, and `frontend-agent.md` updated to reference frozen executable contracts in `knowledge/contracts/`.
- `.agents/scripts/dispatch_worktree.sh` and `.agents/scripts/orchestrator_init.sh` now delegate CLI execution to `.agents/scripts/run_agent.sh` instead of hardcoding `codex exec`.
- `README.md` updated with `run_agent.sh` documentation and environment variables.
- `plan_de_arquitectura_de_factor_a_ag_ntica.md` updated to replace conceptual OKF skill names (`okf-navigate`, `okf-contract-fetch`, `okf-impact-check`) with `okf-graph-retrieval` (`okf_context` tools) and official `okf-consume` / `okf-generate` skills.

### Fixed
- Syntax error (`\vert{}\vert{}` -> `||`), missing space in error message, and argument/profile/base-branch validations in `.agents/scripts/dispatch_worktree.sh`.
- `resolve_sdd_paths.py` now fails with the list of candidates when more than one `specs/<id>-*` directory matches, instead of silently returning a non-existent path.
- `orchestrator_init.sh` and `dispatch_all.sh` now propagate `resolve_sdd_paths.py` failures and reject `--sdd` without a value, instead of dying with an unbound-variable error.
- `dispatch_all.sh` now requires `tasks.md` in `speckit`/`openspec` modes and validates plan/tasks before touching Git or agent CLIs.
- Added shell contract tests (`tests/scripts/test_multi_sdd_cli.py`) and end-to-end smoke tests for `orchestrator_init.sh` (`tests/scripts/test_orchestrator_init_smoke.py`).
- `parse_sdd_tasks.py` now infers roles from explicit tags, file paths (`db/`, `src/api/`, `tests/qa/`, `.tsx`, ...) and section headings, ignores Spec Kit `[P]`/`[USn]` markers, and adds `--check-coverage`.
- `dispatch_all.sh` aborts in `speckit`/`openspec` when no pending task in `tasks.md` can be assigned to a role, and tells a role with no tasks not to implement other roles' work.
- `dispatch_all.sh` now commits `tasks.md` role marks after each merge (`chore(sdd): mark <role> tasks done`) and pushes the RC branch after QA/OpenSpec archiving instead of before.
- `.agents/scripts/*.sh` and `*.py` are tracked with the executable bit instead of relying on a manual `chmod +x`.
- `orchestrator_init.sh` no longer writes OKF-formatted `spec.md`/`plan.md` templates into `specs/` or `openspec/`; in `speckit`/`openspec` it requires and adopts the native spec/proposal, aborts with instructions when missing, and generates `status.md` without dangling `depends_on` references.
- `status.md` uses role-level rows (`DB`, `Backend`, `Frontend`, `RC`, `QA`) in `speckit`/`openspec` instead of OKF task IDs, and QA retries hand the affected role the `qa-report.json` path plus `tasks.md` instead of `plan.md#qa-fix-N`.
- `qa-grill-agent` is now dispatched from the RC branch in a worktree recreated every iteration (`WORKTREE_RESET=1`), so it audits the integrated backend/frontend code; its `check_write_scope.sh` compares `RC..QA` instead of `base..QA`.
- `dispatch_worktree.sh` accepts an optional base ref (`<feature-id> <role> <task-ref> [base-ref]`), and `orchestrator_init.sh` commits `spec.md`/`plan.md`/`status.md` drafts on the base branch before creating the orchestrator worktree.
- `dispatch_all.sh` commits `status.md`, `qa-report.json`, and `retrospective.md` at each phase boundary (`chore(sdd): update <feature> status (<phase>)`), always from the base branch first, and merges the QA branch into the RC on `PASS` so adversarial tests and the report travel with the PR.
- End-to-end smoke test for the bounded QA loop (`REJECT` -> retry of the failed role -> `PASS`), asserting the retry prompt, the reset QA worktree, the retry merge, and the final committed report.
- `parse_sdd_tasks.py` only assigns a section role when the heading is dedicated to it (`## API`, `## UI`, `## Phase 2: Backend`, `## Base de Datos`); narrative headings that merely mention a role (`## Phase 3: User Story 1 - Review UI`) or mix roles (`## API and UI integration`) are ignored instead of silently misassigning tasks.
