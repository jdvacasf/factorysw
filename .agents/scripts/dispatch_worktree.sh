#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 3 ]]; then
  echo "Uso: $0 <feature-id> <role> <task-ref> [base-ref]" >&2
  echo "Ejemplo: $0 feat-104 backend-agent knowledge/specs/feat-104/plan.md#T2" >&2
  echo "Ejemplo QA: $0 feat-104 qa-grill-agent '--mode audit' factory/feat-104-rc" >&2
  exit 1
fi

FEATURE_ID="$1"      # ej. feat-104
ROLE="$2"            # orchestrator | db-agent | backend-agent | frontend-agent | qa-grill-agent
TASK_REF="$3"        # ej. knowledge/specs/feat-104/plan.md#T2 o "--mode spec"

BASE_BRANCH="factory/${FEATURE_ID}-base"
BASE_REF="${4:-$BASE_BRANCH}"   # rama/commit desde el que se crea el worktree
WORK_BRANCH="factory/${FEATURE_ID}-${ROLE}"
WORKTREE_DIR=".worktrees/${FEATURE_ID}/${ROLE}"
PROFILE_PATH=".agents/profiles/${ROLE}.md"

SKILLS_OKF_DIR=".agents/skills/okf-official"
SKILLS_RETRIEVER_DIR=".agents/skills/okf-retriever"

# 1. Validar perfil, referencia base y que las skills OKF y okf-retriever estén presentes
if [[ ! -f "$PROFILE_PATH" ]]; then
  echo "Error: No existe el perfil $PROFILE_PATH" >&2
  exit 1
fi

if [[ ! -d "$SKILLS_OKF_DIR" || ! -d "$SKILLS_RETRIEVER_DIR" ]]; then
  echo "Error: Faltan las skills en $SKILLS_OKF_DIR o $SKILLS_RETRIEVER_DIR" >&2
  exit 1
fi

if ! git rev-parse --verify --quiet "${BASE_REF}^{commit}" >/dev/null; then
  echo "Error: No existe la referencia base '$BASE_REF'" >&2
  exit 1
fi

# 2. Crear (o recrear) worktree aislado desde la referencia base indicada
mkdir -p ".worktrees/${FEATURE_ID}"
if [[ -d "$WORKTREE_DIR" && "${WORKTREE_RESET:-0}" == "1" ]]; then
  echo "=== Recreando worktree ${WORKTREE_DIR} desde ${BASE_REF} ==="
  git worktree remove --force "$WORKTREE_DIR" >/dev/null 2>&1 || rm -rf "$WORKTREE_DIR"
fi
if [[ ! -d "$WORKTREE_DIR" ]]; then
  git worktree add -B "$WORK_BRANCH" "$WORKTREE_DIR" "$BASE_REF"
fi

# 3. Ejecutar el agente CLI dentro del worktree exponiendo perfil y rutas de skills
(
  cd "$WORKTREE_DIR"
  export OKF_SKILLS_PATH="$OLDPWD/$SKILLS_OKF_DIR"
  export OKF_RETRIEVER_PATH="$OLDPWD/$SKILLS_RETRIEVER_DIR"
  export AGENT_LOG_DIR="${AGENT_LOG_DIR:-$OLDPWD/.worktrees/${FEATURE_ID}/logs}"
  export SDD_PROVIDER="${SDD_PROVIDER:-okf}"

  EXTRA_SDD_CTX=""
  if [[ "$SDD_PROVIDER" == "speckit" && -f "$OLDPWD/.specify/memory/constitution.md" ]]; then
    EXTRA_SDD_CTX=" Respeta la constitución del proyecto en '$OLDPWD/.specify/memory/constitution.md'."
  fi

  "$OLDPWD/.agents/scripts/run_agent.sh" \
    "$ROLE" \
    "$OLDPWD/$PROFILE_PATH" \
    "Contexto SDD=${SDD_PROVIDER}, skills OKF en '$OKF_SKILLS_PATH' y okf-retriever en '$OKF_RETRIEVER_PATH'.${EXTRA_SDD_CTX} Ejecuta estrictamente: $TASK_REF"
)