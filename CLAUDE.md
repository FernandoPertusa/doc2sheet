# Doc2Sheet — working agreement

Local payslip-to-Excel pipeline running on the mini PC. Full scope in `BUILD-BRIEF.md`; read it before starting work.

## Data

- **Synthetic data only.** No real payslip, employee record or Wellhub file in this repo, its fixtures, its tests, its logs or its history. Use the generator in `tools/generate_payslips/`.
- Never read or print `.env`, credentials or keys.
- Nothing leaves this machine: no cloud OCR, no external API for document content, no telemetry.

## Git

- Branch per feature off `main`.
- Commit automatically as work completes; **never push unless asked**.
- Merge to `main` only with the owner's explicit OK.
- Keep `README.md`, `DECISIONS.md` and `TODO.md` current in the same commit as the change they describe.

## Code

- Python 3.12, `ruff` + `mypy`, `pytest`. TypeScript strict in `apps/web`.
- Tests by default, and the validation engine in `packages/validation` is the part that must be covered exhaustively.
- Before calling anything done: run tests, lint and build, and report the result.
- Prefer simple and maintainable over clever. Do not refactor code you were not asked to touch.
- Short plan before a large change. For small ones, just do it.
- Contribution rates, minimum and maximum bases, and IRPF figures live in `config/rates/<year>.yaml` with a source URL. Never hardcode them, never take them from an LLM.

## UI

Dark, minimal, Vercel-ish. UI copy in English. Spanish only where the payslip term is the term (`devengos`, `deducciones`, `líquido`, `base de cotización`).

## Reporting

Short closing messages: what was done, what is next. No preamble.
