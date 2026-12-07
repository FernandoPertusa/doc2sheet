#!/usr/bin/env bash
# Nightly backup of the mini's platform state.
#  - pg_dumpall of every running Postgres container (Coolify's own DB and managed DBs)
#  - tar of /data/coolify (Coolify config, SSH keys, proxy, .env)
#  - a manifest with the source image and exact row counts per table, used by test_restore.sh
# Run as root. Destination defaults to /mnt/c/Backups/doc2sheet; keeps RETENTION_DAYS of runs.
#
# Encryption: every file except manifest.tsv (container name + image) and SHA256SUMS is encrypted
# with age to the public key(s) in AGE_RECIPIENTS. Data is streamed through age, so no plaintext is
# ever written to the destination. The private key is not on this machine. No recipients file, no
# backup: the script refuses to fall back to plaintext.
set -euo pipefail

DEST_ROOT="${BACKUP_DEST:-/mnt/c/Backups/doc2sheet}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
COOLIFY_DATA="${COOLIFY_DATA:-/data/coolify}"
AGE_RECIPIENTS="${AGE_RECIPIENTS:-/etc/doc2sheet/backup-recipients.txt}"

# shellcheck source=tools/ops/lib.sh
source "$(dirname "$(readlink -f "$0")")/lib.sh"

[[ $EUID -eq 0 ]] || { echo "must run as root" >&2; exit 1; }
command -v age >/dev/null || { echo "age is not installed" >&2; exit 1; }
grep -q '^age1' "$AGE_RECIPIENTS" 2>/dev/null || { echo "no age recipient in $AGE_RECIPIENTS: refusing to write a plaintext backup" >&2; exit 1; }

seal() { age -R "$AGE_RECIPIENTS" -o "$1"; }  # stdin -> encrypted file $1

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
  databases="$(list_databases "$c")"
  seal "$dest/pg-$c.databases.txt.age" <<<"$databases"
  while read -r db; do
    count_rows "$c" "$db"
  done <<<"$databases" | seal "$dest/pg-$c.counts.tsv.age"

  docker exec "$c" sh -c 'pg_dumpall -U "$POSTGRES_USER" --clean --if-exists' | gzip -6 | seal "$dest/pg-$c.sql.gz.age"
  printf '%s\t%s\n' "$c" "$image" >> "$dest/manifest.tsv"
done

log "archiving $COOLIFY_DATA"
# ssh/mux holds live SSH control sockets, which tar cannot archive and Coolify recreates.
tar -C "$(dirname "$COOLIFY_DATA")" --exclude="$(basename "$COOLIFY_DATA")/ssh/mux/*" -czf - "$(basename "$COOLIFY_DATA")" \
  | seal "$dest/coolify-data.tar.gz.age"

(cd "$dest" && sha256sum -- * > SHA256SUMS)
mv "$dest" "$DEST_ROOT/$stamp"

# Retention: remove completed runs older than RETENTION_DAYS and stale partial runs.
find "$DEST_ROOT" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$RETENTION_DAYS" -print -exec rm -rf {} +

log "backup done: $(du -sh "$DEST_ROOT/$stamp" | cut -f1)"
