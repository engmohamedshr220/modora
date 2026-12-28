# Tasks: Cases and Parties (P12.01)

**Feature**: `067-cases-and-parties` | **Plan**: [plan.md](plan.md) | **Contract**: [contracts/cases.md](contracts/cases.md)

## Phase 1 — Shared P12 Platform Foundation (Blocking Prerequisite for P12.01, P12.02, P12.03)

- [x] **T001** Update `apps/workspaces/domain/entitlements.py`, `apps/workspaces/domain/permissions.py`, and `apps/workspaces/domain/audit.py` to add `LEGAL = "legal"`, the 6 `legal_*` permissions (`_STAFF_OPERATIONAL`), and all 16 P12 audit action constants and frozensets.
  - Check: `pytest apps/workspaces/tests/test_entitlement_policy.py apps/workspaces/tests/test_permissions_policy.py`.
- [x] **T002** Update `apps/workspaces/application/entitlements.py` (`require_legal_access`, `grant_legal`), `apps/workspaces/application/audit.py` (`record_legal_audit` with `_FORBIDDEN_LEGAL_AUDIT_KEYS`), and create `apps/workspaces/application/legal_members.py` (`LegalMemberInfo`, `get_active_legal_member`, `legal_member_covers_scope`).
  - Check: `ruff check apps/workspaces/`.
- [x] **T003** Update `apps/workspaces/models.py` CheckConstraints (`workspace_entitlement_valid_module_limit`, `workspace_audit_valid_action`) and create `apps/workspaces/migrations/0018_legal_entitlement_and_audit.py`.
  - Check: `python manage.py makemigrations --check --dry-run workspaces`.
- [x] **T004** Update `apps/integrations/domain/credentials.py` (6 scopes `2^34..2^39`), `apps/integrations/domain/webhooks.py` (16 event types), `apps/integrations/application/events.py` (`record_legal_case_event`, `record_legal_document_event`, `record_legal_task_event`), `apps/integrations/models.py` (`scope_mask__lte=1099511627775`), and create `apps/integrations/migrations/0021_legal_credential_scopes.py`.
  - Check: `pytest apps/integrations/tests/test_credential_policy.py`.
- [x] **T005** [P] Create `apps/customers/application/legal_customers.py` (`LegalCustomerInfo`, `get_active_legal_customer`).
  - Check: `ruff check apps/customers/application/legal_customers.py`.
- [x] **T006** [P] Update `apps/identity/api/session_transport.py` (`is_legal_path` wired into middleware, `is_identity_browser_path`, `permitted`, `csrf_failure`), `modora/settings.py` (`LegalConfig`, `LEGAL_RATE_NAMESPACE`, `LEGAL_LIMITS`, `LEGAL_DOCUMENT_STORAGE_ROOT`, `LEGAL_DOCUMENT_MAX_BYTES`), and `modora/urls.py` (`include("apps.legal.api.urls")`).
  - Check: `ruff check apps/identity/api/session_transport.py modora/settings.py modora/urls.py`.
- [x] **T007** Scaffold `apps/legal/{__init__.py,apps.py,models.py,migrations/0001_initial.py}` defining all 6 P12 models (`CaseSequence`, `Case`, `CaseParty`, `CaseDocument`, `CaseDocumentAccess`, `CaseTask`) with all CheckConstraints, UniqueConstraints, and Indexes.
  - Check: `python manage.py migrate && python manage.py makemigrations --check --dry-run`.

## Phase 2 — Shared `apps/legal` Core (`domain`, `application/ports`, `authority`, `infrastructure/rate_limit`, `api/transport`)

- [x] **T008** Create `apps/legal/domain/errors.py` and `apps/legal/domain/transitions.py` (stdlib-only case, document, and task status constants & transition guards).
  - Check: `python -c "import apps.legal.domain.transitions, apps.legal.domain.errors"`.
- [x] **T009** Create `apps/legal/application/ports.py` (`LegalSessionActor`, `LegalCredentialActor`, `LegalActorContext`, `DocumentStoragePort`, `StoredDocumentStream`, `LegalSnapshot`, `LegalPage`), `apps/legal/application/authority.py` (`LegalAuthority` with `authorize_cases`, `authorize_documents`, `authorize_tasks`), `apps/legal/infrastructure/rate_limit.py` (`LegalRateLimiter`), and `apps/legal/api/transport.py` (`PROBLEMS`, `legal_problem`, `map_legal_error`, `authenticate_legal_request`, `snapshot_response`).
  - Check: `ruff check apps/legal/`.

## Phase 3 — P12.01 Cases & Parties Implementation

- [x] **T010** Create `apps/legal/domain/case_validation.py` (stdlib-only validators for `title`, `case_type`, `summary`, `party_role`, `display_name`, `contact_email`, `contact_phone`, `If-Match` ETag parsing).
- [x] **T011** Create `apps/legal/application/case_selectors.py` (signed cursor pagination `SignedCursorCodec("legal.cases.cursor")`, `ActorScope` filtering, `get_case`, `list_cases`, `list_case_parties`) and `apps/legal/application/case_service.py` (`create_case`, `update_case`, `transition_case`, `add_party`, `update_party`, `remove_party`).
- [x] **T012** Create `apps/legal/api/case_serializers.py`, `apps/legal/api/case_views.py`, wire `apps/legal/bootstrap.py` (`case_service()`) and `apps/legal/api/urls.py` (`/v1/cases` routes).
- [x] **T013** Write unit, API, and PostgreSQL concurrency tests in `apps/legal/tests/{test_legal_domain.py,test_cases_api.py,test_cases_concurrency.py}` verifying state transitions, `ETag`/`If-Match`, `Idempotency-Key`, `ActorScope`, tenant isolation, RBAC, `ApiCredential`, PII-free audit/events, and concurrent `CaseSequence` allocation.
  - Check: `pytest apps/legal/tests/test_legal_domain.py apps/legal/tests/test_cases_api.py apps/legal/tests/test_cases_concurrency.py`.
- [x] **T014** [P] Create `frontend/src/workspaces/legalApi.ts` and `frontend/src/workspaces/WorkspaceCases.tsx` (bilingual AR/EN, RTL/LTR), and register the `legal` module panel in `frontend/src/workspaces/WorkspacePage.tsx`.
  - Check: `cd frontend && npm run typecheck && npm run lint && npm run build`.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
