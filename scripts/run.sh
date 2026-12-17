#!/usr/bin/env bash
# Start ATLAS (API + browser app) on this machine only. Private by default: binds 127.0.0.1.
#   scripts/run.sh                 build the app if needed, then serve http://127.0.0.1:8000
# Environment: ATLAS_HOST (default 127.0.0.1), ATLAS_PORT (8000), DATABASE_URL, ATLAS_SECRET_KEY, ATLAS_ALLOW_REGISTRATION (set false once your account exists)
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -f frontend/dist/index.html ]; then
  echo "building the browser app (first run)…"
  (cd frontend && npm ci --no-audit --no-fund && npm run build)
fi
exec python3 -m uvicorn atlas.main:app --host "${ATLAS_HOST:-127.0.0.1}" --port "${ATLAS_PORT:-8000}" --proxy-headers
