---
id: frontend-standards
domain: architecture
owner: frontend
tags: [ui, react, state, accessibility, testing, typescript]
depends_on: [backend-standards]
updated_at: 2026-12-05
---
# Convenciones de Frontend

## 1. Stack Tecnológico

| Capa | Tecnología | Versión |
|------|------------|---------|
| Framework | React | 18+ |
| Lenguaje | TypeScript | 5+ (strict mode) |
| Build | Vite | 5+ |
| Estilos | Tailwind CSS | 3+ |
| Estado | Zustand / TanStack Query | Latest |
| Formularios | React Hook Form + Zod | Latest |
| Tests | Vitest + React Testing Library + Playwright | Latest |
| Lint/Format | ESLint (Airbnb) + Prettier | Latest |

## 2. Estructura de Carpetas

```
src/frontend/
├── app/                    # Rutas y layout principal
│   ├── (auth)/            # Route groups
│   └── (dashboard)/
├── features/              # Módulos de negocio (domain-driven)
│   └── orders/
│       ├── components/    # Componentes específicos del feature
│       ├── hooks/         # Lógica reutilizable del feature
│       ├── api.ts         # Cliente tipado (generado de OpenAPI)
│       └── types.ts       # Tipos locales del feature
├── shared/                # Código transversal
│   ├── components/        # UI primitives (Button, Input, Modal...)
│   ├── hooks/             # useAuth, useToast, useDebounce...
│   ├── utils/             # Helpers puros
│   └── styles/            # Globals, theme, tailwind.css
├── widgets/               # Composiciones complejas (Dashboard, Sidebar)
└── main.tsx               # Entry point
```

## 3. Convenciones de Componentes

### Nomenclatura
- **Archivos**: `PascalCase.tsx` (`OrderCard.tsx`)
- **Componentes**: `PascalCase` (`OrderCard`)
- **Hooks**: `camelCase` con prefijo `use` (`useOrders`)
- **Tipos/Interfaces**: `PascalCase` (`Order`, `OrderStatus`)

### Patrones
```tsx
// Componente funcional con props tipadas
interface OrderCardProps {
  order: Order;
  onCancel?: (id: string) => void;
}

export function OrderCard({ order, onCancel }: OrderCardProps) {
  // ...
}

// Compuesto (Compound Components) para UI compleja
<Select>
  <Select.Trigger />
  <Select.Content>
    <Select.Item value="pending" />
  </Select.Content>
</Select>
```

### Principios
- **Single Responsibility**: Un componente = una responsabilidad visual
- **Composition over Inheritance**: `children`, `render props`, `slots`
- **Controlled vs Uncontrolled**: Preferir controlled para forms; documentar ambos
- **Accesibilidad nativa**: Semantic HTML, ARIA solo cuando HTML no alcanza

## 4. Gestión de Estado

### Capas
| Capa | Herramienta | Alcance |
|------|-------------|---------|
| Servidor | TanStack Query | Cache, sync, invalidation |
| Cliente global | Zustand | UI state (modals, sidebar, theme) |
| Formulario | React Hook Form | Validación, dirty state |
| URL | React Router | Navegación, filtros, paginación |

### Reglas
- **No** Redux / Context API para estado de servidor
- **Sí** `queryKey` factorizadas: `['orders', { status, page }]`
- Invalidar queries tras mutaciones: `queryClient.invalidateQueries({ queryKey: ['orders'] })`
- Optimistic updates para UX instantánea + rollback en error

## 5. Tipado y Contratos

### Generación de Tipos
```bash
# Desde OpenAPI (ejecutar en CI y local)
openapi-typescript http://localhost:8000/openapi.json -o src/shared/types/api.d.ts
```

### Uso
```ts
// Tipos de API (solo lectura)
import type { paths } from '@/shared/types/api';
type OrderListResponse = paths['/orders']['get']['responses']['200']['content']['application/json'];

// Tipos de UI (extienden API)
interface OrderRow extends OrderListResponse['data'][0] {
  isSelected?: boolean;
}
```

## 6. Accesibilidad (WCAG 2.1 AA)

### Checklist Obligatorio
- [ ] **Contraste**: 4.5:1 (texto), 3:1 (UI grande)
- [ ] **Foco visible**: `:focus-visible` en todos los interactivos
- [ ] **Etiquetas**: `<label htmlFor>` o `aria-label` en inputs
- [ ] **ARIA**: `role`, `aria-*` solo cuando HTML nativo no basta
- [ ] **Teclado**: Tab order lógico, `Escape` cierra modals, `Enter`/`Space` activa
- [ ] **Screen readers**: Textos alternativos, `sr-only` para iconos decorativos
- [ ] **Zoom**: Funcional al 200% sin scroll horizontal

### Testing
- `axe-core` en CI (`npm run test:a11y`)
- Pruebas manuales con NVDA/VoiceOver

## 7. Testing

### Estrategia
```
       ┌─────────────┐
       │   E2E       │  ← Playwright: flujos críticos (login, checkout)
      ├─────────────┤
      │  Component  │  ← RTL: comportamiento + render (no implementación)
     ├─────────────┤
     │    Unit     │  ← Vitest: hooks, utils, mappers (lógica pura)
    └─────────────┘
```

### Reglas
- **Component**: `render(<Component />)`, `fireEvent`, `screen.getByRole`
- **No** testear implementación (`toHaveBeenCalledWith`), **sí** comportamiento
- **Snapshots**: Solo para componentes puros sin lógica (evitar falsos positivos)
- **MSW**: Mock Service Worker para API en tests de componente/integración

## 8. Performance

### Métricas Core Web Vitals
- **LCP** < 2.5s (imagen principal, texto hero)
- **INP** < 200ms (interacciones)
- **CLS** < 0.1 (layout shifts)

### Técnicas
- Code splitting por ruta (`React.lazy` + `Suspense`)
- `React.memo` + `useMemo` / `useCallback` selectivamente
- Imágenes: `next/image` o `<picture>` con WebP/AVIF, `loading="lazy"`
- Fonts: `font-display: swap`, subset, preload crítico
- Bundle analyzer en CI (`npm run build:analyze`)

## 9. Internacionalización (i18n)

- `react-i18next` con namespaces por feature
- Claves: `feature.section.element` (`orders.list.empty`)
- ICU MessageFormat para plurales, géneros, fechas
- Extracción automática en CI (`i18next-scanner`)

## 10. Seguridad Frontend

- **CSP**: `script-src 'self'` + nonces/hashes (no `unsafe-inline`)
- **XSS**: Sanitizar HTML user-generated (`DOMPurify`)
- **CSRF**: SameSite cookies + `X-CSRF-Token` header
- **Secrets**: Nunca en bundle (Vite `import.meta.env` solo `VITE_*`)
- **Dependencies**: `npm audit` + `dependabot` en CI