---
id: backend-standards
domain: architecture
owner: backend
tags: [api, rest, errors, transactions, testing]
depends_on: [db-standards]
updated_at: 2026-12-05
---
# Convenciones de Backend

## 1. Diseño de API REST

### Endpoints
- **Recursos**: Sustantivos en plural (`/orders`, `/products`)
- **Acciones**: Verbos HTTP estándar (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`)
- **Identificadores**: UUID v4 en path (`/orders/{uuid}`)
- **Versiones**: Header `Accept: application/vnd.factory.v1+json` (no en URL)

### Códigos de Estado
| Código | Uso |
|--------|-----|
| 200 | OK (GET, PUT, PATCH exitoso) |
| 201 | Created (POST exitoso) |
| 204 | No Content (DELETE exitoso) |
| 400 | Bad Request (validación fallida) |
| 401 | Unauthorized (token inválido/ausente) |
| 403 | Forbidden (sin permisos) |
| 404 | Not Found |
| 409 | Conflict (violación de regla de negocio) |
| 422 | Unprocessable Entity (semántica inválida) |
| 500 | Internal Server Error |

### Formato de Respuesta
```json
// Éxito (2xx)
{
  "data": { ... },
  "meta": { "request_id": "uuid", "timestamp": "ISO8601" }
}

// Error (4xx/5xx)
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Descripción legible",
    "details": [{ "field": "email", "issue": "invalid_format" }],
    "request_id": "uuid"
  }
}
```

## 2. Manejo de Errores

### Jerarquía de Excepciones
```python
FactoryError (base)
├── ValidationError (400/422)
├── AuthenticationError (401)
├── AuthorizationError (403)
├── NotFoundError (404)
├── ConflictError (409)          # Regla de negocio violada
├── ExternalServiceError (502/503)
└── InternalError (500)
```

### Principios
- **Nunca** exponer stack traces al cliente
- **Siempre** incluir `request_id` para trazabilidad
- Loggear errores 5xx con contexto completo (usuario, request, stack)
- Mapear excepciones de dominio a códigos HTTP en capa de presentación

## 3. Transacciones y Consistencia

### Patrones
- **Transacciones de BD**: Una por request HTTP (unit of work)
- **Idempotencia**: `POST` con `Idempotency-Key` header para operaciones mutantes
- **Outbox Pattern**: Eventos de dominio → tabla `outbox` → publicador async
- **Saga**: Coreografiada (eventos) u orquestada (state machine) para flujos multi-servicio

### Reglas
- `SELECT ... FOR UPDATE` solo en transacciones explícitas
- No lógica de negocio en triggers de BD
- Migraciones: `BEGIN; ... COMMIT;` nunca `DDL` autocommit

## 4. Validación y Contratos

### Entrada
- Validar **temprano** (middleware/DTO) con esquemas tipados (Pydantic, Zod, Joi)
- Rechazar campos extra (`additionalProperties: false`)
- Sanitizar strings (trim, escape HTML si se renderiza)

### Salida
- Serializar **solo** campos definidos en contrato OpenAPI
- `null` vs campo ausente: consistencia documentada por contrato

## 5. Testing

### Pirámide
```
       ┌─────────┐
       │  E2E    │  ← Pocos, críticos (happy path + 1 error)
      ├─────────┤
      │ Integ.  │  ← Contrato API, BD real, mocks externos
     ├─────────┤
     │  Unit   │  ← Muchos, rápidos, lógica pura de dominio
    └─────────┘
```

### Reglas
- **Unit**: Sin BD, sin red, < 10ms/test
- **Integración**: Testcontainers / BD real, < 500ms/test
- **E2E**: Playwright/Cypress, < 30s/suite
- Cobertura mínima: 80% unit + 100% caminos críticos

## 6. Observabilidad

### Logs Estructurados (JSON)
```json
{
  "level": "info",
  "timestamp": "2026-12-05T10:30:00.123Z",
  "request_id": "uuid",
  "user_id": "uuid",
  "service": "orders-api",
  "event": "order.created",
  "payload": { "order_id": "uuid", "total": 99.99 }
}
```

### Métricas Clave (RED)
- **Rate**: requests/sec por endpoint
- **Errors**: tasa 5xx + 4xx de negocio
- **Duration**: p50, p95, p99 latency

## 7. Seguridad

- **Autenticación**: JWT (RS256) o mTLS entre servicios
- **Autorización**: RBAC + ABAC (políticas OPA/Cedar)
- **Rate Limiting**: Token bucket por usuario/IP
- **Headers**: `Content-Security-Policy`, `X-Frame-Options`, `Referrer-Policy`
- **Secrets**: Vault / AWS Secrets Manager / 1Password (nunca en código)