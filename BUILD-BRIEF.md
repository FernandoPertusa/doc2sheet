# Doc2Sheet — Build Brief

**Target machine:** the mini PC (BOSGAME P4ultra, Ryzen 7 7730U, 16 GB RAM) — Ubuntu 24.04 under WSL with systemd. Not the Mac.

**How to start:** open Claude Code **inside the mini's WSL Ubuntu**, not in Windows `cmd`. From the Mac: `ssh mini` lands in `cmd`, so run `wsl -d Ubuntu-24.04` there and start `claude` from inside Ubuntu. Then hand this file over as the first message: *"Read BUILD-BRIEF.md and start at Phase 0."*

This brief is the whole scope. It is already approved — do not re-ask for design decisions listed in §2. Stop points are marked **STOP** and only those need the owner's input.

---

## 0. What this is

A local pipeline that turns Spanish payslips (**nóminas**) into a reviewed Excel file, running entirely on the mini, with no data leaving the machine. Invoices come later and are explicitly out of scope until Phase 4.

Two things get built:

1. **Doc2Sheet** — ingest PDFs → extract fields → validate arithmetically → export `.xlsx`.
2. **Coolify** — a self-hosted PaaS on the mini that deploys Doc2Sheet (and future projects) from GitHub, replacing Vercel.

**Why payslips and not invoices:** a payslip is arithmetically self-checking. Devengos minus deducciones must equal the líquido, each Social Security deduction must equal its base times a published rate, and the IRPF amount must match the declared tipo. That means the pipeline can *prove* its own output is right instead of asking the user to trust it. No invoice offers that. This is the core product insight — the validation engine, not the OCR, is the asset.

---

## 1. Hard rules

- **Synthetic data only.** No real payslip, employee record or Wellhub file ever touches this machine, in any phase, including fixtures, tests, logs and commit history. The generator in Phase 1 exists so there is never a reason to break this rule.
- **Payroll Guardian is not replicated here.** It is Wellhub code. This pilot is a standalone service. If it works, the route is to propose it for company infrastructure, not to bring company code home.
- **Nothing exposed to the internet.** Access over Tailscale only (`mini`, `mini-ts`). No port forwarding, no public domain in the pilot.
- Never read or print `.env`, credentials or keys.
- Commits automatically, **push only when the owner asks**. Merge to `main` only with explicit OK. Branch per feature.
- Keep `README.md`, `DECISIONS.md` and `TODO.md` current in the repo as you go.
- Run tests, lint and build before calling anything done, and report the result.

---

## 2. Decisions already taken

| Question | Decision |
|---|---|
| Build order | Phase 0 first (Coolify), because Phases 2–3 deploy onto it |
| Document type | Payslips only through Phase 3. Invoices in Phase 4 |
| Exposure | Tailscale only, no public domain |
| Name / repo | `doc2sheet`, new private GitHub repo, monorepo |
| Test documents | Generated synthetically in Phase 1 |
| Review model | Confidence threshold with mandatory human review on amber. Never auto-export an unvalidated figure |
| UI language | English. Spanish only in domain field labels where the payslip term is the term (`devengos`, `líquido`) |

---

## 3. Stack

| Layer | Choice | Note |
|---|---|---|
| Host | Mini PC, Ubuntu 24.04 on WSL, systemd | already running |
| Platform | Coolify (Docker + Traefik) | GitHub deploys, Postgres in one click, HTTPS, rollback |
| Access | Tailscale | avoids WSL port forwarding entirely |
| API | Python 3.12, FastAPI | the OCR ecosystem is Python |
| Worker | Dramatiq + Redis | OCR is far too slow to run inside a request |
| DB | Postgres 17 | batches, documents, fields, corrections |
| Files | disk volume on the mini | no S3, no MinIO — nothing leaves |
| PDF text | `pypdf` + `pdfplumber` | see §4, layer 1 |
| OCR | see §4 | |
| Excel | `openpyxl` | needs fine control of sheets and number formats |
| Frontend | Next.js 15, Tailwind, shadcn/ui | dark, minimal, Vercel-like; three screens |
| Repo | monorepo: `apps/api`, `apps/web`, `packages/schemas` | |

---

## 4. Extraction architecture — a cascade, not one model

**Read this before writing extraction code.** The instinct is to send every page to a vision model. On this hardware that is 50–300× slower than it needs to be: GLM-OCR runs 1–5 minutes per page on a modest CPU, so 200 payslips becomes an overnight job instead of a coffee break. Most payslips are also *native-text PDFs straight out of a payroll system*, not scans — layer 1 alone should resolve the majority at zero cost.

**Layer 1 — native text.** If the PDF has a text layer, pull words with coordinates via `pdfplumber`. Instant and lossless. Expect this to cover most real payslips.

**Layer 2 — OCR, only for scans.** Benchmark three in Phase 1 and keep the winner:
- `SumoOCR tiny` (Docsumo, Apache-2.0) — 1.8 MB, ~3.5 pages/sec on one CPU core, retrained on business documents. The speed option.
- `PaddleOCR` with `PP-StructureV3` — ~1–1.5 s/page, native table-structure output. Likely the best fit, because a payslip *is* a table of concepts and amounts.
- `GLM-OCR` 0.9B (MIT) — strongest on tables, but 1–5 min/page on CPU. Escalation only, never the default pass.

**Layer 3 — deterministic parsing.** Cluster boxes into rows, then regex and positional rules for NIF/CIF, nº de afiliación, periodo de liquidación, concept lines, bases and totals. This layer does the real work. It is testable, reproducible and auditable, and it must stay the primary path.

**Layer 4 — LLM fallback, per field, never per document.** When layer 3 cannot map a concept line or a field is missing, ask `Granite 4.2 3B` via Ollama (~6–13 tok/s on 16 GB, no GPU) for that one field, with a forced JSON schema. Log every escalation. If this layer fires on more than ~10% of fields, layer 3 has a bug — fix layer 3 instead of leaning on the model.

Every extracted value stores its bounding box on the page. That drives the review highlight and makes each number traceable to where it was read.

---

## 5. Payslip schema

Model a Spanish payslip in `packages/schemas` as four parts:

**Header:** empresa, CIF, CCC, trabajador, NIF, nº afiliación SS, categoría, grupo de cotización, antigüedad, periodo de liquidación (from/to), días.

**Devengos** (one row each, with `kind` = salarial | no_salarial): salario base, complementos, pluses, horas extra, gratificaciones extraordinarias, salario en especie, dietas, indemnizaciones, prestaciones SS. → `total_devengado`.

**Deducciones:** contingencias comunes, desempleo, formación profesional, MEI, horas extra, retención IRPF, anticipos, productos en especie, otras. → `total_deducir`, then `liquido`.

**Bases:** base de contingencias comunes, base de contingencias profesionales (desempleo / FOGASA / FP), base de IRPF, base de horas extra, plus the declared IRPF `tipo`.

Concept names vary by employer, so map raw labels to canonical concepts through a YAML dictionary with synonyms. Never hardcode a label in Python.

---

## 6. Validation engine — build this early, it is the product

Each check returns pass / fail / not-applicable with the numbers involved. Tolerance ±0.02 € for rounding.

1. `sum(devengos) == total_devengado`
2. `sum(deducciones) == total_deducir`
3. `total_devengado - total_deducir == liquido`
4. `deduccion_contingencias_comunes == base_cc × rate_cc`
5. `deduccion_desempleo == base_cp × rate_desempleo` (rate differs for indefinido vs temporal — try both and report which matched)
6. `deduccion_fp == base_cp × rate_fp`
7. `deduccion_mei == base_cc × rate_mei`
8. `retencion_irpf == base_irpf × tipo_irpf`
9. `base_cc` within the year's minimum and maximum base for that grupo de cotización
10. días consistent with the periodo de liquidación

**Rates and bases live in `config/rates/<year>.yaml`, never in code, and never from memory.** Contribution rates and the minimum/maximum bases change every year, and the MEI rate has risen annually since 2023. In Phase 1, look up the current year's official figures from the Seguridad Social or the BOE and write them into that file with the source URL in a comment. Do not take them from an LLM, this brief included.

A document failing any check goes to review as amber. It is never exported silently with a wrong number — that single behaviour is what separates this from pasting a PDF into a chatbot.

---

## 7. Excel output

| Sheet | Contents |
|---|---|
| `Payslips` | one row per payslip: company, employee ref, NIF, period, días, total_devengado, total_deducir, liquido, base_cc, base_cp, base_irpf, tipo_irpf, source_file, page, confidence, validation_status |
| `Concepts` | one row per concept line, keyed to the payslip: canonical_concept, raw_label, kind, amount |
| `Bases` | bases and rates per payslip, with the computed-vs-declared delta for each check in §6 |
| `Review` | only the fields below threshold or failing validation: value read, corrected value, page coordinates, which check failed |
| `Run log` | engine used, seconds per page, model version, input file hash |

Amounts as real numbers with a 2-decimal format, never strings. Freeze the header row, autofilter on, column widths set.

---

## 8. Phases

### Phase 0 — Coolify on the mini
Install Docker and Coolify in the WSL Ubuntu, bring up Postgres 17 and Redis as managed services, verify access over Tailscale, deploy a hello-world from GitHub end to end.

Known risks, decide fast and do not grind:
- Coolify expects a normal systemd Linux. WSL-with-systemd works but is not a documented configuration. **If it is not up within one working session, fall back to Docker Desktop on Windows with the WSL backend, or a Hyper-V VM.** Record the choice in `DECISIONS.md`.
- WSL does not publish ports to the LAN by default. Do not fight `netsh portproxy` — expose through Tailscale and reach it by machine name.
- RAM is tight at 16 GB with OCR competing. Set per-container memory limits and keep the vision model unloaded until needed.
- Set up a cron dump of Postgres and the Coolify volumes to a separate disk. Coolify is not something to reinstall by hand.

**Acceptance:** a hello-world app deployed from GitHub, reachable over Tailscale, and a restored backup proving the dump works.

### Phase 1 — synthetic payslips, rates, benchmark
1. Build a generator producing realistic Spanish payslips as PDFs from templates: at least 4 distinct employer layouts, varying concept sets, indefinido and temporal contracts, part-time, a month with horas extra and a month with paga extra. Output native-text PDFs **and** degraded scanned versions (rotation, noise, 150 dpi) so layer 2 has something real to chew on.
2. Fill `config/rates/<year>.yaml` from official sources, with URLs.
3. Benchmark the three OCR engines over 20 generated payslips: per-field precision and seconds per page. Write the numbers into `DECISIONS.md` and pick one.

**Acceptance:** a short benchmark table and an engine chosen on evidence.

**STOP** — report the benchmark before writing the application. If per-field precision on the scanned set is under ~90%, the cascade needs rethinking, and that is worth knowing after a day rather than a week.

### Phase 2 — CLI
`doc2sheet run ./in --out payslips.xlsx`. Input folder of PDFs, output the workbook from §7. No web, no queue. This is the core: the cascade, the schema mapping, the validation engine, the Excel writer. Unit tests on the validation engine against generated payslips with deliberately broken arithmetic.

**Acceptance:** 20 generated payslips in, a correct workbook out, every §6 check exercised by a test, and every planted error caught.

### Phase 3 — API, queue, review web
FastAPI + Dramatiq + Postgres, three screens: batch list, document review (page image left, fields right, click a field to highlight its box), export button. Deployed on Coolify from GitHub. Dark and minimal, UI copy in English.

**Acceptance:** drag 20 PDFs into the browser, correct an amber field, download the workbook, and the correction is persisted and visible in the `Review` sheet.

### Phase 4 — invoices
Only after Phase 3 is working. Second schema, second Excel sheet set, same cascade and the same validation idea (base + IVA = total, NIF checksum).

---

## 9. First actions for Claude Code on the mini

1. Confirm you are in the WSL Ubuntu and not Windows (`uname -a`, expect Linux).
2. `git init` the monorepo, write `README.md`, `DECISIONS.md`, `TODO.md` seeded from this brief, commit on a `main` branch. Do not push until asked.
3. Report a short plan for Phase 0 and the `docker`/`systemctl` state you find, then start.
