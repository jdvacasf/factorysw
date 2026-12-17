---
id: auth-business-rules
domain: auth
owner: domain-expert
tags: [auth, jwt, rbac, abac, sessions, security]
depends_on: [core-business-rules]
updated_at: 2026-12-05
---
# Reglas de Negocio: Auth

Autenticación, autorización, sesiones y seguridad.

## BR-AUTH-001: Autenticación JWT (RS256)
**Invariante**: 
- Access Token: JWT firmado **RS256** (clave privada), expiración **15 min**
- Refresh Token: Opaco (random 32 bytes), hash en BD, expiración **30 días**
- Rotación: Refresh token **single-use** → nuevo refresh + access al renovar
- Revocación: `jti` en access token → lista negra en Redis (TTL = expiración token)

**Claims obligatorios (access)**:
```json
{
  "sub": "user_id",
  "email": "user@example.com",
  "roles": ["operator"],
  "permissions": ["orders:read", "orders:write"],
  "iat": 1700000000,
  "exp": 1700000900,
  "jti": "uuid-v4",
  "iss": "factory-auth",
  "aud": "factory-api"
}
```

## BR-AUTH-002: Registro y Verificación
**Invariante**:
- Registro: `email` + `password` (Argon2id, params: `m=65536, t=3, p=4`)
- Email único (`citext`), verificación obligatoria antes de login
- Token verificación: JWT `email_verification` (1h, RS256) → link `/verify?token=...`
- Reenvío: Rate limit 3/hora por email

## BR-AUTH-003: Login y MFA
**Invariante**:
- Login: `email` + `password` → `access_token` + `refresh_token` (HttpOnly Secure cookie + body)
- **MFA (TOTP)**: Opcional por usuario, obligatorio para roles `admin`/`manager`
- Backup codes: 10 códigos de 8 chars (base32), single-use
- Intentos fallidos: 5 → lockout 15 min (por IP + email)

## BR-AUTH-004: Recuperación de Contraseña
**Invariante**:
- Solicitud: `POST /auth/forgot-password` → email con token `password_reset` (30 min, RS256)
- Token single-use, invalida sesiones existentes del usuario
- Nueva contraseña: Validador `zxcvbn` score ≥ 3 + no en haveibeenpwned (k-anonymity)

## BR-AUTH-005: RBAC + ABAC (OPA/Cedar)
**Invariante**:
- **RBAC**: `user → roles → permissions` (core data-contracts)
- **ABAC**: Políticas OPA/Cedar para decisiones contextuales
  - Ej: `allow { user.role == "manager" && resource.owner == user.id }`
- Evaluación: `POST /auth/authorize` con `{ subject, resource, action, context }`
- Cache: Decisiones ABAC cacheadas 5 min (clave: hash de input)

## BR-AUTH-006: Gestión de Sesiones
**Invariante**:
- Sesión = refresh token válido + device fingerprint
- Listado: `GET /auth/sessions` → `{ device, ip, location, last_active, current }`
- Revocación: `DELETE /auth/sessions/{id}` o `DELETE /auth/sessions` (todas menos actual)
- Limpieza: Job diario borra refresh tokens expirados > 7 días

## BR-AUTH-007: API Keys (Service-to-Service)
**Invariante**:
- `api_keys` table: `prefix` (visible) + `key_hash` (Argon2id) + `scopes` (permissions[])
- Header: `Authorization: Bearer fsw_<prefix>.<secret>`
- Expiración configurable (default: 1 año), rotación manual
- Rate limit propio por key (configurable)

## BR-AUTH-008: OAuth2 / OIDC (Federación)
**Invariante** (futuro):
- Proveedores: Google, GitHub, Microsoft, SAML
- Account linking: Por email verificado (conflict → merge manual)
- Scopes: `openid profile email` + custom `factory:roles`

## BR-AUTH-009: Seguridad de Contraseñas
**Invariante**:
- Historial: Últimas 12 contraseñas (hash) → no reutilizables
- Expiración: **No** expiración forzada (NIST 800-63B)
- Brecha: Si email en haveibeenpwned → force reset en próximo login
- Complejidad: Mín 12 chars, score zxcvbn ≥ 3

## BR-AUTH-010: Auditoría de Seguridad
**Invariante** (eventos en `audit_log` + `security_events`):
| Evento | Severidad | Campos extra |
|--------|-----------|--------------|
| `login.success` | info | device, ip, location |
| `login.failed` | warning | reason, ip |
| `mfa.enabled` | info | method (totp/sms) |
| `password.changed` | info | via (reset/self) |
| `session.revoked` | info | session_id, reason |
| `api_key.created` | warning | key_prefix, scopes |
| `permission.escalation` | critical | from_role, to_role |

## BR-AUTH-011: Rate Limiting Auth
**Invariante** (stricter que core):
| Endpoint | Límite | Ventana |
|----------|--------|---------|
| `POST /auth/login` | 5 | 15 min / IP |
| `POST /auth/register` | 3 | 1 hora / IP |
| `POST /auth/forgot-password` | 2 | 1 hora / email |
| `POST /auth/refresh` | 30 | 1 min / user |
| `POST /auth/verify-email` | 10 | 1 hora / token |

## BR-AUTH-012: Device Trust
**Invariante** (opcional, future):
- Fingerprint: `user-agent` + `accept-language` + `screen` + `timezone` + canvas hash
- Dispositivo "trusted" tras 2FA exitoso → skip MFA 30 días
- Alertas: Login desde dispositivo nuevo → email + push notification