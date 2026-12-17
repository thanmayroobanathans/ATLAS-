#!/usr/bin/env bash
# Build the phone bundle: code + prebuilt browser app + docs. NEVER includes your database, .secret_key, .env, data/, captures/, tests or node_modules.
#   scripts/make_termux_bundle.sh [OUTDIR]     -> OUTDIR/atlas-termux-bundle.tar.gz and .sha256
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-dist-bundle}"; mkdir -p "$OUT"
[ -f frontend/dist/index.html ] || { echo "build the frontend first (cd frontend && npm run build)"; exit 1; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT; R="$T/atlas"; mkdir -p "$R/frontend"
cp -a atlas scripts deploy docs alembic.ini requirements-termux.txt "$R/"
cp -a frontend/dist "$R/frontend/dist"
rm -rf "$R/docs/screenshots"
find "$R" -name __pycache__ -type d -prune -exec rm -rf {} + ; find "$R" \( -name '*.pyc' -o -name '.env' -o -name '.secret_key' -o -name '*.db' -o -name '*.dump' \) -delete
tar -czf "$OUT/atlas-termux-bundle.tar.gz" -C "$T" atlas
(cd "$OUT" && sha256sum atlas-termux-bundle.tar.gz > atlas-termux-bundle.tar.gz.sha256)
echo "built $OUT/atlas-termux-bundle.tar.gz ($(du -h "$OUT/atlas-termux-bundle.tar.gz" | cut -f1))"; cat "$OUT/atlas-termux-bundle.tar.gz.sha256"
