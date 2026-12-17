---
id: core-data-contracts
domain: core
owner: db-agent
tags: [ddl, schema, contracts, core]
depends_on: [core-business-rules, db-standards]
updated_at: 2026-12-05
---
# Contratos de Datos: Core

Esquemas congelados, migraciones y seeds del módulo core.

## 1. Extensiones y Tipos Base

### Migración: `V001__enable_extensions.sql`
```sql
-- Extensiones requeridas
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";
CREATE EXTENSION IF NOT EXISTS "citext";

-- Tipos enum transversales
CREATE TYPE currency_type AS ENUM ('EUR', 'USD', 'GBP', 'JPY', 'CNY');
CREATE TYPE locale_type AS ENUM ('es_ES', 'en_US', 'fr_FR', 'de_DE', 'it_IT');
```

## 2. Tablas Core

### 2.1 `users` — Usuarios del sistema
```sql
CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  
  -- Identidad
  email citext NOT NULL UNIQUE,
  password_hash text NOT NULL,           -- Argon2id
  full_name text NOT NULL,
  avatar_url text,
  locale locale_type NOT NULL DEFAULT 'es_ES',
  timezone text NOT NULL DEFAULT 'Europe/Madrid',  -- IANA tz
  
  -- Estado
  is_active boolean NOT NULL DEFAULT true,
  is_verified boolean NOT NULL DEFAULT false,
  last_login_at timestamptz,
  
  -- Auditoría
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz,
  
  -- Versionado optimista
  version integer NOT NULL DEFAULT 1
);

-- Índices
CREATE INDEX idx_users_email ON users(email) WHERE deleted_at IS NULL;
CREATE INDEX idx_users_active ON users(is_active) WHERE deleted_at IS NULL;

-- Trigger updated_at
CREATE TRIGGER trg_users_updated_at
  BEFORE UPDATE ON users
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
```

**Contrato API** (`users`):
| Campo | Tipo | Null | Descripción |
|-------|------|------|-------------|
| id | uuid | NO | PK |
| email | string | NO | Único, citext |
| full_name | string | NO | |
| avatar_url | string | SÍ | URL opcional |
| locale | enum | NO | `es_ES` \| `en_US` \| ... |
| timezone | string | NO | IANA tz |
| is_active | boolean | NO | |
| is_verified | boolean | NO | Email verificado |
| created_at | ISO8601 | NO | UTC |
| updated_at | ISO8601 | NO | UTC |

---

### 2.2 `roles` — Roles RBAC
```sql
CREATE TABLE roles (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  code text NOT NULL UNIQUE,           -- 'admin', 'manager', 'operator'
  name text NOT NULL,
  description text,
  is_system boolean NOT NULL DEFAULT false,  -- No borrable
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

**Seed** (`db/seeds/production/roles.sql`):
```sql
INSERT INTO roles (code, name, description, is_system) VALUES
  ('admin', 'Administrador', 'Acceso total', true),
  ('manager', 'Gestor', 'Gestión operativa', true),
  ('operator', 'Operador', 'Ejecución tareas', true),
  ('viewer', 'Visualizador', 'Solo lectura', true)
ON CONFLICT (code) DO NOTHING;
```

---

### 2.3 `user_roles` — Asignación usuario-rol (muchos a muchos)
```sql
CREATE TABLE user_roles (
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role_id uuid NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  assigned_by uuid REFERENCES users(id),
  assigned_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz,              -- NULL = indefinido
  PRIMARY KEY (user_id, role_id)
);

CREATE INDEX idx_user_roles_user ON user_roles(user_id) WHERE expires_at IS NULL OR expires_at > now();
CREATE INDEX idx_user_roles_role ON user_roles(role_id);
```

---

### 2.4 `permissions` — Permisos atómicos
```sql
CREATE TABLE permissions (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  code text NOT NULL UNIQUE,           -- 'orders:read', 'orders:write', 'users:delete'
  resource text NOT NULL,              -- 'orders', 'users', 'inventory'
  action text NOT NULL,                -- 'read', 'write', 'delete', 'manage'
  description text,
  created_at timestamptz NOT NULL DEFAULT now()
);
```

**Seed** (parcial):
```sql
INSERT INTO permissions (code, resource, action) VALUES
  ('orders:read', 'orders', 'read'),
  ('orders:write', 'orders', 'write'),
  ('orders:delete', 'orders', 'delete'),
  ('users:read', 'users', 'read'),
  ('users:write', 'users', 'write'),
  ('inventory:read', 'inventory', 'read'),
  ('inventory:write', 'inventory', 'write')
ON CONFLICT (code) DO NOTHING;
```

---

### 2.5 `role_permissions` — Roles → Permisos
```sql
CREATE TABLE role_permissions (
  role_id uuid NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  permission_id uuid NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
  PRIMARY KEY (role_id, permission_id)
);
```

---

### 2.6 `idempotency_keys` — Claves de idempotencia
```sql
CREATE TABLE idempotency_keys (
  key text NOT NULL,                   -- '{user_id}:{endpoint}:{client_key}'
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint text NOT NULL,              -- 'POST /orders'
  request_hash text NOT NULL,          -- SHA256(body) para detectar replay distinto
  response_status int NOT NULL,
  response_body jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL DEFAULT (now() + interval '24 hours'),
  PRIMARY KEY (key)
);

CREATE INDEX idx_idempotency_expires ON idempotency_keys(expires_at) WHERE expires_at > now();
```

---

### 2.7 `outbox` — Eventos de dominio (patrón Outbox)
```sql
CREATE TABLE outbox (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  aggregate_type text NOT NULL,        -- 'Order', 'User', 'Product'
  aggregate_id uuid NOT NULL,
  event_type text NOT NULL,            -- 'order.created', 'user.verified'
  payload jsonb NOT NULL,              -- Evento completo
  metadata jsonb DEFAULT '{}',         -- correlation_id, causation_id
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz
);

-- Índice para publicador (polling)
CREATE INDEX idx_outbox_unpublished ON outbox(created_at) WHERE published_at IS NULL;
-- Índice para deduplicación consumidor
CREATE INDEX idx_outbox_aggregate ON outbox(aggregate_type, aggregate_id);
```

---

### 2.8 `audit_log` — Auditoría inmutable
```sql
CREATE TABLE audit_log (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  entity_type text NOT NULL,           -- 'orders', 'users'
  entity_id uuid NOT NULL,
  action text NOT NULL,                -- 'INSERT', 'UPDATE', 'DELETE'
  old_values jsonb,                    -- NULL en INSERT
  new_values jsonb,                    -- NULL en DELETE
  changed_by uuid REFERENCES users(id), -- NULL si system
  request_id uuid,                     -- Correlation con request HTTP
  ip_address inet,
  user_agent text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Particionado por mes (opcional, pg_partman)
-- CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id, created_at DESC);
-- CREATE INDEX idx_audit_request ON audit_log(request_id) WHERE request_id IS NOT NULL;
```

---

### 2.9 `system_config` — Configuración clave-valor
```sql
CREATE TABLE system_config (
  key text PRIMARY KEY,                -- 'app.maintenance_mode', 'feature.orders_v2'
  value jsonb NOT NULL,                -- { "enabled": true, "message": "..." }
  description text,
  is_public boolean NOT NULL DEFAULT false,  -- Expuesto a frontend via /config
  updated_by uuid REFERENCES users(id),
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

**Seed** (`db/seeds/production/system_config.sql`):
```sql
INSERT INTO system_config (key, value, description, is_public) VALUES
  ('app.name', '"FactorySW"', 'Nombre de la aplicación', true),
  ('app.version', '"1.0.0"', 'Versión actual', true),
  ('feature.new_checkout', 'false', 'Nuevo flujo checkout', false),
  ('rate_limit.default', '{"requests": 100, "window_seconds": 60}', 'Rate limit por defecto', false)
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
```

## 3. Vistas Útiles

### `v_user_permissions` — Permisos efectivos por usuario
```sql
CREATE VIEW v_user_permissions AS
SELECT 
  u.id AS user_id,
  u.email,
  p.code AS permission_code,
  p.resource,
  p.action
FROM users u
JOIN user_roles ur ON ur.user_id = u.id 
  AND (ur.expires_at IS NULL OR ur.expires_at > now())
JOIN role_permissions rp ON rp.role_id = ur.role_id
JOIN permissions p ON p.id = rp.permission_id
WHERE u.deleted_at IS NULL AND u.is_active = true;
```

### `v_active_users` — Usuarios activos con roles
```sql
CREATE VIEW v_active_users AS
SELECT 
  u.id, u.email, u.full_name, u.locale, u.timezone,
  array_agg(r.code) FILTER (WHERE r.code IS NOT NULL) AS roles
FROM users u
LEFT JOIN user_roles ur ON ur.user_id = u.id 
  AND (ur.expires_at IS NULL OR ur.expires_at > now())
LEFT JOIN roles r ON r.id = ur.role_id
WHERE u.deleted_at IS NULL AND u.is_active = true
GROUP BY u.id;
```

## 4. Funciones Auxiliares

### `fn_set_updated_at()` — Trigger genérico
```sql
CREATE OR REPLACE FUNCTION fn_set_updated_at()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$;
```

### `fn_has_permission(user_id, permission_code)` — Check RBAC
```sql
CREATE OR REPLACE FUNCTION fn_has_permission(p_user_id uuid, p_permission_code text)
RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM user_roles ur
    JOIN role_permissions rp ON rp.role_id = ur.role_id
    JOIN permissions p ON p.id = rp.permission_id
    WHERE ur.user_id = p_user_id
      AND p.code = p_permission_code
      AND (ur.expires_at IS NULL OR ur.expires_at > now())
  );
$$;
```

## 5. Migraciones Referencia

| Archivo | Descripción |
|---------|-------------|
| `V001__enable_extensions.sql` | Extensiones + enums base |
| `V002__create_users_table.sql` | users + triggers |
| `V003__create_rbac_tables.sql` | roles, permissions, user_roles, role_permissions |
| `V004__create_idempotency_table.sql` | idempotency_keys |
| `V005__create_outbox_table.sql` | outbox |
| `V006__create_audit_log_table.sql` | audit_log |
| `V007__create_system_config_table.sql` | system_config |
| `V008__create_core_views.sql` | v_user_permissions, v_active_users |
| `V009__create_core_functions.sql` | fn_set_updated_at, fn_has_permission |

## 6. Seeds por Entorno

| Entorno | Archivos |
|---------|----------|
| `development` | `roles.sql`, `permissions.sql`, `system_config.sql`, `users.sql` (faker) |
| `staging` | `roles.sql`, `permissions.sql`, `system_config.sql` |
| `production` | `roles.sql`, `permissions.sql`, `system_config.sql` |