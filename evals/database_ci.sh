#!/usr/bin/env bash
# Run only against a disposable cluster on a private Unix socket.
set -euo pipefail
export PATH="$(pg_config --bindir):$PATH"
root="$(mktemp -d)"
trap 'pg_ctl -D "$root/data" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$root"' EXIT
initdb -D "$root/data" --auth-local=trust --auth-host=reject --no-locale -E UTF8 >/dev/null
pg_ctl -D "$root/data" -o "-h '' -k $root" -l "$root/server.log" -w start
psql -X -w -v ON_ERROR_STOP=1 -h "$root" -p 5432 -d postgres <<'SQL'
CREATE ROLE inspector LOGIN;
CREATE TABLE library(label text);
GRANT SELECT ON library TO inspector;
SQL
export SANTA_TEST_PG="$root"
python3 -m unittest discover -v -s evals
