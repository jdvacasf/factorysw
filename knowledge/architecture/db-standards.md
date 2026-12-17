---
id: db-standards
domain: architecture
owner: db-agent
tags: [postgresql, migrations, schema, seeds, performance, conventions]
depends_on: []
updated_at: 2026-12-05
---
# Convenciones de Base de Datos

## 1. Motor y Configuración

| Propiedad | Valor |
|-----------|-------|
| Motor | PostgreSQL 16+ |
| Extensiones | `uuid-ossp`, `pg_trgm`, `btree_gin`, `citext` |
| Encoding | UTF-8 |
| Timezone | UTC (almacenamiento), IANA tz por usuario (presentación) |
| Pool | PgBouncer (transaction pooling) |

## 2. Convenciones de Nomenclatura

| Objeto | Convención | Ejemplo |
|--------|------------|---------|
| Tablas | `snake_case`, plural | `orders`, `order_items` |
| Columnas | `snake_case` | `created_at`, `total_amount` |
| PK | `id` (uuid) | `id uuid PRIMARY KEY` |
| FK | `{tabla}_id` | `order_id`, `user_id` |
| Índices | `idx_{tabla}_{columnas}` | `idx_orders_user_id_status` |
| Índices únicos | `uq_{tabla}_{columnas}` | `uq_users_email` |
| Constraints FK | `fk_{tabla}_{columna}` | `fk_orders_user_id` |
| Constraints Check | `ck_{tabla}_{regla}` | `ck_orders_total_positive` |
| Secuencias | `{tabla}_{columna}_seq` | (implícito en serial/identity) |
| Triggers | `trg_{tabla}_{evento}` | `trg_orders_updated_at` |
| Funciones | `fn_{verbo}_{sustantivo}` | `fn_calculate_order_total` |
| Vistas | `v_{sustantivo}` | `v_order_summary` |
| Enums | `{dominio}_type` | `order_status_type` |

## 3. Tipos de Datos

### Obligatorios
```sql
-- PK universal
id uuid PRIMARY KEY DEFAULT uuid_generate_v4()

-- Timestamps (siempre con zona horaria)
created_at timestamptz NOT NULL DEFAULT now()
updated_at timestamptz NOT NULL DEFAULT now()

-- Soft delete (opcional por tabla)
deleted_at timestamptz
```

### Recomendados
| Caso | Tipo |
|------|------|
| Dinero | `numeric(19,4)` (nunca float) |
| Porcentajes | `numeric(5,2)` |
| Cantidades enteras | `integer` / `bigint` |
| Texto libre | `text` (no `varchar(n)` salvo límite real) |
| Emails | `citext` (case-insensitive) |
| URLs | `text` + `CHECK (url ~ '^https?://')` |
| JSON estructurado | `jsonb` (con `CHECK` jsonschema si crítico) |
| Enum cerrado | `tipo_enum` (CREATE TYPE) |
| Banderas | `boolean` (no `char(1)` ni `smallint`) |

## 4. Estructura de Tablas Canónica

```sql
CREATE TABLE orders (
  -- Identidad
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  
  -- FKs (NOT NULL si obligatorio)
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  shipping_address_id uuid REFERENCES addresses(id) ON DELETE SET NULL,
  
  -- Datos de negocio
  status order_status_type NOT NULL DEFAULT 'pending',
  total_amount numeric(19,4) NOT NULL CHECK (total_amount >= 0),
  currency currency_type NOT NULL DEFAULT 'EUR',
  notes text,
  
  -- Auditoría
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid REFERENCES users(id),
  updated_by uuid REFERENCES users(id),
  
  -- Soft delete (opcional)
  deleted_at timestamptz
);

-- Índices de consulta frecuente
CREATE INDEX idx_orders_user_id_status ON orders(user_id, status) WHERE deleted_at IS NULL;
CREATE INDEX idx_orders_created_at ON orders(created_at DESC) WHERE deleted_at IS NULL;

-- Trigger updated_at
CREATE TRIGGER trg_orders_updated_at
  BEFORE UPDATE ON orders
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
```

## 5. Migraciones

### Archivo: `db/migrations/V{VVV}__{descripcion}.sql`
- **Formato**: `V001__create_orders_table.sql` (Flyway-style)
- **Transacción**: Cada archivo = 1 transacción (`BEGIN; ... COMMIT;`)
- **Reversible**: Incluir `DOWN` comentado o archivo separado `V001__create_orders_table.down.sql`
- **Idempotentes**: `CREATE TABLE IF NOT EXISTS`, `DROP INDEX IF EXISTS`

### Reglas
```sql
-- ✅ BUENO: Transacción explícita, reversible
BEGIN;

CREATE TABLE orders (...);
CREATE INDEX ...;

-- DOWN (para rollback manual)
-- DROP INDEX IF EXISTS idx_orders_user_id_status;
-- DROP TABLE IF EXISTS orders;

COMMIT;
```

- **Nunca** `DDL` autocommit fuera de migración
- **Nunca** `ALTER TABLE` en tabla con datos sin `DEFAULT` o `USING`
- **Siempre** `ANALYZE` tras carga masiva de datos
- **Migraciones destructivas**: Requirer aprobación + plan de rollback documentado

## 6. Seeds

### Archivo: `db/seeds/{entorno}/{tabla}.sql`
```
db/seeds/
├── development/
│   ├── users.sql
│   └── orders.sql
├── staging/
└── production/     # Solo datos de referencia (catálogos, config)
```

### Reglas
- `TRUNCATE ... RESTART IDENTITY CASCADE` antes de insertar (dev/staging)
- `ON CONFLICT DO NOTHING` para datos de referencia (idempotente)
- **Nunca** seeds de usuarios reales en producción
- Datos de test: Faker.js / pg_faker en CI

## 7. Índices y Performance

### Estrategia
| Patrón | Índice |
|--------|--------|
| FK frecuente | `idx_{tabla}_{fk}` |
| Filtro + orden | `idx_{tabla}_{filtro}_{orden}` (compuesto) |
| Búsqueda texto | `GIN` + `pg_trgm` en `text`/`citext` |
| JSONb path | `GIN (data jsonb_path_ops)` |
| Soft delete | Partial index `WHERE deleted_at IS NULL` |

### Análisis
```sql
-- Siempre antes/después de migración con datos
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT ...;

-- Stats actualizadas
ANALYZE orders;
```

## 8. Constraints de Negocio

### Nivel Base (DB)
```sql
-- Ranges válidos
CHECK (quantity > 0)
CHECK (discount_percent BETWEEN 0 AND 100)

-- Estados válidos (enum)
status order_status_type

-- Unicidad de negocio
UNIQUE (user_id, sku) WHERE deleted_at IS NULL
```

### Nivel Avanzado (Triggers/Funciones)
- **Integridad referencial compleja**: Trigger `BEFORE INSERT/UPDATE`
- **Auditoría automática**: Trigger → tabla `audit_log`
- **Denormalización controlada**: Trigger mantiene `orders.item_count`

### Reglas
- **No** lógica de negocio compleja en triggers (mover a aplicación)
- **Sí** validaciones que *deben* ser atómicas (concurrencia)
- Documentar cada trigger en `COMMENT ON TRIGGER`

## 9. Contratos de Datos (Data Contracts)

### Archivo: `knowledge/domain/{modulo}/data-contracts.md`
```markdown
# Contratos: orders

## Tabla: orders
| Columna | Tipo | Null | Default | Descripción |
|---------|------|------|---------|-------------|
| id | uuid | NO | uuid_generate_v4() | PK |
| user_id | uuid | NO | | FK → users |
| status | order_status_type | NO | 'pending' | Ver business-rules.md#order-status |
| total_amount | numeric(19,4) | NO | | ≥ 0 |
...

## Vistas
### v_order_summary
| Columna | Tipo | Fuente |
|---------|------|--------|
| order_id | uuid | orders.id |
| user_email | citext | users.email |
| item_count | int | orders.item_count |
...

## Enums
### order_status_type
- `pending` → `confirmed` → `shipped` → `delivered`
- `pending` → `cancelled`
- `confirmed` → `cancelled` (con reason_code)
```

## 10. Convenciones de Acceso (Backend)

### ORM / Query Builder
- **Preferir**: SQL crudo (pg) o Kysely (type-safe) / Drizzle
- **Evitar**: ORMs pesados (TypeORM, Sequelize) — opacidad de queries

### Patrones
```typescript
// Repository pattern (interface en dominio)
interface OrderRepository {
  findById(id: string): Promise<Order | null>;
  save(order: Order): Promise<void>;
}

// Implementación SQL tipada (Kysely)
class PgOrderRepository implements OrderRepository {
  async findById(id: string) {
    return db
      .selectFrom('orders')
      .where('id', '=', id)
      .where('deleted_at', 'is', null)
      .selectAll()
      .executeTakeFirst();
  }
}
```

### Transacciones
```typescript
// Una transacción por request HTTP (Unit of Work)
await db.transaction().execute(async (trx) => {
  const order = await orderRepo.save(order);
  await outboxRepo.insert({ event: 'order.created', payload: order });
});
```

## 11. Observabilidad DB

### Logs Lentos
- `log_min_duration_statement = 100ms` (dev), `1000ms` (prod)
- `auto_explain.log_min_duration = 500ms`

### Métricas Clave
- Conexiones activas / max
- Tasa de commits/rollbacks
- Hit ratio de buffer cache (> 99%)
- Tamaño de tablas/índices (crecimiento)