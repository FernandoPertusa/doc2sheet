#!/usr/bin/env bash
# Runs on the Mac (launchd, weekly). Pulls the mini's backups over Tailscale so a copy
# lives off the mini's NVMe. `ssh mini` lands in Windows, so the source is the Windows path.
# Only the mini → Mac direction exists in config: the mini holds no credentials to the Mac.
set -euo pipefail

HOST="${MINI_HOST:-mini}"
SRC="${MINI_BACKUP_PATH:-C:/Backups/doc2sheet}"
DEST="${MAC_BACKUP_DEST:-$HOME/Backups/doc2sheet-mini}"
KEEP_DAYS="${KEEP_DAYS:-60}"

mkdir -p "$DEST"
chmod 700 "$DEST"
echo "$(date -u +%FT%TZ) pull $HOST:$SRC -> $DEST"

# Copy only runs we do not already have (each run dir is immutable once written).
# The path is expanded locally on purpose: the remote side is cmd.exe and needs backslashes.
# shellcheck disable=SC2029
for run in $(ssh "$HOST" "dir /b \"${SRC//\//\\}\"" | tr -d '\r'); do
  case "$run" in 20*[0-9]) ;; *) continue ;; esac
  [[ -d "$DEST/$run" ]] && continue
  scp -q -r "$HOST:$SRC/$run" "$DEST/$run.partial"
  (cd "$DEST/$run.partial" && shasum -a 256 -c --quiet SHA256SUMS)
  mv "$DEST/$run.partial" "$DEST/$run"
  echo "  + $run"
done

find "$DEST" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$KEEP_DAYS" -print -exec rm -rf {} +
echo "$(date -u +%FT%TZ) done"
