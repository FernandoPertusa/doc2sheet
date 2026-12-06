# TODO

## Phase 0 — Coolify on the mini
- [x] Docker Engine installed, enabled under systemd
- [x] Coolify installed (v4.7.10), ports chosen to avoid `tailscale serve` on 443
- [x] Owner creates Coolify root account and completes onboarding (localhost server)
- [x] Proxy config set via API (443 → 8443) and started; no DNAT on 443, claudia-panel still 302
- [x] Postgres 17 (`doc2sheet-db`) and Redis 7 (`doc2sheet-redis`) via API, memory limits applied, not published
- [x] Coolify reachable over Tailscale
- [x] Hello-world deployed from GitHub (`coollabsio/coolify-examples` `/static`), 200 at `http://claudia-bot.tail2b4d3d.ts.net`
- [ ] Owner opens the hello-world from the Mac (checked from the mini only)
- [x] Backup destination agreed with owner (`/mnt/c/Backups/doc2sheet` + weekly pull to the Mac)
- [x] Cron dump of Postgres + `/data/coolify`; restore tested on a real run (coolify-db, 90 tables)
- [x] `test_restore.sh` passes with `doc2sheet-db` picked up automatically (empty DB is valid; databases are checked)
- [ ] Owner installs the Mac launchd pull job; first pull verified (untested from here: no SSH from the mini to the Mac)

## Phase 1 — synthetic payslips, rates, OCR benchmark
- [ ] Generator in `tools/generate_payslips/` (4+ layouts, native + degraded scans)
- [ ] `config/rates/<year>.yaml` from official sources, with URLs
- [ ] Benchmark SumoOCR tiny / PaddleOCR PP-StructureV3 / GLM-OCR; STOP and report

## Phase 2 — CLI
## Phase 3 — API, queue, review web
- [ ] **Before Phase 3 starts:** encrypt backup archives with `age` in `backup.sh` (public key on the mini, private key off the mini), and make `test_restore.sh` decrypt first. `/mnt/c` ignores `chmod`, so Coolify's `.env` in the tar is readable by the Windows user today.
## Phase 4 — invoices

## Tech debt
- `/mnt/c` (drvfs) ignores `chmod`: backups, including Coolify's `.env` inside the tar, are readable by the Windows user and any WSL user. Fix scheduled before Phase 3 (`age`, see above).
- Backup file names use the container name, which for Coolify-managed DBs is the resource UUID (`pg-1hms9wuhevvwjkohrdttwcyr.*` = `doc2sheet-db`). Readable enough for now; map to resource names if more DBs appear.
- Coolify's default "My first project" from onboarding is still there (empty). Not deleted: deletion needs the owner's OK.
- Backup scripts are copied to `/usr/local/lib/doc2sheet-ops/` by hand; re-copy after changing them.
