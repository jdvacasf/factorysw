#!/usr/bin/env bash
set -euo pipefail

# check_write_scope.sh
# Valida de forma determinista que los archivos modificados entre <base_ref> y
# <target_ref> respeten las fronteras de escritura permitidas para <role>.

if [[ $# -lt 3 || -z "$1" || -z "$2" || -z "$3" ]]; then
  echo "Uso: $0 <role> <base_ref> <target_ref> [sdd_provider]" >&2
  exit 1
fi

ROLE="$1"
BASE_REF="$2"
TARGET_REF="$3"
SDD_PROVIDER="${4:-${SDD_PROVIDER:-okf}}"

is_allowed_path() {
  local role="$1"
  local path="$2"

  case "$role" in
    orchestrator)
      [[ "$path" == knowledge/* ]] && return 0
      [[ "$SDD_PROVIDER" == "speckit" && "$path" == specs/* ]] && return 0
      [[ "$SDD_PROVIDER" == "openspec" && "$path" == openspec/* ]] && return 0
      return 1
      ;;
    db-agent)
      [[ "$path" == db/migrations/* || "$path" == db/seeds/* || "$path" == knowledge/domain/*/data-contracts.md || "$path" == knowledge/contracts/* ]]
      ;;
    backend-agent)
      [[ "$path" == src/backend/* || "$path" == tests/backend/* ]]
      ;;
    frontend-agent)
      [[ "$path" == src/frontend/* || "$path" == tests/frontend/* ]]
      ;;
    qa-grill-agent)
      [[ "$path" == tests/qa/* || "$path" == knowledge/specs/* ]] && return 0
      [[ "$SDD_PROVIDER" == "speckit" && "$path" == specs/* ]] && return 0
      [[ "$SDD_PROVIDER" == "openspec" && "$path" == openspec/* ]] && return 0
      return 1
      ;;
    *)
      return 2
      ;;
  esac
}

# Validar que el rol es conocido aunque no haya cambios
set +e
is_allowed_path "$ROLE" "__probe__"
probe_rc=$?
set -e
if [[ $probe_rc -eq 2 ]]; then
  echo "Error: Rol '$ROLE' no reconocido." >&2
  exit 1
fi

changed_files="$(git diff --name-only "$BASE_REF".."$TARGET_REF")"
if [[ -z "$changed_files" ]]; then
  echo "✓ ${ROLE}: sin cambios fuera de alcance (0 archivos modificados)"
  exit 0
fi

violations=()
while IFS= read -r file_path; do
  [[ -z "$file_path" ]] && continue
  if ! is_allowed_path "$ROLE" "$file_path"; then
    violations+=("$file_path")
  fi
done <<< "$changed_files"

if [[ ${#violations[@]} -gt 0 ]]; then
  echo "Error: ${ROLE} modificó archivos fuera de su alcance permitido:" >&2
  for v in "${violations[@]}"; do
    echo "  - $v" >&2
  done
  exit 1
fi

echo "✓ ${ROLE}: todos los archivos modificados respetan su alcance permitido"
