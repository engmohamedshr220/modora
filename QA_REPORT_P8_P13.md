# Modora senior QA report · P8–P13

**Reviewed December 28, 2026 · release decision: hold.** The standard workflows have substantial automated coverage. The current staging configuration blocks Payments, Orders, and Legal. Two additional probes exposed a false capacity rejection in P8 and duplicate payable checkout attempts in P10.

**Reviewed snapshot.** Branch `057-lead-capture`, base commit `9e1267e`, including the existing tracked changes and untracked implementation files in the working tree. This was a local review of that working tree. The 19 Spec Kit task files for specs 054–072, current implementation, and relevant tests were reviewed against the [roadmap](docs/roadmap.md) and [Modora acceptance matrix](.agents/skills/modora-testing-qa/references/mandatory-test-matrix.md). Tests used synthetic data and isolated local services.

## Findings

### QA-01 · High · P10–P12 API requests fall through to the staging frontend

**Reproduced on disposable Nginx staging.** Authenticated staging requests to `/v1/payment_gateways`, `/v1/payments/attempts`, `/v1/billing_records`, `/v1/menu_items`, `/v1/orders`, `/v1/public/profiles/qa-check/menu`, `/v1/cases`, and `/v1/case_tasks` all returned **HTTP 200 `text/html`**. The P8, P9, and P13 controls returned Django problem JSON. The Payments, Orders, and Legal UI can render while its API calls receive the SPA document. The inbound payment webhook family is also absent from the staging allowlist by inspection.

**Acceptance for closure.** Route the intended API families through the staging proxy and preserve reviewer authentication and the approved integration access policy. Assert JSON responses through Nginx, including expected error responses. Add live operator tests for a sandbox payment, a menu-to-order lifecycle, and a case with a private upload. Include webhook routing in the sandbox verification. Supply the sandbox toggle and a synthetic gateway encryption key to the disposable staging containers. The shipped Compose configuration does not pass those settings through. [Nginx routing](deploy/staging/nginx.conf#L120) · [staging validation](scripts/verify-staging-local.py#L438) · [Compose environment](compose.yaml#L1) · [payment settings](modora/settings.py#L329).

### QA-02 · High · P12 supported document uploads fail in the default stack

**Reproduced twice, at different layers.** A 1,048,663-byte synthetic multipart request to the case document URL returned **HTTP 413 `text/html`** at Nginx. The Django configuration allows files up to **5 MiB**. A separate invocation of the production-image storage adapter with a valid generated key, running as UID 10001, raised **`PermissionError`** when creating `/var/lib/modora`. The shipped Compose files provide no durable volume for private document bytes. Legal API tests supply a writable temporary directory, so passing them does not cover the shipped configuration.

**Acceptance for closure.** Provision a writable private storage volume and set a proxy body limit that accommodates multipart overhead while preserving the application file limit. Through staging, prove upload and download just below the limit, controlled rejection above it, access revocation, and download after recreating the web container. [Application settings](modora/settings.py#L365) · [storage adapter](apps/legal/infrastructure/storage.py#L20) · [runtime image](Dockerfile#L18) · [Compose](compose.yaml#L46) · [test fixture](apps/legal/tests/test_cases_api.py#L35).

### QA-03 · High before enabling live payments · P10 permits overlapping full-balance checkouts

**Reproduced against PostgreSQL with the sandbox adapter.** For one issued invoice of 25,000 minor units, two authorized checkout calls using different idempotency keys each returned **201**, each for **25,000**, with distinct pending attempt IDs. The same-key retry behavior is covered by the existing suite. The reservation path blocks an existing `unknown` attempt and allows another attempt while the first is `pending`. This creates a provider-dependent double-charge risk if both checkout sessions can complete. The probe created pending sandbox attempts. No customer funds moved.

**Acceptance for closure.** Define how unexpired pending checkouts reserve the payable balance, including partial payment, expiry, retry, and gateway changes. Add a PostgreSQL test with different keys and a settlement test proving the agreed behavior. [Checkout reservation](apps/payments/application/payment_service.py#L217) · [P10.01 contract](specs/060-provider-neutral-checkout/spec.md).

### QA-04 · Medium · P8 rejects available capacity when expired holds exceed the lazy batch

**Reproduced against PostgreSQL.** An occurrence with 101 one-seat holds, all past expiry, returned **409 `capacity_exhausted`** for a valid 101-seat request. After the response, `reserved_quantity` was still 101 and all 101 expired holds were still stored as `held`. The write processes one 100-row expiry batch. The remaining row blocks admission and the transaction rolls the expiry work back. The periodic sweep can clear the backlog, but lazy expiry promises immediate availability for a valid request when only expired holds occupy the seats.

**Acceptance for closure.** Keep expiry work bounded and ensure admission accounts for overdue holds. Cover 99, 100, and 101 overdue rows, with valid new demand and concurrent confirmations. Verify counters and event/audit exactly-once behavior. [Expiry batch](apps/booking/application/capacity_expiry.py#L32) · [capacity admission](apps/booking/application/capacity_bookings.py#L442) · [P8.03 contract](specs/056-capacity-hold-lifecycle/spec.md#L55).

### QA-05 · Medium · P10 reserves refund capacity on ambiguity without an operator recovery path

**Source review backed by the refund API test.** The refund service persists an ambiguous provider outcome as `unknown` and counts it against the refundable amount. The suite explicitly verifies the quota stays reserved. The payment recovery endpoints and Celery job reconcile payment attempts. There is no corresponding refund transition exposed to an operator or worker. A timeout or ambiguous provider error can therefore leave the amount reserved indefinitely, while the operator cannot finalize the refund outcome from the documented API.

**Acceptance for closure.** Provide a permissions-checked and audited resolution path using authoritative evidence from the original gateway. Verify that confirmed refunds update billing once, definitive failures release the reservation once, and unresolved refunds keep their reserved amount. [Refund handling](apps/payments/application/refunds.py#L262) · [refund quota test](apps/payments/tests/test_refunds_api.py#L247) · [payment routes](apps/payments/api/urls.py) · [reconciliation task](apps/payments/tasks.py).

### QA-06 · High · Required CI omits Orders and Legal database suites

**Confirmed from the CI entry point.** GitHub Actions runs `scripts/verify-backend.sh`. Its explicit Django test list omits both `apps.orders.tests` and `apps.legal.tests`, including the P11 and P12 exit checks. The browser suite's mocked APIs cannot catch regressions in order snapshots, private document authorization, or database contention. The same Django runner also skips pytest-style function tests, such as the P10 gateway policy tests and P13 organization policy tests. This audit ran those five relevant pure-policy files separately.

**Acceptance for closure.** Include Orders and Legal in the required database job, add a pytest policy step, and assert that CI executes the P11 and P12 exit tests. [CI workflow](.github/workflows/ci.yml#L45) · [backend test command](scripts/verify-backend.sh#L93) · [P11 exit test](apps/orders/tests/test_p11_exit_check.py) · [P12 exit test](apps/legal/tests/test_p12_exit_check.py).

### QA-07 · Medium · P11 can confirm an order after a lost response while leaving the guest unable to check status

**Established by the implemented contract and existing exit test.** When the first response is lost after commit, the same-key retry returns the existing order and intentionally omits the one-time status token. The browser displays the order confirmation and a replay notice. Without a previously copied token, the guest cannot use the status lookup. This is a product trade-off in the current one-time token design. Replaying the original plaintext token would weaken that design.

**Acceptance for closure.** Decide whether this recovery limit is acceptable for guests. If status recovery is required, define a customer-bound method that preserves privacy and add a browser test that drops the first successful response. [P11 replay assertion](apps/orders/tests/test_p11_exit_check.py#L150) · [token issuance](apps/orders/application/order_service.py#L548) · [browser confirmation](frontend/src/public/PublicMenuOrder.tsx#L327).

## Acceptance by phase

| Phase | Tasks and workflow reviewed | QA assessment |
| --- | --- | --- |
| P8 · Capacity | [054 occurrences](specs/054-capacity-occurrences/tasks.md), [055 holds](specs/055-capacity-holds/tasks.md), [056 lifecycle](specs/056-capacity-hold-lifecycle/tasks.md). Occurrence management, scoped admission, final-seat contention, same-key replay, confirm/cancel/expiry, and bilingual controls. | [P8 exit workflow](apps/booking/tests/test_p8_exit_check.py), PostgreSQL hold races, and live Celery expiry are covered. QA-04 leaves large-batch admission open. |
| P9 · Sales | [057 leads](specs/057-lead-capture/tasks.md), [058 deals](specs/058-deal-pipeline/tasks.md), [059 follow-ups](specs/059-sales-follow-ups/tasks.md). Lead capture and handoff, deal conversion and pipeline movement, follow-up assignment and completion, and workspace-scoped activity. | Live CRM browser flows passed, including lead → deal → follow-up handoff and completion. No release blocker identified in the exercised P9 workflows. |
| P10 · Payments and billing | [060 checkout](specs/060-provider-neutral-checkout/tasks.md), [061 callbacks](specs/061-payment-callbacks-reconciliation/tasks.md), [062 refunds](specs/062-payment-refunds/tasks.md), [063 billing](specs/063-billing-records/tasks.md). Sandbox checkout, callback validation/deduplication, void protection, refunds, billing numbering, and bilingual operator UI. | Local [sandbox exit and races](apps/payments/tests/test_p10_concurrency_and_exit.py) cover core invariants. QA-01, QA-03, and QA-05 block live payment sign-off. XCash and Easy Cash remain intentionally disabled in this implementation pending official provider contracts. |
| P11 · Menus and orders | [064 menus](specs/064-menu-items-availability/tasks.md), [065 order submission](specs/065-order-submission-snapshots/tasks.md), [066 processing](specs/066-order-processing-completion/tasks.md). Publish and availability, integer snapshots, duplicate submission, operator transitions, and private status lookup. | [P11 exit workflow](apps/orders/tests/test_p11_exit_check.py) and mocked Chromium workflows cover the core flow. QA-01 and QA-06 block staging and CI sign-off. QA-07 needs a product decision. |
| P12 · Cases and documents | [067 cases](specs/067-cases-and-parties/tasks.md), [068 private documents](specs/068-private-documents/tasks.md), [069 case tasks](specs/069-case-tasks-deadlines/tasks.md). Case/party lifecycle, restricted access and revocation, deadline queue, and PII-free events. | The [P12 exit workflow](apps/legal/tests/test_p12_exit_check.py) exercises a grant/download/revoke and task completion with temporary storage. QA-01, QA-02, and QA-06 block deployment sign-off. |
| P13 · Organization scheduling | [070 department providers](specs/070-department-provider-assignments/tasks.md), [071 free/busy](specs/071-cross-workspace-free-busy/tasks.md), [072 room/transfer/waitlist](specs/072-rooms-transfers-waitlists/tasks.md). Scoped provider assignment, grant lifecycle, opaque busy intervals, and atomic transfer/promotion. | Live room/transfer/waitlist browser flow passed. The [P13 exit suite](apps/booking/tests/test_p13_exit_check.py) covers simultaneous claims, failed transfers retaining the original reservation, and visibility around revocation. No release blocker identified in the exercised P13 workflows. |

## Execution evidence

| Check | Result |
| --- | --- |
| Extended Docker backend gate with PostgreSQL 17.7 and Redis 7.4.7 | **693 Django tests passed in 298.7 seconds**, including the P8, P10, P11, P12, and P13 exit suites and PostgreSQL concurrency coverage. **7 plan-access tests passed** in the separate pytest step. Runtime health and the Celery worker probe passed. |
| OpenAPI and staging contract tests in the Docker gate | **23 OpenAPI and 17 staging tests passed.** The staging contract suite does not assert the missing phase families in QA-01. |
| Schema and style | Ruff lint/format passed. Django model drift check reported no changes. Fresh migrations and migration check passed. Frontend formatting, lint, typecheck, and production build passed. `git diff --check` passed. |
| Backend layer boundaries | A targeted Python AST scan found zero direct prohibited imports in 42 API files and 30 domain files. This check covers import boundaries in the scanned feature modules. |
| Targeted pytest policies | **44 passed** across gateway, free/busy, organization coordination, department provider, and CRM due-time policies. |
| Standard Chromium suite | **200 passed, 10 staging-only skips.** The skipped selectors were exercised by the separate live run. Several mocked tests logged incidental unmocked requests to an unavailable local Vite API target. Those passing tests give evidence for their assertions and mocks. |
| Disposable Nginx staging | **Passed** the standard verification script. Its two Chromium invocations covered one shell test and ten live tests, including three CRM flows and the P13 room/waitlist/transfer flow. It also verified failed migration startup protection, health and worker readiness, and actual Celery Beat capacity expiry with exactly one audit entry and event. |
| Additional PostgreSQL boundary probes | **2 expected-behavior assertions failed.** See QA-03 and QA-04 for observed API responses. |
| Additional staging and image probes | Reproduced eight JSON routes returning HTML, one proxy upload rejection, and one runtime storage permission failure. See QA-01 and QA-02. |
| Secret scan | Gitleaks completed with no leaks reported in the scanned working tree. |

**Commands and repeatability.** Backend evidence used a temporary copy of `scripts/verify-backend.sh` with `apps.orders.tests apps.legal.tests` appended to its existing Django test labels. Frontend commands were `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run build`, and `npm run test:e2e -- --workers=4` from `frontend/`. Live checks ran with `python3 scripts/verify-staging-local.py`. The staging route probe reused that harness on a separate loopback port. The extra PostgreSQL probes used synthetic fixtures in a separate invocation-owned Compose project.

**Acceptance boundaries.** The review used the shared Modora matrix for tenant isolation, session and credential revocation, idempotency, booking conflicts, payment callbacks, timeouts, and bounded queries where relevant. Query-count checks do not establish high-volume latency or a production throughput target. Open verification includes live payment providers, multi-instance document durability, a dedicated cross-worker rate-limit load test, and browsers beyond Chromium. Paid-order checkout is outside the P11.01–P11.03 task contracts reviewed here. The release should carry those coverage boundaries forward.

**Task traceability.** Across the 19 task files, 89 rows are marked done and 131 remain unchecked. The P11 files list another 18 task IDs without checkbox markers. P9 and P13.03 contain the marked-done rows. The unchecked lists include implemented behavior confirmed by this audit, so checkbox status alone is an unreliable completion signal. Reconcile task status against current evidence when closing the findings.

## Release recommendation

1. Restore the P10–P12 staging API routes, provision private legal storage, and put the Orders and Legal suites in required CI. Use a live staging test to prove each flow reaches Django.
2. Fix P8 admission at the expiry batch boundary. Define pending-checkout reservation and unknown-refund recovery before enabling a provider that can move money.
3. Re-run all six phase exit checks and link their evidence from the task files. Record the guest order-status recovery decision before a public ordering launch.
