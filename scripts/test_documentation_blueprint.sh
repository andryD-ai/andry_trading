#!/usr/bin/env bash

set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

echo "Checking documentation files..."

required_docs=(
  "docs/README.md"
  "docs/MASTER_SYSTEM_SPECIFICATION.md"
  "docs/01_product_requirement_document.md"
  "docs/02_technical_architecture.md"
  "docs/03_technology_stack.md"
  "docs/04_database_design.md"
  "docs/05_integration_architecture.md"
  "docs/06_ai_ml_architecture.md"
  "docs/07_trading_and_risk_architecture.md"
  "docs/08_implementation_roadmap.md"
  "docs/09_development_backlog.md"
  "docs/10_testing_strategy.md"
  "docs/11_cost_estimation.md"
  "docs/12_meme_coin_intelligence_and_strategy.md"
)

for doc in "${required_docs[@]}"; do
  if [ ! -f "$doc" ]; then
    echo "ERROR: Missing required documentation file: $doc"
    exit 1
  fi
  if [ ! -s "$doc" ]; then
    echo "ERROR: Documentation file is empty: $doc"
    exit 1
  fi
done

# Verify key content existence
grep -q "PRODUCT REQUIREMENT DOCUMENT" docs/01_product_requirement_document.md
grep -q "TECHNICAL ARCHITECTURE" docs/02_technical_architecture.md
grep -q "TECHNOLOGY STACK" docs/03_technology_stack.md
grep -q "DATABASE DESIGN" docs/04_database_design.md
grep -q "INTEGRATION ARCHITECTURE" docs/05_integration_architecture.md
grep -q "AI & MACHINE LEARNING ARCHITECTURE" docs/06_ai_ml_architecture.md
grep -q "TRADING & RISK ARCHITECTURE" docs/07_trading_and_risk_architecture.md
grep -q "IMPLEMENTATION ROADMAP" docs/08_implementation_roadmap.md
grep -q "DEVELOPMENT BACKLOG" docs/09_development_backlog.md
grep -q "TESTING & VALIDATION STRATEGY" docs/10_testing_strategy.md
grep -q "COST ESTIMATION" docs/11_cost_estimation.md
grep -q "MEME COIN INTELLIGENCE & INFO-DRIVEN STRATEGY" docs/12_meme_coin_intelligence_and_strategy.md

echo "All 12 architecture documents and master index verified successfully."
