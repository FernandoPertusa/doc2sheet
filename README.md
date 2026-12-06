# Doc2Sheet

Local pipeline that turns Spanish payslips (nóminas) into a reviewed, arithmetically validated Excel workbook. Runs entirely on the mini PC; no document content leaves the machine.

Full scope: [`BUILD-BRIEF.md`](BUILD-BRIEF.md). Working agreement: [`CLAUDE.md`](CLAUDE.md).

## Status

Phase 0 — platform (Docker + Coolify on the mini): Coolify, Postgres 17, Redis and a hello-world are up; pending only the owner's check from the Mac and the Mac backup pull.

## Layout (planned)

```
apps/api            FastAPI + Dramatiq worker (Phase 3)
apps/web            Next.js review UI (Phase 3)
packages/schemas    payslip schema
packages/validation validation engine (the product)
config/rates        contribution rates per year, with source URLs
tools/              synthetic payslip generator, ops scripts
```

## Host

- Mini PC, Ubuntu 24.04 on WSL2 with systemd. Tailscale node `claudia-bot`.
- Access is Tailscale-only. Nothing is exposed to the LAN or the internet.
- Port map: see `DECISIONS.md`.
- Coolify dashboard: `http://claudia-bot.tail2b4d3d.ts.net:8000` (tailnet only). Data in `/data/coolify`.
- Coolify project `doc2sheet` / `production`: `doc2sheet-db` (Postgres 17), `doc2sheet-redis` (Redis 7), `hello-world`. Details in `DECISIONS.md`.
- Coolify API: token at `~/.config/coolify/token` (never print it; filter responses). Base URL `http://127.0.0.1:8000/api/v1`.

## Setup / run / deploy

To be filled in as each phase lands.

## Backups

Scripts in `tools/ops/`, installed to `/usr/local/lib/doc2sheet-ops/` so a branch checkout never breaks the cron job:

```bash
sudo install -d /usr/local/lib/doc2sheet-ops
sudo install -m 0755 tools/ops/{backup,test_restore,lib}.sh /usr/local/lib/doc2sheet-ops/
```

- `/etc/cron.d/doc2sheet-backup` runs `backup.sh` nightly at 03:30 → `/mnt/c/Backups/doc2sheet/<timestamp>/`, log in `/var/log/doc2sheet-backup.log`, 14 days kept.
- Each run: `pg_dumpall` of every running Postgres container, per-table row counts, tar of `/data/coolify`, `SHA256SUMS`.
- Prove a run restores: `sudo /usr/local/lib/doc2sheet-ops/test_restore.sh [run-dir]` (defaults to the newest). Restores into a throwaway container of the same image, with no network, and checks the tables and the archive.
- Real restore of Coolify: reinstall Coolify, stop it, extract `coolify-data.tar.gz` over `/data`, then pipe `pg-coolify-db.sql.gz` into `coolify-db` with `psql`, and start Coolify.

Off-machine copy (Mac, weekly pull over Tailscale):

```bash
# on the Mac
install -m 0755 tools/ops/mac/pull-backups.sh ~/bin/doc2sheet-pull-backups.sh
cp tools/ops/mac/com.doc2sheet.pull-backups.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.doc2sheet.pull-backups.plist
```
