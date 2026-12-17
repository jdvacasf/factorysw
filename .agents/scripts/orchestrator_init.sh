#!/usr/bin/env bash
set -euo pipefail

# orchestrator_init.sh
# Inicializa una nueva feature: crea rama base, borrador spec.md y lanza Orquestador + Grill-Me.

if [[ $# -lt 3 ]]; then
  echo "Uso: $0 <feature-id> <descripcion> <dominio> [base-branch] [--sdd okf|speckit|openspec] [--from-existing]" >&2
  echo "Ejemplo: $0 feat-105 \"Permitir cancelar pedido PENDING con reason_code\" inventory main" >&2
  exit 1
fi

POSITIONAL=()
SDD_PROVIDER="${SDD_PROVIDER:-okf}"
FROM_EXISTING=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --sdd)
      if [[ $# -lt 2 || -z "${2:-}" ]]; then
        echo "Error: --sdd requiere un valor (okf|speckit|openspec)." >&2
        exit 1
      fi
      SDD_PROVIDER="$2"
      shift 2
      ;;
    --from-existing)
      FROM_EXISTING=1
      shift
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

FEATURE_ID="${POSITIONAL[0]}"
DESCRIPTION="${POSITIONAL[1]}"
DOMAIN="${POSITIONAL[2]}"
BASE_BRANCH="${POSITIONAL[3]:-main}"

RESOLVE_SDD_SCRIPT=".agents/scripts/resolve_sdd_paths.py"
if ! SDD_ENV="$(python3 "$RESOLVE_SDD_SCRIPT" --feature "$FEATURE_ID" --provider "$SDD_PROVIDER" --root ".")"; then
  echo "Error: no se pudieron resolver las rutas SDD para '${FEATURE_ID}' (${SDD_PROVIDER})." >&2
  exit 1
fi
eval "$SDD_ENV"
export SDD_PROVIDER

SPEC_DIR="$SDD_SPEC_DIR"
SPEC_FILE="$SDD_SPEC_FILE"
PLAN_FILE="$SDD_PLAN_FILE"
STATUS_FILE="$SDD_STATUS_FILE"

# En speckit/openspec la factoría no genera especificaciones: exige las nativas.
if [[ "$SDD_PROVIDER" != "okf" && ! -f "$SPEC_FILE" ]]; then
  echo "Error: no existe ${SPEC_FILE} para ${FEATURE_ID} (${SDD_PROVIDER})." >&2
  echo "Genere la especificación con la herramienta nativa (Spec Kit / OpenSpec) y vuelva a ejecutar." >&2
  echo "La factoría no escribe plantillas OKF dentro de specs/ ni openspec/." >&2
  exit 1
fi

ORCHESTRATOR_PROFILE=".agents/profiles/orchestrator.md"
QA_PROFILE=".agents/profiles/qa-grill-agent.md"
OKF_VALIDATOR_SCRIPT=".agents/scripts/validate_okf.py"
RUN_AGENT_SCRIPT=".agents/scripts/run_agent.sh"
SCOPE_CHECK_SCRIPT=".agents/scripts/check_write_scope.sh"
BASE_BRANCH_NAME="factory/${FEATURE_ID}-base"

TODAY="$(date +%Y-%m-%d)"

# 1. Validaciones
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Error: Debe ejecutarse dentro de un repositorio Git." >&2
  exit 1
fi

if [[ ! -f "$ORCHESTRATOR_PROFILE" || ! -f "$QA_PROFILE" ]]; then
  echo "Error: Perfiles de agente no encontrados. Ejecute setup_factory.sh primero." >&2
  exit 1
fi

if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
  echo "Error: El repositorio debe tener al menos un commit inicial." >&2
  exit 1
fi

if [[ -f "$RUN_AGENT_SCRIPT" ]]; then
  "$RUN_AGENT_SCRIPT" --check "orchestrator"
fi

if ! git show-ref --verify --quiet "refs/heads/${BASE_BRANCH}"; then
  echo "Error: Rama base '${BASE_BRANCH}' no existe." >&2
  exit 1
fi

if [[ -f "$OKF_VALIDATOR_SCRIPT" ]]; then
  echo "=== [0/5] Validando grafo OKF (quality gate de entrada) ==="
  python3 "$OKF_VALIDATOR_SCRIPT" --root "."
fi

# 2. Crear rama base de la feature
echo "=== [1/5] Creando rama base: ${BASE_BRANCH_NAME} ==="
git checkout -B "${BASE_BRANCH_NAME}" "${BASE_BRANCH}"

# 3. Crear estructura de spec
echo "=== [2/5] Preparando especificación (${SDD_PROVIDER}) en ${SPEC_DIR} ==="
mkdir -p "${SPEC_DIR}" "$(dirname "${STATUS_FILE}")"

if [[ -f "$SPEC_FILE" ]]; then
  echo "Adoptando especificación existente: $SPEC_FILE"
  if [[ $FROM_EXISTING -eq 1 ]]; then
    echo "  (--from-existing redundante: una spec existente nunca se sobrescribe)"
  fi
elif [[ "$SDD_PROVIDER" != "okf" ]]; then
  # Inalcanzable: el guard previo ya exige la spec nativa.
  echo "Error: falta ${SPEC_FILE} para ${SDD_PROVIDER}." >&2
  exit 1
else
  cat <<EOF > "$SPEC_FILE"
---
id: spec-${FEATURE_ID}
domain: ${DOMAIN}
owner: orchestrator
tags: [spec, sdd, ${FEATURE_ID}]
depends_on: []
updated_at: ${TODAY}
---
# Especificación: ${FEATURE_ID}

## Descripción
${DESCRIPTION}

## Contexto y Motivación
<!-- ¿Por qué es necesario este cambio? ¿Qué problema resuelve? -->

## Criterios de Aceptación
<!-- Lista numerada, verificable y testeable -->
1. **AC-1**: 
2. **AC-2**: 

## Reglas de Negocio Afectadas
<!-- Referencia a IDs de knowledge/domain/*/business-rules.md -->
- 

## Contratos de Datos / API Esperados
<!-- Referencia a knowledge/domain/*/data-contracts.md o nuevo contrato -->
- 

## Casos Límite y Consideraciones
<!-- Concurrencia, idempotencia, permisos, errores, migraciones -->

## Fuera de Alcance (Out of Scope)
<!-- Qué NO se hace en esta feature -->

## Métricas de Éxito
<!-- Cómo medimos que la feature funciona -->
EOF
  echo "Creado borrador: $SPEC_FILE"
fi

if [[ -f "$PLAN_FILE" ]]; then
  echo "Plan existente: $PLAN_FILE (no sobrescrito)"
elif [[ "$SDD_PROVIDER" != "okf" ]]; then
  echo "Aviso: no existe ${PLAN_FILE}; el orquestador deberá generarlo en formato ${SDD_PROVIDER}."
else
  cat <<EOF > "$PLAN_FILE"
---
id: plan-${FEATURE_ID}
domain: ${DOMAIN}
owner: orchestrator
tags: [plan, sdd, ${FEATURE_ID}]
depends_on: ["spec-${FEATURE_ID}"]
updated_at: ${TODAY}
---
# Plan Técnico: ${FEATURE_ID}

## Bloque A: Contratos y Base de Datos (Secuencial)
### Tarea A.1: db-agent
- **Objetivo**: 
- **Archivos a modificar**: \`db/migrations/\`, \`db/seeds/\`, \`knowledge/domain/${DOMAIN}/data-contracts.md\`
- **Criterios de validación**: Migración reversible, \`EXPLAIN\` planes OK, contratos actualizados

## Bloque B: Implementación Paralela (Tras validar Bloque A)
### Tarea B.1: backend-agent
- **Objetivo**: 
- **Archivos a modificar**: \`src/backend/\`, \`tests/backend/\`
- **Contrato**: OpenAPI congelado en \`data-contracts.md\`
- **Criterios de validación**: Tests unitarios + integración pasan, valida contrato

### Tarea B.2: frontend-agent
- **Objetivo**: 
- **Archivos a modificar**: \`src/frontend/\`, \`tests/frontend/\`
- **Contrato**: Tipos TypeScript generados desde OpenAPI
- **Criterios de validación**: Lint, type-check, tests componente + E2E pasan

## Bloque C: Integración y QA
### Tarea C.1: Rama RC
- Merge \`factory/${FEATURE_ID}-db-agent\`, \`factory/${FEATURE_ID}-backend-agent\`, \`factory/${FEATURE_ID}-frontend-agent\` → \`factory/${FEATURE_ID}-rc\`

### Tarea C.2: qa-grill-agent (--mode audit)
- Validar criterios de aceptación de \`spec.md\`
- Verificar ausencia de scope creep
- Ejecutar pruebas adversarias en \`tests/qa/\`

## Dependencias y Orden
1. A.1 → (B.1 || B.2) → C.1 → C.2

## Riesgos y Mitigaciones
| Riesgo | Probabilidad | Impacto | Mitigación |
|--------|--------------|---------|------------|
|  |  |  |  |
EOF
  echo "Creado borrador: $PLAN_FILE"
fi

if [[ "$SDD_PROVIDER" == "okf" ]]; then
  STATUS_DEPENDS="[\"spec-${FEATURE_ID}\", \"plan-${FEATURE_ID}\"]"
  STATUS_ROWS="| A.1 | db-agent | ⏳ Pendiente | factory/${FEATURE_ID}-db-agent |  |
| B.1 | backend-agent | ⏳ Pendiente | factory/${FEATURE_ID}-backend-agent |  |
| B.2 | frontend-agent | ⏳ Pendiente | factory/${FEATURE_ID}-frontend-agent |  |
| C.1 | orchestrator | ⏳ Pendiente | factory/${FEATURE_ID}-rc |  |
| C.2 | qa-grill-agent | ⏳ Pendiente | factory/${FEATURE_ID}-qa-grill-agent |  |"
else
  STATUS_DEPENDS="[]"
  STATUS_ROWS="| DB | db-agent | ⏳ Pendiente | factory/${FEATURE_ID}-db-agent |  |
| Backend | backend-agent | ⏳ Pendiente | factory/${FEATURE_ID}-backend-agent |  |
| Frontend | frontend-agent | ⏳ Pendiente | factory/${FEATURE_ID}-frontend-agent |  |
| RC | orchestrator | ⏳ Pendiente | factory/${FEATURE_ID}-rc |  |
| QA | qa-grill-agent | ⏳ Pendiente | factory/${FEATURE_ID}-qa-grill-agent |  |"
fi

if [[ ! -f "$STATUS_FILE" ]]; then
  cat <<EOF > "$STATUS_FILE"
---
id: status-${FEATURE_ID}
domain: ${DOMAIN}
owner: orchestrator
tags: [status, sdd, ${FEATURE_ID}]
depends_on: ${STATUS_DEPENDS}
updated_at: ${TODAY}
---
# Estado de Ejecución: ${FEATURE_ID}

## Fase Actual: 1 - Spec (Interrogatorio Grill-Me)

## Tareas
| Tarea | Agente | Estado | Rama | Observaciones |
|-------|--------|--------|------|---------------|
${STATUS_ROWS}

## Bloqueos
<!-- Lista de preguntas bloqueantes del Grill-Me o dependencias externas -->

## Historial de Cambios
- ${TODAY}: Inicialización de feature
EOF
  echo "Creado borrador: $STATUS_FILE"
else
  echo "Ya existe: $STATUS_FILE (no sobrescrito)"
fi

# 4. Actualizar índice de specs (solo en modo okf)
SPEC_INDEX="knowledge/specs/index.md"
if [[ "$SDD_PROVIDER" == "okf" ]] && ! grep -q "${FEATURE_ID}" "$SPEC_INDEX"; then
  echo "- [${FEATURE_ID}](${FEATURE_ID}/spec.md) — ${DESCRIPTION}" >> "$SPEC_INDEX"
  echo "Actualizado índice: $SPEC_INDEX"
fi

# 4b. Persistir borradores en la rama base para que el worktree del orquestador los vea
DRAFT_PATHS=("$SPEC_FILE" "$STATUS_FILE")
[[ -f "$PLAN_FILE" ]] && DRAFT_PATHS+=("$PLAN_FILE")
[[ "$SDD_PROVIDER" == "okf" && -f "$SPEC_INDEX" ]] && DRAFT_PATHS+=("$SPEC_INDEX")
if [[ -n "$(git status --porcelain -- "${DRAFT_PATHS[@]}")" ]]; then
  git add -- "${DRAFT_PATHS[@]}"
  git commit -q -m "chore(sdd): scaffold ${FEATURE_ID} specification (${SDD_PROVIDER})"
  echo "Borradores persistidos en ${BASE_BRANCH_NAME}"
fi

# 5. Lanzar Orquestador en worktree temporal para Grill-Me
echo "=== [3/5] Preparando worktree para Orquestador ==="
WORKTREE_DIR=".worktrees/${FEATURE_ID}/orchestrator"
mkdir -p ".worktrees/${FEATURE_ID}"

SDD_PROMPT_HINT=""
if [[ "$SDD_PROVIDER" != "okf" ]]; then
  SDD_PROMPT_HINT="Si PLAN_FILE o TASKS_FILE no existen, genéralos en el formato nativo de ${SDD_PROVIDER} (sin frontmatter OKF).
    
    "
fi

if [[ ! -d "$WORKTREE_DIR" ]]; then
  git worktree add -B "factory/${FEATURE_ID}-orchestrator" "$WORKTREE_DIR" "${BASE_BRANCH_NAME}"
fi

echo "=== [4/5] Ejecutando Orquestador (carga OKF + Grill-Me espec) ==="
(
  cd "$WORKTREE_DIR"
  export OKF_SKILLS_PATH="$OLDPWD/.agents/skills/okf-official"
  export OKF_RETRIEVER_PATH="$OLDPWD/.agents/skills/okf-retriever"
  export AGENT_LOG_DIR="${AGENT_LOG_DIR:-$OLDPWD/.worktrees/${FEATURE_ID}/logs}"

  "$OLDPWD/.agents/scripts/run_agent.sh" \
    "orchestrator" \
    "$OLDPWD/$ORCHESTRATOR_PROFILE" \
    "Contexto de skills OKF en '\$OKF_SKILLS_PATH' y okf-retriever en '\$OKF_RETRIEVER_PATH'. 
    
    FEATURE_ID: ${FEATURE_ID}
    SDD_PROVIDER: ${SDD_PROVIDER}
    DOMINIO: ${DOMAIN}
    SPEC_FILE: ${SPEC_FILE}
    PLAN_FILE: ${PLAN_FILE}
    TASKS_FILE: ${SDD_TASKS_FILE}
    CONSTITUTION_FILE: ${SDD_CONSTITUTION_FILE:-N/A}
    
    ${SDD_PROMPT_HINT}INSTRUCCIONES:
    1. Usa okf-retriever para cargar reglas de negocio (knowledge/domain/${DOMAIN}/business-rules.md) y contratos (data-contracts.md) del dominio.
    2. Lee ${SPEC_FILE} y, si existe, ${PLAN_FILE}.
    3. Invoca a qa-grill-agent en modo --mode spec para interrogatorio temprano.
    4. Presenta al usuario las preguntas bloqueantes o la spec.md aprobada.
    5. Actualiza status.md con el resultado."
)

# 6. Sincronizar cambios del Orquestador (spec.md / plan.md) hacia la rama base
ORCH_BRANCH="factory/${FEATURE_ID}-orchestrator"
if [[ -n "$(git log --oneline "${BASE_BRANCH_NAME}..${ORCH_BRANCH}" 2>/dev/null || true)" ]]; then
  echo "=== [5/5] Sincronizando ${ORCH_BRANCH} -> ${BASE_BRANCH_NAME} ==="
  if [[ -f "$SCOPE_CHECK_SCRIPT" ]]; then
    "$SCOPE_CHECK_SCRIPT" "orchestrator" "${BASE_BRANCH_NAME}" "${ORCH_BRANCH}" "$SDD_PROVIDER"
  fi
  git checkout "${BASE_BRANCH_NAME}"
  git merge --no-ff "${ORCH_BRANCH}" -m "merge: orchestrator spec/plan for ${FEATURE_ID}"
fi