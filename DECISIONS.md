# Decisions

Short entries: date, decision, why. Decisions pre-approved in `BUILD-BRIEF.md` §2 are not repeated here.

## 2026-12-06 — Host is WSL2 Ubuntu 24.04 with native systemd

Coolify is installed directly in the WSL distro (Docker Engine from the official apt repo), not Docker Desktop. systemd is already running and the brief prefers it. Fallback if it fails within one session: Docker Desktop with WSL backend or a Hyper-V VM.

## 2026-12-06 — Monorepo initialised locally on `main`, no remote yet

Per working agreement: commit locally, push only when the owner asks.
