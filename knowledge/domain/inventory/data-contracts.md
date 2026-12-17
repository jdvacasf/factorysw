---
id: inventory-data-contracts
domain: inventory
owner: db-agent
tags: [ddl, schema, contracts, inventory, stock, products]
depends_on: [inventory-business-rules, core-data-contracts, db-standards]
updated_at: 2026-12-05
---
# Contratos de Datos: Inventory

Esquemas, migraciones y seeds del módulo de inventario.

## 1. Extensiones y Tipos

### Migración: `V020__enable_inventory_extensions.sql`
```sql
CREATE EXTENSION IF NOT EXISTS "ltree";      -- Jerarquía ubicaciones
CREATE EXTENSION IF NOT EXISTS "btree_gin";  -- Índices GIN en arrays/jsonb
```

### Enums
```sql
CREATE TYPE product_status_type AS ENUM ('draft', 'active', 'discontinued');
CREATE TYPE variant_status_type AS ENUM ('draft', 'active', 'discontinued');
CREATE TYPE warehouse_type AS ENUM ('physical', 'virtual', 'consignment', 'transit');
CREATE TYPE location_type AS ENUM ('receiving', 'storage', 'picking', 'packing', 'shipping', 'quarantine');
CREATE TYPE stock_movement_type AS ENUM (
  'receipt', 'shipment', 'adjustment', 'reservation', 'reservation_release',
  'transfer_out', 'transfer_in', 'write_off', 'production_out', 'production_in', 'revaluation'
);
CREATE TYPE reservation_status_type AS ENUM ('pending', 'confirmed', 'fulfilled', 'released', 'expired');
CREATE TYPE transfer_status_type AS ENUM ('draft', 'pending', 'in_transit', 'receiving', 'completed', 'cancelled');
CREATE TYPE valuation_method_type AS ENUM ('FIFO', 'LIFO', 'WEIGHTED_AVERAGE');
CREATE TYPE cycle_count_status_type AS ENUM ('planned', 'in_progress', 'completed', 'cancelled');
CREATE TYPE hazmat_class_type AS ENUM ('none', '1.1', '1.2', '1.3', '2.1', '2.2', '2.3', '3', '4.1', '4.2', '4.3', '5.1', '5.2', '6.1', '6.2', '7', '8', '9');
```

## 2. Tablas — Catálogo

### 2.1 `products` — Productos maestros
```sql
CREATE TABLE products (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  sku citext NOT NULL UNIQUE,            -- "TSHIRT-BASIC"
  name text NOT NULL,
  description text,
  category_id uuid REFERENCES product_categories(id) ON DELETE SET NULL,
  brand_id uuid REFERENCES brands(id) ON DELETE SET NULL,
  status product_status_type NOT NULL DEFAULT 'draft',
  track_lots boolean NOT NULL DEFAULT false,
  track_serial_numbers boolean NOT NULL DEFAULT false,
  valuation_method valuation_method_type NOT NULL DEFAULT 'WEIGHTED_AVERAGE',
  weight_kg numeric(10,3),
  volume_l numeric(10,3),
  dimensions_cm jsonb,                   -- {length, width, height}
  hs_code text,                          -- Código arancelario
  country_of_origin text,                -- ISO 3166-1 alpha-2
  tags text[] DEFAULT '{}',
  attributes jsonb NOT NULL DEFAULT '{}', -- Schema validado en app
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);

CREATE TRIGGER trg_products_updated_at
  BEFORE UPDATE ON products
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_products_category ON products(category_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_brand ON products(brand_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_status ON products(status) WHERE deleted_at IS NULL;
CREATE INDEX idx_products_tags ON products USING GIN (tags) WHERE deleted_at IS NULL;
```

---

### 2.2 `product_variants` — Variantes vendibles (SKU nivel stock)
```sql
CREATE TABLE product_variants (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
  sku citext NOT NULL UNIQUE,            -- "TSHIRT-BASIC-RED-M" (generado)
  barcode text UNIQUE,                   -- EAN/UPC/GTIN
  name text,                             -- "Rojo / M" (opcional, derivable)
  status variant_status_type NOT NULL DEFAULT 'draft',
  
  -- Atributos de variante (color, size, etc.)
  attributes jsonb NOT NULL DEFAULT '{}', -- {"color": "RED", "size": "M"}
  
  -- Precios
  cost_price numeric(19,4),              -- Costo estándar (compra/producción)
  sale_price numeric(19,4),              -- Precio venta base (sin impuestos)
  currency currency_type NOT NULL DEFAULT 'EUR',
  
  -- Stock config
  track_lots boolean NOT NULL DEFAULT false,
  track_serial_numbers boolean NOT NULL DEFAULT false,
  min_order_qty integer NOT NULL DEFAULT 1,
  max_order_qty integer,
  
  -- Dimensiones/peso (override producto)
  weight_kg numeric(10,3),
  volume_l numeric(10,3),
  dimensions_cm jsonb,
  
  -- Regulados
  requires_batch_tracking boolean NOT NULL DEFAULT false,
  hazmat_class hazmat_class_type NOT NULL DEFAULT 'none',
  controlled_substance boolean NOT NULL DEFAULT false,
  temperature_controlled boolean NOT NULL DEFAULT false,
  min_temp_c numeric(5,2),
  max_temp_c numeric(5,2),
  
  -- Valoración
  valuation_method valuation_method_type, -- NULL = hereda de producto
  valuation_cost numeric(19,4),          -- Costo actual valoración (job nocturno)
  valuation_updated_at timestamptz,
  
  -- Metadata
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);

CREATE TRIGGER trg_product_variants_updated_at
  BEFORE UPDATE ON product_variants
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_variants_product ON product_variants(product_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_variants_status ON product_variants(status) WHERE deleted_at IS NULL;
CREATE INDEX idx_variants_barcode ON product_variants(barcode) WHERE barcode IS NOT NULL;
CREATE INDEX idx_variants_attributes ON product_variants USING GIN (attributes) WHERE deleted_at IS NULL;
```

---

### 2.3 `product_categories` — Categorías (jerárquicas)
```sql
CREATE TABLE product_categories (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  parent_id uuid REFERENCES product_categories(id) ON DELETE SET NULL,
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  description text,
  path ltree,                            -- Materializado: 'root.electronics.phones'
  level integer NOT NULL DEFAULT 0,
  sort_order integer NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_categories_parent ON product_categories(parent_id);
CREATE INDEX idx_categories_path ON product_categories USING GIST (path);
```

---

### 2.4 `brands` — Marcas
```sql
CREATE TABLE brands (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  description text,
  logo_url text,
  website_url text,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

---

## 3. Tablas — Almacenes y Ubicaciones

### 3.1 `warehouses` — Almacenes
```sql
CREATE TABLE warehouses (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  code citext NOT NULL UNIQUE,           -- "WH-MAD-01"
  name text NOT NULL,
  type warehouse_type NOT NULL DEFAULT 'physical',
  address_id uuid REFERENCES addresses(id) ON DELETE SET NULL,
  contact_email citext,
  contact_phone text,
  timezone text NOT NULL DEFAULT 'UTC',  -- IANA tz
  is_active boolean NOT NULL DEFAULT true,
  allows_negative_stock boolean NOT NULL DEFAULT false,  -- Solo virtual/consignment
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);

CREATE TRIGGER trg_warehouses_updated_at
  BEFORE UPDATE ON warehouses
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_warehouses_type ON warehouses(type) WHERE deleted_at IS NULL;
CREATE INDEX idx_warehouses_active ON warehouses(is_active) WHERE deleted_at IS NULL;
```

---

### 3.2 `locations` — Ubicaciones (jerárquicas con ltree)
```sql
CREATE TABLE locations (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
  parent_id uuid REFERENCES locations(id) ON DELETE SET NULL,
  code text NOT NULL,                    -- "A-01-02-03" (zone-aisle-rack-shelf)
  name text,
  type location_type NOT NULL DEFAULT 'storage',
  path ltree NOT NULL,                   -- 'WH-MAD-01.A.01.02.03'
  level integer NOT NULL DEFAULT 0,
  max_volume_l numeric(10,3),
  max_weight_kg numeric(10,3),
  max_units integer,
  is_pickable boolean NOT NULL DEFAULT true,
  is_receivable boolean NOT NULL DEFAULT true,
  is_active boolean NOT NULL DEFAULT true,
  sort_order integer NOT NULL DEFAULT 0,
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (warehouse_id, code)
);

CREATE TRIGGER trg_locations_updated_at
  BEFORE UPDATE ON locations
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_locations_warehouse ON locations(warehouse_id) WHERE is_active;
CREATE INDEX idx_locations_parent ON locations(parent_id);
CREATE INDEX idx_locations_path ON locations USING GIST (path);
CREATE INDEX idx_locations_type ON locations(type);
```

---

## 4. Tablas — Stock

### 4.1 `stock_levels` — Niveles de stock (denormalizado, performance)
```sql
CREATE TABLE stock_levels (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
  location_id uuid NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,
  lot_id uuid REFERENCES lots(id) ON DELETE SET NULL,
  owner_id uuid REFERENCES users(id) ON DELETE SET NULL,  -- Consignación
  
  quantity_on_hand numeric(19,4) NOT NULL DEFAULT 0 CHECK (quantity_on_hand >= 0),
  quantity_reserved numeric(19,4) NOT NULL DEFAULT 0 CHECK (quantity_reserved >= 0),
  quantity_available numeric(19,4) GENERATED ALWAYS AS (quantity_on_hand - quantity_reserved) STORED,
  
  -- Valoración
  valuation_cost numeric(19,4),          -- Costo unitario valoración actual
  valuation_method valuation_method_type,
  last_valuation_at timestamptz,
  
  -- Auditoría
  last_movement_at timestamptz,
  last_movement_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  
  UNIQUE (variant_id, warehouse_id, location_id, lot_id, owner_id)
);

CREATE TRIGGER trg_stock_levels_updated_at
  BEFORE UPDATE ON stock_levels
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

-- Índices críticos
CREATE INDEX idx_stock_variant_wh ON stock_levels(variant_id, warehouse_id) WHERE quantity_on_hand > 0;
CREATE INDEX idx_stock_location ON stock_levels(location_id) WHERE quantity_on_hand > 0;
CREATE INDEX idx_stock_available ON stock_levels(variant_id, warehouse_id, quantity_available) WHERE quantity_available > 0;
CREATE INDEX idx_stock_lot ON stock_levels(lot_id) WHERE lot_id IS NOT NULL;
```

---

### 4.2 `stock_movements` — Movimientos inmutables (event sourcing / auditoría)
```sql
CREATE TABLE stock_movements (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
  location_id uuid NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,
  lot_id uuid REFERENCES lots(id) ON DELETE SET NULL,
  owner_id uuid REFERENCES users(id) ON DELETE SET NULL,
  
  movement_type stock_movement_type NOT NULL,
  quantity numeric(19,4) NOT NULL,       -- Positivo: entrada; Negativo: salida
  quantity_before numeric(19,4) NOT NULL, -- on_hand antes
  quantity_after numeric(19,4) NOT NULL,  -- on_hand después
  unit_cost numeric(19,4),               -- Costo al momento
  total_cost numeric(19,4) GENERATED ALWAYS AS (quantity * unit_cost) STORED,
  
  -- Referencia (orden, transferencia, ajuste, etc.)
  reference_type text NOT NULL,          -- 'purchase_order', 'sales_order', 'transfer', 'adjustment', 'cycle_count'
  reference_id uuid NOT NULL,
  reference_line_id uuid,                -- Línea del documento
  
  -- Usuario/sistema
  performed_by uuid REFERENCES users(id),
  performed_at timestamptz NOT NULL DEFAULT now(),
  
  -- Metadatos
  notes text,
  metadata jsonb NOT NULL DEFAULT '{}',
  
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Particionado mensual recomendado
CREATE INDEX idx_movements_variant_time ON stock_movements(variant_id, warehouse_id, performed_at DESC);
CREATE INDEX idx_movements_reference ON stock_movements(reference_type, reference_id);
CREATE INDEX idx_movements_lot ON stock_movements(lot_id) WHERE lot_id IS NOT NULL;
CREATE INDEX idx_movements_type_time ON stock_movements(movement_type, performed_at DESC);
```

---

### 4.3 `lots` — Lotes (trazabilidad)
```sql
CREATE TABLE lots (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  lot_number text NOT NULL,              -- Número de lote proveedor/fábrica
  supplier_lot text,                     -- Lote original proveedor
  manufactured_at date,
  expires_at date,
  received_at timestamptz NOT NULL DEFAULT now(),
  supplier_id uuid REFERENCES suppliers(id) ON DELETE SET NULL,
  purchase_order_id uuid REFERENCES purchase_orders(id) ON DELETE SET NULL,
  quality_status text DEFAULT 'approved', -- 'approved', 'quarantine', 'rejected'
  quality_notes text,
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (variant_id, lot_number)
);

CREATE TRIGGER trg_lots_updated_at
  BEFORE UPDATE ON lots
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_lots_variant ON lots(variant_id);
CREATE INDEX idx_lots_expires ON lots(expires_at) WHERE expires_at IS NOT NULL;
CREATE INDEX idx_lots_status ON lots(quality_status);
```

---

### 4.4 `stock_reservations` — Reservas (allocations)
```sql
CREATE TABLE stock_reservations (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
  location_id uuid REFERENCES locations(id) ON DELETE SET NULL,  -- NULL = cualquier ubicación
  lot_id uuid REFERENCES lots(id) ON DELETE SET NULL,
  
  quantity numeric(19,4) NOT NULL CHECK (quantity > 0),
  status reservation_status_type NOT NULL DEFAULT 'pending',
  expires_at timestamptz NOT NULL,       -- TTL reserva
  
  -- Origen
  reference_type text NOT NULL,          -- 'sales_order', 'transfer', 'production_order'
  reference_id uuid NOT NULL,
  reference_line_id uuid,
  
  -- Prioridad (para picking)
  priority integer NOT NULL DEFAULT 100, -- Menor = mayor prioridad
  
  -- Auditoría
  created_by uuid REFERENCES users(id),
  confirmed_by uuid REFERENCES users(id),
  confirmed_at timestamptz,
  fulfilled_at timestamptz,
  released_at timestamptz,
  release_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_stock_reservations_updated_at
  BEFORE UPDATE ON stock_reservations
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_reservations_variant_wh ON stock_reservations(variant_id, warehouse_id) WHERE status IN ('pending', 'confirmed');
CREATE INDEX idx_reservations_reference ON stock_reservations(reference_type, reference_id);
CREATE INDEX idx_reservations_expires ON stock_reservations(expires_at) WHERE status IN ('pending', 'confirmed');
CREATE INDEX idx_reservations_priority ON stock_reservations(priority, created_at) WHERE status = 'confirmed';
```

---

## 5. Tablas — Operaciones

### 5.1 `stock_transfers` — Transferencias entre almacenes
```sql
CREATE TABLE stock_transfers (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  code text NOT NULL UNIQUE,             -- "TRF-20260001"
  from_warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
  to_warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
  status transfer_status_type NOT NULL DEFAULT 'draft',
  requested_by uuid REFERENCES users(id),
  approved_by uuid REFERENCES users(id),
  approved_at timestamptz,
  shipped_at timestamptz,
  expected_at timestamptz,
  received_at timestamptz,
  completed_at timestamptz,
  cancelled_at timestamptz,
  cancellation_reason text,
  notes text,
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_stock_transfers_updated_at
  BEFORE UPDATE ON stock_transfers
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_transfers_from ON stock_transfers(from_warehouse_id, status);
CREATE INDEX idx_transfers_to ON stock_transfers(to_warehouse_id, status);
CREATE INDEX idx_transfers_expected ON stock_transfers(expected_at) WHERE status IN ('in_transit', 'receiving');
```

---

### 5.2 `stock_transfer_lines` — Líneas de transferencia
```sql
CREATE TABLE stock_transfer_lines (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  transfer_id uuid NOT NULL REFERENCES stock_transfers(id) ON DELETE CASCADE,
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  from_location_id uuid REFERENCES locations(id) ON DELETE SET NULL,
  to_location_id uuid REFERENCES locations(id) ON DELETE SET NULL,
  lot_id uuid REFERENCES lots(id) ON DELETE SET NULL,
  quantity numeric(19,4) NOT NULL CHECK (quantity > 0),
  quantity_shipped numeric(19,4) NOT NULL DEFAULT 0,
  quantity_received numeric(19,4) NOT NULL DEFAULT 0,
  quantity_damaged numeric(19,4) NOT NULL DEFAULT 0,
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_stock_transfer_lines_updated_at
  BEFORE UPDATE ON stock_transfer_lines
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_transfer_lines_transfer ON stock_transfer_lines(transfer_id);
CREATE INDEX idx_transfer_lines_variant ON stock_transfer_lines(variant_id);
```

---

### 5.3 `reorder_rules` — Reglas de reposición
```sql
CREATE TABLE reorder_rules (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
  warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
  min_qty numeric(19,4) NOT NULL CHECK (min_qty >= 0),
  max_qty numeric(19,4) NOT NULL CHECK (max_qty >= min_qty),
  reorder_qty numeric(19,4) NOT NULL CHECK (reorder_qty > 0),
  lead_time_days integer NOT NULL DEFAULT 7 CHECK (lead_time_days >= 0),
  preferred_supplier_id uuid REFERENCES suppliers(id) ON DELETE SET NULL,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (variant_id, warehouse_id)
);

CREATE TRIGGER trg_reorder_rules_updated_at
  BEFORE UPDATE ON reorder_rules
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
```

---

### 5.4 `cycle_counts` — Conteos cíclicos / inventario físico
```sql
CREATE TABLE cycle_counts (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  code text NOT NULL UNIQUE,             -- "CC-2026-001"
  warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
  status cycle_count_status_type NOT NULL DEFAULT 'planned',
  assigned_to uuid REFERENCES users(id) ON DELETE SET NULL,
  started_at timestamptz,
  completed_at timestamptz,
  tolerance_pct numeric(5,2) NOT NULL DEFAULT 0.5 CHECK (tolerance_pct >= 0), -- 0.5%
  auto_approve_within_tolerance boolean NOT NULL DEFAULT true,
  notes text,
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_cycle_counts_updated_at
  BEFORE UPDATE ON cycle_counts
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_cycle_counts_warehouse ON cycle_counts(warehouse_id, status);
CREATE INDEX idx_cycle_counts_assigned ON cycle_counts(assigned_to) WHERE status = 'in_progress';
```

---

### 5.5 `cycle_count_lines` — Líneas de conteo
```sql
CREATE TABLE cycle_count_lines (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  cycle_count_id uuid NOT NULL REFERENCES cycle_counts(id) ON DELETE CASCADE,
  variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  location_id uuid NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,
  lot_id uuid REFERENCES lots(id) ON DELETE SET NULL,
  system_qty numeric(19,4) NOT NULL DEFAULT 0,
  counted_qty numeric(19,4),
  variance numeric(19,4) GENERATED ALWAYS AS (counted_qty - system_qty) STORED,
  variance_pct numeric(5,2) GENERATED ALWAYS AS (
    CASE WHEN system_qty != 0 THEN abs(counted_qty - system_qty) / system_qty * 100 ELSE 0 END
  ) STORED,
  status text DEFAULT 'pending',         -- 'pending', 'counted', 'approved', 'adjusted'
  counted_by uuid REFERENCES users(id),
  counted_at timestamptz,
  approved_by uuid REFERENCES users(id),
  approved_at timestamptz,
  adjustment_movement_id uuid REFERENCES stock_movements(id),
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_cycle_count_lines_updated_at
  BEFORE UPDATE ON cycle_count_lines
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_cycle_count_lines_count ON cycle_count_lines(cycle_count_id, status);
CREATE INDEX idx_cycle_count_lines_variant_loc ON cycle_count_lines(variant_id, location_id);
```

---

### 5.6 `product_boms` — Bill of Materials (Kits/Bundles)
```sql
CREATE TABLE product_boms (
  id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  parent_variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
  child_variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
  quantity numeric(19,4) NOT NULL CHECK (quantity > 0),
  unit text NOT NULL DEFAULT 'PCS',      -- 'PCS', 'M', 'KG', 'L'
  position integer NOT NULL DEFAULT 0,   -- Orden en BOM
  is_phantom boolean NOT NULL DEFAULT false, -- Phantom BOM (despiece virtual)
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (parent_variant_id, child_variant_id)
);

CREATE TRIGGER trg_product_boms_updated_at
  BEFORE UPDATE ON product_boms
  FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

CREATE INDEX idx_boms_parent ON product_boms(parent_variant_id);
CREATE INDEX idx_boms_child ON product_boms(child_variant_id);
```

---

## 6. Vistas

### `v_stock_availability` — Stock disponible por variante/almacén
```sql
CREATE VIEW v_stock_availability AS
SELECT 
  sl.variant_id,
  pv.sku AS variant_sku,
  pv.name AS variant_name,
  sl.warehouse_id,
  w.code AS warehouse_code,
  SUM(sl.quantity_on_hand) AS total_on_hand,
  SUM(sl.quantity_reserved) AS total_reserved,
  SUM(sl.quantity_available) AS total_available,
  COUNT(DISTINCT sl.location_id) AS locations_count,
  MAX(sl.last_movement_at) AS last_movement_at
FROM stock_levels sl
JOIN product_variants pv ON pv.id = sl.variant_id AND pv.deleted_at IS NULL
JOIN warehouses w ON w.id = sl.warehouse_id AND w.deleted_at IS NULL
WHERE sl.quantity_on_hand > 0
GROUP BY sl.variant_id, pv.sku, pv.name, sl.warehouse_id, w.code;
```

### `v_stock_valuation` — Valoración inventario
```sql
CREATE VIEW v_stock_valuation AS
SELECT 
  sl.variant_id,
  pv.sku,
  pv.name,
  sl.warehouse_id,
  w.code AS warehouse_code,
  SUM(sl.quantity_on_hand) AS total_qty,
  sl.valuation_method,
  SUM(sl.quantity_on_hand * COALESCE(sl.valuation_cost, pv.valuation_cost, 0)) AS total_value
FROM stock_levels sl
JOIN product_variants pv ON pv.id = sl.variant_id AND pv.deleted_at IS NULL
JOIN warehouses w ON w.id = sl.warehouse_id AND w.deleted_at IS NULL
WHERE sl.quantity_on_hand > 0
GROUP BY sl.variant_id, pv.sku, pv.name, sl.warehouse_id, w.code, sl.valuation_method;
```

### `v_reorder_suggestions` — Sugerencias de pedido
```sql
CREATE VIEW v_reorder_suggestions AS
SELECT 
  rr.variant_id,
  pv.sku,
  pv.name,
  rr.warehouse_id,
  w.code AS warehouse_code,
  COALESCE(SUM(sl.quantity_available), 0) AS current_available,
  COALESCE(SUM(sl.quantity_on_hand), 0) - COALESCE(SUM(sl.quantity_reserved), 0) AS net_available,
  rr.min_qty,
  rr.max_qty,
  rr.reorder_qty,
  rr.lead_time_days,
  GREATEST(0, rr.min_qty - COALESCE(SUM(sl.quantity_available), 0)) AS suggested_qty
FROM reorder_rules rr
JOIN product_variants pv ON pv.id = rr.variant_id AND pv.deleted_at IS NULL
JOIN warehouses w ON w.id = rr.warehouse_id AND w.deleted_at IS NULL
LEFT JOIN stock_levels sl ON sl.variant_id = rr.variant_id AND sl.warehouse_id = rr.warehouse_id
WHERE rr.is_active = true
GROUP BY rr.variant_id, pv.sku, pv.name, rr.warehouse_id, w.code, rr.min_qty, rr.max_qty, rr.reorder_qty, rr.lead_time_days
HAVING COALESCE(SUM(sl.quantity_available), 0) <= rr.min_qty;
```

---

## 7. Funciones

### `fn_reserve_stock(variant_id, warehouse_id, quantity, reference_type, reference_id, ...)` — Reserva atómica
```sql
CREATE OR REPLACE FUNCTION fn_reserve_stock(
  p_variant_id uuid,
  p_warehouse_id uuid,
  p_quantity numeric,
  p_reference_type text,
  p_reference_id uuid,
  p_reference_line_id uuid DEFAULT NULL,
  p_location_id uuid DEFAULT NULL,
  p_lot_id uuid DEFAULT NULL,
  p_expires_at timestamptz DEFAULT (now() + interval '24 hours'),
  p_priority integer DEFAULT 100,
  p_created_by uuid
)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE
  v_reservation_id uuid;
  v_available numeric;
BEGIN
  -- Lock fila stock_levels para evitar race condition
  SELECT quantity_available INTO v_available
  FROM stock_levels
  WHERE variant_id = p_variant_id AND warehouse_id = p_warehouse_id
    AND (p_location_id IS NULL OR location_id = p_location_id)
    AND (p_lot_id IS NULL OR lot_id = p_lot_id)
  FOR UPDATE;

  IF v_available < p_quantity THEN
    RAISE EXCEPTION 'Insufficient stock: available %, requested %', v_available, p_quantity
      USING ERRCODE = 'P0001'; -- Custom error code
  END IF;

  -- Crear reserva
  INSERT INTO stock_reservations (variant_id, warehouse_id, location_id, lot_id, quantity, status, expires_at, reference_type, reference_id, reference_line_id, priority, created_by)
  VALUES (p_variant_id, p_warehouse_id, p_location_id, p_lot_id, p_quantity, 'confirmed', p_expires_at, p_reference_type, p_reference_id, p_reference_line_id, p_priority, p_created_by)
  RETURNING id INTO v_reservation_id;

  -- Actualizar stock_levels (quantity_reserved +)
  UPDATE stock_levels
  SET quantity_reserved = quantity_reserved + p_quantity,
      updated_at = now()
  WHERE variant_id = p_variant_id AND warehouse_id = p_warehouse_id
    AND (p_location_id IS NULL OR location_id = p_location_id)
    AND (p_lot_id IS NULL OR lot_id = p_lot_id);

  RETURN v_reservation_id;
END;
$$;
```

### `fn_release_reservation(reservation_id, reason, released_by)` — Libera reserva
```sql
CREATE OR REPLACE FUNCTION fn_release_reservation(
  p_reservation_id uuid,
  p_reason text,
  p_released_by uuid
)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_variant_id uuid;
  v_warehouse_id uuid;
  v_location_id uuid;
  v_lot_id uuid;
  v_quantity numeric;
BEGIN
  -- Lock reserva
  SELECT variant_id, warehouse_id, location_id, lot_id, quantity
  INTO v_variant_id, v_warehouse_id, v_location_id, v_lot_id, v_quantity
  FROM stock_reservations
  WHERE id = p_reservation_id AND status IN ('pending', 'confirmed')
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Reservation not found or not releasable';
  END IF;

  -- Actualizar reserva
  UPDATE stock_reservations
  SET status = 'released', released_at = now(), release_reason = p_reason
  WHERE id = p_reservation_id;

  -- Decrementar stock_levels
  UPDATE stock_levels
  SET quantity_reserved = quantity_reserved - v_quantity,
      updated_at = now()
  WHERE variant_id = v_variant_id AND warehouse_id = v_warehouse_id
    AND (v_location_id IS NULL OR location_id = v_location_id)
    AND (v_lot_id IS NULL OR lot_id = v_lot_id);
END;
$$;
```

### `fn_record_movement(...)` — Registra movimiento + actualiza stock_levels
```sql
CREATE OR REPLACE FUNCTION fn_record_movement(
  p_variant_id uuid,
  p_warehouse_id uuid,
  p_location_id uuid,
  p_lot_id uuid DEFAULT NULL,
  p_owner_id uuid DEFAULT NULL,
  p_movement_type stock_movement_type,
  p_quantity numeric,           -- + entrada, - salida
  p_unit_cost numeric DEFAULT NULL,
  p_reference_type text,
  p_reference_id uuid,
  p_reference_line_id uuid DEFAULT NULL,
  p_performed_by uuid DEFAULT NULL,
  p_notes text DEFAULT NULL,
  p_metadata jsonb DEFAULT '{}'
)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE
  v_movement_id uuid;
  v_qty_before numeric;
  v_qty_after numeric;
BEGIN
  -- Lock stock_levels
  SELECT quantity_on_hand INTO v_qty_before
  FROM stock_levels
  WHERE variant_id = p_variant_id AND warehouse_id = p_warehouse_id
    AND location_id = p_location_id
    AND (p_lot_id IS NULL OR lot_id = p_lot_id)
    AND (p_owner_id IS NULL OR owner_id = p_owner_id)
  FOR UPDATE;

  IF NOT FOUND THEN
    -- Crear stock_levels si no existe (entrada inicial)
    INSERT INTO stock_levels (variant_id, warehouse_id, location_id, lot_id, owner_id, quantity_on_hand, quantity_reserved)
    VALUES (p_variant_id, p_warehouse_id, p_location_id, p_lot_id, p_owner_id, 0, 0)
    RETURNING quantity_on_hand INTO v_qty_before;
  END IF;

  v_qty_after := v_qty_before + p_quantity;
  
  IF v_qty_after < 0 THEN
    RAISE EXCEPTION 'Negative stock not allowed: variant=%, warehouse=%, location=%', p_variant_id, p_warehouse_id, p_location_id
      USING ERRCODE = 'P0002';
  END IF;

  -- Actualizar stock_levels
  UPDATE stock_levels
  SET quantity_on_hand = v_qty_after,
      last_movement_at = now(),
      updated_at = now()
  WHERE variant_id = p_variant_id AND warehouse_id = p_warehouse_id
    AND location_id = p_location_id
    AND (p_lot_id IS NULL OR lot_id = p_lot_id)
    AND (p_owner_id IS NULL OR owner_id = p_owner_id);

  -- Insertar movimiento
  INSERT INTO stock_movements (variant_id, warehouse_id, location_id, lot_id, owner_id, movement_type, quantity, quantity_before, quantity_after, unit_cost, reference_type, reference_id, reference_line_id, performed_by, notes, metadata)
  VALUES (p_variant_id, p_warehouse_id, p_location_id, p_lot_id, p_owner_id, p_movement_type, p_quantity, v_qty_before, v_qty_after, p_unit_cost, p_reference_type, p_reference_id, p_reference_line_id, p_performed_by, p_notes, p_metadata)
  RETURNING id INTO v_movement_id;

  RETURN v_movement_id;
END;
$$;
```

---

## 8. Migraciones Referencia

| Archivo | Descripción |
|---------|-------------|
| `V020__enable_inventory_extensions.sql` | ltree, btree_gin |
| `V021__create_product_tables.sql` | products, product_variants, categories, brands |
| `V022__create_warehouse_tables.sql` | warehouses, locations |
| `V023__create_stock_tables.sql` | stock_levels, stock_movements, lots |
| `V024__create_reservation_tables.sql` | stock_reservations |
| `V025__create_transfer_tables.sql` | stock_transfers, stock_transfer_lines |
| `V026__create_reorder_tables.sql` | reorder_rules |
| `V027__create_cycle_count_tables.sql` | cycle_counts, cycle_count_lines |
| `V028__create_bom_tables.sql` | product_boms |
| `V029__create_inventory_views.sql` | v_stock_availability, v_stock_valuation, v_reorder_suggestions |
| `V030__create_inventory_functions.sql` | fn_reserve_stock, fn_release_reservation, fn_record_movement |

---

## 9. Seeds

| Entorno | Archivos |
|---------|----------|
| `development` | `categories.sql`, `brands.sql`, `warehouses.sql`, `locations.sql`, `products.sql`, `variants.sql`, `stock_levels.sql` (faker) |
| `staging` | `categories.sql`, `brands.sql`, `warehouses.sql`, `locations.sql` |
| `production` | `categories.sql`, `brands.sql`, `warehouses.sql`, `locations.sql` |

---

## 10. Contratos API (OpenAPI fragments)

### `GET /inventory/stock?variant_id=&warehouse_id=`
```yaml
responses:
  '200':
    content:
      application/json:
        schema:
          type: object
          properties:
            data:
              type: array
              items:
                $ref: '#/components/schemas/StockLevel'
            meta: { $ref: '#/components/schemas/Meta' }
components:
  schemas:
    StockLevel:
      type: object
      properties:
        variant_id: { type: string, format: uuid }
        variant_sku: { type: string }
        warehouse_id: { type: string, format: uuid }
        warehouse_code: { type: string }
        location_id: { type: string, format: uuid }
        location_code: { type: string }
        lot_id: { type: string, format: uuid }
        lot_number: { type: string }
        quantity_on_hand: { type: number, format: decimal }
        quantity_reserved: { type: number, format: decimal }
        quantity_available: { type: number, format: decimal }
        valuation_cost: { type: number, format: decimal }
        last_movement_at: { type: string, format: date-time }
```

### `POST /inventory/reservations`
```yaml
requestBody:
  content:
    application/json:
      schema:
        type: object
        required: [variant_id, warehouse_id, quantity, reference_type, reference_id]
        properties:
          variant_id: { type: string, format: uuid }
          warehouse_id: { type: string, format: uuid }
          location_id: { type: string, format: uuid }
          lot_id: { type: string, format: uuid }
          quantity: { type: number, format: decimal, minimum: 0.01 }
          reference_type: { type: string, enum: [sales_order, transfer, production_order] }
          reference_id: { type: string, format: uuid }
          reference_line_id: { type: string, format: uuid }
          expires_at: { type: string, format: date-time }
          priority: { type: integer, default: 100 }
responses:
  '201':
    content:
      application/json:
        schema:
          $ref: '#/components/schemas/StockReservation'
  '409':
    description: Stock insuficiente
    content:
      application/json:
        schema:
          $ref: '#/components/schemas/ErrorResponse'
```