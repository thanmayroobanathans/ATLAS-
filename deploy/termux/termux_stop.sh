#!/usr/bin/env bash
# Stop ATLAS gracefully (SIGTERM, so SQLite closes cleanly), then fold the write-ahead log into the database file. --force sends SIGKILL after 20 s.
set -euo pipefail
# shellcheck source=env.sh
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
FORCE=0; [ "${1:-}" = "--force" ] && FORCE=1
if ! pid_alive; then rm -f "$PIDFILE"; say "not running"; else
  P="$(cat "$PIDFILE")"; kill -TERM "$P"
  for _ in $(seq 1 20); do kill -0 "$P" 2>/dev/null || break; sleep 1; done
  if kill -0 "$P" 2>/dev/null; then
    [ "$FORCE" = 1 ] || die "pid $P is still shutting down. Wait, or run with --force (a forced stop is safe for SQLite's WAL but may drop in-flight requests)."
    kill -KILL "$P"; sleep 1
  fi
  rm -f "$PIDFILE"; say "stopped"
fi
if [ -f "$ATLAS_DATA_DIR/atlas.db" ]; then "$PY" - "$ATLAS_DATA_DIR/atlas.db" <<'PY' || true
import sqlite3, sys
c = sqlite3.connect(sys.argv[1], timeout=5); c.execute("PRAGMA wal_checkpoint(TRUNCATE)"); c.close()
PY
fi
command -v termux-wake-unlock >/dev/null && termux-wake-unlock || true
