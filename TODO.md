# TODO

## Phase 0 — Coolify on the mini
- [x] Docker Engine installed, enabled under systemd
- [x] Coolify installed (v4.7.10), ports chosen to avoid `tailscale serve` on 443
- [ ] Owner creates Coolify root account and completes onboarding (localhost server)
- [ ] Proxy ports set in Coolify UI (443 → 8443), then proxy started
- [ ] Postgres 17 and Redis as Coolify-managed services, with memory limits
- [ ] Coolify reachable over Tailscale
- [ ] Hello-world deployed from GitHub, reachable over Tailscale
- [x] Backup destination agreed with owner (`/mnt/c/Backups/doc2sheet` + weekly pull to the Mac)
- [x] Cron dump of Postgres + `/data/coolify`; restore tested on a real run (coolify-db, 90 tables)
- [ ] Re-run `test_restore.sh` once the Doc2Sheet Postgres 17 exists (it is picked up automatically)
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
- Backup scripts are copied to `/usr/local/lib/doc2sheet-ops/` by hand; re-copy after changing them.
