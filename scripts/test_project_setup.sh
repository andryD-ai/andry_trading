#!/usr/bin/env bash

set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

required_files=(
  ".gitignore"
  "AGENTS.md"
  "LICENSE"
  "README.md"
  "pyproject.toml"
  "uv.lock"
)

for required_file in "${required_files[@]}"; do
  test -f "$required_file"
done

grep -q '^name = "trading-warning"$' pyproject.toml
grep -q '^requires-python = ">=3.12"$' pyproject.toml
grep -q '^license = "Proprietary"$' pyproject.toml
grep -q '^name = "trading-warning"$' uv.lock
grep -q '^PROPRIETARY SOFTWARE LICENSE$' LICENSE
grep -q '^\.venv/$' .gitignore
grep -q '^/tmp/$' .gitignore

echo "Project setup checks passed."
