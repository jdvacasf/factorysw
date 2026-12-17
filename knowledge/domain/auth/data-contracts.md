---
id: auth-data-contracts
domain: auth
owner: db-agent
tags: [ddl, schema, contracts, auth, jwt, sessions]
depends_on: [auth-business-rules, core-data-contracts, db-standards]
updated_at: 2026-12-05
---
# Contratos de Datos: Auth

Esquemas, migraciones y seeds del módulo de autenticación.

## 1. Tablas Auth

### 1.1 `user_credentials` — Credenciales (separado de `users` por seguridad)
```sql
CREATE TABLE user_credentials (
  user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  
  -- Password (Argon2id)
  password_hash text NOT NULL,           -- $argon2id$v=19$m=65536,t=3,p=4$...
  password_updated_at timestamptz NOT NULL DEFAULT now(),
  password_history jsonb NOT NULL DEFAULT '[]',  -- [{hash, changed_at}] últimos 12
  
  -- MFA TOTP
  totp_secret text,                      -- base32, cifrado (AES-GCM)
  totp_enabled boolean NOT NULL DEFAULT false,
  totp_verified_at timestamptz,
  backup_codes jsonb DEFAULT '[]',       -- [{code_hash, used_at}] 10 códigos
  
  -- Seguridad
  failed_login_attempts integer NOT NULL DEFAULT 0,
  locked_until timestamptz,
  last_login_at timestamptz,
  last_login_ip inet,
  last_login_device jsonb,               -- {ua, fp, trusted}
  
  -- Auditoría
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_user_credentials_updated_at
  BEFORE UPDATE ON user_credentials
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
```

**Índices**:
```sql
CREATE INDEX idx_user_credentials_locked ON user_credentials(locked_until) WHERE locked_until > now();
```

---

### 1.2 `email_verification_tokens` — Tokens verificación email
```sql
CREATE TABLE email_verification_tokens (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  email citext NOT NULL,                 -- Email al que se envió (puede ser nuevo)
  token_hash text NOT NULL,              -- SHA256(token)
  purpose text NOT NULL DEFAULT 'verify', -- 'verify', 'change_email'
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_email_verif_user ON email_verification_tokens(user_id, purpose) WHERE used_at IS NULL;
CREATE INDEX idx_email_verif_expires ON email_verification_tokens(expires_at) WHERE used_at IS NULL;
```

---

### 1.3 `password_reset_tokens` — Tokens recuperación contraseña
```sql
CREATE TABLE password_reset_tokens (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash text NOT NULL,              -- SHA256(token)
  expires_at timestamptz NOT NULL,       -- 30 min
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_pwd_reset_user ON password_reset_tokens(user_id) WHERE used_at IS NULL;
CREATE INDEX idx_pwd_reset_expires ON password_reset_tokens(expires_at) WHERE used_at IS NULL;
```

---

### 1.4 `refresh_tokens` — Refresh tokens (rotación single-use)
```sql
CREATE TABLE refresh_tokens (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash text NOT NULL UNIQUE,       -- SHA256(refresh_token)
  parent_token_hash text,                -- SHA256 del token anterior (cadena rotación)
  device_fingerprint text,               -- Hash UA+screen+tz+canvas
  device_name text,                      -- "Chrome on Windows"
  ip_address inet,
  location jsonb,                        -- {country, city, lat, lon}
  scopes text[] NOT NULL DEFAULT '{}',   -- permissions[] en momento de emisión
  expires_at timestamptz NOT NULL,       -- 30 días
  revoked_at timestamptz,
  revoked_reason text,                   -- 'user_revoked', 'password_change', 'security', 'expired'
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz
);

CREATE INDEX idx_refresh_user_active ON refresh_tokens(user_id, revoked_at) WHERE revoked_at IS NULL AND expires_at > now();
CREATE INDEX idx_refresh_expires ON refresh_tokens(expires_at) WHERE revoked_at IS NULL;
CREATE INDEX idx_refresh_token_hash ON refresh_tokens(token_hash);
```

---

### 1.5 `access_token_blacklist` — Lista negra JWT (revocación inmediata)
```sql
CREATE TABLE access_token_blacklist (
  jti uuid PRIMARY KEY,                  -- JWT ID del token revocado
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at timestamptz NOT NULL,       -- exp del JWT original
  reason text NOT NULL,                  -- 'logout', 'password_change', 'revoked', 'security'
  created_at timestamptz NOT NULL DEFAULT now()
);

-- TTL automático vía pg_cron o job: DELETE WHERE expires_at < now()
CREATE INDEX idx_blacklist_expires ON access_token_blacklist(expires_at);
```

---

### 1.6 `api_keys` — Claves API (service-to-service)
```sql
CREATE TABLE api_keys (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,  -- Usuario creador
  name text NOT NULL,                    -- "CI/CD Deploy", "External Integration"
  prefix text NOT NULL UNIQUE,           -- "fsw_abc123" (visible en logs)
  key_hash text NOT NULL,                -- Argon2id(secret)
  scopes text[] NOT NULL DEFAULT '{}',   -- ['orders:read', 'inventory:write']
  rate_limit_requests integer,           -- Override por key (null = default)
  rate_limit_window_seconds integer,
  expires_at timestamptz,                -- NULL = sin expiración
  last_used_at timestamptz,
  revoked_at timestamptz,
  revoked_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_api_keys_updated_at
  BEFORE UPDATE ON api_keys
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_api_keys_owner ON api_keys(owner_id) WHERE revoked_at IS NULL;
CREATE INDEX idx_api_keys_prefix ON api_keys(prefix);
```

---

### 1.7 `oauth_connections` — Cuentas federadas (OAuth2/OIDC/SAML)
```sql
CREATE TABLE oauth_connections (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  provider text NOT NULL,                -- 'google', 'github', 'microsoft', 'saml'
  provider_user_id text NOT NULL,        -- sub del proveedor
  email citext,                          -- Email del proveedor (puede diferir)
  access_token_encrypted text,           -- Cifrado AES-GCM
  refresh_token_encrypted text,          -- Cifrado AES-GCM
  token_expires_at timestamptz,
  scopes text[] DEFAULT '{}',
  raw_profile jsonb,                     -- Perfil completo del proveedor
  linked_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz,
  UNIQUE (provider, provider_user_id)
);

CREATE INDEX idx_oauth_user ON oauth_connections(user_id);
```

---

### 1.8 `security_events` — Eventos de seguridad (inmutable, append-only)
```sql
CREATE TABLE security_events (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_type text NOT NULL,              -- 'login.success', 'login.failed', 'mfa.enabled', ...
  severity text NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
  user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  ip_address inet,
  user_agent text,
  device_fingerprint text,
  location jsonb,
  metadata jsonb NOT NULL DEFAULT '{}',  -- Detalles específicos del evento
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Particionado mensual recomendado
CREATE INDEX idx_security_user_time ON security_events(user_id, created_at DESC);
CREATE INDEX idx_security_type_time ON security_events(event_type, created_at DESC);
CREATE INDEX idx_security_ip_time ON security_events(ip_address, created_at DESC);
```

## 2. Vistas

### `v_active_sessions` — Sesiones activas por usuario
```sql
CREATE VIEW v_active_sessions AS
SELECT 
  rt.id,
  rt.user_id,
  rt.device_name,
  rt.ip_address,
  rt.location,
  rt.scopes,
  rt.created_at AS issued_at,
  rt.last_used_at,
  rt.expires_at,
  (rt.id = (SELECT id FROM refresh_tokens WHERE user_id = rt.user_id AND revoked_at IS NULL ORDER BY last_used_at DESC LIMIT 1)) AS is_current
FROM refresh_tokens rt
WHERE rt.revoked_at IS NULL AND rt.expires_at > now();
```

### `v_user_security_summary` — Resumen seguridad por usuario
```sql
CREATE VIEW v_user_security_summary AS
SELECT 
  u.id AS user_id,
  u.email,
  uc.totp_enabled,
  uc.failed_login_attempts,
  uc.locked_until,
  uc.last_login_at,
  (SELECT count(*) FROM refresh_tokens rt WHERE rt.user_id = u.id AND rt.revoked_at IS NULL AND rt.expires_at > now()) AS active_sessions,
  (SELECT count(*) FROM api_keys ak WHERE ak.owner_id = u.id AND ak.revoked_at IS NULL AND (ak.expires_at IS NULL OR ak.expires_at > now())) AS active_api_keys,
  (SELECT count(*) FROM oauth_connections oc WHERE oc.user_id = u.id) AS linked_accounts
FROM users u
LEFT JOIN user_credentials uc ON uc.user_id = u.id
WHERE u.deleted_at IS NULL;
```

## 3. Funciones

### `fn_verify_password(password, hash)` — Wrapper Argon2id
```sql
CREATE OR REPLACE FUNCTION fn_verify_password(p_password text, p_hash text)
RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN
  -- Usar extensión pg_argon2 o llamar a función en aplicación
  RETURN verify_argon2id(p_password, p_hash);
END;
$$;
```

### `fn_hash_token(token)` — SHA256 hex
```sql
CREATE OR REPLACE FUNCTION fn_hash_token(p_token text)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(digest(p_token, 'sha256'), 'hex');
$$;
```

### `fn_generate_backup_codes()` — 10 códigos base32
```sql
CREATE OR REPLACE FUNCTION fn_generate_backup_codes()
RETURNS jsonb LANGUAGE sql VOLATILE AS $$
  SELECT jsonb_agg(code) FROM (
    SELECT encode(gen_random_bytes(5), 'base32') AS code
    FROM generate_series(1, 10)
  ) s;
$$;
```

### `fn_revoke_user_sessions(user_id, except_token_id, reason)` — Revocación masiva
```sql
CREATE OR REPLACE FUNCTION fn_revoke_user_sessions(
  p_user_id uuid, 
  p_except_token_id uuid DEFAULT NULL, 
  p_reason text DEFAULT 'security'
)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  v_count integer;
BEGIN
  UPDATE refresh_tokens
  SET revoked_at = now(), revoked_reason = p_reason
  WHERE user_id = p_user_id
    AND revoked_at IS NULL
    AND (p_except_token_id IS NULL OR id != p_except_token_id);
  
  GET DIAGNOSTICS v_count = ROW_COUNT;
  RETURN v_count;
END;
$$;
```

### `fn_clean_expired_auth_data()` — Job mantenimiento (pg_cron diario)
```sql
CREATE OR REPLACE FUNCTION fn_clean_expired_auth_data()
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  -- Refresh tokens expirados + revocados > 7 días
  DELETE FROM refresh_tokens 
  WHERE (expires_at < now() OR revoked_at < now() - interval '7 days');
  
  -- Access token blacklist expirados
  DELETE FROM access_token_blacklist WHERE expires_at < now();
  
  -- Tokens verificación/reset expirados sin usar
  DELETE FROM email_verification_tokens WHERE expires_at < now() AND used_at IS NULL;
  DELETE FROM password_reset_tokens WHERE expires_at < now() AND used_at IS NULL;
END;
$$;
```

## 4. Migraciones Referencia

| Archivo | Descripción |
|---------|-------------|
| `V010__create_user_credentials.sql` | user_credentials |
| `V011__create_email_verification_tokens.sql` | email_verification_tokens |
| `V012__create_password_reset_tokens.sql` | password_reset_tokens |
| `V013__create_refresh_tokens.sql` | refresh_tokens |
| `V014__create_access_token_blacklist.sql` | access_token_blacklist |
| `V015__create_api_keys.sql` | api_keys |
| `V016__create_oauth_connections.sql` | oauth_connections |
| `V017__create_security_events.sql` | security_events |
| `V018__create_auth_views.sql` | v_active_sessions, v_user_security_summary |
| `V019__create_auth_functions.sql` | fn_verify_password, fn_hash_token, fn_generate_backup_codes, fn_revoke_user_sessions, fn_clean_expired_auth_data |

## 5. Seeds

| Entorno | Archivos |
|---------|----------|
| `development` | `api_keys.sql` (clave dev), `oauth_connections.sql` (mock) |
| `staging` | `api_keys.sql` (claves test) |
| `production` | *(ninguno - claves creadas via UI/API)* |

## 6. Contratos API (OpenAPI fragments)

### `POST /auth/login`
```yaml
requestBody:
  content:
    application/json:
      schema:
        type: object
        required: [email, password]
        properties:
          email: { type: string, format: email }
          password: { type: string, format: password, minLength: 12 }
          totp_code: { type: string, pattern: '^[0-9]{6}$' }
          remember_me: { type: boolean, default: false }
responses:
  '200':
    description: Login exitoso
    content:
      application/json:
        schema:
          type: object
          properties:
            access_token: { type: string }
            refresh_token: { type: string }  # Solo si no HttpOnly cookie
            expires_in: { type: integer }    # 900 (15 min)
            token_type: { type: string, enum: [Bearer] }
            user: { $ref: '#/components/schemas/User' }
  '401':
    $ref: '#/components/responses/Unauthorized'
  '423':
    description: Cuenta bloqueada (locked_until)
```

### `POST /auth/refresh`
```yaml
requestBody:
  content:
    application/json:
      schema:
        type: object
        required: [refresh_token]
        properties:
          refresh_token: { type: string }
responses:
  '200':
    description: Tokens rotados
    content:
      application/json:
        schema:
          type: object
          properties:
            access_token: { type: string }
            refresh_token: { type: string }  # Nuevo (rotación)
            expires_in: { type: integer }
  '401':
    description: Refresh token inválido/expirado/revocado
```

### `GET /auth/sessions`
```yaml
responses:
  '200':
    content:
      application/json:
        schema:
          type: array
          items:
            $ref: '#/components/schemas/Session'
components:
  schemas:
    Session:
      type: object
      properties:
        id: { type: string, format: uuid }
        device_name: { type: string }
        ip_address: { type: string }
        location: { type: object }
        issued_at: { type: string, format: date-time }
        last_used_at: { type: string, format: date-time }
        expires_at: { type: string, format: date-time }
        is_current: { type: boolean }
```

### `POST /auth/authorize` (ABAC)
```yaml
requestBody:
  content:
    application/json:
      schema:
        type: object
        required: [subject, resource, action]
        properties:
          subject: { type: object }      # { id, roles, permissions, attributes }
          resource: { type: object }     # { type, id, owner, attributes }
          action: { type: string }       # 'read', 'write', 'delete'
          context: { type: object }      # { ip, time, device_trust, ... }
responses:
  '200':
    content:
      application/json:
        schema:
          type: object
          properties:
            allow: { type: boolean }
            reason: { type: string }
            obligations: { type: array, items: { type: string } }  # ['log', 'mfa']
```