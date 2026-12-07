#!/usr/bin/env bash
# Proves a backup run is restorable:
#  1. checksums match
#  2. each Postgres dump restores into a throwaway container of the same image,
#     and every table in the manifest exists with its row count
#  3. the /data/coolify archive extracts and holds the files needed to rebuild Coolify
# Usage: test_restore.sh --identity-stdin [backup-dir] < age-private-key
#   (backup-dir defaults to the newest run under BACKUP_DEST)
# The private key is not kept on this machine: it is read once from stdin into a root-only file in
# /dev/shm (RAM), used to decrypt into a scratch dir outside the backup volume, and both are deleted
# on exit. Run as root. Exit code 0 = restore proven.
set -euo pipefail

DEST_ROOT="${BACKUP_DEST:-/mnt/c/Backups/doc2sheet}"

# shellcheck source=tools/ops/lib.sh
source "$(dirname "$(readlink -f "$0")")/lib.sh"

[[ $EUID -eq 0 ]] || { echo "must run as root" >&2; exit 1; }

[[ "${1:-}" == "--identity-stdin" ]] || { echo "usage: $0 --identity-stdin [backup-dir] < key" >&2; exit 2; }
shift
command -v age >/dev/null || { echo "age is not installed" >&2; exit 1; }

run="${1:-$(find "$DEST_ROOT" -mindepth 1 -maxdepth 1 -type d -name '20*' ! -name '*.partial' | sort | tail -1)}"
[[ -n "$run" && -d "$run" ]] || { echo "no backup run found under $DEST_ROOT" >&2; exit 1; }
log "testing $run"

failures=0
fail() { log "FAIL: $*"; failures=$((failures + 1)); }

restore_container=""
scratch=""
plain=""
identity=""
cleanup() {
  if [[ -n "$restore_container" ]]; then docker rm -f "$restore_container" >/dev/null 2>&1 || true; fi
  if [[ -n "$scratch" ]]; then rm -rf "$scratch"; fi
  if [[ -n "$plain" ]]; then rm -rf "$plain"; fi
  if [[ -n "$identity" ]]; then shred -u "$identity" 2>/dev/null || rm -f "$identity"; fi
}
trap cleanup EXIT

# Key: stdin -> /dev/shm (RAM, root only). Never echoed.
identity="$(umask 077 && mktemp /dev/shm/doc2sheet-restore.XXXXXX)"
cat > "$identity"
grep -q '^AGE-SECRET-KEY-' "$identity" || { echo "stdin does not hold an age identity" >&2; exit 1; }
exec </dev/null  # nothing below reads the terminal; keep stdin away from docker/psql

# 1. Checksums (of the encrypted files, as stored)
(cd "$run" && sha256sum --quiet -c SHA256SUMS) || fail "checksum mismatch"

# Decrypt every *.age into a private scratch dir outside the backup volume.
plain="$(umask 077 && mktemp -d /var/tmp/doc2sheet-restore.XXXXXX)"
cp "$run/manifest.tsv" "$plain/"
for f in "$run"/*.age; do
  # Redirect, not -o: age -o creates no file for an empty plaintext (an app DB with no tables yet).
  if ! age -d -i "$identity" "$f" > "$plain/$(basename "${f%.age}")"; then
    log "RESTORE FAILED: cannot decrypt $(basename "$f") with the key given"
    exit 1
  fi
done
encrypted_ok=1
for f in "$run"/*; do
  case "$(basename "$f")" in manifest.tsv|SHA256SUMS|*.age) ;; *) encrypted_ok=0; fail "unencrypted file in backup: $(basename "$f")" ;; esac
done
[[ $encrypted_ok -eq 1 ]] && log "all data files are age-encrypted"
run_dir="$run"
run="$plain"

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
  log "RESTORE OK: $run_dir"
else
  log "RESTORE FAILED ($failures problems): $run_dir"
  exit 1
fi
