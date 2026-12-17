#!/usr/bin/env bash
set -euo pipefail

# cleanup_worktrees.sh
# Elimina los worktrees temporales y las ramas factory/<feature-id>-*
# una vez que la feature ha sido integrada en main/develop o descartada.

if [[ $# -lt 1 ]]; then
  echo "Uso: $0 <feature-id> [--force]" >&2
  echo "Ejemplo: $0 feat-105" >&2
  exit 1
fi

FEATURE_ID="$1"
FORCE_FLAG="${2:-}"
WORKTREE_ROOT=".worktrees/${FEATURE_ID}"

ROLES=("db-agent" "backend-agent" "frontend-agent" "qa-grill-agent" "rc-audit")
BRANCHES=(
  "factory/${FEATURE_ID}-base"
  "factory/${FEATURE_ID}-rc"
  "factory/${FEATURE_ID}-db-agent"
  "factory/${FEATURE_ID}-backend-agent"
  "factory/${FEATURE_ID}-frontend-agent"
  "factory/${FEATURE_ID}-qa-grill-agent"
)

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || {
  echo "Error: Debe ejecutarse dentro de un repositorio Git." >&2
  exit 1
}

# Evitar borrar la rama en la que estamos posicionados actualmente
CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [[ "$CURRENT_BRANCH" == factory/${FEATURE_ID}-* ]]; then
  echo "Error: Actualmente estás en la rama '$CURRENT_BRANCH'. Cambia a main/develop antes de limpiar." >&2
  exit 1
fi

echo "=== [1/3] Eliminando worktrees asociados a '${FEATURE_ID}' ==="
for role in "${ROLES[@]}"; do
  wt_path="${WORKTREE_ROOT}/${role}"
  if [[ -d "$wt_path" ]]; then
    echo "Eliminando worktree: $wt_path"
    if [[ "$FORCE_FLAG" == "--force" ]]; then
      git worktree remove --force "$wt_path"
    else
      git worktree remove "$wt_path"
    fi
  fi
done

if [[ -d "$WORKTREE_ROOT" ]]; then
  rmdir "$WORKTREE_ROOT" 2>/dev/null || rm -rf "$WORKTREE_ROOT"
fi

git worktree prune

echo "=== [2/3] Eliminando ramas locales 'factory/${FEATURE_ID}-*' ==="
DELETE_OPT="-d"
if [[ "$FORCE_FLAG" == "--force" ]]; then
  DELETE_OPT="-D"
fi

for branch in "${BRANCHES[@]}"; do
  if git show-ref --verify --quiet "refs/heads/${branch}"; then
    echo "Eliminando rama: $branch"
    git branch "$DELETE_OPT" "$branch"
  fi
done

echo "=== [3/3] Limpieza completada para '${FEATURE_ID}' ==="