#!/usr/bin/env bash
# Start the local development PostgreSQL (port 5433). Idempotent. Dev only: trust auth on localhost.
set -e
PGBIN=/usr/lib/postgresql/16/bin; DATA=${ATLAS_PGDATA:-/home/claude/pgdata}
pg_isready -q -h 127.0.0.1 -p 5433 && { echo "postgres already up"; exit 0; }
su postgres -c "$PGBIN/pg_ctl -D $DATA -o '-p 5433 -k /tmp -c listen_addresses=127.0.0.1' -l /tmp/pg.log start" >/dev/null
for i in $(seq 20); do pg_isready -q -h 127.0.0.1 -p 5433 && { echo "postgres up"; exit 0; }; sleep 0.5; done
echo "postgres failed to start; see /tmp/pg.log" >&2; exit 1
