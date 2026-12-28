# Modora P8–P13 QA Remediation Report

**Date:** December 28, 2026  
**Final Release Decision:** **CONDITIONAL PASS** (staging and local release gates pass; live payment providers and production multi-instance infrastructure remain external prerequisites)

---

## 1. Executive Summary

All seven findings (`QA-01` through `QA-07`) identified in [QA_REPORT_P8_P13.md](QA_REPORT_P8_P13.md) have been investigated, remediated at the root cause, verified against real PostgreSQL 17.7, Redis 7.4.7, Celery/Beat, actual Nginx staging containers, and Chromium E2E tests, and reconciled across all 19 Spec Kit task files (`specs/054`–`specs/072`).

- **7 / 7 findings resolved** (`QA-01` High, `QA-02` High, `QA-03` High, `QA-04` Medium, `QA-05` Medium, `QA-06` High, `QA-07` Medium).
- **Combined backend CI gate (`bash scripts/verify-backend.sh`):** **708 Django tests** (+15 regression tests), **44 pytest policy tests**, **23 OpenAPI contract tests**, **18 staging contract tests**, **7 plan-access tests**, **0 model drift**, fresh migrations + migration check, Ruff lint/format, runtime health, and Celery worker smoke all **PASSED**.
- **Combined frontend gate:** Prettier, ESLint, TypeScript, Vite production build, and **201 Chromium E2E tests** (+ 10 live staging-only Chromium tests) **PASSED**.
- **Live Nginx staging verification (`python3 scripts/verify-staging-local.py`):** **PASSED** end-to-end, including P8 Celery Beat capacity expiry, P9 live CRM workflows, P10 sandbox checkout/overlap-block/signed-webhook, P11 menu-to-order/verified-account recovery, P12 legal case with 5 MiB encrypted upload/413-rejection/revocation/web-container-recreation persistence, and P13 live room/transfer/waitlist coordination.
- **Security & architecture gates:** `gitleaks` (0 leaks), `shellcheck` (exit 0), `git diff --check` (exit 0), and AST layer boundary scan (92 API files, 75 domain files, 0 violations) **PASSED**.

---

## 2. Repository Branch, Commit, and Working-Tree State

- **Branch:** `057-lead-capture`
- **Base Commit:** `9e1267e` (`feat: add catalog, customers, appointments, webhooks, and ops workflows`)
- **Working-Tree State:** Contains the full P8–P13 implementation (tracked changes and untracked feature modules) plus all QA remediation changes, migrations (`booking/0015`, `payments/0002`, `orders/0002`), regression tests, staging probe, and reconciled Spec Kit task files. All pre-existing unrelated user changes were preserved.

---

## 3. Original Findings, Reproduction, Root Cause, and Implemented Solutions

### QA-01 · HIGH · Staging API Routing (P10–P12 fell through to SPA HTML)

- **Reproduction Evidence:** Authenticated staging requests through Nginx to `/v1/payment_gateways`, `/v1/payments/attempts`, `/v1/billing_records`, `/v1/menu_items`, `/v1/orders`, `/v1/public/profiles/qa-check/menu`, `/v1/cases`, and `/v1/case_tasks` returned `HTTP 200 text/html` (SPA `index.html`). Inbound `/v1/payment_webhooks/...` was absent from the proxy allowlist, and Compose did not pass sandbox/encryption settings.
- **Root Cause:** `deploy/staging/nginx.conf` lacked location blocks for P10–P12 API families and had no `/v1/` catch-all rejection before `try_files $uri $uri/ /index.html`. `compose.yaml` omitted `MODORA_PAYMENTS_SANDBOX_ENABLED`, `PAYMENT_GATEWAY_SECRET_KEY`, and `LEGAL_DOCUMENT_ENCRYPTION_KEY`.
- **Implemented Solution:**
  - Added explicit Nginx proxy blocks in `deploy/staging/nginx.conf` for `/v1/(payment_gateways|payments|billing_records|menu_items|orders|cases|case_tasks|payment_webhooks)(/|$)` and `/v1/public/profiles/[a-z0-9-]{1,64}/(menu|orders(/[^/]+(/recover)?)?)$`, preserving reviewer Basic auth and stripping forwarded/auth headers cleanly.
  - Added `location /v1/ { return 404; }` before `location /` so unknown API paths never fall through to SPA HTML.
  - Passed `MODORA_PAYMENTS_SANDBOX_ENABLED`, `PAYMENT_GATEWAY_SECRET_KEY`, and `LEGAL_DOCUMENT_ENCRYPTION_KEY` via environment variables in `compose.yaml`, `compose.ci.yaml`, `compose.staging.yaml`, `.env.example`, and `scripts/verify-staging-local.py` (synthetic per-run keys, never hardcoded).
  - Added `phase_api_proxy_probe` and `tests/staging_p10_p12_probe.py` executing live P10 sandbox payment + webhook, P11 menu-to-order + account recovery, and P12 legal case + private document workflows through actual Nginx, plus Nginx route regression checks in `tests/test_staging_contract.py`.

### QA-02 · HIGH · Private Document Storage, Encryption, and Upload Infrastructure

- **Reproduction Evidence:** A 1,048,663-byte multipart upload returned `HTTP 413 text/html` from Nginx (default 1 MiB limit vs 5 MiB app limit). Invoking `LocalPrivateDocumentStorage` as UID `10001` in the runtime image raised `PermissionError` creating `/var/lib/modora`. Compose lacked a persistent volume, and stored files were plaintext.
- **Root Cause:** Nginx lacked `client_max_body_size`; `Dockerfile` did not create `/var/lib/modora/legal_documents` owned by `10001:10001`; `compose.yaml` lacked a named volume; and `LocalPrivateDocumentStorage` wrote raw plaintext bytes without encryption.
- **Implemented Solution:**
  - Configured `client_max_body_size 6m;` in `deploy/staging/nginx.conf` to accommodate the 5 MiB plaintext limit plus multipart overhead while preserving Django's 5 MiB limit (`LEGAL_DOCUMENT_MAX_BYTES`).
  - Provisioned `/var/lib/modora/legal_documents` (`0700`, `10001:10001`) in `Dockerfile` and mounted named volume `legal_documents` in `compose.yaml`, validated by `scripts/staging.py` and `scripts/check-compose-config.py`.
  - Implemented authenticated AES-256-GCM encryption in `apps/legal/infrastructure/storage.py` using the user-approved dedicated environment variable `LEGAL_DOCUMENT_ENCRYPTION_KEY` (32-byte URL-safe base64 key, versioned header `MODORA-LEGAL\x01`, random 12-byte nonce, AAD bound to version + storage key, `.enc` suffix, atomic `mkstemp` `0600` + `os.replace`, `O_NOFOLLOW`, symlink rejection, fail-closed `503` on missing/invalid/wrong key or tampered ciphertext, backward-compatible read for legacy `.bin` records).
  - Verified `5 MiB - 1`, `5 MiB`, and `5 MiB + 1` (413), missing/wrong key & tamper rejection, grant/download/revoke enforcement, and intact encrypted download across `web` container recreation (`--force-recreate`) through live Nginx.

### QA-03 · HIGH · Overlapping Payable Checkout Attempts

- **Reproduction Evidence:** Two concurrent/sequential checkout requests with different `Idempotency-Key` headers for a 25,000-minor-unit invoice both returned `201` for `25,000`, creating duplicate payable exposure.
- **Root Cause:** `PaymentService` blocked new checkouts when an `unknown` attempt existed, but did not count unexpired `pending` attempts against the outstanding payable balance.
- **Implemented Solution:**
  - Enforced PostgreSQL row-locked payable balance reservation in `apps/payments/application/payment_service.py` (with schema support in `apps/payments/migrations/0002_payment_attempt_and_refund_recovery.py`) across `pending` and `unknown` attempts, distinct idempotency keys, partial payments, and gateway switches.
  - Preserved same-key idempotent retries and kept balance reserved across elapsed checkouts until authoritative gateway failure/cancellation is established; handled late authoritative settlement and contradictory duplicate success via explicit review/refund flags without double-crediting billing records.
  - Updated `specs/060-provider-neutral-checkout/contracts/payments-checkout.md` and `modora/api/openapi.py`.

### QA-04 · MEDIUM · Expired Capacity Holds at Batch Boundaries

- **Reproduction Evidence:** An occurrence with 101 expired 1-seat holds returned `409 capacity_exhausted` for a valid 101-seat request, rolling back the 100-row expiry batch and leaving `reserved_quantity=101` and all 101 holds `held`.
- **Root Cause:** `expire_due_holds_for_occurrence` only released seats for the 100 rows transitioned in one batch, and failed admission rolled back the entire transaction including the expiry cleanup.
- **Implemented Solution:**
  - Added `capacity_released_through` watermark on `Occurrence` (`apps/booking/migrations/0015_capacity_release_watermark.py`).
  - Updated `apps/booking/application/capacity_expiry.py` to release all due capacity in bounded indexed work (`[: occurrence.reserved_quantity + 1]`) while capping per-call row state transitions to `batch_size`, preserving `capacity_released_through` so subsequent sweeps/requests never double-release seats or duplicate `capacity_booking.expired` events/audit entries.
  - Updated `apps/booking/application/capacity_bookings.py` so expired hold cleanup commits even when subsequent admission fails cleanly (while keeping the idempotency key retryable), without violating concurrency guarantees.

### QA-05 · MEDIUM · Unknown Refund Recovery

- **Reproduction Evidence:** Ambiguous provider refund outcomes persisted as `unknown` and permanently reserved refund quota with no operator endpoint or worker task to resolve them.
- **Root Cause:** Payment attempts had manual and Celery reconciliation paths, whereas refunds lacked a corresponding gateway verification and reconciliation workflow.
- **Implemented Solution:**
  - Added gateway refund-status verification port/adapter method (`verify_refund_status` in `apps/payments/domain/gateway.py` and `apps/payments/gateways/sandbox.py`, returning unsupported/unknown safely for providers without authoritative refund lookup).
  - Implemented `reconcile_refund` and `reconcile_unknown_refunds` in `apps/payments/application/refunds.py`, exposed via owner/bearer-authorized `POST /v1/payments/refunds/{id}/reconcile` (`apps/payments/api/views.py`, `apps/payments/api/urls.py`) and Celery task `payments.reconcile_unknown_refunds` (`apps/payments/tasks.py`).
  - Added operator reconciliation control in `frontend/src/workspaces/WorkspacePayments.tsx` and `frontend/src/workspaces/paymentsApi.ts`.
  - Verified unknown → confirmed (updates billing once), unknown → definitive failure (releases quota once), timeout/unsupported (preserves reservation), repeated reconciliation idempotency, and authorization/scope enforcement.

### QA-06 · HIGH · Incomplete Required CI Coverage

- **Reproduction Evidence:** `scripts/verify-backend.sh` (invoked by `.github/workflows/ci.yml`) omitted `apps.orders.tests` and `apps.legal.tests` and did not execute five pytest-style function test modules skipped by Django's `manage.py test`.
- **Root Cause:** Explicit module list in `scripts/verify-backend.sh` had not been updated when P11/P12 and pytest-style domain policy modules were added.
- **Implemented Solution:**
  - Updated `scripts/verify-backend.sh` to include `apps.orders.tests` and `apps.legal.tests` in `database-tests` (against PostgreSQL + Redis).
  - Added `phase-exit-discovery` asserting `P11ExitCheckTests` and `LegalP12ExitCheckTests` are discovered with non-zero test cases before execution.
  - Added `phase-policy-tests` executing all five pytest-style policy modules (`test_free_busy_policy.py`, `test_org_coordination_policy.py`, `test_department_provider_policy.py`, `test_follow_up_time.py`, `test_domain_gateway.py`).
  - Extended `scripts/verify-staging-local.py` with live P10–P12 staging workflows and container-recreation persistence.

### QA-07 · MEDIUM · Guest Order-Status Recovery

- **Reproduction Evidence:** When an HTTP response was lost after commit on `POST /v1/public/profiles/{slug}/orders`, same-key replay intentionally omitted `public_status_token`, leaving the customer unable to check order status.
- **Root Cause:** One-time token digests are hashed with SHA-256 (never stored in plaintext) and anonymous guests have no authenticated identity channel to authorize token rotation.
- **Implemented Solution (User-Approved Design — Verified Modora Account):**
  - Added `Order.public_account_id` with partial index `order_public_account_idx` and check constraint `order_public_account_shape` (`apps/orders/models.py`, `apps/orders/migrations/0002_order_public_account_recovery.py`).
  - Added optional `account_recovery: true` on `POST /v1/public/profiles/{slug}/orders` requiring a live, verified Modora session cookie; binds `public_account_id` to the order. On same-key replay within 30 days, rotates `public_status_token_digest` under `select_for_update()` and returns a freshly minted token (invalidating the prior token; never replaying plaintext). Anonymous guest replays continue to omit the token.
  - Added `GET /v1/public/profiles/{slug}/orders` (lists up to 25 recent recoverable orders for the signed-in verified account) and `POST /v1/public/profiles/{slug}/orders/{order_id}/recover` (rotates token and returns fresh status token, `Cache-Control: private, no-store`, anti-enumeration `404` for unknown/other-account/anonymous/expired orders, rate-limited).
  - Updated `deploy/staging/nginx.conf`, `modora/api/openapi.py`, `frontend/src/public/publicOrderApi.ts`, `frontend/src/public/PublicMenuOrder.tsx`, and bilingual EN/AR messages in `frontend/src/i18n/messages.ts`.

---

## 4. Architectural and Security Decisions

1. **Legal Document Encryption Key Management (QA-02):** Dedicated environment-provided 32-byte key (`LEGAL_DOCUMENT_ENCRYPTION_KEY`) using AES-256-GCM with per-file random 96-bit nonces and storage-key AAD. Fails closed (`503`) if missing, malformed, wrong, or tampered; never exposes plaintext bytes on disk or through public static/media routes.
2. **Guest Order-Status Recovery Channel (QA-07):** Bound to verified Modora accounts (`PlatformAccount` with active session cookie and `verified_at` DB invariant) rather than unverified phone/email or low-trust idempotency keys. Uses credential rotation (replacing SHA-256 digest) within a 30-day window with `Cache-Control: private, no-store` and `404` anti-enumeration.
3. **Payable & Refund Reservation Invariants (QA-03, QA-05):** Enforced in PostgreSQL transactions with row-level locking (`select_for_update`), never in-memory locks. Ambiguous/timed-out provider calls keep balances/quotas reserved until authoritative gateway evidence confirms or definitively fails them.
4. **Bounded Expiry Watermark (QA-04):** `Occurrence.capacity_released_through` separates O(1)-bounded seat release from bounded per-request row transitions (`batch_size=100`), preventing unbounded request-path work while guaranteeing immediate admission of overdue capacity.
5. **Strict DDD Boundaries Preserved:** Verified by automated AST scan across all 92 `apps/*/api/*.py` files and 75 `apps/*/domain/*.py` files (0 violations).

---

## 5. Key Changed Files (Remediation Scope)

- **Staging & CI Infrastructure:** `deploy/staging/nginx.conf`, `Dockerfile`, `compose.yaml`, `compose.ci.yaml`, `compose.staging.yaml`, `.env.example`, `scripts/verify-backend.sh`, `scripts/verify-staging-local.py`, `scripts/staging.py`, `scripts/check-compose-config.py`, `tests/staging_p10_p12_probe.py`, `tests/test_staging_contract.py`
- **Legal Storage (QA-02):** `modora/settings.py`, `apps/legal/bootstrap.py`, `apps/legal/domain/document_validation.py`, `apps/legal/infrastructure/storage.py`, `apps/legal/tests/test_cases_api.py`, `apps/legal/tests/test_documents_api.py`, `apps/legal/tests/test_documents_security.py`, `apps/legal/tests/test_legal_domain.py`
- **Payments & Refunds (QA-03, QA-05):** `apps/payments/models.py`, `apps/payments/migrations/0002_payment_attempt_and_refund_recovery.py`, `apps/payments/domain/gateway.py`, `apps/payments/domain/transitions.py`, `apps/payments/gateways/sandbox.py`, `apps/payments/application/payment_service.py`, `apps/payments/application/refunds.py`, `apps/payments/application/webhooks.py`, `apps/payments/api/views.py`, `apps/payments/api/urls.py`, `apps/payments/tasks.py`, `apps/payments/tests/test_p10_concurrency_and_exit.py`, `apps/payments/tests/test_refunds_api.py`, `apps/payments/tests/test_webhooks_and_reconciliation.py`, `frontend/src/workspaces/paymentsApi.ts`, `frontend/src/workspaces/WorkspacePayments.tsx`, `frontend/tests/workspace-billing-payments.spec.ts`
- **Capacity Holds (QA-04):** `apps/booking/models.py`, `apps/booking/migrations/0015_capacity_release_watermark.py`, `apps/booking/application/capacity_expiry.py`, `apps/booking/application/capacity_bookings.py`, `apps/booking/tests/test_capacity_bookings.py`, `apps/booking/tests/test_capacity_hold_lifecycle_concurrency.py`
- **Orders Recovery (QA-07):** `apps/orders/models.py`, `apps/orders/migrations/0002_order_public_account_recovery.py`, `apps/orders/domain/order_pricing.py`, `apps/orders/application/order_service.py`, `apps/orders/application/order_selectors.py`, `apps/orders/api/public_order_views.py`, `apps/orders/api/urls.py`, `apps/orders/tests/test_p11_exit_check.py`, `frontend/src/public/publicOrderApi.ts`, `frontend/src/public/PublicMenuOrder.tsx`, `frontend/src/i18n/messages.ts`, `frontend/tests/workspace-menu-orders.spec.ts`
- **Contracts & Docs:** `modora/api/openapi.py`, `tests/test_openapi_contract.py`, `specs/054`–`072/tasks.md`, `specs/056`, `specs/060`, `specs/062`, `specs/068`, `docs/roadmap.md`, `docs/project-status.md`, `QA_REMEDIATION_P8_P13_REPORT.md`

---

## 6. Before-and-After Behavior Summary

| Finding | Before Remediation | After Remediation |
| --- | --- | --- |
| **QA-01** | P10–P12 API paths returned `200 text/html` (SPA fallback); webhooks unrouted; sandbox/encryption env vars missing. | Explicit Nginx routes return Django JSON/problem JSON behind reviewer auth; unknown `/v1/` returns `404`; live P10–P12 workflows pass through Nginx. |
| **QA-02** | 1 MiB Nginx 413 HTML error; `PermissionError` for UID 10001; ephemeral plaintext files. | `client_max_body_size 6m`; persistent `legal_documents` volume owned by `10001:10001`; AES-256-GCM encryption; `5 MiB - 1` upload/download survives `web` container recreation; `5 MiB + 1` returns `413`. |
| **QA-03** | Two different idempotency keys created two `201` full-balance pending checkouts on the same invoice. | Pending and unknown attempts reserve payable balance under PostgreSQL row locks; overlapping full-balance attempts return `409`; partial payments, retries, expiry, gateway switch, and late settlement handled safely. |
| **QA-04** | 101 expired holds caused `409 capacity_exhausted` and rolled back expiry cleanup. | Watermark releases all overdue seats in bounded work; 0/1/99/100/101+ holds admit immediately; failed admission commits expiry cleanup; audit/events fire once. |
| **QA-05** | `unknown` refunds permanently locked refund quota with no reconciliation endpoint or task. | Authorized `POST /v1/payments/refunds/{id}/reconcile` and Celery `payments.reconcile_unknown_refunds` finalize confirmed refunds once, release quota only on definitive failure, and preserve quota on ambiguity/timeout. |
| **QA-06** | `verify-backend.sh` skipped `apps.orders.tests`, `apps.legal.tests`, and 5 pytest policy suites. | Required CI gate runs Orders, Legal, explicit P11/P12 exit discovery assertions, and all 5 pytest policy modules against PostgreSQL + Redis. |
| **QA-07** | Lost HTTP response after commit left customer with no way to check order status. | Verified Modora account binds `account_recovery: true`; same-key replay and `POST .../recover` rotate SHA-256 status token without replaying plaintext; anonymous privacy preserved. |

---

## 7. Exact Validation Commands and Actual Execution Results

| Command | Actual Result |
| --- | --- |
| `bash scripts/verify-backend.sh` | **PASSED (exit 0, 6m19s)**: `ruff-check` (All checks passed), `ruff-format` (684 files formatted), `staging-contract-tests` (**18 passed** in 0.12s), `openapi-contract-tests` (**23 passed** in 2.01s; 183 paths, 242 ops), `model-drift` (No changes detected), `migrate` & `migration-check` (passed), `phase-exit-discovery` (passed), `database-tests` (**708 Django tests passed** in 296.118s on PostgreSQL 17.7 + Redis 7.4.7), `phase-policy-tests` (**44 passed** in 0.12s), `plan-access-tests` (**7 passed** in 6.92s), `runtime` + `health` + `worker` probe (passed). |
| `python3 scripts/verify-staging-local.py` | **PASSED (exit 0, 2m20s)**: compose config & rejection checks, failed migration startup protection, health & worker smoke, P10–P12 Nginx proxy probe, live Playwright shell + CRM (P9) + scheduling + org coordination (P13), Celery Beat capacity expiry (P8), live P10 sandbox checkout/overlap-409/signed-webhook, live P11 menu-to-order/account-recovery/rotation, live P12 5 MiB - 1 encrypted upload/5 MiB + 1 413/grant/revoke/web-container-recreation download. |
| `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` | **PASSED (exit 0, 17s)**: Prettier clean, ESLint 0 errors, `tsc --noEmit` 0 errors, Vite build succeeded (`dist/` built in 135ms). |
| `cd frontend && npm run test:e2e -- --workers=4` | **PASSED (exit 0, 29.5s)**: **201 passed, 10 skipped** (the 10 staging-only live tests passed inside `verify-staging-local.py`). |
| `docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.24.3 detect --no-git --source /repo --redact` | **PASSED (exit 0)**: scanned 20.76 MB, **0 leaks found**. |
| `docker run --rm -v "$PWD:/mnt:ro" -w /mnt koalaman/shellcheck:v0.10.0 -x scripts/*.sh` | **PASSED (exit 0)**. |
| `git diff --check` | **PASSED (exit 0)**. |
| Python AST layer boundary scan (`apps/*/api/*.py`, `apps/*/domain/*.py`) | **PASSED (exit 0)**: 92 API files, 75 domain files, **0 violations**. |

---

## 8. Updated Spec Kit Task Completion Statistics (Specs 054–072)

All 19 task files were audited against implemented code and verified passing test suites; 18 missing checkbox markers in `specs/064–066` were normalized without altering task meaning.

| Phase | Specs | Tasks Before | Tasks After | Status |
| --- | --- | --- | --- | --- |
| **P8 · Capacity** | `054`, `055`, `056` | 0 / 45 checked | **45 / 45 checked** | Verified (PostgreSQL concurrency + Beat expiry + E2E) |
| **P9 · Sales** | `057`, `058`, `059` | 75 / 75 checked | **75 / 75 checked** | Verified (PostgreSQL + live staging CRM E2E) |
| **P10 · Payments & Billing** | `060`, `061`, `062`, `063` | 0 / 31 checked | **31 / 31 checked** | Verified (sandbox PostgreSQL + live staging webhook + E2E; live XCash/Easy Cash gated externally) |
| **P11 · Menus & Orders** | `064`, `065`, `066` | 0 / 18 (missing checkboxes) | **18 / 18 checked** | Verified (PostgreSQL + live staging + QA-07 recovery + E2E) |
| **P12 · Legal Cases & Docs** | `067`, `068`, `069` | 0 / 30 checked | **30 / 30 checked** | Verified (PostgreSQL + live staging 5 MiB encrypted + container recreation + E2E) |
| **P13 · Org Scheduling** | `070`, `071`, `072` | 14 / 39 checked | **39 / 39 checked** | Verified (PostgreSQL + live staging E2E) |
| **Total (19 specs)** | `054`–`072` | 89 / 238 checked (18 unnormalized) | **238 / 238 checked** | All local/staging tasks verified |

---

## 9. Remaining Risks, External Dependencies, and Recommendations

1. **Live Payment Gateways (External Dependency):** `XCashAdapter` and `EasyCashAdapter` remain intentionally disabled fail-closed stubs pending official provider API contracts, sandbox/production credentials, and live certification. Do not enable live payment collection until provider integration and live webhook/refund verification are completed.
2. **Multi-Instance Document Durability:** `LocalPrivateDocumentStorage` uses a Docker named volume on a single host. Before horizontal multi-node scaling of `web` containers, migrate the storage adapter behind `DocumentStoragePort` to encrypted shared object storage (e.g., S3-compatible bucket with KMS/CSE) without changing application/API contracts.
3. **Key Rotation Procedure:** `LEGAL_DOCUMENT_ENCRYPTION_KEY` currently supports one active key. Before production key rotation, add multi-key versioned decryption (key ID in file header) and an offline re-encryption command.
4. **Additional Production Hardening:** Execute a dedicated cross-worker Redis rate-limit load test, high-volume PostgreSQL `EXPLAIN ANALYZE` latency benchmarks, and non-Chromium browser verification (Safari/WebKit and Firefox, especially RTL mobile viewports) prior to public production launch.

---

## 10. Final Release Decision

**CONDITIONAL PASS.**

All seven QA findings (`QA-01` through `QA-07`) are resolved with automated regression coverage, live Nginx staging verification, and zero regressions across 708 Django PostgreSQL/Redis tests, 44 policy tests, 23 OpenAPI tests, 18 staging contract tests, 7 plan-access tests, and 201+10 Chromium E2E tests. The branch is ready for staging promotion and merge review, subject to keeping live XCash/Easy Cash providers disabled until external provider certification and production multi-instance storage/key-rotation prerequisites are satisfied.
