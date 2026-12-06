#!/usr/bin/env bash
# Proves a backup run is restorable:
#  1. checksums match
#  2. each Postgres dump restores into a throwaway container of the same image,
#     and every table in the manifest exists with its row count
#  3. the /data/coolify archive extracts and holds the files needed to rebuild Coolify
# Usage: test_restore.sh [backup-dir]   (default: newest run under BACKUP_DEST)
# Run as root. Exit code 0 = restore proven.
set -euo pipefail

DEST_ROOT="${BACKUP_DEST:-/mnt/c/Backups/doc2sheet}"

# shellcheck source=tools/ops/lib.sh
source "$(dirname "$(readlink -f "$0")")/lib.sh"

[[ $EUID -eq 0 ]] || { echo "must run as root" >&2; exit 1; }

run="${1:-$(find "$DEST_ROOT" -mindepth 1 -maxdepth 1 -type d -name '20*' ! -name '*.partial' | sort | tail -1)}"
[[ -n "$run" && -d "$run" ]] || { echo "no backup run found under $DEST_ROOT" >&2; exit 1; }
log "testing $run"

failures=0
fail() { log "FAIL: $*"; failures=$((failures + 1)); }

restore_container=""
scratch=""
cleanup() {
  if [[ -n "$restore_container" ]]; then docker rm -f "$restore_container" >/dev/null 2>&1 || true; fi
  if [[ -n "$scratch" ]]; then rm -rf "$scratch"; fi
}
trap cleanup EXIT

# 1. Checksums
(cd "$run" && sha256sum --quiet -c SHA256SUMS) || fail "checksum mismatch"

# 2. Postgres dumps
while IFS=$'\t' read -r name image; do
  dump="$run/pg-$name.sql.gz"
  counts="$run/pg-$name.counts.tsv"
  restore_container="restore-test-$name-$$"
  log "restoring $name into $image"

  docker run -d --name "$restore_container" --network none \
    -e POSTGRES_HOST_AUTH_METHOD=trust "$image" >/dev/null
  for _ in $(seq 1 60); do
    docker exec "$restore_container" pg_isready -U postgres -q 2>/dev/null && break
    sleep 1
  done
  # The entrypoint restarts postgres once after init; wait for the final instance.
  sleep 3
  if ! docker exec "$restore_container" pg_isready -U postgres -q; then
    fail "$name: restore container not ready"
    docker rm -f "$restore_container" >/dev/null
    restore_container=""
    continue
  fi

  # Errors such as "role postgres already exists" are expected with --clean; the counts below are the check.
  psql_errors=$(gunzip -c "$dump" | docker exec -i "$restore_container" psql -U postgres -d postgres -q 2>&1 >/dev/null | grep -c ERROR || true)
  log "$name: psql reported $psql_errors errors during restore"

  # Databases: every database listed at backup time must exist after restore.
  # Runs made before the databases list existed fall back to the databases seen in the counts.
  if [[ -f "$run/pg-$name.databases.txt" ]]; then
    expected_dbs="$(sort "$run/pg-$name.databases.txt")"
  else
    expected_dbs="$(cut -f1 "$counts" | sort -u)"
  fi
  missing_dbs=$(comm -23 <(echo "$expected_dbs") <(list_databases "$restore_container" | sort) | grep -c . || true)
  log "$name: $(grep -c . <<<"$expected_dbs") databases expected, $missing_dbs missing"
  [[ -n "$expected_dbs" ]] || fail "$name: manifest lists no databases"
  [[ $missing_dbs -eq 0 ]] || fail "$name: $missing_dbs databases missing after restore"

  # Tables: a database with no tables yet is valid (e.g. a freshly created app DB).
  actual="$(cut -f1 "$counts" | sort -u | while read -r db; do count_rows "$restore_container" "$db"; done)"

  expected_tables=$(grep -c . "$counts" || true)
  missing=$(comm -23 <(cut -f1,2 "$counts" | sort) <(cut -f1,2 <<<"$actual" | sort) | wc -l)
  # Counts are taken seconds before the dump on a live DB, so small drifts are reported, not failed.
  drift=$(comm -23 <(sort "$counts") <(sort <<<"$actual") | wc -l)
  emptied=$(join -t $'\t' <(awk -F'\t' '{print $1"/"$2"\t"$3}' "$counts" | sort) \
                          <(awk -F'\t' '{print $1"/"$2"\t"$3}' <<<"$actual" | sort) |
            awk -F'\t' '$2 > 0 && $3 == 0' | wc -l)

  log "$name: $expected_tables tables expected, $missing missing, $drift with row drift, $emptied emptied"
  [[ $expected_tables -gt 0 ]] || log "$name: no user tables yet (databases checked above)"
  [[ $missing -eq 0 ]] || fail "$name: $missing tables missing after restore"
  [[ $emptied -eq 0 ]] || fail "$name: $emptied tables restored empty"

  docker rm -f "$restore_container" >/dev/null
  restore_container=""
done < "$run/manifest.tsv"

# 3. Coolify data archive
scratch="$(mktemp -d)"
tar -C "$scratch" -xzf "$run/coolify-data.tar.gz"
for f in coolify/source/.env coolify/source/docker-compose.yml coolify/source/docker-compose.prod.yml coolify/proxy/docker-compose.yml; do
  [[ -s "$scratch/$f" ]] || fail "archive missing $f"
done
[[ -n "$(find "$scratch/coolify/ssh/keys" -type f -print -quit)" ]] || fail "archive missing Coolify SSH key"

if [[ $failures -eq 0 ]]; then
  log "RESTORE OK: $run"
else
  log "RESTORE FAILED ($failures problems): $run"
  exit 1
fi
