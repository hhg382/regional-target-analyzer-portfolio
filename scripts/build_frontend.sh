#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
(
  cd frontend
  npm ci
  npm run build
)
rm -rf backend/app/static
mkdir -p backend/app/static
cp -R frontend/dist/. backend/app/static/

