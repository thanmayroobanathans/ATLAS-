#!/usr/bin/env bash
# Update code from a bundle you copied to the phone:   termux_update.sh atlas-termux-bundle.tar.gz [atlas-termux-bundle.tar.gz.sha256]
# Order: verify -> backup (abort if it fails) -> stop -> swap code (old code kept) -> dependencies -> migrate -> start. A failed migration restores the old code and database.
set -euo pipefail
# shellcheck source=env.sh
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
B="${1:?usage: termux_update.sh BUNDLE.tar.gz [BUNDLE.sha256]}"; SUM="${2:-}"
[ -f "$B" ] || die "no such file: $B"
if [ -n "$SUM" ]; then (cd "$(dirname "$B")" && sha256sum -c "$(basename "$SUM")") || die "checksum mismatch: not applying"; else say "no checksum file given: verify the bundle's SHA-256 yourself"; fi
cd "$ATLAS_HOME"
STAGE="$(mktemp -d "$ATLAS_HOME/../.atlas-stage.XXXXXX")"; trap 'rm -rf "$STAGE"' EXIT
tar -xzf "$B" -C "$STAGE"; NEW="$STAGE/$(ls "$STAGE" | head -n 1)"
[ -f "$NEW/atlas/main.py" ] && [ -f "$NEW/requirements-termux.txt" ] || die "that is not an ATLAS bundle"
[ -f "$ATLAS_DATA_DIR/atlas.db" ] && { "$PY" scripts/db_tool.py backup --dir "$ATLAS_DATA_DIR/backups" || die "backup failed: not updating"; }
BAK="$(ls -1t "$ATLAS_DATA_DIR"/backups/atlas-*.db 2>/dev/null | head -n 1 || true)"
WAS_RUNNING=0; pid_alive && WAS_RUNNING=1
"$ATLAS_HOME/deploy/termux/termux_stop.sh"
PREV="$ATLAS_HOME/../atlas.prev"; rm -rf "$PREV"; mkdir -p "$PREV"
for d in atlas scripts deploy docs frontend/dist alembic.ini requirements-termux.txt; do
  [ -e "$d" ] && { mkdir -p "$PREV/$(dirname "$d")"; mv "$d" "$PREV/$d"; }
  mkdir -p "$(dirname "$d")"; [ -e "$NEW/$d" ] && cp -a "$NEW/$d" "$d"
done
rollback() { say "update failed: restoring the previous code and database"; for d in atlas scripts deploy docs frontend/dist alembic.ini requirements-termux.txt; do rm -rf "$d"; [ -e "$PREV/$d" ] && cp -a "$PREV/$d" "$d"; done
  [ -n "$BAK" ] && "$PY" scripts/db_tool.py restore "$BAK" --yes || true; [ "$WAS_RUNNING" = 1 ] && deploy/termux/termux_start.sh || true; exit 1; }
"$PY" -m pip install -r requirements-termux.txt || rollback
"$PY" -c "from atlas.migrate import run_migrations; run_migrations()" || rollback
say "updated. Previous code kept at $PREV"
[ "$WAS_RUNNING" = 1 ] && deploy/termux/termux_start.sh || say "not started (it was not running). Start with termux_start.sh"
