# Implementation Plan — Isolated Sandbox, Test Data & Developer Quickstart

**Feature** P2.07 · **Branch** `019-sandbox-quickstart` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Deliver a guarded `seed_sandbox` management command (requiring `MODORA_SANDBOX_ENABLED=1`), a practical `docs/developer-quickstart.md` guide aligned to `/v1/openapi.json`, and an automated `scripts/verify-sandbox-quickstart.py` smoke script exercising real PostgreSQL, Redis, Celery, and a local loopback webhook receiver with HMAC-SHA256 signature verification. Zero new migrations and zero new dependencies.

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/integrations/management/__init__.py` | Package marker. |
| `apps/integrations/management/commands/__init__.py` | Package marker. |
| `apps/integrations/management/commands/seed_sandbox.py` | Guarded CLI command creating isolated `.invalid` owner, sandbox workspace, active owner membership, scoped API credential, and optional sample event. |
| `apps/integrations/tests/test_seed_sandbox.py` | Guard failure test, isolated creation, one-time secret printing, sample event option, no impact on existing workspaces. |
| `docs/developer-quickstart.md` | Developer quickstart with runnable `curl` commands and Python HMAC-SHA256 verifier. |
| `scripts/verify-sandbox-quickstart.py` | Automated local E2E verifier with ephemeral `127.0.0.1:0` webhook receiver and cleanup. |

## Execution Order

1. Add `seed_sandbox.py` and `test_seed_sandbox.py`.
2. Write `docs/developer-quickstart.md` matching live `/v1/openapi.json` contracts.
3. Add `scripts/verify-sandbox-quickstart.py` and run verification (`gitleaks`, `ruff`, `bash scripts/verify-backend.sh`).

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Sandbox contract](contracts/sandbox.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
