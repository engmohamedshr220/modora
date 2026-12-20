# Modora Development Guide

## Prerequisites (Verified on macOS `arm64`)

- Python 3.12+, `uv`
- Node 26+, `pnpm` (or `npm`)
- Docker & Docker Compose
- CLI / quality tools: `git`, `gh`, `rg`, `fd`, `jq`, `rtk`, `code-review-graph`, `pre-commit`, `ruff`, `pytest`, `playwright`, `gitleaks`, `hadolint`, `shellcheck`, `pip-audit`

## Daily Commands

| Task | Command |
| --- | --- |
| Run all quality gates | `pre-commit run --all-files` |
| Python lint / format check | `ruff check .` / `ruff format --check .` |
| Secret scan (working tree) | `gitleaks detect --no-git --source . --redact` |
| Shell script lint | `shellcheck .agents/scripts/pre-tool-safety-guard.sh` |
| Dockerfile lint | `hadolint <Dockerfile>` |
| Python dependency audit | `pip-audit` (once Python dependencies are declared) |
| Run tests (compact) | `rtk pytest` (use `pytest -vv <path>` for full failure traces) |
| Targeted search | `rg -n <pattern>` / `fd <name>` / `jq <filter>` |

## Token-Optimized Workflow

1. Check status/diffs with `rtk git status` and `rtk git diff`.
2. Locate files with `fd` and search with `rg` (respects `.rgignore`).
3. Once application code is added, build/update the graph with `code-review-graph` MCP and inspect impact radii before editing or reviewing.
4. Load only the relevant skill in `.agents/skills/`.
5. Switch to unfiltered output whenever debugging failures.

## Phase 0 Scaffolding Checklist (Next Step — Not Yet Started)

- [ ] Confirm Python dependency lockfile (`uv init` / `pyproject.toml`) with Django, DRF, psycopg, Redis, Celery.
- [ ] Configure PostgreSQL & Redis local services via Docker Compose (`.env.example` without secrets).
- [ ] Scaffold `apps/identity`, `apps/workspaces`, and core RBAC/entitlements.
- [ ] Scaffold `frontend/` with React, TypeScript, Vite, React Query, ESLint, Prettier, and `tsc --noEmit`.
- [ ] Obtain official XCash & Easy Cash API documentation before implementing payment adapters.
