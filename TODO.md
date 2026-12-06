# TODO

## Phase 0 — Coolify on the mini
- [x] Docker Engine installed, enabled under systemd
- [x] Coolify installed (v4.7.10), ports chosen to avoid `tailscale serve` on 443
- [ ] Owner creates Coolify root account and completes onboarding (localhost server)
- [ ] Proxy ports set in Coolify UI (443 → 8443), then proxy started
- [ ] Postgres 17 and Redis as Coolify-managed services, with memory limits
- [ ] Coolify reachable over Tailscale
- [ ] Hello-world deployed from GitHub, reachable over Tailscale
- [ ] Backup destination agreed with owner
- [ ] Cron dump of Postgres + Coolify volumes; restore tested

## Phase 1 — synthetic payslips, rates, OCR benchmark
- [ ] Generator in `tools/generate_payslips/` (4+ layouts, native + degraded scans)
- [ ] `config/rates/<year>.yaml` from official sources, with URLs
- [ ] Benchmark SumoOCR tiny / PaddleOCR PP-StructureV3 / GLM-OCR; STOP and report

## Phase 2 — CLI
## Phase 3 — API, queue, review web
## Phase 4 — invoices

## Tech debt
- (none yet)
