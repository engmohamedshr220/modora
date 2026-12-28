# Tasks — Billing Records, Invoices & Dues (P10.04)

**Feature**: `063-billing-records` | **Owners**: `billing-backend` (`apps/billing/**`) and `p10-frontend` (`frontend/**`)

## Phase 1 — Billing Backend (`billing-backend`)

- [x] **T001** Scaffold `apps/billing/apps.py`, `apps/billing/__init__.py`, and pure domain modules:
  - `apps/billing/domain/errors.py`: `BillingError`, `BillingRecordNotFound`, `InvalidBillingTransition`, `InvalidBillingInput`, `StaleBillingVersion`.
  - `apps/billing/domain/calculations.py`: pure integer minor-unit calculation (`calculate_line_total`, `calculate_record_totals`, `format_invoice_number`, currency validation, zero `float` usage).
  - `apps/billing/domain/transitions.py`: `RECORD_TYPES`, `BILLING_STATUSES`, `can_edit_draft`, `can_issue`, `can_void`, `next_status_after_settlement`.
  - **Check**: `python -c "import apps.billing.domain.calculations, apps.billing.domain.transitions"` succeeds without Django setup.

- [x] **T002** Create `apps/billing/models.py` (`BillingSequence`, `BillingRecord`, `BillingLineItem`) and `apps/billing/migrations/0001_initial.py`.
  - **Check**: `python manage.py makemigrations --check --dry-run`

- [x] **T003** Implement `apps/billing/application/settlement.py` exposing `PayableRecordSnapshot`, `SettlementResult`, `get_payable_snapshot`, `lock_billing_record_for_settlement`, `apply_payment_settlement`, and `apply_refund_settlement`. Verify zero imports from `apps/payments`.

- [x] **T004** Implement `apps/billing/infrastructure/rate_limit.py`, `apps/billing/application/billing_service.py` (`create_record`, `update_draft`, `issue_record`, `void_record`, `list_records`, `get_record` with `prefetch_related("line_items")` to prevent N+1), and `apps/billing/bootstrap.py`.

- [x] **T005** Implement `apps/billing/api/{errors.py, serializers.py, views.py, urls.py}` for `/v1/billing_records`, `/v1/billing_records/{id}`, `/v1/billing_records/{id}/issue`, and `/v1/billing_records/{id}/void`. Verify zero `domain`/`models` imports in `apps/billing/api/`.

- [x] **T006** Write and run billing tests:
  - `apps/billing/tests/test_domain_billing.py`
  - `apps/billing/tests/test_billing_api.py`
  - `apps/billing/tests/test_billing_concurrency.py` (`TransactionTestCase` for sequential `invoice_number` under concurrency)
  - **Check**: `pytest apps/billing/tests/`

## Phase 2 — Bilingual P10 Frontend (`p10-frontend`)

- [x] **T007** Implement `frontend/src/workspaces/billingApi.ts` and `frontend/src/workspaces/paymentsApi.ts`.
- [x] **T008** Implement `frontend/src/workspaces/WorkspaceBilling.tsx` and `frontend/src/workspaces/WorkspacePayments.tsx` (EN LTR & AR RTL, keyboard accessible, 320px/1280px responsive, owner-gated gateway config & refunds, explicit `unverified_pending_official_docs` badges for XCash/Easy Cash).
- [x] **T009** Wire P10 tabs/sections into `frontend/src/workspaces/WorkspacePage.tsx`, add P10 scopes to `WorkspaceCredentials.tsx`, add P10 event types to `WorkspaceWebhooks.tsx`, and add EN/AR strings to `frontend/src/i18n/messages.ts`.
- [x] **T010** Write Playwright tests `frontend/tests/workspace-billing-payments.spec.ts` and run `npm run lint && npm run typecheck && npm run build && npx playwright test frontend/tests/workspace-billing-payments.spec.ts`.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
- External dependency note: live XCash and Easy Cash provider adapters remain intentionally disabled pending official provider API contracts and credentials.
