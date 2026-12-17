# Repositorio Open Knowledge Format (OKF)

Este árbol centraliza todo el conocimiento técnico, reglas de negocio y contratos vigentes. Cada nodo usa frontmatter YAML para metadatos navegables (`id`, `domain`, `tags`, `depends_on`).

## Navegación por dominios

| Ruta | Contenido |
|------|-----------|
| [`architecture/`](./architecture/index.md) | Estándares transversales (API, UI, DB, seguridad) |
| [`domain/`](./domain/index.md) | Reglas de negocio y contratos por módulo |
| [`specs/`](./specs/index.md) | Especificaciones de features en desarrollo |

## Formato de nodo OKF

```yaml
---
id: <identificador-único>
domain: <dominio>  # architecture, domain, specs
tags: [<tag1>, <tag2>]
depends_on: [<id-dependencia-1>, ...]  # opcional
updated_at: YYYY-MM-DD
---
# Título del nodo

## Contenido...
```
