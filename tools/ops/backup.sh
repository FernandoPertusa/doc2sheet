#!/usr/bin/env bash
# Nightly backup of the mini's platform state.
#  - pg_dumpall of every running Postgres container (Coolify's own DB and managed DBs)
#  - tar of /data/coolify (Coolify config, SSH keys, proxy, .env)
#  - a manifest with the source image and exact row counts per table, used by test_restore.sh
# Run as root. Destination defaults to /mnt/c/Backups/doc2sheet; keeps RETENTION_DAYS of runs.
set -euo pipefail

DEST_ROOT="${BACKUP_DEST:-/mnt/c/Backups/doc2sheet}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
COOLIFY_DATA="${COOLIFY_DATA:-/data/coolify}"

# shellcheck source=tools/ops/lib.sh
source "$(dirname "$(readlink -f "$0")")/lib.sh"

[[ $EUID -eq 0 ]] || { echo "must run as root" >&2; exit 1; }

stamp="$(date +%Y%m%d-%H%M%S)"
dest="$DEST_ROOT/$stamp.partial"
mkdir -p "$dest"
chmod 700 "$DEST_ROOT" "$dest" 2>/dev/null || true

log "backup start -> $DEST_ROOT/$stamp"

# Postgres containers: any running container whose image name contains "postgres".
mapfile -t pg_containers < <(docker ps --format '{{.Names}} {{.Image}}' | awk '$2 ~ /postgres/ {print $1}')

for c in "${pg_containers[@]}"; do
  image="$(docker inspect -f '{{.Config.Image}}' "$c")"
  log "dumping $c ($image)"

  # Row counts first (manifest), then the dump. The container's own POSTGRES_USER is used;
  # no credential leaves the container.
  : > "$dest/pg-$c.counts.tsv"
  for db in $(docker exec "$c" sh -c 'psql -U "$POSTGRES_USER" -d postgres -Atc "select datname from pg_database where not datistemplate"'); do
    count_rows "$c" "$db" >> "$dest/pg-$c.counts.tsv"
  done

  docker exec "$c" sh -c 'pg_dumpall -U "$POSTGRES_USER" --clean --if-exists' | gzip -6 > "$dest/pg-$c.sql.gz"
  printf '%s\t%s\n' "$c" "$image" >> "$dest/manifest.tsv"
done

log "archiving $COOLIFY_DATA"
# ssh/mux holds live SSH control sockets, which tar cannot archive and Coolify recreates.
tar -C "$(dirname "$COOLIFY_DATA")" --exclude="$(basename "$COOLIFY_DATA")/ssh/mux/*" -czf "$dest/coolify-data.tar.gz" "$(basename "$COOLIFY_DATA")"

(cd "$dest" && sha256sum -- * > SHA256SUMS)
mv "$dest" "$DEST_ROOT/$stamp"

# Retention: remove completed runs older than RETENTION_DAYS and stale partial runs.
find "$DEST_ROOT" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$RETENTION_DAYS" -print -exec rm -rf {} +

log "backup done: $(du -sh "$DEST_ROOT/$stamp" | cut -f1)"
