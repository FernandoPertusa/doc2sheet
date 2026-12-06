# Shared helpers for backup.sh and test_restore.sh. Source, do not execute.
# shellcheck shell=bash

log() { printf '%s %s\n' "$(date -Is)" "$*"; }

# Prints the non-template databases of the Postgres container $1, one per line, sorted.
list_databases() {
  docker exec "$1" sh -c 'psql -U "${POSTGRES_USER:-postgres}" -d postgres -Atc "select datname from pg_database where not datistemplate order by 1"'
}

# Prints "<db>\t<schema.table>\t<rows>" for every user table of database $2 in container $1.
count_rows() {
  docker exec -i -e DB="$2" "$1" sh -c 'psql -U "${POSTGRES_USER:-postgres}" -d "$DB" -At -v ON_ERROR_STOP=1' <<'SQL'
select format('select %L || E''\t'' || %L || E''\t'' || count(*) from %I.%I',
              current_database(), schemaname || '.' || tablename, schemaname, tablename)
from pg_tables where schemaname not in ('pg_catalog', 'information_schema') order by 1
\gexec
SQL
}
