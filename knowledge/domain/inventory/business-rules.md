---
id: inventory-business-rules
domain: inventory
owner: domain-expert
tags: [inventory, stock, products, warehouses, reservations]
depends_on: [core-business-rules]
updated_at: 2026-12-05
---
# Reglas de Negocio: Inventory

Gestión de productos, stock, almacenes y reservas.

## BR-INV-001: Catálogo de Productos
**Invariante**:
- `products`: Entidad maestra (SKU único, `citext`)
- `product_variants`: Variantes vendibles (SKU = `{product_sku}-{attrs_hash}`)
- Atributos: JSONB schema validado (`color`, `size`, `material`...)
- Estado: `draft` → `active` → `discontinued` (no borrado)

**SKU Generation**:
```
Product:     "TSHIRT-BASIC" (usuario)
Variant:     "TSHIRT-BASIC-RED-M" (auto: {product_sku}-{attr_hash})
```

## BR-INV-002: Almacenes y Ubicaciones
**Invariante**:
- `warehouses`: Almacenes físicos/lógicos (código único, `citext`)
- `locations`: Ubicaciones jerárquicas (`zone/aisle/rack/shelf/bin`)
  - Path materializado: `location_path ltree` (extensión `ltree`)
  - Tipo: `receiving`, `storage`, `picking`, `packing`, `shipping`, `quarantine`
- Capacidad: `max_volume_l`, `max_weight_kg`, `max_units` (opcional)

## BR-INV-003: Stock (Quantidades)
**Invariante**: Stock = suma de `stock_movements` (event sourcing) o tabla `stock_levels` (denormalizada).
- **Modelo elegido**: `stock_levels` (performance) + `stock_movements` (auditoría)
- `stock_levels`: UNIQUE `(variant_id, warehouse_id, location_id, lot_id?, owner_id?)`
- Cantidad: `quantity_on_hand` (disponible), `quantity_reserved`, `quantity_available = on_hand - reserved`
- **Nunca** cantidad negativa en `on_hand` (constraint `CHECK (quantity_on_hand >= 0)`)

## BR-INV-004: Movimientos de Stock
**Invariante**: Todo cambio de stock = `stock_movement` inmutable.
```sql
type stock_movement_type = 
  | 'receipt'           -- Entrada proveedor/transferencia
  | 'shipment'          -- Salida orden/transferencia
  | 'adjustment'        -- Conteo/inventario (pos/neg)
  | 'reservation'       -- Reserva (qty_reserved +)
  | 'reservation_release' -- Libera reserva (qty_reserved -)
  | 'transfer_out'      -- Salida transferencia
  | 'transfer_in'       -- Entrada transferencia
  | 'write_off'         -- Baja (caducado, dañado)
  | 'production_out'    -- Consumo producción
  | 'production_in';    -- Resultado producción
```
- Campos obligatorios: `variant_id`, `warehouse_id`, `location_id`, `quantity`, `unit_cost`, `reference_type`, `reference_id`
- `unit_cost`: Costo unitario al momento (para valoración FIFO/LIFO/promedio)

## BR-INV-005: Reservas (Allocations)
**Invariante**: Reserva = compromiso de stock para orden/transferencia.
- `stock_reservations`: `variant_id`, `warehouse_id`, `location_id`, `quantity`, `status`
- Estados: `pending` → `confirmed` → `fulfilled` | `released` | `expired`
- TTL: `expires_at` (default 24h para `pending`, configurable por canal)
- **Regla**: `quantity_reserved` en `stock_levels` = SUM(reservas `confirmed` + `pending`)
- Liberación automática: Job cada 5 min libera `expired` → `released`

## BR-INV-006: Transferencias entre Almacenes
**Invariante**: 
- `stock_transfers`: `from_warehouse`, `to_warehouse`, `status`, `expected_at`
- `stock_transfer_lines`: `variant_id`, `quantity`, `quantity_received`
- Flujo: `draft` → `pending` → `in_transit` → `receiving` → `completed` | `cancelled`
- **Recepción**: Crea `stock_movement` `transfer_in` + actualiza `stock_levels`
- **Cancelación**: Libera reservas origen, revierte `in_transit`

## BR-INV-007: Lotes y Fechas (Trazabilidad)
**Invariante** (opcional por variante `track_lots = true`):
- `lots`: `variant_id`, `lot_number`, `manufactured_at`, `expires_at`, `supplier_lot`
- `stock_levels` incluye `lot_id` (UNIQUE compuesto)
- FEFO (First Expired First Out) en picking automático
- Alerta: Lotes `expires_at < now() + 30 días` → reporte diario

## BR-INV-008: Valoración de Inventario
**Invariante**: Método configurable por empresa/variante (`valuation_method`):
- `FIFO`: First In First Out (cola por `stock_movements` receipt)
- `LIFO`: Last In First Out
- `WEIGHTED_AVERAGE`: Promedio ponderado móvil
- **Cálculo**: Job nocturno actualiza `variant.valuation_cost` + `stock_levels.valuation_cost`
- Revalorización: `stock_adjustments` tipo `revaluation` con `new_unit_cost`

## BR-INV-009: Reglas de Reposición (Reorder)
**Invariante**:
- `reorder_rules`: `variant_id`, `warehouse_id`, `min_qty`, `max_qty`, `reorder_qty`, `lead_time_days`
- Trigger: `quantity_available <= min_qty` → crear `purchase_order` borrador (o alerta)
- Considera: `quantity_on_order` (POs abiertas), `quantity_in_transit` (transfers entrantes)

## BR-INV-010: Kits / Bundles / BOM
**Invariante**:
- `product_boms`: `parent_variant_id`, `child_variant_id`, `quantity`, `unit`
- Despiece (kitting): Consume hijos → produce padre (movimientos `production_out`/`in`)
- Ensamblaje (assembly): Igual pero reversible (`disassembly`)
- Stock disponible kit = MIN(stock_hijo / qty_bom) por hijo

## BR-INV-011: Conteo Cíclico / Inventario Físico
**Invariante**:
- `cycle_counts`: `warehouse_id`, `status`, `assigned_to`, `started_at`, `completed_at`
- `cycle_count_lines`: `variant_id`, `location_id`, `lot_id`, `system_qty`, `counted_qty`, `variance`
- Ajuste: Si `variance != 0` → `stock_movement` tipo `adjustment` con `reference_type = 'cycle_count'`
- Tolerancia: `abs(variance) <= tolerance_pct * system_qty` → auto-aprobar; else → revisión

## BR-INV-012: Productos Controlados / Regulados
**Invariante** (flags en `product_variants`):
- `requires_batch_tracking`: Boolean (fármacos, alimentos)
- `hazmat_class`: Enum (ADR/IMO) → documentación envío obligatoria
- `controlled_substance`: Boolean → registro movimientos en `controlled_substance_log`
- `temperature_controlled`: `min_temp_c`, `max_temp_c` → validación en receipt/shipment

## BR-INV-013: Métricas Clave (KPIs)
| Métrica | Fórmula | Frecuencia |
|---------|---------|------------|
| Stock Turnover | COGS / Avg Inventory Value | Mensual |
| Fill Rate | Lines Shipped Complete / Lines Ordered | Diario |
| Stockout Rate | SKUs con stock=0 / Total SKUs activos | Diario |
| Inventory Accuracy | 1 - (|System - Physical| / Physical) | Por conteo |
| Carrying Cost % | Inventory Value * Rate / Revenue | Mensual |
| Days of Supply | Avg Daily Usage / Current Stock | Diario |