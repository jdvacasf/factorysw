#!/usr/bin/env bash
set -euo pipefail

# dispatch_all.sh
# Orquesta la ejecución completa de una feature: Bloque A → Bloque B → Rama RC → QA

if [[ $# -lt 1 ]]; then
  echo "Uso: $0 <feature-id> [--skip-qa] [--sdd okf|speckit|openspec]" >&2
  echo "Ejemplo: $0 feat-105 --sdd speckit" >&2
  exit 1
fi

FEATURE_ID="$1"
shift
SKIP_QA=""
SDD_PROVIDER="${SDD_PROVIDER:-okf}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-qa)
      SKIP_QA="--skip-qa"
      shift
      ;;
    --sdd)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "Error: --sdd requiere un valor (okf|speckit|openspec)." >&2
        exit 1
      fi
      SDD_PROVIDER="$2"
      shift 2
      ;;
    *)
      echo "Error: Argumento desconocido '$1'" >&2
      exit 1
      ;;
  esac
done

export SDD_PROVIDER

BASE_BRANCH="factory/${FEATURE_ID}-base"
RC_BRANCH="factory/${FEATURE_ID}-rc"

DISPATCH_SCRIPT=".agents/scripts/dispatch_worktree.sh"
RUN_AGENT_SCRIPT=".agents/scripts/run_agent.sh"
SCOPE_CHECK_SCRIPT=".agents/scripts/check_write_scope.sh"
CONTRACT_VALIDATOR_SCRIPT=".agents/scripts/validate_contracts.py"
OKF_VALIDATOR_SCRIPT=".agents/scripts/validate_okf.py"
PARSE_QA_SCRIPT=".agents/scripts/parse_qa_verdict.py"
EXTRACT_LEARNINGS_SCRIPT=".agents/scripts/extract_qa_learnings.py"
UPDATE_STATUS_SCRIPT=".agents/scripts/update_status.py"
RESOLVE_SDD_SCRIPT=".agents/scripts/resolve_sdd_paths.py"
PARSE_SDD_TASKS_SCRIPT=".agents/scripts/parse_sdd_tasks.py"
CLEANUP_SCRIPT=".agents/scripts/cleanup_worktrees.sh"

MAX_QA_ITERATIONS="${MAX_QA_ITERATIONS:-2}"

ORCHESTRATOR_PROFILE=".agents/profiles/orchestrator.md"
DB_PROFILE=".agents/profiles/db-agent.md"
BACKEND_PROFILE=".agents/profiles/backend-agent.md"
FRONTEND_PROFILE=".agents/profiles/frontend-agent.md"
QA_PROFILE=".agents/profiles/qa-grill-agent.md"

if ! SDD_ENV="$(python3 "$RESOLVE_SDD_SCRIPT" --feature "$FEATURE_ID" --provider "$SDD_PROVIDER" --root ".")"; then
  echo "Error: no se pudieron resolver las rutas SDD para '${FEATURE_ID}' (${SDD_PROVIDER})." >&2
  exit 1
fi
eval "$SDD_ENV"
PLAN_FILE="$SDD_PLAN_FILE"
TASKS_FILE="$SDD_TASKS_FILE"
STATUS_FILE="$SDD_STATUS_FILE"

# Validaciones
if [[ "$SDD_PROVIDER" != "okf" && ! -f "$TASKS_FILE" ]]; then
  echo "Error: No existe ${TASKS_FILE} para ${FEATURE_ID} (${SDD_PROVIDER}). Genere tasks.md o use --sdd okf." >&2
  exit 1
fi

if [[ "$SDD_PROVIDER" != "okf" && -f "$PARSE_SDD_TASKS_SCRIPT" ]]; then
  echo "=== Validando asignación de tareas en ${TASKS_FILE} (${SDD_PROVIDER}) ==="
  if ! python3 "$PARSE_SDD_TASKS_SCRIPT" "$TASKS_FILE" --check-coverage; then
    echo "Error: ${TASKS_FILE} no permite asignar ninguna tarea a los roles de la factoría." >&2
    exit 1
  fi
fi

if [[ "$SDD_PROVIDER" == "okf" && ! -f "$PLAN_FILE" ]]; then
  echo "Error: No existe plan para ${FEATURE_ID} (${PLAN_FILE}). Ejecute orchestrator_init.sh primero." >&2
  exit 1
fi

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Error: Debe ejecutarse dentro de un repositorio Git." >&2
  exit 1
fi

if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
  echo "Error: El repositorio debe tener al menos un commit inicial." >&2
  exit 1
fi

if [[ -f "$RUN_AGENT_SCRIPT" ]]; then
  "$RUN_AGENT_SCRIPT" --check "db-agent"
  "$RUN_AGENT_SCRIPT" --check "backend-agent"
  "$RUN_AGENT_SCRIPT" --check "frontend-agent"
  if [[ "$SKIP_QA" != "--skip-qa" ]]; then
    "$RUN_AGENT_SCRIPT" --check "qa-grill-agent"
  fi
fi

if [[ ! -f "$DISPATCH_SCRIPT" ]]; then
  echo "Error: No existe $DISPATCH_SCRIPT" >&2
  exit 1
fi

if [[ ! -f "$SCOPE_CHECK_SCRIPT" ]]; then
  echo "Error: No existe $SCOPE_CHECK_SCRIPT" >&2
  exit 1
fi

if [[ ! -f "$CONTRACT_VALIDATOR_SCRIPT" ]]; then
  echo "Error: No existe $CONTRACT_VALIDATOR_SCRIPT" >&2
  exit 1
fi

if [[ ! -f "$OKF_VALIDATOR_SCRIPT" ]]; then
  echo "Error: No existe $OKF_VALIDATOR_SCRIPT" >&2
  exit 1
fi

if ! git show-ref --verify --quiet "refs/heads/${BASE_BRANCH}"; then
  echo "Error: No existe la rama base '${BASE_BRANCH}'." >&2
  exit 1
fi

# En modos nativos, status.md usa filas por rol (las tareas viven en tasks.md).
status_task_label() {
  local task="$1"
  local agent="$2"
  if [[ "$SDD_PROVIDER" == "okf" ]]; then
    printf '%s' "$task"
    return 0
  fi
  case "$agent" in
    db-agent) printf 'DB' ;;
    backend-agent) printf 'Backend' ;;
    frontend-agent) printf 'Frontend' ;;
    qa-grill-agent) printf 'QA' ;;
    orchestrator) printf 'RC' ;;
    *) printf '%s' "$task" ;;
  esac
}

# Función para actualizar status.md de forma determinista
update_status() {
  local task="$1"
  local agent="$2"
  local state="$3"
  local branch="$4"
  local notes="${5:-}"
  local display_task
  display_task="$(status_task_label "$task" "$agent")"

  if [[ -f "$UPDATE_STATUS_SCRIPT" ]]; then
    python3 "$UPDATE_STATUS_SCRIPT" "$STATUS_FILE" \
      --feature "$FEATURE_ID" \
      --task "$display_task" \
      --agent "$agent" \
      --state "$state" \
      --branch "$branch" \
      --notes "$notes"
  fi
  echo "  [STATUS] ${display_task} (${agent}): ${state} — ${branch}"
}

resolve_role_task_ref() {
  local role="$1"
  local default_ref="$2"
  if [[ "$SDD_PROVIDER" == "okf" ]]; then
    printf '%s' "$default_ref"
    return 0
  fi
  if [[ -f "$TASKS_FILE" && -f "$PARSE_SDD_TASKS_SCRIPT" ]]; then
    local extracted
    extracted="$(python3 "$PARSE_SDD_TASKS_SCRIPT" "$TASKS_FILE" --role "$role" || true)"
    if [[ -n "$extracted" ]]; then
      printf '%s (%s):\n%s' "$TASKS_FILE" "$role" "$extracted"
      return 0
    fi
    printf '%s (%s): sin tareas pendientes asignadas; no implementes tareas de otros roles.' "$TASKS_FILE" "$role"
    return 0
  fi
  printf '%s (%s)' "$TASKS_FILE" "$role"
}

mark_role_tasks_done() {
  local role="$1"
  if [[ "$SDD_PROVIDER" != "okf" && -f "$TASKS_FILE" && -f "$PARSE_SDD_TASKS_SCRIPT" ]]; then
    python3 "$PARSE_SDD_TASKS_SCRIPT" "$TASKS_FILE" --role "$role" --mark-done || true
  fi
}

commit_paths() {
  local message="$1"
  shift
  local paths=()
  local path
  for path in "$@"; do
    [[ -e "$path" ]] && paths+=("$path")
  done
  if [[ ${#paths[@]} -eq 0 ]]; then
    return 0
  fi
  if [[ -z "$(git status --porcelain -- "${paths[@]}")" ]]; then
    return 0
  fi
  git add -- "${paths[@]}"
  git commit -q -m "$message"
  echo "  [GIT] ${message}"
}

resolve_retry_task_ref() {
  local role="$1"
  local qa_iter="$2"
  if [[ "$SDD_PROVIDER" == "okf" ]]; then
    printf '%s#qa-fix-%s' "$PLAN_FILE" "$qa_iter"
    return 0
  fi
  local report="${ACTIVE_QA_REPORT:-$SDD_QA_REPORT_FILE}"
  printf '%s (%s): corrige los hallazgos de %s (iteración QA %s). No rehagas tareas ya marcadas [x].' \
    "$TASKS_FILE" "$role" "$report" "$qa_iter"
}

persist_role_tasks_done() {
  local role="$1"
  mark_role_tasks_done "$role"
  if [[ "$SDD_PROVIDER" == "okf" || ! -f "$TASKS_FILE" ]]; then
    return 0
  fi
  commit_paths "chore(sdd): mark ${role} tasks done for ${FEATURE_ID}" "$TASKS_FILE"
}

persist_status_state() {
  local phase="$1"
  local paths=("$STATUS_FILE" "$SDD_RETROSPECTIVE_FILE" "$SDD_QA_REPORT_FILE")
  commit_paths "chore(sdd): update ${FEATURE_ID} status (${phase})" "${paths[@]}"
}

sync_qa_report() {
  if [[ -n "${ACTIVE_QA_REPORT:-}" && -f "$ACTIVE_QA_REPORT" \
        && "$ACTIVE_QA_REPORT" != "$SDD_QA_REPORT_FILE" ]]; then
    mkdir -p "$(dirname "$SDD_QA_REPORT_FILE")"
    cp "$ACTIVE_QA_REPORT" "$SDD_QA_REPORT_FILE"
  fi
}

push_rc_branch() {
  echo "=== Publicando ${RC_BRANCH} ==="
  git push -u origin "$RC_BRANCH" 2>/dev/null || echo "Nota: No se pudo push a origin (¿remoto configurado?)"
}

# Función para esperar a que termine un agente y verificar resultado
run_agent() {
  local feature_id="$1"
  local role="$2"
  local task_ref="$3"
  local worktree_base="${4:-}"
  local work_branch="factory/${feature_id}-${role}"
  
  echo "=== Desplegando ${role} para ${feature_id} ==="
  if [[ -n "$worktree_base" ]]; then
    if ! "$DISPATCH_SCRIPT" "$feature_id" "$role" "$task_ref" "$worktree_base"; then
      echo "Error: ${role} falló en ${feature_id}" >&2
      return 1
    fi
  elif ! "$DISPATCH_SCRIPT" "$feature_id" "$role" "$task_ref"; then
    echo "Error: ${role} falló en ${feature_id}" >&2
    return 1
  fi
  
  # Verificar que la rama tiene commits
  if ! git show-ref --verify --quiet "refs/heads/${work_branch}"; then
    echo "Error: Rama ${work_branch} no creada" >&2
    return 1
  fi
  
  echo "✓ ${role} completado en ${work_branch}"
  return 0
}

echo "========================================="
echo "  DESPLIEGUE COMPLETO: ${FEATURE_ID}"
echo "========================================="

# --- BLOQUE A: db-agent (Secuencial) ---
echo ""
echo ">>> BLOQUE A: Contratos y Base de Datos"
echo "========================================="

# Trabajar siempre sobre la rama base: el estado que se commitea no debe caer en la rama del invocador.
git checkout "${BASE_BRANCH}"

DB_TASK_REF="$(resolve_role_task_ref "db-agent" "$PLAN_FILE#T1")"
update_status "A.1" "db-agent" "🔄 Ejecutando" "factory/${FEATURE_ID}-db-agent"
if ! run_agent "$FEATURE_ID" "db-agent" "$DB_TASK_REF"; then
  update_status "A.1" "db-agent" "❌ Falló" "factory/${FEATURE_ID}-db-agent"
  exit 1
fi
update_status "A.1" "db-agent" "✅ Completado" "factory/${FEATURE_ID}-db-agent"

# Validar alcance de escritura y fusionar Bloque A a base
"$SCOPE_CHECK_SCRIPT" "db-agent" "${BASE_BRANCH}" "factory/${FEATURE_ID}-db-agent" "$SDD_PROVIDER"
# Merge Bloque A a base y validar contratos congelados antes del Bloque B
echo "=== Fusionando Bloque A a ${BASE_BRANCH} ==="
git checkout "${BASE_BRANCH}"
git merge --no-ff "factory/${FEATURE_ID}-db-agent" -m "merge: db-agent changes for ${FEATURE_ID}"
persist_role_tasks_done "db-agent"

echo "=== Validando contratos ejecutables (Bloque A gate) ==="
python3 "$CONTRACT_VALIDATOR_SCRIPT" --root "."
persist_status_state "bloque-a"

# --- BLOQUE B: backend-agent + frontend-agent (Paralelo) ---
echo ""
echo ">>> BLOQUE B: Implementación Paralela"
echo "========================================="

BE_TASK_REF="$(resolve_role_task_ref "backend-agent" "$PLAN_FILE#T2")"
FE_TASK_REF="$(resolve_role_task_ref "frontend-agent" "$PLAN_FILE#T3")"

# backend-agent
update_status "B.1" "backend-agent" "🔄 Ejecutando" "factory/${FEATURE_ID}-backend-agent"
run_agent "$FEATURE_ID" "backend-agent" "$BE_TASK_REF" &
BACKEND_PID=$!

# frontend-agent
update_status "B.2" "frontend-agent" "🔄 Ejecutando" "factory/${FEATURE_ID}-frontend-agent"
run_agent "$FEATURE_ID" "frontend-agent" "$FE_TASK_REF" &
FRONTEND_PID=$!

# Esperar ambos
wait $BACKEND_PID
BACKEND_RESULT=$?
wait $FRONTEND_PID
FRONTEND_RESULT=$?

if [[ $BACKEND_RESULT -ne 0 ]]; then
  update_status "B.1" "backend-agent" "❌ Falló" "factory/${FEATURE_ID}-backend-agent"
  exit 1
fi
update_status "B.1" "backend-agent" "✅ Completado" "factory/${FEATURE_ID}-backend-agent"

if [[ $FRONTEND_RESULT -ne 0 ]]; then
  update_status "B.2" "frontend-agent" "❌ Falló" "factory/${FEATURE_ID}-frontend-agent"
  exit 1
fi
update_status "B.2" "frontend-agent" "✅ Completado" "factory/${FEATURE_ID}-frontend-agent"

# --- BLOQUE C: Integración (Rama RC) ---
echo ""
echo ">>> BLOQUE C: Integración y Rama RC"
echo "========================================="

update_status "C.1" "orchestrator" "🔄 Creando RC" "$RC_BRANCH"

# Validar alcance de escritura antes de fusionar Bloque B
"$SCOPE_CHECK_SCRIPT" "backend-agent" "${BASE_BRANCH}" "factory/${FEATURE_ID}-backend-agent" "$SDD_PROVIDER"
"$SCOPE_CHECK_SCRIPT" "frontend-agent" "${BASE_BRANCH}" "factory/${FEATURE_ID}-frontend-agent" "$SDD_PROVIDER"

# Crear rama RC desde base (que ya tiene db-agent)
git checkout -B "$RC_BRANCH" "${BASE_BRANCH}"

# Merge backend
git merge --no-ff "factory/${FEATURE_ID}-backend-agent" -m "merge: backend-agent for ${FEATURE_ID}" || {
  echo "Error: Conflicto merge backend-agent" >&2
  exit 1
}
persist_role_tasks_done "backend-agent"

# Merge frontend
git merge --no-ff "factory/${FEATURE_ID}-frontend-agent" -m "merge: frontend-agent for ${FEATURE_ID}" || {
  echo "Error: Conflicto merge frontend-agent" >&2
  exit 1
}
persist_role_tasks_done "frontend-agent"

update_status "C.1" "orchestrator" "✅ RC creado" "$RC_BRANCH"
persist_status_state "rc"

# --- BLOQUE D: QA / Grill-Me (Auditoría con reintentos acotados) ---
if [[ "$SKIP_QA" != "--skip-qa" ]]; then
  echo ""
  echo ">>> BLOQUE D: Auditoría QA (Grill-Me)"
  echo "========================================="

  QA_REPORT_PATH="$SDD_QA_REPORT_FILE"
  QA_PASSED=0

  for ((qa_iter=1; qa_iter<=MAX_QA_ITERATIONS; qa_iter++)); do
    echo "=== Iteración QA ${qa_iter}/${MAX_QA_ITERATIONS} ==="
    update_status "C.2" "qa-grill-agent" "🔄 Auditoria (${qa_iter}/${MAX_QA_ITERATIONS})" "factory/${FEATURE_ID}-qa-grill-agent"

    qa_exec_rc=0
    WORKTREE_RESET=1 run_agent "$FEATURE_ID" "qa-grill-agent" "--mode audit" "$RC_BRANCH" || qa_exec_rc=$?
    "$SCOPE_CHECK_SCRIPT" "qa-grill-agent" "${RC_BRANCH}" "factory/${FEATURE_ID}-qa-grill-agent" "$SDD_PROVIDER"

    QA_WORKTREE_REPORT=".worktrees/${FEATURE_ID}/qa-grill-agent/${QA_REPORT_PATH}"
    ACTIVE_QA_REPORT=""
    if [[ -f "$QA_WORKTREE_REPORT" ]]; then
      ACTIVE_QA_REPORT="$QA_WORKTREE_REPORT"
    elif [[ -f "$QA_REPORT_PATH" ]]; then
      ACTIVE_QA_REPORT="$QA_REPORT_PATH"
    fi

    FAILED_ROLES=""
    if [[ -n "$ACTIVE_QA_REPORT" && -f "$PARSE_QA_SCRIPT" ]]; then
      set +e
      FAILED_ROLES="$(python3 "$PARSE_QA_SCRIPT" "$ACTIVE_QA_REPORT" --print-roles)"
      verdict_rc=$?
      set -e
      if [[ $qa_exec_rc -eq 0 && $verdict_rc -eq 0 ]]; then
        QA_PASSED=1
        break
      fi
    elif [[ $qa_exec_rc -eq 0 ]]; then
      QA_PASSED=1
      break
    fi

    if [[ $qa_iter -lt $MAX_QA_ITERATIONS && -n "$FAILED_ROLES" ]]; then
      echo "=== QA rechazó la entrega; reintentando roles afectados ==="
      git checkout "$RC_BRANCH"
      while IFS= read -r retry_role; do
        [[ -z "$retry_role" ]] && continue
        run_agent "$FEATURE_ID" "$retry_role" "$(resolve_retry_task_ref "$retry_role" "$qa_iter")"
        "$SCOPE_CHECK_SCRIPT" "$retry_role" "${BASE_BRANCH}" "factory/${FEATURE_ID}-${retry_role}" "$SDD_PROVIDER"
        git merge --no-ff "factory/${FEATURE_ID}-${retry_role}" -m "merge: qa fix (${retry_role} iter ${qa_iter}) for ${FEATURE_ID}"
      done <<< "$FAILED_ROLES"
    else
      break
    fi
  done

  if [[ $QA_PASSED -eq 1 ]]; then
    git checkout "$RC_BRANCH"
    QA_BRANCH="factory/${FEATURE_ID}-qa-grill-agent"
    if [[ -n "$(git log --oneline "${RC_BRANCH}..${QA_BRANCH}" 2>/dev/null || true)" ]]; then
      echo "=== Integrando auditoría QA (${QA_BRANCH}) en ${RC_BRANCH} ==="
      git merge --no-ff "$QA_BRANCH" -m "merge: qa audit for ${FEATURE_ID}" || {
        echo "Error: Conflicto al integrar la rama QA" >&2
        exit 1
      }
    fi
    sync_qa_report
    if [[ -n "$ACTIVE_QA_REPORT" && -f "$EXTRACT_LEARNINGS_SCRIPT" ]]; then
      python3 "$EXTRACT_LEARNINGS_SCRIPT" "$ACTIVE_QA_REPORT" \
        --feature "$FEATURE_ID" \
        --output "$SDD_RETROSPECTIVE_FILE"
    fi
    if [[ "$SDD_PROVIDER" == "openspec" && -d "openspec/changes/${FEATURE_ID}" ]]; then
      echo "=== Archivando cambio OpenSpec: ${FEATURE_ID} ==="
      git checkout "$RC_BRANCH"
      if command -v openspec >/dev/null 2>&1; then
        openspec archive "$FEATURE_ID" --yes
      else
        ARCHIVE_DIR="openspec/changes/archive/$(date +%Y-%m-%d)-${FEATURE_ID}"
        mkdir -p "openspec/changes/archive"
        mv "openspec/changes/${FEATURE_ID}" "$ARCHIVE_DIR"
      fi
      git add -A openspec/
      git commit -m "chore(openspec): archive ${FEATURE_ID}" || true
    fi
    update_status "C.2" "qa-grill-agent" "✅ PASS" "factory/${FEATURE_ID}-qa-grill-agent"
    persist_status_state "qa-pass"
    python3 "$OKF_VALIDATOR_SCRIPT" --root "."
    push_rc_branch
    echo ""
    echo "========================================="
    echo "  ✅ FEATURE ${FEATURE_ID}: QA APROBADO"
    echo "  Rama RC lista para merge: ${RC_BRANCH}"
    echo "========================================="
  else
    update_status "C.2" "qa-grill-agent" "❌ REJECT" "factory/${FEATURE_ID}-qa-grill-agent"
    persist_status_state "qa-reject"
    echo ""
    echo "========================================="
    echo "  ❌ FEATURE ${FEATURE_ID}: QA RECHAZADO"
    echo "  Revisar tests/qa/, qa-report.json y logs del agente"
    echo "========================================="
    exit 1
  fi
else
  echo ""
  echo ">>> BLOQUE D: QA OMITIDO (--skip-qa)"
  echo "========================================="
  update_status "C.2" "qa-grill-agent" "⏭️ Omitido" "factory/${FEATURE_ID}-qa-grill-agent"
  persist_status_state "skip-qa"
  push_rc_branch
  echo ""
  echo "========================================="
  echo "  ⚠️  FEATURE ${FEATURE_ID}: RC CREADO (SIN QA)"
  echo "  Rama RC: ${RC_BRANCH}"
  echo "  Ejecute QA manualmente: $0 ${FEATURE_ID} --sdd ${SDD_PROVIDER}"
  echo "========================================="
fi

# Recordatorio final
echo ""
echo "Próximos pasos:"
echo "  1. Revisar ${RC_BRANCH} y crear PR hacia main"
echo "  2. Tras merge en main: git checkout main && git pull --ff-only"
echo "  3. Limpiar: $CLEANUP_SCRIPT ${FEATURE_ID}"