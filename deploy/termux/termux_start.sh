#!/usr/bin/env bash
# Start ATLAS in the background. Safe to run twice (detects the running instance). Logs: $ATLAS_DATA_DIR/logs/atlas.log
set -euo pipefail
# shellcheck source=env.sh
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$ATLAS_HOME"
if pid_alive; then say "already running (pid $(cat "$PIDFILE")) at http://$BIND:$PORT"; exit 0; fi
rm -f "$PIDFILE"
check_bind
[ -f frontend/dist/index.html ] || die "frontend/dist is missing; run termux_install.sh"
port_busy && die "port $PORT on $BIND is already in use by something that is not ATLAS (see termux_status.sh)"
mkdir -p "$LOGDIR"
[ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 5000000 ] && mv "$LOG" "$LOG.1"
if [ -f "$ATLAS_DATA_DIR/atlas.db" ]; then "$PY" scripts/db_tool.py backup --dir "$ATLAS_DATA_DIR/backups" --keep 14 >> "$LOG" 2>&1 || die "pre-start backup failed; not starting (see $LOG)"; fi
command -v termux-wake-lock >/dev/null && termux-wake-lock || true     # keeps the CPU awake while ATLAS runs; released by termux_stop.sh
"$PY" -c "from atlas.migrate import run_migrations; run_migrations()" >> "$LOG" 2>&1 || die "database migration failed; nothing was started and your data is untouched (backup in $ATLAS_DATA_DIR/backups). See $LOG"
nohup "$PY" -m uvicorn atlas.main:app --host "$BIND" --port "$PORT" --proxy-headers >> "$LOG" 2>&1 &
echo $! > "$PIDFILE"
for _ in $(seq 1 40); do
  if curl -fsS "http://$BIND:$PORT/api/health" >/dev/null 2>&1; then say "running (pid $(cat "$PIDFILE")): http://$BIND:$PORT"; exit 0; fi
  kill -0 "$(cat "$PIDFILE")" 2>/dev/null || { rm -f "$PIDFILE"; die "ATLAS exited during start-up. Last log lines:\n$(tail -n 15 "$LOG")"; }
  sleep 1
done
die "ATLAS did not answer within 40 s (it may still be starting). See $LOG"
