# shellcheck shell=bash
# Sourced by every termux_*.sh. Defines paths and refuses unsafe configuration. Nothing here needs root, systemd, Docker or sudo.
ATLAS_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export ATLAS_DATA_DIR="${ATLAS_DATA_DIR:-$HOME/atlas-data}"
CONF="$ATLAS_DATA_DIR/atlas.env"
_keep_port="${ATLAS_PORT:-}"; _keep_bind="${ATLAS_BIND_ADDR:-}"; _keep_reg="${ATLAS_ALLOW_REGISTRATION:-}"
if [ -f "$CONF" ]; then set -a; . "$CONF"; set +a; fi        # chmod 600 file written by termux_install.sh; never inside the code directory
[ -z "$_keep_port" ] || ATLAS_PORT="$_keep_port"; [ -z "$_keep_bind" ] || ATLAS_BIND_ADDR="$_keep_bind"; [ -z "$_keep_reg" ] || ATLAS_ALLOW_REGISTRATION="$_keep_reg"   # a variable set for this one command beats the file
PORT="${ATLAS_PORT:-8000}"
BIND="${ATLAS_BIND_ADDR:-127.0.0.1}"                          # 127.0.0.1 = this phone only. A Tailscale 100.x address = tailnet devices only.
export ATLAS_ALLOW_REGISTRATION="${ATLAS_ALLOW_REGISTRATION:-false}"
export DATABASE_URL="${DATABASE_URL:-sqlite:///$ATLAS_DATA_DIR/atlas.db}"
PIDFILE="$ATLAS_DATA_DIR/atlas.pid"; LOGDIR="$ATLAS_DATA_DIR/logs"; LOG="$LOGDIR/atlas.log"
PY="$ATLAS_HOME/.venv/bin/python"; [ -x "$PY" ] || PY="$(command -v python3 || command -v python || true)"
umask 077

die() { echo "ERROR: $*" >&2; exit 1; }
say() { echo "[atlas] $*"; }

# Only loopback or a Tailscale (CGNAT 100.64.0.0/10) address may be bound. 0.0.0.0, LAN and public addresses are refused.
check_bind() {
  "$PY" - "$BIND" <<'PY' || die "ATLAS_BIND_ADDR=$BIND is not allowed. Use 127.0.0.1 (this phone) or your Tailscale 100.x.y.z address. ATLAS never binds 0.0.0.0."
import ipaddress, sys
a = ipaddress.ip_address(sys.argv[1])
ok = a.is_loopback or (a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10"))
sys.exit(0 if ok else 1)
PY
  case "$BIND" in 127.*|::1) ;; *) [ "$ATLAS_ALLOW_REGISTRATION" = "false" ] || die "Registration must be disabled (ATLAS_ALLOW_REGISTRATION=false) when binding a non-loopback address." ;; esac
}

pid_alive() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null && { tr '\0' ' ' < "/proc/$(cat "$PIDFILE")/cmdline" 2>/dev/null || ps -p "$(cat "$PIDFILE")" -o args= 2>/dev/null; } | grep -q "atlas.main"; }
port_busy() { "$PY" - "$BIND" "$PORT" <<'PY'
import socket, sys
s = socket.socket(); s.settimeout(1)
sys.exit(0 if s.connect_ex((sys.argv[1], int(sys.argv[2]))) == 0 else 1)
PY
}
