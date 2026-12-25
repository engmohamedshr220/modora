# Implementation Tasks — Isolated Sandbox, Test Data & Developer Quickstart

**Feature** P2.07 · **Branch** `019-sandbox-quickstart`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Sandbox contract](contracts/sandbox.md) · [Quickstart](quickstart.md)

- [X] T001 [P] [US1] Create `apps/integrations/management/commands/seed_sandbox.py` (with `__init__.py` markers) guarded by `MODORA_SANDBOX_ENABLED=1`, creating an isolated `.invalid` owner, sandbox workspace, active owner membership, scoped `ApiCredential` + lifecycle entry, and optional `--with-sample-event`. Support `--slug`, `--locale`, and `--json`. **Prerequisite** none.
- [X] T002 [P] [US2] Write `docs/developer-quickstart.md` covering all 8 sections in [contracts/sandbox.md](contracts/sandbox.md) using placeholders exclusively (no real/fake secret tokens that trip `gitleaks`). **Prerequisite** none.
- [X] T003 [US1] Add `apps/integrations/tests/test_seed_sandbox.py` verifying guard rejection, isolated creation, one-time secret stdout output, `--with-sample-event`, `--json`, and zero mutation of pre-existing workspaces. **Prerequisite** T001.
- [X] T004 [US3] Create `scripts/verify-sandbox-quickstart.py` exercising OpenAPI discovery, self-inspection, workspace settings read/update, signed webhook delivery to an ephemeral `127.0.0.1:0` HTTP receiver, HMAC-SHA256 verification, and cleanup. **Prerequisite** T001, T002.
- [X] T005 Run `uv run ruff check . && gitleaks detect --no-git --source . --redact && bash scripts/verify-backend.sh`. **Prerequisite** T003, T004.
