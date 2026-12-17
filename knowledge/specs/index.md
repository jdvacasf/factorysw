# Especificaciones de Features

Documentación técnica y especificaciones antes de codificar. Cada spec incluye:

- `spec.md`: definición del problema y criterios de aceptación
- `design.md`: decisiones de arquitectura
- `okf-contracts/`: contratos OpenAPI y DDL por feature

## Workflow OKF para features

```
[Análisis] → [Spec + QA adversario] → [Design] → [Contratos congelados] → [Implementación]
         ↑                                              ↓
    [okf-retriever: carga reglas de negocio]    ← [QA en modo audit]
```
