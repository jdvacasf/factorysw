# Diseño de Factoría de Software Agéntica (OKF + CLI Agents)

Arquitectura orientada a contratos para producir software mediante un **Agente Orquestador** que coordina especialistas (`frontend`, `backend`, `bbdd`, `qa-grill`), apoyados en repositorios de conocimiento en **Open Knowledge Format (OKF)** y **Skills de *retrieval* selectivo**.

---

## 1. Topología de la Factoría

```text
                        [ Usuario / Tech Lead ]
                                  │
                     (Instrucciones y aprobación)
                                  ▼
                    ┌───────────────────────────┐
                    │   Agente Orquestador      │
                    │ (Codex CLI / Antigravity) │
                    └─────────────┬─────────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │ Despacha tareas y contratos (specs / diffs / gates)│
        ▼                         ▼                         ▼
┌───────────────┐         ┌───────────────┐         ┌───────────────┐
│  Agente BBDD  │         │Agente Backend │         │Agente Frontend│
└───────┬───────┘         └───────┬───────┘         └───────┬───────┘
        └─────────────────────────┼─────────────────────────┘
                                  ▼
                    ┌───────────────────────────┐
                    │   Agente QA / Grill-Me    │
                    │  (Auditoría y tests adv.) │
                    └─────────────┬─────────────┘
                                  │
                 ┌────────────────┴────────────────┐
                 ▼                                 ▼
      [ Repositorio OKF ]               [ Sandbox / CI Gates ]
     (Conocimiento y Specs)            (Linters, Tests, Contratos)
```

---

## 2. Capa de Conocimiento en Formato OKF

Toda la documentación técnica, reglas de negocio, estándares y especificaciones reside en un árbol estructurado en **OKF** (Markdown con *frontmatter* YAML e índices navegables) para que los agentes consulten solo los nodos relevantes sin saturar su ventana de contexto.

### Estructura del repositorio OKF

```text
knowledge/
├── index.md                     # Mapa raíz de dominios y rutas
├── architecture/
│   ├── index.md
│   ├── backend-standards.md     # Convenciones API, errores, transacciones
│   ├── frontend-standards.md    # Diseño, estado, accesibilidad, componentes
│   └── db-standards.md          # Modelado, migraciones, índices, rendimiento
├── domain/
│   ├── index.md
│   └── <modulo>/
│       ├── index.md
│       ├── business-rules.md    # Reglas de negocio invariantes
│       └── data-contracts.md    # Esquemas OpenAPI / DDL / Eventos
└── specs/
    └── <feature-id>/
        ├── spec.md              # Requisitos y criterios de aceptación
        ├── plan.md              # Diseño técnico y reparto por especialista
        └── status.md            # Estado de ejecución y bloqueos
```

### Ejemplo de nodo OKF (`business-rules.md`)

```yaml
---
id: dom-orders-rules
domain: orders
owner: backend
tags: [pedidos, estados, transacciones]
depends_on: [db-orders-schema]
updated_at: 2026-12-03
---
# Reglas de Negocio: Gestión de Pedidos

## Invariantes
- Un pedido en estado `PAID` no puede volver a `PENDING`.
- Toda cancelación requiere registrar `reason_code` y usuario ejecutor.
```

---

## 3. Skills de Retrieval y Configuración por Agente

Cada agente ejecuta en su propia sesión aislada (*worktree* de Git o contenedor efímero) con instrucciones base (`AGENTS.md` / `GEMINI.md`) y **Skills** específicas para navegar el repositorio OKF.

### Skill compartida de *retrieval* (`okf-graph-retrieval` / `okf_context`)

La *skill* `okf-graph-retrieval` (empaquetada en `jdvacasf/okf-retriever`) opera sobre el grafo OKF mediante las herramientas deterministas de `okf_context`:

1. **Navegación y búsqueda selectiva (`browse_okf`, `search_okf_context`):** Explora `knowledge/` por ruta, tipo, dominio o etiquetas leyendo metadatos y *snippets* antes de abrir secciones completas.
2. **Extracción de contratos y secciones (`inspect_okf_concept`, `search_okf_sections`, `read_okf_section`):** Extrae metadatos, enlaces y secciones concretas (OpenAPI, DDL, reglas de negocio) con trazabilidad exacta (`path`, `section_id`).
3. **Análisis de impacto y contexto acotado (`traverse_okf_graph`, `get_okf_context`):** Recorre el grafo de enlaces (entrantes, salientes o ambos) para detectar módulos afectados y construir contexto deduplicado bajo un límite de tokens.

### Catálogo de agentes especializados

| Agente | Responsabilidad | Skills específicas | Restricciones de escritura |
| :--- | :--- | :--- | :--- |
| **Orquestador** | Interpreta la petición, consulta OKF, redacta `spec.md`/`plan.md`, asigna subtareas, consolida avances y reporta al usuario. | `okf-graph-retrieval` (`browse_okf`, `traverse_okf_graph`), `okf-generate`, `spec-planner` | Solo escribe en `knowledge/specs/**` y coordina ramas/tareas. No escribe código de producto. |
| **Agente BBDD** | Diseña esquemas, migraciones idempotentes, índices, vistas y consultas optimizadas. | `okf-graph-retrieval` (`inspect_okf_concept`, `read_okf_section`), `okf-generate`, `sql-migration-check`, `explain-plan` | Solo modifica `db/migrations/**`, `db/seeds/**` y actualiza `data-contracts.md`. |
| **Agente Backend** | Implementa endpoints, lógica de dominio, integraciones y pruebas unitarias/integración. | `okf-graph-retrieval` (`search_okf_sections`, `read_okf_section`), `okf-consume`, `openapi-validator`, `unit-test-runner` | Solo modifica `src/backend/**` y `tests/backend/**`. |
| **Agente Frontend** | Implementa vistas, componentes, gestión de estado y clientes tipados contra el contrato OpenAPI. | `okf-graph-retrieval` (`search_okf_sections`, `read_okf_section`), `okf-consume`, `ui-a11y-check`, `e2e-runner` | Solo modifica `src/frontend/**` y `tests/frontend/**`. |
| **Agente QA / Grill-Me** | Cuestiona ambigüedades, ejecuta pruebas adversarias, audita cumplimiento contra `spec.md` y bloquea entregas defectuosas. | `okf-graph-retrieval` (`browse_okf`, `traverse_okf_graph`, `get_okf_context`), `okf-consume`, `grill-spec`, `security-lint`, `contract-diff` | **Solo lectura** en código de producto; escribe únicamente en `tests/qa/**` e informes de auditoría. |

---

## 4. Ciclo de Ejecución Paso a Paso

### Fase 1: Recepción e interrogatorio inicial (`Grill-Me` temprano)
1. El usuario entrega una necesidad al **Agente Orquestador**.
2. El Orquestador usa `okf-graph-retrieval` (`browse_okf` / `search_okf_context`) para localizar reglas de negocio y contratos existentes.
3. Invoca al **Agente QA / Grill-Me** en modo *interrogatorio* (`grill-spec`) sobre el borrador de `spec.md` para detectar vacíos, contradicciones o casos límite no cubiertos.
4. Si hay ambigüedades críticas, el Orquestador presenta preguntas concretas al usuario antes de gastar tokens en implementación.

### Fase 2: Planificación y contrato único
1. Con la especificación cerrada, el Orquestador genera `plan.md` dividiendo el trabajo en unidades atómicas y ordenadas por dependencia:
   * **Bloque A (Contrato):** Cambios en BBDD y especificación OpenAPI.
   * **Bloque B (Implementación paralela):** Backend y Frontend trabajando contra el mismo contrato congelado.
2. El Orquestador presenta el plan y los contratos al usuario para aprobación.

### Fase 3: Ejecución aislada por especialista
1. El Orquestador lanza los agentes CLI (`codex` / `antigravity`) sobre *worktrees* de Git separados (`feat/<id>-db`, `feat/<id>-be`, `feat/<id>-fe`):
   * Primero ejecuta **Agente BBDD** y valida migraciones.
   * Una vez validado el contrato de datos/API, lanza en paralelo **Agente Backend** y **Agente Frontend**.
2. Cada agente consulta sus estándares en OKF mediante sus *skills* y ejecuta los tests locales de su capa antes de reportar finalización.

### Fase 4: Auditoría adversaria (`QA / Grill-Me`) y cierre
1. El Orquestador integra las ramas en una rama de integración (`feat/<id>-rc`) y lanza al **Agente QA / Grill-Me**.
2. **QA / Grill-Me** verifica:
   * Cumplimiento estricto de cada criterio de aceptación de `spec.md`.
   * Ausencia de cambios fuera de alcance (*scope creep*).
   * Pruebas de borde, validación de errores, seguridad y regresión.
3. Si QA rechaza algún punto, devuelve un listado de hallazgos reproducibles al Orquestador, quien reasigna la corrección al especialista correspondiente (máximo 2 iteraciones antes de escalar al usuario).
4. Cuando todas las puertas pasan, el Orquestador actualiza la documentación OKF afectada y presenta al usuario un resumen ejecutivo con métricas, *diff* consolidado y enlace al PR.

---

## 5. Puertas de Calidad y Gobernanza

* **Aislamiento de permisos:** Ningún agente especialista tiene acceso directo a ramas protegidas ni a entornos reales; operan en contenedores sin salida a internet salvo registros internos y servidores MCP autorizados.
* **Presupuesto de contexto y bucle:** Cada tarea tiene un límite máximo de iteraciones y tokens; si un agente falla dos veces la misma prueba, se detiene y escala al Orquestador.
* **Trazabilidad obligatoria:** Cada commit o informe de agente referencia el `id` del nodo OKF (`spec.md` y tarea) que justifica el cambio.