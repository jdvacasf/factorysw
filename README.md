---
id: factory-orchestrator-startup
domain: factory
owner: orchestrator
tags: [okf, orchestrator, startup, worktree, sdd, grill-me, cleanup]
depends_on: [root-index, specs-index]
updated_at: 2026-12-14
---
# Manual Operativo de la Factoría de Software Agéntica

Este documento define el ciclo de vida completo para operar la factoría de software basada en **Spec-Driven Development (SDD)**, conocimiento en **Open Knowledge Format (OKF)**, *skills* de `open-knowledge-format` y `jdvacasf/okf-retriever`, y ejecución aislada mediante *worktrees* de Git.

---

## 1. Estructura de Control y Repositorio

```text
.agents/
├── profiles/
│   ├── orchestrator.md          # Coordinador, planificación SDD y reporte
│   ├── db-agent.md              # Esquemas, migraciones y contratos de datos
│   ├── backend-agent.md         # Lógica de dominio, APIs y tests
│   ├── frontend-agent.md        # UI, estado y clientes tipados
│   └── qa-grill-agent.md        # Interrogatorio temprano y auditoría adversaria
├── skills/
│   ├── okf-official/            # open-knowledge-format/open-knowledge-format/tree/main/skills
│   └── okf-retriever/           # jdvacasf/okf-retriever
└── scripts/
    ├── setup_factory.sh         # Instala/actualiza skills OKF e índices base
    ├── orchestrator_init.sh     # Prepara rama base, spec.md y lanza Orquestador
    ├── dispatch_worktree.sh     # Lanza un agente individual en su worktree
    ├── dispatch_all.sh          # Ejecuta Bloque A -> Bloque B -> Rama RC -> QA
    ├── check_write_scope.sh     # Valida límites de escritura por rol antes de merge
    ├── validate_contracts.py    # Valida contratos ejecutables (OpenAPI, JSON Schema, SQL)
    ├── validate_okf.py          # Quality gate del grafo OKF (frontmatter, enlaces, okf_context)
    ├── parse_qa_verdict.py      # Parsea qa-report.json para reintentos acotados de QA
    ├── extract_qa_learnings.py  # Extrae learnings de qa-report.json a retrospective.md
    ├── resolve_sdd_paths.py     # Resuelve rutas SDD según proveedor (okf | speckit | openspec)
    ├── parse_sdd_tasks.py       # Extrae y marca tareas por rol en tasks.md (Spec Kit/OpenSpec)
    ├── update_status.py         # Actualiza status.md de forma determinista por fila
    ├── run_agent.sh             # Adaptador portable de CLI (codex, claude, gemini, agy, custom, manual) + logs
    └── cleanup_worktrees.sh     # Limpia worktrees y ramas temporales al cerrar

db/                              # Migraciones SQL (db/migrations/) y seeds (db/seeds/)
src/                             # Código de producto (src/backend/, src/frontend/)
tests/                           # Pruebas (backend/, frontend/, qa/, scripts/)
knowledge/
├── architecture/                # Estándares transversales (backend, frontend, db)
├── domain/                      # Reglas y contratos por dominio (auth, core, inventory)
├── contracts/                   # Contratos ejecutables congelados (*.openapi.json, *.schema.json)
└── specs/                       # Especificaciones, planes, status.md y retrospective.md
```

---

## 2. Flujo Operativo Paso a Paso

### Fase 0: Preparación del Entorno (una sola vez o al actualizar *skills*)

#### Prerrequisitos
* **Herramientas base:** `git`, `bash`, `python3` (3.10+ recomendado) y al menos un CLI de agente (`codex`, `claude`, `gemini`, `agy`, o comando propio con `AGENT_RUNNER=custom`). Si usas `AGENT_SANDBOX=docker`, requiere `docker`.
* **Repositorio Git con commit inicial:** Los scripts usan *worktrees*, por lo que el directorio debe estar inicializado en Git con al menos un commit en `main`:

```bash
git init -b main
git add .
git commit -m "chore: initial factory setup"
```

Sincroniza las *skills* oficiales de OKF, `okf-retriever` y verifica la salud de la factoría:

```bash
chmod +x .agents/scripts/*.sh .agents/scripts/*.py
./.agents/scripts/setup_factory.sh
python3 .agents/scripts/validate_okf.py --root .
python3 -m unittest discover -s tests/scripts -p 'test_*.py'
```

#### Selección de framework SDD (`okf` | `speckit` | `openspec`)

Por defecto la factoría usa el formato interno `okf` (`knowledge/specs/<id>/`). Puedes seleccionar `speckit` (`specs/<id>/` + `.specify/memory/constitution.md`) u `openspec` (`openspec/changes/<id>/`) mediante `--sdd <provider>` o la variable `SDD_PROVIDER`:

```bash
export SDD_PROVIDER=okf  # okf (defecto) | speckit | openspec
# Ejemplo con Spec Kit o OpenSpec adoptando specs ya generadas:
./.agents/scripts/orchestrator_init.sh 001 "Cancelar pedido" inventory main --sdd speckit --from-existing
./.agents/scripts/dispatch_all.sh 001 --sdd speckit
```

Para repartir el trabajo en `speckit`/`openspec`, cada tarea pendiente de `tasks.md` debe poder asignarse a un rol. El parser aplica este orden:

1. **Etiqueta explícita**: `[db]`, `[backend]`, `[frontend]`, `[qa]`.
2. **Rutas en el texto**: `db/`, `*.sql`, `src/backend/`, `src/api/`, `src/frontend/`, `*.tsx`/`*.jsx`/`*.css`, `tests/qa/`.
3. **Sección**: `## DB`, `## Backend`, `## Frontend`, `## QA` (también `## Base de Datos`, `## API`, `## UI`).

Solo cuentan los encabezados **dedicados** al rol (palabras del rol más relleno neutro como `Phase 2:`, `Tests` o `Changes`). Un encabezado narrativo que solo menciona un rol (`## Phase 3: User Story 1 - Review UI`) o que mezcla roles (`## API and UI integration`) se ignora: así una tarea sin etiqueta ni ruta no se despacha al especialista equivocado.

Las etiquetas nativas de Spec Kit (`[P]`, `[US1]`) se ignoran. Si hay tareas pendientes y ninguna es asignable, `dispatch_all.sh` aborta con error antes de tocar Git; si un rol no tiene tareas, el prompt se lo indica explícitamente para que no implemente las de otros.

En `speckit`/`openspec`, cada merge de rol marca sus tareas como `[x]` y **commitea** `tasks.md` en la rama (`chore(sdd): mark <rol> tasks done`), de modo que el progreso viaja con la rama RC. La RC se publica a `origin` después del QA (y del archivado OpenSpec), no antes.

`orchestrator_init.sh` **no genera** artefactos dentro de `specs/` ni `openspec/`: en esos modos exige que ya exista `spec.md`/`proposal.md` (creado por la herramienta nativa de Spec Kit u OpenSpec) y lo adopta sin sobrescribir; si falta, aborta con instrucciones. `--from-existing` se mantiene por compatibilidad, pero es redundante porque una spec existente nunca se sobrescribe.

En esos modos el estado operativo (`knowledge/specs/<id>/status.md`) usa filas **por rol** (`DB`, `Backend`, `Frontend`, `RC`, `QA`) en lugar de IDs de tarea fijos, y los reintentos de QA reciben la ruta del `qa-report.json` junto con `tasks.md` como contexto de corrección. `dispatch_all.sh` **commitea** el estado (y el `qa-report.json`/`retrospective.md`) en cada fase (`chore(sdd): update <id> status (<fase>)`), de modo que el progreso no queda como cambio sin seguimiento.

#### Selección de agente CLI, sandbox y observabilidad

Por defecto los scripts usan `codex`. Puedes configurar el motor, el aislamiento y los reintentos mediante variables de entorno gestionadas por `.agents/scripts/run_agent.sh` y `dispatch_all.sh`:

```bash
export AGENT_RUNNER=claude                # codex | claude | gemini | agy | custom | manual
export AGENT_RUNNER_QA_GRILL_AGENT=gemini # Sobrescribe solo para qa-grill-agent
export AGENT_SANDBOX=cli                  # none (defecto) | cli (codex/agy) | docker (--network none)
export MAX_QA_ITERATIONS=2                # Reintentos máximos tras REJECT de QA (defecto: 2)
# Con AGENT_SANDBOX=docker:
# export AGENT_DOCKER_IMAGE=node:20-slim
# export AGENT_DOCKER_NETWORK=none
# Con AGENT_RUNNER=custom:
# export AGENT_CMD='mi-cli --system "$AGENT_PROFILE_PATH" --prompt "$AGENT_PROMPT"'
```

Los logs de ejecución y metadatos (`exit_code`, `duration_seconds`, `timestamp_utc`) se guardan por defecto en `.worktrees/<feature-id>/logs/<rol>.log` y `<rol>.meta.json` (personalizable con `AGENT_LOG_DIR`).

---

### Fase 1: Inicialización del Orquestador e Interrogatorio (`Grill-Me`)

Arranca una nueva *feature* creando su rama base (`factory/<feature-id>-base`), el borrador `knowledge/specs/<feature-id>/spec.md` y lanzando al **Agente Orquestador**:

```bash
./.agents/scripts/orchestrator_init.sh \
  feat-105 \
  "Permitir cancelar un pedido en estado PENDING registrando reason_code" \
  inventory \
  main
```
*(Usa un dominio existente en `knowledge/domain/`, como `auth`, `core` o `inventory`, o crea uno nuevo antes de iniciar).*

Durante esta fase:
1. El Orquestador consulta `knowledge/` con `okf-retriever` y las *skills* de `okf-official`.
2. Invoca a `qa-grill-agent` en modo `--mode spec` para detectar ambigüedades, casos límite o contradicciones.
3. Te presenta las preguntas bloqueantes o la propuesta de `spec.md` y `plan.md`.

Antes de lanzar al Orquestador, `orchestrator_init.sh` **commitea los borradores** (`spec.md`, `plan.md`, `status.md` e índice) en la rama base, de modo que el *worktree* del agente los ve y el *merge* posterior no choca con ficheros sin seguimiento.

---

### Fase 2: Aprobación de Especificación y Plan Técnico

1. Responde a las preguntas bloqueantes del Orquestador para cerrar `knowledge/specs/feat-105/spec.md`.
2. Revisa y aprueba `knowledge/specs/feat-105/plan.md`, dividido en:
   - **Bloque A:** Cambios en BBDD y congelación de contratos (`data-contracts.md` / OpenAPI).
   - **Bloque B:** Implementación en paralelo de Backend y Frontend contra el contrato congelado.

---

### Fase 3: Ejecución de Especialistas y Auditoría Adversaria

Con `plan.md` aprobado, lanza la ejecución completa desde la raíz del repositorio:

```bash
./.agents/scripts/dispatch_all.sh feat-105
```

Este script automatiza los siguientes pasos:
1. **Bloque A (`db-agent`):** Aplica migraciones, actualiza contratos de datos y contratos ejecutables (`knowledge/contracts/*.openapi.json` / `*.schema.json`), valida con `check_write_scope.sh` y `validate_contracts.py`, y fusiona en `factory/feat-105-base`.
2. **Bloque B (`backend-agent` y `frontend-agent` en paralelo):** Cada agente trabaja en su propio *worktree* (`.worktrees/feat-105/<rol>`) respetando las restricciones de escritura de su perfil, verificadas antes del *merge*.
3. **Integración (`factory/feat-105-rc`):** Combina las ramas de especialistas en una rama candidata.
4. **Auditoría (`qa-grill-agent --mode audit`):** El QA se despliega en un *worktree* recreado desde la rama RC (no desde la base), por lo que audita exactamente el código integrado; su `check_write_scope.sh` compara `factory/feat-105-rc..factory/feat-105-qa-grill-agent`. Verifica criterios de aceptación, ausencia de *scope creep* y ejecuta pruebas adversarias en `tests/qa/`. Si `qa-report.json` indica `REJECT` con `failed_roles`, reintenta automáticamente hasta `MAX_QA_ITERATIONS` (por defecto `2`). Con `PASS`, la rama del QA se fusiona en la RC, así que `tests/qa/` y el informe forman parte del PR. El estado (`status.md`), el informe QA y la retrospectiva se commitean en la rama correspondiente.

*(Nota: Si necesitas relanzar un único agente tras un rechazo de QA, usa `./.agents/scripts/dispatch_worktree.sh feat-105 <rol> <tarea>`.)*

---

### Fase 4: Integración Final y Limpieza de Worktrees

1. Una vez que `qa-grill-agent` emite `PASS`:
   * Si se generó `knowledge/specs/feat-105/retrospective.md` (desde `qa-report.json`), revisa los aprendizajes con el Orquestador para consolidar nuevas reglas en `knowledge/domain/<dominio>/business-rules.md` y valida con `python3 .agents/scripts/validate_okf.py --root .`.
   * Integra `factory/feat-105-rc` en `main` (vía Pull Request o *merge* local).
2. Cambia a `main` y elimina los *worktrees* y ramas temporales de la *feature*:

```bash
git checkout main
git pull --ff-only
./.agents/scripts/cleanup_worktrees.sh feat-105
```

*(Si la feature fue descartada y existen ramas sin fusionar, añade `--force` al final del comando.)*