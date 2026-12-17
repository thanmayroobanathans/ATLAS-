#!/usr/bin/env bash
# One-time setup in Termux (from the Play-independent F-Droid/GitHub build of Termux; the Play Store build is unmaintained).
#   deploy/termux/termux_install.sh [--no-pkg] [--import FILE.json] [--boot]
#   --no-pkg   do not run `pkg` (you already installed python, or this is not Termux)
#   --import   load data exported from another ATLAS (scripts/db_tool.py export) into the new empty database, then force a new password
#   --boot     install the Termux:Boot start script (needs the Termux:Boot app, opened once)
set -euo pipefail
# shellcheck source=env.sh
. "$(dirname "${BASH_SOURCE[0]}")/env.sh"
NOPKG=0; IMPORT=""; BOOT=0
while [ $# -gt 0 ]; do case "$1" in --no-pkg) NOPKG=1;; --import) IMPORT="${2:?--import needs a file}"; shift;; --boot) BOOT=1;; *) die "unknown option $1";; esac; shift; done

if [ "$NOPKG" = 0 ]; then
  command -v pkg >/dev/null || die "pkg not found: this is not Termux. Re-run with --no-pkg if Python 3.11+ is already installed."
  say "installing system packages (python, openssl, libffi, rust+binutils for any wheel that must compile, python-cryptography)"
  pkg update -y && pkg install -y python openssl libffi rust binutils python-cryptography sqlite curl
fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || die "Python 3.11 or newer is required"

mkdir -p "$ATLAS_DATA_DIR/logs" "$ATLAS_DATA_DIR/backups"; chmod 700 "$ATLAS_DATA_DIR"
cd "$ATLAS_HOME"
if [ ! -x .venv/bin/python ]; then say "creating virtualenv (sees Termux's python-cryptography)"; "$PY" -m venv --system-site-packages .venv; fi
PY="$ATLAS_HOME/.venv/bin/python"
say "installing Python dependencies (first run can take several minutes if a package has to compile)"
"$PY" -m pip install --upgrade pip >/dev/null
"$PY" -m pip install -r requirements-termux.txt || die "pip failed. See docs/TERMUX_DEPLOYMENT.md, section 'If pip cannot build a package'."

if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || die "frontend/dist is missing and Node is not installed. Use the bundle built with the app already compiled, or: pkg install nodejs-lts"
  say "building the browser app"; (cd frontend && npm ci --no-audit --no-fund && npm run build)
fi

if [ ! -f "$CONF" ]; then
  cat > "$CONF" <<EOF
# ATLAS on this phone. Mode 600. Edit, then run termux_stop.sh && termux_start.sh.
ATLAS_BIND_ADDR=127.0.0.1
ATLAS_PORT=8000
ATLAS_ALLOW_REGISTRATION=false
ATLAS_SCHEDULER=true
EOF
  chmod 600 "$CONF"; say "wrote $CONF (private, registration disabled)"
fi

DB="$ATLAS_DATA_DIR/atlas.db"
if [ -f "$DB" ]; then say "existing database found: taking a backup before touching it"; "$PY" scripts/db_tool.py backup --dir "$ATLAS_DATA_DIR/backups"; fi
if [ -n "$IMPORT" ]; then
  [ -f "$IMPORT" ] || die "no such file: $IMPORT"
  say "importing your data (refuses if this database already has users)"; "$PY" scripts/db_tool.py import "$IMPORT"
  first="$("$PY" - <<'PY'
from sqlalchemy import select
from atlas import models as m
from atlas.db import session_scope
with session_scope() as db:
    print(db.scalar(select(m.User.email).order_by(m.User.id)) or "")
PY
)"
  [ -n "$first" ] && { say "set a NEW password for $first (the imported one is not reused):"; "$PY" scripts/set_password.py "$first"; }
else
  "$PY" -c "from atlas.migrate import run_migrations; run_migrations()"
  if [ "$("$PY" scripts/db_tool.py check 2>/dev/null | grep -c "'users'")" = 0 ]; then say "create your account (registration stays disabled afterwards):"; "$PY" scripts/create_user.py; fi
fi
chmod 600 "$DB" 2>/dev/null || true

if [ "$BOOT" = 1 ]; then
  [ -d "$HOME/.termux" ] || die "no ~/.termux directory"
  mkdir -p "$HOME/.termux/boot"
  sed "s#__ATLAS_HOME__#$ATLAS_HOME#g" deploy/termux/boot/atlas-boot.sh > "$HOME/.termux/boot/atlas-boot.sh"; chmod 700 "$HOME/.termux/boot/atlas-boot.sh"
  say "boot script installed. Install the Termux:Boot app (F-Droid), open it once, and exempt Termux from battery optimisation."
fi
say "done. Start with: deploy/termux/termux_start.sh"
