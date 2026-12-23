#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
python -m pytest
(
  cd frontend
  npm test
  npm run typecheck
)

