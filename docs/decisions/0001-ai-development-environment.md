# ADR 0001: Portable AI Development Environment for Codex & Antigravity

- **Status:** Accepted
- **Date:** 2026-12-20

## Context

Modora is a greenfield multi-tenant modular monolith (Django/DRF/PostgreSQL/Redis/Celery + React/TS/Vite) developed with both OpenAI Codex and Google Antigravity. We need a single, low-overhead, token-efficient, and security-first development environment without duplicating instructions per tool or modifying global user configurations unnecessarily.

## Decision

1. **Shared instructions & skills:** Store persistent rules in root `AGENTS.md` and domain/workflow playbooks in `.agents/skills/` following the open `agentskills.io` specification. Reuse existing global skills instead of duplicating them.
2. **Token & context efficiency:** Use Homebrew-installed `rtk` for verbose command output compression, `rg`/`fd`/`jq` with `.rgignore` for targeted lookups, and `code-review-graph` MCP (configured locally in `.codex/config.toml` and already globally available in Antigravity) for dependency and impact analysis. Keep unfiltered CLI output as the fallback for debugging.
3. **Quality gates:** Use `pre-commit` with `repo: local` hooks wrapping verified local binaries (`gitleaks`, `ruff`, `shellcheck`, `hadolint`, and JSON/TOML syntax checks) to avoid network fetches and overlapping tools (`ruff format` replaces `black`).
4. **Safety guards:** Add a workspace-local Antigravity `PreToolUse` hook (`.agents/hooks.json` + `.agents/scripts/pre-tool-safety-guard.sh`) that denies catastrophic commands and asks confirmation on force-pushes or hard resets. Hooks never auto-push, deploy, or delete files.
5. **Deferred project-local tooling:** Defer JS/TS linters (`eslint`, `prettier`, `tsc`) and PostgreSQL MCP until the frontend scaffold and database instance exist. Do not run `rtk init -g` automatically without explicit user approval.

## Consequences

- Both Codex and Antigravity share the same `AGENTS.md`, `.agents/skills/`, and `docs/` memory.
- Environment stays minimal and free of speculative application dependencies.
- Global user configs remain untouched.
