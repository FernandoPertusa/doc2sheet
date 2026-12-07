# TODO

## Phase 0 — Coolify on the mini (closed 2026-12-06)
- [x] Docker Engine installed, enabled under systemd
- [x] Coolify installed (v4.7.10), ports chosen to avoid `tailscale serve` on 443
- [x] Owner creates Coolify root account and completes onboarding (localhost server)
- [x] Proxy config set via API (443 → 8443) and started; no DNAT on 443, claudia-panel still 302
- [x] Postgres 17 (`doc2sheet-db`) and Redis 7 (`doc2sheet-redis`) via API, memory limits applied, not published
- [x] Coolify reachable over Tailscale
- [x] Hello-world deployed from GitHub (`coollabsio/coolify-examples` `/static`), 200 at `http://claudia-bot.tail2b4d3d.ts.net`
- [x] Owner opened the hello-world from the Mac (browsers may force https: type `http://` explicitly)
- [x] Backup destination agreed with owner (`/mnt/c/Backups/doc2sheet` + weekly pull to the Mac)
- [x] Cron dump of Postgres + `/data/coolify`; restore tested on a real run (coolify-db, 90 tables)
- [x] `test_restore.sh` passes with `doc2sheet-db` picked up automatically (empty DB is valid; databases are checked)
- [ ] Owner installs the Mac launchd pull job; first pull verified (untested from here: no SSH from the mini to the Mac)

## Phase 1 — synthetic payslips, rates, OCR benchmark
- [x] Generator in `tools/generate_payslips/`: 4 layouts (classic, columns, compact, coded), indefinido/temporal, part time, horas extra, paga extra; native + degraded scans (150 dpi, ±2°, noise, blur, JPEG); ground truth JSON; §6 arithmetic self-checked before writing
- [ ] Generator models groups 1-7 (monthly) only; daily groups 8-11 and partial months are covered by validation unit tests, not generated
- [x] `config/rates/2026.yaml` from Orden PJC/297/2026 (BOE-A-2026-7296); 42 figures verified verbatim by `tools/rates/verify_rates.py`
- [ ] SMI 2026 (for the AT/EP minimum, art. 2.2) is set by a separate Real Decreto: add with its own BOE source if the generator or a check needs it
- [ ] `config/rates/2027.yaml` once the 2027 order is published in the BOE
- [x] Benchmark native path, SumoOCR tiny, PaddleOCR (PP-OCRv6 medium and PP-StructureV3): interim table in DECISIONS.md
- [x] GLM-OCR on all 20 pages; final table and engine choice (PP-OCRv6 medium) in DECISIONS.md
- [ ] Measure the real native/scan share on the owner's own files (decides how much OCR speed matters)
- [ ] Optional cascade SumoOCR → PP-OCRv6 medium fallback, triggered by failed §6 checks (after Phase 2)

## Next, in this order (owner request 2026-12-06)
- [x] Preview page on branch `feat/preview-ui` (`apps/preview`), running as `doc2sheet-preview.service` at `http://claudia-bot.tail2b4d3d.ts.net:8090`
- [ ] Multi-page PDFs (only page 1 is read today)
- [x] Preview never logs extracted content (parsers silenced, exceptions reduced to type, worker stderr dropped; canary tests)
- [x] Generator families `footbases` (employer bases table repeating deduction labels) and `abbrev` (truncated labels); extractor bases-table zone and abbreviations; benchmark on the new families in DECISIONS.md
- [x] Amount columns counted per section (abbrev native 93.9% -> 100%)
- [x] Phase 2: schema, validation engine with the 10 checks of §6, Excel exporter, CLI; preview shows green/amber per field and the ten checks

## Phase 2 — CLI (acceptance met 2026-12-07)
- [x] `doc2sheet run ./in --out x.xlsx`; 20 in, correct workbook out; each check tested; all planted errors caught (native and scans)
- [ ] Company name is not extracted: `company` column holds the CIF
- [ ] Multi-page PDFs: page 1 only (also in the preview)
- [ ] Generator daily groups (8-11) and partial months: check 9/10 cover them in unit tests only
- [ ] Horas extra cotización and solidaridad are not checked (not in §6)
## Phase 3 — API, queue, review web (acceptance met 2026-12-07)
- [x] FastAPI + Dramatiq worker on Redis + Postgres; batches, documents, corrections; workbook export with corrections in Review
- [x] Next.js 15 review web: batch list with drag-and-drop, batch detail, document review with box highlight and correction
- [x] Deployed on Coolify from the private GitHub repo (deploy key), `http://100.76.225.11`, Tailscale only
- [x] Provisional preview retired (code removed, service stopped and disabled)
- [ ] Owner decision: stop or delete the Phase 0 `hello-world` so doc2sheet can take `http://claudia-bot.tail2b4d3d.ts.net`
- [ ] Owner decision: delete `/etc/systemd/system/doc2sheet-preview.service` (disabled, outside the repo)
- [ ] Extractor: in the footbases scan `ps-017` OCR put the TIPO % value (23.60) into base_cc and missed tipo_irpf; caught by checks 4/7/9, but layer 3 should not pick a rate column for a base
- [ ] Back up the `doc2sheet-data` volume (uploaded PDFs, page images): backup.sh covers Postgres and /data/coolify only
- [ ] Batch page: per-file upload errors are lost when the page navigates after a partial failure
- [ ] Documents left `processing` by a worker crash are not re-queued
- [x] Backups encrypted with `age` (public key on the mini, private key on the owner's Mac); `test_restore.sh --identity-stdin` decrypts first; real run restored OK 2026-12-07
- [ ] Owner: copy `~/.config/doc2sheet/backup-age.key` to the password manager (only copy today)
- [ ] Owner decision: delete the four plaintext runs from before encryption (`/mnt/c/Backups/doc2sheet/20261206-*`, `20261207-033001`); they hold Coolify's `.env` readable from Windows
## Phase 4 — invoices

## Tech debt
- The review web cannot tell a real document from a synthetic one; it only says "synthetic data only" at each upload point. A real payslip was uploaded once (2026-12-07) and deleted.
- `/mnt/c` (drvfs) ignores `chmod`: runs from 2026-12-07 12:11 on are encrypted; older plaintext runs remain until the owner decides (see above) or retention removes them (14 days).
- Backup file names use the container name, which for Coolify-managed DBs is the resource UUID (`pg-1hms9wuhevvwjkohrdttwcyr.*` = `doc2sheet-db`). Readable enough for now; map to resource names if more DBs appear.
- Backup scripts are copied to `/usr/local/lib/doc2sheet-ops/` by hand; re-copy after changing them.
- No authentication on the review web (Tailscale only). Needed before sharing tailnet access.
- Schema by `create_all`; add Alembic at the first schema change.
- Extractor unit tests still live in `tools/benchmark_ocr/tests/test_extract.py` (they use the benchmark scorer for the native regression test); move the pure extractor tests to `packages/extraction` when Phase 2 touches them.
