# Decisions

Short entries: date, decision, why. Decisions pre-approved in `BUILD-BRIEF.md` §2 are not repeated here.

## 2026-12-06 — Host is WSL2 Ubuntu 24.04 with native systemd

Coolify is installed directly in the WSL distro (Docker Engine from the official apt repo), not Docker Desktop. systemd is already running and the brief prefers it. Fallback if it fails within one session: Docker Desktop with WSL backend or a Hyper-V VM.

## 2026-12-06 — Monorepo initialised locally on `main`, no remote yet

Per working agreement: commit locally, push only when the owner asks.

## 2026-12-06 — Port map on the mini (Tailscale node `claudia-bot`)

| Host port | Owner | Notes |
|---|---|---|
| 22 | sshd | existing |
| 443 (tailnet IP only) | `tailscale serve` → `claudia-panel` (127.0.0.1:5005) | existing, must not be touched |
| 8000 | Coolify dashboard | installer default |
| 6001, 6002 | Coolify realtime (Soketi) | installer default |
| 80 | Coolify proxy (Traefik) `http` entrypoint | free, not used by `tailscale serve` |
| 8443 (tcp+udp) | Coolify proxy (Traefik) `https` entrypoint | remapped from 443 |
| 8080 | Traefik internal API | published by default, dashboard disabled (`api.insecure=false`) |

Why Traefik must not publish 443: Docker adds `PREROUTING -m addrtype --dst-type LOCAL -j DOCKER` DNAT rules, which match the Tailscale IP too, so a published 443 would take over `tailscale serve`'s traffic for `claudia-panel`. The remap lives in Coolify's proxy configuration (Servers → localhost → Proxy), which is the source of truth; the generated `/data/coolify/proxy/docker-compose.yml` is overwritten from it.

WSL runs in NAT mode (no `networkingMode=mirrored`), so published ports are reachable from the tailnet and from Windows localhost, not from the LAN.

## 2026-12-06 — Coolify install options

- `AUTOUPDATE=false`: the platform should not change under us unattended; upgrades are a deliberate step after a backup.
- Docker address pool `172.30.0.0/16` (size 24) instead of Coolify's default `10.0.0.0/8`, which overlaps the WSL DNS address `10.255.255.254`.
- Docker log rotation 10 MB × 3 (installer default).

## 2026-12-06 — App routing inside the tailnet: plain HTTP on Traefik :80

Apps are served at `http://claudia-bot.tail2b4d3d.ts.net` through Traefik's `http` entrypoint. Tailscale already encrypts the transport, and MagicDNS has no subdomains, so per-app hostnames would need an external wildcard DNS (sslip.io), which leaks hostnames. `tailscale serve` is left untouched.

## 2026-12-06 — Phase 0 hello-world from a public example repo

Acceptance uses `coollabsio/coolify-examples`, so nothing is pushed yet. GitHub App integration for the private `doc2sheet` repo is deferred to Phase 3.

## 2026-12-06 — Backups: `/mnt/c/Backups/doc2sheet` + weekly pull to the Mac

Nightly dumps of every Postgres container plus a tar of `/data/coolify`, 14 days kept. `/mnt/c` is a separate volume on the same NVMe: it survives a broken WSL vhdx or distro reset, not a disk failure, hence a weekly off-machine copy. The Mac pulls over Tailscale (launchd), so the mini holds no credentials to the Mac. Redis is not backed up: it only holds the job queue.

## 2026-12-06 — Backups will be encrypted with `age` before Phase 3

`/mnt/c` (drvfs) ignores Unix permissions, so the Coolify `.env` inside the nightly tar is readable from Windows. Acceptable while the platform holds only synthetic data; encryption lands before Phase 3. Owner approved.
