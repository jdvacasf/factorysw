#!/usr/bin/env bash
set -euo pipefail

# setup_factory.sh
# Inicializa la estructura de la factoría agéntica, instala las skills OKF y crea los índices base.

OKF_OFFICIAL_REPO="https://github.com/open-knowledge-format/open-knowledge-format.git"
OKF_RETRIEVER_REPO="https://github.com/jdvacasf/okf-retriever.git"

AGENTS_DIR=".agents"
SKILLS_DIR="${AGENTS_DIR}/skills"
TMP_DIR="$(mktemp -d)"

cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "1. Creando estructura de directorios de la factoría..."
mkdir -p "${AGENTS_DIR}/profiles"
mkdir -p "${AGENTS_DIR}/scripts"
mkdir -p "${SKILLS_DIR}/okf-official"
mkdir -p "${SKILLS_DIR}/okf-retriever"
mkdir -p "knowledge/architecture"
mkdir -p "knowledge/domain"
mkdir -p "knowledge/specs"
mkdir -p "tests/qa"

echo "2. Sincronizando skills oficiales de Open Knowledge Format..."
git clone --depth 1 --filter=blob:none --sparse "$OKF_OFFICIAL_REPO" "$TMP_DIR/okf-official"
(
  cd "$TMP_DIR/okf-official"
  git sparse-checkout set skills
)
rm -rf "${SKILLS_DIR}/okf-official"/*
cp -R "$TMP_DIR/okf-official/skills/." "${SKILLS_DIR}/okf-official/"

echo "3. Sincronizando okf-retriever (jdvacasf/okf-retriever)..."
git clone --depth 1 "$OKF_RETRIEVER_REPO" "$TMP_DIR/okf-retriever"
rm -rf "${SKILLS_DIR}/okf-retriever"/*
cp -R "$TMP_DIR/okf-retriever/." "${SKILLS_DIR}/okf-retriever/"
rm -rf "${SKILLS_DIR}/okf-retriever/.git"

echo "4. Inicializando índices base en formato OKF si no existen..."
TODAY="$(date +%Y-%m-%d)"

if [[ ! -f "knowledge/index.md" ]]; then
  cat <<EOF > "knowledge/index.md"
---
id: root-index
domain: root
owner: orchestrator
tags: [index, okf, factory]
updated_at: ${TODAY}
---
# Mapa Raíz de Conocimiento (OKF)

- [Arquitectura y Estándares](architecture/index.md)
- [Dominios de Negocio](domain/index.md)
- [Especificaciones Activas](specs/index.md)
EOF
fi

if [[ ! -f "knowledge/architecture/index.md" ]]; then
  cat <<EOF > "knowledge/architecture/index.md"
---
id: arch-index
domain: architecture
owner: orchestrator
tags: [architecture, standards]
updated_at: ${TODAY}
---
# Estándares de Arquitectura

- \`db-standards.md\`: Convenciones de modelado, migraciones e índices.
- \`backend-standards.md\`: Convenciones de API, dominio, errores y pruebas.
- \`frontend-standards.md\`: Convenciones de UI, estado, tipado y accesibilidad.
EOF
fi

if [[ ! -f "knowledge/domain/index.md" ]]; then
  cat <<EOF > "knowledge/domain/index.md"
---
id: domain-index
domain: domain
owner: orchestrator
tags: [domain, business-rules, contracts]
updated_at: ${TODAY}
---
# Dominios de Negocio

Registra aquí los subdirectorios de cada módulo funcional junto con su \`business-rules.md\` y \`data-contracts.md\`.
EOF
fi

if [[ ! -f "knowledge/specs/index.md" ]]; then
  cat <<EOF > "knowledge/specs/index.md"
---
id: specs-index
domain: specs
owner: orchestrator
tags: [specs, sdd]
updated_at: ${TODAY}
---
# Especificaciones de Features (SDD)

Cada feature se gestiona en su carpeta \`knowledge/specs/<feature-id>/\` con \`spec.md\`, \`plan.md\` y \`status.md\`.
EOF
fi

echo "5. Configurando .gitignore para worktrees temporales..."
if [[ ! -f ".gitignore" ]] || ! grep -q "^\.worktrees/$" ".gitignore"; then
  echo ".worktrees/" >> ".gitignore"
fi

chmod +x "${AGENTS_DIR}/scripts/dispatch_worktree.sh" 2>/dev/null || true

echo "Factoría inicializada correctamente."
echo "- Skills OKF oficiales en: ${SKILLS_DIR}/okf-official"
echo "- Skills okf-retriever en: ${SKILLS_DIR}/okf-retriever"