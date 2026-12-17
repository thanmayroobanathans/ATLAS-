#!/usr/bin/env bash
# Is ATLAS running, where, and is it healthy? Read-only.
set -uo pipefail
# shellcheck source=env.sh
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
if pid_alive; then
  P="$(cat "$PIDFILE")"; echo "process : running, pid $P, up $(ps -o etime= -p "$P" 2>/dev/null | tr -d ' ' || echo '?')"
else echo "process : NOT running"; fi
echo "address : http://$BIND:$PORT   (registration: $ATLAS_ALLOW_REGISTRATION)"
if curl -fsS "http://$BIND:$PORT/api/health" >/dev/null 2>&1; then echo "health  : answering"; else echo "health  : no answer"; fi
if [ -f "$ATLAS_DATA_DIR/atlas.db" ]; then
  echo "database: $ATLAS_DATA_DIR/atlas.db ($(du -h "$ATLAS_DATA_DIR/atlas.db" | cut -f1))"; "$PY" "$ATLAS_HOME/scripts/db_tool.py" check 2>&1 | sed 's/^/          /'
else echo "database: none yet"; fi
last="$(ls -1t "$ATLAS_DATA_DIR"/backups/atlas-*.db 2>/dev/null | head -n 1 || true)"; echo "backup  : ${last:-none}"
[ -f "$LOG" ] && { echo "log     : last lines of $LOG"; tail -n 5 "$LOG" | sed 's/^/          /'; }
command -v termux-battery-status >/dev/null && echo "battery : $(termux-battery-status 2>/dev/null | tr -d '\n ' | head -c 120)" || true
