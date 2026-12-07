# Doc2Sheet

Local pipeline that turns Spanish payslips (nóminas) into a reviewed, arithmetically validated Excel workbook. Runs entirely on the mini PC; no document content leaves the machine.

Full scope: [`BUILD-BRIEF.md`](BUILD-BRIEF.md). Working agreement: [`CLAUDE.md`](CLAUDE.md).

## Status

Phase 0 (platform) closed: Coolify, Postgres 17, Redis and a hello-world run on the mini. Phase 1 (synthetic payslips, rates, OCR benchmark) closed: layer-2 OCR engine is PaddleOCR PP-OCRv6 medium (see DECISIONS.md). Phase 2 (CLI: extraction, validation, Excel) closed. Phase 3 (API, queue, review web on Coolify) meets its acceptance criterion: `http://100.76.225.11`.

## Layout

```
apps/api            FastAPI API + Dramatiq worker (Phase 3)
apps/web            Next.js review UI (Phase 3)
packages/schemas    payslip schema (pydantic v2), rates, concepts, identifier check digits
packages/extraction PDF -> fields: native text layer, deskew + OCR worker client, positional extractor
packages/validation validation engine (the product): the ten §6 checks, green/amber review policy
packages/export     Excel workbook writer (the five §7 sheets)
apps/cli            `doc2sheet run` command
config/rates        contribution rates per year, with source URLs
tools/              synthetic payslip generator, ops scripts
```

## Host

- Mini PC, Ubuntu 24.04 on WSL2 with systemd. Tailscale node `claudia-bot`.
- Access is Tailscale-only. Nothing is exposed to the LAN or the internet.
- Port map: see `DECISIONS.md`.
- Coolify dashboard: `http://claudia-bot.tail2b4d3d.ts.net:8000` (tailnet only). Data in `/data/coolify`.
- Coolify project `doc2sheet` / `production`: `doc2sheet-db` (Postgres 17), `doc2sheet-redis` (Redis 7), `doc2sheet` (API, worker, web), `hello-world`. Details in `DECISIONS.md`.
- Coolify API: token at `~/.config/coolify/token` (never print it; filter responses). Base URL `http://127.0.0.1:8000/api/v1`.

## Setup / run / deploy

Python 3.12 with [uv](https://docs.astral.sh/uv/):

```bash
uv sync                      # create .venv with runtime + dev dependencies
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

Contribution rates: `config/rates/<year>.yaml`, transcribed from the BOE with the source URL inside. Verify every figure against the official text:

```bash
uv run python tools/rates/verify_rates.py config/rates/2026.yaml
```

Synthetic payslips (the only test data allowed in this repo):

```bash
uv run python -m generate_payslips --out out/synthetic --count 20 --seed 42
# out/synthetic/{native,scan,truth}/ps-NNN.*  + manifest.json  (out/ is git-ignored)
```

CLI (Phase 2): a folder of PDFs in, the reviewed workbook out. Scans need the OCR environment
(`cd tools/ocr_engines/paddle && uv sync`); `--no-ocr` processes native PDFs only.

```bash
uv run doc2sheet run ./in --out payslips.xlsx
uv run python -m generate_payslips --out out/acceptance --layouts all --plant-errors   # one planted error per check
```

Review policy (confidence threshold, required fields) is in `config/review.yaml`.

OCR benchmark (Phase 1). Each engine runs in its own uv environment under `tools/ocr_engines/<engine>/`
and writes `out/bench/engines/<engine>.json`; one shared extractor scores them all:

```bash
uv run python -m benchmark_ocr render                       # deskewed scan pages -> out/bench/pages
(cd tools/ocr_engines/sumoocr && uv run python run.py --bench ../../../out/bench)
(cd tools/ocr_engines/paddle  && uv run python run.py --bench ../../../out/bench --mode ocr)
(cd tools/ocr_engines/paddle  && uv run python run.py --bench ../../../out/bench)   # PP-StructureV3
(cd tools/ocr_engines/glm     && uv run python run.py --bench ../../../out/bench)   # ~4 min/page on CPU
uv run python -m benchmark_ocr report                       # table + out/bench/report.json
```

The generator's default batch is the four Phase 1 layouts. Two more families (`footbases`, `abbrev`) are
selected explicitly, and benchmarked in their own folders:

```bash
uv run python -m generate_payslips --out out/synthetic-new --layouts footbases,abbrev   # or --layouts all
uv run python -m benchmark_ocr render --data out/synthetic-new --bench out/bench-new
(cd tools/ocr_engines/paddle && uv run python run.py --bench ../../../out/bench-new --mode ocr)
uv run python -m benchmark_ocr report --data out/synthetic-new --bench out/bench-new
```

GLM-OCR weights are downloaded once, pinned by revision (see `tools/ocr_engines/glm/run.py`); inference
runs with `HF_HUB_OFFLINE=1`.

Review web (Phase 3): drop PDFs into a batch, review amber fields next to the page, export the workbook.
**Synthetic payslips only.** Tailscale only.

- URL: `http://100.76.225.11` (the mini's tailnet IP; type `http://` explicitly).
- `apps/api` FastAPI (`doc2sheet_api.app`), `doc2sheet_api.tasks` the Dramatiq worker on Redis, Postgres
  for batches / documents / corrections, PDFs and page images on the `doc2sheet-data` volume.
- `apps/web` Next.js 15 + Tailwind + shadcn-style components; proxies `/api/*` to the API.
- Corrections are stored as an audit trail next to the value read; corrected fields stay in the `Review` sheet.

Local run:

```bash
(cd tools/ocr_engines/paddle && uv sync)          # OCR worker environment (separate: numpy pin)
uv run uvicorn --factory doc2sheet_api.app:create_app --port 8000   # SQLite in ./data by default
uv run dramatiq doc2sheet_api.tasks --processes 1 --threads 1      # needs DOC2SHEET_REDIS_URL
cd apps/web && npm ci && API_URL=http://localhost:8000 npm run dev
cd apps/web && npm run typecheck && npm run lint && npm run build
```

Deploy: Coolify application `doc2sheet` (uuid `tibkxjzdfyq5c5ufwfnkev9o`, Docker Compose build pack,
`docker-compose.yml`, branch `main`, read-only deploy key). The mini is not reachable from GitHub, so
there is no webhook: deploy after a push with

```bash
curl -s -X POST -H "Authorization: Bearer $(cat ~/.config/coolify/token)" \
  http://127.0.0.1:8000/api/v1/applications/tibkxjzdfyq5c5ufwfnkev9o/start | jq -c '{deployment_uuid}'
```

## Backups

Scripts in `tools/ops/`, installed to `/usr/local/lib/doc2sheet-ops/` so a branch checkout never breaks the cron job:

```bash
sudo install -d /usr/local/lib/doc2sheet-ops
sudo install -m 0755 tools/ops/{backup,test_restore,lib}.sh /usr/local/lib/doc2sheet-ops/
```

- `/etc/cron.d/doc2sheet-backup` runs `backup.sh` nightly at 03:30 → `/mnt/c/Backups/doc2sheet/<timestamp>/`, log in `/var/log/doc2sheet-backup.log`, 14 days kept.
- Each run: `pg_dumpall` of every running Postgres container, per-table row counts, tar of `/data/coolify`, `SHA256SUMS`.
- Encrypted with `age` to the public key in `/etc/doc2sheet/backup-recipients.txt` (no key, no backup). The private key is only on the owner's Mac: `~/.config/doc2sheet/backup-age.key` (keep a second copy in the password manager; without it no backup can be read).
- Prove a run restores, from the Mac (the key goes over SSH stdin into RAM on the mini and is shredded after):

  ```bash
  ssh mini "bash -c \"sudo -n /usr/local/lib/doc2sheet-ops/test_restore.sh --identity-stdin\"" < ~/.config/doc2sheet/backup-age.key
  ```

  Defaults to the newest run (pass a run dir after `--identity-stdin` for another). Restores into a throwaway container of the same image, with no network, and checks the tables and the archive.
- Real restore of Coolify: decrypt with `age -d -i backup-age.key` (on the Mac or with the key in RAM), reinstall Coolify, stop it, extract `coolify-data.tar.gz` over `/data`, then pipe `pg-coolify-db.sql.gz` into `coolify-db` with `psql`, and start Coolify.

Off-machine copy (Mac, weekly pull over Tailscale):

```bash
# on the Mac
install -m 0755 tools/ops/mac/pull-backups.sh ~/bin/doc2sheet-pull-backups.sh
cp tools/ops/mac/com.doc2sheet.pull-backups.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.doc2sheet.pull-backups.plist
```
