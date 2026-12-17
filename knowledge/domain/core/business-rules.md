---
id: core-business-rules
domain: core
owner: domain-expert
tags: [invariants, rules, core]
depends_on: []
updated_at: 2026-12-05
---
# Reglas de Negocio: Core

Módulo central con invariantes transversales al sistema.

## BR-CORE-001: Identidad Única
**Invariante**: Toda entidad persistente tiene `id uuid PRIMARY KEY` generado por BD (`uuid_generate_v4()`).
- **Citación**: `data-contracts.md` → todas las tablas
- **Validación**: Migración `V001__enable_uuid_extension.sql`

## BR-CORE-002: Auditoría Obligatoria
**Invariante**: Toda tabla de negocio incluye `created_at`, `updated_at` (`timestamptz NOT NULL DEFAULT now()`).
- **Trigger**: `fn_set_updated_at()` actualiza `updated_at` en `UPDATE`
- **Excepción**: Tablas de solo lectura / catálogos estáticos

## BR-CORE-003: Soft Delete Estándar
**Invariante**: Borrado lógico vía `deleted_at timestamptz NULL`.
- **Consultas**: `WHERE deleted_at IS NULL` (partial indexes)
- **Hard delete**: Solo migraciones / admin con auditoría

## BR-CORE-004: Moneda y Dinero
**Invariante**: 
- Importes: `numeric(19,4)` (4 decimales, rango ±999 trillones)
- Moneda: `currency_type` enum (ISO 4217: `EUR`, `USD`, `GBP`...)
- **Nunca** `float`/`double`/`real` para dinero
- Conversión: Solo en presentación (tipo de cambio del día)

## BR-CORE-005: Timezone
**Invariante**: 
- Almacenamiento: **UTC** (`timestamptz`)
- Presentación: IANA tz por usuario (`Europe/Madrid`, `America/New_York`)
- **Nunca** `timestamp` sin zona horaria

## BR-CORE-006: Idempotencia de Operaciones Mutantes
**Invariante**: Endpoints `POST`/`PUT`/`PATCH`/`DELETE` aceptan header `Idempotency-Key: <uuid>`.
- Clave: `{user_id}:{endpoint}:{key}`
- TTL: 24h en tabla `idempotency_keys`
- Respuesta: `2xx` con mismo body si clave ya procesada

## BR-CORE-007: Versionado Optimista
**Invariante**: Entidades mutables tienen `version integer NOT NULL DEFAULT 1`.
- `UPDATE ... SET version = version + 1 WHERE id = ? AND version = ?`
- Conflicto (`0 rows`) → `409 Conflict` / `ConcurrencyError`

## BR-CORE-008: Paginación Estándar
**Invariante**: Listados usan cursor-based pagination.
- Request: `?cursor=<base64>&limit=20`
- Response: `{ data: [], next_cursor: "..." }`
- **No** offset/limit (inestable en datos mutantes)

## BR-CORE-009: Outbox Pattern
**Invariante**: Eventos de dominio → tabla `outbox` en **misma transacción** que el aggregate.
```sql
CREATE TABLE outbox (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  aggregate_type text NOT NULL,      -- 'Order'
  aggregate_id uuid NOT NULL,
  event_type text NOT NULL,          -- 'order.created'
  payload jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz
);
-- Índice para publicador
CREATE INDEX idx_outbox_unpublished ON outbox(published_at) WHERE published_at IS NULL;
```
- Publicador async (Debezium / pg_notify / poller) lee y publica
- **Garantía**: At-least-once (consumidor idempotente)

## BR-CORE-010: Rate Limiting
**Invariante**: Token bucket por `(user_id | IP) + endpoint`.
- Config: `knowledge/config/rate-limits.yaml`
- Response `429` con `Retry-After` header