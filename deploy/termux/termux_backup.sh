#!/usr/bin/env bash
# Consistent, integrity-checked backup of the database (safe while ATLAS runs). --with-key also copies the secret key (needed to read stored email/Gmail secrets).
set -euo pipefail
# shellcheck source=env.sh
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$ATLAS_HOME"
"$PY" scripts/db_tool.py backup --dir "$ATLAS_DATA_DIR/backups" --keep "${ATLAS_BACKUP_KEEP:-14}"
if [ "${1:-}" = "--with-key" ] && [ -f "$ATLAS_DATA_DIR/.secret_key" ]; then
  cp "$ATLAS_DATA_DIR/.secret_key" "$ATLAS_DATA_DIR/backups/secret_key-$(date -u +%Y%m%dT%H%M%SZ).txt"; chmod 600 "$ATLAS_DATA_DIR"/backups/secret_key-*.txt; say "secret key copied beside the backup. Keep both private; whoever has both can read stored secrets."
fi
say "To keep a copy off the phone, copy the newest file in $ATLAS_DATA_DIR/backups yourself (termux-setup-storage, then cp). ATLAS never uploads backups."
